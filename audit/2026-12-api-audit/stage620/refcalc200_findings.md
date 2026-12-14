# Stage 6.20 · 独立复算 200 只（as_of=2026-12-11，period_days=365，fundana-risk-2026.12.1）

## 1. 结论：**部分可确认**

| 层 | 结论 | 依据 |
|---|---|---|
| 公式层（收益序列 → 7 项指标） | **可确认** | 独立复刻 build_window/resolve_returns/risk.compute，7 项指标逐只全等（total/annual/vol/mdd/sharpe 200 只、sortino/calmar 199 只——1 只 prod 为 NULL），max abs diff = **0.0**（tol 1e-9）；rf=1.64%、freq=n/years、caps 反解一致 |
| 收益口径层（净值/事件 → 收益序列） | **不可确认** | 3 类未治理（U1–U3）+ 1 只未解释；prod 与独立链 total 差 P50 **0.1609pp** / P90 **2.6259pp** / max **7.5642pp**，\|Δ\|>1pp **54/200**、>2pp **30/200**、>5pp **3/200** |

不允许说“基本一致”：54 只差 >1pp，其中 3 只差 >4pp 且机制明确指向生产侧缺陷。

## 2. 样本与口径
- 分层：primary/proxy_accum 池 7,384 抽 120；sortino_cap_hit 池 1,597 抽 40；短债（style_code LIKE '%short%' = bond_short，fund.type_group 全库只有 'bond'）池 927 抽 40。random.seed(620)，200 只无重复。
- 复算口径对齐：rf=1.64%、mar=0、freq=max(1,min(252,n/years))、annual 用 span/365.25、mdd 取 \|x\|（ref 为负、prod 为正，200/200 符号相反）。
- 容器只读连接 `file:/app/var/db/fundana.db?mode=ro` + uri=True。

## 3. 机制（读码 + 逐日取证）
- `fundana/metrics/engine.py:47-64` load_series：全日期剔除 date_evidence ∈ (flat_unproven, unproven_no_reference)。样本内命中 0（mechanism_hits.date_evidence_filter=0）。
- `fundana/metrics/window.py:105-121` build_window：start=as_of-365，窗口取 nav_date **>** start，anchor=最后一个 <= start 的观测。
- `fundana/metrics/window.py:173-180` split_ratio/split_kind：unit 与 acc 同比例（\|su-sa\|<=1e-6）即判为“拆分候选”，比例不在 CLEAN 集合（0.1/0.2/0.25/0.4/0.5/1.5/2/3/4/5/10 及 1/整数）即为 unproven。
- `fundana/metrics/window.py:236-239`：unproven 拆分日 **直接丢弃该观测**（dropped+1，prev 前移，不产生收益）。
- `fundana/metrics/window.py:297-373` _return_series：其余行优先用 growth_pct/100；growth 缺失或伪零时 reconstruct_return 按 Δacc/prev.unit 或 Δnav/prev.unit 还原（192 只存在此类行，其中 33 只该段影响超过口径差）。
- `fundana/metrics/window.py:410-460` resolve_returns：growth 覆盖率 >=90% 走 daily_growth_pct（样本 200/200 全是 primary）。
- `fundana/metrics/risk.py:63-174`：total=wealth-1、annual=wealth^(1/years)-1、freq=n/years、mdd=1-w/peak（正）、calmar=annual/mdd。

## 4. 归因计数（200 只，按影响量而非“是否存在”定标签）
| 标签 | 数量 | 明细 |
|---|---|---|
| gap_splice | 36 | split_drop_real_move **3**、reconstructed_from_level 33 |
| basis_chain_vs_accnav | 152 | ref_unit_chain_missing_distribution **55**、growth_rounding_vs_nav 97 |
| sample_edges | 3 | 003310/006949/017682，最大 0.0657pp |
| aligned | 8 | 全部 7 项均在材料性地板内 |
| unexplained | **1** | 024300，0.0557pp |

机制命中：basis_chain_vs_accnav 200（每只 growth 链与 unit 链都有差）、sample_edges 5、date_evidence_filter 0、formula_params 0。

