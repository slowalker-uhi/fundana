# Stage 6.35 审计报告 — 费用情景收益统一、自选成本与证据入口

- 版本：`1.8.3`；部署镜像 `fundana:1.8.3`，image `sha256:f2232231069144c61146cb0d0286f35c496ddafbc1d84df7f074caf61364a2c6`（GIT_SHA `7588c41`）
- 部署提交：`7588c41cb4db7a0869a3ac22459f7de31e18d6b2`；tag `v1.8.3` 指向该提交
- 恢复点/备份：`backups/20261220T111203-periodic`（valid/PROTECTED/含 raw，12,320,074,175 字节，Gen113 快照）；部署只替换 API/scheduler 镜像，无迁移、无生产数据写入
- 当前正式榜单：**Gen114** `02ee93f81c644b20b1803f9f681727cc`（run `20261220T115740-screen-dd3f5c`，nav/metric 2026-12-18，八榜不变）
- 日报：`manual-2026-12-20T11:59:33+08:00#r3`（`formal_publication`，Gen114，business_date 2026-12-18）
- CI：部署提交 `7588c41` 的 run `50585789839` success；artifact `browser-artifacts` 661,333 字节 digest `sha256:c89af362…`
- 生产验收：**15/15 checks**、6 张 1440/390 截图、0 pageerror（`audit/ui/stage635/deployed/`）
- 测试：本地全量 **2,244 tests OK（skipped=13，298.400s）**；最终镜像 `fundana:1.8.3` 内全量 **2,217 tests OK（skipped=13，291.956s）**；`tests/test_stage635.py` 7 项

## 1. 结论摘要

1. **报价基础收益与详情/对比统一**：`fees.model.quote` 在完整净值库上改用 `metrics.engine.load_series`、`window.build_window`、`totalreturn.load_events`、`window.resolve_returns`，不再用供应商两位小数日增长率链替代经济收益。`003167` 同截至 2026-12-18、同 365 天：报价基础收益 **2.7030%**，与详情 `return_basis_card`（2.702958%）及对比经济收益（2.7030%）一致；`009615` **3.2573%**，`022842` **5.0123%**，`010803` **3.2328%**，`010053` **4.5412%**。报价返回 `nav_return_end_date / nav_return_basis / nav_return_evidence`，费用页展示「基础区间回报（费用前）· 持有窗口 · 截至日 · 口径」。
2. **无效窗口不再用 365 天指标顶替**：完整净值库下空窗、点数不足、缺口、事件表失败或未确认步骤会返回空收益与原因；`010053` 仍因无适用申购档保留 `purchase_tier_not_found`，成本未知；旧库/最小测试桩保留供应商增长率兼容路径并标 `legacy_schema`。
3. **自选成本与当前费用同源**：自选列表/CSV 改用 `effective_purchase_fees + holding_cost`，显示持续计提费 + 1 万元档申购费按 1 年摊薄；缺档且无挂牌价返回 `purchase_fee_missing`，成本待确认。生产 5 条自选：472007 0.31%、004401 0.44%、485119 0.48%、000003 1.03%、000032 0.53%；未新增或修改生产自选。
4. **覆盖分母文案统一**：`publish.gate.coverage_evidence_check` 优先读取严格到期（`due_strict_97`），普通到期单列「仅对照」；日报 Markdown 与页面把证据构成标为「普通到期证据构成（分母为普通到期，不等同严格到期）」，Gen114 仍为严格 8,351/8,486=98.41%、普通 8,351/8,429=99.07%、缺行 78 归普通分母；门禁判断、阈值与分母未改。
5. **窄屏候选分层可用**：≤760px 候选分层表卡片化，基金、证据/对比/收藏操作、缺项与披露范围无需横移到表尾；新增「证据」入口直达详情 `#holdings-evidence-card`（`?tab=overview&focus=holdings`）。390×844 验收：页面无横向溢出、容器 `scrollWidth == clientWidth`、操作区与状态区均在视口内、点击证据后卡片定位成功。
6. **备份失败退避修正 + 全量验包**：`backup_after_attempt` 在失败结束时记录 `last_backup_try_at` 并持久化到心跳，长于 600 秒的失败/重启不会立即重试；`backup_due/backup_ready` 支持显式 `now` 做确定性测试。周末成功轮换与唯一 PROTECTED 备份保持不变。`backup --verify` 对 12.32GB 恢复点完成全量产物 sha256 与 SQLite `quick_check`，结果 `ok=true`、`problems=[]`；隔离恢复启动仍待下一轮。
7. **边界未变**：2027 官方交易日历仍未取得可核对全年表，`calendar_unknown_year` 阻断保留；连续 3 个应披露交易日自然调度仍为 0/3（下一次窗口 2026-12-21 07:30）；持仓待核、完整组合/发行人/评级/久期边界、策略 `RESEARCH_ONLY` 未变。

