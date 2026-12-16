# Fundana Stage 6.25 审计报告（2026-12-16）

> 交付目录 `audit/deliverables/stage625/`；历史见 git commit:path。截图/源码证据 ZIP 被 .gitignore 忽略，不能称可从 git 恢复。
> 生产以 2026-12-16 09:10 +08:00 实测为准；未来自然窗口标 PENDING。

## 0. 用户实际看到的更新

### 0.1 详情榜位不再串版本（FIX-RANK-01）

- **旧行为**：472007 详情 hero 显示“纯债稳健榜 #1”，同时显示持仓待核；但 Gen103 正式稳健榜 9 只中并无 472007/013492。根因是 `fundana/api/server.py` 的 `_fund` 对 `screen_pick` 按 `run_id DESC` 取该基金最后一次入榜，没有绑定当前 committed publication 的 run。
- **新行为（1.1.0）**：`pick`/`decision` 严格绑定当前 committed publication 的 `run_id`（Gen103 `20261215T165239-screen-6dc802`）；未入当前榜返回 `pick=null`，历史榜位另给 `pick_history`（472007/013492 为 Gen102 稳健 #1/#2），页面显示“未入选”。008875 显示“纯债稳健榜 #1”（当前 Gen103）。
- **018594 关注语义**：实测 `risk_status=watch`、`risk_blocked=false`、`holdings_eligible=true`；受限披露约束 top1=55.83 < 60、top10 上界 86.22 < 120，unknown/violated 均为空；watch 只是“关注”非阻断提示，不构成违规，仍属正式合格。
- **证据**：`ui_screenshots_stage625_deployed.zip` 中 `detail-472007-1440.png`（未入选，12-15 指标）、`detail-008875-1440.png`（#1）；对比 before `before/detail-472007-1440.png`（1.0.40 旧 #1）。API `publication_binding` 为 gen103。

### 0.2 可信对比（COMPARE-01，C 核心路径）

- **旧行为**：对比页默认“复投累计”由前端按 `growth_pct`/Δacc 自行链式复利，与后台事件/质量路径不是同一实现；窗口固定 1095 天；无法从页面移除/切换周期。
- **新行为**：`GET /api/v1/compare?codes=...&days=90|365|1095` 使用生产 metrics 同一 `engine.load_series → build_window → resolve_returns` 与真实公司行为事件，生成共同窗口财富路径：`economic {start,end,span_days,total_return_pct,cagr_pct,mdd_pct,n_obs,basis,quality,events,points,warnings}`。共同结束日不晚于当前指标日（12-15），共同起点取各基金锚点较晚者；返回 `metric_as_of`。
- **真实数值（12-15）**：1 年 472007 **+3.20%**、013492 **+2.20%**（与 `fund_metric` 12-15 的 3.200006% / 2.203641% 一致）；3 年 472007 **+10.24%**、013492 **+7.59%**；3 月 472007 +1.53%、013492 +0.53%。默认显示同窗累计/CAGR/路径回撤/数据质量/持有成本；旧复投/累计净值/价格路径仅作对照。
- **页面操作**：对比页有 472007/013492 选择 chip 与 × 移除、3月/1年/3年切换；真实 Playwright 验证图表渲染、3 年/3 月切换、移除 013492 后 chip 只剩 472007。
- **证据**：`compare-472007-013492-1y/3y/3m.png`；`facts.json compare_90/365/1095`。

### 0.3 核心导出与页面一致（EXPORT-01）

- 主榜“导出 CSV”默认输出 **核心列**（16 列）：正式榜版本(Gen)、publication_id、排名、基金代码/名称、风格、近3月累计(%)、近1年累计(%)、1年最大回撤(%)、1年持有成本(%)、可投、风险状态、净值日、指标截止日、榜单净值日/指标日；与页面核心视图同口径。原 60 列专业字段保留在“全部字段 CSV”（`view=full`）。
- 自选 CSV 改为核心列（近3月/近1年累计、回撤、成本、可买、指标截止日、净值日）+ 分组/备注/加入修改时间；实测 5 行、指标截止日 2026-12-15。
- 用户文本/备注单元格首字符为 `= + - @` 时加前缀单引号，防公式注入；基金代码 6 位前导 0 保留；缺失为空串。
- 真实浏览器下载：`bond_rankings_core_bond_stable_20261216.csv` 1,964B（9 行，表头含 Gen/publication_id）；`watchlist_all_20261216.csv` 5 行；CSV 代码、列与页面值逐行断言通过。

### 0.4 每日报告身份与 8 榜（DAILY-REPORT-01）

- 旧报告 `本轮 daily` 误填 screen run，且 boards 因 GROUP BY 缺增强 0。
- 现在 daily 输出 `daily_run_id/screen_run_id/context_id`；报告 `facts.run` 分列三者；boards 固定 8 榜（增强 0 显式）。2026-12-15 报告已重新生成：`daily_run_id=20261215T164717-daily-cfd12f`、`screen_run_id=20261215T165239-screen-6dc802`、context `05196d9ed7d181509596fed630d1219e`、generation 103；8 榜为稳健9/增强0/核心3/核心10 1/长期1/观察102/受限14/新锐30。
- 页面 `/#/report` 与下载 `fundana_daily_2026-12-15.md`（1,155B）均含正确运行身份和 8 榜。

