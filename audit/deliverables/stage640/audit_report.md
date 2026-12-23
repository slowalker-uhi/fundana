# Stage 6.40 审计与重构实施报告 — 单一债券基金表现榜与补证闭环

- 当前版本：`1.8.13`；部署镜像 `fundana:1.8.13`，image `sha256:9ec8a968017fa1083d3229f0f5514f8642040ceff9f0cfb887deecef04033fca`（GIT_SHA `28f43ac`）
- 部署提交：`28f43ac3cfc87f9abe2cc81e114338d1024d5fab`；tag `v1.8.13` peeled 同提交；Release <https://github.com/slowalker-uhi/fundana/releases/tag/v1.8.13>（pre-release）
- 基线版本：`1.8.12`（`sha256:90472a…`，`c120fb8`，tag `v1.8.12`）与 `1.8.8`（`sha256:221974…`，`f74e6e1`，tag `v1.8.8`）；1.8.9 日报、1.8.10 cohort、1.8.11 Windows restore、1.8.12 历史快照、1.8.13 重复键聚合，回滚镜像保留
- 当前正式榜单：**Gen120** `9cc7f33780c94fe8b3d6c6d234928125`（run `20261222T200052-screen-3eedde`，context `6383ec7ea2a24c40bc4a9563b19b0a5d`，nav/metric 2026-12-21）
- 恢复点：`backups/20261222T185004-pre-1.8.8/20261222T185005-pre-1.8.8`（valid / PROTECTED / includes_raw，13,103,531,075 字节，elapsed 2703.6s，recovery_point `04bf943dde1c32b284cbcaae18345965`）
- 数据迁移：无；schema 0083 / healthz 100 表；`verify --db` 739 文件 `ok=true`；api/scheduler healthy
- CI：最终提交 `c120fb8` run `51073553604` success；1.8.11 `2b5c5ef` run `51068441091` success；1.8.10 `ee164dd` run `51066664179` success；中间 `23fe1c7` CI failure 记录保留

## 1. 综合审计结论

对照既有 2026-11 五轮筛选审计、12 月 API 接入/日期/费用/持仓/动态研究审计与 Gen118 生产只读复核：

1. **旧用户入口过度分层**：Gen118 八榜 145 行（141 个份额），稳健/增强正式主榜只有 14 只，核心/收益/长期 5 行中有 4 行重复，观察/受限/新锐合计 126 行不是正式结果；页面默认又打开候选对比，用户需要在分层、待核、近门槛之间自行判断。
2. **旧规则的后段筛选远强于业绩规则**：Gen118 中约 1,988 个份额停在 L5 规模/份额门槛，105 个最终停在持仓证据待核；增强动态 v2 过线 422 份额/226 家族，最后研究候选仅 4。继续为动态权重调参无法解决完整组合、发行人集中度、评级、精确久期、历史逐日限购等 API 无法普遍提供的数据问题。
3. **可用的收益/回撤数据足以直接做名单**：Gen118 冻结快照已有 4,802 个份额具备同截止日 1,095 天收益与回撤数值（按现家族键/代码粗去重 2,747）。本轮新上下文中共有 2,157 个可比较代表份额，全部来自公开可核验的净值/复权收益链。
4. **旧排序不具备可宣称的预测能力**：生产策略证据显示当前契约成熟前瞻 0，复算历史 180 日 Rank IC −0.019（95% CI [−0.0983, 0.0566]），DSR 未得出；因此新榜定位为**历史表现筛选**，不宣称未来收益。
5. **补证结论（Stage 6.40 收尾）**：Gen118 冻结输入按新规则回放得到 **711 只，与 Gen120 生产名单逐只一致**；但时间留出对照没有显示新规则跑赢同类等权或旧正式榜：季度快照 365 日新规则落后同类等权 −0.776pp（回撤更低），冻结发布 5/10/20 日新名单收益略低于旧正式榜、回撤更高，至 2026-12-21 基本持平。P1-B 继续为 OPEN，正式榜仍只能表述为历史表现筛选。

## 2. 新筛选规则（唯一公开名单）

契约 `screen-bond-v13-performance-2026.12.22` / 策略 `performance_v1`（`fundana/screen/performance.py`）：

