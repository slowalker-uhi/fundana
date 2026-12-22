# Stage 6.40 交付索引（1.8.13 收尾）

- 版本：`1.8.13`；镜像 `fundana:1.8.13`（image `sha256:9ec8a968017fa1083d3229f0f5514f8642040ceff9f0cfb887deecef04033fca`，GIT_SHA `28f43ac`，tag `v1.8.13`）；基线 1.8.12/1.8.8 保留回滚
- 正式榜单：**Gen120** `9cc7f33780c94fe8b3d6c6d234928125`（run `20261222T200052-screen-3eedde`，context `6383ec7ea2a24c40bc4a9563b19b0a5d`，nav/metric 2026-12-21；单一表现榜 **711 只**，无候选分层）
- 迁移：无；schema 0083 / healthz 100 表；`verify --db` 739 文件 `ok=true`；api/scheduler healthy
- 测试：镜像 **2,261 tests OK（skipped=13）**；本地全量 2290 tests OK（skipped=13，311.35s）；`tests/test_stage640.py` 10 项
- 验收：**21/21 checks**、7 张 1440/390 截图、0 pageerror（`audit/ui/stage640/deployed/`）
- 日报：`20261222T200038-daily-19cdfc#r2` 绑定 Gen120，`债券基金表现榜 +705/-8`
- Gen120 固定 cohort：`20261222T200052-screen-3eedde`，正式 711 + control_style 1,446 + control_risk 2,133 = 4,290（同日修订）
- CI：run `51080178742` success；tag `v1.8.13` peeled `28f43ac`

## 文件清单

| 文件 | 说明 | 字节 | sha256 |
|---|---|---:|---|
| `audit_report.md` | Stage 6.40 综合审计、重构与补证报告 | 25039 | `c81907b7ced2eaec268a88fe508baceb4f8020b18e187a9259db3ac7ab1e7e9b` |
| `findings_closure_matrix.md` | 去分层单名单与补证闭环矩阵 | 12195 | `60dd4fabdab180e5b96db723a5cd71ad7a0cd3e6f1565ec128b07dead992da86` |
| `next_phase_plan.md` | Stage 6.41 下一步计划 | 5809 | `54b9cb8d78daaed87f5bbaccc01e8fa5de1fcca69f183de3863bf27d2586cb7c` |
| `production_acceptance_log.md` | Gen120 生产验收与补证日志 | 13167 | `da085e8beee43c64050c7eab02bc1ba39e73a5cda157312af4c1cbf006b6e5b7` |
| `production_facts_stage640.json` | Gen120/规则/测试/恢复点/CI/补证事实 | 54737 | `4efffae400b30f6621031de8a7281283789217df3513f753de0c896f36ec4a31` |
| `source_test_results.json` | 测试、UI、CI 与回放/前瞻/PIT 摘要 | 6954 | `adf296406220612316d462c136d9127773162be04127a59b5d8807d0698031be` |
| `ui_screenshots_stage640_deployed.zip` | 7 张 1440/390 截图 + checks/facts/index + CSV | 952885 | `96e692393ff14b9a103fe093a4bee202b8c91b4926388000e4db44a53433fc64` |
| `code_review_stage640.zip` | dc705e7..28f43ac 源码 diff、部署文件与补证脚本 | 7127323 | `8c89150a100b5e666b0828a7dc4c57ca7d99905339fc60c471fadb8bc5755d34` |

## 关键结论

- 用户侧只有一张 **债券基金表现榜**：同一截止日三年复权年化 >0、达到同类中位数、三年最大回撤不超过本类冻结上限；同基金固定规则只留一个代表份额。
- 旧候选分层、规模/费率/经理/持仓硬门、动态分位、公司配额、Top10/核心/增强/观察/待核等不再进入新发布的用户名单；历史 Gen118 及之前保持原样。
- 当前数据：可投池 8,748 → 可比较代表 2,157 → 入选 **711**（可转债59 / 信用28 / 指数74 / 一级33 / 纯债266 / 利率29 / 二级115 / 中短债107）。
- 补证：Gen112/115/116/118 冻结回放 714/710/710/711，Gen118 与 Gen120 生产 711 逐只一致；时间留出对照未显示新规则跑赢同类等权或旧正式榜（季度 365 日 −0.776pp、冻结发布 5/10/20 日新−旧正式 −0.077/−0.130/−0.028pp，至 12-21 +0.006pp），不构成预测能力证据。
- Gen120 日报绑定与单一榜单变更行、旧 `run_id` 深链 Gen118 增强榜 #2、旧 revision sha、严格 PIT 边界（`computed_at` 空 0；事件 `announced_at` 仅 8/16,877）均已留证。
- 追加补证：Gen120 固定 forward cohort（711 正式 + 1,446 控制组 + 2,133 风险邻居）；12 家族逐家族证据（全部维持 unknown）；Gen116/118/120 字段级 PIT 影子；压力复投 31 只/89 窗口（2 只 ok→watch）；Windows restore 冒号文件端到端验证；Q1/Q2 当前 raw_missing=0。
- 未完成保持：P1-B 成熟前瞻、2027 沪深交易所休市通知（截至 12-22 未发布）、自然调度 3/3（下一窗口 22:50）、12 家族发行人级明细、严格 PIT current-only 字段/事件公告可见时间。
- 1.8.13：历史持仓重复 `bond_code` 聚合（97 键修复）；1.8.12 旧 run_id 深链历史快照徽章（UX-18 关闭）。

详见 `audit_report.md`、`findings_closure_matrix.md`、`production_acceptance_log.md`、`next_phase_plan.md` 与 `production_facts_stage640.json`。