## 5. 逐日对齐（差异最大 10 只，全部可定位到具体日期）
| fcode | 差(pp) | 分叉日 | 当日事实 |
|---|---|---|---|
| 020845 | -7.564 | 2026-01-07 | unit/acc 1.0285→0.9515（-7.49%），growth=-7.49，无事件行 → 被当 unproven 拆分丢弃 |
| 020943 | -6.763 | 2026-03-24 / 09-24 | unit -4.08%/-2.42% 而 acc -0.01%/+0.09%，growth 跟 acc → 分红未入事件表 |
| 000815 | -5.180 | 2026-12-03 | unit -4.98% vs acc -0.01%，growth -0.02 |
| 008897 | +4.710 | 2026-11-27 | unit/acc 0.7988→0.8409（+5.27%），growth=5.27 → 丢弃 |
| 011683 | -4.692 | 2026-08-21 | unit -4.37% vs acc -0.01% |
| 015341 | -4.627 | 2026-07-10 | unit -4.52% vs acc 0.0% |
| 000080 | +4.310 | 2026-11-27 | unit/acc 1.294→1.3606（+5.15%），growth=5.15 → 丢弃 |
| 016260 | -4.218 | 2025-12-25 | unit -3.99% vs acc 0.0% |
| 008498 | -4.129 | 2026-12-11 | unit -3.93% vs acc +0.03%（除息日=as_of） |
| 006962 | -3.910 | 2026-06-15 | unit -3.63% vs acc +0.01% |

## 6. 未治理 / 未解释（单列，不并入“浮点误差”）
**U1 split 启发式误删真实涨跌（生产侧方法缺陷）**
- 样本 3/200；全库 56 只有 split_unproven 标记，128 个被丢弃日中 **122 个 growth 与净值变动一致**（=数据源记为真实涨跌），影响 **51 只**。
- 影响：中位 **6.34pp**、P90 17.61pp、max **226.10pp**（013835 2026-10-09 +221.46% 被丢）；56 只中 47 只影响 >2pp。
- 判据：acc==unit 的基金（从未分红）任何 >5% 单日涨跌都满足 unit/acc 同比例；008897 与 000080 同日（2026-11-27）+5.27%/+5.15% 同向，属行情而非拆分。
**U2 事件表缺分红（数据治理项，prod 正确 / ref 错误）**
- 57/200 只存在 unit 与 acc 单日分叉 >0.3pp 而 growth 跟 acc（其中 55 只被定为主因）；fund_corporate_action 对这些基金窗口内 0 条。
- 26/200 只 acc 恒等式差 >0.5pp（020845 7.56、008897 4.71、000080 4.31、003452 1.35、470059 1.31、009278 1.22、530017 1.13）。
**U3 未解释 1 只**：024300，total 差 0.0557pp（basis_part 0.0258 / recon_part 0.0299，无分红日、无丢弃日）。

## 7. 复算方的边界（refcalc 自身缺陷，不能当裁判）
- 只用 unit_nav + fund_corporate_action，事件按除息日精确匹配；57/200 只分红缺失 → ref 把分红记成亏损（530017 2026-01-14：unit -1.85% vs acc -0.10%）。
- sqrt(252) + 首末点跨度，与 prod 的 freq=n/years、return_span_days 不同。
- mdd 为负（prod 为正），200/200 全部符号相反。
- 窗口 >= as_of-365（prod 为 > start + anchor），首日差 1 天。

## 8. 产物与复现
- 脚本：`audit/2026-12-api-audit/stage620/refcalc200.py`
- 结果：`audit/2026-12-api-audit/stage620/refcalc200_result.json`（含 funds 200 只逐只明细、top10 逐日对齐、population_split_check）
- 全库 split 影响：`audit/2026-12-api-audit/stage620/_split_impact.json`
- 复现：`docker exec -i fundana-api python - < audit/2026-12-api-audit/stage620/refcalc200.py > .../_refcalc200_raw.json`
- 未改生产代码、未写生产库、无 commit。
