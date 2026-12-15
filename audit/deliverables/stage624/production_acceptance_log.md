# Stage 6.24 生产验收日志（2026-12-15，+08:00）

> 本日志只记真实发生的操作/读取结果；未发生项标 PENDING。生产入口 `http://127.0.0.1:8091`，仓库 `C:\Users\nick\Documents\fund\fund`。

## 1. 接管时基线（本会话开始）

- 仓库 HEAD `77aa4d1`（接管后确认后续已有 `b27a9fe`/`43ad95f` 已推送）；CI 49496088359（77aa4d1）五 job success。
- 生产 `fundana:1.0.37`（image `ff47d3eb…`，GIT_SHA `43ad95f`），schema 0081，api/scheduler healthy。
- hold active（11:51:12）；publication gen102 `414f6da3…`，nav/metric 12-11；12-14 DB NAV 7,794；strict 7723/7987=96.69%。
- 12-14 缺口队列尚未建立（无 12-14 nav_gap_queue 行）；daily 因覆盖早退。

## 2. 数据补齐与发布

- 16:26:54 daily run `20261215T162654-daily-fe5bd7` 在 hold 生效下记录 held（publish_hold），验证 hold 入口有效。
- 缺口补采：12-14 `nav_gap_queue` 最终 625 行（已解决 39）；证据文件 `audit/2026-12-api-audit/stage624/gap_2026-12-14.json`。
- 16:31:31 screen run `20261215T163131-screen-ad4ba6`：nav/metric 12-14，coverage qualified（7762/7925=97.9432%，7832/8746=89.5495%，date 0%），gate blocks=[]；formal 11 / locked 14。
- 16:46:44 解除 hold：`publish_hold_event` event_id=3，actor stage6.24-lead，依据 run 20261215T163131-screen-ad4ba6、coverage evidence d3b1e167cdf0、recovery point 15d281a4a892b107e80c15bee13b9b0b。
- 16:47:17 手工 daily run `20261215T164717-daily-cfd12f`（force=False，trigger=manual）开始；16:53:37 success，elapsed 380.5s。
  - metrics: 8746 funds / 8426 computed / 320 skipped_no_nav / 0 failed；
  - fuse 9229；screen 成功；publish 成功；publish_verify ok；
  - forward cohort 20261215T165239-screen-6dc802 members 2095，refresh matured 0 / not_ready 6 / unverifiable 0 / unchanged 6 / horizon_not_due 95 / already_matured 27044；
  - shadow_forward cohort shadow-v9-20261215T165239-screen-6dc802 members 9；
  - db_optimize ok。
- 16:53:37 publication gen103 `4558915fb1a141fba3e161ef68ddab5c` committed，nav/metric 12-14；gen102 保留。
- 16:54:17 每日业务报告生成（2026-12-15，kind=formal_publication）；文件 `/app/reports/daily/daily_update_2026-12-15.json/.md`。

## 3. 代码、CI 与部署时间线

| 时间 | 版本/提交 | 事件 | 结果 |
|---|---|---|---|
| 16:37 | b27a9fe / 1.0.37 | 指标解耦 + 日期 + 待核（接管前已完成） | 已部署 1.0.37 |
| 16:39 | 43ad95f | 每日业务报告 API/页面 | CI 49499664407 五 job 成功；部署 1.0.37 新构建 |
| 17:03 | 283f973 / 1.0.38 | 主榜日期口径、详情 hero、九周期表 | CI 49503594804 五 job 成功；17:08 部署 |
| 17:12 | 8620cf6 / 1.0.39 | 待核页对比条 | CI 49505260569 五 job 成功；17:21 部署 |
| 17:25 | 3038c1d / 1.0.40 | 移动卡片近3月 | 首次 push CI 49507819362 因 stage618 旧契约失败；修复后 17:31 push CI 49508317728 成功 |
| 17:35 | 95ed946 | stage618 移动契约测试 | CI 49508879182 五 job 成功；17:40 部署 1.0.40 |
| 17:41 | v1.0.40 | annotated tag + GitHub prerelease | 已推送/创建 |

