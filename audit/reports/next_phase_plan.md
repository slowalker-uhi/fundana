
# Stage 6.20 下一阶段计划（2026-12-14 03:50 起草）

> 起点：生产 **1.0.31**（`sha256:fd280401edf91e5c241afaee35930f281e24959c0ebf53f3676431804acbc49e`，GIT_SHA `cff435f`，GitHub Actions run `49151467626` 构建），schema **0077**（77 迁移 / 96 表），发布基线仍为 gen102 `414f6da355584fa7be935d61eb20e5ff`（nav/metric 2026-12-11，全量 95.49%、到期 99.06%、strict 98.35% 已 pass）。Stage 6.19 的 8 项修复与 3 项 UI 重构已落地并部署，但**未产生新 generation**（12-12 / 12-13 为非交易日），自然窗口 0/3。
>
> 编号沿用 `audit_report.md` §28.17 的 D-131…D-134。

## 1. 当前真实状态（不可美化）

| 项 | 事实 |
| --- | --- |
| 发布 | gen102，2026-12-12 22:58:33；12-12 / 12-13 无新有效净值日（周末），未产生新 generation |
| 覆盖率（strict，D-122 口径） | 12-11 8,295 / 8,434 = **98.35%**（门槛 97%，slack 114）；grace_not_due 191、unknown_lifecycle 68（60 未到期 / 8 到期）、no_nav_never 39 |
| 覆盖率（诊断口径） | 全量 95.49%、到期 99.06%；12-12 分母 185 covered 0、12-13 分母 187 covered 0（只有周频/irregular 到期） |
| 指标 | `fundana-risk-2026.12.1` `fund_metric` 76,032 行；**中间量四列全 NULL**（0076 只加列，F-144）；`fund_metric_snapshot` 248,763 行 |
| 发布快照 | `publication_metric_snapshot` 回填后 1,547 行 / 221 只，provenance=backfill；其余基金读取端如实 `no_snapshot` |
| 费率/份额 | `fund_fee_term` 28 行 / 3 只（新采集）；`fund_share_family` 3 行，`share_class` 全 unknown；历史 8,644 只 `fee_meta` 未回填 |
| 持仓 | `fund_holding_disclosure` 6 行 / 2 只，全部 `scope=unknown`、`basis=no_alloc` |
| 榜单 | bond_stable 36、bond_enhanced 12；核心 9 列 + 操作列（默认 10 列），四列组渲染 10 / 20 / 15 / 39 |
| 备份 | `20261214T020833-pre-1.0.31` 9,574,722,783B / valid / PROTECTED / point `c9b26588…` |
| 回归 | 云端 backend 2,047（skip 1）/ 81.4s；镜像内 2,020（skip 13）/ 89.3s；宿主定向 UI 91 |
| 日历 | `cn_calendar` 仍只到 2026，缺 2027/2028（D-123 已改为 unknown 即阻断） |

## 2. 待裁决

### D-131 · 短债 Sortino 分母定义（P0，业务 + 研究）

事实：365 天 Sortino 触顶 1,597 / 8,448 = 18.90%，其中短债 58.36%（n=999）、债券指数 35.23%、中长期纯债 19.47%；短债 365 天 MDD P50 仅 0.20%，735 只基金 MDD < 10bp、174 只恰为 0。截断不改变排序（raw vs display top50/100/300 重合 100%），说明问题在「分母趋零导致指标爆表」而非排序错。

| 选项 | 做法 | 代价 / 风险 |
| --- | --- | --- |
| A 维持 cap + 标注（现状） | 显示「≥10（评分截断）」+ `coarse_denominator` | 不解决区分度：短债 6 成样本挤在 cap 上，评分层仍无信息 |
| B 下行偏差设下限（如 max(dd, 5bp)） | 在 `risk.py` 加 `downside_floor_bp` 配置 | 改的是评分输入，必须重算 76,032 行并重发一次 publication；需样本外验证「新口径是否真的更可区分」 |
| C 短债/超短债改用回撤类指标替代 Sortino | 分品类指标契约 | 改动面最大，需新契约版本 + 榜单分数不可比声明 |
| D 同类分位替代绝对阈值 | 用同风格分位数进评分 | 与「跨风格不可横比」一致，但分位随池变动，PIT 复杂 |

