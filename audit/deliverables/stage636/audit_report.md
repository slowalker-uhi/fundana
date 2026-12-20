# Stage 6.36 审计报告 — 报价证据收紧、重放费用语义与发布冻结字段

- 版本：`1.8.4`；部署镜像 `fundana:1.8.4`，image `sha256:baa1598509073207aab48616dd57e565180b2af1e4412c1f0a411e7810d43beb`（GIT_SHA `f3053c5`）
- 部署提交：`f3053c5b18097a1d7a7f98efd9b355f432907334`
- 当前正式榜单：**Gen114** `02ee93f81c644b20b1803f9f681727cc`（run `20261220T115740-screen-dd3f5c`，nav/metric 2026-12-18，八榜不变）
- 日报：`manual-2026-12-20T11:59:33+08:00#r3`（`formal_publication`，Gen114，business_date 2026-12-18）
- 迁移：无新迁移；schema 0083 / healthz 100 表；api/scheduler healthy
- CI：部署提交 `f3053c5` 的 run `50595947249` success；artifact `browser-artifacts` 661,744 字节 `sha256:73886f96…`
- 测试：本地全量 **2,251 tests OK（skipped=13，305.679s）**；最终镜像内全量 **2,224 tests OK（skipped=13，291.897s）**；`tests/test_stage636.py` 7 项
- 生产验收：**12/12 checks**、3 张 1440/390 截图、0 pageerror（`audit/ui/stage636/deployed/`）

## 1. 结论摘要

1. **报价缺口上限与生产一致**：`fees.model.quote` 接受 `max_gap_days/coverage_grace_days`，`/funds/<code>/cost` 传入 `risk.max_gap_days`。`008146`（23 天缺口）、`021569`（41 天缺口）不再输出“已确认”基础收益，返回 `nav_return_pct=null`、`nav_return_evidence=invalid` 与 `nav_return_window_unavailable`；详情/对比/报价在 14 天上限下统一不出数。
2. **推断分红不再冒充确认**：窗口含 `distribution_inferred_rows` 或累计模型降级时 `nav_return_evidence=partial`；`000032` 365 天收益 **3.8407%**，与易方达官方页 10 个净值日与 4 笔分红金额相符，但生产公司行为表没有这四条，报价明确标「部分口径（含推断分红）」；`003167`/`009615` 仍为 `confirmed`。
3. **筛选重放费用语义修复**：`screen.pit._candidate` 在快照 `purchase_fee_pct` 缺失且 `max_sub_fee_pct` 也缺失时保持 `cost_1y_pct=None`，不再经 `holding_cost` 旧缺省把申购费当 0；有挂牌价时按挂牌原价。`010053` 的 L4 `fee_missing` 现在可重放，不再被离线回放算成 0.90% 成本。
4. **发布字段取自筛选冻结输入**：`publish/builder.py` 的 CSV 改用 `screen_run_input` 的规模、份额、费率、经理任期、申购状态、家族；`api/rankings.py` 的经理任期改读 `screen_run_input.manager_tenure_min_days`，赎回费读冻结列。生产 `010803` 榜单/CSV 经理任期从 758 回到筛选时的 **797 天**；`000469` 观察榜规模从 62.26 亿回到筛选时的 **31.13 亿**。
5. **冻结申购状态与当前状态分离**：`api/server.py::_attach_buyable` 保留 `screen_run_input` 的冻结 `buyable_state/purchase_status`，当前状态另写 `current_buyable_state/label/as_of`，并标 `buyable_source`。`010803` 榜单显示筛选时「限大额」，悬停同时给出当前「可申购」；不再用当前状态覆盖历史决策。
6. **PIT 补全披露**：`metrics/pit.py` 记录 `filled_periods`、`daily_total_rows`、`daily_undefined_rows`；`pit_provenance` 门禁详情明示最新表补全行数（Gen114 为 26,588 行，其中原日表 `undefined` 10,572 行）。本轮不改变现有指标可用性判定，避免在没有生产重算/迁移的情况下破坏当前覆盖；严格只读快照模式列入下一轮。
7. **策略证据按当前契约统计**：`strategy_evidence.snapshot(formula_contract=...)` 的成熟队列/观测只统计当前契约，另列 `all_matured_*`。Gen114 当前契约成熟队列 **0**、全库历史成熟队列 **13**，等级回到 `LEVEL_1_RESEARCH`，`research_only=true`；不再把旧契约成熟队列当作当前策略证据。

## 2. 问题与修复

