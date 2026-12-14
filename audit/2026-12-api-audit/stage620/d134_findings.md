# D-134 历史费率回填 · 首批执行结论

生成：2026-12-14 · 生产 fundana:1.0.31（schema 0077，96 表）· 只读连接 `file:/app/var/db/fundana.db?mode=ro`

## 0. 判定：两条线必须分开说

| 线 | 判定 | 依据 |
|---|---|---|
| **合同生效日历史**（`effective_from`、"自 YYYY-MM-DD 起执行"） | **不可回填** | em_jjfl 页面没有任何日期字段：8,899 份原始响应里 0 个 `20xx-xx-xx` 日期串、0 处"生效/更新"文案；`config/source_registry.yaml` 只有 jjfl 一个费率源，没有公告/合同/招募说明书源 |
| **观测时点条款**（`available_at` = 真实抓取时刻） | **可回填，首批已写 200 只 / 4,580 行** | `raw_object` 存了 8,899 份 em_jjfl 原始响应（gzip BLOB + `fetched_at` + `sha256`），7 个真实抓取日，是时间戳证据而非推断 |

结论一句话：**费率"当时是多少"能证明，"从哪天起生效"证明不了。** 所以首批只写观测时点，`effective_from` 全 NULL，不编造生效日。

## 1. 现状：表、行数、缺口

### 1.1 费率相关表（4 张，全部无历史表）

| 表 | 结构要点 | 行数 |
|---|---|---|
| `fund_fee_meta` | `fcode` PK，mgr/trust/sales_fee_pct、has_discount、source、observed_at、raw_sha256、redemption_1y/3y_pct（migrations/0006 + 0017） | 8,644 行 / 8,644 只 |
| `fund_fee_tier` | 申购/赎回阶梯（days_lo/hi、amount 区间、rate） | 58,137 行 / 8,636 只 |
| `fund_fee_schedule` | 归一化费率计划 | 40,490 行 |
| `fund_fee_term` | **PIT 表**（migrations/0075）：fee_kind、band_low/high_days、amount_low/high_cny、rate_pct、fixed_cny、discount_pct、share_class、stage、tier_no、source、**available_at**、**effective_from**、effective_to、confidence、raw_json；唯一索引 `uq_fund_fee_term_identity` 含 `COALESCE(available_at,'')` | 回填前 **28 行 / 3 只** |

全库 `hist`/`snapshot` 类表只有 `src_snapshot_status`、`src_manager_history`、`fund_scale_history`、`screening_snapshot`、`fund_style_history`、`fund_metric_snapshot`、`fund_holding_disclosure_version`、`publication_metric_snapshot` —— **没有一张费率历史表**。

回填前那 28 行的状态：`source='em_jjfl'`、`available_at=2026-12-14T03:25:13`、`confidence='derived'`、`effective_from` 全 NULL。注意这 28 行的 12-14 时间戳**不是伪造**——那确实是 12-14 那次 jjfl 抓取的真实时刻；它的问题是"只有一个时点"，不是"时间戳假"。

### 1.2 缺口：776 只无 `fund_fee_meta`（fund 表 9,219 只）

原因拆解（互斥、合计 776）：

| 原因 | 只数 | 说明 |
|---|---|---|
| 从未抓过 jjfl | **633** | `fetch_log` 里没有任何 `source_id='em_jjfl'` 记录，采集调度池没覆盖到 |
| 只抓失败 | **143** | 144 次 `parse_failed`，错误串固定为 `jjfl 未找到费率表`（多为已清盘/封闭式，页面本身无费率表） |
| （旁证）成立日为未来占位 | 24 | `estab_date='2027-01-01'`，是子集，不是独立一类 |

按类型 × 状态分组：

| type_text | active | liquidated |
|---|---|---|
| 债券型-混合二级 | 185 | 31 |
| 债券型-长债 | 144 | 75 |
| 债券型-中短债 | 129 | 2 |
| 指数型-固收 | 74 | 22 |
| 债券型-混合一级 | 65 | 5 |
| 债券型-利率债 | 27 | 0 |
| 债券型-信用债 | 10 | 4 |
| 债券型-混合债 | 0 | 3 |
| **合计** | **634** | **142** |

其他数据卫生问题（不在 D-134 范围，但影响费率可信度）：

- `fund_fee_meta` 里 **201 行是孤儿**（fcode 不在 fund 表）
- **580 行 `mgr_fee_pct` 为 NULL**、**1,701 行 `redemption_1y_pct` 为 NULL**
- 回填的赎回行里 **164 / 1,062 行档位无 `days_lo`/`days_hi`**（页面写"持续持有期少于 7 日"这类文案，解析后无区间），这类条款不可按天定位

## 2. 首批回填：做了什么

### 2.1 选择

