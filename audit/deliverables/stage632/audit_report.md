# Stage 6.32 审计报告 — 全量持仓治理、定期报告证据、日期证据与双榜研究体验

- 版本：`1.7.0`；镜像 `fundana:1.7.0`，image `sha256:c1911a1a8be9a2556c6093b3e9f8541426904b04bd79f12dacb403dfa1ede485`（GIT_SHA `39c08e0`）
- 部署提交：`39c08e010403ff0e8d402af042e68ad7859045d1`（`4c9f230..39c08e0`）；最终主分支文档提交 `b507180`；tag `v1.7.0` peeled 指向 `39c08e0`
- 恢复点：`backups/20261217T100023-pre-1.7.0`（valid/protected/含 raw，11,052,337,666 字节，耗时 2,107s，recovery_point `674c63c917e3575082b4105d1c13dd82`）
- 迁移：`0082_report_evidence.sql`（low risk；新增 `fund_report_evidence`、`fund_holding_quarantine`；schema 0082 / 100 表）
- 当前正式榜单：**Gen109** `0f64cdefb7774863adf13ba38dffb938`（`20261217T110543-screen-d5bbc0`，context `a51d27e6…`，daily `20261217T110002-daily-652e87`，nav/metric 2026-12-16，`fundana-risk-2026.12.6`）
- 日报：`20261217T110002-daily-652e87#r8`（`formal_publication`，2026-12-17 11:07:06 +08:00）
- CI：`49965092592`（`39c08e0`）backend / frontend-static-verified / browser 全部 success；artifact `browser-artifacts` sha256 `077fc019…`
- 生产验收：17/17 checks、8 张 1440/390 截图、0 pageerror（`audit/ui/stage632/deployed/`）

## 1. 结论摘要

1. **全量 2026Q3 持仓污染已按 raw 重建**：扫描 7,897 个 `(fcode, 报告期)` 键，修复 3,135 键（`src_zqcc_holding`、`fund_holding_bond`、披露台账各 3,135 条），`unresolved=0`、`sha_errors=0`、`errors=0`；复跑 dry-run `mismatched=0`，幂等。20 个缺失 raw sha 版本被跳过，但每个键均有可用 raw 版本，`quarantine=0`。
2. **定期报告债券分类证据落地**：抓取并解析 2026Q3 定期报告 5.4 债券品种分类，15 只增强 L8H 候选/010803 中 **10 只完整**、5 只解析不完整显式 `complete=0`。010803 完整（债券合计 94.07%、政策性金融债 62.60%、可转债 0.0%、非利率上界 10.02%）；003167 完整（非利率上界 7.23%、可转债 4.04%）。不完整记录不参与收紧约束。
3. **增强榜恢复真实正式成员**：Gen109 增强榜正式 **2** 只（010803、003167，均为 `holdings_limited`，约束闭合）；其余 13 只持仓待核、65 只接近门槛。**没有为凑数放宽门禁**；稳健榜正式 11 只、研究候选 114、持仓待核 103、持仓超限 2、接近门槛 593。
4. **净值日期证据闭合**：`collect_pzd_one` 新写入 `provider_dated`；`nav-evidence-repair` 逐条核验 raw 后修复 2026-12-16 历史 NULL。最终 7,902 行、`date_evidence` NULL=0（provider_dated 1,629 / change 6,263 / flat_unproven 10）。
5. **覆盖证据构成贯通**：`coverage_policy.decide` 返回 `due_evidence_mix`，`coverage_evidence` 透传，日报 Markdown 与 `/report` 卡片均显示：已证 7,785 / 历史兼容 0 / 未证 10 / 缺行 144。
6. **双榜研究体验升级**：新增「研究候选」层；分层视图支持搜索、风格、同家族去重、排序、分页与 CSV；增强榜空榜解释改为真实漏斗（移除旧 7 项硬编码与 418 误计数）；详情新增「持仓风险证据」卡；切榜 URL 同步、回撤 CSV 百分比修正。
7. **策略科学性实验仅 RESEARCH_ONLY**：当前截面消融显示稳健固定综合分失败 407 只若只改综合分在动态门槛后 0 只通过；增强严格外层失败 56 只若七项中 4 项即可通过 26 只。IC 置信区间下界与 DSR≥0.95 未完成，正式阈值未改。

