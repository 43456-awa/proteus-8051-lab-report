# proteus-8051-lab-report

> 面向 AI Agent 的 **Proteus 8 真实仿真与实验报告技能**：8051 单片机、数字逻辑与系统级实验的可复查操作流程。当前版本 **v1.2.1**。

这个仓库不是“生成一份看起来像实验报告的文档”的模板，而是一套约束 Agent 在真实桌面软件中工作的技能：读取原题与模板，保留原始输入，操作真实的 Proteus 工程，保存并重开核验，以真实截图和读数写报告，最后逐页做版式验收。

## 适用场景

- **计算机组成原理 / 数字逻辑**：1 位全加器、74LS86 / 74LS08 / 74LS32 门级电路、单片 74LS181 四位加法器、两片级联的八位加法器；也适用于 Proteus 的其它数字逻辑实验。
- **8051 单片机**：AT89C51 的 LED、按键、外部中断、定时器等实验，含 HEX 固件反汇编、寄存器 / SFR / RAM 读数和外部总线扩展。
- **实验报告交付**：保留学校模板封面与样式的 `.docx` 重写，插图、表格、原始证据索引、PDF 逐页检查。
- **排错与提速**：Proteus GUI 自动化、保存不落盘、意外弹窗、批量输入过慢、报告跨页与旧模板残留。

## 核心设计

1. **真实性优先**：真实工程 → 重开 → 真实运行 → 原始整窗截图 → 量化读数 → 可编辑报告；未观测的内容不写成实测。
2. **慢车道标定，快车道执行**：未知控件先用小步截图确认，稳定后再用 `win_batch.py` 在单个进程内执行整阶段；不让 Agent 为一次点击、一次保存各等一个回合。
3. **输入已发送 ≠ 事情已发生**：每个输入动作之后要核对窗口、弹窗、画面变化或磁盘字节。`v1.2.1` 的 `guard` 一旦发现未声明弹窗就抛 `GuardError`、保存错误截图、停止剩余步骤。
4. **落盘以文件为准**：保存后核对 `mtime_ns` / 大小 / SHA-256；最终工程必须从磁盘副本重新打开并重跑关键向量。
5. **报告以真实素材为准**：报告插图只允许从真实原始截图裁剪 / 缩放；报告审计脚本检查旧模板残留、图数和摘要长度，最终仍要逐页看渲染图。

## 仓库结构

```text
proteus-8051-lab-report/
├─ SKILL.md                       # Agent 入口：何时用、硬约束、工作流、验收门
├─ README.md
├─ CHANGELOG.md
├─ LICENSE                        # MIT
├─ requirements.txt
├─ scripts/
│  ├─ win_gui.py                  # 单步 Windows Win32 GUI 驱动（SendInput + 截图）
│  ├─ win_batch.py                # v1.2.1 批量执行器：紧凑结果、保存轮询、guard 安全闸
│  └─ audit_report.py             # DOCX / PDF 机械预检（python-docx / PyMuPDF）
├─ references/
│  ├─ fast-gui-playbook.md        # 批量 GUI 分层、预算、历史实测与事故复盘
│  ├─ troubleshooting.md          # 保存 / 恢复 / 弹窗 / 连线 / 报告版式排错
│  ├─ report-layout.md            # 报告版式与分页验收
│  └─ worked-example-at89c51-int0.md  # AT89C51 外部中断回归样例
├─ evals/test-prompts.md          # 触发边界、速度回归、安全回归用例
├─ examples/readonly_plan.json    # 不发送任何鼠标键盘的只读批量示例
└─ dist/proteus-8051-lab-report.skill  # 可传输的打包副本（ZIP 容器，含顶层同名目录）
```

## 环境要求

- Windows 10 / 11 x64 桌面会话（工具基于 Win32 `SendInput`、窗口枚举和屏幕截图）。
- Proteus 8 Professional / ISIS（真实回归环境为 8.8 SP1；其它版本先标定界面）。
- Python 3.10+ 64 位，带 Tk。运行脚本依赖：

```powershell
python -m pip install -r requirements.txt
```

- `Pillow`：截图、像素差、落位计数；`python-docx`：报告预检；`PyMuPDF`：可选 PDF 页数 / 文本预检。
- 一个会读取 `SKILL.md` 并按说明调用脚本的 Agent 环境。仓库根目录本身就是 `proteus-8051-lab-report` 技能目录。