- 同一截止日、完整三年窗口（有效年数 ≥2.9 年，指标窗口截止日 = 筛选日）复权总收益与同窗最大回撤。
- 入选：**三年年化 > 0**、**三年年化 ≥ 同类中位数**、**三年最大回撤 ≤ 本类冻结上限**。
- 回撤上限冻结自 2025-12-31 季度快照各类第 75 百分位（可转债 13.91%、二级 6.635%、利率 2.301%、信用 1.838%、指数 1.383%、纯债 1.382%、一级 1.66%、中短债 0.579%）；不按当日入选人数反推。分类映射使用当前类型体系，历史分类表可用范围有限，已在 `docs/screening-rules.md` 披露。
- 同基金只保留**固定规则**代表份额：非机构、费用证据可核验、持续费更低者，最后按代码；不按收益选份额。
- 排除：身份隔离、3 年指标缺失/窗口不足/截止日不一致、可比性旗标、非主口径收益链、定开/封闭、场内 ETF/LOF、机构 T/I 份额、类型不明、同类 <20 只；不做规模/费率/经理/持仓披露/动态分位/公司配额/Top10/候选分层淘汰。
- 列表按三年年化降序，显示**同类名次**，不设跨类型总名次。

## 3. 生产结果（Gen120）

| 指标 | 数值 |
|---|---:|
| 筛选池份额 | 8,748 |
| 可比较代表 | 2,157 |
| 入选基金 | **711** |
| 同类分组 | 8 |

| 类型 | 入选/可比较 | 同类中位三年年化 | 回撤上限 |
|---|---:|---:|---:|
| 可转债 | 59 / 204 | 3.5594% | 13.91% |
| 二级债基（增强） | 115 / 324 | 3.4732% | 6.635% |
| 利率债 | 29 / 75 | 3.1677% | 2.301% |
| 信用债 | 28 / 95 | 3.0743% | 1.838% |
| 纯债（综合） | 266 / 827 | 2.8608% | 1.382% |
| 一级债基（增强） | 33 / 92 | 2.7627% | 1.66% |
| 指数债 | 74 / 221 | 2.6445% | 1.383% |
| 中短债 | 107 / 319 | 2.1730% | 0.579% |

淘汰原因（重叠计数）：无 3 年指标 3,663、家族非代表 1,893、定开/封闭 1,341、低于同类中位 1,076、回撤超上限 634、机构份额 582、场内 301、指标截止日不一致 148、可比旗标 114、年化非正 32、窗口不足 9。

## 4. 生产入口与可用变化

- 页面 `/#/rankings`：单一名称「债券基金表现榜」，显示 8,748/2,157/711/8 四项摘要、类型统计、规则折叠、单一名单；没有候选层、待核、近门槛、Top10、核心/增强等入口。
- 支持搜索、类型筛选、排序、分页、详情弹层（规则核对/同类中位/回撤上限/未入选原因说明）、最多 3 只对比、加入自选、CSV 导出；390 首屏直接显示首只基金卡片，筛选收进折叠区。
- 新 API：`GET /api/v1/performance/ranking`（含 `?fmt=csv`、`q`、`style`）、`GET /api/v1/performance/fund?code=...`；只读、绑定当前 committed publication 的 run/分数。
- 详情页当前正式身份改为「债券基金表现榜」，不再显示旧「纯债稳健榜」；历史旧发布仍按原标签展示。
- 历史 Gen118 及之前 publication/screen_decision/日报未改写；仅新增 Gen120（及被向前替代的 Gen119）。
- 1.8.9 修复日报迁移口径：受控重筛日报 `20261222T200038-daily-19cdfc#r2` 绑定 Gen120，正式名单变化只写 `债券基金表现榜 +705/-8`，不再把旧观察/受限/新锐榜列为正式榜进出。

## 5. 生产验收与回归

- `audit/2026-12-api-audit/stage640/capture_stage640.cjs`：**21/21 checks**、7 张 1440/390 截图、0 pageerror；输出 `audit/ui/stage640/deployed/`。
- 验证项：1.8.9/100 表；Gen120 契约与计数；API 单一名单 711；规则元数据/上限；每行数值完整；分类计数一致；页面标题/摘要/行数；无候选分层；搜索；类型筛选；排序；详情弹层规则；对比选择与跳转；CSV 与 API 行一致；基金深链可加载；Gen120 日报绑定与单一榜单变更行；旧 `run_id` 深链回看 Gen118 增强榜 #2；390 首屏候选行与无横向溢出。
- 测试：镜像 `fundana:1.8.9` 全量 **2,259 tests OK（skipped=13，293.318s）**；`tests/test_stage640.py` 8 项（含两个日报迁移用例）；本地全量见 `source_test_results.json`。
- `fundana verify --db`：739 文件 `ok=true`，problems=[]；发布门禁 0 block，5 条既有 warning（跨源样本、估值下线、stale_publication、board_drift、DSR 未登记）。

## 6. 补证一：Gen112/115/116/118 冻结输入逐只回放

脚本 `audit/2026-12-api-audit/stage640/replay_frozen_rule.py`；只读 `screen_run_input` 冻结 JSON，保留冻结 `style_code`，使用当前 `fund_share_class` 做机构份额与家族代表判断（限制见下）。结果 `frozen_replay_result.json`：

