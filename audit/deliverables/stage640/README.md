# Stage 6.40 交付索引（1.8.8）

- 版本：`1.8.8`；镜像 `fundana:1.8.8`（image `sha256:221974c7896e623f5b327ba7c370dd57d99e5b5745d483a3f5466fb847ecb16a`，GIT_SHA `f74e6e1`，tag `v1.8.8`）
- 正式榜单：**Gen120** `9cc7f33780c94fe8b3d6c6d234928125`（run `20261222T200052-screen-3eedde`，context `6383ec7ea2a24c40bc4a9563b19b0a5d`，nav/metric 2026-12-21；单一表现榜 **711 只**，无候选分层）
- 迁移：无；schema 0083 / healthz 100 表；`verify --db` 739 文件 `ok=true`；api/scheduler healthy
- 测试：本地 **2,284 tests OK（skipped=13，300.424s）**；镜像 **2,257 tests OK（skipped=13，315.291s）**；`tests/test_stage640.py` 6 项
- 验收：**18/18 checks**、5 张 1440/390 截图、0 pageerror（`audit/ui/stage640/deployed/`）
- CI：run `51053756085` success；artifact `browser-artifacts` 655,431 字节 `sha256:edd09b89…`

## 文件清单

| 文件 | 说明 | 字节 | sha256 |
|---|---|---:|---|
| `audit_report.md` | Stage 6.40 综合审计与重构实施报告 | 8562 | `0c9ef666bffc42386bbe9268595f55a5af656e01a21c7f500bce629f1ca5171d` |
| `findings_closure_matrix.md` | 去分层单名单闭环矩阵 | 4114 | `8727fa0d179e4991380bc290b98749eb67ea68baf7034704322bf0528fc6d11e` |
| `next_phase_plan.md` | Stage 6.41 下一步计划 | 3536 | `d627810b3b2fdfb81327835f1daae82d80f6da59717b9cd598797acab5d5e3fc` |
| `production_acceptance_log.md` | Gen120 生产验收日志 | 5370 | `7a96f9032b0b92c5205bd6f468dcfb3bf821a38e2a2b87c71f653912ac26041d` |
| `production_facts_stage640.json` | Gen120/规则/测试/恢复点/CI 事实 | 6926 | `7f54aef68dfe2ff0b7b129380afe5166487da11ef0095530465b97a628936dbc` |
| `source_test_results.json` | 测试、UI、CI 与回放摘要 | 1529 | `a3aacf7b8ee61e16a894073c8e65ecb1b9c8d93d393d548e33b002cd649147fc` |
| `ui_screenshots_stage640_deployed.zip` | 5 张 1440/390 截图 + checks/facts/index + CSV | 681760 | `a342da89f352d69a0e89587d9e856967c540eeccd1275eb8f2c554c33a2fa8eb` |
| `code_review_stage640.zip` | dc705e7..f74e6e1 源码 diff 与部署提交文件 | 443925 | `8224a667fd254ff529699703f189b04ee51be9380c472f9904e05990616536ed` |

## 关键结论

- 用户侧只有一张 **债券基金表现榜**：同一截止日三年复权年化 >0、达到同类中位数、三年最大回撤不超过本类冻结上限；同基金固定规则只留一个代表份额。
- 旧候选分层、规模/费率/经理/持仓硬门、动态分位、公司配额、Top10/核心/增强/观察/待核等不再进入新发布的用户名单；历史 Gen118 及之前保持原样。
- 当前数据：可投池 8,748 → 可比较代表 2,157 → 入选 **711**（可转债59 / 信用28 / 指数74 / 一级33 / 纯债266 / 利率29 / 二级115 / 中短债107）。
- 生产入口 `/#/rankings` 与 `/api/v1/performance/ranking`；支持搜索、类型、排序、详情证据、对比、自选、CSV，390 首屏可见候选行。
- 未完成保持：P1-B 样本外/前瞻、12 待核家族补证、严格 PIT 逐字段、压力复投扩展、2027 日历、自然调度 3/3、Windows restore 冒号文件名等；不影响本轮按可核验净值重筛。

详见 `audit_report.md`、`findings_closure_matrix.md`、`production_acceptance_log.md`、`next_phase_plan.md` 与 `production_facts_stage640.json`。
