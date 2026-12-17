# Stage 6.31 审计与交付报告 — 持仓污染修复、债券分类、ETF 目标日补采与 Gen106

- 部署版本：`1.6.0`；镜像 `fundana:1.6.0`，image `sha256:a5dbbbd65406d028338737074590281a739ac10cdde55f29ddd08c86110f88b9`
- 部署提交：`96e566a`（`a0af735..96e566a`：`a6ffa4e` 功能 → `96e566a` 修复候选 raw 年份范围）
- 恢复点：`backups/20261217T083733-pre-1.6.0`（valid/protected/含 raw，10,750,992,665 字节，recovery_point `2182752883f34ae6d2799f60ffa16182`）
- 当前正式发布：**Gen106** `2b9a08ee27fd4570b9a7a6e5494722b7`（`20261217T093410-screen-b11a9d`，nav/metric 2026-12-16，`fundana-risk-2026.12.6`）
- CI：`49952403466`（0af7c76）backend/browser/frontend-static success，image 两 job 默认跳过；前序 `49945012106`/`49943763163` 因 CHANGELOG 顶版本未同步失败（历史保留）
- 生产验收：19/19 checks、8 张截图、0 pageerror（`audit/ui/stage631/deployed/`）

## 1. 本轮直接修复

| 问题（上轮审计） | 修复 | 生产结果 |
|---|---|---|
| 持仓跨季度污染（137 只风险候选 47 只不一致） | `collect_zqcc_one`/`collect_zqcc_year` 整期替换；`fuse.style` 重写前删除该期旧行；新增 `holdings-repair --from-raw`（raw SHA256 校验，按报告期重建 src/canonical/披露版本台账） | 两轮修复 146 只风险候选、186 个报告期键：80 期 src 替换、186 期 canonical 重写、185 条 `cross_quarter_repair` 版本；010803 2026Q3 **9 行/65.63% → 5 行/45.41%** |
| 债券分类误判（11国开09 被 110 前缀判可转债；九位 132 代码被误判） | `classify_bond_name` 先认名称（转债/二级资本/永续/国开农发国债/信用词），代码前缀仅限六位交易所代码 | 014257、015771 由 `bond_convertible` 纠正为 `bond_pure`；110209=rate，132380049=credit，132580007=other |
| 自动日更被 96.67% 严格覆盖阻断，但 53 只 ETF 已公开 | `plan_gaps(prefer_etf=True)` 目标日优先 ETF；`gap_recovery_batch` 40→80、`round_cap` 100→120 | 09:12 daily 补采 **53 只 ETF**；严格到期 **7,785/7,998=97.3368%**、全量 **7,900/8,756=90.2238%**；发布 Gen105 |
| Gen105 后有 9 只新进入风险门的候选未修复 | 二次 `holdings-repair --from-raw --codes <9>` | 7 期不一致修复；`--force` 重跑同一业务日（不绕过覆盖门）发布 **Gen106** |
| 旧发布配额模式冒充独立 50；超限显示为待核 | `board_layers` 从 `publication_gate` 读取冻结配额模式；`holdings_violation` 与 `holdings_pending` 分离 | Gen106 独立模式 cap 50；稳健 正式 11/合格 11/未展示 0/折叠 3/待核 102/超限 2/接近 594；增强 0/0/0/0/15/0/64 |
| 榜单主表被变化中心压在首屏下；切榜 URL 不同步；分层 CSV 导错 | 主表移到变化中心前；`setBoard` 同步 URL 并清 `layer`；分层 CSV 客户端导出；新增「持仓超限」分层 | 1440 视口首行基金在首屏内（`rowTop < 900 < changesTop`）；切榜 URL 同步；19/19 通过 |

## 2. 关键业务结论

- **稳健榜从 3 只恢复到 11 只**，且是全部合格候选（`qualified_hidden=0`、`dedupe_excluded=3`），不是靠放宽门槛：12-16 严格覆盖 97.3368%、全量 90.2238%，全部现行门禁通过。
- **增强榜正式 0 只**：010803 修复后 2026Q3 仅 5 行、覆盖 48.27%，未观测 48.66% 无法证明不含可转债/信用集中，按证据门进入「持仓待核」；15 只增强持仓待核、64 只接近门槛。**没有为了凑数量放宽证据门或保留污染数据**。
- **Gen105 → Gen106**：Gen105 为 09:12 补采后首次 12.6 发布；Gen106 为修复 9 只新增风险候选后的重跑，稳健正式成员仍 11 只，`010247` 由 L8R/超限纠正为 L8H/待核，`holdings_violation` 从 3 降为 2。
- 报告：`20261217T092840-daily-2f471a#r7`（formal_publication，Gen106，contract 12.6，计数 8,478/8,000/7,381/6,960/421）。

## 3. 未完成与风险

1. 增强榜仍为 0：需要新增基金合同/完整持仓来源，不能仅靠现有季报前五大；本轮未降门槛。
2. 本轮修复 146 只进入风险门的候选，尚未对 7,700+ 只基金全部历史报告期做全量巡检（`holdings-repair --from-raw` 已具备能力，可按年分批）。
3. 010803 等分红仍为未公告推断（部分口径）；000465 仍为 growth 降级近似。
4. 11-17 其余缺口、新契约 forward cohort、策略 IC/DSR 仍未完成；`backup --verify` 在 10GB 库超时、多契约清理仍待做。
5. 2026-12-17 09:23 的 manual daily 为 `no_new_effective_date`（同日已发布），未改变正式榜；09:28 的 `--force` 重跑仅用于把 9 只新增风险候选的修复写入同一业务日的新发布，未绕过覆盖率/质量门禁。