**建议**：先做 D-131 研究包（不改生产）：取 999 只短债，比较 A/B/C/D 四种口径下的 **排序稳定性（Spearman）**、**top20 与真实前瞻 3 个月收益的相关性**、**cap 命中率**，用证据选口径；在此之前维持 A，禁止为了让 cap 命中率下降而抬 cap。

### D-132 · 快照回填范围（P2，工程）

现状 221 只 / 1,547 行。扩到全池（8,448 只 × 9 周期 ≈ 76,000 行）需评估写入时长与锁竞争。建议按榜单单批扩（每批 ≤ 1,000 只），回填仍走 `reconstruct` 且 `skipped_ambiguous` 不猜；禁止用 live 值冒充。

### D-133 · 份额族 share_class 推断（P2，业务）

现状 `fund_share_family` 3 行、`share_class` 与 `confidence` 全 unknown。需定推断依据（基金简称后缀 A/C/E/I、费率差异、成立日、规模）与合并阈值。在 `share_class` 未落地前，同族去重只能用 `family_key` 粗去重（当前未参与榜单）。

### D-134 · 历史费率条款回填（P2，工程）

8,644 只 `fee_meta` 只有汇总费率，没有条款级（申购档位 / 赎回阶梯 / 销售服务费）。建议分批 `collect --domain fee`（每批 ≤ 200 只，限速），写入必须带真实 `available_at`，不得用采集时刻冒充生效时刻。

## 3. Stage 6.20 工作包（按优先级）

| 包 | 内容 | 验收 |
| --- | --- | --- |
| W1 自然窗口验收 | 12-14（周一）起连续 3 个真实交易日，每日 22:50 窗口跑 `daily`；记录 skip / publish / blocked 与 strict 覆盖率 | 3/3 有结论；若 blocked 必须给出 reason 与缺口归因，不得 force |
| W2 中间量落库 | 触发一次 `metrics` 重算，确认 `freq/mar_per/mar_annual/downside_dev_dec` 四列非空且与 `risk.py` 内存值恒等 | 抽样 200 只逐字段比对；F-144 关闭 |
| W3 D-131 研究包 | 短债 999 只四口径对比（排序稳定性 / 前瞻相关性 / cap 命中率） | 报告出表，不改生产 |
| W4 快照回填扩批 | 按榜单分批回填，`skipped_ambiguous` 计数公开 | F-141 收窄；读取端 `no_snapshot` 比例下降 |
| W5 份额族 | `share_class` 推断规则 + 同族去重影子 | 影子榜单同族重复数下降，正式榜不变 |
| W6 费率回填 | 分批采集 200 只，核对 available_at | 条款覆盖率与准确性抽检 |
| W7 日历 2027 | 官方年表来源确定并入库 | `calendar.missing` 不含 2027；未知年仍阻断 |
| W8 F-129 | `pending_migrations` 三态（ok / unreadable / no_ledger） | 恢复演练中以 10001 启动报「台账不可读」而非「75 个全 pending」 |
| W9 清理 | F-139 死 CSS、stage619 临时脚本、证据目录体积 | 仓库与工作树干净 |

## 4. 明确不做（本轮）

- 不改 97% / 90% / 5% 任何门禁阈值；不 `--force` 发布。
- 不改 `fundana-risk-2026.12.1` 的 cap 与权重（等 D-131 证据）。
- 不补造净值、不用累计净值平滑曲线、不用采集时刻冒充披露时刻。
- 不做样本内调参后宣称策略有效；IC/DSR 结论沿用「工程成功 ≠ 策略有效」。

## 5. 阻断与依赖

| 项 | 状态 |
| --- | --- |
| Git 推送 | 已通（slowalker-uhi，token 有效） |
| Actions | 五 job 全绿；image job 需 `build_image=true` 手动触发 |
| 生产 | 1.0.31 双容器 healthy，无阻断 |
| 自然窗口 | 0/3，依赖真实交易日 |
