# Stage 6.40 交付索引（1.8.9 收尾）

- 版本：`1.8.9`；镜像 `fundana:1.8.9`（image `sha256:9869c007923249db7c5156865174b2370d775b9cb437ebf5512368b33e53461f`，GIT_SHA `da2968b`，tag `v1.8.9`）；基线 1.8.8 保留回滚
- 正式榜单：**Gen120** `9cc7f33780c94fe8b3d6c6d234928125`（run `20261222T200052-screen-3eedde`，context `6383ec7ea2a24c40bc4a9563b19b0a5d`，nav/metric 2026-12-21；单一表现榜 **711 只**，无候选分层）
- 迁移：无；schema 0083 / healthz 100 表；`verify --db` 739 文件 `ok=true`；api/scheduler healthy
- 测试：镜像 **2,259 tests OK（skipped=13，293.318s）**；本地全量 2286 tests OK（skipped=13，301.47s）；`tests/test_stage640.py` 8 项
- 验收：**21/21 checks**、7 张 1440/390 截图、0 pageerror（`audit/ui/stage640/deployed/`）
- 日报：`20261222T200038-daily-19cdfc#r2` 绑定 Gen120，`债券基金表现榜 +705/-8`
- CI：run `51062845071` success；中间失败记录保留；tag `v1.8.9` peeled `da2968b`

## 文件清单

| 文件 | 说明 | 字节 | sha256 |
|---|---|---:|---|
| `audit_report.md` | Stage 6.40 综合审计、重构与补证报告 | 19606 | `eb69435ef29291c490d7640788246bc2aa83b43f23af40ec04d92f889dd390dc` |
| `findings_closure_matrix.md` | 去分层单名单与补证闭环矩阵 | 7883 | `a27ff2d9f810abf81c8fe8fd9fce17bb4c00f46933f89f8eb32646ffb9dc1239` |
| `next_phase_plan.md` | Stage 6.41 下一步计划 | 4889 | `8518133d9c75b27a5139c1dc3ba97822a0d5a9055d21920e1e44e610b26997d0` |
| `production_acceptance_log.md` | Gen120 生产验收与补证日志 | 8495 | `bdba65740b227b2c75f6898f74a696f8ab3a4a793881d81c5cc6c162ad7d480a` |
| `production_facts_stage640.json` | Gen120/规则/测试/恢复点/CI/补证事实 | 33293 | `65ce7be30a50dc7d6eb87d8b9694be3900f7cab693ce9385b32b44b0bf15dcd9` |
| `source_test_results.json` | 测试、UI、CI 与回放/前瞻/PIT 摘要 | 2451 | `28a7f4d3b6998089da5c75258c09959e144f359fff2362970dfae546891443c5` |
| `ui_screenshots_stage640_deployed.zip` | 7 张 1440/390 截图 + checks/facts/index + CSV | 978103 | `1abd34e68a2624f6fd60d939887d989d9c2486e62b79d59cf19dacdc2954ddd4` |
| `code_review_stage640.zip` | dc705e7..da2968b 源码 diff、部署文件与补证脚本 | 1699433 | `fd8a2e278f2ba4f8306922c3b965f4c249031fa8aa47c450bd28bb051650a139` |

## 关键结论

- 用户侧只有一张 **债券基金表现榜**：同一截止日三年复权年化 >0、达到同类中位数、三年最大回撤不超过本类冻结上限；同基金固定规则只留一个代表份额。
- 旧候选分层、规模/费率/经理/持仓硬门、动态分位、公司配额、Top10/核心/增强/观察/待核等不再进入新发布的用户名单；历史 Gen118 及之前保持原样。
- 当前数据：可投池 8,748 → 可比较代表 2,157 → 入选 **711**（可转债59 / 信用28 / 指数74 / 一级33 / 纯债266 / 利率29 / 二级115 / 中短债107）。
- 补证：Gen112/115/116/118 冻结回放 714/710/710/711，Gen118 与 Gen120 生产 711 逐只一致；时间留出对照未显示新规则跑赢同类等权或旧正式榜（季度 365 日 −0.776pp、冻结发布 5/10/20 日新−旧正式 −0.077/−0.130/−0.028pp，至 12-21 +0.006pp），不构成预测能力证据。
- Gen120 日报绑定与单一榜单变更行、旧 `run_id` 深链 Gen118 增强榜 #2、旧 revision sha、严格 PIT 边界（`computed_at` 空 0；事件 `announced_at` 仅 8/16,877）均已留证。
- 未完成保持：P1-B 成熟前瞻、Gen120 forward_cohort、12 待核家族补证、严格 PIT 全库逐字段、事件公告可见时间、压力复投扩展、2027 日历、自然调度 3/3、Windows restore 冒号文件名等；不影响本轮按可核验净值重筛。

详见 `audit_report.md`、`findings_closure_matrix.md`、`production_acceptance_log.md`、`next_phase_plan.md` 与 `production_facts_stage640.json`。
