# Stage 6.30 交付索引

- 版本：`fundana:1.5.0`（image `sha256:9dcc9b9c2f1119c0b770f8964ed66bd0008c4c6ba2b1936acf7d5f18cba76cf6`）
- 部署提交：`c169557a06b317af93df23bc2401354acb4a625c`（`ec7c284..c169557`：`3b409eb` 功能 → `538976e` → `1b5a1a1` → `c169557`）
- CI：`49852419610`（success；image 两 job 默认跳过）；前序 `49838550224` 成功
- 指标契约：`fundana-risk-2026.12.6`（tail `fundana-tail-2026.12.6`，forward `forward-observe-2026.12.6`）
- 正式发布：Gen104（冻结 12.3；12.6 待覆盖达标后的自然发布）
- 恢复点：`backups/20261216T235245-pre-1.5.0`（valid/protected，Gen104）

## 文件

| 文件 | 说明 |
|---|---|
| `audit_report.md` | 本轮审计与交付报告 |
| `findings_closure_matrix.md` | 计划项闭环矩阵 |
| `production_acceptance_log.md` | 生产时间线 |
| `next_phase_plan.md` | Stage 6.31 计划 |
| `source_test_results.json` | 测试/CI/生产验收摘要 |
| `production_facts_stage630.json` | 部署/备份/layers/日更/报告事实 |
| `ui_screenshots_stage630_deployed.zip` | 10 张生产截图 + checks/facts/index（1,208,918 字节，sha256 `ce709442…b21efc9b12`） |
| `code_review_stage630.zip` | diff（ec7c284..c169557）、关键源文件、生产 checks（285,395 字节，sha256 `fff7bbff…a810f2915786`） |

## 验收摘要

- 28/28 生产检查通过，10 截图，0 pageerror。
- 候选分层：稳健 正式 3 / 合格 12 / 未展示 9 / 折叠 4 / 持仓待核 101 / 接近门槛 623；增强 1 / 1 / 0 / 0 / 17 / 66。
- 增强观察池 36 / 66（仅差一项），说明与列名纠正。
- 收益：006934 5 年 15.652089%、009284 3/5 年 10.771007%/14.711921%（与独立复算一致）；000465 5 年 18.112832%（降级）。
- 自然快照：00:32 daily 真实写 12-16 NAV 7849 行；严格覆盖 96.6742%（差 27）→ controlled_skip（未降门槛）。
