# Stage 6.34 审计报告 — 分红去重、真实成本统一、日期诊断与备份轮换

- 版本：`1.8.2`；部署镜像 `fundana:1.8.2`，image `sha256:c0bb6ad1405e8990156fc61b3afccea6d575d34d2a9c80fa88ab5c715f483f35`（GIT_SHA `7b8e067`）
- 部署提交：`7b8e067`；最终文档提交 `797f6c2`；tag `v1.8.2` annotated object `54398544…` peeled `7b8e067`；Release <https://github.com/slowalker-uhi/fundana/releases/tag/v1.8.2>（prerelease）
- 恢复点/备份：`backups/20261220T111203-periodic`（valid/PROTECTED/含 raw，11.48GB，elapsed 2,469.4s，point `df57dca4…`；旧两份已清理）
- 迁移：无新迁移（schema 0083；healthz 100 表）
- 当前正式榜单：**Gen114** `02ee93f81c644b20b1803f9f681727cc`（`20261220T115740-screen-dd3f5c`，context `f401261f40b06d29a2b87ab4e6c71f6f`，nav/metric 2026-12-18）
- 日报：`manual-2026-12-20T11:59:33+08:00#r3`（`formal_publication`，Gen114，business_date 2026-12-18）
- CI：部署提交 `50573648131` success、文档提交 `50578987877` success；artifact `browser-artifacts` 651,300 字节 digest `sha256:cdeb6f78…`
- 生产验收：**28/28 checks**、9 张 1440/390 截图、0 pageerror（`audit/ui/stage634/deployed/`）
- 测试：候选镜像内全量 **2,210 tests OK（skipped=13，297.172s）**；本地全量 **2,237 tests OK（skipped=13，304.990s）**

## 1. 结论摘要

1. **修复正式榜收益重复计入分红**：`em_dividend`（lsjz）与 `em_pzd`（累计净值核对）对同一除息日同一金额各写一条事件，旧收益链直接相加；`009615` 的 0.028 元/份分红被计成 0.056 元/份，Gen113 近一年收益显示 6.0024%。修复后 `totalreturn.load_events` 按同日金额去重（不同金额仍相加），只读复算 009615 一年收益 3.2573%（差 2.75pp）；`003167` 的两年/三年窗口也受影响。已重算受影响基金指标并受控重筛发布（见第 3 节）。
2. **成本口径统一到真实 1 万元档**：对比页、发布产物 `decisions/*.json`、同家族份额比较都改用 `effective_purchase_fees` / `screen_run_input.purchase_fee_pct`；缺费率档且无挂牌价时返回成本未知，不再用统一一折或 0 估算；`fees.model.pick_purchase` 跳过无金额边界的固定费档（010053 的固定 1000 元不再套到 1 万元）。实测 `022842` 对比页 365 天成本由 0.71% 修正为 1.03%，`010803` 为 0.46%，`010053` 成本为未知且报价返回 `purchase_tier_not_found`。
3. **日期诊断补全**：`validate.cross.summarize` 不再在 SQL 中提前按目标日过滤；`comparable` 仍只统计 `date_class == same_day` 且状态可比的行，`date_issue`/`date_buckets` 现在包含 non_target_date、undetermined、date_shift 等全部诊断行。Gen113 实际 214 条 undetermined + 1 条疑似错位不再被显示成 0；发布门禁 `coverage_policy` 摘要改用严格到期（97%）读数，普通到期仅作对照，消除 99.07% 与 98.41% 的口径混写。
4. **备份轮换与周末调度修复**：`backup.create` 先落 manifest 再执行轮换，日常 `keep_daily=1, keep_weekly=0` 真正只保留最新一份；失败/无效包不占日常名额且最多保留 1 份现场；`guards.retention_plan` 不再让无效新包挤掉有效旧包。调度器在等待下一个交易窗口期间也检查备份到期，周末按 20h 间隔补备；备份失败按 600s 退避重试。
5. **研究分层状态与证据展示**：切换「研究候选 → 持仓待核」后按钮、说明与列表同步；分层卡片显示当前排序指标、实际指标截止日、成本构成（持续费 + 申购费）或「成本待确认（缺申购费档）」。生产验收覆盖 1440/390。
6. **策略研究边界不变**：持仓待核仍约 95/16 只（`credit_issuer`/`credit_top3`/`convertible` 未证），完整组合/发行人集中度/评级/精确久期等 API 边界未变；策略消融继续 `RESEARCH_ONLY`，未改正式阈值。