## 2. 问题与修复

| 问题 | 根因 | 修复 | 证据 |
|---|---|---|---|
| 报价基础收益与详情不一致（003167 2.8982% vs 2.7030%） | `fees.model._trailing_return_pct` 直接连乘供应商两位小数 `growth_pct`，未走单位净值/事件复权与日期证据 | 完整净值库改走 `engine.load_series + window.build_window + totalreturn.load_events + window.resolve_returns`，按请求持有期计算并返回截止日/口径/证据；无效不回退 365 天 | `tests/test_stage635.py::QuoteReturnContractTest` 3 项；生产 003167 报价 2.702958% 与详情/对比一致 |
| 自选成本仍用统一一折 SQL，缺档显示 0 | `api/watchlist.py` 用旧 `cost_sql`，`effective_purchase_fees` 依赖 `raw_label` 列导致旧库直接返回空 | 自选改 Python 复用真实费档与 `holding_cost`；`effective_purchase_fees` 兼容缺 `raw_label` 的旧表；CSV 增补持续费/1 万档申购费/成本依据 | `test_stage635.py::WatchlistCostTest`；生产 5 条自选成本与依据 |
| 覆盖证据门禁只写普通到期；日报缺行 78 被读成严格池 | `coverage_evidence_check` 只读 `due_97`；文案未标分母 | 优先 `due_strict_97` 并标普通到期仅对照；日报/页面明确「普通到期证据构成」 | `test_stage635.py::CoverageEvidenceWordingTest`；生产日报卡片与 Markdown |
| 390 宽候选分层需横移到表尾才能看到缺项/对比 | 分层表保持桌面 6 列宽度（容器 316px / 内容 462px） | ≤760px 卡片化布局；每行顶部基金+证据/对比/收藏，状态/缺项整行展示 | `capture_stage635.cjs` 15/15；390 截图与布局测量 |
| 备份长失败后立即重试 | 退避起点在尝试开始前，失败耗时超过 600s 后 `now - try_at > 600` | `backup_after_attempt` 从失败结束计时并写 `last_backup_try_at` 心跳；读取持久化值 | `test_stage635.py::BackupRetryTest`；调度器单测 |
| 分层证据入口首次实现作用域错误 | `evidenceLink` 引用了 `map` 回调外的 `r`，导致页面 `r is not defined` | 移入行回调内，重新构建并做只读金丝雀 + 生产验收 | `node --check`；金丝雀 15/15、生产 15/15 |

## 3. 生产变更与验收

