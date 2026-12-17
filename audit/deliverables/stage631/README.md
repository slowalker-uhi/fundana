# Stage 6.31 交付索引

- 版本：`fundana:1.6.0`（image `sha256:a5dbbbd65406d028338737074590281a739ac10cdde55f29ddd08c86110f88b9`）
- 部署提交：`96e566a40e2ff58b996350e52d29206fa6037361`
- 恢复点：`backups/20261217T083733-pre-1.6.0`（valid/protected/含 raw，10,750,992,665 字节，recovery_point `2182752883f34ae6d2799f60ffa16182`）
- 正式发布：Gen106 `2b9a08ee27fd4570b9a7a6e5494722b7`（`20261217T093410-screen-b11a9d`，12.6，nav/metric 2026-12-16）
- 覆盖：严格 7,785/7,998=97.3368%；全量 7,900/8,756=90.2238%

## 文件

| 文件 | 说明 |
|---|---|
| `audit_report.md` | 本轮审计与交付报告 |
| `findings_closure_matrix.md` | 闭环矩阵 |
| `production_acceptance_log.md` | 生产时间线 |
| `next_phase_plan.md` | Stage 6.32 计划 |
| `production_facts_stage631.json` | 发布/覆盖/分层/修复/备份事实 |
| `source_test_results.json` | 测试与 CI 摘要 |
| `ui_screenshots_stage631_deployed.zip` | 8 张生产截图 + checks/facts/index（929,818 字节，sha256 `be5349db27413bfff56704d8f23df4b8584b4f9068f5a2b54cbf3a4cd1389f5a`） |
| `code_review_stage631.zip` | diff（a0af735..96e566a）、关键源码、生产 checks（279,369 字节，sha256 `0add40d22e580c62034a11d9ce8bf48dc2100cf4b95a840091fa45f90bc29ded`） |

## 验收摘要

- 19/19 生产检查通过，8 截图，0 pageerror。
- 稳健榜正式 11 / 合格 11 / 未展示 0 / 折叠 3 / 持仓待核 102 / 持仓超限 2 / 接近门槛 594。
- 增强榜正式 0 / 持仓待核 15（含 010803）/ 接近门槛 64；未放宽证据门。
- 010803 2026Q3 持仓恢复为 5 行 45.41%；014257/015771 分类纠正为纯债。
- 53 只 ETF 补采后严格覆盖 97.3368%，发布 Gen105/106。