## 2. 问题与修复

| 问题 | 修复 | 证据 |
|---|---|---|
| 持仓跨季度污染仅修了 146 只风险候选，全库 Q3 仍有 3,135 键与 raw 不一致 | `holdings_repair.repair_from_raw` 重算 raw SHA256、按 `fetched_at` 选当时有效版本、SQL 报告期过滤、`offset/as_of` 分批、逐键 SAVEPOINT、`raw_missing` 隔离；`--from-raw` 全量巡检 | 生产 run `20261217T103825-holdings-repair-6de646`：7,897 键、修复 3,135；dry-run `20261217T105635-holdings-repair-9da149` mismatched=0 |
| 增强债基持仓只披露前十大，无法证明可转债/信用集中度 | 新增 `fund_report_evidence` 与 `report_evidence`：公告列表/正文原始响应落 raw_object，解析 5.4 分类；同报告期报告可收紧 `convertible` 与 `credit_issuer` 上界；`partial_deep` 仅前 5 行视为排序表 | 15 只增强候选/010803：10 complete / 5 incomplete；010803、003167 转 `holdings_limited` 并进入正式榜 |
| 报告正文抓取被 Eastmoney 断开（RemoteDisconnected） | 浏览器 UA + `Referer`/`Origin`/`Accept`，0.5 qps，失败重试；原始响应保留 | `bc7abfe` 后 `010803` 完整解析（3/3 页）；run `72c44c` |
| 历史 em_pzd 净值 `date_evidence` 为 NULL，覆盖证据无法区分已证/未证 | `collect_pzd_one` 写 `provider_dated`（保留更强证据）；`nav-evidence-repair` 逐条核对 raw 代码/日期/单位/累计净值 | 2026-12-16：7,902 行，NULL=0 |
| `due_evidence_mix` 在 `decide`/`_evidence_state`/`latest_status`/日报 `_coverage` 丢失 | 逐层透传；日报 Markdown 与前端卡片显示 | 单测 `test_stage632.py` 2 项；生产页面检查 `report_due_evidence_mix_visible` |
| 榜单分层不能搜索/去重/排序/分页；增强空榜解释硬编码 418 与旧逻辑；缺研究候选 | `board_layers` 返回 `funnel`、`research_candidates`、家族/公司；前端新增研究候选层、筛选/排序/去重/分页/CSV、真实漏斗解释、风险证据卡 | 17/17 UI checks，8 张截图 |
| 策略规则重复约束与边际价值不明 | `strategy_ablation.py` 只读截面消融，标记 RESEARCH_ONLY | `strategy_ablation_result.json`；未改正式阈值 |

## 3. 生产变更与门禁

1. 备份：`docker exec fundana-scheduler python -m fundana backup --out /backup --label pre-1.7.0 --include-raw` → valid/protected，7 件制品 sha256 写入 manifest，recovery_point 已记录。
2. 部署 `fundana:1.7.0`：首次启动 API 因待应用 `0082_report_evidence.sql` 拒绝启动（符合维护流程）；在恢复点就绪后执行 `migrate --apply`（applied `0082_report_evidence.sql`，risk=low），api/scheduler healthy，healthz `code_version=1.7.0`。
3. 数据治理：`holdings-repair --from-raw --periods 2026Q3` → `fuse --business-date 2026-12-17` → `report-evidence --board bond_enhanced --periods 2026Q3`（15 只）→ `--codes 010803` / 5 只不完整复跑 → `nav-evidence-repair --date 2026-12-16` dry-run/实跑。
4. 受控重筛：`rescreen.py` 生成 Gen107、Gen108（中间发布，已被替换）；最终 11:00 `daily --force` 经完整门禁发布 Gen109（未使用 publish `--force`；Gen106→Gen109 发布追踪正常，`superseded` 仅上一代）。
5. 恢复点/迁移/发布门禁均未绕过：coverage qualified（严格 97.3368%、全量 90.2238%）、validation_batch/context 绑定、独立配额 cap 50、12.6 契约不变。