1. **候选镜像**：`fundana:1.8.3`（GIT_SHA `7588c41`，image `sha256:f2232231…`）在只读挂载生产卷的隔离容器启动，`/api/v1/healthz` 返回 `code_version=1.8.3`、100 表；金丝雀 15/15 checks。
2. **部署**：更新 `.env` 的 `FUNDANA_IMAGE`/`FUNDANA_IMAGE_ID` 后 `docker compose up -d api scheduler`；无迁移、无生产数据写入；`fundana-api`/`fundana-scheduler` 均 healthy，healthz 1.8.3/100 表。
3. **生产验收**：`capture_stage635.cjs` → **15/15 checks**、6 张 1440/390 截图、0 pageerror；校验报价与详情/对比一致、010053 未知档原因、费用页口径与截止日、自选成本拆分、日报普通到期文案、桌面/移动端证据入口与定位。
4. **发布与调度状态**：Gen114 与 r3 保持不变；scheduler 心跳 `next_run=2026-12-21T07:30:00`、`last_generation=113`、`last_backup_exit=0`、`last_backup_try_at=null`；备份目录仍只有 `20261220T111203-periodic`。

## 4. 验收结果

- **API**：`/healthz` 1.8.3、100 表；`/publications/current` Gen114、八榜 stable 9/enhanced 2/core 2/core10 1/long 1/watch 88/locked 9/rookie 30；`/report/daily` r3 `formal_publication`；`/coverage/status` qualified、strict 98.4091%、ordinary 99.0746%、mix 8,351/0/0/78。
- **报价**：003167 基础收益 2.702958%（截至 2026-12-18、365 天、unit_nav_total_return、confirmed）；009615 3.257288%；022842 5.012285%；010803 3.232841%；010053 4.541242% 且 `purchase=null`、`purchase_tier_not_found`。
- **自选**：5 条均为当前真实费档；成本 0.31/0.44/0.48/1.03/0.53%，持续费与申购费拆分可见；无新增/删除自选。
- **页面**（`audit/ui/stage635/deployed/`，15/15）：
  - 费用页：基础区间回报、持有 30 天、截至 2026-12-18、单位净值环比 + 事件复权、已确认；
  - 自选：列头「较上一交易日」、成本拆分与缺档提示；CSV 字段同步；
  - 报告：普通到期证据构成（分母为普通到期，不等同严格到期）；
  - 桌面/移动持仓待核：证据入口可见，390 宽无横向滚动、操作区与状态区在视口内；点击证据后详情卡片定位成功。
- **测试**：本地全量 2,244 OK（skipped=13，298.400s）；最终镜像内全量 2,217 OK（skipped=13，291.956s）；`tests/test_stage635.py` 7 项；`tests.test_release_version` 通过。
- **恢复点验包**：`python -m fundana backup --verify backups\20261220T111203-periodic` → `ok=true`、`problems=[]`、`total_bytes=12,320,074,175`、Gen113、`quick_check=ok`；覆盖 7 个产物文件 sha256 与 SQLite 校验，未做隔离恢复启动。
- **CI/镜像**：部署提交 CI `50585789839` success；artifact `browser-artifacts` 661,333 字节 `sha256:c89af362…`；镜像 ID `sha256:f2232231…`、GIT_SHA `7588c41`。

## 5. 未完成 / 风险

- 2027 年官方节假日/交易日历尚未取得可核对全年公告；首个未登记日 2027-01-01，相关年份门禁按 `calendar_unknown_year` 阻断（不按工作日猜测）。需国务院/交易所正式公告后补表并回归。
- 连续 3 个应披露交易日自然调度验收仍为 0/3；下一次窗口 2026-12-21 07:30，需按自然日继续记录。
- 全量 `backup --verify` 已通过（`ok=true`、`problems=[]`、`quick_check=ok`）；隔离目录恢复启动仍为 P0 待办。本轮未做生产数据写入/迁移，沿用已验证的 PROTECTED 恢复点。
- 稳健 95 / 增强 16 只持仓待核；完整组合、发行人集中度、评级、精确久期、历史逐日限购仍不可从公开 API 获得；不猜测不放宽。
- 策略 IC 置信区间下界、DSR≥0.95、滚动样本外未完成，继续 `RESEARCH_ONLY`；Gen114 消融结论未变。
- 更早季度巡检、Q1/Q2 `raw_missing=10`、多契约清理仍遗留；`em_status_snapshot` 上限与供应商独立性边界未变。