## 2. 问题与修复

| 问题 | 根因 | 修复 | 证据 |
|---|---|---|---|
| 009615/003167 同一分红被计两次 | 同一金额来自 `em_dividend` 与 `em_pzd` 两条事件，`load_events` 直接 sum | `metrics/totalreturn.py` 同日同金额去重（容差 1e-6/1e-4），不同金额仍相加；meta 记录 `deduped_dividend_sources` | `tests/test_stage634.py::DividendDedupeTest`；只读 what-if：009615 365d 6.0024%→3.2573%，003167 730d 6.5358%→4.0388%、1095d 10.8660%→8.2675% |
| 对比页成本仍用统一一折/固定费误套 | `insights._cost_profile` 未传 purchase fee；`builder._cost` 用旧 holding_cost；`fees.model.pick_purchase` 命中无边界固定费档 | 对比页按 `effective_purchase_fees` 传入 1 万元档；builder JOIN `screen_run_input` 使用冻结 `purchase_fee_pct`；share_class 同步；`pick_purchase` 跳过无金额边界固定费档；缺失无挂牌价返回未知 | `test_stage634.py::CostConsistencyTest`；生产对比/报价实测 022842 1.03%、010803 0.46%、010053 null + purchase_tier_not_found |
| 日期诊断漏报 | `summarize` 在 SQL 中按目标日过滤，undetermined/non_target/date_shift 行被丢弃 | 去掉 SQL 目标日过滤，可比性判定放循环内；诊断类计数完整保留 | `test_stage634.py::CrossSummaryDiagnosticsTest`；Gen113 实际 214+1 条被正确计入；生产 summary 复核 |
| 门禁覆盖率口径混写 | `coverage_policy_check` 使用普通到期 `verified_due_covered/due_universe_size`，却写 97% 线 | 优先读取 `due_strict`（covered/denominator/threshold），普通到期单列对照 | `test_stage634.py::CoverageWordingTest`；生产门禁严格到期/普通到期读数 |
| 备份仍留两份/失败包挤掉有效包 | `prune_old` 在 manifest 落盘前执行，新包对 `is_valid` 不可见；`retention_plan` 不区分 invalid | 先写 manifest 再轮换并回写 `pruned`；失败包不占日常名额、最多留 1 份；manual plan 同步 | `test_batch_e.py::test_create_prune_replaces_previous_daily_snapshot`；`test_stage612.py::test_invalid_backup_does_not_displace_valid_or_accumulate`；生产备份目录实测 |
| 周末备份饿死 scheduler unhealthy | 等待下一交易窗口的内层循环不检查 `backup_due` | 内层循环按 `backup_ready` 提前跳出；失败 600s 退避；`test_batch_e.py::test_backup_ready_retries_after_delay` | 生产 scheduler 自动补备并恢复 healthy（见验收日志） |
| 分层切换状态残留、缺排序/截止/成本证据 | 复用缓存 layers 时未重绘分层条；API 未透传 metric_end_date/费用字段 | `renderRankLayerBar` 抽取并在缓存路径调用；`board_layers._item_keys` 补 metric_end_date/purchase_fee_pct/recurring_fee_pct；卡片显示排序/指标截止/成本构成 | `capture_stage634.cjs` 生产检查（见验收日志） |
| 前瞻测试日期敏感（非业务缺陷） | `test_stage618_forward` 硬编码事件日 2026-11-20，随系统日期跨过 30 天 target 后开始影响窗口 | 改为动态使用 `self.today`（窗口外） | 单测 8 项通过；全量本地/镜像回归通过 |

