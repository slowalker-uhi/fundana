# Stage 6.19 下一阶段计划（2026-12-13 23:05 起草）

> 起点：生产 **1.0.30**（`sha256:bd6c412315363ad7c424d17813d4d58def24d04d5e8c585cb26aa4cda98d8d37`，GIT_SHA `cf7531a`，由 GitHub Actions image job 构建），schema **0075**（75 迁移 / 96 表），发布基线仍为 gen102 `414f6da355584fa7be935d61eb20e5ff`（nav/metric 2026-12-11，全量 95.49% / 到期 99.06% / strict 缺 72 → blocked）。Stage 6.18 的 12 项代码与 5 项裁决（D-117B / D-118 影子 / D-119 / D-120 / D-121 / D-CI-01）已落地，但**未产生新 generation**，自然窗口 0/3。
>
> 编号沿用 `audit_report.md` §27.16 的 D-122…D-128；本轮新增的两项排在 D-129 / D-130，避免与既有编号冲突。

## 1. 当前真实状态（不可美化）

| 项 | 事实 |
| --- | --- |
| 发布 | gen102，2026-12-12 22:58:33；12-13 daily 仅 `no_new_effective_date` skip |
| 覆盖率 | 全量 8,348/8,742=95.49%（slack 655）；到期 8,295/8,374=99.06%（slack 172）；**strict 8,295/8,625 需 8,367，缺 72 → blocked** |
| 筛选 | universe 8,696 → L9 通过 161 → 发布 48；holdings 新门下仅 2 只 qualified（009615 74.15% / 017509 90.09%），159 只 insufficient（scope_top5 96 / scope_top10 24 / insufficient_identity 87 / partial_deep 38） |
| 指标契约 | `fundana-risk-2026.12.1` 76,032 行；`fund_metric_snapshot` 0 行（只在发布时写，历史 365 期仍 `live_unnsnapshotted`） |
| 榜单 | bond_stable 36/50、bond_enhanced 12/50；影子去耦可到 50/50（gained 14、held_back_by_cap 20、published 48 → 62） |
| 备份 | 5 份保留（4 PROTECTED）118GB；最新 `20261213T205521-pre-1.0.30` 9.57GB / valid / recovery_point `9bdfef1c…` |
| 回归 | 宿主 1,989 / skip 12 / 219.8s；镜像 1,962 / skip 13 / 246.2s；云端 backend 1,936 / skip 1 / 72s |
| CI | `ci.yml` 五 job（backend / frontend-static-verified / browser / image / image-verify）；run `49112424032` 全绿，1.0.30 镜像即由该 job 产出 |

## 2. 待裁决（与 §27.16 同号）

### D-122 · strict 长期 blocked 的处置（P0，业务）

决策 B 生效后 12-11 即 shortfall 72、12-10 shortfall 165。若不做任何事，**每个交易日都会 blocked**，发布链停在 gen102。三条路：

| 选项 | 做法 | 代价 |
| --- | --- | --- |
| A 份额族顺延（宽限期内同族仍在披露） | 把"份额→基金实体"写成契约并回填 `estab_source` | 需份额族映射（已建 3,065 多成员 / 445 单成员） |
| B 接受 blocked，直到真实披露补齐 | 不改分母，只做缺口归因 | 系统失去每日更新价值 |
| C 低频池分口径 | 周更/月更基金拆出主口径，两套分母 | 改动面最大，需新池定义 |

**建议**：先跑"strict 缺口归因"（72 只 × 最近净值 × 供应商是否覆盖 × 是否连续 N 期不披露），用证据决定 B 是否成立、A 是否可行；禁止改 97% 阈值。

### D-123 · 2027 节假日表来源（业务 + 工程）

现状 `cn_calendar` 只覆盖 2026，缺 2027/2028（382 天），`is_trading_day(2027-01-01)=True`。需定：数据来源（交易所公告 / 第三方日历）、维护方式、以及"未知年份是否允许拒绝到期判定"。建议：未知年份时 `calendar` 块报 `unknown` 并**阻断到期判定**，而不是默认"是交易日"。

### D-124 · 短债 Sortino 触顶（业务）

