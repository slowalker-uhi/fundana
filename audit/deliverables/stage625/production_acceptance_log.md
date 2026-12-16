# Stage 6.25 生产验收日志（2026-12-16，+08:00）

> 只记实际发生/读取到的结果；未发生/未做项标 PENDING。

## 1. 接管与自然窗口

- 08:29 接管：repo clean main af94acf（= remote main），生产 fundana:1.0.40（image 888683cb…），gen103 12-14，schema 0081/98 表。
- 自然窗口已真实发生：
  - `20261215T225000-daily-698314`：22:50:00→22:54:17，status=skipped，notes 显示 12-15 NAV 7815，blocked_by `due_strict_obligation_below_97`，reason `coverage_below_publish_threshold`；context `7b663e9e0f42145b956406092fe74b0e`（nav_as_of None）。
  - `20261216T073000-daily-015eb2`：07:30:00→07:33:58，status=skipped，12-15 NAV 7830，同样 blocked；context `8819bae8396d28f3f2d68e2d446f8ae7`。
- 健康接口：business_state=blocked，consecutive_blocked_windows=2，最近成功 2026-12-15 16:53:37；scheduler 心跳正常，next_run 2026-12-16 22:50:00。

## 2. 严格覆盖复核（未改旧 publication）

- Gen103 validated.json coverage_policy：due 7762/7925=97.94%，full 7832/8746=89.55%，coverage_evidence dc1d4a52ca107e473974557e023b14e9；date_evidence proven 6064/unproven 0/legacy 39/provider_dated 1730；validation_date_alignment 44/8715=0.50%（same_day 8373, missing 298, undetermined 30, suspicious 14）。
- 以当前库重算 12-14：due 7770/7933，strict 7770/7986=97.30%（needed 7747，slack 23），full 7832/8746，qualified=True；obligation_mix included 7888 / no_nav_never 39 / unknown_lifecycle 6；by_class lifecycle_pending 351 not_due；pool_reason unknown_lifecycle 59、grace_new_fund 176、estab_future 22。
- 以当前库重算 12-15：due 7730/7938=97.38%，strict 7730/7991=96.75%（needed 7752，shortfall 22，FAIL），full 7830/8746=89.53%；与两次自然 skip 一致。
- 当前指标独立刷新：fund_metric_daily max as_of 2026-12-15，7,829 只；fund_metric 472007 1y 3.200006（07:33:41），013492 2.203641（07:32:51）。
- 证明文件：`audit/2026-12-api-audit/stage625/strict_reconciliation.json`。

## 3. 代码/CI/部署时间线

| 时间 | 提交/版本 | 事件 | 结果 |
|---|---|---|---|
| 08:30–08:40 | 32223bc / 1.1.0 | 详情身份绑定、compare 经济路径、核心 CSV、日报身份 | push CI 49686684377 后端/前端通过，browser 因旧 CSV 断言失败 |
| 08:50 | 18f2a68 | 更新 browser_checks 核心 CSV 契约、部分年度标签 | push CI 49687255530 三 job 成功；image skipped |
| 08:54–09:00 | 18f2a68 | workflow_dispatch build_image=true | CI 49687842636 五 job 成功；artifact 下载/校验/加载/部署 |
| 09:00 | 1.1.0 | 生产部署 api/scheduler | healthz 1.1.0 / 98 表；scheduler healthy |
| 09:00 | 2026-12-15 报告 | 重新生成报告（修正 run/8榜） | daily_run_id 20261215T164717-daily-cfd12f；boards 8 含增强 0 |
| 09:10 | v1.1.0 | annotated tag + GitHub prerelease | id 484108858；peeled 18f2a68 |

- 最终生产镜像 `fundana:1.1.0` = CI image `sha256:05bb5cd7cfcdd153cdbacb9212fb2834d51dcc1e9384030e0bb4fd5dd5ed0589`；GIT_SHA 18f2a68。
- 制品 `fundana-image.tar.gz` 54,968,515 bytes，sha256 `41351812fa793e7c4786e57a2b5e8418e5e8b60b0361eae81d8490b97948a5ce`。
- CI 实测：backend 2166 tests OK skipped=1；image-verify 2139 tests OK skipped=13；frontend/browser/image 均 success。
- 回滚镜像保留 1.0.40 / 1.0.39 / 1.0.38 / 1.0.37 / 1.0.36。

## 4. 生产验收（API + Playwright，1.1.0）

- 详情：472007/013492 pick=null（pick_history gen102 #1/#2）；008875 pick rank1 bond_stable；018594 rank4，watch 非阻断（holdings_eligible=true，top1 55.83<60，top10 上界 86.22<120）。
- compare 1年：472007 3.2000%、013492 2.2036%，与 fund_metric 一致；quality primary，basis daily_growth_pct 241；3年 472007 10.2436%、013492 7.5931%；3月 472007 1.532%、013492 0.5313%；共同窗口 2025-12-15→2026-12-15。
- 每日报告：`/api/v1/report/daily` 返回 daily_run_id/screen_run_id/context/8 榜；下载 MD 1,155 bytes 含正确身份。
- 生产 Playwright 9 图 + 3 下载：`audit/ui/stage625/deployed/`；checks 11 项全部通过（rankings meta、core CSV、472007 未入选、008875 #1、compare 1y、remove、watchlist meta、watchlist core CSV、report identity、report MD identity、mobile no overflow）。
- 下载文件：`bond_rankings_core_bond_stable_20261216.csv`（1,964B，9行×16列）、`watchlist_all_20261216.csv`（5行）、`fundana_daily_2026-12-15.md`（1,155B）。

## 5. 源码证据与 GitHub

- remote main = local HEAD = deployed build = 18f2a68；v1.1.0 tag peeled 18f2a68；v1.0.40 peeled 95ed946；release v1.1.0 id 484108858 prerelease。
- 查询证据：`audit/2026-12-api-audit/stage625/repo/repo.json、main_commit.json、commits.json、releases.json、ci_49687842636.json、ls_remote.txt`。
- `code_review_stage625.zip`（323,182B，sha256 9e6cfeec…）：base 95ed946 → head 18f2a68，真实 diff 54,100B，21 个完整源码文件，manifest/commits/releases/ci/review_notes。

## 6. 备份、恢复、资源

- `backups/20261215T171439` manifest valid=true，gen103/12-14，9.3GB，includes_raw=false；全量 rehash verify 与一次匹配隔离 restore 仍 **PENDING**；有效含 raw 备份 115344-daily（gen102）与保护包 110431（0080）保留。
- 测试容器 fundana-625-test 已删除；临时 CI 下载 tar 待清理；旧 `.tmp/shadow621` 8.8GB 属既往临时目录，本轮未删。
- 未来窗口 2026-12-16 22:50 PENDING；自然 3/3 与 policy 5 日 PENDING。
