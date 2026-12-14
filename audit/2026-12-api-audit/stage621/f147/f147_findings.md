# F-147 结论：21.176 / 19.53 点是「母体不一致」的度量伪差异，不是 cap 的效应

**判定**：Stage 6.20 的 `mean_abs_pct_delta` 把两件事混在一个数里——分子用**风格内母体 + 截断值**，
分母用**整域母体 + 原始值**。拆开后：cap 只贡献 2.645 点（sortino）/ 0.153 点（calmar），
母体切换贡献 20.645 / 19.191 点。**生产 `compute_percentiles` 本身没有计算缺陷**（66,917 个分位值位级复现，0 mismatch）。
但 cap 确实有一个真实副作用：**它被当作评分输入**，于是 61% 的短债基金 sortino 分位并列在 69.409。
## 1. 复现 Stage 6.20（完全复现）

```
docker exec -i fundana-api python - < audit/2026-12-api-audit/stage621/f147/repro.py \
  > audit/2026-12-api-audit/stage621/f147/f147_result.json
```

| 指标 | Stage 6.20 原值 | 本次复现 | 一致 |
|---|---|---|---|
| sortino mean_abs / p90 / gt5 / rho / n | 21.176 / 43.589 / 2563 / .5558 / 3131 | 21.176 / 43.589 / 2563 / .5558 / 3131 | ✅ |
| calmar mean_abs / p90 / gt5 / rho / n | 19.53 / 43.681 / 2428 / .616 / 3131 | 19.53 / 43.681 / 2428 / .616 / 3131 | ✅ |

六个数字全部位级复现。母体 3132 = 3079 可投域 + 53 只 `L5.5`（成本超限，`engine.py:324`），
这 53 只的 `percentile_pool` 是 `l1_pass` 而非 `investable`（生产母体实为 3079）。
## 2. 同一母体分解（3079，同 key、同 valid mask）

A = Stage 6.20 定义（风格内截断 vs 整域原始）；B = 同风格、截断 vs 原始（纯 cap）；
C = 同值、风格内 vs 整域（纯母体）；D = 整域内截断 vs 原始（纯 cap，整域口径）。

| | A | B 纯 cap | B(仅命中者) | C 纯母体 | D |
|---|---|---|---|---|---|
| sortino | **20.913** | **2.645** | 10.955（743 只） | **20.645** | 1.457 |
| calmar | **19.195** | **0.153** | 2.763（170 只） | **19.191** | 0.076 |

- sortino：B/A = 12.6%、C/A = 98.7%；calmar：B/A = 0.8%、C/A = 99.9%。
  （|Δ| 不可加，两项分别度量；A ≈ C 且 B 小一个量级，说明主因是母体而非 cap。）
- **"Calmar 77.5% 大偏移"** 精确值：A 口径下 |Δ|>5 的占比 = 2368/3078 = **76.93%**；
  同母体 cap 口径下只有 **32/3078 = 1.04%**。那 77% 全部来自母体。
- Spearman：生产截断分位 vs 同母体原始分位 = **0.9685 / 0.9995**；vs 整域原始分位 = 0.5623 / 0.6231
  （后者才对应 Stage 6.20 报的 .5558 / .616）。
- 完全不变的分位：sortino 2333/3078（75.8%）、calmar 2910/3078（94.5%）。
## 3. 最小反例（固定数列、同 key、同 mask）

风格 S 200 只（1.0–16.95，cap=10，109 只超限），风格 T 100 只（20.0–29.9）。

| 变换 | 平均 \|Δ\| | 最大 \|Δ\| | 说明 |
|---|---|---|---|
| 仅 cap | 7.562 | 27.25 | 109 只全部并列在 **72.5**，原始分位跨度 45.75–99.75 |
| 仅 winsor 5–95% | 0.125 | 2.25 | 单调变换，只把两端压成并列，名次几乎不动 |
| cap + winsor | 7.625 | 27.25 | ≈ 仅 cap |
| 可靠筛选（剔除底部 20 只） | 5.000 | 9.97 | 纯母体规模效应 |
| 换母体（S → S+T） | **16.667** | 33.25 | S199：原始分位 99.75 → 66.50，掉 33 点 |
反例结论：**winsor 不是原因**（0.125），**cap 只在被截断者身上生效**（并列），
**换母体的位移比 cap 大一个量级**。这与生产数据的方向完全一致。
## 4. cap 的真实副作用：风格内分位天花板

截断后顶部 k 只并列，midrank 给出上界 `100*(n-(k-1)/2-0.5)/n`。实测（period 365，sortino）：

| 风格 | n_pop | cap 命中 | 命中率 | 分位天花板 | 并列在该值 |
|---|---|---|---|---|---|
| bond_short | 626 | 383 | **61.2%** | **69.409** | **383** |
| bond_index | 302 | 118 | 39.1% | 80.464 | 118 |
| bond_pure | 958 | 199 | 20.8% | 89.614 | 199 |
即：**短债基金 sortino 分位在数学上不可能超过 69.409，且 383 只共用同一分位**——
61% 的样本在该维度上完全无区分度。这不是计算错误，是「截断值参与排名」的必然结果。
连带后果（更严重）：动态阈值在截断值上取 q50。
`bond_short` 的 `quantile_raw.sortino_1y` = **10.0 = cap 本身**（原始值 q50 是 11.61），
即"要达到本风格中位数"等价于"必须顶到 cap"。本 batch `dynamic_inactive=true` 未真正启用，
但该阈值一旦生效即为退化阈值。
## 5. 三处母体不一致（同一 run 内）

