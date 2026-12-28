# Changelog

本项目遵循技能版本号；历史测量方法与边界保留在 `references/fast-gui-playbook.md`。

## v1.2.1 — 2026-12-21

### Added

- `win_batch.py` 计划级 `guard`、`allowed_dialogs`、`error_screenshot`：每个输入动作后检查未声明窗口；出现时抛出 `GuardError`、保存 DPI-aware 截图并停止剩余步骤。
- 离线回归测试 `guard_unexpected_abort`、`guard_allows_declared_dialog`。

### Changed

- 文档补充 v1.2.1 真实事故复盘、保存 / 恢复 / 引脚错位的止损规则与回归提示词。
- `audit_report.py` 去掉宿主专用 `D:\pylibs` 路径，改用可选环境变量 `PROTEUS_SKILL_EXTRA_PATHS`。
- 打包文档去掉本机实验路径与用户目录；无功能相关的个人信息。

### Notes

- 本轮不报告新的端到端提速倍率；安全闸与离线自检通过，不等于任何硬件 / 任何版本的 UI 自动化完全可靠。

## v1.2 — 2026-12-21

- `win_batch.py`：紧凑 stdout（`--out` 保留完整步骤）、`save` 的 mtime/size 轮询重试、`wait_change`、`file` 只读状态、`wait_stable`、`shot(compare_to)`、默认最大化 `focus`。
- 工作法：普通批次至少 8 个真实动作或一个完整收尾，禁止单次 focus / 单次保存 / 停仿真补批这类碎回合。
- 仍须逐阶段读证据；历史 v1.1 的 24 批 / 82% 批间等待是实测基线，不是本版性能保证。

## v1.1 及以前

- 从逐动作驱动升级为单进程批量 GUI 驱动；记录完整实测量化、计划 / 结果证据与失败案例。早期版本的真实数据与限制见手册。