| Gen | nav_as_of | 冻结输入 | 旧正式(稳+增) | 旧 L9 | 旧八榜并集 | 新可比较代表 | 新入选 | 旧正式保留/落选 | 新入选来自旧并集 | 新入选不在旧榜 |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| 112 | 2026-12-17 | 8,734 | 13 | 16 | 144 | 2,156 | 714 | 7 / 6 | 20 | 694 |
| 115 | 2026-12-18 | 8,748 | 14 | 18 | 142 | 2,156 | 710 | 6 / 8 | 17 | 693 |
| 116 | 2026-12-18 | 8,748 | 14 | 18 | 142 | 2,156 | 710 | 6 / 8 | 17 | 693 |
| 118 | 2026-12-21 | 8,748 | 14 | 18 | 141 | 2,157 | **711** | 6 / 8 | 16 | 695 |

- **Gen118 回放与 Gen120 生产名单逐只一致**（711/711，差集为空）；分类计数也一致（可转债59/信用28/指数74/一级33/纯债266/利率29/二级115/中短债107）。
- Gen118 旧正式榜落选 8 只：003167、008761、008875、009615、010803、472007 低于同类中位；018138 为同基金非代表份额；020060 三年回撤超本类上限。
- Gen118 新入选按旧层级分布：L2 61、L3 34、L4 1、L5 105、L5.5 4、L6C 187、L6E 128、L7 112、L8 21、L8H 50、L8R 1、L9 7；新名单 695 只从未进入旧八榜。
- 新入选冻结申购状态（Gen118）：开放申购 462、限大额 188、暂停申购 61；`buyable_state` 为 confirmed_yes 650 / confirmed_no 61。旧正式榜 14 只全部 confirmed_yes（旧规则有申购门槛）。
- 限制：旧 `screen_run_input.metric_json` 未保存 `basis_quality/unconfirmed_steps`，未冻结 `class_letter` 与基金简称；回放按冻结数值/窗口/旗标计算，机构份额/名称检查用当前表，不能补证那两列。

## 7. 补证二：按时间留出的前瞻对照

脚本 `audit/2026-12-api-audit/stage640/holdout_forward.py`；结果 `holdout_forward_result.json`。全部为决策日之后净值（`forward._chain` 精确收益链），不把截面历史年化当预测。

### 7.1 季度快照（`fund_metric_snapshot` 1095 日，2023-12-31..2026-09-30）

12 个季度快照，可比较代表 1,295→2,084，入选 354→741；回撤上限 2025-12-31 校准，2026-03-31 起为校准后样本外留出。分类/份额/费率/开放状态用当前表（非 PIT），快照无 comparability/basis 旗标。

| 区间 | 快照数 | 新入选均值 | 全代表等权 | 同类等权 | 新−同类 | 新入选回撤 | 全代表回撤 | 跑赢同类比例 |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| 90 日（全部） | 11 | 0.7547% | 0.7064% | 0.7719% | −0.0172pp | 0.7819% | 0.9228% | 52.35% |
| 180 日（全部） | 10 | 1.7212% | 1.6628% | 1.8535% | −0.1323pp | 1.0992% | 1.3096% | 47.73% |
| 365 日（全部） | 8 | 3.4735% | 3.6545% | 4.2496% | −0.7761pp | 1.5115% | 1.7544% | 40.87% |
| 90 日（2026 样本外留出） | 2 | 0.4177% | 0.4987% | 0.5135% | −0.0958pp | 0.8270% | 0.8695% | 48.92% |
| 180 日（2026 样本外留出） | 1 | 1.1308% | 1.1152% | 1.1264% | +0.0044pp | 1.1040% | 1.2661% | 50.79% |

- 换手：相邻季度名单 Jaccard 0.62–0.81、替换率 13.8%–24.3%；2025-12-31 校准边界替换率 43.2%（上限校准切换导致）。
- 清盘/合并/缺净值：90/180/365 日窗口内入选基金生命周期事件 0、缺前瞻净值 0；全代表在 2026-03-31 后各有 1–2 只生命周期事件。快照宇宙本身不是完整历史 as-of 宇宙，幸存者偏差未消除。
- 历史申购：`fund_buyable_daily` 最早 2026-10-31，2023–2026Q3 快照没有历史申赎快照；新规则也不以申购状态为准入，不填 0、不推断。
- 结论：新规则在季度快照中**没有跑赢同类等权**（365 日 −0.776pp），但入选组合回撤低于全代表（1.51% vs 1.75%）；2026 样本外留出只有 1–2 个快照，不能作为策略有效性证据。