## 3. 生产变更与门禁

1. **部署与自动备份**：`fundana:1.8.2`（GIT_SHA `7b8e067`）于 11:12 部署；scheduler 启动后检测到距上次备份 35.6 小时，自动触发周末周期备份 `20261220T111203-periodic`（`--keep-daily 1 --keep-weekly 0 --include-raw`，elapsed 2,469.4s）。新轮换先落 manifest，`pruned` 清理 `20261218T230009-daily` 与 `20261218T073421-daily`，目录只剩 1 份；manifest valid/includes_raw/quick_check=ok/consistency 通过，scheduler 恢复 healthy。随后 `backup.protect` + `guards.record(kind=protected)`，recovery_point `df57dca4…`，`select_recovery_point(CRITICAL)` 命中。
2. **指标修复**：`repair-metrics --as-of 2026-12-18 --codes 009615,003167 --contract fundana-risk-2026.12.6`（经 critical 写守卫）→ archived 18、recomputed 2、failed 0；009615 365d 6.0024%→3.2573%、730d 6.9324%→4.1631%、1095d 10.2028%→7.3489%；003167 730d 6.5358%→4.0388%、1095d 10.8660%→8.2675%；两只 tail 重算；`comparability` 刷新 9,002 行（comparable 7,924）。
3. **受控重筛与发布**：`stage634/rescreen.py` 以 2026-12-18 业务日重建 context `f401261f…`，cross batch `daily-4caab74b1895f032` 17,239 行；`publish --run-id 20261220T115740-screen-dd3f5c`（未用 `--force`）发布 **Gen114** `02ee93f81c644b20b1803f9f681727cc`：0 block / 4 warn（validation_cross_source、valuation_unavailable、stale_publication、dsr_skill）。门禁关键读数：`validation_hard_block` 同日可比 8,448 行 0 不一致（同日对齐 8,448 只 99.2%）；`validation_formal_target` 11/11；`validation_date_alignment` 疑似错位 1 / 无法定位 214 / 占 8,725 行 2.46%；`coverage_policy` 严格到期 8,351/8,486=98.41%、普通到期 8,351/8,429（仅对照）、全量 8,455/8,770=96.41%；tracker entered 0 / held 11 / returned 0 / exited 2，superseded Gen113。
4. **日报**：`daily_report.generate(... business_date=2026-12-18, result=Gen114...)` → `manual-2026-12-20T11:59:33+08:00#r3`（`formal_publication`，Gen114，screen `dd3f5c`，context `f401261f…`；指标 8,528/8,008/7,377/7,354/23；覆盖证据构成 8,351/0/0/78）。
5. **UI 验收**：`capture_stage634.cjs` → **28/28 checks**、9 张 1440/390 截图、0 pageerror；验证分层切换状态、排序/截止日、成本构成、成本一致性、备份边界。

## 4. 验收结果

