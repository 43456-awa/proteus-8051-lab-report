# -*- coding: utf-8 -*-
"""Batch runner for Proteus GUI work, built on win_gui.py.  (skill v1.2.1)

Why this exists
---------------
Calling win_gui.py once per click forces a new Python process AND a new model
round-trip for every tiny action.  A batch is one process, many deterministic
inputs, and zero or a few named screenshots at real checkpoints.

v1.2 lessons from the first real v1.1 run: raw input became fast, but 24 tiny
model<->tool round-trips still consumed 82% of wall time.  This version adds:
  * compact stdout by default (full per-step JSON only with --verbose/--out);
  * faster batch-only input timing while keeping safe win_gui defaults;
  * focus maximizes the target window by default;
  * save operation with mtime polling + built-in retries (no model round-trip
    just to notice a silent save);
  * wait_change(baseline, ...) to poll until a click visibly changed the UI;
  * read-only file state / hash checks for objective gates.

Safety
------
Input steps use real system mouse/keyboard (SendInput).  They are refused
unless --allow-system-input is passed (or env PROTEUS_GUI_ALLOW_INPUT=1).
Use --dry-run to validate a plan without touching the desktop.  Keep a batch
to one visible, predictable UI stage; inspect a fresh screenshot after it.
This is a fast lane, not a licence to run a whole circuit blind.

Example
-------
python win_batch.py plan.json --allow-system-input --out full_result.json
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import sys
import time
from collections import Counter
from pathlib import Path

import win_gui as wg

VERSION = "1.2.1"
INPUT_OPS = {"focus", "click", "move", "drag", "key", "hotkey", "type", "paste", "save"}
READ_OPS = {"wait", "shot", "diff", "wait_stable", "wait_change", "wait_window", "wins", "note", "file"}
ALL_OPS = INPUT_OPS | READ_OPS
REQUIRED = {
    "click": ("x", "y"), "move": ("x", "y"), "drag": ("x1", "y1", "x2", "y2"),
    "key": ("key",), "hotkey": ("keys",), "type": ("text",), "paste": ("text",),
    "shot": ("name",), "diff": ("a", "b"), "wait": ("ms",), "wait_window": ("title",),
    "save": ("path",), "file": ("path",), "wait_change": ("baseline",),
}
_CLIP_ROOT = None


class PlanError(ValueError):
    pass


class GuardError(RuntimeError):
    """Unexpected visible dialog/state after an input action."""

    def __init__(self, message, windows=None, evidence=None):
        super().__init__(message)
        self.windows = windows or []
        self.evidence = evidence


def _unexpected_dialogs(allowed):
    """Return visible non-main Proteus windows whose titles are not allowed."""
    ws = wg.windows(True)
    mains = [w for w in ws if "Proteus 8 Professional" in w.get("title", "")]
    if not mains:
        return []
    main = mains[0]
    allowed = set(allowed or [])
    bad = []
    for w in ws:
        if w.get("pid") != main.get("pid") or w.get("hwnd") == main.get("hwnd"):
            continue
        title = (w.get("title") or "").strip()
        if not title or title in allowed:
            continue
        bad.append({"title": title, "class": w.get("class"), "rect": w.get("rect"), "hwnd": w.get("hwnd")})
    return bad


def _guard_check(allowed, evidence_path, step_index, step_op):
    bad = []
    for attempt in range(4):
        bad = _unexpected_dialogs(allowed)
        if bad:
            break
        if attempt < 3:
            time.sleep(0.06)
    if not bad:
        return
    saved = None
    if evidence_path:
        try:
            saved = os.path.abspath(evidence_path)
            os.makedirs(os.path.dirname(saved) or ".", exist_ok=True)
            wg.shot(saved)
        except Exception:
            saved = None
    titles = ", ".join("%s [%s]" % (w["title"], w.get("class")) for w in bad)
    raise GuardError("GUARD stopped after step %d (%s): unexpected window(s): %s; remaining steps NOT executed; screenshot=%s" % (step_index, step_op, titles, saved), windows=bad, evidence=saved)


def _sha256(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def _file_state(path, with_hash=False):
    p = Path(path).expanduser().resolve()
    try:
        st = p.stat()
    except FileNotFoundError:
        return {"path": str(p), "exists": False}
    d = {"path": str(p), "exists": True, "size": st.st_size, "mtime_ns": st.st_mtime_ns}
    if with_hash:
        d["sha256"] = _sha256(str(p))
    return d


def _diff_pil(a, b, threshold=24):
    from PIL import ImageChops
    if a.size != b.size:
        raise PlanError("image sizes differ: %s vs %s" % (a.size, b.size))
    rgb_a = a.convert("RGB")
    rgb_b = b.convert("RGB")
    bands = ImageChops.difference(rgb_a, rgb_b).split()
    peak = ImageChops.lighter(ImageChops.lighter(bands[0], bands[1]), bands[2])
    mask = peak.point(lambda p: 255 if p > threshold else 0)
    total = mask.width * mask.height
    changed = mask.histogram()[255]
    box = mask.getbbox()
    return {
        "changed_pixels": changed,
        "total_pixels": total,
        "changed_ratio": round(changed / float(total), 6),
        "changed_bbox": list(box) if box else None,
        "threshold": threshold,
        "identical": changed == 0,
    }


def diff_images(path_a, path_b, bbox=None, threshold=24):
    """Return exact changed-pixel statistics for two PNGs (optional ROI)."""
    from PIL import Image
    with Image.open(path_a) as ia, Image.open(path_b) as ib:
        a, b = ia.copy(), ib.copy()
    if bbox is not None:
        box = tuple(int(v) for v in bbox)
        a, b = a.crop(box), b.crop(box)
    return _diff_pil(a, b, threshold)


def validate_plan(plan, allow_input=False, dry_run=False):
    if isinstance(plan, dict):
        steps = plan.get("steps")
    else:
        steps = plan
    if not isinstance(steps, list) or not steps:
        raise PlanError("plan must be a non-empty list or {'steps': [...]}")
    for i, step in enumerate(steps):
        if not isinstance(step, dict):
            raise PlanError("step %d is not an object" % i)
        op = step.get("op")
        if op not in ALL_OPS:
            raise PlanError("step %d: unknown op %r; supported=%s" % (i, op, sorted(ALL_OPS)))
        missing = [k for k in REQUIRED.get(op, ()) if k not in step]
        if missing:
            raise PlanError("step %d (%s): missing %s" % (i, op, ", ".join(missing)))
        if op == "hotkey" and (not isinstance(step["keys"], list) or not step["keys"]):
            raise PlanError("step %d (hotkey): keys must be a non-empty list" % i)
        if op in ("diff", "shot", "wait_stable", "wait_change") and "bbox" in step and len(step["bbox"]) != 4:
            raise PlanError("step %d (%s): bbox must have four values" % (i, op))
    if not dry_run and not allow_input and any(s["op"] in INPUT_OPS for s in steps):
        raise PermissionError("plan has input steps; pass --allow-system-input only after confirming the desktop is safe to drive")
    return steps


def _resolve_shot(path, shots):
    if path in shots:
        return shots[path]
    p = Path(path).expanduser()
    if p.is_file():
        return str(p.resolve())
    alt = Path(wg.SHOTS) / path
    if alt.is_file():
        return str(alt)
    raise PlanError("screenshot not found: %s" % path)


def _paste(text, pause=0.12, key_pause=0.035):
    """Set Unicode clipboard via Tk (stdlib), then Ctrl+V in the focused app."""
    global _CLIP_ROOT
    try:
        if _CLIP_ROOT is None:
            import tkinter as tk
            r = tk.Tk()
            r.withdraw()
            _CLIP_ROOT = r
        _CLIP_ROOT.clipboard_clear()
        _CLIP_ROOT.clipboard_append(str(text))
        _CLIP_ROOT.update()
        time.sleep(0.05)
        wg.combo("ctrl", "v", pause=pause, key_pause=key_pause)
    except Exception as exc:
        raise PlanError("clipboard paste failed; use ASCII 'type' or paste manually: %s" % exc)


def _save_project(step):
    """Ctrl+S an ALREADY-SAVED project and poll disk; retry inside this process.

    This proves the file changed on disk without spending a model round-trip.
    It cannot fill a first-time Save As dialog: create/save the project first.
    """
    path = Path(step["path"]).expanduser().resolve()
    attempts = max(1, int(step.get("attempts", 3)))
    wait_ms = max(100, int(step.get("wait_ms", 1800)))
    poll_ms = max(20, int(step.get("poll_ms", 150)))
    history = []
    last = _file_state(path)
    if not last["exists"]:
        raise PlanError("save expects an existing project path (first Save As must be done separately): %s" % path)
    for attempt in range(1, attempts + 1):
        before = _file_state(path)
        wg.combo("ctrl", "s", pause=float(step.get("pause", 0.12)), key_pause=0.035)
        deadline = time.time() + wait_ms / 1000.0
        after = before
        while time.time() < deadline:
            time.sleep(poll_ms / 1000.0)
            after = _file_state(path)
            if after.get("exists") and (after["mtime_ns"] != before["mtime_ns"] or after["size"] != before["size"]):
                history.append({"attempt": attempt, "changed": True, "waited_ms": int(wait_ms - max(0, (deadline - time.time()) * 1000))})
                return {"changed": True, "attempts": attempt, "before": before, "after": after, "history": history}
        history.append({"attempt": attempt, "changed": False})
        if attempt < attempts and step.get("esc_between", True):
            wg.key("esc", pause=0.1, press_pause=0.035)
            time.sleep(float(step.get("retry_gap", 0.25)))
        last = after
    if step.get("require_change", True):
        raise TimeoutError("Ctrl+S did not change %s after %d attempts (dialog/menu/focus?)" % (path, attempts))
    return {"changed": False, "attempts": attempts, "before": history, "after": last, "history": history}


def _wait_stable(step, shots, default_dir):
    from PIL import ImageGrab
    bbox = tuple(int(v) for v in step["bbox"]) if step.get("bbox") else None
    interval = max(0.08, float(step.get("interval", 0.25)))
    stable_ms = max(0, int(step.get("stable_ms", 500)))
    timeout = max(interval, float(step.get("timeout", 8.0)))
    threshold = int(step.get("threshold", 12))
    max_ratio = float(step.get("max_changed_ratio", 0.0005))
    start = time.time()
    prev = None
    stable_since = None
    frames = 0
    im = None
    while True:
        im = ImageGrab.grab(bbox=bbox)
        frames += 1
        now = time.time()
        if prev is not None:
            d = _diff_pil(prev, im, threshold)
            if d["changed_ratio"] <= max_ratio:
                if stable_since is None:
                    stable_since = now
            else:
                stable_since = None
        prev = im
        if stable_since is not None and (now - stable_since) * 1000 >= stable_ms:
            break
        if now - start >= timeout:
            break
        time.sleep(interval)
    name = step.get("name")
    saved = None
    if name:
        saved = name if os.path.isabs(name) else os.path.join(default_dir, name)
        saved = os.path.abspath(saved)
        os.makedirs(os.path.dirname(saved) or ".", exist_ok=True)
        im.save(saved)
        shots[name] = saved
    stable = bool(stable_since is not None and (time.time() - stable_since) * 1000 >= stable_ms)
    return {"stable": stable, "frames": frames, "elapsed_s": round(time.time() - start, 3), "path": saved}


def _wait_change(step, shots, default_dir):
    """Poll screen until it differs from a prior full-frame shot."""
    from PIL import Image, ImageGrab
    base_path = _resolve_shot(str(step["baseline"]), shots)
    base = Image.open(base_path).convert("RGB")
    bbox = tuple(int(v) for v in step["bbox"]) if step.get("bbox") else None
    timeout = max(0.08, float(step.get("timeout", 5.0)))
    interval = max(0.05, float(step.get("interval", 0.15)))
    threshold = int(step.get("threshold", 24))
    min_ratio = float(step.get("min_changed_ratio", 0.00002))
    start = time.time()
    frames = 0
    im = None
    base_cmp = base.crop(bbox) if bbox and base.size != (bbox[2] - bbox[0], bbox[3] - bbox[1]) else base
    d = None
    while True:
        im = ImageGrab.grab(bbox=bbox)
        frames += 1
        d = _diff_pil(base_cmp, im, threshold)
        if d["changed_ratio"] >= min_ratio:
            break
        if time.time() - start >= timeout:
            break
        time.sleep(interval)
    name = step.get("name")
    saved = None
    if name:
        saved = name if os.path.isabs(name) else os.path.join(default_dir, name)
        saved = os.path.abspath(saved)
        os.makedirs(os.path.dirname(saved) or ".", exist_ok=True)
        im.save(saved)
        shots[name] = saved
    changed = d is not None and d["changed_ratio"] >= min_ratio
    if step.get("require", False) and not changed:
        raise TimeoutError("screen did not change from %s within %.2fs" % (os.path.basename(base_path), timeout))
    return {"changed": changed, "frames": frames, "elapsed_s": round(time.time() - start, 3), "diff": d, "path": saved}


def run_plan(plan, allow_input=False, dry_run=False):
    steps = validate_plan(plan, allow_input=allow_input, dry_run=dry_run)
    if dry_run:
        return {"ok": True, "dry_run": True, "version": VERSION, "steps": len(steps),
                "input_steps": sum(s["op"] in INPUT_OPS for s in steps),
                "ops": [s["op"] for s in steps]}
    meta = plan if isinstance(plan, dict) else {}
    guard = bool(meta.get("guard", False))
    allowed_dialogs = list(meta.get("allowed_dialogs", []) or [])
    error_shot = os.path.abspath(meta.get("error_screenshot") or os.path.join(os.path.abspath(wg.SHOTS), "guard_error.png"))
    started = time.perf_counter()
    results = []
    shots = {}
    out = {"ok": True, "dry_run": False, "version": VERSION, "guard": guard, "allowed_dialogs": allowed_dialogs, "steps": results, "shots": shots}
    for i, s in enumerate(steps):
        t0 = time.perf_counter()
        op = s["op"]
        rec = {"i": i, "op": op, "ok": True}
        try:
            if op == "focus":
                if s.get("hwnd"):
                    w, hwnd = None, int(s["hwnd"])
                else:
                    w = wg.find(str(s.get("title", "Proteus 8")))
                    if not w:
                        raise PlanError("visible window not found: %s" % s.get("title", "Proteus 8"))
                    hwnd = w["hwnd"]
                rec["rect"] = wg.focus(hwnd, bool(s.get("maximize", True)), settle=float(s.get("settle", 0.35)))
                if w:
                    rec["window"] = w
            elif op == "wins":
                rec["windows"] = wg.windows()
            elif op == "wait":
                ms = max(0, min(60000, int(s["ms"])))
                time.sleep(ms / 1000.0)
                rec["ms"] = ms
            elif op == "wait_window":
                timeout = max(0.1, float(s.get("timeout", 10.0)))
                t = time.time()
                w = None
                while time.time() - t < timeout:
                    w = wg.find(str(s["title"]))
                    if w:
                        break
                    time.sleep(float(s.get("interval", 0.2)))
                if not w:
                    raise TimeoutError("window not found within %.1fs: %s" % (timeout, s["title"]))
                rec["window"] = w
            elif op == "move":
                wg.move(int(s["x"]), int(s["y"]), float(s.get("pause", 0.06)))
            elif op == "click":
                wg.click(int(s["x"]), int(s["y"]), pause=float(s.get("pause", 0.1)),
                         double=bool(s.get("double", False)), right=bool(s.get("right", False)),
                         move_pause=float(s.get("move_pause", 0.06)), press_pause=float(s.get("press_pause", 0.05)),
                         repeat_pause=float(s.get("repeat_pause", 0.05)), clear_pause=float(s.get("clear_pause", 0.025)))
            elif op == "drag":
                wg.drag(int(s["x1"]), int(s["y1"]), int(s["x2"]), int(s["y2"]),
                        pause=float(s.get("pause", 0.12)))
            elif op == "key":
                wg.key(str(s["key"]), pause=float(s.get("pause", 0.12)), press_pause=float(s.get("press_pause", 0.04)))
            elif op == "hotkey":
                wg.combo(*[str(k) for k in s["keys"]], pause=float(s.get("pause", 0.1)), key_pause=float(s.get("key_pause", 0.035)))
            elif op == "type":
                wg.type_text(str(s["text"]), pause=float(s.get("pause", 0.12)))
            elif op == "paste":
                _paste(str(s["text"]), pause=float(s.get("pause", 0.1)))
            elif op == "save":
                rec.update(_save_project(s))
            elif op == "file":
                rec.update(_file_state(str(s["path"]), bool(s.get("hash", False))))
                if "expect_exists" in s and rec["exists"] != bool(s["expect_exists"]):
                    raise AssertionError("file exists=%s, expected %s: %s" % (rec["exists"], s["expect_exists"], s["path"]))
            elif op == "note":
                rec["text"] = str(s.get("text", ""))
            elif op == "shot":
                name = str(s["name"])
                bbox = tuple(int(v) for v in s["bbox"]) if s.get("bbox") else None
                info = wg.shot(name, bbox)
                path = os.path.abspath(info["path"])
                shots[name] = path
                rec.update({"path": path, "size": info["size"], "sha256": _sha256(path)})
                if s.get("compare_to"):
                    ref = _resolve_shot(str(s["compare_to"]), shots)
                    rec["diff"] = diff_images(ref, path, bbox=s.get("diff_bbox"), threshold=int(s.get("threshold", 24)))
            elif op == "diff":
                a = _resolve_shot(str(s["a"]), shots)
                b = _resolve_shot(str(s["b"]), shots)
                rec["diff"] = diff_images(a, b, bbox=s.get("bbox"), threshold=int(s.get("threshold", 24)))
                rec["a"], rec["b"] = a, b
            elif op == "wait_stable":
                rec.update(_wait_stable(s, shots, wg.SHOTS))
            elif op == "wait_change":
                rec.update(_wait_change(s, shots, wg.SHOTS))
            if guard and op in INPUT_OPS:
                _guard_check(allowed_dialogs, error_shot, i, op)
        except Exception as exc:
            rec["ok"] = False
            rec["error"] = "%s: %s" % (type(exc).__name__, exc)
            out["ok"] = False
            out["failed_step"] = i
            if isinstance(exc, GuardError):
                rec["guard_windows"] = exc.windows
                out["guard_windows"] = exc.windows
                if exc.evidence:
                    out["error_screenshot"] = exc.evidence
                    rec["error_screenshot"] = exc.evidence
            elif guard:
                try:
                    os.makedirs(os.path.dirname(error_shot) or ".", exist_ok=True)
                    wg.shot(error_shot)
                    out["error_screenshot"] = error_shot
                    rec["error_screenshot"] = error_shot
                except Exception:
                    pass
            rec["ms"] = round((time.perf_counter() - t0) * 1000, 1)
            results.append(rec)
            break
        rec["ms"] = round((time.perf_counter() - t0) * 1000, 1)
        results.append(rec)
    out["elapsed_s"] = round(time.perf_counter() - started, 3)
    return out


def summarize(out, slowest=5):
    """Small model-facing view; full steps remain available in --out/--verbose."""
    if out.get("dry_run") or out.get("error") or "steps" not in out:
        return out
    steps = out["steps"]
    counts = Counter(s["op"] for s in steps)
    actions = {k: v for k, v in counts.items() if k not in ("wait", "note")}
    slow = sorted(({"i": s["i"], "op": s["op"], "ms": s["ms"]} for s in steps), key=lambda x: -x["ms"])[:slowest]
    named_shots = []
    for name, path in out.get("shots", {}).items():
        recs = [s for s in steps if s["op"] == "shot" and os.path.abspath(s.get("path", "")) == os.path.abspath(path)]
        d = {"name": os.path.basename(path), "sha": recs[0].get("sha256", "")[:12] if recs else ""}
        if recs and recs[0].get("diff"):
            d["diff"] = {k: recs[0]["diff"][k] for k in ("changed_ratio", "changed_pixels", "identical")}
        named_shots.append(d)
    for s in steps:
        if s["op"] in ("wait_change", "wait_stable") and s.get("path"):
            named_shots.append({"name": os.path.basename(s["path"]), "op": s["op"],
                                **({"changed": s.get("changed")} if "changed" in s else {"stable": s.get("stable")}),
                                "elapsed_s": s.get("elapsed_s")})
    r = {"ok": out["ok"], "version": out.get("version"), "elapsed_s": out.get("elapsed_s"),
         "total_steps": len(steps), "actions": actions, "shots": named_shots, "slowest": slow}
    if not out["ok"]:
        r["failed_step"] = out.get("failed_step")
        bad = next((s for s in steps if not s.get("ok", True)), None)
        if bad:
            r["error"] = bad.get("error")
        for k in ("error_screenshot", "guard_windows"):
            if k in out:
                r[k] = out[k]
        r["last_steps"] = [{k: s.get(k) for k in ("i", "op", "ok", "error", "ms")} for s in steps[-3:]]
    return r


def _selftest():
    """Offline tests; GUI input is never really sent."""
    import tempfile
    from PIL import Image, ImageDraw
    with tempfile.TemporaryDirectory(prefix="win_batch_selftest_") as d:
        a, b, c = [os.path.join(d, n + ".png") for n in "abc"]
        im = Image.new("RGB", (100, 80), "white")
        im.save(a)
        im2 = im.copy()
        ImageDraw.Draw(im2).rectangle((10, 10, 29, 19), fill="red")  # 20x10 pixels
        im2.save(b)
        im3 = im.copy()
        ImageDraw.Draw(im3).rectangle((80, 60, 99, 79), fill="blue")  # outside ROI
        im3.save(c)
        d0 = diff_images(a, b)
        d1 = diff_images(a, b, threshold=0)
        d2 = diff_images(a, c, bbox=(0, 0, 70, 50))
        assert d0["changed_pixels"] == 200 and d0["changed_ratio"] == 0.025, d0
        assert d1["changed_pixels"] == 200, d1
        assert d2["changed_pixels"] == 0 and d2["identical"], d2
        assert diff_images(a, a)["identical"]
        st = _file_state(__file__, with_hash=True)
        assert st["exists"] and st["size"] > 0 and len(st["sha256"]) == 64
        # Mock only wg.combo: it appends to the temp file so save polling can be tested without input.
        temp = os.path.join(d, "project.pdsprj")
        Path(temp).write_text("v1", encoding="utf-8")
        orig = wg.combo
        try:
            def fake_combo(*names, **kw):
                with open(temp, "a", encoding="utf-8") as f:
                    f.write("x")
            wg.combo = fake_combo
            saved = run_plan({"steps": [{"op": "save", "path": temp, "wait_ms": 300, "poll_ms": 30}]}, allow_input=True)
            assert saved["ok"] and saved["steps"][0]["changed"] and saved["steps"][0]["attempts"] == 1, saved
            def noop_combo(*names, **kw):
                return None
            wg.combo = noop_combo
            failed = run_plan({"steps": [{"op": "save", "path": temp, "attempts": 2, "wait_ms": 100, "poll_ms": 20}]}, allow_input=True)
            assert not failed["ok"] and "did not change" in failed["steps"][-1]["error"], failed
        finally:
            wg.combo = orig
    dry = run_plan({"steps": [{"op": "click", "x": 1, "y": 2}, {"op": "save", "path": a}, {"op": "shot", "name": "x.png"}]}, dry_run=True)
    assert dry["ok"] and dry["steps"] == 3 and dry["input_steps"] == 2, dry
    tiny = {"ok": True, "version": VERSION, "elapsed_s": 0.5, "shots": {}, "steps": [
        {"i": 0, "op": "click", "ok": True, "ms": 50}, {"i": 1, "op": "note", "ok": True, "ms": 0}]}
    sm = summarize(tiny)
    assert sm["actions"] == {"click": 1} and "steps" not in sm, sm
    # Guard tests: mock windows/click/shot only. No real input or capture.
    orig_windows, orig_shot, orig_click = wg.windows, wg.shot, wg.click
    calls = []
    try:
        def fake_click(*args, **kwargs):
            calls.append(1)
        def fake_shot(name, bbox=None):
            pth = name if os.path.isabs(name) else os.path.join(d, name)
            Image.new("RGB", (100, 80), "white").save(pth)
            return {"path": pth, "size": [100, 80]}
        wg.click, wg.shot = fake_click, fake_shot
        main = {"hwnd": 1, "pid": 99, "title": "exp1 - Proteus 8 Professional - Schematic Capture", "class": "LX", "rect": [0, 0, 100, 80]}
        pick = {"hwnd": 2, "pid": 99, "title": "Pick Devices", "class": "#32770", "rect": [0, 0, 10, 10]}
        wg.windows = lambda visible_only=True: [main, pick]
        allowed = run_plan({"guard": True, "allowed_dialogs": ["Pick Devices"], "steps": [{"op": "click", "x": 1, "y": 2}, {"op": "click", "x": 3, "y": 4}]}, allow_input=True)
        assert allowed["ok"] and len(calls) == 2, allowed
        calls.clear()
        popup = {"hwnd": 3, "pid": 99, "title": "Schematic Capture", "class": "#32770", "rect": [0, 0, 10, 10]}
        wg.windows = lambda visible_only=True: [main, pick, popup]
        shotpath = os.path.join(d, "guard_evidence.png")
        stopped = run_plan({"guard": True, "allowed_dialogs": ["Pick Devices"], "error_screenshot": shotpath, "steps": [{"op": "click", "x": 1, "y": 2}, {"op": "click", "x": 3, "y": 4}]}, allow_input=True)
        assert not stopped["ok"] and len(calls) == 1 and "unexpected window" in stopped["steps"][-1]["error"], stopped
        assert stopped["error_screenshot"] == os.path.abspath(shotpath) and os.path.exists(shotpath)
        gs = summarize(stopped)
        assert gs["error_screenshot"] == os.path.abspath(shotpath) and len(gs["guard_windows"]) == 1 and "steps" not in gs, gs
    finally:
        wg.windows, wg.shot, wg.click = orig_windows, orig_shot, orig_click
    return {"ok": True, "version": VERSION, "tests": ["diff_count", "diff_threshold", "roi_ignore", "identical", "file_hash", "save_poll_success", "save_poll_retry_fail", "dry_run", "compact_summary", "guard_unexpected_abort", "guard_allows_declared_dialog"]}


def main(argv=None):
    ap = argparse.ArgumentParser(description="Run a JSON list of win_gui actions in one process.")
    ap.add_argument("plan", nargs="?", help="plan JSON path (or - for stdin)")
    ap.add_argument("--out", help="write FULL per-step JSON result here; stdout stays compact")
    ap.add_argument("--allow-system-input", action="store_true", help="really send mouse/keyboard input; omit to validate/read only")
    ap.add_argument("--dry-run", action="store_true", help="validate plan only")
    ap.add_argument("--verbose", action="store_true", help="print full per-step JSON to stdout")
    ap.add_argument("--selftest", action="store_true", help="offline tests; no desktop input")
    a = ap.parse_args(argv)
    if a.selftest:
        out = _selftest()
        print(json.dumps(out, ensure_ascii=False))
        return 0 if out["ok"] else 1
    if not a.plan:
        ap.error("plan is required unless --selftest")
    raw = sys.stdin.read() if a.plan == "-" else Path(a.plan).read_text(encoding="utf-8-sig")
    try:
        plan = json.loads(raw)
        allow = a.allow_system_input or os.environ.get("PROTEUS_GUI_ALLOW_INPUT") == "1"
        out = run_plan(plan, allow_input=allow, dry_run=a.dry_run)
    except Exception as exc:
        out = {"ok": False, "error": "%s: %s" % (type(exc).__name__, exc)}
    if a.out:
        Path(a.out).write_text(json.dumps(out, ensure_ascii=False, indent=2), encoding="utf-8")
    shown = out if (a.verbose or a.dry_run) else summarize(out)
    print(json.dumps(shown, ensure_ascii=False, indent=2))
    return 0 if out.get("ok") else 2


if __name__ == "__main__":
    raise SystemExit(main())
