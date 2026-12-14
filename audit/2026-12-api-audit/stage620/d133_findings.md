# D-133 份额族（family_id）第一轮证据核验

日期 2026-12-14 · 只读核验 · 生产库 `file:/app/var/db/fundana.db?mode=ro` · nav as_of 2026-12-11
脚本 `audit/2026-12-api-audit/stage620/d133_shares.py` · 原始输出 `d133_raw.json`（ASCII 转义）→ `d133_result.json`（UTF-8）

## 结论：可以合并（family rep 单列）

判据不是"看起来像"，是两条可量化的线：族内日收益相关、族内累计收益差。

| 指标 | 数字 |
|---|---|
| 可评估族（≥60 日共同净值） | 2,884 / 3,065（181 族 5.9% 无重叠，多为 2026 新设份额） |
| r_growth ≥ 0.98 | 1,942 族（67.3%）；其中 2,326 族最小 r ≥ 0.9985（80.7%） |
| r_growth < 0.98 | 942 族（32.7%） |
| 其中"累计收益差 > 1.5pp"（真背离） | **45 族 / 65 对（占可评估 1.56%）** |
| r_growth<0.98 的 1,561 对里累计差 ≤1.5pp | 1,496 对（95.8%）——同组合、只是噪声 |

合并的三个前置条件（缺一不可）：
1. **代表份额先过净值质量闸门**：`frozen_nav`（连续 ≥5 日 growth=0 而同族在动）/ `growth_spike`（单日 |growth|>3pp）/ `stale_nav`（>15 日无更新）任一命中即不能当代表，取次低费率成员。现存 288 族、516 个成员带标记。
2. **先修 family_id 三类缺陷**（见下"命名规则"）：41 族含 `/`、32 族 `(后端)` 独立成族、445 族 family_id 被写成 fcode。不修就合并，漏合并（同基金两份额上同一榜）与假合并（真基金被折叠丢弃）同时存在。
3. **T/I 机构份额不得代表零售榜**：T 类 mgmt 0.09/0.18 低于 A/C 的 0.15/0.30，按"最低费率"选代表会挑到机构份额。最新一轮 268 picks 里 T/I 为 0，属未触发而非已解决。

## 1. family_id 怎么来的

- 写入点唯一：`fundana/fuse/identity.py:139` `run_share_classes()`，由 `fundana/fuse/__init__.py:23` 每轮调用。
  `identity.py:129` `split_class(name)` 用 `CLASS_SUFFIX = re.compile(r"([A-Z])$")` 只剥**一个**末尾大写字母；
  `identity.py:146` `family_id = f"{(company_name or 'UNKNOWN')}::{base}"`。
- `fund_family` 同函数写，`evidence_json.method = "company+name_without_class"`；
  `identity.py:171` `repair_family_consistency()` 重算 member_count，并按"经常性费率最低→无字母优先→fcode"重选 `is_primary`（232-251 行）。
- 表结构在 `fundana/migrations/0001_init.sql:204`；`0075_fee_applicability.sql:8` 已把三类缺陷写进注释，并新建候选表 `fund_share_family`（`fundana/fees/share_family.py`，带 confidence/evidence），**未接入发布链路**。
- 旁路写入：`scripts/backfill_liquidated.py:99` `INSERT ... fund_share_class(fcode, family_id, class_letter, is_primary) VALUES(?,?,?,?)`，传的是 `(code, code, code[-1], 1)` —— family_id 写成 fcode、class_letter 写成代码末位数字。

## 2. 生产现状（9,219 只 / 5,079 族）

- 9,219 fund 行 = 9,219 share_class 行，孤儿 0、缺行 0、member_count 不符 0、跨 type_group 混族 0、is_primary≠1 的族 0 → 表内自洽。
- 单只族 2,014（39.65%），多份额族 3,065；规模分布 1:2014 / 2:2221 / 3:643 / 4:176 / 5:20 / 6:5，最大 6（鹏华稳健添利债券、南方中债 0-2/1-3/1-5/7-10 年国开行）。
- 命名规则缺陷：含 `/` 41 族（"富国稳健增强债券A/"——A/B 只剥了 B）、含 `后端` 32 族、基名残留字母 1 族（"鹏华丰锐债券LO"，LOF 被剥成 LO）、family_id=fcode 445 族、数字 class_letter 445 个（"8"53 "6"49 "0"49 …）。
- 结论：对普通 A/C/E/I/D/T 名称可靠；对 A/B、`(后端)`、LOF/ETF 缩写、清盘回填**不可靠**，且这三类都不报错、静默产生错族。

