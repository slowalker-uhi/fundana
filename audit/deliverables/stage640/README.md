# Stage 6.40 交付索引（1.8.13 收尾）

- 版本：`1.8.13`；镜像 `fundana:1.8.13`（image `sha256:9ec8a968017fa1083d3229f0f5514f8642040ceff9f0cfb887deecef04033fca`，GIT_SHA `28f43ac`，tag `v1.8.13`）；基线 1.8.12/1.8.8 保留回滚
- 正式榜单：**Gen121** `ac35099f4010488eabd319e4cc6b5cfa`（run `20261222T231153-screen-1e6bb1`，context `701272f456913cee3609318874ab2fdf`，nav/metric 2026-12-22；单一表现榜 **714 只**，无候选分层）；上一版 Gen120 `9cc7f33780c94fe8b3d6c6d234928125`（711 只）保留为历史 revision
- 迁移：无；schema 0083 / healthz 100 表；`verify --db` 742 文件 `ok=true`（generation 121）；api/scheduler healthy
- 自然调度：2026-12-22 22:50 窗口（run `20261222T225000-daily-cf6b9b`，trigger=auto、force=False）成功；门禁 blocks=[]（warning 4 项），发布 Gen121；应披露净值日连续计数 2/3；12-23 07:30 因 no_new_effective_date 受控跳过不计入，下一窗口 2026-12-23 22:50
- forward：Gen120 cohort `20261222T200052-screen-3eedde` 补评估 8,628 条 not_ready / 0 matured；Gen121 cohort `20261222T231153-screen-1e6bb1` 自动创建并记录 8,628 条 not_ready / 0 matured
- 测试：镜像 **2,263 tests OK（skipped=13，347.073s）**；本地全量 2290 tests OK（skipped=13，311.35s）；`tests/test_stage640.py` 12 项
- 验收：**21/21 checks**、7 张 1440/390 截图、0 pageerror（`audit/ui/stage640/deployed/`）
- 日报：`20261222T200038-daily-19cdfc#r2` 绑定 Gen120，`债券基金表现榜 +705/-8`
- Gen120 固定 cohort：`20261222T200052-screen-3eedde`，正式 711 + control_style 1,446 + control_risk 2,133 = 4,290（同日修订）
- CI：run `51080178742` success；tag `v1.8.13` peeled `28f43ac`

## 文件清单

| 文件 | 说明 | 字节 | sha256 |
|---|---|---:|---|
| `audit_report.md` | Stage 6.40 综合审计、重构与补证报告 | 30540 | `ec51e5bb6b616b2a5331026c003911afe89be5840b51a45faf80fb78f0b77638` |
| `findings_closure_matrix.md` | 去分层单名单与补证闭环矩阵 | 15104 | `e62503686b29ec80a93a5322bc6fc5a507cd19758b7b46f96ce01a37dff8de52` |
| `next_phase_plan.md` | Stage 6.41 下一步计划 | 8024 | `1e926cc94decdc6bdf0adf41e74922987d6fe8a39c193a3345a879d1a5515ef7` |
| `production_acceptance_log.md` | Gen120/Gen121 生产验收、22:50 自然窗口与补证日志 | 23113 | `70fcfcd4c624695bb5f7679fd4ce95c40b0e3ee397f7dc8ffcc590d7af2925e3` |
| `production_facts_stage640.json` | Gen120/Gen121、规则、测试、恢复点、CI、自然窗口与补证事实 | 235612 | `987890cac81b2ce271d9bcdd20fc5e390fd1385932c6e979c0f98a71ee5dc9e9` |
| `source_test_results.json` | 测试、UI、CI 与回放/前瞻/PIT 摘要 | 8902 | `153eef36487f6b35756f5c5af04884ffad0a039fc6f3c5259501e5f77815c1cd` |
| `ui_screenshots_stage640_deployed.zip` | 7 张 1440/390 截图 + checks/facts/index + CSV | 952885 | `96e692393ff14b9a103fe093a4bee202b8c91b4926388000e4db44a53433fc64` |
| `code_review_stage640.zip` | dc705e7..28f43ac 源码 diff、部署文件与补证脚本 | 7132253 | `992c7cb5deee40b2fa6f2ccf9d6daa2db5ad60a6dcc940114488c9ff1c17cf8b` |

## 关键结论

- 用户侧只有一张 **债券基金表现榜**：同一截止日三年复权年化 >0、达到同类中位数、三年最大回撤不超过本类冻结上限；同基金固定规则只留一个代表份额。
- 旧候选分层、规模/费率/经理/持仓硬门、动态分位、公司配额、Top10/核心/增强/观察/待核等不再进入新发布的用户名单；历史 Gen118 及之前保持原样。
- 当前数据（Gen121）：可投池 8,772（context 8,794）→ 入选 **714**（可转债59 / 信用30 / 指数74 / 一级33 / 纯债265 / 利率28 / 二级117 / 中短债108）；Gen120 基线 711 用于补证对照。
- 自然窗口与 2027 日历：2026-12-22 22:50 自然窗口成功（daily 22:50→23:15，post-publish 到 23:38），publish_precheck ok、门禁 blocks=[]，Gen121 committed 714；2027 官方休市通知仍未发布，已按用户决定启用国务院通知+周末规则推导日历（state=derived、usable=true，2027-01-04 起门禁可用；2028 仍阻断）。
- Gen121 入选 714 异常复核：1095 指标缺失 0、年化全部 >0、primary/confirmed 714、unconfirmed 0、metric_flags 空、无同族/同代码重复；唯一 gap>30 为 000497 731 天（2014→2016，3 年窗外）。
- 补证：Gen112/115/116/118 冻结回放 714/710/710/711，Gen118 与 Gen120 生产 711 逐只一致；时间留出对照未显示新规则跑赢同类等权或旧正式榜（季度 365 日 −0.776pp、冻结发布 5/10/20 日新−旧正式 −0.077/−0.130/−0.028pp，至 12-21 +0.006pp），不构成预测能力证据。
- Gen120 日报绑定与单一榜单变更行、旧 `run_id` 深链 Gen118 增强榜 #2、旧 revision sha、严格 PIT 边界（`computed_at` 空 0；事件 `announced_at` 仅 8/16,877）均已留证。
- 追加补证：Gen120 固定 forward cohort（711 正式 + 1,446 控制组 + 2,133 风险邻居）；12 家族逐家族证据（全部维持 unknown）；Gen116/118/120 字段级 PIT 影子；压力复投 31 只/89 窗口（2 只 ok→watch）；Windows restore 冒号文件端到端验证；Q1/Q2 当前 raw_missing=0。
- 未完成保持：P1-B 成熟前瞻、自然调度 3/3（2/3，12-23 07:30 受控跳过，下一窗口 12-23 22:50）、12 家族发行人级明细、严格 PIT current-only 字段/事件公告可见时间、2028 交易日历。
- 1.8.13：历史持仓重复 `bond_code` 聚合（97 键修复）；1.8.12 旧 run_id 深链历史快照徽章（UX-18 关闭）。

详见 `audit_report.md`、`findings_closure_matrix.md`、`production_acceptance_log.md`、`next_phase_plan.md` 与 `production_facts_stage640.json`。
