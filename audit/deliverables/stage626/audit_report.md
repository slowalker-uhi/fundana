# Stage 6.26 审计报告 — 自动日更恢复、可信经济路径与自选工作台

- 轮次：Stage 6.26（AUTO-GAP-01 / ECON-PATH-01 / WATCHLIST-01 / STATUS-REPORT-01）
- 仓库：https://github.com/slowalker-uhi/fundana.git，main
- 评审基线：`18f2a68`（v1.1.0）→ 部署提交 `0d34c61`（v1.1.1，annotated tag v1.1.1，prerelease id 484229812）；文档同步 `3318e65`
- 生产：`fundana:1.1.1`（image `sha256:864926703a0f0201ab7837da32adf2c7869278c6a21e80de9edf345e54adbde8`，linux/amd64，CI run 49709485906，2026-12-16 11:28:31 +08:00 最终容器启动）；api/scheduler healthy；healthz `code_version 1.1.1`、98 表、schema 0081
- 证据目录：`audit/2026-12-api-audit/stage626/`（prod_before / prod_after / repo / facts.json）

## 1. 本轮真实用户变化（部署前后）

| 页面 / 操作 | 部署前（1.1.0，09:10 快照） | 部署后（1.1.1，11:31 之后） |
| --- | --- | --- |
| 概览状态栏 | 仅按 hold 显示"更新状态：正常"；`coverage/status` 为旧 schema，取最新 screen_run（`20261215T165239-screen-6dc802`），合格/不合格无候选口径 | 显示「当前候选覆盖 89.55%（严格到期 96.76%（7,732/7,991，差 20 只），目标日 2026-12-15，unqualified）」「候选覆盖证据 不合格」「更新状态 正式榜待更新（当前候选覆盖未达门槛）」「严格到期覆盖率未达 97%」「覆盖证据未达门槛：due_strict_obligation_below_97」；并单列「正式发布冻结证据（仅代表发布当时）：合格 · 净值日 2026-12-14 · generation 103」 |
| 日期口径 | 概览把 12-14 NAV 7833 当"最新"；指标日 12-15 混在一起 | 最新可靠净值日 2026-12-15（7,833 只）、当前指标日 2026-12-15（7,831 只）、上次正式榜单日 2026-12-14、榜单指标日 2026-12-14 分别显示；接口告警保留「净值：库内 2026-12-15 与冻结 2026-12-14 不一致」 |
| 每日报告卡 + MD 下载 | `daily-data-report-v1`：固定"formal_publication"、business_date 2026-12-15，仍写 12-14 NAV 7833、指标 12-15 7829、Gen103、正常 | `daily-data-report-v2`：report_id `20261216T112853-daily-9d97db#r3`（修订 r3，data_update），business_date 2026-12-16，status_label「正式榜待更新（本轮未达发布门槛）」；MD 含严格到期 7732/7991=96.7589%（需 7752，差 20 只）、普通到期 97.4049%、全量 89.5495%、运行身份（daily / screen=无 / context `1bb83881…`）、上一份报告 `#r2`、缺口补采（入队 2 · 尝试 40 · 补上 0 · 仍未补 40 · 抓取失败 0）、报告标识 `#r3 · 修订 r3 · daily-data-report-v2` |
| 对比页 | 默认 economic 数字，但 22 行大表折叠在年度收益后、无名称添加、周期按钮无选中态、x 轴按点序号、无 hover、无过期响应保护 | 进入即见核心 6 行（同窗累计收益 / 同窗年化 / 同窗最大回撤同一路径 / 实际数据日期 / 跨度 / 数据质量与依据 / 持有 1 年成本·费率·近一年波动）；真实 UTC 日期轴（1 年图 2025-12-15 / 2026-06-15 / 2026-12-15，缺口断线、悬停提示）；3 月 / 1 年 / 3 年按钮带 `aria-pressed` 并写 URL；支持按名称或代码添加第 2/3 只（008875 名称搜索）、重复/第 4 只提示、移除；专业 18 行表与年度收益折叠；旧 tr/acc/unit 三口径仅在专业区按需加载；快速切换丢弃过期响应 |
| 对比数值（真实生产） | 365 天 472007 +3.2000% / 013492 +2.2036%，回撤 -0.1499% / -0.06%，quality primary，无 valid/verified | 365 天 +3.2000% / +2.2036%（回撤 -0.1499% / -0.06%）、90 天 +1.5320% / +0.5313%、1095 天 +10.2436% / +7.5931%（实际 1096 天，span_days=1096），全部 `valid=true`、`verified=false`、`quality=partial`、`return_evidence=confirmed`；`events_seen=events_applied`（旧口径把 return_dates 当事件数） |
| 详情页榜位 | 无 `formal_boards` / `research_decision`；`pick` 在无发布时回退最新 research run | 只认当前 committed publication：472007 显示「尚未正式发布 / 未入选正式榜」（研究筛选 L8H 不计入正式榜）；008875 显示「纯债稳健榜 #1」（formal_boards，rank 1，score 75.3387）；`pick_history` 只取已 committed 历史正式榜 |
| 详情页回撤 | `unit_nav` 直接算峰值回撤；点序号 x 轴 | 与指标同一经济收益路径：472007 `valid=true`、`verified=false`、`quality=partial`，最大回撤 -0.818%（2024-10-08，峰值 2024-09-25），跨度 1096 天，726 观测；008875 最大回撤 -0.569%（2025-03-11，峰值 2025-01-06）；013835/002924/007616 有 `unconfirmed_steps` / `growth_reconstructed` 等未证原因时不出数 |
| 自选页 | 无搜索框、分组不能改名/删除、编辑失败丢输入、无 q 过滤导出 | 搜索框实时过滤（meta「显示 N 只 · 当前分组共 M 只…」）；备注/分组行内编辑（000003 备注「转债观察」可见，失败保留输入可重试）；分组按钮 ✎ 整组改名 / × 删除（基金保留为未分组）；导出 CSV 跟随搜索过滤；勾选 → 去对比 → 返回保留分组/筛选；生产真实 5 条（472007 / 004401 / 485119 / 000003 / 000032）只读核验未变 |