## 3. 抽样 30 族（规模前 10 + 随机 20）

- 11 族过不了 unit 判据、9 族过不了 growth 判据，但只有 1 族真背离（南方中债1-5年国开行，gap 2.197pp）。
- 6 个随机族（20 个里的 6 个）连 60 日重叠都不够：中银稳进增益、华商稳健恒利三个月持有、国泰弘泽、大成稳丰3个月持有、永赢远见增强等 —— 新设 C 类尚无净值，**相关性无法作为合并依据**。
- 典型：中海纯债 A/C unit r=0.0686 但 growth r=0.5844、gap 0.266pp —— unit_nav 被分红打断，不是两只基金。

## 4. 反例（必须记的三类）

1. **unit_nav 判据本身会误报**：000305（中银中高等级债券A）近 250 日 unit −0.88%、acc +2.39%、growth 链 +3.39%，与同族 C/E/D 逐日 growth 完全一致；unit 相关只有 0.16。分红把单位净值打下去，判据失效。
2. **growth 判据在短债上会被 0.01pp 量化吃掉**：1,561 对 <0.98 里 1,496 对累计差 ≤1.5pp（如南方中债0-2年 6 份额，min r 0.9625、gap 0.227pp）。日收益 0.00–0.03% 时，两位小数的舍入噪声大于信号。
3. **45 族真背离，逐族查到的是净值数据缺陷、不是族关系错**：
   - 021374（创金合信恒兴中短债D）unit_nav 自 2026-10 起恒为 1.2606、growth 全 0 → 剔除后族内 min r 0.251→0.969；
   - 019526（中邮纯债丰利E）2025-12-16 growth −6.65% 而同日 A 为 −0.01%、两者净值同为 1.0396 → 剔除后 0.145→0.992；
   - 022780（南方中债1-5年D）2026-06-17 单日差 −1.16pp，累计差 2.197pp；
   - 021706（国联银行间1-3年E）、025100（永赢优选E）无标记、差异未解释 → **留人工**。
- 费用侧：248 族存在 mgmt fee 不一致，字母分布 T 233 / A 243 / C 225，即 T/I 机构份额低费率所致，可解释；同族费率完全相同但字母不同 33 族（A/B 同为 0.4），此时"最低费率"选不出代表，只能落到 fcode 排序。

## 5. 影响链（为什么这不是纯展示问题）

- `fundana/screen/engine.py:2135-2147` 正式榜按 family 折叠，只留总成本最低份额，落选记 `family_rep_lost`；
  `engine.py:2336` / `engine.py:2544` core10 与 rookie 有 `family_cap`。
- `fundana/publish/gate.py:1306` 正式榜同族 >1 直接 `block`（ADR-051）。
- 于是：假合并 → 真基金被静默折叠掉；假拆分 → 同一基金两份同时上正式榜且 gate 看不见。两者都改结果，不改告警。
- 最新 run `20261212T225733-screen-d8fcf4`：268 picks，46 族多份额在榜共 115 行（跨榜，formal 榜 0 重复）；`screen_decision.reason_codes_json` 里 family 原因 0 条——折叠原因未落库，只能从 CSV 诊断看。

## 6. 下一步（不在本轮范围）

1. 用 `fundana/fees/share_family.py` 的 confidence 结果替换 `split_class`，先修 A/B、`(后端)`、LOF 三类；清盘回填改写成 `UNKNOWN::{name}` 或干脆不建族。
2. 给 `_family_rep_key` 加净值质量闸门（本轮 3 个标记可直接用）。
3. 相关性验收改用"累计收益差 ≤1.5pp"作主判据、日相关作辅助，否则短债族永远过不了 0.98。
