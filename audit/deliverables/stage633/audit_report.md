# Stage 6.33 审计报告 — 目标日校验、API 能力矩阵、分红/日期证据、分类与真实成本、研究体验

- 版本：`1.8.0`；部署镜像 `fundana:1.8.0`，image `sha256:3ffd7c79f3520aac7e8b2595a6ef27106d5ee06bc63362118e237e6ea8128004`（GIT_SHA `db2d670adddd2cbb87644f1d1739b78a715249af`）
- 部署提交：`db2d670`（`9abe009..db2d670`）；tag `v1.8.0` peeled 指向 `db2d670`
- 恢复点：`backups/20261217T131918-pre-1.8.0`（valid/protected/含 raw，11,434,909,489 字节，耗时 2,382.2s，recovery_point `79b2632269baa7c98601fd329678b784`）
- 迁移：`0083_purchase_fee_snapshot.sql`（low risk；`screen_run_input.purchase_fee_pct`；schema 0083，healthz 报告 100 表）
- 当前正式榜单：**Gen111** `3d0892f54a0f422a8072aa64face434f`（`20261217T143419-screen-693f33`，`rescreen 20261217T143415-rescreen-bb8eeb`，context `e01bddc6d59dadf2dc784083d6a35582`，nav/metric 2026-12-16，`fundana-risk-2026.12.6`）
- 日报：`manual-2026-12-17T14:35:33+08:00#r10`（`formal_publication`，绑定 Gen111 / screen `693f33` / context `e01bddc6…`）
- CI（部署提交）：`49995392402`（`db2d670`）backend / browser / frontend-static 全部 success；artifact `browser-artifacts` 651,245 字节，digest `sha256:88c0658fadc3afb06a107d1790f5fe63e9f8a01ad550747f0d84e252f53d9eee`
- 生产验收：**20/20 checks**、8 张 1440/390 截图、0 pageerror（`audit/ui/stage633/deployed/`）
- 测试：最终镜像内全量 **2,198 tests OK（skipped=13，285.966s）**；本地定向 `tests.test_stage626 tests.test_stage633 tests.test_release_version` 28 tests OK；本地全量见 `source_test_results.json`

## 1. 结论摘要