`d134_select.py`：从 8,644 只里按 `(是否出现过数值变化, 观测次数↓, 最早观测↑, fcode)` 排序取前 **200**，fingerprint `d016106b15758d01aed552e3afa5add9de701acd73c218b5eb3e55f2526c6ebf`，覆盖观测日 **2026-10-31 / 2026-11-01 / 2026-12-11**。

### 2.2 写入规格（`d134_backfill.py`）

| 字段 | 取值 | 为什么 |
|---|---|---|
| `available_at` | `raw_object.fetched_at` 原值 | 唯一真实时间证据；脚本内**没有任何 now()/today() 参与写入** |
| `effective_from` | 一律 **NULL** | 没有生效日证据，就不写 |
| `confidence` | `'derived'` | 从归档原始响应重解析得出，非官方结构化字段 |
| `source` | `'em_jjfl_archive'` | 与在跑的 `em_jjfl` 区分，便于按 source 回滚 |
| `raw_json` | 含 `raw_sha256` + `url` + `fetched_at` | 每行可回溯到具体归档对象 |

写入前逐行回查 `raw_object` 的 `(sha256, fetched_at)` 是否一致，不一致即跳过（skip 计数单独记）。

### 2.3 数字

| 指标 | 值 |
|---|---|
| 尝试写入 | 4,624 行 |
| 实写 | **4,580 行 / 200 只 / 401 次抓取（398 个去重点）** |
| 折叠 | 44 行（000003 / 000014 / 000015 在 `fetch_log` 有同 sha 同时间戳的重复抓取行，唯一索引挡住） |
| `fund_fee_term` 总量 | 28 → **4,608 行** |
| `fund_fee_meta` / `fund_fee_tier` / `fund_fee_schedule` / publication | **计数全部不变** |
| `available_at` 实际取值日 | 只有 **2026-10-31 / 2026-11-01 / 2026-12-11** 三个真实归档日 |

### 2.4 回填后校验

- **API 层**：200 只 `GET /api/v1/funds/{code}` 的 `fee_schedule` 前后 **diff = 0**。原因明确：`server.py:1719-1770` 的 fee_schedule 只读 `fund_fee_meta` + `fund_fee_tier`，不读 `fund_fee_term`。本次只写 term 表，所以对外接口零变化 —— 这是预期，不是失败。
- **库层（归档最新观测 vs 当前 `fund_fee_meta`）**：
  - `mgr_fee_pct` / `trust_fee_pct` / `sales_fee_pct`：**差异 0**（200 只全一致，说明归档重解析与在跑的采集器同口径）
  - `redemption_1y_pct`：**差异 1** —— `001968` 归档解析出 0.5，`fund_fee_meta` 为 NULL（meta 侧漏写，值得单独修）
  - **47 只**赎回档不可按天定位（`days_lo`/`days_hi` 双 NULL），已从比较中排除；这类生产写 NULL 是对的，`pick_redemption` 若强行取会给 1.5% 的误判

### 2.5 5 只真实条款变化（PIT 已固化，可复现）

| code | 变化 | 观测区间 |
|---|---|---|
| 000147 | 管理费 0.4% → 0.3%，托管费 0.1% → 0.05% | 2026-10-31 → 2026-12-11 |
| 002486 | 管理费 NULL → 0.2%，托管费 NULL → 0.05%（补全） | 2026-10-31 → 2026-11-01 |
| 002927 | 托管费 0.12% → 0.1% | 2026-10-31 → 2026-11-01 |
| 003452 | 申购 3 档合并为 0.3% 单档；赎回 7 天以上 0.1/0.05/0 → 0 | 2026-10-31 → 2026-12-11 |
| 008211 | 销售服务费 NULL → 0.0%（补全） | 2026-10-31 → 2026-11-01 |

这 5 只是"费率确实变过"的实证，也是 `fund_fee_term` 存在意义的证明：`fund_fee_meta` 的 upsert 会把旧值覆盖掉，term 表按 `available_at` 保留了前后两版。

## 3. 「不得把 available_at 设成今天来冒充历史」怎么落实

五层，逐层可查：