- 最终生产镜像：`fundana:1.0.40`，image `sha256:888683cb0ba7848eed39a0c7152f7afcce0142b69ce99dc13f37b04e4094b28b`，GIT_SHA `95ed9464d3a5d048827844973b99fc79cefc7470`。
- 最终 CI 制品：`fundana-image.tar.gz` 54,958,299 bytes，sha256 `47b133486da323b8a53ff8980c8c725ede58aafb7caf8d7893f49b604efa26f4`；meta image_id 与部署镜像一致。
- 部署命令：`FUNDANA_IMAGE=fundana:1.0.40 FUNDANA_IMAGE_ID=sha256:888683cb… docker compose up -d api scheduler`；healthz 返回 code_version 1.0.40 / 98 表。
- 回滚镜像保留：1.0.39（e152d29c…）、1.0.38（f0e93e7b…）、1.0.37（ff47d3eb…）、1.0.36（effb1f93…）。

## 4. 真实生产浏览器验收（Playwright，1.0.40）

- 时间：2026-12-15 17:39–17:40 +08:00；17 张截图 + 3 个真实下载；全部断言通过。
- 断言：
  - 主榜 meta：`最新可靠数据日 2026-12-14 · 当前指标日 2026-12-14 · 上次正式榜单日 2026-12-14（第 103 版）· 更新状态：正常`；
  - 榜单 CSV 下载 `bond_rankings_bond_stable_20261215.csv` 5,618 bytes；自选 CSV `watchlist_all_20261215.csv` 1,159 bytes；报告 MD `fundana_daily_2026-12-15.md` 1,030 bytes；
  - 详情 472007 hero 含“持有条件 / 当前风险状态 / 2026-12-14”，不含 `metrics[365]`；
  - 报告页含 2026-12-15 / 2026-12-14 / 第 103 版 / 正式榜单已更新；
  - 待核筛选违规 6 行；勾选 2 只后对比条显示“已选 2/3”，点击跳转 `#/compare`；
  - 390/360 主榜无横向溢出。
- 产物：`audit/deliverables/stage624/ui_screenshots_stage624_deployed.zip`（2,537,214 bytes，sha256 `d65c7b11313324a03052a4bb6e2e0ee4a9df0f24124ad781b2c2c87d9bc0e447`），含 deployed/ + before/ + downloads/ + facts/index/checks/README。

## 5. 备份、恢复与资源

- 已有有效备份：`backups/20261215T115344-daily`（gen102，schema 0081，含 raw，point 15d281a4…）；`backups/20261215T110431-pre-1.0.34`（0080 保护包）。
- 17:14 启动新备份容器 `fundana-backup-run-6e0f0bd16fa6`（image 1.0.38），输出 `backups/20261215T171439`；17:43:50 完成，manifest valid=true，gen103/12-14，9.3GB，elapsed 1751.4s，includes_raw=false；reports_vs_db=true、publication_during_backup=false。全量 re-hash verify 未跑完（PENDING），不作为含 raw 的完整恢复点。
- 一次匹配隔离 restore：**未执行**（PENDING）。已有恢复点仅用于 hold release 的“匹配恢复点存在”证据，不等于恢复演练通过。
- 资源：宿主 C: 322GB 可用（17:12 口径）；Docker images 36/7.57GB，volumes 15/47.39GB，build cache 474/43.14GB（非项目专属，未全局 prune）。本轮新增镜像 1.0.38/1.0.39/1.0.40 与临时 CI 下载包，待清理策略见 next_phase_plan。

## 6. 自然窗口与后续

- 12-15 07:30 / 11:51 为历史窗口；12-15 22:50 尚未到（PENDING）。本轮 gen103 为手工触发（force=False），不计自然 3/3。
- scheduler 当前配置 07:30/22:50 +08:00，catch-up 12h；healthz/daily 的 business state 在 16:54 为 ok（最近成功 16:53:37）。
- 下次自然窗口需核对：是否自动触发、是否产生新日期发布、是否合法幂等 skip、报告与页面日期是否一致；结果回填到下一轮断点。