### 7.2 冻结发布快照（2026-11-05..2026-12-21，21 个 legacy publication）

19 个日期可回放（Gen95/96/97 的 1095 指标缺 `end_date`，2 个日期排除）；前瞻为 5/10/20 交易日与至 2026-12-21。旧正式榜=稳健+增强；旧 L9=layer_reached='L9' 且 passed=1；旧八榜并集含观察/受限/新锐。

| 区间 | 快照数 | 新名单均值 | 旧正式榜 | 旧 L9 | 全代表 | 同类等权 | 新−旧正式 | 新−同类 | 新回撤 | 旧回撤 | 新跑赢同类 |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| 5 交易日 | 14 | −0.1401% | −0.0633% | −0.0595% | −0.1782% | −0.1711% | −0.0768pp | +0.0309pp | 0.2644% | 0.1367% | 50.77% |
| 10 交易日 | 11 | −0.2159% | −0.0856% | −0.0834% | −0.2759% | −0.2620% | −0.1303pp | +0.0460pp | 0.5045% | 0.2443% | 52.95% |
| 20 交易日 | 8 | −0.0515% | −0.0234% | −0.0899% | −0.0597% | −0.0513% | −0.0281pp | −0.0002pp | 0.7320% | 0.3803% | 51.72% |
| 至 2026-12-21（变长 2–31 日） | 19 | −0.0618% | −0.0673% | −0.1050% | −0.0820% | −0.0736% | +0.0055pp | +0.0118pp | 0.4696% | 0.2585% | 52.29% |

- 新名单 710–754 只，旧正式榜 4–124 只（legacy v11/v12 榜单规模变化大）；两者重叠很小：Gen118 新名单仅 6 只来自旧正式榜、16 只来自旧八榜并集、695 只从未进入旧榜。
- 换手：新名单相邻交易日 Jaccard 0.87–0.99（12-08/12-09 不可回放排除后）；旧正式榜换手低但基数很小。
- 清盘/合并：所有窗口新/旧名单生命周期事件 0、缺前瞻净值 0（12-18/12-21 决策日尚无后续交易日，不计均值）。
- 历史申购影响：新名单在 Gen112/115/116/118 分别有 63/63/63/61 只 `confirmed_no`（暂停申购），约占 8.6%–8.9%；旧正式榜 0 只暂停。新规则不再用申购状态准入，这是“历史申购缺失”的直接代价，详情/列表用冻结与当前申赎状态展示。
- 窗口高度重叠，汇总均值不是独立样本；最长仅约 31 个交易日，远未达到 30/90/180/365 天成熟前瞻；不用于统计显著性验收。

## 8. 补证三：Gen120 日报、旧链接与严格 PIT

### 8.1 Gen120 日报贯通

- 受控重筛日报：`report_id=20261222T200038-daily-19cdfc#r2`，`generated_at=2026-12-22T21:02:01+08:00`，`kind=formal_publication`。
- `facts.run`：`daily_run_id=20261222T200038-daily-19cdfc`、`screen_run_id=20261222T200052-screen-3eedde`、`context_id=6383ec7ea2a24c40bc4a9563b19b0a5d`、`generation=120`、`as_of=2026-12-21`。
- 变更行：`正式榜单 generation 118 → 120`；`正式榜单 gen 118→120 进出：进入 705 条、退出 8 条（债券基金表现榜 +705/-8）`。日报 Markdown 筛选快照：`债券基金表现榜=711`；不再出现旧观察/受限/新锐榜。
- API `/api/v1/report/daily` 与 UI `/#/report` 均显示上述内容；1.8.9 之前生成的 r2 曾显示旧八榜 139 条退出，已恢复 r1 后用修复代码重新生成 r2，旧 r1 不可变。

### 8.2 旧 publication / 旧链接回看

- 旧 run 深链 `#/fund/003167?run_id=20261222T073841-screen-3be3d1&tab=decision`：API 返回 Gen118、`board=bond_enhanced`、`board_label=增强债榜`、`passed=true`、`rank=2`；页面决策快照显示「增强债榜 #2」与 12-22 07:38 对比轮次。
- 1.8.12 修复：旧深链页头徽章按历史 run 决策快照显示「增强债榜 #2 + 历史快照」，不再显示当前 Gen120「未入选正式榜」；当前 run 仍显示当前发布绑定（UX-18 关闭）。
- 旧 publication revision 目录 112/115/116/118/119/120 全部存在，`validated.json` 的 sha256 与 `publication.manifest_sha256` 全部一致，`report.json` 均在；`/api/v1/performance/fund?run_id=<legacy>` 返回 404 `performance_not_published`（预期）。
- `verify --db` 739 文件通过，历史 publication/screen_decision/日报未改写。

### 8.3 严格 PIT 边界