| 用途 | 母体 | 出处 |
|---|---|---|
| 分位（`pcts_json`） | **3079** = investable（含 3 个 enhanced 风格） | `engine.py:1620-1626` |
| 动态阈值 | **2200** = investable − ENHANCED_STYLES | `engine.py:1684` |
| Stage 6.20 复现 | **3132** = investable + 53 只 L5.5 | `stage620/ratio_study.py:64` |

阈值路径已位级反解：`winsor(5%,95%) → q50` 在 2200 母体上得 **7.908944 / 6.745343**，
与 `screen_threshold_meta` 落库的 `quantile_raw` **完全相同**；在 3079 母体上则是 6.440926 / 5.063692。
## 6. 生产只读库对照（top10，bond_stable 36 只）

```
fcode  style       raw      capped  pctCap   pctRaw  pctRawG  Δ      n_pop  reliability
016662 bond_short  32.6068  10.0    69.409   94.489  97.157  -25.080   626  coarse_denominator
013492 bond_short  26.1363  10.0    69.409   90.974  95.988  -21.565   626  coarse_denominator
012563 bond_short  25.6900  10.0    69.409   90.815  95.923  -21.406   626  coarse_denominator
013111 bond_short  23.8745  10.0    69.409   89.696  95.533  -20.287   626  coarse_denominator
015350 bond_short  21.9111  10.0    69.409   88.259  95.013  -18.850   626  coarse_denominator
013864 bond_short  20.2069  10.0    69.409   85.703  94.298  -16.294   626  coarse_denominator
019908 bond_pure   25.2488  10.0    89.614   97.547  95.858   -7.933   958  coarse_denominator
009615 bond_index  16.5918  10.0    80.464   85.265  90.952   -4.801   302  coarse_denominator
003452 bond_pure   17.1125  10.0    89.614   94.207  91.699   -4.593   958  coarse_denominator
003566 bond_pure   15.4185  10.0    89.614   92.432  89.782   -2.818   958  coarse_denominator
```

- bond_stable sortino：平均 \|Δ\| 7.600，最大 25.080，18/36 超 5 点；calmar 平均 0.795（最大 6.230）。
- bond_core sortino 平均 5.150 / 最大 21.565；bond_core10 平均 6.889 / 最大 21.565。
- 有正有负（`bond_core` 里 010262 raw=10.1335 → pctCap 80.464 vs pctRaw 61.755，**+18.709**）：
  截断不是单向压低，而是**把命中者拉平到同一个天花板**，低命中者反而被抬高。
- **top10 全部 `reliability=coarse_denominator`，且 `pct_raw_reliable=null`**：
  sortino 命中 cap ⟺ downside_dev 极小（<50bp）⟺ 分母不可靠。截断与"不可靠"是同一批样本，
  可靠母体（sortino 仅 1388/3079 ok）根本不含它们。可靠性筛选本身会再带来 10.768 点位移（E）。
## 7. 判定与修复方向（未改任何代码）

**结论：不是实现缺陷，是度量定义缺陷；但 cap 从"显示层"漏进了"评分层"，这是真实的设计缺陷。**

1. `metrics/contract.py:42` 声明「显示层封顶 ±5/±10/±20」——但 `engine.py:380 _raw()` 读的就是
   被截断的 `sortino`/`calmar_dec` 列，`compute_percentiles`（`engine.py:389`）没有 raw 通道。
   **cap 事实上是评分输入，不是显示装饰。**
2. 修复方向（择一）：
   - 分位改用 `raw_sortino`/`raw_calmar`，cap 只用于显示与 `cap_hit` 标注（符合 RATIO-01 原意）；
   - 或保留截断值排序，但**并列块用 raw 值做二级排序键**打破并列，消除天花板；
   - 动态阈值同理改用 raw 估 q 线（否则 `bond_short sortino_min` 恒等于 10.0）。
3. Stage 6.20 的 `ratio_study.py:70` 必须传 `dist_codes`，且 raw 基准要与截断基准**同母体同分组**，
   否则 `mean_abs_pct_delta` 无法解释。建议直接废弃该指标，改报 §2 的 B/D 两项。
4. 母体应统一：分位 3079 vs 阈值 2200（`engine.py:1684` 排除 enhanced）需要在报告里显式说明，
   或让两者取同一母体。
## 8. 复现脚本

- `audit/2026-12-api-audit/stage621/f147/repro.py`（只读，mode=ro + uri=True）
- 校验：用 `screen_run_input.metric_json` 重建 cands 后调用 `engine.compute_percentiles`，
  与 `pcts_json` 比对 **66,917 个值 / 0 mismatch / max_abs_diff=0.0**（`validation`）。
- 行号以镜像内 1.0.32 的 `/app` 副本为准；宿主工作区当时存在他人未提交改动
  （`fundana/metrics/engine.py`、`window.py`、`publish/metric_snapshot.py`），本报告未触碰。
