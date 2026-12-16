# Stage 6.29 交付索引

- 版本：`fundana:1.4.0`（image `sha256:59295c27d73269c33488ac1f625a49973d5788a5858c5d27ce1552e3abeb3246`）
- 部署提交：`93b6fcd5be7378df1dec7ea40a814c3ee9b1ee64`（`2039775..93b6fcd`：`76fdefd` 功能 → `776f8c1` 版本 1.4.0 → `93b6fcd` 日报阻塞原因优先级）
- CI：`49825648746`（93b6fcd，backend/browser/frontend-static success；image 两 job 默认手动跳过）；前序 `49813826591`（776f8c1）、`49813417505`（76fdefd）均 success
- 当前指标契约：`fundana-risk-2026.12.5`（tail `fundana-tail-2026.12.5`，forward `forward-observe-2026.12.5`）
- 当前正式发布：Gen104 `31882e6c538642bc9c188132cf53e01e`（冻结 `fundana-risk-2026.12.3`，本轮未改写）
- 恢复点：`backups/20261216T215559-pre-1.4.0`（Gen104，valid/protected/含 raw，recovery_point `4b7cb6dac8798c860462d4359cc3e549`）

## 文件清单

| 文件 | 说明 |
|---|---|
| `audit_report.md` | 本轮审计与交付报告（含修复细节、生产数据、限制与风险） |
| `findings_closure_matrix.md` | Stage 6.28 发现闭环矩阵 + 本轮新发现 |
| `production_acceptance_log.md` | 生产时间线（备份/部署/缺口修复/重算/自然 daily/报告修订/capture） |
| `next_phase_plan.md` | Stage 6.30 计划（按本轮最新证据重新排序） |
| `source_test_results.json` | 测试与 CI 结果、生产 checks 摘要 |
| `production_facts_stage629.json` | 部署/备份/数据修复/CI 事实汇总 |
| `ui_screenshots_stage629_deployed.zip` | 10 张生产截图 + `checks.json` / `facts.json` / `screenshot_index.json`（971,298 字节，sha256 `9039fe35…f8a1aaf9f3`） |
| `code_review_stage629.zip` | 代码 diff（2039775..93b6fcd）、变更文件清单、关键源文件、生产 checks（260,697 字节，sha256 `ab6daf0f…8b3af041`） |

原始证据目录：`audit/ui/stage629/deployed/`（截图/checks/facts）、`audit/2026-12-api-audit/stage629/capture_stage629.cjs`（生产验收脚本）。

## 生产验收摘要

- 27/27 检查通过，0 pageerror，10 张截图（`audit/ui/stage629/deployed/checks.json`）。
- 收益：010803 3/5 年 10.0164%/16.0417%、472007 5 年 17.2482%、008875 3/5 年 10.0033%/15.9421%（与公开分红独立复算一致）；161626 −2.6597%、720002 −14.5048% 保持降级；159110 +2.4651%；013835 三周期不出数。
- 降级窗口：3,851 条 / 1,366 只 → 206 条 / 33 只。
- 榜单排序：观察榜按近1年收益降序首行 000465（8.81%），99 行 0 逆序；CSV 首行 000465。
- 联动：首页「本期退出 7」→ 自动筛选展开 7 行；「合格但未展示 13」→ 13 行；自选「本期有变化 1」→ 1 行（刷新保持）；CSV 5/1/1/1；跟踪榜「回归」。
- 缺口：6 只重点基金 2026-11-17 + 019161 2023-10-11，共 7 行 `provider_dated`（dj_nav）；11-17 342→348 行。
- 日报 r9：daily=`20261216T225000-daily-1216d5`、修订运行=`20261216T225712-report_fix-a8aab3`；计数 8,924 / 8,027 / 7,378 / 6,925 / 453；阻塞原因 `unverified_snapshot_label`。
- 未完成：22:50 自然 daily 仍 controlled_skip（snapshot_guard），12.5 尚未进入新 publication；其余见 `audit_report.md` 第 11 节。
