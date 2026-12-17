# Stage 6.32 生产验收日志

时间：Asia/Shanghai；基线 `fundana:1.6.0`（`96e566a`，Gen106）→ `fundana:1.7.0`（`39c08e0`，Gen109）。

| 时间 | 事件 | 证据 |
|---|---|---|
| 10:00:23–10:35:30 | 建立并验证 `pre-1.7.0` 恢复点（`backup --out /backup --label pre-1.7.0 --include-raw`，耗时 2,107s） | `backups/20261217T100023-pre-1.7.0`：valid=true、PROTECTED、含 raw；11,052,337,666 字节；7 件制品 sha256；recovery_point `674c63c917e3575082b4105d1c13dd82`；备份期间无 publication（Gen106） |
| 10:36–10:37 | 更新 `.env` 到 `fundana:1.7.0` 并启动 api/scheduler | API 因待应用 `0082_report_evidence.sql` 拒绝启动（符合维护流程），未绕过 |
| 10:37 | `migrate --apply` 应用 `0082_report_evidence.sql`（risk=low），重启 api/scheduler | applied `0082_report_evidence.sql`；容器 healthy；healthz `status=ok, tables=100, code_version=1.7.0` |
| 10:38:25–10:38:34 | 全量 `holdings-repair --from-raw --periods 2026Q3` | run `20261217T103825-holdings-repair-6de646`：7,897 键、mismatched=3135、src_replaced=3135、canonical_replaced=3135、ledger_written=3135、unresolved=0、raw_missing=20、sha_errors=0、errors=0；样本 000014 45 行→30 行 |
| 10:38 | `fuse --business-date 2026-12-17` | 完成融合；010803 2026Q3 5 行/45.41% |
| 10:39:15 | `report-evidence --board bond_enhanced --periods 2026Q3` | run `abc738`：15 只、ok=15、complete=9、incomplete=6；010803 因正文抓取失败暂未完整 |
| 10:41–10:47 | 010803 正文抓取重试 | 多次 `RemoteDisconnected`；确认需浏览器 UA + Referer/Origin/Accept + 0.5 qps |
| 10:42:04 / 10:42:07 | `nav-evidence-repair --date 2026-12-16` dry-run / 实跑 | run `ec8571` / `ad3107`；逐条核对 raw 后补 `provider_dated` |
| 10:46:05–10:47:25 | 受控重筛 `rescreen.py` + `publish` | rescreen `4eb06b`、screen `20261217T104608-screen-f1784e` → Gen107 `f1634d99…`（增强 1、正式 12），已被替换 |
| 10:48 | 修复报告抓取 UA 并重建镜像 `118f3b…`（提交 `bc7abfe`） | `report-evidence --codes 010803` 成功：complete=1，债券合计 94.07、政策性金融债 62.60、可转债 0.0、非利率上界 10.02 |
| 10:49:29 / 10:49:40 | 010803 与 5 只不完整候选复跑 | run `72c44c`：010803 complete=1；run `cc11b1`：5 只 ok=5、complete=0、incomplete=5（显式保留不完整） |
| 10:50:51–10:52:13 | 第二次受控重筛 + `publish` | rescreen `131793`、screen `20261217T105054-screen-c5215e` → Gen108 `673f749f…`（增强 2、正式 13），已被替换 |
| 10:56:35–10:56:44 | `holdings-repair --from-raw --periods 2026Q3 --dry-run` 幂等复核 | run `20261217T105635-holdings-repair-9da149`：mismatched=0、unresolved=0、raw_missing=20、sha_errors=0 |
| 10:56–11:09 | 修复 `due_evidence_mix` 透传与日报卡片显示，重建镜像 `f24fb5aa…`（`4d0b5c8`）并部署 | 单测 24 项通过；`decide`/`_evidence_state`/`latest_status`/`_coverage` 全链路透传 |
| 11:00:02–11:06:43 | `daily --force` 完整日常流程（collect→fuse→metrics→screen→publish→report） | daily `20261217T110002-daily-652e87` success；screen `20261217T110543-screen-d5bbc0`（formal=16、published=13、boards stable 11/enhanced 2）；发布 **Gen109** `0f64cdef…`（formula 12.6、nav/metric 2026-12-16、独立配额 cap 50）；跟踪：进入 1、保持 4、返回 8、退出 0、替换 Gen108 |
| 11:07:06 | 生成日报 `#r8` | `20261217T110002-daily-652e87#r8`，`formal_publication`；覆盖证据构成 7,785/0/10/144；指标 8,478/8,000/7,381/6,960/421 |
| 11:10–11:12 | 日报卡片增加证据构成显示，重建镜像 `c1911a1a…`（提交 `39c08e0`）并部署 | api/scheduler healthy；healthz 1.7.0；CI `49965092592` success |
| 11:13 | 本地全量测试 | `python -m unittest discover -s tests -t .` → 2,215 tests OK（skipped=13，307.209s） |
| 11:14 | 生产验收 capture | `audit/ui/stage632/deployed/`：17/17 checks、8 张截图（1440×900 / 390×844）、0 pageerror；010803 详情含「持仓风险证据」；日报卡片显示「证据构成：已验证 7,785 · 历史兼容 0 · 未证 10 · 缺行 144」 |
| 11:15 | 提交文档/验收证据（`b507180`）、打 tag `v1.7.0`（peeled `39c08e0`）、发布 Release | `git ls-remote`：main `b507180`、tag object `626792f9…`、peeled `39c08e0`；Release `v1.7.0` prerelease 已发布 |
| 11:15+ | 生成 Stage 6.32 交付物与 ZIP | `audit/deliverables/stage632/`（见 README 文件表） |

## 用户可见变化

- 稳健榜：正式 11；研究候选 114（含正式与合格/待核等候选的研究视图）；持仓待核 103；持仓超限 2；接近门槛 593；分层搜索/风格/去重/排序/分页可用。
- 增强榜：正式 **2**（010803、003167）；持仓待核 13；接近门槛 65；空榜解释改为真实漏斗；详情显示定期报告分类证据。
- 日报：显示到期证据构成（已证/历史兼容/未证/缺行）与 Markdown 原文下载。
- 数据：2026-12-16 净值日期证据 NULL=0；2026Q3 持仓与 raw 一致（mismatched=0）。

## 未在验收中执行

- 未用 `publish --force` 或任何绕过门禁的方式发布；Gen109 由 11:00 daily 正常门禁产出。
- 未对 13 只增强待核/103 只稳健待核放宽阈值；未把 RESEARCH_ONLY 消融结果写入正式规则。
- 未修改历史 publication / screen_decision；Gen106/107/108 均保留为不可变历史。
