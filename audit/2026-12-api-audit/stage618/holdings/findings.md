# D-120 / F-110 · 持仓披露深度、版本与债券身份证据

日期：2026-12-13 · 作用域：fundana/holdings_evidence.py、fundana/screen/engine.py（风险/资格段）、
fundana/migrations/0072_holdings_evidence_v2.sql、tests/test_stage618_holdings.py

## 三态

| 状态 | 结论 | 依据 |
| --- | --- | --- |
| 代码实现 | 完成 | holdings_evidence.py 2.1.0（756 行）+ 0072 迁移 + engine `_holdings_gate` / L8H |
| 隔离验证 | 完成 | tests/test_stage618_holdings.py 20 项、tests/test_stage617.py 15 项全过；risk_gate/screen/pit/disclosure/board_scope 112 项全过 |
| 生产生效 | **NO** | 生产镜像 fundana:1.0.29 不含新模块；`fund_holding_disclosure` 0 行、无 scope_class 列、无 `fund_holding_bond_identity` 表 → 0072 未应用 |

## 1. 原实现的问题（代码层核对）

1. **分母口径**：旧 `_resolve_classes` 对"部分披露期"取**窗口内最大观测**的类占比，与当期
   `sum_pct` 不同源。472007 旧口径 `rate_pct` 51.72 + `credit_pct` 6.99 = 58.71，而当期
   `sum_pct` 只有 44.75 —— 两个报告期的数被加在一起。新口径同期自洽：37.76 + 6.99 = 44.75。
2. **范围判定**：只有 `complete / top5_partial / suspect_sum / unknown_scope` 四态，top10 与
   "5 条但债券占净比很高"无法区分；截断到 5 条后 `scope` 仍是 `top5_partial`，但风险门只挂
   watch，资格照过。
3. **无版本概念**：同一报告期被重灌后旧内容直接消失，无法回答"当时用的是哪一版"。
4. **债券身份**：`risk_gate.bond_kind` 无关键词时**默认 credit**，472007 的"18进出10"因此被
   计成信用债 6.99%，UI 出现"其他债券 6.99%"与报告"信用债"两种说法。

## 2. 改动

### 2.1 fundana/holdings_evidence.py（2.1.0）

- `classify_scope(n, sum_pct, bond_alloc_pct)` → `(scope, basis)`：`full / top10 / top5 /
  partial_deep / unknown`，`suspect_sum` 为拒收态。判定：`sum>110` → suspect；有债券占净比时
  `sum/alloc ≥ 0.85` → full，否则按行数 5 / 10 / >10 分层；无 alloc 时仅 `n>5 且 sum≥90` 认 full，
  其余 unknown（不猜）。
- 版本模型：`fund_holding_disclosure_version` 按 `(fcode, report_period)` 保留每次披露，
  `available_at` 决定"当时可知"；`_usable_periods` 三重过滤（法定披露日 → 超龄 → 版本可用），
  **该期有版本链但 as_of 时点无一可用时整期跳过，不回退到 src 观测时间**（否则等于用后来的
  内容冒充当时口径）。
- 身份模型：新表 `fund_holding_bond_identity`，`identity_state` ∈ `resolved / unknown`；
  `resolve_bond_identity` 优先级 **显式登记 > 名称锚 > unknown**，名称锚只认形态与关键词
  （转债/转N → convertible；二级资本/永续 → credit；中票/短融/企业债/MTN/PPN/SCP → credit；
  国债/国开/农发/进出口 → rate），**不再默认 credit**。未闭环身份单独进 `classes["unknown"]`，
  不并入信用债。
- `eligibility(...)` → 资格结论，输出 `holdings_scope / holdings_coverage_pct /
  holdings_identity_state / holdings_evidence_quality` 四字段 + `qualified / reasons / label /
  version / available_at / version_state / items_count / sum_pct / unknown_pct`。
  规则：证据不可用、`scope != full`、版本对不上、content_hash 不符、或"未知身份最坏情况会翻转
  本风格的硬门"→ `qualified=False`，理由写明。最坏情况只在**当前值未越阈值而 值+unknown 越阈值**
  时触发；利率/指数类把 convertible/credit 维度设为 inf，避免把利率基金一律判死。
