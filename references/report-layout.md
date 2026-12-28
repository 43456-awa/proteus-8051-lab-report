# 报告生成、版式与验收备忘

## 1．读取旧模板

`.doc` 是二进制格式，`python-docx` 不能直接读。可用本机安装的 Word COM 只读打开再另存临时 `.docx`：

```python
import win32com.client
word = win32com.client.DispatchEx("Word.Application")
word.Visible = False
doc = word.Documents.Open(src_doc, ReadOnly=True)
doc.SaveAs2(temp_docx, FileFormat=16)   # 16 = docx
doc.Close(False); word.Quit()
```

- 临时文件加独立前缀，最后清理；不覆盖原件；`DispatchEx` 建独立实例，退出后确认无 WINWORD 残留。
- `python-docx` 的 `doc.tables` 对嵌套表不会自动递归；用 `cell.tables` / XML 递归检查，别误判“只有两个外层表”。

## 2．沿用旧报告外观时必须彻底清空正文

如果表格是版式骨架，常见错误是只清空 `cell.paragraphs` 或 `cell.text=""`，留下旧嵌套表：

```python
from docx.oxml.ns import qn
for cell in body_cells:
    tc = cell._tc
    for child in list(tc):
        if child.tag != qn("w:tcPr"):
            tc.remove(child)
# 然后在空 cell 中按需重建段落、图、表。保留外层 tcPr 的宽/边框。
```

- 重建后搜索上一份报告的特征词、教师名/课程/章节/图题等；必须零残留。
- 保留封面/页眉所需字段。以之前已定稿的同课程报告作版式基线，但必须核对新实验标题、实验目的、新增章节和结果都是新的。

## 3．段落、图和字体

- 中文字体设置要同时写 `run.font.name` 与 `w:eastAsia`；标题/正文用模板基线字号与行距。
- 图用 `run.add_picture(str(path), width=Cm(...))`，居中段落，题注紧随其下并保持居中；只有原始截图和其真实裁剪两种来源。
- 代码、机器码等宽字体可用 Consolas 或模板等宽体，不要用等宽字体代替整篇中文正文。
- 只对短段落和题注设置 `keep_with_next` 较安全；**不要给整个大模板的 h1 乱加**，详见 troubleshooting E2。

## 4．表格/分页：以最终页图为准

- 外层是一个大表格承载正文时，Word 对嵌套表的 `cantSplit`、行 `keep_with_next`、段落 `page_break_before`、单元格内显式分页的响应并不稳。本次这些办法都未能可靠阻止小表底部分页断裂。
- 最稳做法：关键的几张表保留足够空间；本来就是短定义/器件/寄存器位说明的，改成等价短正文段，避免为小内容强行加表。
- 不要用空白空行硬凑位置；页眉/页脚跨页复现是模板自身行为。
- 先构建最终内容再编号。表号引用（表题、正文“见表X/得表X/如表X”）必须一一对应；批量替换用全文唯一标题或占位符，不要顺序窜改。

## 5．导出 PDF 并逐页看

Word COM 导出（同一最终 DOCX）：

```python
doc = word.Documents.Open(final_docx, ReadOnly=True)
doc.ExportAsFixedFormat(OutputFileName=pdf_path, ExportFormat=17)  # 或 SaveAs2(...,17)
doc.Close(False)
```

- 将 PDF 用 PyMuPDF 以约800px宽、2倍矩阵渲染每页 PNG；可另拼3×2或2×1 contact sheet做第一轮，但最终抽关键页和每页以单图核对。
- 逐项看：封面完整性、标题是否单独成页、表题是否与表体同页、表行是否被拆、图题是否跟图、代码是否乱码/断行、最后一段是否孤行、空白是否异常。
- 自动辅助：每页 `len(page.get_text().strip())`；纯截图页文本少正常，但标题页文本少可能是分页错。DOCX与PDF页数必须一致。
- **重新渲染前清除旧输出目录**，否则页数变化后旧 `contact_4.png` 之类会误导；只检查本次生成时间/内容的文件。

## 6．机器预检脚本

随技能 `scripts/audit_report.py`：

```powershell
python scripts/audit_report.py "计算机组成原理实验四.docx" `
  --pdf "计算机组成原理实验四.pdf" --expected-images 10 `
  --require "四、实验小结" --forbid "上一实验的特征词" --min-summary-chars 200
```

它会：

- zip CRC测试、python-docx重开；报告顶层/嵌套表、内嵌图数、段落数。
- 递归汇总全文（包括表中段落），对 `--require` 每项必须出现、`--forbid` 每项不得出现。
- 找“四、实验小结”标题后文本，按 CJK 统一表意文字 `[\u4e00-\u9fff]` 计数；默认至少200并打印非空白字符数参考。
- 若给 PDF，尝试PyMuPDF打开并报页数；它不能替代逐页视觉检查。

返回码0才是预检通过；之后仍需人眼逐页验收真实截图与版式。
