# Fundana 当前 Session 断点（新会话先读本文件）

- 更新时间：2026-12-15 17:50 +08:00
- 阶段：**Stage 6.24 已交付（A+B；C/自然验收/隔离恢复仍 PENDING）**；交付 `audit/deliverables/stage624/`。
- 仓库与提交：`C:\Users\nick\Documents\fund\fund`，`main@95ed946`（已推送）
  - `95ed946` 更新 stage618 移动契约测试；`3038c1d` 移动卡片近3月（1.0.40）；`8620cf6` 待核对比条（1.0.39）；
    `283f973` 主榜日期口径/详情 hero/九周期表（1.0.38）；`43ad95f` 每日业务报告；`b27a9fe` 指标解耦/日期/待核（1.0.37）。
- tag/release：annotated tag `v1.0.40` -> `95ed946`，GitHub prerelease 已创建。
- CI：**49508879182**（head 95ed946）五 job 全部成功；制品 `fundana-image.tar.gz` 54,958,299 bytes，sha256
  `47b133486da323b8a53ff8980c8c725ede58aafb7caf8d7893f49b604efa26f4`；image `sha256:888683cb0ba7848eed39a0c7152f7afcce0142b69ce99dc13f37b04e4094b28b`。
  之前：49503594804(283f973)、49505260569(8620cf6) 均五 job 成功；49508317728(95ed946 push) 三 job 成功。
- 生产（本文件写下时）：
  - `fundana:1.0.40`（= 同一 CI image），api/scheduler healthy，端口 8091；schema 0081（81 迁移/98 表）。
  - **hold inactive**：2026-12-15 16:46:44 由 stage6.24-lead 解除（event_id=3，run 20261215T163131-screen-ad4ba6，
    coverage evidence d3b1e167cdf0，recovery point 15d281a4a892b107e80c15bee13b9b0b）。
  - 正式 **gen103** `4558915fb1a141fba3e161ef68ddab5c`，nav/metric **2026-12-14**，formula `fundana-risk-2026.12.2`，
    screen `screen-bond-v12.1-2026.12.15`；正式 9（稳健 9、核心 3、核心10 1、长期 1、观察 102、持有期受限 14、新锐 30、增强 0）；
    tracker entered2/held2/returned5/exited46；旧 gen102 保留。
  - 最新 NAV 12-14 **7,833** 只（12-11 8,353）；指标日表 12-14 **8,426** 只 / 58,982 行；strict **7762/7925=97.9432%**，
    full **7832/8746=89.5495%**，date 0%，gate blocks=[]，7 warning（enhanced_empty/validation_cross_source/
    valuation_unavailable/stale_publication/board_drift/dynamic_boundary/dsr_skill）。
  - 12-14 缺口清单：`audit/2026-12-api-audit/stage624/gap_2026-12-14.json`（625 行，已解决 39；未解决含 weekly383 未到期、
    lifecycle62、daily59、unknown fetch_failed47 等）；strict 仍余 163 unknown/unverified。
  - 手工 daily `20261215T164717-daily-cfd12f` 16:47:17→16:53:37 success（380.5s，force=False，trigger=manual）；screen
    `20261215T165239-screen-6dc802`；metrics 8426/8746、failed 0；forward cohort members 2095（matured0/not_ready6/
    unchanged6/horizon_not_due95/already_matured27044）；shadow_forward 9；报告 16:54:17 生成
    `/app/reports/daily/daily_update_2026-12-15.{json,md}`，kind=formal_publication。
- 本轮可见交付（生产实测 17 图 + 3 下载，全部断言通过）：
  - A：主榜/自选核心列（近3月/近1年/回撤/费用/可投/风险）；顶部日期 12-14/12-14/12-14(103)；详情 hero 去重 + 持有条件/风险状态；
    默认九周期表改累计+回撤；移动卡片近3月（无 Sharpe）；390/360 无横向溢出。
  - B：研究页“持仓待核”（200 条：194 unknown / 6 violation），按状态筛选，勾选 2 只→对比条→对比页。
  - 每日报告页面 + MD 下载；榜单 CSV 5618B、自选 CSV 1159B。
- 交付物：`audit/deliverables/stage624/` 五报告 + README + `ui_screenshots_stage624_deployed.zip`
  （2,537,214 bytes，sha256 `d65c7b11313324a03052a4bb6e2e0ee4a9df0f24124ad781b2c2c87d9bc0e447`）；
  截图工作目录 `audit/ui/stage624/deployed` 与 `before`；旧 `stage623` 本地目录待删除（见下一步）。
- 备份：`backups/20261215T171439` 完成（manifest valid=true，gen103/12-14，9.3GB，includes_raw=false，
  全量 re-hash verify 未跑完）；上一个含 raw 有效 `backups/20261215T115344-daily`（gen102，point 15d281a4…）；
  `backups/20261215T110431-pre-1.0.34`（0080 保护包）。**隔离 restore 未做（PENDING）**。
- 下一步（按序）：
  1. 12-15 22:50 自然窗口：核对自动触发/run/trigger/exit/新发布或合法 skip/报告/页面；自然 3/3 从 1.0.40 起算。
  2. 继续 12-14 剩余 163 strict unknown/unverified：按缺口清单有限补采/生命周期证据核实；不改分母/门槛。
  3. 下一轮可见目标 C：统一对比经济路径（后台 return/window/event + .2 隔离）与自选分组/备注真实工作流；生产只读。
  4. 隔离 restore（F-129）一次：用有效 0081 包（171439 或 115344），独立卷/临时容器，禁生产写；记录 RPO/RTO。
  5. 清理：临时 CI 下载包、旧 probe 目录、无依赖中间镜像；保留当前+回滚镜像、PROTECTED、历史备份/原始证据；禁全局 prune。
- 工具/环境注意：
  - **`compress` 工具本会话持续 404**（bili proxy unknown plugin conversation），上下文已大；新会话请重开。
  - 浏览器：Chrome `C:/Program Files/Google/Chrome/Application/chrome.exe`；Playwright 用
    `C:/Users/nick/.dsh/profiles/desktop/node_modules/playwright-core`（1.64.1，absolute require）；
    npm shim 不可用。截图脚本 `.tmp/capture_stage624.cjs`，打包 `.tmp/finalize_ui_624.py`。
  - 备份容器写 Windows bind mount 很慢：9.6GB 约 29 分钟；verify 全量 re-hash 超过 120s，谨慎设长超时。
  - 备份命令挂 `-v fundana-var:/app/var -v fundana-reports:/app/reports:ro -v backups:/backup`；只读挂 var 时登记需 api 内 `backup.verify` + `guards.record(kind="protected")`。
  - 新交付约定：`audit/deliverables/stageNNN/`（5 报告 + ZIP + README），旧轮本地清除（git 保留）；ZIP 被 .gitignore 忽略。
- 关键文件：`AGENTS.md`（§8 已更新到 1.0.40/gen103/12-14/backup 171439）、`README.md`（当前生产/链接/schema/公式已更新）、
  `CHANGELOG.md`（1.0.38/39/40）、`audit/deliverables/stage624/`、`audit/2026-12-api-audit/stage624/`。
- 自然窗口：12-15 22:50 **PENDING**；自然 3/3 未起算；policy 5 日独立。