部署前后快照：`audit/2026-12-api-audit/stage626/prod_before/` 与 `prod_after/`（原始 API 响应不入 git；摘要见 `facts.json`）。
生产浏览器验收：17 张截图、32 项检查全部通过、0 页面错误（`audit/ui/stage626/deployed/`，已打包 `ui_screenshots_stage626_deployed.zip`）。

## 2. 自然发布与缺口（AUTO-GAP-01）

**旧根因**：`daily.py` 的缺口发现位于发布门禁之后，且覆盖不足早退路径在 `as_of` 为空时整段跳过；`plan_gaps/consume_gaps` 没有按日期与次数过滤，无法保证目标日有界重试。结果：真实目标日缺口不会被自动发现/补采，门禁永远用旧覆盖，只能人工找 22 只。

**修复**：
- `ops_health.plan_gaps / consume_gaps` 新增 `gap_date / exclude_gap_date / attempts_below / include_never / shares` 过滤；`mark_gap` 持久化 attempts、next_attempt_at（60 分钟起指数退避，封顶 24 小时）、gave_up_at（≥5 次放弃）。
- `daily.py` 新增 `_gap_recovery_round`，在 `runcontext.build` 之后、`publish_gate` 之前、早退分支之前执行：① `discover_gaps`（目标日 missing_on_as_of、历史缺口、never_nav，队列上限 500）② `refresh_gap_states` ③ 目标日有界补采（`shares={"missing_on_as_of":1.0}`、`include_never=False`、`gap_date=target_date`、`attempts_below=gap_target_max_attempts=2`、每批 ≤40）④ 剩余预算补其它缺口（`exclude_gap_date=target_date`，单轮总尝试 ≤100）⑤ 若本轮 resolved>0，`runcontext.build(refresh=True)` 重建候选上下文并更新 as_of 再评估门禁。配置：`gap_recovery_batch=40`、`gap_recovery_round_cap=100`、`gap_target_max_attempts=2`、`gap_max_attempts=5`、`gap_queue_max=500`、`gap_lookback_days=5`。`nav_gap_discover` 阶段改为幂等 discover 仅补齐。
- 隔离验证：`tests/test_stage626.py::GapPlanFilterTest`（gap_date / exclude_gap_date / attempts_below / 无过滤），CI backend 2178 tests OK。

