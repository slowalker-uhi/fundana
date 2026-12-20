# Stage 6.36 闭环矩阵

| 编号 | 发现/目标 | 代码实现 | 验证证据 | 生产生效 | 状态 |
|---|---|---|---|---|---|
| QUOTE-01 | `008146`/`021569` 超过 14 天缺口，详情/对比不出数，报价仍出 `confirmed` | `fees/model.py` 接受 `max_gap_days/coverage_grace_days`，API 从 `risk` 配置传入 | `test_stage636.py::QuoteEvidenceTest`；生产 008146/021569 `nav_return_pct=null`、`invalid`、`nav_return_window_unavailable` | 1.8.4 生产生效 | **CLOSED（生产生效）** |
| EVID-02 | 含未公告分红推断的窗口仍标 `confirmed` | 推断/模型降级时 `nav_return_evidence=partial`；前端显示部分口径 | `test_stage636.py`；生产 000032 3.840704%、partial、4 次推断；官方页 10 净值日/4 笔分红金额与库一致 | 1.8.4 生产生效 | **CLOSED（生产生效）** |
| REPLAY-03 | 重放 `010053` 缺档成本算成 0.90%，正式 L4 `fee_missing` | `screen/pit.py::_candidate` 缺档无挂牌价保持 `cost_1y_pct=None`，有挂牌价按原价 | `test_stage636.py::ReplayCostSemanticsTest`；生产只读重放 010053 `None/None`；重放基础门差异 1668→1657（仅余后置持仓原因） | 1.8.4 生产生效 | **CLOSED（生产生效）** |
| FROZEN-04 | 发布 CSV/API 任期、规模、申购状态取自当前表，与筛选快照不同（010803 797 vs 758；000469 62.26 vs 31.13 亿） | `builder.py`、`rankings.ROW_SQL` 改用 `screen_run_input`；`server._attach_buyable` 保留冻结状态并另列 `current_buyable_*` | 生产 API：010803 797 天/限大额/当前可申购；000469 31.13 亿/暂停申购；`capture_stage636.cjs` 12/12 | 1.8.4 生产生效 | **CLOSED（生产生效）** |
| PIT-05 | PIT 门禁只写 `daily` 与总行数，补全 26,588 行/原 undefined 10,572 行未披露 | `metrics/pit.py` 记录 `filled_periods`/`daily_undefined_rows`；`gate.pit_provenance` 明细写明补全 | `test_stage636.py::PitFillProvenanceTest`；生产只读 meta `filled_rows=26588`、`daily_undefined_rows=10572` | 1.8.4 生产生效（披露） | **CLOSED（披露）；严格只读模式 OPEN** |
| STRAT-06 | 策略证据用全库旧契约成熟队列给出 LEVEL_2 | `strategy_evidence.py` 按 `formula_contract` 过滤成熟队列/观测，另列 `all_matured_*` | `test_stage636.py::StrategyContractScopeTest`；生产 `LEVEL_1_RESEARCH`、matured 0 / all 13、`research_only=true` | 1.8.4 生产生效 | **CLOSED（当前契约范围）** |
| REL-07 | 镜像、CI、tag/Release、交付 | `fundana:1.8.4`、交付 `audit/deliverables/stage636/`、tag `v1.8.4` 指向 `f3053c5` | 本地 2,251 OK；镜像 2,224 OK；CI 50595947249 success；12/12 UI；Gen114/r3 不变 | 生产生效 | **CLOSED** |
| OPEN-08 | 2027 官方日历、自然 3/3、隔离恢复、压力事件复投、严格 PIT、独立源、持仓待核、策略样本外 | 未降门禁、未伪造证据 | 日历缺 2027；自然 0/3；压力 003167 −2.04% vs −2.25%；独立可比 0；持仓待核 95/16 | 保持待办/阻断 | **OPEN / DEFERRED** |