## 4. 验收结果

- **API**：`/api/v1/healthz` → 1.7.0 / 100 表；`/api/v1/rankings/layers?board=bond_stable` 与 `bond_enhanced` 返回一致 counts/funnel/research_candidates；`/api/v1/funds/010803`、`003167` 返回 `holdings_evidence` 与 `report_evidence`。
- **页面**（`audit/ui/stage632/deployed/`，17/17）：
  - 稳健榜：正式榜主表在变化中心之前；研究候选层 114 只；分层搜索 016210 生效（1 行）。
  - 增强榜：正式 2 只；持仓待核 13 只（含 006207/006208）；漏斗与计数一致。
  - 详情：010803「持仓风险证据」卡显示定期报告证据。
  - 日报：卡片显示「证据构成：已验证 7,785 · 历史兼容 0 · 未证 10 · 缺行 144」；Markdown 下载显示「已证 7785 · 历史兼容 0 · 未证 10 · 缺行 144」。
  - 移动端 390：无横向溢出，研究候选分层可切换。
  - 0 pageerror；8 张截图含 sha256 索引。
- **测试**：本地全量 2,215 tests OK（skipped=13，307.2s）；CI `49965092592` 三 job success；`test_stage632.py` 6 项。

## 5. 关键数据事实

- Gen109：稳健正式 11 / 合格 11 / 未展示 0 / 去重排除 3 / 研究候选 114 / 持仓待核 103 / 持仓超限 2 / 接近门槛 593；增强正式 2 / 合格 2 / 研究候选 15 / 持仓待核 13 / 接近门槛 65。
- 漏斗（稳健）：准入到达 2,212 → 准入未过 2,035 → 准入通过 177 → 动态未过 24 → 经理门 34 → 持仓待核 104 → 风险门 1 → 合格 14 → 正式 11。
- 漏斗（增强）：准入到达 878 → 准入未过 856 → 准入通过 22 → 动态未过 0 → 经理门 7 → 持仓待核 13 → 风险门 0 → 合格 2 → 正式 2。
- 覆盖：严格到期 7,785/7,998=97.3368%；普通到期 7,785/7,939=98.0602%（unknown_or_unverified_due=154）；全量 7,900/8,756=90.2238%；到期证据构成 7,785/0/10/144。
- 日报指标计数：记录 8,478 / 至少一周期有值 8,000 / 近1年有值 7,381 / 近1年实际截止同日 6,960 / 截止更早 421。

## 6. 边界与未决

- 增强榜仍有 13 只持仓待核：其定期报告证据不完整或缺失，`credit_issuer` 等约束未证；未放宽。
- 稳健榜 103 只持仓待核：`credit_top3`、`convertible`、`credit_issuer` 仍未知；当前无一只满足“仅缺 convertible/credit_issuer”的报告证据闭合条件，需完整持仓/发行人级来源。
- 5 只报告证据 `complete=0`（014712、020002、020012、519188、519189）：多为多基金共用公告、正文版式差异或页数不全；解析器不完整时显式拒绝收紧。
- 20 个缺失 raw sha 版本被跳过（所有键已由其他版本解决）；Q1/Q2 未全量重审。
- 策略实验仅当前截面，未做样本外滚动、IC 置信区间下界、DSR≥0.95；研究规则只进隔离影子，不替换正式规则。
- `backup --verify` 10GB 库超时、多契约清理仍为运维遗留。