- `record_disclosure` 扩展：`items_count / coverage_pct / available_at / content_hash / source /
  depth_class`，同时写当前表与版本表；版本号 = `max(当前表 version, 版本链 MAX(version)) + 1`
  （0072 回填的 legacy 行有 version=1 但没有版本行，旧写法会重复写 v1）。内容未变时
  `written=False`，不产生空版本。

### 2.2 fundana/migrations/0072_holdings_evidence_v2.sql

两张表各补 `scope_class / depth_class / items_count / coverage_pct / available_at / content_hash /
version / source`，disclosure 另加 `legacy`；历史行回填 `version=1, source='legacy_0068',
legacy=1`，scope_class 按旧值映射；版本表用 `ROW_NUMBER() OVER (PARTITION BY fcode,
report_period ORDER BY id)` 回填期内版本号；建 `fund_holding_bond_identity` + 2 索引；
`INSERT OR IGNORE` 写入 4 条 unknown 种子。**不删任何历史行**。在 scratch 库验证：migrate 应用
73 个文件、列全部到位、4 条种子写入、二次 migrate 返回 `[]`（幂等）。

### 2.3 fundana/screen/engine.py

新增 `_holdings_limits(style)`（与 risk_gate 同口径：`RATE_LIKE_STYLES` 只查集中度；
`ENHANCED_STYLES` 用 ENH_*；其余 PURE_*）与 `_holdings_gate(conn, code, style, as_of, risk)`
（算 eligibility、回填 risk 明细与 summary 四字段、不合格置 `holdings_block`）。
L8R 段：风险门 block 记 `L8R`，持仓证据门 block 记 `L8H`，两者各自置 `passed=0`，原因分别以
`risk:` / `holdings:` 前缀进 reasons。L2/L3 观察榜同样计算并标注，但不淘汰（观察榜不是正式推荐）。

### 2.4 tests/test_stage618_holdings.py（20 项）

top5 截断 → insufficient；full 20 条 → 正常参与；同报告期两版本 → 取 available_at 最新且证据
记录版本；身份 unknown → `insufficient_identity`；472007 五行样本；迁移回填与 legacy 版本递增；
词表/阈值/风格映射与 risk_gate 漂移守卫；`_holdings_gate` 的功能用例（top5 拦、full 放）。

## 3. 生产只读核对（`holdings_check.json`）

脚本：`probe_20_check.py`（容器内 `docker exec -i fundana-api python - < probe_20_check.py`），
连接 `file:/app/var/db/fundana.db?mode=ro` + `uri=True`，全程不写库。
旧结论取镜像 `risk_gate.assess`；新结论按新口径内联复算（镜像里没有新模块，复算逻辑与单测同源）。

| 基金 | 风格 | 1212 前（条/合计） | 现披露 | 旧 scope / 旧结论 | 新 scope / 覆盖 | 身份 | 新资格 |
| --- | --- | --- | --- | --- | --- | --- | --- |
| 016662 | bond_short | 14 / 71.40% | 5 / 20.68% | top5_partial / block:convertible | top5 / 22.29% | insufficient_identity（unknown 8.22 可能越 convertible 5%） | insufficient（scope_top5、insufficient_identity） |
| 003039 | bond_credit | 14 / 167.14% | 5 / 43.18% | top5_partial / pass | top5 / 40.43% | bounded_unknown（unknown 4.72） | insufficient（scope_top5） |
| 009309 | bond_primary_enhanced | 16 / 55.10% | 5 / 90.95% | complete / block:top1 | full / 99.99% | bounded_unknown（unknown 7.11） | qualified（limited） |
| 009310 | 同上 | 16 / 55.10% | 5 / 90.95% | complete / block:top1 | full / 99.99% | bounded_unknown | qualified（limited） |
| 019715 | bond_primary_enhanced | 47 / 64.83% | 5 / 87.62% | complete / block:top1 | full / 86.66% | resolved | qualified（limited） |
| 019716 | 同上 | 47 / 64.83% | 5 / 87.62% | complete / block:top1 | full / 86.66% | resolved | qualified（limited） |
| 007429 | bond_primary_enhanced | 40 / 45.82% | 5 / 41.81% | top5_partial / pass | top5 / 42.25% | bounded_unknown（unknown 9.04） | insufficient（scope_top5） |
| 007430 | 同上 | 40 / 45.82% | 5 / 41.81% | top5_partial / pass | top5 / 42.25% | bounded_unknown | insufficient（scope_top5） |
| 472007 | bond_credit | 10 / 83.46% | 5 / 44.75% | top5_partial / pass（旧 credit 6.99） | top5 / 43.01% | insufficient_identity（unknown 6.99 可能越 convertible 5%） | insufficient（scope_top5、insufficient_identity） |

