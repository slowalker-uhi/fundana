# Fundana Stage 6.24 审计报告（2026-12-15）

> 唯一当前交付目录 `audit/deliverables/stage624/`；历史交付见 git（`audit/deliverables/stage623/` 已按约定本地清除）。
> 截图 ZIP 被 .gitignore 忽略，不能称可从 git 恢复；当前包真实 SHA256 见 README。
> 本报告以 2026-12-15 17:40 +08:00 实际生产状态为准；自然窗口 22:50 尚未发生，标 PENDING。

## 0. 本轮用户实际看到的更新

### 0.1 正式榜单从 12-11 推进到 12-14（恢复发布）

- **旧行为**：gen102 `414f6da3…`，净值日/指标日 2026-12-11；12-14 已有 7,794 只 NAV，但 strict 覆盖 7723/7987=96.69%、hold 生效，连续多个窗口无新发布。
- **新行为**：gen103 `4558915fb1a141fba3e161ef68ddab5c`，净值日/指标日 **2026-12-14**，发布时刻 16:53:37；正式入榜 9 只（稳健 9；核心 3、核心10 1、长期 1、观察 102、持有期受限 14、新锐 30、增强 0）。页面 `/#/rankings`、API `/api/v1/publications/current`、CSV 与报告同一版本。
- **真实数值**：稳健榜第 1 为 008875 国寿安保尊恒利率债债券A（近3月 +1.15%、近1年 +3.45%、1年回撤 0.30%、1年持有成本 0.48%、可申购、风险通过）；第 2 为 019161 博时悦楚纯债债券C（+1.34% / +3.94% / 0.44% / 0.41%）。
- **证据**：`deployed/rankings-1440.png`（gen103，12-14）；`before/rankings-1440.png`（1.0.36，gen102，12-11）。

### 0.2 主榜/自选核心字段与日期口径（VISIBLE-DELIVERY-01 A）

- 主榜默认核心列：名称+代码、风格/类型、**近3月累计、近1年累计、同窗1年最大回撤**、1年持有成本、可投、风险；Sharpe/Sortino/Calmar、家族规模移入专业列组，仍可从列组与 CSV 获取。
- 顶部状态行改为读取 `/api/v1/meta/datasets`：最新可靠数据日 **2026-12-14** / 当前指标日 **2026-12-14** / 上次正式榜单日 **2026-12-14（第 103 版）**；不再被旧 `freshness_current` 的 90% 有效日口径回退成 12-11。
- 自选默认列：近3月累计、近1年累计、1年最大回撤、1年持有成本、可投、指标截至日；5 条真实收藏全部为 **指标日 2026-12-14**，472007 为 +1.41% / +3.07% / 0.15%；004401 为 -16.01% / -13.11% / 16.62%；000003 为 -7.38% / -8.71% / 23.81%。原备注“转债观察”保留。
- **证据**：`deployed/watchlist-1440.png`、`deployed/rankings-1440.png`；`before/watchlist-1440.png`。

### 0.3 详情 hero 与默认九周期表（真实日期/去重）

- 472007 详情：最新净值 **1.0845（2026-12-14，+0.08%）**；近1年累计 **+3.07%**、同窗最大回撤 **0.15%**、指标日 **2026-12-14**；右侧不再重复指标，改为“当前指标截至 / 持有条件（开放申购、起购 10.00 元、申购费 0.06%）/ 当前风险状态（持仓待核：convertible、credit_issuer、credit_top3）”。风险状态与“可申购”分开展示。
- 013492 详情：最新净值 **1.1214（2026-12-14，+0.01%）**，近1年累计 **+2.21%**、同窗回撤 **0.06%**、指标日 2026-12-14；正式榜排名第 2。
- 默认九周期表改为“区间累计（未年化）+ 同窗最大回撤 + 观测”；年化、波动、Sharpe/Sortino/Calmar、日胜率保留在“业绩与净值”“风险与因子”专业分组。默认区域不再出现 `metrics[365]` 内部路径。
- **证据**：`deployed/detail-472007-1440.png`；`before/fund-detail-1440.png`。

### 0.4 研究页“持仓待核”入口（VISIBLE-DELIVERY-01 B）

- 复用 `GET /api/v1/review/holdings?limit=200`：当前筛选轮次 `20261215T165239-screen-6dc802`、指标日 2026-12-14，返回 200 条（证据不足 194、已知违规 6）；页面按“全部 / 证据不足 / 有限披露 / 违规 / 无数据”筛选。
- 违规筛选实际 6 只：000815 鑫元合享纯债A、002218 南方弘利定开债、002807 融通通安债券、004639 华夏恒慧一年定开债券、004893 华润元大润泽债券A、004894 华润元大润泽债券C；标红且不计正式排名。
- 用户可点击代码进入详情、勾选加入对比、点星加入自选；本轮补上研究页 `#cmp-bar` 与“去对比”按钮，勾选 2 只后显示“已选 2/3 · 000815、002218 去对比”，点击实际跳转对比页并画出两条真实曲线。生产只读，未写真实自选。
- **证据**：`deployed/research-holdings-1440.png`、`deployed/research-holdings-violation-1440.png`、`deployed/holdings-compare-1440.png`。