1. **目标日交叉校验修复并真正生效**：`collect_status` 强制实时抓取（`allow_cache=False`）；`src_snapshot_status` 按 `business_date` 整日替换，清除了同日重跑残留旧 raw_sha 覆盖新日期的问题；`check_daily` 仅在显式 `nav_as_of` 时启用目标日过滤，只有 `date_a == date_b == nav_as_of` 计入可比/通过，其余记 `non_target_date` 或 `undetermined`。修复前 `daily-20db890814f9351d` 只有 27 条同日 pass，正式候选全部缺少目标日校验，`publish` 被 `validation_formal_target` 正确阻断；修复后 `daily-6b18ef9bfa0846ff`：`unit_nav` pass **7,897**（date_a=date_b=2026-12-16）、non_target_date 570、undetermined 249、不一致 0.00%，13/13 正式候选逐只通过，门禁 `validation_formal_target` pass，Gen111 正常发布（未使用 `publish --force`）。
2. **API 能力矩阵落地**：`api_audit.py` 实测 17 个公开端点全部 HTTP 200；明确 `em_status_snapshot` 服务端硬上限 **30,000** 行 < 目录 **30,927**（约 927 只不在快照内）、`em_lsjz_nav` 分页（样本总 1,405 条）、`em_pzd` 全历史、公告正文、分红公告 type=2、蛋卷/腾讯“不同供应商但上游未证实”，以及无法从现有接口获得的完整组合/发行人集中度/评级/精确久期/历史逐日限购/实时估值（fundgz 下线）。矩阵见 `api_capability_matrix.json`。
3. **分红与日期证据闭环**：新增 `fundana/dividends.py` 与 CLI `dividends`，联合 `em_lsjz_nav`（FHFCZ/FHFCZ10/FHSP）与 `em_fund_announcements(type=2)`/正文核验写入 `fund_corporate_action(source='em_dividend')`；010803 三次分红、019161 一次分红为 `CONFIRMED`，其余为 `VENDOR_DECLARED`。`nav-evidence-repair --date 2026-12-16` 用 lsjz 逐只核验 10/10 解析，最终 2026-12-16 净值 7,902 行、`date_evidence` NULL=0（provider_dated 1,639 / change 6,263，flat_unproven 0）。收益链优先确认分红，避免与 `DERIVED_SERIES` 重复计入。
4. **基金分类与真实成本修复**：清除“中国债券总指数”误命中“国债”的字符串匹配；`risk_gate.is_rate_like` 不再把全部指数基金自动视为利率债；风格证据记录法律类型/管理方式/实际敞口。迁移 `0083` 将 `purchase_fee_pct` 冻结进 `screen_run_input`；`effective_purchase_fees` 按 1 万元档真实匹配 `rate_pct/discount_pct/fixed_cny`，无金额边界的固定费档（如 010053 固定 1000 元）不推定适用，生产引擎缺申购费标 `fee_missing`，不再默认免费或统一一折。Gen111：010803 purchase_fee 0.06%、022842 0.40%、023040 0.40%、003452 0.03%、010053 null（缺档显式缺失）。
5. **研究筛选体验升级**：候选分层 API 返回 1周/1月/3月/6月/1年收益、真实 Sharpe/Sortino/Calmar、成本、规模、任职天数、申购状态、报告期/覆盖度；前端修复排序回退、修复 UTF-8 分层筛选控件、增加收益/回撤/成本/规模/任职/申购状态多维筛选、15 列真实 CSV 导出、同榜分层缓存复用；详情展示通过项/未通过项；分层漏斗的 `holdings_violation` 与列表一致。20/20 生产验收全部通过，含真实排序断言（Sharpe/1月/费率）、多维筛选 68→50 行分页、CSV 116 行 15 列头、390 移动端无横向溢出。
6. **自动调度与发布可靠性加固**：容器调度器默认 07:30/22:50，周末/节假日跳过，覆盖不足/未证实标签有界重试 3 次/600s，失败告警，心跳记录 generation/publication/refresh/screen/publish 阶段；`signature.should_skip` 即使 `force=True` 也禁止重发相同签名，签名仅读本轮公式契约，签名/预检查异常 fail-closed。`coverage_evidence.latest_status` 不再被临时 `collect --domain status --mode daily` 运行遮蔽，改跟随 rescreen 候选上下文（修复 `/api/v1/coverage/status` 曾显示 unverified 的问题）。
7. **策略实验仅 RESEARCH_ONLY**：Gen111 截面消融 A：稳健固定综合分失败 520 只中，仅改综合分后动态门槛仍 520 只失败（0 只通过），牵涉 390 个家族；B：增强严格外层失败 42 只，若七项中 4 项即可通过 21 只/17 个家族，但按当前下游 manager/holdings/risk 真实复核 0 只通过。IC 置信区间下界与 DSR≥0.95 未完成，正式阈值未改。

## 2. 问题与修复