### 0.5 自然窗口与严格覆盖复核

- **实际自然窗口已发生**：`20261215T225000-daily-698314`（22:50→22:54:17）与 `20261216T073000-daily-015eb2`（07:30→07:33:58）均真实运行，均 `controlled_skip / coverage_below_publish_threshold`，`blocked_by=due_strict_obligation_below_97`。正式 publication 仍 gen103/12-14，未伪造 gen104。
- **12-15 真实阻断**：当前库重算 12-15 strict **7730/7991=96.75%**（needed 7752，差22），full 7830/8746=89.53% 通过；due 7730/7938=97.38%。说明自然 skip 是真实覆盖不足，不是程序早退故障。
- **12-14 分母复核**：Gen103 冻结读数 7762/7925=97.94%；以当前库重算 12-14 strict **7770/7986=97.30%**（needed 7747，余23），full 7832/8746 通过。两次均真实高于 97%，无证据表明 Gen103 不合格；62 只差异来自 universe/分类随时间的成员变化（当前 pool_reason：unknown_lifecycle 59、grace_new_fund 176、estab_future22 等），不是简单删基金；旧冻结 evidence `dc1d4a52ca107e473974557e023b14e9` 保留不改。仍余 163 strict unknown/unverified，继续跟踪。
- **当前指标持续更新**：`fund_metric_daily` max as_of **2026-12-15**（7,829 只）；`fund_metric` 472007 1年 3.200006%、013492 2.203641%（computed 12-16 07:32–07:33）；说明覆盖失败时单基金当前指标仍独立刷新。

## 1. 源码审查（REPO-REVIEW-01）

- 实际远端查询：`gh api repos/slowalker-uhi/fundana`、`commits/main`、`releases?per_page=10`、`git ls-remote origin`；证据 `audit/2026-12-api-audit/stage625/repo/*.json`。remote main = local HEAD = 部署 build = `18f2a68de2d891db10c22aa63b6bb44eba91cd54`。
- GitHub Release：v1.1.0（id 484108858，prerelease，https://github.com/slowalker-uhi/fundana/releases/tag/v1.1.0），peeled 18f2a68；历史 v1.0.40（id 482973857，prerelease，peeled 95ed946）。未移动旧 tag。
- CI：`49687842636` attempt 1 head 18f2a68，五 job 全部 success；backend 2166 tests OK skipped=1；image-verify 2139 tests OK skipped=13；artifact `fundana-image.tar.gz` 54,968,515B，sha256 `41351812fa793e7c4786e57a2b5e8418e5e8b60b0361eae81d8490b97948a5ce`；image `sha256:05bb5cd7cfcdd153cdbacb9212fb2834d51dcc1e9384030e0bb4fd5dd5ed0589`。
- 交付 `code_review_stage625.zip`（323,182B，sha256 `9e6cfeec54b08acc798fb2cdd5b92a772610a1e00ca7aa9aae6467e5d96a519e`）：manifest、commits/releases/ci、真实 `git diff --no-ext-diff --no-textconv 95ed946..18f2a68`、name-status/stat、21 个完整相关源文件（从实际 build commit `git show` 导出）、review_notes、strict_reconciliation。无 DB/raw/生产秘密。
- 说明：本包是实际源码导出；外部审查方若无法访问私有 GitHub，可审此源码包，但不等于外部已独立登录验证远端。

## 2. 科学、自选与安全状态

- **D160/161 当前费用/份额/持仓**：仅对当前 018594 做真实约束核对（见 0.1）；未开展全量费用/份额研究；旧历史研究不阻塞当前日更。
- **D159/F148 事件恢复**：本轮未做 013835/002924/007616 的新事件查证；对比经济路径只在已登记事件/生产证据范围内运行，proxy/drop 会标 quality/warnings。
- **WATCHLIST-01**：生产自选只读验证 5 条收藏与核心列/指标日 12-15；写操作（加入/移除/分组/备注）由既有隔离单元/API 合同测试覆盖（本轮 watchlist/stage621 等 65 项定向通过），未改真实用户数据，未做生产写截图。
- **恢复/备份**：新备份 `backups/20261215T171439` manifest valid（gen103/12-14，9.3GB，includes_raw=false），全量 re-hash verify 与一次匹配隔离 restore 仍 **PENDING**；已有含 raw 有效点 15d281a4、保护包 110431 保留。
- **安全边界**：未降门禁、未 force、未回写旧 publication；自然 12-15 合法 skip 如实呈现。

## 3. 未完成与下一步

- 自然 3/3、policy 5 日仍 PENDING；12-15 22:50、12-16 07:30 两次自然 skip 已计入真实记录。
- 12-15 strict 差 22 只，需按 fund_code×日期缺口有限补采/证据核实，目标为达到 97% 后正常无 force 发布，不制造日期。
- 隔离 restore、备份 rehash、D159 事件、D160/161 系统费用/份额、自选生产写（仅隔离）仍为后续。
- 资源：测试容器已清理；临时 CI 下载包/旧 UI 工作目录待定向清理；保留当前与回滚镜像、备份、证据。