脚本 `audit/2026-12-api-audit/stage640/strict_pit_shadow.py`；结果 `strict_pit_shadow_result.json`。

- `computed_at IS NULL`：`fund_metric_daily` 0、`fund_metric_snapshot` 0、`fund_metric` 0。`load_as_of` 的 `computed_at IS NULL OR computed_at <= ?` 分支当前不会触发；该写法本身把 NULL 当作可见，仍是未来需要收紧的边界。
- 事件可见时间：16,877 条公司行为；`available_at` 空 0、`observed_at` 空 0、`announced_at` 空 16,869（仅 8 条有公告时间）；`ex_date<=2026-12-21` 16,877 条、`available_at<=2026-12-21` 16,877 条、`ex_date<=2026-12-21 且 available_at>2026-12-21` 0 条。
- 边界样本 009615：`ex_date=2026-12-21`、`announced_at=2026-12-18`、`available_at=2026-12-21`；`load_events(as_of=2026-12-18)` 不含该除息日，`as_of=2026-12-21` 含该除息日。
- 严格影子：Gen116 决策时刻 `2026-12-21T07:38:58`，strict 原始 45,484 行/8,008 只；365 日 defined 7,366 只与冻结输入逐字段一致（0 值差）、1095 日 5,081 只一致；`posthoc_unavailable_rows=2,404`（最新表在决策后重算，不能补）。Gen118/120 决策时刻 `2026-12-22T07:38:58`/`20:00:56`，原始 45,453 行/8,006 只；365 日 defined 7,357 只、1095 日 5,085 只与冻结输入一致（0 值差）；`filled_rows=26,601`、`posthoc_unavailable_rows=0`。
- 限制：16,869 条事件的 `announced_at` 为空，`available_at` 多与除息日同日，`observed_at` 是 2026-12 回填时间；严格 PIT 只能证明 `ex_date/available_at` 不晚于决策日，不能证明多数事件公告在决策时已可见。事件公告可见时间仍是披露边界，不把回填当当时公告。

## 9. 已上线且用户可感知 / 仅后台 / 未完成

**已上线且用户可感知**
- `/#/rankings` 变成一张完整债券基金表现榜（711 只），无候选分层；搜索/类型/排序/详情/对比/自选/CSV；390 首屏可见候选。
- 详情页标题徽章改为「债券基金表现榜」，并与新规则证据一致。
- 发布报告页的受控重筛日报绑定 Gen120，只显示「债券基金表现榜 +705/-8」，不再显示旧观察/受限/新锐榜退出。

**已修复但仅后台/证据可见**
- 新 `performance_v1` 筛选引擎、冻结分类回撤上限、固定代表份额、单一 board 输出；生产门禁对表现名单跳过旧配额/双榜/持仓规则性检查但保留覆盖/日期/验证/原子发布/恢复点门禁。
- Gen120 替代 Gen119（累计收益字段单位修正）；历史不改写；恢复点与完整验证包。
- 修复详情/对比旧标签映射、`screen_run` 摘要、报告分支；1.8.9 修复日报迁移口径；1.8.10 补表现规则 forward cohort 控制组；1.8.11 修复 Windows restore 冒号文件名。
- 补证脚本与结果：冻结回放、季度/冻结发布前瞻、严格 PIT 边界与字段级影子、旧 revision 校验、12 家族证据调查、压力复投、Gen120 固定 cohort。

**未完成或仍有风险**
- P1-B 样本外/前瞻（IC 95% CI 下界 >0、DSR ≥0.95）仍未完成；时间留出对照未显示新规则跑赢同类等权或旧正式榜，本榜只是历史表现筛选，不宣称预测能力。
- 2027 交易日历：沪深交易所 2027 官方休市通知仍未发布；已按用户 2026-12-23 决定改用国务院 2027 放假通知 + 周末休市规则推导（`state=derived`，`usable=true`，不冒充官方），2027-01-04 起门禁可用；2028 仍缺表，保持 `calendar_unknown_year` 阻断。官方通知发布后以原文复核并替换为 HOLIDAYS。
- 连续 3 个应披露净值日自然调度已 **3/3**（12-21/12-22/12-23；12-23 22:50 自然成功发布 Gen122，nav 2026-12-23，714 只）；12 个旧增强待核家族缺发行人级/完整前十债券证据，维持 `holdings_unknown`；严格 PIT 费率/家族/身份仅当前表（费率有 src_jbgk_profile 决策前观察 8,843/9,268 只、0 差异），事件 `announced_at` 仅 8/16,877 非空；更早季度未全量重审。
- 旧 `run_id` 深链页头徽章仍显示当前 Gen120 绑定（决策快照为旧版本，UX-18）；旧八榜在历史迁移日报 r1 中保留，r2 已按单一榜修复。
- 本次 20:00 上线为同一已发布净值日 2026-12-21 的受控重筛；随后的 2026-12-22 22:50 与 2026-12-23 22:50 自然窗口分别发布 Gen121（nav 2026-12-22，714 只）与 Gen122（nav 2026-12-23，714 只），自然调度 3/3 达成。
- Gen119 → Gen120 的修正过程保留在 publication 历史中；Gen119 原三个累计收益字段有单位错误，当前展示与 API 只读 Gen120。

