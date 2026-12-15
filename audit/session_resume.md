# Fundana 当前 Session 断点（工作文件，不是第六份审计报告）

- 更新时间：2026-12-15 12:00 +08:00
- 阶段：Stage 6.22 第一批（已完成代码/隔离验证/部署/观察，报告已原地更新）
- 实际本地 HEAD / remote main：`67de3bd`（+ 本批报告提交，见 git log）
- 当前生产：
  - `fundana:1.0.34`（sha256:8715b6a1b264b1a93d8b48e96407983874bcc398c09cb282fd0c8ea2d684c394，GIT_SHA 67de3bd），api healthy，tables 98
  - schema **0081**（81 迁移，新增 publish_hold / publish_hold_event）
  - publication 仍 101 行 / gen **102** / `414f6da3…` / nav+metric 2026-12-11（本轮无新发布）
  - **publish_hold active**（set_at 2026-12-15T11:51:12+08:00，by stage6.22-lead）
  - scheduler 1.0.34 运行（07:30/22:50，catch-up 12h），11:51:19 触发 07:30 窗口
  - 首个 run `20261215T115120-daily-8235ea`：skipped / controlled_skip；
    nav_date=2026-12-14；full_88=7,793/8,746=89.10% 通过；**due_strict_97 unavailable(den=0)** → 阻断
  - 看门狗已回收 2 条遗留 running run（`20261214T171531-screen-d5393b`、`20261214T170634-screen-bf8b66`）为 abandoned
  - 11:53:44 起 scheduler 启动 daily 备份（`--label daily --include-raw`，hold 期间备份照常）
- 保护点：`backups/20261215T110431-pre-1.0.34`（9,853,968,279B，valid，PROTECTED，含 raw/reports/state，schema 0080，gen102；ledger point `8026d743185230539d1b0958e41c18fa`）
- 已提交代码（18d05ac→67de3bd 共 8 个）：hold(0081)、RATIO-02、逐约束持仓、1.0.34 版本、daily fetcher 修复、F-129 三态、holdings-review 分组
- 本批报告：五份原地更新（audit_report §0.0 + §31；source_test_results `stage622` + `current`；production_acceptance_log §36；findings_closure_matrix Stage 6.22 段；next_phase_plan 重写）
- 仍未完成（下一轮）：
  1. `due_strict_97` 在 12-14 变成 unavailable 的根因（义务池/生命周期证据）
  2. 161→2 逐基金归因（80 identity / 83 scope / 72 反事实 / L1–L10 全链）
  3. D-159 / D-160 / D-161 / D-119；F-146 / F-152 / F-153
  4. F-129 生产验证 + 一次匹配隔离恢复
  5. PC UI 状态与任务闭环 + `ui_screenshots_stage622_deployed.zip`
  6. hold 解除（需逐约束证据 + 日期证据 + 恢复点 + 全门通过后显式 release --evidence）
- 注意：
  - 备份命令必须同时挂 `-v fundana-reports:/app/reports:ro`，否则 reports_empty → 包被标 FAILED
  - 备份容器只读挂 var 时恢复点登记会失败，需在 api 容器内 verify+record
  - CI 的 `test_batch_e.LockTest.test_lease_beat_advances_without_background_thread` 偶发（1.1s 定时断言），rerun 可过，待后续改成确定性断言

## 2026-12-15 交付结构变更（用户指令 m01099）
- 每轮报告 + 截图 ZIP 统一放 `audit/deliverables/stage622/`（本轮：5 报告 + README + ZIP），`audit/reports/` 已移除。
- 旧轮次本地清除：`audit/ui/stage612..621`（含旧截图 ZIP）、`audit/ui/stage622`、旧报告草稿 `audit/2026-12-api-audit/stage65/_report_part*.md`。
- 保留：`audit/2026-12-api-audit/` 原始证据/探针脚本；`audit/ui/ci/` 工具。
- 约定已写入 AGENTS.md §7、README.md、ci.yml paths-ignore、test_ci_meta、.gitignore。