1. **来源层**：`available_at` 唯一取值是 `raw_object.fetched_at`（缺失时回落 `fetch_log.started_at`）。脚本里 `date.today()` 只出现在 `TODAY` 常量（供 today_guard 排除当天）、`datetime.now()` 只用于输出文件的 `generated_at` 元数据——**两者都不参与 `available_at` 写值**，时间是从归档行搬的，不是脚本生成的。
2. **写入前核对**：每行写前用 `(raw_sha256, fetched_at)` 回查 `raw_object`，对不上就跳过。想伪造"今天"，得先伪造一条 raw_object，而那会破坏 sha 校验。
3. **今天门禁**：`today_guard` 直接跳过 `available_at >= 当天 00:00` 的行。即便某次抓取就发生在今天，也不会被当成"历史"塞进来。
4. **语义隔离**：`effective_from` 一律 NULL、`confidence='derived'`。观测时点 ≠ 合同生效日，这一条在字段层面就写死了，下游 `terms_from_fee_term`（`applicability.py:694`，按 `available_at<=as_of` 过滤）不会把观测日误读成生效日。
5. **事后可审计**：
   ```sql
   SELECT substr(available_at,1,10) d, COUNT(*) FROM fund_fee_term
   WHERE source='em_jjfl_archive' GROUP BY 1 ORDER BY 1;
   -- 实测只返回 2026-10-31 / 2026-11-01 / 2026-12-11
   ```
   出现今天或未来日期即为违规，可直接判定回填污染。

## 4. 要回填"生效日"，还缺什么

按可执行度排序：

1. **基金公告源**（唯一硬缺口）：基金公司官网 / 巨潮 / 交易所的"费率调整公告"PDF，字段至少需要 `code`、`公告标题`、`公告日期`、`生效日期`、`费率条款表`。落到 `source_registry.yaml` 新增 `em_notice` 或 `cninfo_fund`，parser 抽"自 YYYY 年 M 月 D 日起"句式 → 写 `effective_from` + `confidence='announced'`。
2. **天天基金 F10 公告列表页**（低成本试探）：`https://fundf10.eastmoney.com/jjgg_{code}.html`，先确认是否含"费率"分类与日期；能拿到就先用它，拿不到再走 1。
3. **补齐 633 只从未抓取的**：`collect_fee_one`（`collect.py:512`）的调度集合没覆盖它们，需要扩采集池或单独跑一轮 `--source em_jjfl` 全量补抓，再决定是否入 term。
4. **143 只 parse_failed 改判**：错误串固定 `jjfl 未找到费率表`，多为清盘/封闭式。应记为 `not_applicable` 而不是 `parse_failed`，否则永远污染失败率。
5. **001968 的 `redemption_1y_pct`**：meta 侧 NULL 而归档解析为 0.5，属采集器写 meta 时的漏写，建议单独修 `write_fee_meta`。

## 5. 产物与复现

`audit/2026-12-api-audit/stage620/`：

| 文件 | 作用 |
|---|---|
| `d134_probe*.py` | 表结构 / 行数 / 缺口 / 历史表探测 |
| `d134_rawcheck.py` | jjfl HTML 日期字段检查（0 日期串的决定性证据） |
| `d134_compare.py` | 8,899 份跨日重解析比对（→ 5 只变化） |
| `d134_changed.py` | 5 只变化明细 |
| `d134_select.py` → `d134_selection.json` | 200 只选择 + fingerprint |
| `d134_snapshot.py` → `d134_before.json` | 回填前基线 |
| `d134_backfill.py` | 写入（today_guard + sha 校验） |
| `d134_verify.py` → `d134_after.json` | 回填后计数 / API diff |
| `d134_result.py` → `d134_result.json` | 汇总（verdict / numbers / gap / constraints / diffs / changed_funds_pit / per_code / limitations / rollback） |
| `d134_gap*.py` | 缺口归因 |
| `d134_apishape.py` | `/api/v1/funds/{code}` fee_schedule 形状确认 |

复现（只读）：

```bash
docker exec -i fundana-api python - < audit/2026-12-api-audit/stage620/d134_result.py
docker exec -i fundana-api python - < audit/2026-12-api-audit/stage620/d134_gap3.py
```

回滚：

```sql
DELETE FROM fund_fee_term WHERE source='em_jjfl_archive';
-- 回填前 fund_fee_term 共 28 行（source='em_jjfl'，3 只），本次未触碰
```

## 6. 已知局限（不得当成结论外推）

- jjfl 只有"当前条款"，没有生效日；`effective_from` 全 NULL，任何"自某日起执行"的说法都缺证据。
- 观测窗口只有 2026-10-31 ~ 2026-12-11 三个归档日（另有 11-01/11-03/11-05/11-06 零星），**不能还原更早的费率历史**；200 只之外的 8,444 只同样有归档，可按同一方法续做。
- 254 只多观测基金里只有 5 只真变化，其余是同一条款被重复抓取——多观测 ≠ 多历史。
- 164/1,062 行赎回档位无 `days_lo`/`days_hi`，不可按天定位；`terms_from_fee_term` 把 NULL band 当作无区间限制，对这类条款会给出过宽结论（本次未改消费侧）。
- `/api/v1/funds/{code}` 不读 `fund_fee_term`，所以本次回填**对外零可见**；要让 PIT 费率进 API，需另开改动（不在 D-134 范围）。