**生产真实运行（trigger：`docker compose --profile jobs run --rm daily`）**：

| 时间（+08:00） | run_id | context_id | 缺口补采 | 门禁结果 |
| --- | --- | --- | --- | --- |
| 11:14:09–11:16:40 | `20261216T111409-daily-0f8d91` | `6583bd6213107f46698e77bf89f7b500` | discover 入队 617（missing_on_as_of 500 / historical_gap 1529 / never_nav 105 候选，skipped_over_limit）；refresh 6948（not_expected 3748 / not_due 2279 / due 921）；attempted 55（目标日 40 + 其他 15）→ resolved 2、still_missing 43、fetch_failed 10 | `controlled_skip`（coverage_below_publish_threshold，blocked_by `due_strict_obligation_below_97`）；未发布 |
| 11:28:53–11:31:20 | `20261216T112853-daily-9d97db` | `1bb838814234742aad502741782b64af` | 入队 2；attempted 40 → resolved 0、still_missing 40、fetch_failed 0；by_state not_expected 3748 / not_due 2280 / due 920 | 同上 `controlled_skip`；未发布 |

**真实剩余缺口**：12-15 当前候选 strict 7732/7991 = 96.7589%（需 7752，差 20 只），普通到期 97.4049% 与全量 89.5495% 已过，但 strict 未过 → 按规则阻断，**未 force、未伪造值**；gen103（nav/metric 2026-12-14）不可变保留。自然 3/3 与 policy 5 日窗口仍 PENDING。结论：自动缺口发现/补采/复评已真实接线运行；真实外部数据仍不足时明确 BLOCKED 而非 PASS。

## 3. 源码发现与修复（ECON-PATH-01 / STATUS-REPORT-01 / WATCHLIST-01）

### 3.1 对比 / 回撤同一有效性合同（ECON-PATH-01）
- `fundana/api/insights.py` 重写：`_economic_series` 与 `engine.compute_fund` 同样走 `build_window → resolve_returns`，事件加载失败记 `events_error`；`_econ_payload` 以 `fatal_reasons`（empty_window / insufficient_points / coverage_gap / gap_exceeded / no_observations）、`unconfirmed_steps`、`events_error` 判 `valid`，无效即 `points=[]` 且不出任何数字；`span_days` 统一用 `return_span_days or span_days`（与 engine 一致，旧代码用 `win.span_days`）；`events_seen = events_applied`（不再把 `len(win.return_dates)` 当事件数）；抽稀保留首尾与高低点。
- `drawdown_series` 改用同一财富路径（base 100，事件复权收益复合），返回 `valid/verified/quality/reasons/basis_key/span_days` 与真实日期点；`compare` 只用有效基金的 `base_date/anchor_date` 求共同窗；正式成员只取 committed publication 的 `screen_pick`（多榜按 ALL_BOARDS 排序），无发布不冒充正式，`research_decision` 单列；`_fund` 详情同样门控，`pick_history` 仅取已 committed 历史。
- `server.py` `_drawdown` 传入 `cfg/contract`；`_compare` 返回 `formal_boards / formal / pick / economic.valid…`。

### 3.2 状态与每日报告（STATUS-REPORT-01）
- `coverage_evidence.latest_status` 重写为双视图：顶层 = 最新 daily run 的候选上下文（`scope=candidate`，`run_id/context_id/business_date`，`nav_as_of` 仅合格时非空，未通过时 `blocked_by` 保留具体证据码如 `due_strict_obligation_below_97`，并带 `due_strict_97`）；`formal` = 最近 committed publication 冻结快照（`frozen=true`，发布当时资格，不代表当前候选）。无候选上下文时给出明确 note。
- `daily_report.py` 全量重写为 `daily-data-report-v2`：`report_id = <run_key>#r<revision>`；`facts` 记录 run 身份（daily_run_id / screen_run_id / context_id）、8 榜完整计数、候选覆盖（strict/due/full）、缺口补采、hold、business_status 8 态；跨日与同日 previous report 对比（真实两版 committed publication 才比较榜单进出）；`runs/<run_key>.{json,md}` 不可变；`daily_update_<date>` 与 `latest` 单调守卫（旧 run 晚到不覆盖新）；写入用 RLock + `lock.Lease("daily_report", ttl=120)` 原子替换；日报生成移入 daily lease 内；`_strict_gap_text` 动态计算「需 7752，差 20 只」；早退路径回填 `context_id`（修复 r2 context_id=None）。
- `web/app.js`：`updateStatusInfo`（hold / 候选合格 / 候选不合格 / 证据过期 / 未就绪 五态）、`statusBarHtml` 区分候选与正式冻结、`overviewHeroSide`、榜单 meta「更新状态」、报告卡 v2、`coverageStrictText` 动态差额；`markHeldStatus` 同时替换「候选状态：合格」。
- `fundana/daily.py` run()：早退/正常路径统一身份归一（daily_run_id 恒为真实 daily run，screen_run_id 无则 null），报告在 lease 内生成。