### 0.5 每日业务报告（DAILY-REPORT-01）

- `GET /api/v1/report/daily` 返回 2026-12-15 报告，`kind=formal_publication`，生成于 16:54:17；页面 `/#/report` 显示最新可靠净值日 12-14（7,833 只）、当前指标日 12-14（8,426 只）、第 103 版、正式发布时刻 16:53:37。
- 真实浏览器点击“下载当日报告 md”落盘 `downloads/fundana_daily_2026-12-15.md`（1,030 bytes），内容含“正式榜单已更新 / generation 103 / 2026-12-14”。
- **证据**：`deployed/report-daily-1440.png`、`deployed/downloads/fundana_daily_2026-12-15.md`。

### 0.6 移动端与导出

- 390/360 主榜卡片与桌面核心列一致：近3月、近1年、最大回撤、申赎；无横向溢出。截图 `deployed/rankings-mobile-390.png`、`deployed/rankings-mobile-360.png`。
- 真实浏览器下载：榜单 CSV `downloads/bond_rankings_bond_stable_20261215.csv`（5,618 bytes）、自选 CSV `downloads/watchlist_all_20261215.csv`（1,159 bytes）、每日报告 MD（1,030 bytes）。

## 1. 数据、缺口与正式发布

### 1.1 开工基线与真实缺口

- 开工时（本会话接管）gen102 `414f6da3…`，nav/metric 2026-12-11；hold active（11:51:12）；12-14 DB NAV 7,794 只，strict 7723/7987=96.6946%（needed 7748，差 25）。
- 本轮真实 12-14 缺口工作清单（`fund_code × target_nav_date`）已落盘：`audit/2026-12-api-audit/stage624/gap_2026-12-14.json`，共 **625** 行（包含未到期 weekly/lifecycle 项，不等于 625 只到期缺失）。
  - 已解决 39（daily，last_status=ok，attempts=1，resolved_at 16:27:03 左右）；
  - 未解决：weekly 383（无尝试，未到期）、lifecycle_pending 62（never_nav）、daily 59（still_missing）、unknown_schedule 47（fetch_failed）、lifecycle 14（missing_on_as_of）、irregular 10（still_missing）、unknown_schedule 6（still_missing）、weekly 5（still_missing）。
- 真实覆盖读数（12-14，context `05196d9ed7d181509596fed630d1219e`）：
  - strict 到期 **7762/7925 = 97.9432%**（threshold 97%，通过；unknown_or_unverified_due 163）；
  - 全量 **7832/8746 = 89.5495%**（threshold 88%，通过）；
  - 日期未证 **0.0%**（threshold 5%）；gate blocks=[]。
  - 与开工相比，到期覆盖 +39（7723→7762），strict 分母从 7987 变为 7925；这包含本轮补采/生命周期/覆盖证据更新的综合结果，不把 39 全部称为“新增净值”，也不把 25 当作真实基金名单。

### 1.2 真实补采与写入链

- 本轮沿既有 `em_pzd` 日净值链补采 12-14 缺口（39 条成功写入并 resolved），写入后重新走 `nav_resolve → run_context → nav_gap_discover → cross_check → metrics → fuse → screen → publish`；未改阈值、未造日期、未改历史 publication。
- 12-14 最新 NAV 7,833 只（12-11 8,353）；指标日表 as_of 12-14 共 8,426 只 / 58,982 行（7 个周期）；当前指标表 `fund_metric` 同步刷新（472007/013492 及 5 只自选均 12-14）。
- 仍余 163 只 strict unknown/unverified（含 unknown_schedule 68、irregular 10、weekly 5、daily 80 等），如实保留在缺口清单，未用旧值或宽限凑数。

### 1.3 本轮实际 daily 运行

- 手工 run `20261215T164717-daily-cfd12f`（scheduler 容器内，types=bond，force=False，trigger=manual），16:47:17 开始，16:53:37 成功，elapsed 380.5s。
- 阶段关键读数：`metrics` funds 8746 / computed 8426 / skipped_no_nav 320 / failed 0 / 131.3s；`factors` 7740；`mrar` 5791；`fuse` 9229；`screen` 成功；`publish` 成功；`publish_verify` ok；`forward` 新 cohort `20261215T165239-screen-6dc802` 成员 2095，刷新 matured 0 / not_ready 6 / unverifiable 0 / unchanged 6 / horizon_not_due 95 / already_matured 27044；`shadow_forward` 9 只；`db_optimize` ok。
- 发布前上一轮 16:26 daily 在 hold 生效时被记录为 held（publish_hold），说明 hold 保护在真实入口生效；16:46:44 解除后 16:47 重跑无 force 发布 gen103。

## 2. HOLD-RELEASE-01 与当前风险证明