## 9.1 追加补证（1.8.10 / 1.8.11）

- **Gen120 固定 forward cohort**：`20261222T200052-screen-3eedde`，`publication_id=9cc7f337…`，`business_date=2026-12-21`，`created_at=2026-12-22T21:21:07+08:00`；成员 `formal 711 + control_style 1,446 + control_risk 2,133 = 4,290`；同日修订 `is_revision=1`、`revision_of=20261221T231329-screen-f4d4aa`。`forward.evaluate(due_only=True)` 跳过 4 个未到期 horizon；2026-12-22 23:42 对 Gen120 cohort 执行 `fundana forward --cohort` 后写入 8,628 条 `not_ready`（30/90/180/365 各 2,157）、matured 0；`/api/v1/forward/cohorts` 已返回该 cohort。
- **12 个旧增强待核家族补证调查**：`pending_families_evidence.json`；12 家族全部维持 `holdings_unknown`（006896 `credit_issuer` limited_pass，但 `top10` unknown；206015 报告证据重采 complete，convertible 0.0 / non_rate_upper 50.93，仍 credit_issuer unknown；015500 报告证据 not_found）。公开 2026Q3 季报 5.5 只披露前五大债券与类别合计（`non_rate_upper_pct` 多数 >35%），缺发行人级明细/完整前十债券，无法证明 `credit_issuer <=35%`；按规则保持待核，不写成超限、不补 0。追加 `pending_families_midyear_probe_result.json`：519188 的 2026 中期报告（15 页）与 2025 年度报告（19 页）同样只列「前五名债券投资明细」（中报 5 行、年报 4 行，无「所有债券」明细），其余 11 只批量探测被公告正文接口限流（RemoteDisconnected）未获正向证据。
- **严格 PIT 字段级影子**：`pit_field_shadow_result.json`。Gen116/118/120 的 `style_code`、`manager_tenure_min_days`、`family_id`、`identity_status`、`estab_date` 全部一致；`buyable_state` Gen116 22 只不一致、Gen118/120 0；`purchase_status` Gen116 41、Gen118 2、Gen120 0；`asset_scale_billion` 分别有 279/281 只 as-of 历史缺失、`share_scale_billion` 39 只缺失，引擎回退当前 profile；费率/家族/身份仅当前表（`current_only`），不冒充当时可见。补充 `pit_provenance_result.json`：`fund_fee_meta`/`fund_fee_tier` 的 `observed_at` 全部 ≤2026-12-14，早于 Gen112/116/118/120 决策（但无逐日历史版本表，不能证明期间未变更）；`src_jbgk_profile` 存有 observed_at ≤2026-12-14 的原始概况快照（10,423 只），逐只取决策前最新观察后 8,843 只与 `fund_profile` 重合、三项费率逐项一致（0 差异），可作为这 8,843 只费率字段的决策前观察证据，余 425 只 profile 无 jbgk 观察；身份字段：决策前 jbgk 观察覆盖 fund 表 8,861/9,273 只（412 只无观察），full_name/company_name/estab_date 与当前 fund/fund_profile 逐项一致（0 差异，Gen112/116/118/120 同），identity_status（运作状态）与 family_id（fund_share_class）无时间戳仍 current_only；`fund_profile`/`fund` 多数 `updated_at` 在 2026-12-22 07:38（Gen116 决策后、Gen118 前），对 Gen116 属事后。`
- **事件公告可见时间**：Stage 6.40 时点 16,877 条公司行为中仅 9 条 `em_dividend` CONFIRMED（8 条有 `announced_at`）；15,007 条 `em_pzd` DERIVED_SERIES、1,791 VENDOR_CONSISTENT、49 VENDOR_DECLARED、21 CONFLICT 无公告日期。12-22 22:50 daily 的 dividends 阶段新增 42 条 confirmed 事件后，当前 `fund_corporate_action` 16,977 条中 `announced_at` 非空 **47** 条（47 条均为 em_dividend CONFIRMED，另有 1 条 CONFIRMED 无日期）；新增公告日期仅对决策时点晚于采集时点的 cohort 可用，Gen120（12-22 20:00）严格 PIT 仍以 8/16,877 边界为准。严格 PIT 只能按 `ex_date/available_at` 截止，不能证明多数事件公告当时已可见；这是结构性披露边界。`external_blocked_rechecks_20261223.json` 记录当前分布。
- **Gen121 分类/合同基准抽查与修复（style-2026.12.4 代码完成，未部署）**：`classification_audit_gen121_result.json`。714 只合同基准 100% 非空；3 只复核候选：018679（招商安和债券A，混合二级，85% 信用债+7% 红利低波+3% 恒生，原 `bond_credit`）、018830（汇添富稳健回报债券A，混合二级，80% 政金债+15% 中证800+5% 活期，原 `bond_rate`）、270044（广发双债添利债券A，混合一级，45% 企业债+45% 可转债+10% 国债，原 `bond_rate`，权重 45<50 回退误判）。修复：`classify_benchmark` 显式权重无 >=50% 主导类时返回 `None`（全无比例仍关键词兜底）；`classify` 中 benchmark credit/rate 不再覆盖 `债券型-混合二级`；`CLASSIFIER_VERSION` 升 `style-2026.12.4`。复核结果：018679/018830→`bond_secondary_enhanced`（`type_secondary`），270044→`bond_primary_enhanced`（`type_primary`）。离线影响（`style_fix_impact_result.json`）：全库 9,273 只中 183 只风格变化（6 只孤儿 style 行 + 177 只当前基金；104+14+14 混合二级→secondary、22+8 混合一级→primary、8 持仓转债→convertible，另有 4 只边界副作用：013140/021331/660016 中短债→pure、005610 长债 rate→pure），Gen121 入选 714 中 5 只变化（008936/015239/018679/018830→secondary，270044→primary）。**未部署、未改写 Gen121 publication**，生产仍 1.8.13/style-2026.12.3；评审决定（`style_fix_review_decision_20261223.json`）：接受 4 只边界副作用，不追加关键词映射，待 22:50 窗口 3/3 后构建部署 1.8.14。
- **Gen121 入选 714 只异常复核**：`selected_anomaly_audit_gen121_result.json`。714 只全部有 1095 日指标（缺失 0）：`annual_dec` 全部 >0（0.0217%–12.498%）、`undefined=0`、`basis_quality=primary` 714、`return_evidence=confirmed` 714、`unconfirmed_steps=0`、`metric_flags` 非空 0、`n_obs` 705–727、`events_applied` 0–12、`nav_points` ≥709、`freshness_days=0`、无同族/同代码重复；唯一 `gap_max_days>30` 为 000497 的 731 天（2014-01-17→2016-01-18，位于 3 年窗口 2023-12-25 起之前），不影响 3 年指标。可买状态：开放申购 467 / 限大额 187 / 暂停申购 60。
- **压力事件复投**：`pressure_replay_stage640_result.json`，Gen118 正式 14 + 增强待核 12 家族 + 边界样本共 31 只、89 个窗口；2 个判定变化：005138/005139 `worst60_5y` 由 ok→watch（−6.17%/−6.27%，watch −6.0、block −8.0），最大差异 2.04bp，缺 growth_pct 0；未改 `risk_gate` 阈值。
- **Windows `backup.restore` 冒号文件名**：1.8.11 `backup._safe_tar_members` 在 Windows 下把成员名 `:` 换成 `_`；端到端合成备份恢复 `ok=true`、`reports_renamed` 1 条，恢复为 `manual-2026-12-20T18_06_46+08_00.json`（`windows_restore_check.json`）；Linux 生产保持原名。
- **Q1/Q2 raw_missing 与更早季度逐键修复**：当前 `fund_holding_bond`/`src_zqcc_holding` Q1 86,394 行、Q2 85,531 行 raw_sha256 全部可解析，`fund_holding_quarantine` 0；全部 43 个报告期（2016Q1–2026Q3）raw_sha256 缺失/空值均为 0；43 期 canonical 与 src 行数（1,836,664）及 `pct_nav` 合计一致。全期逐键 dry-run 发现 50,878 键不一致；已执行实际修复（备份 `backups/stage640-holdings-pre-repair-20261222T220522/holdings_pre_repair.sqlite`）：50,781 键直接修正、97 键经 827 行重复 `bond_code` 敞口聚合后修正，累计 canonical 50,878、src 98、ledger 50,878；180 个 raw_missing 版本均有有效替代 raw（unresolved=0）；postcheck `mismatched=0`、errors=0。2026Q1/Q2/Q3 原本 mismatched=0，当前数据未变。
- **2027 交易日历（推导表已启用；2028 仍阻断）**：沪深交易所 2027 官方全年休市通知截至 2026-12-23 08:38 仍未发布（上交所最新仍 2026-09-17 的 2026 通知；`calendar_2027_recheck_result.json` `sse_has_2027=false`、`szse_has_2027=false`）。按用户 2026-12-23 决定：`cn_calendar.DERIVED_HOLIDAYS[2027]` = 国务院 2027 放假通知（国办发明电〔2026〕10号）+ 周末休市规则（18 个工作日休市；调休上班周末不开市）；`calendar_state("2027-01-04")` 返回 `state=derived`、`official=false`、`usable=true`、`code=None`，门禁接受；`coverage` 显示 `official_years=[2026]`、`derived_years=[2027]`、`missing_years=[2028]`、`first_missing=2028-01-01`。2028 仍 `calendar_unknown_year` 阻断；用户同日指示取消 2027 官方通知自动复查（12:30 任务已删除，22:55 任务已移除该项）。
- **自然调度 3/3（2/3，仍待时间）**：`2026-12-22 22:50` 自然窗口触发 daily `20261222T225000-daily-cf6b9b`（trigger=auto、force=False），23:15:11 success；publish_signature=material_change，publish_precheck ok（714），gate `blocks=[]`、`status=warning`（validation_cross_source / valuation_unavailable / stale_publication / dsr_skill），发布 **Gen121** `ac35099f4010488eabd319e4cc6b5cfa`（run `20261222T231153-screen-1e6bb1`，nav/metric 2026-12-22，714 只），publish_verify ok（problems=[]）；post-publish 到 23:38:50（maintenance/raw_evidence/forward/shadow_forward/db_optimize 均 ok）。应披露净值日连续计数 12-21 与 12-22 → **2/3**；12-23 07:30 自然窗口运行（`20261223T073000-daily-adf1f5`）但 `nav_date` 仍为 2026-12-22（`no_new_effective_date`）受控跳过、不计入；下一窗口 2026-12-23 22:50。
- **forward 评估**：自然 daily forward 阶段自动创建 Gen121 cohort `20261222T231153-screen-1e6bb1`（members 4,299 = 714 formal + 控制组，distinct 2,157）并记录 8,628 条 `not_ready`（4×2,157）、matured 0；Gen120 cohort `20261222T200052-screen-3eedde` 的 `due_only` 刷新因 4 个 horizon 未到期被跳过（无 obs 行），随后执行 `fundana forward --cohort 20261222T200052-screen-3eedde` 写入 8,628 条 `not_ready`、matured 0（30/90/180/365 全部 not_ready，`forward_gen120_evaluate_stdout.txt`）。
- **1.8.12 旧链接页头**：旧 `run_id` 深链页头显示「增强债榜 #2 + 历史快照」，与决策快照一致；当前 run 仍显示当前发布绑定（UX-18 关闭）。

## 10. 交付索引

见 `README.md`、`production_facts_stage640.json`、`findings_closure_matrix.md`、`production_acceptance_log.md`、`next_phase_plan.md`。

## 11. 2026-12-23 22:50 自然窗口与 1.8.14 部署

- **自然调度 3/3**：daily `20261223T225000-daily-3d3b1a`（trigger=auto、force=False）22:50→23:14:26 success；screen run `20261223T231123-screen-9318ce`（universe 8,777、formal 714）；publish_signature material_change；publish_precheck ok；gate `blocks=[]`、`status=warning`（validation_cross_source / valuation_unavailable / stale_publication / dsr_skill）；coverage 严格到期 7,883/8,104=97.27%（线 97%）、全量 7,975/8,799=90.64%（线 88%）；**Gen122** `057b68b1f1e4476091873e6b4320359c`，nav/metric 2026-12-23，status committed，manifest `94a42fdf…`，context `bf0c9e0d34190c4f163f31c1f41f420f`；publish_verify ok。
- **forward**：daily forward 阶段自动创建 Gen122 cohort `20261223T231123-screen-9318ce`（members 4,299、not_ready 8,628、matured 0）；Gen120/Gen121/Gen122 cohort 均 8,628 条 not_ready / 0 matured。
- **1.8.14 部署**：3/3 确认且日终备份完成后（`backups/20261223T231447-daily`，valid、includes_raw、13,766,365,219 字节、generation 122、app 1.8.13），2026-12-24 00:02 更新 `.env` → `docker compose up -d --no-build`；api/scheduler 均 `fundana:1.8.14` healthy；healthz `1.8.14` / 100 表；`verify --db` 742 文件 `ok=true`、generation 122；publication Gen122 未被改写；Gen121 历史保留；style-2026.12.3 历史 52,740 行保留，style-2026.12.4 行将在下一 fuse run 生效；回滚镜像 `fundana:1.8.13` 保留。证据 `deploy_1_8_14_result.json`。
