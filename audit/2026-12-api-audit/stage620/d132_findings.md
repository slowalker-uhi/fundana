# D-132 前置核查：publication_metric_snapshot 是否为「发布当时的历史指标证据」

日期 2026-12-14 · 生产只读探针（mode=ro）· 脚本 audit/2026-12-api-audit/stage620/d132_probe.py · 数据 d132_result.json

## 结论

**成立：快照来自 fund_metric_invalid 归档、按 computed_at <= published_at < invalid_at 还原，逐值与归档行相等（1547/1547），不是从当前 fund_metric 现算的复制品。** 但今天 1475 行（95.35%）数值与 fund_metric 完全相同，只有 **72 行（4.65%）** 可与当前值区分；快照本身缺 return_basis 证据（见第四节）。

## 一、写入链（源码证据）

| 路径 | 位置 | 取数 SQL |
|---|---|---|
| 运行时 commit（provenance=live） | `fundana/publish/commit.py:472-482`（:474 调 write_snapshot，与发布同事务）；实现 `fundana/publish/metric_snapshot.py:129` | `:150` SELECT * FROM fund_metric WHERE fcode=? AND period_days=? AND formula_contract=?，`:153-155` 追加 AND (end_date IS NULL OR end_date<=?)。**不读 fund_metric_daily**（grep fundana/publish 命中 0） |
| 补数据（provenance=backfill） | `fundana/cli.py:749-758`（publish-metric-snapshot --backfill → reconstruct）；`metric_snapshot.py:455-506` | `:443-445` SELECT * FROM fund_metric ... AND computed_at<=?；`:438-441` SELECT * FROM fund_metric_invalid ... AND computed_at<=? AND invalid_at>?；两源并存且值不一致则跳过（:480-485） |

provenance 含义：live = 发布事务内冻结（write_snapshot 默认 source="live"，:131、:160-161）；backfill = 事后按归档还原（:499 硬编码）。**backfill 只能由 CLI 补数据路径写入，运行时 commit 不产生该值。** 写入用 ON CONFLICT ... DO UPDATE SET ... provenance=excluded.provenance（:108-116），补数据会覆盖 live。

computed_at 是可靠的「重写时间」：`fundana/metrics/engine.py:257` 每次 upsert 写 db.now_iso()，`:272-277` ON CONFLICT 更新全部列（含 computed_at）；归档由 `fundana/metrics/consistency.py:88-112`（invalid_at=now + 搬行 + DELETE）完成。迁移 `0077_metric_snapshot_provenance.sql:12-13` 定义该列。

## 二、生产验证（run 20261212T225733-screen-d8fcf4 / gen102 / 1547 行 / 221 只 / 7 周期）

时间线：指标计算 2026-12-12T22:53:56~22:55:49 → 发布 22:58:33 → 归档 2026-12-13T17:xx（invalid_reason=basis_reset，1547/1547）→ 当前重算 2026-12-14T09:08~09:10。

- 归档链：1547/1547 能在 fund_metric_invalid 按 computed_at = snapshot_at 找到同一行，六字段与 values_json 逐值相等；1547/1547 的 invalid_at > published_at；snapshot_at 全部落在 22:53–22:55（= 源行 computed_at，不是补写时刻，见 :498-499）。
- 当前 fund_metric：1547/1547 的 computed_at > published_at（12-14 09:08-09:10 已重写），live 候选全部落空 → 快照必然取自归档，与 provenance=backfill 自洽。

与 fund_metric 当前最新行的差值（1547 行在 SQL 内聚合）：

| 字段 | 差异行 | max|Δ| | 平均|Δ| | 分布 |
|---|---|---|---|---|
| annual_dec | 72 | 1.19e-4 | 1.13e-6 | 全部 <1e-3 |
| vol_dec | 72 | 1.05e-5 | 5.4e-8 | 全部 <1e-3 |
| mdd_dec | 8 | 4.49e-5 | 1.2e-7 | 全部 <1e-6 |
| sharpe | 72 | 2.36e-2 | 1.61e-4 | 5 行 ≥0.01 |
| sortino | 62 | 5.51e-2 | 2.92e-4 | 8 行 ≥0.01 |
| calmar_dec | 70 | 1.45e-1 | 5.19e-4 | 11 行 ≥0.01 |

- 行级：六核心字段全等 1475 行，有差异 72 行；按周期 7d 0 / 30d 1 / 90d 6 / 180d 10 / 365d 15 / 1095d 21 / 1825d 19。
- 与 fund_metric_daily(as_of=2026-12-11)：仅 1326 行有日快照（`fundana/metrics/engine.py:17` DAILY_PERIODS 不含 7 天），其中 1254 行六字段全等，72 行与上面同一批不一致 —— 两种参照给出同一批差异行。
- 差异机制：72 行的 nav_sig 与归档行完全相同，formula_contract 与 return_basis（daily_growth_pct/primary）字符串也未变，数值却变了 → 差异来自算式/口径实现变化，不是净值修订。这既是快照存在的价值，也说明 formula_contract 名称不足以钉住算式。

## 三、221 只是哪些榜

screen_pick 268 行 / 221 只（8 条榜，47 条多榜重复）：bond_watch 105、bond_core 42、bond_stable 36、bond_rookie 30、bond_long 20、bond_locked 13、bond_enhanced 12、bond_core10 10。快照 fcode 集合与 screen_pick 去重集合相等（两侧差集均 0）；221×7 = 1547。范围 = 本次发布的 8 条债券榜候选去重，不是全市场 8895 只。

## 四、证据缺口（不阻断，须写进 D-132）

1. values_json 不含 return_basis / basis_quality（0/1547）：fund_metric_invalid 无这两列，_archive_copy_columns（consistency.py:82-85）取交集时不带走 → 无法证明冻结值按哪个收益口径算出，而本次差异正是 basis_reset 引发。
2. provenance 会被补数据覆盖（:112-114）：即便 commit 时写过 live，事后 --backfill 会把同一主键行改成 backfill，行内不留「确实冻结过」的证据。
3. snapshot_at 写的是源行 computed_at（:498-499），不是补写时刻 → 没有独立时间戳证明 backfill 何时执行。
4. 1475 行与当前值全等是结构性结果（输入未变的行，归档值与现算值必然相同）；不能用「差值为 0」反推「快照没生效」，判定依据是归档链本身。

## 五、D-132 判断

**可以放行（条件式批准成立）**：快照确为归档证据，72 行已可区分，读端 apply_ranking_rows（metric_snapshot.py:222-291）也确实优先用快照值并标 snapshot_live_revised。建议把两条遗留项写入 D-132：把 return_basis/basis_quality 纳入快照（或让 _archive_copy_columns 一并归档），以及补数据不覆盖 live（另起列或在 upsert 的 WHERE 中排除 provenance=live 的行）。
