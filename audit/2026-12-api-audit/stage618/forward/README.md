# stage618 · forward 唯一经济观察对账（D-119 / F-105~F-109）

对账时间：2026-12-13 11:34 UTC（容器内 `datetime('now')`），生产库 `fundana:1.0.29` / schema **0070**。

## 跑法（只读，绝不写库）

```bash
cd audit/2026-12-api-audit/stage618/forward
docker exec -i fundana-api python - < reconcile_forward.py > reconcile.json
```

连接串固定 `file:/app/var/db/fundana.db?mode=ro` + `uri=True`。
**不用 `immutable=1`** —— 那会跳过 WAL，读到旧快照，对账数字直接失真。

## 一、真实行数（inventory）

| 表 | 行数 |
| --- | --- |
| forward_cohort | 26（非修订 25 + `is_revision=1` 1） |
| forward_member | 60,645（distinct pair 54,516） |
| forward_observation | 218,064（distinct key 218,064，PK 天然唯一） |
| forward_observation_revision | 20,670 |

## 二、扇出：旧 JOIN 到底放大多少（dedupe）

- 旧写法 `observation JOIN member ON (cohort_id, fcode)` → **242,580 行**，比观察多 **24,516 行（+11.243%）**。
- 恒等式：`excess = (member_rows − distinct_pairs) × horizons = (60,645 − 54,516) × 4 = 6,129 × 4 = 24,516`。
- 任务书里的 **23,428** 是同一现象在 `created_at < '2026-12-12'` 窗口内的取值：
  201,192 → 224,620，差 23,428 = **5,857 × 4**。两个数不矛盾，只是 cohort 集合不同（26 vs 该日之前创建的批次）。
- 观察与成员完全对齐：`observations_without_member = 0`、`member_pairs_without_observation = 0`，扇出纯粹来自 member 行重复，没有孤儿。

## 三、差额来源拆解（fanout_sources）

角色本身合法，重复来自两个机制：

| 来源 | 量 |
| --- | --- |
| 同一 (cohort,fcode) 同时是 `control_style` 与 `control_risk` | **4,207 对**（role 组合仅此一种） |
| 同一对在 `control_risk` 内被多个 `matched_to` 命中 | **718 对**，多出 **1,922 行** |
| 合计额外 member 行 | 6,129 |

角色行数：`control_style` 52,378 行 / 2,775 只；`control_risk` 6,129 行 / 873 只；`formal` 2,138 行 / 329 只。
单对最多 **39 行**（4 对）；重复直方图见 `reconcile.json.fanout_sources.repeat_histogram`（50,309 对仅 1 行，3,489 对 2 行…）。

贡献最大的 cohort / 基金：

- cohort：`20261101T143258-screen-a4991b` 2,528；`20261101T163244-screen-ac9b26` 2,352；`20261105T073220-screen-0bb3f1` 1,480；`20261106T073215-screen-42f8d1` 1,460；`20261110T073216-screen-98a7b9` 1,460。
- fcode：`519137` 804；`009483` 760；`710301` 504；`003037` 384；`710302` 312。

结论：**不能靠删 member 行或把 role 唯一化来修**（会毁掉对照关系）。修法是聚合按 `(cohort_id, fcode, horizon_days)` 计唯一观察，并把三个口径分开报：`member_rows` / `distinct_member` / `distinct_observation`。

## 四、成熟口径：12 / 24,979 / 1,440 / 25 的关系（maturity）

| 说法 | 真实含义 | 值 |
| --- | --- | --- |
| 成熟 cohort 12 个 | `status='matured'` 的 distinct cohort | 12 |
| 成熟观察 24,979 | `status='matured'` 的观察行（含全部对照角色，全部 30d） | 24,979 |
| 前端「正式成熟 1,440」 | matured 且该 (cohort,fcode) 有 `role='formal'` 成员 | 1,440（全 30d） |
| 前端「25 cohort」 | `forward_cohort` 非修订数 = 26 − 1 | 25 |
| 决策月份 | matured 观察覆盖的 business_date 月份 | **2 个（2026-10、2026-11）** |

30d：matured 24,979 / not_ready 29,537；90d、180d、365d 各 54,516 全为 not_ready。
按 cohort 的 formal 成熟数合计正好 1,440（219+204+125+125+124+123+100+96+84+84+80+76）。

**1,440 与 25 不是同一集合**：前者是观察行数，后者是批次计数；把两者放同一张卡片会让人误以为覆盖率 5.8%，实际口径不同。

## 五、input_hash：字段存在 ≠ 已接线（input_hash）

- `forward_observation` 218,064 行，**NULL 218,064（100%）**，`COUNT(DISTINCT input_hash)=0`。
- 修订表 20,670 行，`new_input_hash` **全 NULL**。
- 时间戳并非未接线：`computed_at` 2026-11-01T16:37:04+08:00 ~ 2026-12-12T22:59:18+08:00；`last_attempted_at` 2026-12-11T22:00:14 ~ 2026-12-12T22:59:19。
- 结论：0069 只加了列并回填时间戳，evaluate 直到 `0f23e38` 才真正写指纹。**历史 NULL 保持 unknown，禁止批量 UPDATE 回填**（回填等于伪造"当时输入已知"）。

## 六、可用于研究的经济观察集合（research_set）

口径：`status='matured'` + `total_return_pct IS NOT NULL` + 非修订 cohort，按 `(cohort,fcode,horizon)` 去重（PK 已保证唯一）。

| 指标 | 值 |
| --- | --- |
| 观察数 | 24,979（全 30d） |
| 基金数 | 2,834 |
| cohort 数 | 12 |
| 决策月份 | 2（2026-10、2026-11） |
| formal / style / risk | 1,440 / 23,539 / 2,631 |

**只能做研究，不能当策略有效证据**：独立决策月份仅 2 个，LEVEL_3 门槛（≥12 月且 ≥100 样本）远未达到；同月多批次高度重叠，等价样本远小于 24,979。
