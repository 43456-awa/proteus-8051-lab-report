# -*- coding: utf-8 -*-
"""Mechanical preflight for a generated lab report (not a substitute for viewing pages)."""
import argparse
import json
import os
import re
import sys
import zipfile

try:
    sys.stdout.reconfigure(encoding="utf-8")
except Exception:
    pass

from docx import Document


def count_nested(tables):
    total = 0
    for t in tables:
        total += 1
        seen = set()
        for row in t.rows:
            for cell in row.cells:
                key = id(cell._tc)
                if key in seen:
                    continue
                seen.add(key)
                total += count_nested(cell.tables)
    return total


def collect_text(doc):
    parts = [p.text for p in doc.paragraphs if p.text]

    def walk(table):
        seen = set()
        for row in table.rows:
            for cell in row.cells:
                # In merged rows python-docx may expose the same tc repeatedly.
                key = id(cell._tc)
                if key in seen:
                    continue
                seen.add(key)
                parts.extend(p.text for p in cell.paragraphs if p.text)
                for nested in cell.tables:
                    walk(nested)

    for t in doc.tables:
        walk(t)
    return "\n".join(parts)


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("docx")
    ap.add_argument("--pdf")
    ap.add_argument("--expected-images", type=int)
    ap.add_argument("--require", action="append", default=[], help="literal that must exist; repeatable")
    ap.add_argument("--forbid", action="append", default=[], help="old-template literal that must not exist; repeatable")
    ap.add_argument("--min-summary-chars", type=int, default=200)
    ap.add_argument("--summary-heading", default="四、实验小结")
    args = ap.parse_args()
    errors = []
    out = {"docx": os.path.abspath(args.docx)}
    try:
        with zipfile.ZipFile(args.docx) as z:
            crc = z.testzip()
        if crc is not None:
            errors.append("zip CRC failure: " + str(crc))
        doc = Document(args.docx)
    except Exception as e:
        print(json.dumps({"ok": False, "errors": ["cannot open DOCX: " + repr(e)]}, ensure_ascii=False, indent=2))
        return 1

    text = collect_text(doc)
    out["top_level_tables"] = len(doc.tables)
    out["all_tables_including_nested"] = count_nested(doc.tables)
    out["inline_images"] = len(doc.inline_shapes)
    out["body_paragraphs_outside_tables"] = len(doc.paragraphs)
    out["text_chars_including_tables"] = len(text)
    if args.expected_images is not None and out["inline_images"] != args.expected_images:
        errors.append("inline image count %d != expected %d" % (out["inline_images"], args.expected_images))

    missing = [s for s in args.require if s not in text]
    leftovers = [s for s in args.forbid if s in text]
    out["missing_required"] = missing
    out["forbidden_found"] = leftovers
    if missing:
        errors.append("required literals missing: " + repr(missing))
    if leftovers:
        errors.append("forbidden literals found: " + repr(leftovers))

    idx = text.rfind(args.summary_heading)
    if idx < 0:
        errors.append("summary heading not found: " + args.summary_heading)
        out["summary_han_chars"] = None
    else:
        body = text[idx:]
        out["summary_han_chars"] = len(re.findall(r"[\u4e00-\u9fff]", body))
        out["summary_non_whitespace_chars"] = len(re.sub(r"\s+", "", body))
        if out["summary_han_chars"] < args.min_summary_chars:
            errors.append("summary Han characters %d < %d" % (out["summary_han_chars"], args.min_summary_chars))

    if args.pdf:
        out["pdf"] = os.path.abspath(args.pdf)
        try:
            # Optional: add extra vendored package directories without a host-specific path.
            for extra in filter(None, os.environ.get("PROTEUS_SKILL_EXTRA_PATHS", "").split(os.pathsep)):
                sys.path.insert(0, extra)
            import pymupdf as fitz  # type: ignore
            pdf = fitz.open(args.pdf)
            out["pdf_pages"] = pdf.page_count
            out["pdf_text_chars_per_page"] = [len((page.get_text() or "").strip()) for page in pdf]
            if pdf.page_count < 1:
                errors.append("PDF has no pages")
            pdf.close()
        except Exception as e:
            errors.append("cannot inspect PDF: " + repr(e))

    out["errors"] = errors
    out["ok"] = not errors
    print(json.dumps(out, ensure_ascii=False, indent=2))
    return 0 if out["ok"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