### 3.3 自选（WATCHLIST-01）
- 后端：`watchlist.rename_group / delete_group`；`PATCH /api/v1/watchlist/groups/<name>`（改名/移未分组/合并，404 无移动）、`DELETE /api/v1/watchlist/groups/<name>`（基金保留）；`GET /api/v1/watchlist?q=` 过滤（页面与 CSV 共用）；group 三态（全部 / 未分组 / 具名）。
- 前端：行内编辑（`watchFieldHtml`、`startWatchEdit/saveWatchEdit/saveWatchField` 失败保留输入与错误可重试）、搜索框（`#watch-q` 跟随 `watchQuery`）、分组 pill ✎/×、`renderCompareBar`、`loadWatchlist` 缓存 + `paintWatchlist`、`exportWatchlistCsv` 带 q、`removeWatch` 同步 compareCodes。

### 3.4 过程记录（真实失败保留）
- CI `49702151095`（head d2a236d）失败 2 项：`test_release_version`（CHANGELOG 1.1.1 vs `__version__` 1.1.0）、`test_stage614_ui_p1.test_run_metadata_demoted`（旧副标题断言）→ 提交 `4995f1d` 修复（版本 1.1.1 + 断言更新），CI `49702751622` 五 job 成功。
- 首次部署 `4995f1d` 后发现：strict 覆盖率未显示（页面显示普通到期 97.40%）、早退 run 报告 `context_id=None`、报告缺严格到期需/差 → 提交 `5442ad0`、`0d34c61`，CI `49709485906` 五 job 成功（backend 2178 tests OK skipped=1、browser 13/13、image-verify 2151 tests OK skipped=13），最终部署 `0d34c61`。
- push 触发的重复 CI run 被新 push 取消（49709484582 / 49709342421 等 cancelled，属正常并发策略）。

## 4. 科学结果与限制

- 对比真实值（共同窗，`valid=true`、`verified=false`、`quality=partial`）：90 天 472007 +1.5320% / 013492 +0.5313%；365 天 +3.2000% / +2.2036%，最大回撤 -0.1499% / -0.06%；1095 天（实际 1096 天）+10.2436% / +7.5931%，回撤 -0.818% / -0.2098%。与上轮报告的 1y/3y 值一致。
- `verified=false` 的原因：事件确认证据未全量（`events_seen=0`，`daily_growth_pct` 主口径可用但事件确认未完成）；`return_evidence=confirmed` 与 `verified` 区分呈现，不把 primary 口径等同"已验证"。
- 472007 非正式榜成员（研究筛选 L8H，不计入正式榜）；004401 1y -13.20193306%、MDD 16.70469384% 未变；000032 不可申购未变。
- 013835 / 002924 / 007616 仍有 `unconfirmed_steps`、`growth_reconstructed` 等未证原因（详情 `undefined_reasons`），不输出假完整数字。
- 策略有效性：IC/DSR 仍未达验收，本轮未做新策略研究，不宣称已证实能稳定筛出优质基金。

## 5. 交付与未完成

- 8 份交付物见 `README.md`；截图 ZIP 与源码 ZIP 被 `.gitignore` 忽略，不能称可从 git 恢复。
- PENDING：strict 差 20 只（余 206 unknown/unverified due）；自然 3/3 与 policy 5 日；`verified=true` 的事件确认；隔离恢复演练已完成（本轮通过），后续自然窗口继续观察。
