# Stage 6.40 交付索引（1.8.12 收尾）

- 版本：`1.8.12`；镜像 `fundana:1.8.12`（image `sha256:90472a7b79412c51ab437c9db1d02b1e097850221bd5d5daad2c8b5d9a597d72`，GIT_SHA `c120fb8`，tag `v1.8.12`）；基线 1.8.11/1.8.8 保留回滚
- 正式榜单：**Gen120** `9cc7f33780c94fe8b3d6c6d234928125`（run `20261222T200052-screen-3eedde`，context `6383ec7ea2a24c40bc4a9563b19b0a5d`，nav/metric 2026-12-21；单一表现榜 **711 只**，无候选分层）
- 迁移：无；schema 0083 / healthz 100 表；`verify --db` 739 文件 `ok=true`；api/scheduler healthy
- 测试：镜像 **2,261 tests OK（skipped=13）**；本地全量 2288 tests OK（skipped=13，321.84s）；`tests/test_stage640.py` 10 项
- 验收：**21/21 checks**、7 张 1440/390 截图、0 pageerror（`audit/ui/stage640/deployed/`）
- 日报：`20261222T200038-daily-19cdfc#r2` 绑定 Gen120，`债券基金表现榜 +705/-8`
- Gen120 固定 cohort：`20261222T200052-screen-3eedde`，正式 711 + control_style 1,446 + control_risk 2,133 = 4,290（同日修订）
- CI：run `51073553604` success；tag `v1.8.12` peeled `c120fb8`

## 文件清单

| 文件 | 说明 | 字节 | sha256 |
|---|---|---:|---|
| `audit_report.md` | Stage 6.40 综合审计、重构与补证报告 | 24509 | `a94ec6841c26efd3e938ff218498f352540cce66d0f1fd45d2110e7e79bff602` |
| `findings_closure_matrix.md` | 去分层单名单与补证闭环矩阵 | 12059 | `e9d81c1fdbd3926e3fc025a795134c398a8105b4a6ecbec2b850091c0eac9822` |
| `next_phase_plan.md` | Stage 6.41 下一步计划 | 5629 | `33f3b6ead32e736d2d7928ccaac6425740f7fab48d30484713dd4b34a0428bd0` |
| `production_acceptance_log.md` | Gen120 生产验收与补证日志 | 13090 | `70ee0bb5e0acd630d7cf051aff2739c605840f3f854eb1be45993efdc94c8598` |
| `production_facts_stage640.json` | Gen120/规则/测试/恢复点/CI/补证事实 | 51805 | `cf6cf94cb611d57dbae90eb01a61636bc477ce558b91224a265129eb82de6c48` |
| `source_test_results.json` | 测试、UI、CI 与回放/前瞻/PIT 摘要 | 5571 | `b3c06da4883fc1dd367437b9a7c55d86fcd93c0d30458f0667b624e2b6812154` |
| `ui_screenshots_stage640_deployed.zip` | 7 张 1440/390 截图 + checks/facts/index + CSV | 988261 | `ccddaf4854086017b0b89f3c55c9cadae1c0c586a425553af874563c863d5c9f` |
| `code_review_stage640.zip` | dc705e7..c120fb8 源码 diff、部署文件与补证脚本 | 5260427 | `d64d4ca5a461624695b9f0f267ba6e65c68be7da666df12dcef5e59d3da42301` |

## 关键结论

- 用户侧只有一张 **债券基金表现榜**：同一截止日三年复权年化 >0、达到同类中位数、三年最大回撤不超过本类冻结上限；同基金固定规则只留一个代表份额。
- 旧候选分层、规模/费率/经理/持仓硬门、动态分位、公司配额、Top10/核心/增强/观察/待核等不再进入新发布的用户名单；历史 Gen118 及之前保持原样。
- 当前数据：可投池 8,748 → 可比较代表 2,157 → 入选 **711**（可转债59 / 信用28 / 指数74 / 一级33 / 纯债266 / 利率29 / 二级115 / 中短债107）。
- 补证：Gen112/115/116/118 冻结回放 714/710/710/711，Gen118 与 Gen120 生产 711 逐只一致；时间留出对照未显示新规则跑赢同类等权或旧正式榜（季度 365 日 −0.776pp、冻结发布 5/10/20 日新−旧正式 −0.077/−0.130/−0.028pp，至 12-21 +0.006pp），不构成预测能力证据。
- Gen120 日报绑定与单一榜单变更行、旧 `run_id` 深链 Gen118 增强榜 #2、旧 revision sha、严格 PIT 边界（`computed_at` 空 0；事件 `announced_at` 仅 8/16,877）均已留证。
- 追加补证：Gen120 固定 forward cohort（711 正式 + 1,446 控制组 + 2,133 风险邻居）；12 家族逐家族证据（全部维持 unknown）；Gen116/118/120 字段级 PIT 影子；压力复投 31 只/89 窗口（2 只 ok→watch）；Windows restore 冒号文件端到端验证；Q1/Q2 当前 raw_missing=0。
- 未完成保持：P1-B 成熟前瞻、2027 沪深交易所休市通知（截至 12-22 未发布）、自然调度 3/3（下一窗口 22:50）、12 家族发行人级明细、严格 PIT current-only 字段/事件公告可见时间、更早季度逐键 SHA 修复。
- 1.8.12：旧 run_id 深链页头显示「增强债榜 #2 + 历史快照」，与决策快照一致（UX-18 关闭）。

详见 `audit_report.md`、`findings_closure_matrix.md`、`production_acceptance_log.md`、`next_phase_plan.md` 与 `production_facts_stage640.json`。
