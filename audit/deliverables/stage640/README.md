# Stage 6.40 交付索引（1.8.14 收尾）

- 版本：`1.8.14`；镜像 `fundana:1.8.14`（image `sha256:75a425b2c92a812ca99389d7c0f8f9d914eb35e5d6e4e03c2e976f1d24ec5105`，GIT_SHA `145a812`，tag `v1.8.14`）；基线 1.8.13/1.8.12/1.8.8 保留回滚
- 正式榜单：**Gen122** `057b68b1f1e4476091873e6b4320359c`（run `20261223T231123-screen-9318ce`，context `bf0c9e0d34190c4f163f31c1f41f420f`，nav/metric 2026-12-23；单一表现榜 **714 只**，无候选分层）；Gen121 `ac35099f4010488eabd319e4cc6b5cfa`（714 只）保留为历史 publication
- 迁移：无；schema 0083 / healthz 100 表；`verify --db` 742 文件 `ok=true`（generation 122）；api/scheduler healthy（1.8.14）
- 自然调度：2026-12-23 22:50 窗口（run `20261223T225000-daily-3d3b1a`，trigger=auto、force=False）成功；门禁 blocks=[]（warning 4 项），发布 Gen122（nav 2026-12-23，714 只）；应披露净值日连续计数 **3/3**（12-21/12-22/12-23）；下一窗口 2026-12-24 07:30
- forward：Gen120/Gen121/Gen122 cohort 各 8,628 条 not_ready / 0 matured；Gen122 cohort `20261223T231123-screen-9318ce`（members 4,299）由自然 daily 自动创建
- 测试：镜像 **2,271 tests OK（skipped=13，290.280s）**；本地全量 2290 tests OK（skipped=13，311.35s）；`tests/test_stage640.py` 15 项 + `DerivedCalendar2027Test` 5 项
- 验收：**21/21 checks**、7 张 1440/390 截图、0 pageerror（`audit/ui/stage640/deployed/`）
- 日报：`20261222T200038-daily-19cdfc#r2` 绑定 Gen120，`债券基金表现榜 +705/-8`
- Gen120 固定 cohort：`20261222T200052-screen-3eedde`，正式 711 + control_style 1,446 + control_risk 2,133 = 4,290（同日修订）
- CI：run `51219492912` success；tag `v1.8.14` peeled `145a812`；1.8.14 部署 2026-12-24 00:02（含 style-2026.12.4 + 2027 推导日历）

## 文件清单

| 文件 | 说明 | 字节 | sha256 |
|---|---|---:|---|
| `audit_report.md` | Stage 6.40 综合审计、重构与补证报告 | 32102 | `22039a023e0ed9703733b11db7c3acd672f2d88ad7ed8af4e5617f61fda4ce0d` |
| `findings_closure_matrix.md` | 去分层单名单与补证闭环矩阵 | 15656 | `dbd26fbbbe83599555cbff06c32c5f238b470c6d9729a90d1049bacdfa016fa6` |
| `next_phase_plan.md` | Stage 6.41 下一步计划 | 8049 | `d48fdf2f6ff67a4f76c3881f1d31d4753315c687c8022fbf75c76ac454fa654c` |
| `production_acceptance_log.md` | Gen120/Gen121/Gen122 生产验收、自然窗口、1.8.14 部署与补证日志 | 24753 | `756ef55fbdf11306bae2010097447dd6e5e23de16fd1ac2e69753fe89e58822e` |
| `production_facts_stage640.json` | Gen120/Gen121/Gen122、规则、测试、恢复点、CI、自然窗口与补证事实 | 239424 | `5242e9b819f5806f43233e67fbdf10a57d6460e1d55379da6fff3c4c481992f8` |
| `source_test_results.json` | 测试、UI、CI 与回放/前瞻/PIT 摘要 | 8901 | `948376254f1840b06e5ae1b10d6970e61810c5b4142ec35dba42791e7abd4544` |
| `ui_screenshots_stage640_deployed.zip` | 7 张 1440/390 截图 + checks/facts/index + CSV | 952885 | `96e692393ff14b9a103fe093a4bee202b8c91b4926388000e4db44a53433fc64` |
| `code_review_stage640.zip` | dc705e7..28f43ac 源码 diff、部署文件与补证脚本 | 9188953 | `5718872fc22897091fd2c84dda0952097d934726c312bd33b1081a7510bf9b33` |

## 关键结论

- 用户侧只有一张 **债券基金表现榜**：同一截止日三年复权年化 >0、达到同类中位数、三年最大回撤不超过本类冻结上限；同基金固定规则只留一个代表份额。
- 旧候选分层、规模/费率/经理/持仓硬门、动态分位、公司配额、Top10/核心/增强/观察/待核等不再进入新发布的用户名单；历史 Gen118 及之前保持原样。
- 当前数据（Gen122）：入选 **714**（可转债60 / 信用30 / 指数74 / 一级33 / 纯债266 / 利率28 / 二级116 / 中短债107）；Gen121/Gen120 基线 714/711 用于补证对照。
- 自然窗口与 2027 日历：2026-12-23 22:50 自然窗口成功（daily 22:50→23:14，post-publish 23:14:46），publish_precheck ok、门禁 blocks=[]，Gen122 committed 714（nav 2026-12-23）；自然调度 3/3 达成；2027 使用国务院通知+周末规则推导日历（state=derived、usable=true，2027-01-04 起门禁可用；2028 仍阻断）；官方通知自动复查已取消。
- 1.8.14 部署：2026-12-24 00:02 部署（style-2026.12.4 分类修复 + 2027 推导日历）；healthz 1.8.14/100 表、verify --db 742 文件 ok generation 122；Gen121 publication 与 style-2026.12.3 历史保留；style-2026.12.4 分类行将在下一 fuse run 生效。
- Gen121 入选 714 异常复核：1095 指标缺失 0、年化全部 >0、primary/confirmed 714、unconfirmed 0、metric_flags 空、无同族/同代码重复；唯一 gap>30 为 000497 731 天（2014→2016，3 年窗外）。
- 补证：Gen112/115/116/118 冻结回放 714/710/710/711，Gen118 与 Gen120 生产 711 逐只一致；时间留出对照未显示新规则跑赢同类等权或旧正式榜（季度 365 日 −0.776pp、冻结发布 5/10/20 日新−旧正式 −0.077/−0.130/−0.028pp，至 12-21 +0.006pp），不构成预测能力证据。
- Gen120 日报绑定与单一榜单变更行、旧 `run_id` 深链 Gen118 增强榜 #2、旧 revision sha、严格 PIT 边界（`computed_at` 空 0；事件 `announced_at` 仅 8/16,877）均已留证。
- 追加补证：Gen120 固定 forward cohort（711 正式 + 1,446 控制组 + 2,133 风险邻居）；12 家族逐家族证据（全部维持 unknown）；Gen116/118/120 字段级 PIT 影子；压力复投 31 只/89 窗口（2 只 ok→watch）；Windows restore 冒号文件端到端验证；Q1/Q2 当前 raw_missing=0。
- 未完成保持：P1-B 成熟前瞻、12 家族发行人级明细、严格 PIT current-only 字段/事件公告可见时间、2028 交易日历。
- 1.8.14：style-2026.12.4 分类修复 + 2027 推导日历；1.8.13：历史持仓重复 `bond_code` 聚合（97 键修复）；1.8.12 旧 run_id 深链历史快照徽章（UX-18 关闭）。

详见 `audit_report.md`、`findings_closure_matrix.md`、`production_acceptance_log.md`、`next_phase_plan.md` 与 `production_facts_stage640.json`。