- 解除依据（`publish_hold_event` event_id=3，actor stage6.24-lead，run `20261215T163131-screen-ad4ba6`）：coverage evidence `d3b1e167cdf0`；due 7762/7925=97.9432%；full 7832/8746=89.5495%；date verified 6064 / unverified 0（0.0%）；gate 41 项中 pass 31 / warn 7 / N/A 3，blocks=[]；formula `fundana-risk-2026.12.2`；recovery point `15d281a4a892b107e80c15bee13b9b0b`（20261215T115344-daily，verified，schema 0081）。
- 7 项 warning：enhanced_empty、validation_cross_source、valuation_unavailable、stale_publication、board_drift、dynamic_boundary、dsr_skill；均非 block，保留披露，不伪装成全绿。
- 当前候选 L1–L10 结果：formal 11、published 9（company_cap 1、family_rep_lost 1）；锁定/观察 14；持仓待核 200（194 unknown、6 violation）。472007/013492 虽为稳健榜 #1/#2，风险状态仍显示“持仓待核”，不把可申购当风控通过。
- 诚实边界：本轮没有重做全部 155 只旧 L8H 历史反事实；解除依据是当前 12-14 候选与现行 gate/持仓证据/恢复点的真实全门结果，未宣称 D-157/F-156 的全部历史问题已关闭。旧 155 只、72/83/80 等差异仍留待研究；当前候选的 holdings-review 池独立于正式榜。

## 3. 每日业务报告与数据日期一致性

- 每日报告文件：`/app/reports/daily/daily_update_2026-12-15.json`、`.md` 与 `latest.json/md`；API `/api/v1/report/daily` 200，历史列表含 2026-12-15。
- 报告 facts：latest_nav_date 2026-12-14 / count 7833；current_metric_date 2026-12-14 / count 8426；formal_publication gen103；gaps open 586 / resolved_today 39；hold active=false。
- 页面/API/导出/报告日期一致：主榜 meta 12-14；`/meta/datasets` nav/metric_daily 12-14；watchlist 5 只 metric_as_of 12-14；472007/013492 metric_as_of 12-14；CSV/报告下载内容为 gen103/12-14。

## 4. 工程、CI 与部署

- 代码提交（main）：`283f973`（主榜日期口径/详情 hero/九周期表，1.0.38）、`8620cf6`（待核对比条，1.0.39）、`3038c1d`（移动卡片近3月，1.0.40）、`95ed946`（stage618 移动契约测试）。
- CI：49503594804（283f973）五 job 成功；49505260569（8620cf6）五 job 成功；49508879182（95ed946）五 job 成功，artifact `fundana-image.tar.gz` 54,958,299 bytes，sha256 `47b133486da323b8a53ff8980c8c725ede58aafb7caf8d7893f49b604efa26f4`，image `sha256:888683cb…`。
- 生产：`fundana:1.0.40` = 同一 CI image；api/scheduler healthy；schema 0081 / 98 表；healthz code_version 1.0.40。
- 回滚镜像保留 1.0.39/1.0.38/1.0.37/1.0.36；旧 publication gen102 与旧快照未回写。
- tag/release：annotated tag `v1.0.40` 指向 `95ed946`，GitHub prerelease 已创建；未移动历史 tag。

## 5. 未完成与限制（如实）

- 自然窗口：12-15 22:50 尚未到，自然 3/3、policy 5 日仍 PENDING；本轮 gen103 为手工无 force 发布，不计自然合格次数。
- 对比经济路径（C）：未做；对比页仍保留原“复权累计指数 / 累计净值 / 价格路径”三口径，未统一到后台真实经济财富路径；013835/002924 等历史异常未在本轮恢复。
- 自选写操作（分组/备注/删除组）：生产只读，未修改真实 5 条收藏；隔离 fixture 合同测试覆盖，但未做生产写验收。
- 恢复演练：本轮未完成一次完整匹配隔离 restore（PENDING）；新 gen103 备份 `backups/20261215T171439` 已于 17:43 完成，manifest valid=true、gen103/12-14、9.3GB、includes_raw=false（全量 re-hash verify 未跑完）；历史含 raw 恢复点 15d281a4 已用于 hold release 证据。
- 长期科学项：D-159/D-160/D-161/D-119、F-148/F-152/F-153、全 155 只历史 L8H 逐键反事实未在本轮穷尽；不把它们写成已关闭。
- 12-14 仍有 163 只 strict unknown/unverified；增强榜为 0，是真实资格不足，不补造。

## 6. 用户使用步骤

1. 打开 `http://127.0.0.1:8091/#/rankings`：顶部看“最新可靠数据日 / 当前指标日 / 上次正式榜单日”；默认核心列看近3月/近1年/回撤/费用/可投/风险；切换“列”到风险/全部可看 Sharpe 等专业列；导出 CSV。
2. 打开 `/#/watchlist`：5 条真实收藏按指标日 2026-12-14 展示近3月/近1年/回撤/成本；可导出 CSV。
3. 打开 `/#/fund/472007` 或 `013492`：看最新净值、指标日、持有条件、当前风险状态；专业指标在“业绩与净值/风险与因子”。
4. 打开 `/#/research` 向下到“持仓待核”：按结论筛选，点代码进详情，勾选 2 只后点“去对比”。
5. 打开 `/#/report`：查看每日业务更新报告并下载 Markdown。