| 问题 | 根因 | 修复 | 证据 |
|---|---|---|---|
| 发布被 `validation_formal_target` 阻断，正式候选无目标日 pass | `src_snapshot_status` 只 upsert 本轮出现 code，同日重跑残留旧 raw_sha；`_raw_snapshot_dates` 解析旧 raw 得 12-15，而状态行已是 12-16；25,904 个目标日行被误判 `non_target_date` | `collect_status` 整日 DELETE+INSERT 替换；`check_daily` 显式 `nav_as_of` 才做目标日判定；非目标日独立分类不进入分母；门禁增加 `validation_formal_target` 与空分母硬阻断 | 修复前 batch `daily-20db890814f9351d` pass 27；修复后 `daily-6b18ef9bfa0846ff` unit_nav pass 7,897 / non_target 570 / undetermined 249 / 0 mismatch；13/13 formal pass；Gen111 发布 |
| 同日旧 raw 覆盖新日期 | 见上 | `collect.py` 整日替换修复（提交 `9a8b9f0`） | `tests/test_stage633.py::test_non_target_cannot_count_as_comparable` |
| 分类：“中债综合/中国债券”误判利率债；指数基金自动 rate | 基准关键词过宽；`is_rate_like` 对 `bond_index` 无条件 True | `fuse/style.py` 清理基准关键词；`risk_gate.is_rate_like` 仅按名称/基准证据判；风格证据记录法律类型/管理方式/敞口 | 单测 `test_china_bond_token_does_not_match_guohai`、`test_credit_index_is_not_rate_like`；Gen111 style counts bond_rate 305 / bond_index 752 等 |
| 成本统一默认一折；缺申购费视为 0 | `effective_purchase_fees` 取 max rate 打一折；无阶梯默认 | `0083` 迁移 + `fees/holding.py` 读 1 万元档真实 `discount_pct/rate_pct/fixed_cny`；无边界固定档不推定；`screen/engine.py`/`pit.py` 接入并标 `fee_missing` | 单测 `test_tier_discount_is_used_not_flat_one_tenth`、`test_missing_purchase_fee_is_not_free_in_production_engine`；Gen111 实际成本样例见上 |
| 日期证据 NULL / flat_unproven 10 未证 | `em_pzd` 写入未标 provider_dated；历史 NULL；lsjz 解析字段缺失 | `parsers.parse_lsjz_rows` 补 FSRQ/DWJZ/LJJZ/JZZZL/SGZT/SHZT/FHFCZ/FHFCZ10/FHSP；`navresolve.confirm_from_lsjz` 与 repair CLI 逐条核验 raw；`universe._evidence_block` 计入 provider_dated | repair run `20261217T140753-nav-evidence-repair-aaa9b0`：lsjz 10/10 resolved；2026-12-16 NULL=0，provider_dated 1,639 / change 6,263 |
| 分红事件未入事实表、收益链可能重复计入 | 无分红采集/公告核验模块 | 新增 `dividends.py` + CLI；公告列表/正文匹配代码/除息日/金额才 CONFIRMED；收益链优先 confirmed，去重 DERIVED_SERIES | run `20261217T142133-dividends-a4741f`：8 events / 4 confirmed（010803 3 + 019161 1）；010803 06-15 0.0122、09-28 0.0063、12-10 0.0069；019161 11-09 0.013 |
| 2026Q1/Q2 持仓与 raw 不一致 | 历史季度未全量重审；披露门槛 85% 过宽；>110% 自动判污染 | `holdings_repair.repair_from_raw` 全量 `--periods 2026Q1,2026Q2` 逐键 SHA/报告期/SQL 过滤；门槛改 98%；仅当合计>110 且超过债券占净比 1.5 倍才 suspect；`report_evidence.upsert` 不完整不覆盖 complete | 实跑 `20261217T141123-holdings-repair-edf08e`：15,275 键、mismatched 4,250、src_replaced 377、canonical_replaced 4,250、ledger_written 4,250、unresolved 0、errors 0；复跑 dry-run `1ea287` mismatched=0 |
| 报告证据历史 18 行中部分未完整/旧记录需保留 | 之前部分候选 complete=0 | 重抓重点 11 只（run `1946ae`：10 complete、1 仍保留既有 complete），`report_evidence.upsert` 不覆盖已有 complete | `fund_report_evidence` 2026Q3 共 18 行/18 complete=1；010803 等风险证据仍完整 |
| 分层 UI 控件乱码、CSV 列头与数据错位、排序交互慢、漏斗与列表不一致 | 源码中文损坏；CSV 头只有 10 列而数据 15 列；每次交互重拉 layers；funnel holdings_violation 统计全层而非 L8H/L8R | 修复 app.js UTF-8；CSV 头补申购状态/1年成本%/夏普/规模/经理任职天；同榜缓存 layers；funnel 仅统计 L8H/L8R 并与列表一致；详情显示通过/未通过项 | 提交 `f3c3bd4`/`619076b`；20/20 UI checks；`layer_sort_*_real`、`layer_csv_export_real`、`funnel_pending_matches_list` |
| `/api/v1/coverage/status` 曾显示 unverified | `coverage_evidence._candidate_context` 只看最新 `mode='daily'`，被临时 `collect --domain status --mode daily` 运行遮蔽 | 查询 `mode IN ('daily','rescreen') AND notes NOT LIKE 'domain=%'`，跟随最新 rescreen 上下文 | 提交 `db2d670`；单测 `test_domain_collect_run_does_not_mask_rescreen_context`；生产 status qualified、evidence `d6ed5478cd4e`、due_strict 97.4619% |
| 调度器旧槽位/重试/签名不可靠 | 调度窗口与重试未覆盖；force 可重发相同内容；签名读取混淆契约 | `deploy/docker/scheduler.py` 07:30/22:50 + 节假日/周末跳过 + 有界重试 3/600s + 失败告警 + phase 心跳；`publish/signature.py` 只读本轮公式契约，should_skip 对 force 生效；签名/预检查异常 fail-closed | 单测 `test_docker_scheduler.py`/`test_publish_signature.py`/`test_scheduler.py`；生产 heartbeat 文件记录 slots/next_run/last_outcome |

## 3. 生产变更与门禁

