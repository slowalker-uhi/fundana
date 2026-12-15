# Fundana 当前 Session 断点（工作文件，不是第六份审计报告）

- 更新时间：2026-12-15 10:12 +08:00
- 阶段：Stage 6.22（接管中，未升版）
- 当前任务：§4.1 独立发布 hold + 恢复 scheduler 采集；随后 §4.2 / §6 / §5 / §7 / §8 / §9 / §10
- 实际本地 HEAD / remote main / 未提交改动：`b1aa72e` / `b1aa72e` / 开工时工作树干净；本会话新增改动见下「本会话已改」
- 当前生产 image ID / build SHA / schema / publication / nav & metric 日期：
  - image `sha256:60d61e42add3ecf2a030afbd7e42fb83b3fa541b5b459d4637aa4fb78b23ac95`（fundana:1.0.33），build SHA `e6e0728`
  - schema 0080（`schema_migration` 80 行），nav/metric 2026-12-11
  - publication gen102 `414f6da355584fa7be935d61eb20e5ff`，run `20261212T225733-screen-d8fcf4`，formula `fundana-risk-2026.12.1`
- scheduler / publish_hold / 实际在途任务 / 锁状态：
  - `fundana-scheduler` 容器 exited(0)，FinishedAt 2026-12-14T16:16:35+08（本会话尚未重启）
  - **publish_hold 之前不存在**（无表、无持久状态）；发布暂停此前只靠“停 scheduler 容器”
  - `daily_lock` 已 released（owner `e1d7ab97c50c:1:000ca025`，run `20261214T170733-daily-29653b`，fence 31）
  - 遗留 2 条 `running` run（`20261214T171531-screen-d5393b`、`20261214T170634-screen-bf8b66`）无 run_stage、心跳停 17:15
  - 真实漏跑窗口：2026-12-14 22:50、2026-12-15 07:30（停机所致，不是受控 skip）
- 当前有效恢复点及保护范围：
  - `backups/20261214T161637-pre-1.0.33` 9167.35MB，manifest 有，含 raw/reports/state，PROTECTED
  - 另有 12 个含 PROTECTED 的历史包；13 个 PROTECTED 目录
- 已完成且有证据（本会话实际核验）：
  - Git/CI/Release/镜像/tag：tag `v1.0.33`→`e6e0728`，release prerelease，run 49242325897 五 job success
  - 生产只读库：publication 101 行、gen102；`fund_metric_daily` 618,428 行、三契约并存（11.6/12.1/12.2，12-11 日 62,265 行为 12.2 单日全量）
  - CI 已含「同一候选镜像内全量回归」step（ci.yml L311）
- 已修改但待验证（本会话）：
  - 新增 `fundana/migrations/0081_publish_hold.sql`（publish_hold + publish_hold_event）
  - 新增 `fundana/publish/hold.py`（status/activate/release/enforce/events/blocked_attempts，`PublicationHeld`）
  - 待接：`publish/commit.py` 闸门、`daily.py` hold 分支与独立任务继续、CLI 命令、API 端点、测试、迁移生产执行
- 未开始或明确阻断：§4.2 逐约束持仓证据、§6 日表唯一契约与 RATIO-02 回退、§5 经济事件/指纹/快照、§7 份额/费用/前瞻、§8 PC UI、§9 F129/恢复/云端回归、§10 报告与截图
- 当前 CI run / artifact / 测试实际结果：本会话尚未触发新 run；旧 `.ci-artifacts`/`.ci-image` 为 12-13 21:xx 残留
- 重要证据路径及 hash（不附全文）：见 `audit/reports/`（上轮 6.21）与 `backups/20261214T161637-pre-1.0.33/manifest.json`
- 下一步可执行操作及前置安全条件：
  1. 完成 0081 接线与专项测试（本地，不动生产）
  2. 生产执行前建新保护点 → 显式迁移 0081 → 部署 1.0.34 → 启动 scheduler（hold 生效、采集继续）
  3. hold 期间只允许采集/指标/备份/前瞻刷新，禁止新 publication/指针变更
- 最终五报告及截图交付进度：未开始（原地更新 `audit/reports/` 五份 + `ui_screenshots_stage622_deployed.zip`）
