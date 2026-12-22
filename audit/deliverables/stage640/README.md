# Stage 6.40 交付索引（1.8.11 收尾）

- 版本：`1.8.11`；镜像 `fundana:1.8.11`（image `sha256:3fcad32b21009bfaf621dd3e368ff8ce036b66edee830cd7937345ce699f6501`，GIT_SHA `2b5c5ef`，tag `v1.8.11`）；基线 1.8.10/1.8.8 保留回滚
- 正式榜单：**Gen120** `9cc7f33780c94fe8b3d6c6d234928125`（run `20261222T200052-screen-3eedde`，context `6383ec7ea2a24c40bc4a9563b19b0a5d`，nav/metric 2026-12-21；单一表现榜 **711 只**，无候选分层）
- 迁移：无；schema 0083 / healthz 100 表；`verify --db` 739 文件 `ok=true`；api/scheduler healthy
- 测试：镜像 **2,261 tests OK（skipped=13）**；本地全量 2288 tests OK（skipped=13，324.63s）；`tests/test_stage640.py` 10 项
- 验收：**21/21 checks**、7 张 1440/390 截图、0 pageerror（`audit/ui/stage640/deployed/`）
- 日报：`20261222T200038-daily-19cdfc#r2` 绑定 Gen120，`债券基金表现榜 +705/-8`
- Gen120 固定 cohort：`20261222T200052-screen-3eedde`，正式 711 + control_style 1,446 + control_risk 2,133 = 4,290（同日修订）
- CI：run `51068441091` success；tag `v1.8.11` peeled `2b5c5ef`

## 文件清单

| 文件 | 说明 | 字节 | sha256 |
|---|---|---:|---|
| `audit_report.md` | Stage 6.40 综合审计、重构与补证报告 | 23451 | `1807192dea40963b61e3ea5f75b8fe9e0fb9941b57ed0de4339025bf22bc34e7` |
| `findings_closure_matrix.md` | 去分层单名单与补证闭环矩阵 | 11078 | `317a1ee092f519ff82eda65883ac6a09f9191142a7351ad06a4cc97dfc0e87f0` |
| `next_phase_plan.md` | Stage 6.41 下一步计划 | 5412 | `dd818899ffcbfb2fab2c39ad21e17fd309405684cc281ba27d7d627bc43e6dcb` |
| `production_acceptance_log.md` | Gen120 生产验收与补证日志 | 11370 | `65b62ef429e32b6f7721b73e4fb314ff082973dfaf7ce09dffcd6e5433fdcae2` |
| `production_facts_stage640.json` | Gen120/规则/测试/恢复点/CI/补证事实 | 47770 | `fefe3d0044ce48ceb5b9c8bd9f3d09ceb4b5f1d784a845cde88112b7342b830e` |
| `source_test_results.json` | 测试、UI、CI 与回放/前瞻/PIT 摘要 | 3765 | `52b4273e4210e2d7b6645eb95432f3a8424d3ba0fe595da9e1d34a37b133a327` |
| `ui_screenshots_stage640_deployed.zip` | 7 张 1440/390 截图 + checks/facts/index + CSV | 952024 | `0b931c6dbb8ac1835e4bb5bb2d297af1080b3d3659fbf8607b051e3362e29ee6` |
| `code_review_stage640.zip` | dc705e7..2b5c5ef 源码 diff、部署文件与补证脚本 | 3453763 | `47d3c4bb711d9b85564ebb2ec463e56adcb5f83d861a8bfcb2b84186c8202975` |

## 关键结论

- 用户侧只有一张 **债券基金表现榜**：同一截止日三年复权年化 >0、达到同类中位数、三年最大回撤不超过本类冻结上限；同基金固定规则只留一个代表份额。
- 旧候选分层、规模/费率/经理/持仓硬门、动态分位、公司配额、Top10/核心/增强/观察/待核等不再进入新发布的用户名单；历史 Gen118 及之前保持原样。
- 当前数据：可投池 8,748 → 可比较代表 2,157 → 入选 **711**（可转债59 / 信用28 / 指数74 / 一级33 / 纯债266 / 利率29 / 二级115 / 中短债107）。
- 补证：Gen112/115/116/118 冻结回放 714/710/710/711，Gen118 与 Gen120 生产 711 逐只一致；时间留出对照未显示新规则跑赢同类等权或旧正式榜（季度 365 日 −0.776pp、冻结发布 5/10/20 日新−旧正式 −0.077/−0.130/−0.028pp，至 12-21 +0.006pp），不构成预测能力证据。
- Gen120 日报绑定与单一榜单变更行、旧 `run_id` 深链 Gen118 增强榜 #2、旧 revision sha、严格 PIT 边界（`computed_at` 空 0；事件 `announced_at` 仅 8/16,877）均已留证。
- 追加补证：Gen120 固定 forward cohort（711 正式 + 1,446 控制组 + 2,133 风险邻居）；12 家族逐家族证据（全部维持 unknown）；Gen116/118/120 字段级 PIT 影子；压力复投 31 只/89 窗口（2 只 ok→watch）；Windows restore 冒号文件端到端验证；Q1/Q2 当前 raw_missing=0。
- 未完成保持：P1-B 成熟前瞻、2027 沪深交易所休市通知（截至 12-22 未发布）、自然调度 3/3（下一窗口 22:50）、12 家族发行人级明细、严格 PIT current-only 字段/事件公告可见时间、UX-18、更早季度巡检。

详见 `audit_report.md`、`findings_closure_matrix.md`、`production_acceptance_log.md`、`next_phase_plan.md` 与 `production_facts_stage640.json`。
