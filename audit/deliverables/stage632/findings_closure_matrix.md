# Stage 6.32 闭环矩阵

| 编号 | 发现/目标 | 代码实现 | 验证证据 | 生产生效 | 状态 |
|---|---|---|---|---|---|
| HOLD-FULL-01 | 全库 2026Q3 持仓仍与 raw 不一致（3,135 键） | `holdings_repair.repair_from_raw` 重算 SHA、按 `fetched_at` 选版本、SQL 过滤、`offset/as_of`、逐键 SAVEPOINT、quarantine | run `20261217T103825-holdings-repair-6de646`：7,897 键/修复 3,135/unresolved=0/sha_errors=0；dry-run `9da149` mismatched=0 | 已写入 `src_zqcc_holding`、`fund_holding_bond`、披露台账（Q3 3,213 条）并 fuse | **CLOSED** |
| HOLD-QUAR-02 | raw 缺失/异常需隔离而非猜测；SHA 校验 | `_raw_blocks` 校验 SHA256；`fund_holding_quarantine`；缺失 raw sha 跳过 | `tests/test_stage632.py::test_raw_blocks_rejects_sha_mismatch`；生产 raw_missing=20（版本级）、unresolved=0、quarantine=0 | 表已建；20 个缺失版本未阻断任何键 | **CLOSED**（raw 版本缺口记入 OPS-10） |
| RPT-EV-03 | 增强债基缺公告级债券分类证据 | `report_evidence.py` + `0082_report_evidence.sql`；5.4 分类解析；`complete` 显式；原始响应落 raw | `test_period_parser`、`test_010803_style_bond_allocation`、`test_003167_convertible_and_policy_subitem`；生产 15 只/15 行，10 complete、5 incomplete；010803/003167 数值与公告一致 | `fund_report_evidence` 已写入；详情/API 可见 | **CLOSED**（解析不完整的 5 只记入 RPT-OPEN-11） |
| HOLD-EV-04 | 持仓约束上界与 `partial_deep` 排序边界 | `holdings_evidence.py` 使用同报告期报告证据收紧 `convertible`/`credit_issuer`；`partial_deep` 仅前 5 行作排序表；已知超限优先 | 增强 L8H 15 只中 010803、003167 由 `holdings_unknown` → `holdings_limited`；Gen109 增强正式 2 只 | 已进入 Gen109 正式榜与详情风险证据卡 | **CLOSED**（其余 13 只待核记入 HOLD-OPEN-12） |
| NAV-EV-05 | em_pzd 历史净值日期证据 NULL | `collect_pzd_one` 写 `provider_dated`；`nav-evidence-repair` 逐条核验 raw | 生产 run `ad3107`；2026-12-16 共 7,902 行、NULL=0（provider_dated 1,629 / change 6,263 / flat_unproven 10） | 已写回 `fund_nav_daily` | **CLOSED** |
| COV-MIX-06 | 覆盖报告无法区分已证/历史兼容/未证/缺行 | `coverage_policy.decide` 透传 `due_evidence_mix`；`coverage_evidence._evidence_state`/`latest_status` 透传；`daily_report._coverage` 透传；前端日报卡片显示 | `test_decide_copies_due_evidence_mix`、`test_daily_report_coverage_exposes_due_evidence_mix`；页面/Markdown 均显示 7,785/0/10/144 | Gen109 日报 `#r8` 与 `/report` 卡片可见 | **CLOSED** |
| RANK-UI-07 | 研究候选缺失；分层不能筛选排序；空榜解释硬编码；缺风险证据卡 | `board_layers` 返回 `funnel`/`research_candidates`/family/company；`web/app.js` 研究候选层、搜索/风格/去重/排序/分页/CSV、真实漏斗、风险证据卡、切榜 URL 同步 | `capture_stage632.cjs` 17/17；8 张 1440/390 截图；0 pageerror；全量 2,215 tests OK | 已部署到 `fundana:1.7.0` 生产 | **CLOSED** |
| STRAT-08 | 策略重复约束与严格外层边际价值 | `strategy_ablation.py` 只读截面消融；结果标 `RESEARCH_ONLY` | Gen109 截面：A 407→动态后 0 通过；B 56 只失败中 4 项即可通过 26 只；IC/DSR 未完成 | 未改正式阈值、未进正式规则 | **CLOSED（研究阶段）**；晋级验证记入 STRAT-OPEN-13 |
| REL-09 | 恢复点、迁移、部署、CI、tag/Release | `0082` 迁移；`backup --include-raw`；tag `v1.7.0`；Release | 恢复点 `20261217T100023-pre-1.7.0` valid/protected/raw（11,052,337,666 字节，point `674c63c9…`）；CI `49965092592` success；tag peeled `39c08e0`；Release `v1.7.0` | 生产 healthz 1.7.0 / 100 表；Gen109 门禁发布 | **CLOSED** |
| OPS-10 | 剩余数据/验证缺口 | — | — | — | **OPEN / DEFERRED** |
| RPT-OPEN-11 | 5 只报告证据解析不完整（014712、020002、020012、519188、519189） | 解析器已显式 `complete=0`，不参与收紧 | 5 行 `complete=0` | 未生效（按设计） | **OPEN**（Stage 6.33 P0） |
| HOLD-OPEN-12 | 稳健 103 只、增强 13 只持仓待核 | 需完整持仓/发行人级来源或公告级可转债/信用证据 | Gen109 分层计数 | 未进入正式榜（按设计） | **OPEN**（Stage 6.33 P0） |
| STRAT-OPEN-13 | IC 置信区间下界、DSR≥0.95、样本外滚动验证 | 隔离影子研究 | `strategy_ablation_result.json` | 不替换正式规则 | **OPEN**（Stage 6.33 P0） |
| OPS-14 | Q1/Q2 全量巡检、20 个缺失 raw 版本、`backup --verify` 超时 | — | ledger Q1 52 / Q2 61 | 未执行 | **OPEN**（Stage 6.33 P1） |