| 问题 | 根因 | 修复 | 证据 |
|---|---|---|---|
| `008146`/`021569` 详情不出数但报价仍出 `confirmed` | 报价 `_trailing_return_pct` 调用 `build_window(..., max_gap_days=None)`，未使用生产 `risk.max_gap_days=14` | `quote`/`_trailing_return_pct` 增加 `max_gap_days/coverage_grace_days`；API 从配置传入 | `tests/test_stage636.py::QuoteEvidenceTest`；生产报价 008146/021569 为 null+invalid，详情/对比一致 |
| `000032` 报价同时写 `confirmed` 与 4 次推断分红 | 有效窗口但 `distribution_inferred_rows>0` 仍标 confirmed | 有推断或模型降级时 `nav_return_evidence=partial`；前端显示「部分口径（含推断分红）」 | `test_stage636.py::QuoteEvidenceTest`；生产 000032 报价 3.8407%、partial、reasons 含 4 次推断 |
| 重放 `010053` 把缺档成本算成 0.90% | `_candidate` 调 `_attach_cost` 无 conn 时走 `holding_cost` legacy 缺省把缺申购费当 0 | 快照无申购档且无挂牌价时显式 `cost_1y_pct=None`；有挂牌价按原价 | `test_stage636.py::ReplayCostSemanticsTest`；生产只读 `010053` 重放 `cost_1y_pct=None` |
| 榜单 CSV/API 任期、规模、申购状态与筛选快照不一致 | `builder._collect_rows` 和 `rankings.ROW_SQL` 从当前 `fund_profile`/`fund_manager_tenure`/`fund_buyable_daily` 读取 | builder/ROW_SQL 改用 `screen_run_input` 冻结列；`_attach_buyable` 冻结/当前分离 | 生产 API：010803 797 天/限大额/当前可申购；000469 31.13 亿/暂停申购；`capture_stage636.cjs` 12/12 |
| PIT 门禁只写 `daily` 与总行数 | 最新表补全未在门禁明细中区分 | 记录 `filled_periods`、`daily_undefined_rows`，门禁详情写明补全行数 | `test_stage636.py::PitFillProvenanceTest`；生产只读 meta `filled_rows=26588`、`daily_undefined_rows=10572` |
| 策略证据把旧契约成熟队列算进当前等级 | `_matured_cohorts` 全库统计，不看 formula_contract | 按当前契约过滤成熟队列/观测；另列全库历史 | `test_stage636.py::StrategyContractScopeTest`；生产 `LEVEL_1_RESEARCH`、matured 0 / all 13 |

## 3. 生产变更与验收

1. 构建唯一候选镜像 `fundana:1.8.4`（GIT_SHA `f3053c5`，image `sha256:baa15985…`），在只读挂载生产卷的隔离容器验证 `/healthz`、报价、榜单、策略证据；金丝雀 `capture_stage636.cjs` **12/12 checks**。
2. 更新 `.env` 后 `docker compose up -d api scheduler`；无迁移、无生产数据写入；`fundana-api`/`fundana-scheduler` healthy，healthz `code_version=1.8.4`、100 表。
3. 生产验收 `capture_stage636.cjs` → **12/12 checks**、3 张 1440/390 截图、0 pageerror；报价缺口/推断口径、榜单冻结字段、当前申购状态分离、策略契约证据均通过。
4. Gen114 与 r3 保持不变；备份目录仍只有 `20261220T111203-periodic`（Gen113 PROTECTED，12.32GB，全量验包通过）；scheduler 下次运行 `2026-12-21T07:30:00`。

## 4. 验收结果

- **API**：`/healthz` 1.8.4、100 表；`/publications/current` Gen114、八榜 stable 9/enhanced 2/core 2/core10 1/long 1/watch 88/locked 9/rookie 30；`/report/daily` r3；`/coverage/status` qualified、严格 98.4091%、普通 99.0746%。
- **报价**：008146/021569 null + invalid；000032 3.840704% + partial + 4 次推断；003167 2.702958% + confirmed；009615 3.257288% + confirmed。
- **榜单**：`bond_enhanced` 010803 经理任期 797、`buyable_label=限大额`、`buyable_source=frozen_input`、`current_buyable_label=可申购`；003167 598 天；`bond_watch` 000469 规模 31.13 亿、暂停申购。
- **策略**：`/strategy/evidence` 返回 `LEVEL_1_RESEARCH`、`research_only=true`、`matured_cohorts=0`、`all_matured_cohorts=13`、`matured_scope=formula_contract`。
- **页面**（`audit/ui/stage636/deployed/`，12/12）：
  - 008146 费用页：基础区间回报为 —，显示「持有窗口内没有可用收益」与推断分红原因；
  - 增强榜：010803 显示冻结「限大额」，悬停 title 同时给出筛选快照日与当前「可申购」；
  - 390 宽增强榜无横向溢出，卡片渲染 2 只。
- **测试**：本地全量 2,251 OK（skipped=13，305.679s）；最终镜像 2,224 OK（skipped=13，291.897s）；`tests/test_stage636.py` 7 项；定向回归 273 项通过（skipped=1）。
- **CI/镜像**：CI `50595947249` success；artifact 661,744 字节 `sha256:73886f96…`；镜像 `sha256:baa15985…`、GIT_SHA `f3053c5`。

## 5. 未完成 / 风险

- 2027 官方交易日历仍未登记（首个缺失日 2027-01-01，`calendar_unknown_year` 阻断保留）。
- 连续 3 个应披露交易日自然调度仍 0/3；下一次窗口 2026-12-21 07:30。
- 隔离目录恢复启动/失败现场演练仍未完成；全量 `backup --verify` 已通过。
- 压力风险仍使用累计净值比（`003167` 2022Q4 −2.04% vs 事件复投 −2.25%，未翻过 −5% 线）；尚未统一到事件复权。
- PIT 仍保留最新表补全（26,588 行，含原 `undefined` 10,572 行），本轮只增加披露，未切换严格快照模式。
- 独立供应商可比仍为 0（同源 8,448 行）；持仓待核稳健 95 / 增强 16；完整组合/发行人/评级/久期不可得；策略 `RESEARCH_ONLY`；更早季度巡检与 Q1/Q2 raw_missing 10 仍遗留。