- 版本与可用时间：全部 `version=0 / version_state=unversioned`，`available_at` 取
  `src_zqcc_holding` 的 `MAX(observed_at)`（016662 2026-12-11T09:51:27+08:00、003039 09:33:16、
  009309/10 09:35:40、019715/6 09:38:20、007429 09:35:05、007430 2026-11-05T17:45:36、472007 09:42:40）。
  **原因**：生产 `fund_holding_disclosure` 与 `_version` 都是 0 行，台账从未写入 —— 版本能力已实现
  但无数据，属"代码实现完成、生产未生效"。
- 资格门是**叠加门**不是替代：009309/009310、019715/019716 的持仓资格已放行，但旧风险门仍以
  `top1` 单独拦截，两只基金的最终结论不变。

### 472007 分类修正（任务书第 5 项）

新口径：`rate 37.76%（4 只：25农发清发32 11.89、23农发清发01 9.71、26国开清发02 9.16、18国开05 7.00）
+ unknown 6.99%（180310 18进出10）= 44.75%`，`credit=0`。旧口径把 18进出10 默认判成信用债，
UI 的"其他债券 6.99%"与报告的"信用债"因此对不上。现在它作为 unknown 单列，并携带
`candidate_issuer=中国进出口银行`（政策金融债，未核验），不再冒充信用债。

## 4. 影响面（当前生产 run 20261212T225733-screen-d8fcf4）

- 候选域 8696，旧逻辑 passed 161 → 新资格门只有 **2 只** qualified（009615 bond_index full 74.15%、
  017509 bond_short full 90.09%），159 只 insufficient。
- 原因分布：`scope_top5` 96、`scope_top10` 24、`insufficient_identity` 87、`scope_partial_deep` 38；
  范围分布：top5 96 / top10 24 / partial_deep 38 / full 1。
- 机制：季报普遍只披露前 5 大债券，`sum/alloc` 远低于 0.85 → 判 top5 → 证据不足。这正是任务书
  要求的"证据不足隔离资格"，但等于把正式榜压到 2 只，**属产品口径决策**：是接受"只有半年报/年报
  全量披露者进榜"，还是给"披露深度不足"单列观察档（不改资格规则，只改展示与统计口径）。

## 5. 未解 / 交回 lead

1. **0072 未应用**：生产仍是 0070，新表/新列不存在；应用需构建镜像 → 部署（不在本任务范围）。
2. **台账 0 行**：`fund_holding_disclosure` 与版本表为空，采集链路没有调用 `record_disclosure`；
   在补齐之前 `version_state` 一律 `unversioned`、`content_hash` 无从校验。
3. **labels.py 缺 `L8H`**（不在写作用域）：engine 已写 `layer_reached="L8H"`，展示会 fallback 成
   "未进入筛选"，需补一行"持仓证据不足"。
4. **4 只 unknown 身份仍无外部证据**：目前只有 `candidate_issuer` 推断（中国进出口银行 ×3、
   中国政府特别国债 ×1），未接入中债/发行公告核对；`identity_state` 保持 `unknown`，不猜。
5. **`risk_gate.bond_kind` 默认 credit 仍在**（不在写作用域）：新资格门已绕开它，但旧 `holdings_risk`
   的 `credit_pct` 仍会把无关键词债券算成信用债，风险门展示口径需一并修。
