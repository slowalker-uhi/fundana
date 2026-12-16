# Stage 6.26 生产验收日志

时区：Asia/Shanghai（+08:00）。快照文件在 `audit/2026-12-api-audit/stage626/`（prod_before / prod_after 为原始 API 响应，不入 git；摘要 `facts.json`）。

## 1. 时间线

| 时间（+08:00） | 事件 | 证据 |
| --- | --- | --- |
| 09:10–09:15 | 开工基线（1.1.0，gen103，strict 96.7488% 差 22，daily 07:30 skip） | `prod_before/*.json`（healthz code_version 1.1.0、tables 98） |
| 10:30:16 | 提交 `d2a236d` feat(stage6.26)（14 files, +2559/-564） | git log |
| 10:34:33 | 提交 `4995f1d` chore(release): bump 1.1.1 + UI 副标题断言对齐 | git log |
| 10:36 左右 | CI `49702151095`（dispatch build_image=true，head d2a236d）failure：2 项测试失败（版本/副标题） | `gh run view`，历史失败保留 |
| 10:36:58 前后 | CI `49702751622`（head 4995f1d）五 job success；artifact sha256 `4912068f…` | 下载 `.tmp/ci-49702751622` |
| 11:12:26 | 部署前备份完成 `backups/20261216T104033`（valid=true，total_bytes 10,070,586,299，includes_raw=false，gen103，nav 2026-12-14，db sha256 `5a944df6…`） | manifest.json；容器 `fundana-backup-run-79fac818323e` 退出 0 |
| 11:13–11:14 | 部署首版 1.1.1（镜像 `sha256:90742500…`，head 4995f1d，`docker compose up -d --no-build api scheduler`） | docker inspect / healthz 1.1.1 |
| 11:14:09–11:16:40 | 手工生产 daily `20261216T111409-daily-0f8d91`（compose profile jobs）：`controlled_skip` coverage_below_publish_threshold；gap_recovery 入队 617、尝试 55、补上 2、仍未补 43、抓取失败 10；报告 #r2（context_id=None，暴露早退身份 bug） | `reports/daily/runs/20261216T111409-daily-0f8d91.json` |
| 11:16:40 | 发现 3 个问题：strict 覆盖率未在 UI 显示、早退 report `context_id=None`、报告缺严格到期需/差 | 日志 + prod_after 对照 |
| 11:21:39 | 提交 `5442ad0` fix(stage6.26)（strict 阻塞码 + due_strict_97 + context 回填） | git log |
| 11:22:41 | 提交 `0d34c61` docs(stage6.26)（日报 Markdown 报告标识/修订） | git log |
| 11:22:46–11:27:38 | CI `49709485906`（dispatch build_image=true，head 0d34c61）五 job success：backend 2178 tests OK skipped=1、browser 13/13、frontend-static OK、image OK、image-verify 2151 tests OK skipped=13；artifact 54,559,021 bytes sha256 `9b2212be…` | `repo/ci_49709485906.json` |
| 11:28:13–11:28:31 | 最终部署：`docker load` + tag `fundana:1.1.1`，`FUNDANA_IMAGE=fundana:1.1.1 FUNDANA_IMAGE_ID=sha256:86492670… docker compose up -d --no-build api scheduler`；容器 StartedAt 2026-12-16T03:28:31Z；api/scheduler healthy | docker inspect / ps |
| 11:28:53–11:31:20 | 手工生产 daily `20261216T112853-daily-9d97db`：`controlled_skip` coverage_below_publish_threshold；context `1bb83881…`；gap_recovery 入队 2、尝试 40、补上 0、仍未补 40、抓取失败 0；报告 #r3 | `reports/daily/runs/20261216T112853-daily-9d97db.json` |
| 11:31:20 | 重跑 `capture_after.py` → prod_after 全部更新；healthz 1.1.1 tables 98 | prod_after/*.json |
| 11:38:39Z（03:38:39Z） | 生产截图完成：17 图、32 checks 全 pass、0 pageerrors | `audit/ui/stage626/deployed/{screenshot_index,checks}.json` |
| 11:41:28 | 提交 `3318e65` docs(stage6.26): sync production facts for 1.1.1 deployment（AGENTS/README/CHANGELOG） | git log，push main |
| 03:41:38Z / 03:42:06Z | annotated tag `v1.1.1` → 0d34c61；GitHub prerelease id `484229812` 创建 | `repo/release_v1.1.1.json`，`repo/ls_remote_tags.txt` |

## 2. 运行与上下文（真实值）

| 项目 | 值 |
| --- | --- |
| 自然窗口（部署前，1.1.0 镜像） | 12-15 22:50 `20261215T225000-daily-698314`（skipped/controlled_skip，coverage_below_publish_threshold，blocked_by due_strict_obligation_below_97）；12-16 07:30 `20261216T073000-daily-015eb2`（同上） |
| 部署后手工 run 1 | `20261216T111409-daily-0f8d91`，status controlled_skip，reason coverage_below_publish_threshold，blocked_by `due_strict_obligation_below_97`，context `6583bd6213107f46698e77bf89f7b500`（context nav_as_of=null），report `#r2` revision 2（context_id 字段 None → 5442ad0 修复） |
| 部署后手工 run 2（最终） | `20261216T112853-daily-9d97db`，status controlled_skip，reason coverage_below_publish_threshold，blocked_by `due_strict_obligation_below_97`，context `1bb838814234742aad502741782b64af`（nav_as_of=null），report `#r3` revision 3（context_id 已写入） |
| 当前最新 NAV | 2026-12-15，7,833 只（`datasets.nav` as_of 12-15，status drift：库内 12-15 晚于冻结 12-14） |
| 当前指标 | fund_metric_daily as_of 2026-12-15，7,831 只（report facts current_metric_count 7831） |
| 正式发布 | gen103 `4558915fb1a141fba3e161ef68ddab5c`，nav/metric 2026-12-14，committed 2026-12-15T16:53:37+08:00，screen `20261215T165239-screen-6dc802`；未新增 publication |
| 候选覆盖（12-15） | strict 7732/7991 = 96.7589%（需 7752，差 20 只，pass=false）；普通到期 7732/7938 = 97.4049%（pass=true，unknown_or_unverified_due 206）；全量 7832/8746 = 89.5495%（pass=true）；status unqualified；blocked_by `due_strict_obligation_below_97`；note「覆盖证据未达门槛：due_strict_obligation_below_97」 |
| 正式冻结覆盖（gen103） | strict 7762/7987 = 97.1829%（pass=true，slack 14）；普通到期 7762/7925 = 97.9432%；全量 7832/8746 = 89.5495%；qualified true，frozen true |
| 人工暂停 hold | active=false，released_at 2026-12-15T16:46:44+08:00 |
| 最新报告 | `20261216T112853-daily-9d97db#r3`，schema daily-data-report-v2，revision 3，kind data_update，status_label「正式榜待更新（本轮未达发布门槛）」，business_date 2026-12-16，generated_at 2026-12-16T11:31:20+08:00，previous_report_id `20261216T111409-daily-0f8d91#r2` |
| 报告 MD | 含严格到期 7732/7991=96.7589%（需 7752，差 20 只）、普通到期 97.4049%、全量 89.5495%、报告标识 `#r3 · 修订 r3 · daily-data-report-v2`、上一份报告、缺口补采（新入队 2 · 尝试 40 · 补上 0 · 仍未补 40 · 抓取失败 0）、本轮筛选快照「本轮未运行筛选（早退或未达执行阶段，沿用正式榜单 generation 103）」 |

## 3. 部署前后对照

| 项目 | 部署前（09:10 快照，1.1.0） | 部署后（11:31+，1.1.1） |
| --- | --- | --- |
| healthz | code_version 1.1.0，98 表 | code_version 1.1.1，98 表 |
| coverage/status | 旧 schema：无 candidate/formal；nav_as_of 12-14，qualified true，run_id `20261215T165239-screen-6dc802`；due_97 7762/7925=97.9432 pass；full_88 7832/8746=89.5495 pass | 顶层 candidate（run `20261216T112853-daily-9d97db`，context `1bb83881…`，nav_as_of null，target 12-15，status unqualified，blocked_by [due_strict_obligation_below_97]，due_strict_97 96.7589 差 20）；formal 冻结 gen103 qualified strict 97.1829 pass |
| report/daily | schema v1，kind formal_publication，business_date 2026-12-15，无 status_label，facts 仅最新 NAV 12-14 7833 / 指标 12-15 7829 | schema v2，report_id `#r3`，kind data_update，status_label 正式榜待更新，business_date 2026-12-16，facts 含 run 身份、8 榜（无本轮 screen 时显示沿用 gen103）、候选覆盖、缺口补采、business_status blocked |
| compare 365 | 无 valid/verified/return_evidence，quality primary，events_seen 241，events_applied 0 | valid true、verified false、quality partial、return_evidence confirmed，events_seen 0、events_applied 0，窗口 2025-12-15→2026-12-15（365 天），n_obs 241 |
| funds 472007 | 无 formal_boards/formal_member/research_decision；decision L8H；pick None | formal_member false、formal_boards []、research_decision null、decision L8H、metric_as_of 12-15 |
| funds 008875 | —（新字段） | formal_member true、formal_boards [{bond_stable, 纯债稳健榜, rank 1, score 75.3387}]、decision L9 |
| drawdown 472007 | unit_nav 路径，无 valid 字段 | valid true、verified false、quality partial、max_dd_pct -0.818、max_dd_date 2024-10-08、peak 2024-09-25、span_days 1096、n_total 726、n_points 259 |
| watchlist | 5 条（472007 / 004401 / 485119 / 000003 备注 转债观察 / 000032） | 5 条，内容一致，未改动 |

## 4. 浏览器与下载验收

- 生产浏览器（PC 1440×900 / 1280×900，移动 390×844 / 360×800，UTC 时间）17 张截图，32 checks 全部 pass，0 page errors；`screenshot_index.json` 记录每张 route/time/viewport/zoom/bytes/sha256/scenario；captured_at `2026-12-16T03:38:39.376Z`；version 1.1.1，git_sha `0d34c61…`，image_id `sha256:86492670…`。
- 检查清单（全部 pass）：`overview_status_bar`、`overview_strict_coverage`、`overview_overflow_1440`、`overview_overflow_1280`、`rankings_meta`、`rankings_csv`、`rankings_overflow_1440`、`compare_1y_core`、`compare_1y_values`、`compare_1y_no_invalid`、`compare_overflow_1440`、`compare_3y_values`、`compare_3m_values`、`compare_add_third`、`compare_remove_third`、`detail_472007_formal_scope`、`detail_472007_drawdown_contract`、`detail_overflow_1440`、`detail_008875_formal`、`detail_008875_drawdown_contract`、`watchlist_5_unchanged`、`watchlist_note_000003`、`watchlist_csv`、`watchlist_overflow_1440`、`report_v2_status`、`report_v2_coverage`、`report_md_v2`、`report_overflow_1440`、`mobile_overview_overflow_390`、`mobile_rankings_overflow_390`、`mobile_compare_overflow_390`、`mobile_rankings_overflow_360`。
- 真实下载（解析通过）：`bond_rankings_core_bond_stable_20261216.csv`（榜单核心列，含 正式榜版本(Gen)、近1年累计(%) 等）、`watchlist_all_20261216.csv`（5 行 15 列，含指标截止日）、`fundana_daily_2026-12-16.md`（daily-data-report-v2、严格到期、2026-12-16）。
- 隔离 fixture 浏览器（CI browser job，真实 API + 真实 DB，非生产）：13/13 PASS，含 `compare-core-and-dates`（核心 6 行 / 3月→1年 / "请求 365 天" / 日期轴 2026-10-19,2026-11-14,2026-12-11）、`watchlist-journey`（添加 2 → 改备注 → 搜索 → CSV → 组改名 → 分组筛选 → 删组保留 → 对比 → 返回 → 移除）、`mobile-core-first-screen`（scrollWidth=390）、`no-page-errors`（0）。

## 5. 备份与恢复

- 部署前备份 `backups/20261216T104033`：valid=true，created 2026-12-16T11:12:26+08:00，total_bytes 10,070,586,299，includes_raw=false，gen103，nav 2026-12-14，schema 0081；db sha256 `5a944df6abfea4fcdc15619fecb3aed35825d4a5b1339cc4abf0754c0f8caea2`。
- 隔离恢复演练：源 `backups/20261216T073359-daily`（valid=true，includes_raw=true，total_bytes 10,247,167,021，db gen103 nav 12-14）；`python -m fundana backup --restore` 到独立目录 `.tmp/restore626/target`：`ok=true`，`problems=[]`，`restore_s=267.6`（db_copy 45.6 / reports 31.1 / state 1.1 / raw 14.9），`recovery_point {generation:103, nav_as_of:2026-12-15, schema_version:0081_publish_hold.sql, reports_generation:103, reports_consistent:true}`，report_files 10207，raw_files 5711，raw_bytes 175,847,996，`startable=true`。RTO 267.6s，RPO≈0（含 12-15 观测）。未写生产库。

## 6. 保护、未完成与历史失败

- 保护：未 force、未改阈值、未删异常记录、未人工造发布；gen103 不可变；真实 5 条自选未改动（只读 + 隔离 fixture 写测试）。
- 历史失败保留：CI `49702151095`（d2a236d）failure（版本/副标题 2 项）；r2 报告 `context_id=None`（已由 5442ad0 修复）；多个 push 触发 run 因新 push cancelled。
- PENDING：12-15 strict 差 20 只（需 7752）；剩余 206 unknown/unverified due 的补齐；自然 3/3 与 policy 5 日窗口；`verified=true` 的事件确认证据。
- 未执行：stable/latest 发布（D162 条件未达：需 3 个合格交易日 + ≥1 次自然合格冻结发布）；新策略研究（本轮无）。