## 安装为本地技能

### 从 GitHub 克隆

```powershell
$skills = Join-Path $env:USERPROFILE ".agents\skills"
New-Item -ItemType Directory -Force $skills | Out-Null
git clone https://github.com/43456-awa/proteus-8051-lab-report.git (Join-Path $skills "proteus-8051-lab-report")
python -m pip install -r (Join-Path $skills "proteus-8051-lab-report\requirements.txt")
```

如果该目录已经存在，先备份或移走，或进入该目录 `git pull` 更新。将同样的目录放到你的 Agent 所读取的 skills 根目录即可；`SKILL.md` 提供名称与触发描述。

### 使用打包副本

从 [Releases](https://github.com/43456-awa/proteus-8051-lab-report/releases) 下载 `proteus-8051-lab-report.skill`，它也是仓库 `dist/` 中的文件。`.skill` 是带顶层 `proteus-8051-lab-report/` 目录的 ZIP 容器，可在 skills 目录解压，或交给支持该格式的 Agent 导入。

## 快速开始

下面的命令不会发送鼠标或键盘输入：

```powershell
python scripts/win_batch.py --selftest
python scripts/win_batch.py examples/readonly_plan.json
python scripts/audit_report.py --help
```

`--selftest` 应输出 `"version": "1.2.1"` 与 11 项离线测试，其中包含 `guard_unexpected_abort` 和 `guard_allows_declared_dialog`。一个带安全闸的批量计划骨架：

```json
{
  "guard": true,
  "allowed_dialogs": ["Save Proteus Project File"],
  "error_screenshot": "guard_error.png",
  "steps": [
    {"op": "note", "text": "先读这张计划，再确认窗口与坐标"},
    {"op": "file", "path": "your_project.pdsprj", "hash": true}
  ]
}
```

真正发送输入时显式加 `--allow-system-input --out result.json`。只应在已确认属于本次任务、坐标已标定的桌面上使用；`--dry-run` 只校验计划，不执行截图或输入。实际使用由 Agent 按 `SKILL.md` 先读题、保存原件、分阶段确认再运行。

## 报告预检示例

```powershell
python scripts/audit_report.py report.docx --pdf report.pdf --expected-images 5 --min-summary-chars 200 --require "实验目的" --forbid "旧模板残留"
```

参数名可用 `--help` 查看；该预检是最后一道机械检查，不能替代逐页查看渲染结果，也不能证明仿真数据真实——真实性由工程与原始观测链决定。

## 安全边界

- 本工具会发送**真实的系统级鼠标和键盘事件**，不是沙盒输入。只在获授权的桌面、项目和会话中使用；先备份。
- 不要在计划、截图、报告、Issue 或提交中放入令牌、密码或其它秘密。本仓库已移除作者的文章路径；发布包不含凭据。
- `--selftest`、`--dry-run` 不驱动桌面；只有显式 `--allow-system-input` 的真实计划才会。
- 遇到未声明弹窗、画面无变化、磁盘哈希不变：停止加码点击，先保留状态并读取证据截图 / 文件状态。
- `guard` 是安全保护不是万能识别；模态窗标题变化、非 Proteus 进程、UAC 提权窗口、坐标错位等仍要人工 / Agent 阶段核验。

## 实测记录与诚实声明

- 本技能来自真实的 Proteus 实验交付与多轮故障复盘，详细时间线和失败案例见 `references/fast-gui-playbook.md` 与 `references/troubleshooting.md`。
- v1.1 的真实基线：一轮 15.07 分钟、24 个独立计划 / 321 步，工具内部约 152 秒，模型批间等待约 737 秒。v1.2 针对过细回合做批处理升级。
- v1.2.1 的改进是**安全性和可验证性**：意外弹窗立即停止并截图、保存需核对磁盘字节、恢复备份需校验并重开。该轮实际交付发生多次恢复与重测，因此仓库不宣称一个干净的提速倍率。
- Proteus 是商业软件，本仓库不包含 Proteus、固件、学校模板或任何真实课程提交；只包含可复用的技能说明与脚本。

## 贡献

欢迎提交 Issue / PR：新的实验类型、不同 Proteus 版本 UI 标定、跨分辨率坐标适配、额外报告检查规则。请附带脱敏后的复现步骤；不要上传令牌、真实姓名学号或未授权材料。

## License

[MIT](LICENSE) © 2026 43456-awa