1. **恢复点**：`backup --out /backup --label pre-1.8.0 --include-raw` → `backups/20261217T131918-pre-1.8.0`，valid/protected/含 raw，7 件制品 sha256，耗时 2,382.2s；备份期间 publication 稳定在 Gen109，reports 指针与 DB 一致。
2. **迁移**：`0083_purchase_fee_snapshot.sql` 于 14:07:00 应用（sha256 `684fc4cf…`，low risk）；healthz `code_version=1.8.0`、tables=100。
3. **数据治理**：`nav-evidence-repair --date 2026-12-16`（`aaa9b0`）；`report-evidence` 重点 11 只（`1946ae`）；`holdings-repair --from-raw --periods 2026Q1,2026Q2` 实跑/复跑（`edf08e`/`1ea287`）；`dividends --codes 010803,019161,009615,003167 --pages 14`（`a4741f`）；`collect --domain status --mode daily`（30,000 行 fresh）→ `fuse --business-date 2026-12-17`（`ac4c5a`）。
4. **受控重筛与发布**：因库存差异多次 rescreen；关键节点：
   - `rescreen 20261217T142345-rescreen-297de7` → screen `2b39dd`，`publish` 被 `validation_formal_target` 阻断（定位目标日映射 bug；正确的 fail-closed）；
   - 提交并部署 `9a8b9f0` 后 `rescreen 9c17cc` → screen `efb44a`，cross batch `daily-355e57082c1f116b` 仍有旧快照污染：因 collect 整日替换修复但当时未重采 status，publish 再次被阻断；
   - 重新 `collect --domain status --mode daily`（整日替换）后 `rescreen 9b0107` → screen `8c5790`，cross batch `daily-b2f6c9e5c0d204bf` 修复为 unit_nav pass 7,897；发布 **Gen110** `7beaa14f…`（中间发布，随后被替换）；
   - 因 `holding.py` 固定费无边界档修正部署 `076149d` 后，`rescreen bb8eeb` → screen **`693f33`**，cross batch `daily-6b18ef9bfa0846ff`，目标日 13/13 pass，**Gen111** `3d0892f5…` 发布成功（0 block / 5 warn；未用 `--force`）。
5. **UI/API 修复部署**：`f3c3bd4`（UTF-8 筛选/详情阈值说明/ablation A）、`619076b`（funnel/CSV/缓存）与 `db2d670`（coverage status）迭代部署；最终镜像 `3ffd7c79…`，api/scheduler healthy。
6. **日报**：`daily_report.generate(... business_date=2026-12-17, result=Gen111...)` → `manual-2026-12-17T14:35:33+08:00#r10`（`formal_publication`；绑定 Gen111/screen `693f33`/context `e01bddc6…`；metric 8,478/8,000/7,381/6,960/421；到期证据构成 7,795/0/0/144）。说明：本次为受控重筛后手工绑定新 publication 生成，不是自然调度窗口产物；自然 3 个应披露交易日的调度验收仍待完成。

## 4. 验收结果

- **API**：`/api/v1/healthz` → `code_version=1.8.0`、`tables=100`；`/api/v1/publications/current` → Gen111、run `693f33`、nav/metric 2026-12-16；`/api/v1/report/daily` → r10 `formal_publication` 绑定 Gen111；`/api/v1/coverage/status` → qualified、evidence `d6ed5478…`、due_strict 97.4619%、full 88 90.2238%；`/api/v1/rankings/layers?board=bond_stable` → counts/funnel 一致（formal 11 / research 115 / pending 104 / violation 2 / near 592）；`bond_enhanced` → formal 2 / research 15 / pending 13 / near 67。
- **页面**（`audit/ui/stage633/deployed/`，20/20）：
  - 稳健榜：正式 11 行；研究候选 115，筛选控件存在；
  - 研究候选排序：Sharpe 前 5 = `018594,016662,013864,016210,261002` 与数据一致；近 1 月排序真实变化；费率升序前 3 = `018138,002486,009615`；
  - 多维筛选（收益≥3.0%、回撤≤2.0%、成本≤0.9%）→ 期望 68 条，页面 50 行/页，meta「共 68 条」；分页 1–50 → 51–100；
  - CSV 导出 116 行（表头 + 115 行），15 列含 代码/名称/风格/近1年收益%/最大回撤%/状态/原因/披露范围/覆盖率%/报告期/申购状态/1年成本%/夏普/规模(亿)/经理任职天；
  - 增强榜正式 2 行、持仓待核 13 行；010803 详情含「持仓风险证据」「定期报告证据」「通过 x/y」；日报卡片显示「证据构成：已验证 7,795 · 历史兼容 0 · 未证 0 · 缺行 144」，Gen111 与 Markdown 一致；390 移动端无横向溢出、筛选与 50 行候选可用；0 pageerror。