577/918=62.85% 的短债 Sortino 封顶，分桶后各桶中位仍 10.0 → 该指标在短债上无区分度。三选一：缩短评估期 / 换下行风险指标（如 downside deviation 或最大回撤比）/ 展示层显式标注"触顶不可比"。禁止反推杠杆或伪造分散度。

### D-125 · 持仓门后的榜单规模（业务）

161 只 L9 通过者只有 2 只 qualified，正式榜实际 48 只。需定：接受小榜单（不足即空榜 + 原因），还是给"披露深度不足"单列观察档（不占正式榜位、不参与排序分、标注 `evidence=insufficient`）。建议后者，且设"正式榜 < 10 只即显示空榜原因"。

### D-126 · 配额去耦是否上线（业务）

影子：bond_stable cap 50 / 现行 36 / eligible 70 / 影子 50 / gained 14；published_now 48 → if_decoupled 62。前置：①D-122 有真实发布；②影子成员风险特征（回撤/波动/久期/费率）无显著恶化；③家族/公司约束仍生效（trim_by_reason family_rep_lost 33 / company_cap 42）。

### D-127 · 费率/份额族写入链路是否接采集（工程）

本轮只做适用性分析（fee_term 0 行）：赎回 @7 天 known 6,825 / unknown 1,618，申购 @1 万 known 8,294 / 149；整数天合并后真实缺口仅 291 只。是否把 `fee_term` 与 `share_family` 接进采集链路（涉及 `share_class` 维度改造），需工程定。

### D-128 · F-129 修复方式（工程）

`pending_migrations` 改为三态（ok / unreadable / no_ledger）：读不到台账时不得返回"全部 pending"，serve 应报明确原因并退出；同时补一条"只读打开失败"的测试。

### D-129 ·（新增）指标快照历史回填（工程）

`fund_metric_snapshot` 只有发布当日写入，历史 365 期全 `live_unnsnapshotted`，导致"发布后是否漂移"只能靠离线探针。建议新增 `snapshot-backfill --as-of <date>`（只读 metric、只写快照），先回填 gen97…gen102 六个发布点；**禁止**覆盖已存在快照行。

### D-130 ·（新增）F-130 语义化（工程，P3）

`/funds/{code}` 的 `publication_metric_compare` 无快照时返回 `{"state":"no_snapshot"}`，不返回 `null`；与 D-128 同批做。

## 3. 筛选科学性（无编号，对应 AGENTS §10.2/§10.3）

- 同类分桶：短债 / 中长期纯债 / 一级 / 二级 / 可转债不得同标准横比（与 D-124 联动）。
- 家族去重：11/11 重复占榜全部同族；`share_family` 3,065 多成员。
- 策略证据：IC 置信区间与 DSR 未达验收线 → 榜单只能标 `RESEARCH_ONLY`；本轮不新增策略，只做"证据强度可视化 + 前瞻跟踪"。
- 前瞻：forward 去重后 observation 218,064（旧 JOIN 242,580，虚高 11.243%），matured 24,979，可用于真实前瞻评价。

## 4. 自然窗口验收（12-14 / 12-15 / 12-16）

| 检查 | 通过标准 |
| --- | --- |
| daily 轮次 | 每个交易日 07:30 与 22:50 各一轮，无 force，success 或有据 skip |
| generation | 三个交易日内至少递增 1 次（有真实新净值日） |
| 日期证据 | `unproven` 0；`flat_unproven` 不因批量披露误判 |
| 门禁 | blocking 0；strict blocked 出现必须附缺口归因（D-122） |
| 指标 | 发布时快照写入；`metric_state` 在榜单/详情可见 |
| UI | 桌面 36 列 + 移动卡片可读；对比页显示快照差异 |
| 健康 | `/api/v1/health/daily` business ok；`consecutive_blocked_windows` 有解释 |

## 5. 明确不做的事

- 不降 97% / 90% 门禁，不扩大容差，不 `--force` 制造成功。
- 不用 catch-up 轮次顶替真实交易日计数。
- 不批量 UPDATE 历史 metric 或 forward 行；回填只写新表。
- 未证明约束保持前不切线上配额。
- 不把 `RESEARCH_ONLY` 的筛选结论写成"已验证有效"。