- **API**：`/api/v1/healthz` → `code_version=1.8.2`、100 表；`/api/v1/publications/current` → Gen114、run `dd3f5c`、nav/metric 2026-12-18；`/api/v1/report/daily` → r3 `formal_publication`；`/api/v1/coverage/status` → qualified、evidence `914a245f…`、due_strict 98.4091%、full 96.4082%；分层 `bond_stable` counts/funnel 一致（formal 9 / research 104 / pending 95 / violation 2 / near 481），`bond_enhanced`（formal 2 / research 18 / pending 16 / near 49）。
- **收益与成本**：009615 一年收益 3.2573%（修复前 6.0024%）；对比页 022842 365d 1.03%（持续费 0.63 + 申购费 0.40）、010803 0.46%（0.40 + 0.06）、010053 成本 null 且报价 `purchase_tier_not_found`；榜单/对比/报价一致。
- **日期/门禁**：Gen114 `validation_date_alignment` 显示疑似 1 / 无法定位 214 / 2.46%；`coverage_policy` 严格到期 98.41% 与普通到期 99.07% 分开；`coverage_evidence` 冻结证据 detail 仍列普通到期（下一轮文案巡检可继续统一）。
- **页面**（`audit/ui/stage634/deployed/`，28/28）：
  - 稳健榜正式 9 行；研究候选 104；研究排序 Sharpe 前 5 = `006762,016662,013864,016210,261002` 与数据一致；排序标签/指标截止 2026-12-18 显示；
  - 多维筛选期望 48、实际 48 行；分页 1–50 → 51–100；CSV 105 行 15 列；
  - 分层切换「持仓待核 95」后按钮 active、说明「不占正式榜位…」与标题同步；成本构成「持续费 + 申购费」可见；
  - 增强榜正式 2、持仓待核 16；010803 详情含持仓风险/定期报告证据；日报卡片 Gen114 与证据构成「已验证 8,351 · 历史兼容 0 · 未证 0 · 缺行 78」；390 移动端无横向溢出、筛选/50 行可用。
- **备份**：目录仅 `20261220T111203-periodic`（11.48GB，valid/PROTECTED/includes_raw/Gen113/quick_check=ok），`pruned` 两份旧日常包；scheduler `last_backup_exit=0`、healthy。
- **测试**：本地全量 **2,237 tests OK（skipped=13，304.990s）**；最终镜像内全量 **2,210 tests OK（skipped=13，297.172s）**；`tests/test_stage634.py` 7 项；CI 部署 `50573648131` success、文档 `50578987877` success。
- **策略实验**：Gen114 消融（RESEARCH_ONLY）：A 固定综合分失败 415 只、动态后仍 0 通过；B strict_overlay 失败 29 只、min4 可入准入 11 只但下游真实复核 0 通过；未改正式阈值。

## 5. 关键数据事实

- Gen114：稳健正式 9（472007、009615、008875、009593、018138、008761、011880、006645、006934）/ 研究候选 104 / 持仓待核 95 / 持仓超限 2 / 接近门槛 481；增强正式 2（010803、003167）/ 研究候选 18 / 持仓待核 16 / 接近门槛 49；八榜 stable 9 / enhanced 2 / core 2 / core10 1 / long 1 / watch 88 / locked 9 / rookie 30。
- 覆盖：严格到期 8,351/8,486=98.41%（slack 119）、普通到期 8,351/8,429=99.07%（仅对照）、全量 8,455/8,770=96.41%；证据构成 8,351/0/0/78。
- 校验：batch `daily-4caab74b1895f032` 17,239 行；unit_nav pass 8,448 / non_target 62 / undetermined 214 / date_shift 1；nav_date pass 8,448 / soft_lag 66。
- 备份：`20261220T111203-periodic` 12,320,074,175 字节 / 11.48GB，elapsed 2,469.4s，point `df57dca42d0a18096b22b27302fdd496`，PROTECTED、includes_raw；旧两份已清理。
- 分红表：`em_dividend` CONFIRMED 8（6 只）/ VENDOR_DECLARED 5（5 只）；本轮去重针对同一除息日同金额多源事件。

## 6. 边界与未决

- 持仓待核：稳健 95 只、增强 16 只；完整组合/发行人集中度/评级/精确久期/历史逐日限购仍不可从公开 API 获得；不猜测、不放宽。
- 策略：IC 置信区间下界、DSR≥0.95、样本外滚动未完成；消融仍 `RESEARCH_ONLY`。
- 备份：当前保留 1 份 PROTECTED 恢复点；后续日常备份默认只保留最新 1 份，PROTECTED 长期保留需人工按运维流程清理。
- 其他遗留：更早季度巡检、Q1/Q2 `raw_missing=10`、10GB `backup --verify` 超时与多契约清理、`coverage_evidence` detail 普通/严格到期文案统一仍待处理。
