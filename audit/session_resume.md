# Fundana 当前 Session 断点（新会话先读本文件）

- 更新时间：2026-12-15 16:25 +08:00
- 阶段：**Stage 6.24（进行中，未完成）**；上两轮 Stage 6.22 / 6.23 已交付（见 git 与 `audit/deliverables/stage623/`）
- 仓库与提交：`C:\Users\nick\Documents\fund\fund`，`main@77aa4d1`（已推送）
  - `2ed18f0` UI 核心默认列（近3月入列，Sharpe/规模移出默认；自选列精简）
  - `77aa4d1` 修 `tests/test_stage619.FrontendContractTest` 旧契约（原断言 sharpe 在核心列）
  - 之前：`4567d8c`(1.0.36 forward 修复)、`ded44d3`(stage623 交付)、`e465c9a`(1.0.35 UI hold 状态)
- CI：run **49496088359**（head 77aa4d1，build_image=true）已派发，**开工先查其结论**；
  上一次 49491252695 因 test_stage619 失败（已修）。
- 生产（本文件写下时）：
  - `fundana:1.0.36`（image `effb1f93ea913e1df763c121f77b25cc6e19c25d1623481e8fb602ddb5002b1a`，GIT_SHA 4567d8c），api/scheduler healthy
  - schema 0081（81 迁移 / 98 表）；**publish hold active**（2026-12-15T11:51:12+08:00，actor stage6.22-lead，blocked_attempts=1）
  - publication 仍 gen102 `414f6da3…`，nav/metric **2026-12-11**（101 行）；scheduler 07:30/22:50；22:50 窗口尚未到（12-15）
- 关键真实数据（12-14）：
  - NAV 12-14 = **7,794 只**（DB），12-11 = 8,353；日表 `.2` max_as_of 仍 12-11
  - context `ff4d95f1dd69d4bcaa13f00e14da5d89`（15:25 手工 daily）：**strict 7723/7987 = 96.6946%**（needed 7748，**差 25**），full_88 7793/8746 = 89.1036% 通过
  - `universe_scope_v2`：`included/disclosure_expected=yes/active` 且 `nav_on_date=0` = **633 只**
  - due-uncovered **202**：daily 119 / unknown_schedule 68 / irregular 10 / weekly 5；strict 分母含 **62 unknown_lifecycle**；grace 187 不进分母
  - 12-14 **没有** `nav_gap_queue` 行（早退在 gap_discover 之前）；nav_gap_queue 现有 5,895 行多为历史
- 已做但未上线：`2ed18f0` 的 UI 核心列改动（未部署，用户不可见）
- 未做（Stage 6.24 任务书）：DATA-FRESH-01 缺口清单 + 有界补采/复评；DATA-METRIC-01 指标独立刷新（12-14 → 12.2）；
  DAILY-REPORT-01 每日业务报告；HOLD-RELEASE-01（全门通过后带证据 release + 无 force 发布）；
  一次匹配隔离 restore；顶部日期口径/详情 hero/B 待核入口/C 共享对比；`ui_screenshots_stage624_deployed.zip`；
  1.0.36 tag/prerelease；删除旧 `audit/deliverables/stage623/`（保留 stage624 为唯一当前交付）。
- 下一步（按序）：
  1. 查 CI 49496088359 → 成功则下载 fundana-image、sha256 校验、load、tag `fundana:1.0.37`（或 1.0.36 新构建；版本号需同步 config/app.yaml、__init__.py、Dockerfile、README badge）→ 部署 api/scheduler → 截图确认主榜核心列（近3月、无 Sharpe/规模）。
  2. 建 12-14 缺口清单（`fcode×target_nav_date`，202 due-uncovered + 62 unknown_lifecycle），首批 ≤40 补采并复评；62 unknown 用真实生命周期证据核实；不得改分母/门槛。
  3. DATA-METRIC-01：先 472007、013492、自选 5 只；再批量 12.2 指标（`as_of=2026-12-14`），不改旧 publication 12.1。
  4. DAILY-REPORT-01 每日报告；全门满足后 `publish-hold release --evidence ...` + 立即 `publish`（无 force）；否则如实 BLOCKED 保留 hold。
  5. 交付 `audit/deliverables/stage624/` 五报告 + `ui_screenshots_stage624_deployed.zip` + README（真实 bytes/sha256）；旧目录按约定本地清除。
- 工具/环境注意：
  - **`compress` 工具在本会话持续返回 404**（`bili proxy tool compress failed (404): unknown plugin conversation`）→ 上下文涨到 ~470K，新会话请重新开；各轮状态都写在本文件与 git。
  - PowerShell 里 `python -c "..."` 带引号/中文易碎：**改动文件用 write 工具或 python 脚本文件**；提交信息写 `.tmp/msg.txt` 再 `git commit -F`；`>` 重定向会让日志变 UTF-16LE。
  - `edit` 工具会写 CRLF，提交前用 python 归一 LF（.gitattributes 要求 .py/.md/.json eol=lf）。
  - 备份命令必须挂 `-v fundana-var:/app/var -v fundana-reports:/app/reports:ro -v backups:/backup`（否则 reports_empty → FAILED）；
    只读挂 var 时恢复点登记会失败，需在 api 容器内 `backup.verify` + `guards.record(kind="protected")`。
  - 新交付约定：`audit/deliverables/stageNNN/`（5 报告 + ZIP + README），旧轮本地清除（git 保留）；截图 ZIP 被 .gitignore 忽略。
- 关键文件：`AGENTS.md`（§7 目录约定、§8 生产事实）、`audit/reports` 已不存在；
  证据脚本在 `.tmp/`（`due_gap_624.py`、`collect_facts_623.py`、`capture_stage623.py`、`manual_daily_636.log`）；
  代码关键：`fundana/coverage_policy.py` `decide()`/`summarize()`、`fundana/coverage_evidence.py` `build()`、
  `fundana/daily.py` `_early_exit_tasks()`/`_post_publish_independent()`、`fundana/holdings_evidence.py` `evaluate_constraints()`、
  `fundana/forward.py` `_f()`、`fundana/publish/hold.py`、`web/app.js` `RANK_CORE_KEYS`/`getHold()`。
- 自然窗口：0/3（1.0.36；hold 未解除无新发布）。12-14 22:50、12-15 07:30 为历史漏跑；11:51 为 catch-up。