- **测试**：最终镜像内全量 **2,198 tests OK（skipped=13，285.966s）**；本地定向 28 tests OK；`tests/test_stage633.py` 9 项覆盖目标日/分类/成本/签名/分红/证据口径；新增 `test_stage626.py` 1 项覆盖 collect 遮蔽。本地全量与 CI 结果见 `source_test_results.json`。
- **策略实验**：`strategy_ablation_result.json`（Gen111，RESEARCH_ONLY）已写；未改正式阈值。

## 5. 关键数据事实

- Gen111：稳健正式 11（019161、472007、009615、008875、018594、018138、009593、011880、008761、006645、006934）/ 合格 11 / 去重排除 3 / 研究候选 115 / 持仓待核 104 / 持仓超限 2 / 接近门槛 592；增强正式 2（010803、003167）/ 研究候选 15 / 持仓待核 13 / 接近门槛 67；八榜 counts：core 3 / core10 1 / long 1 / watch 94 / locked 12 / rookie 30。
- 漏斗（稳健）：准入到达 2,192 → 未过 2,016 → 通过 176 → 动态未过 22 → 经理门 34 → 持仓待核 104 → 风险门 1 → 合格 14 → 正式 11（另有持仓超限 2）。
- 漏斗（增强）：到达 891 → 未过 867 → 通过 24 → 动态未过 0 → 经理门 9 → 持仓待核 13 → 风险门 0 → 合格 2 → 正式 2。
- 覆盖：due_strict 7,795/7,998=97.4619%（slack 36）、due_97 7,795/7,939=98.1862%、full 7,900/8,756=90.2238%；到期证据构成 proven 7,795 / legacy 0 / unproven 0 / missing 144。
- 目标日校验：batch `daily-6b18ef9bfa0846ff` 17,183 行；unit_nav pass 7,897 / non_target 570 / undetermined 249；nav_date 同批 pass 7,897 + soft_lag 570；13/13 正式候选有目标日 pass。
- 净值日期证据：2026-12-16 7,902 行，NULL=0；em_b1 change 6,261 / provider_dated 1,576；em_pzd change 2 / provider_dated 63。
- 分红：`fund_corporate_action(source='em_dividend')` 8 行（010803 3 confirmed；019161 1 confirmed；010803/019161/009615/003167 共 4 个 VENDOR_DECLARED 历史或未匹配公告事件）。
- API：17 源 HTTP 200；em_directory 30,927；em_status_snapshot 30,000（硬上限）；em_nav_snapshot 26,048；lsjz 样本 1,405 条分页；em_index_kline 5,786；dj_nav/tx_nav 上游未证实；fundgz 下线。

## 6. 边界与未决

- **未自然验证**：连续 3 个应披露交易日的自然调度验收未在当日完成；今天 07:30 调度因修复前覆盖不足 `controlled_skip`（due_strict<97）；14:30/14:35 属受控重筛手工发布。下一阶段须在 22:50 及后续自然交易日观察。
- **API 能力边界**：em_status_snapshot 30000 上限少于目录 30,927；无法获得完整组合/发行人集中度/评级/精确久期/历史逐日限购/实时估值；蛋卷/腾讯独立性未证实，跨供应商校验仍 warn。
- **持仓/报告证据**：稳健 104 只、增强 13 只持仓待核（credit_issuer 等未证）；Q1/Q2 巡检修复 4250 条但更早季度未全量重审；raw_missing 10（Q1/Q2 跳过的版本，键均由其他版本解决）；报告证据 `fund_report_evidence` 2026Q3 18/18 complete，后续报告期需巡检。
- **策略**：IC 置信区间下界、DSR≥0.95、样本外滚动未完成；消融仅当前截面 RESEARCH_ONLY。
- **运维遗留**：开发中断留下一个 14:13 `dividends` 探索 run（`722ec3`）状态 running，将由下一次 daily 的 `ops_health.reap` 回收为 abandoned（历史记录保留）；`backup --verify` 10GB 库超时与多契约清理仍未完成。
- **日期口径**：`date_evidence` 2026-12-16 已无 flat_unproven，但 provider_dated 计数变多属 lsjz/raw 核验后的正常结果；不将历史 publication 重新计算。
