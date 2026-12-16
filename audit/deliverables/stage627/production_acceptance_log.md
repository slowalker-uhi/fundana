# Stage 6.27 生产验收日志

时区 Asia/Shanghai（+08:00）。本轮所有生产写入均在部署前完整备份之后进行。

## 时间线

| 时间 | 事件 | 证据 |
|---|---|---|
| 17:03–17:32 | 部署前备份 `backups/20261216T170321-pre-1.2.0/20261216T170322-pre-1.2.0`，`--include-raw` | manifest valid=true、total_bytes 10,257,685,821、includes_raw=true、quick_check ok |
| 17:33 | 备份标记 PROTECTED 并登记恢复点（初次登记因只读卷失败，使用 rw 卷补登记） | `guards.record` recorded=true，point_id b26466f7… |
| 17:36 | 部署首个候选镜像 1.2.0（GIT_SHA 902b252，image deead414…），api/scheduler healthy | docker inspect / healthz 1.2.0 |
| 17:38:02 | 自动入口 daily `20261216T173802-daily-ba3d9c` 在 snapshot_guard controlled_skip：`unverified_snapshot_label / insufficient_sample`，0 行写入 | run notes / stages |
| 17:38:24 | 定向采集 20 只 ETF：`collect --domain nav --codes ... --force` | ok=20 fail=0 nav_rows=14676 run 20261216T173824-initial-0bd3ac |
| 17:39 | 新契约全量 metrics：8,926 目标，8,924 ok、2 no_nav；365 天 confirmed 7,378 / unconfirmed 4 / no_series 1,542 | fund_metric formula fundana-risk-2026.12.3 |
| 17:39–17:40 | tail 新契约 8,924 行、5,564 行有 MDD；style 重算 8,764 只，472007=bond_rate | fund_tail_metric / fund_style |
| 17:40:19 | 建立候选上下文 af261970…：strict 7752/7991=97.0091%（slack 0）、full 7852/8746=89.7782%、qualified、blocked_by=[] | run 20261216T174019-daily-f6a8fd / run_context_v2 |
| 17:40:42 | 上下文绑定筛选 `20261216T174042-screen-ece394`：as_of/metric 12-15，L9 通过 17、正式发布 4，八榜 3/1/5/1/3/99/11/30 | screen_run / screen_pick |
| 17:43:19 | 有界缺口恢复验证（独立 research run 421581）：discover missing_on 903、超预算候选 403 全部新入队，尝试 100、补上 0；不冒充自然 daily | run notes / nav_gap_queue |
| 17:52–17:54 | 跨源核对：daily batch 17,158 行 mismatch 0；外部样本 12 只 1,416 行 mismatch 0；绑定到 screen run | validation_batch / run_context_v2 |
| 17:54:18 | 手工 `publish --run-id ...ece394`，所有硬门禁通过，提交 **Gen104** `31882e6c…`；未 force | publication / tracker |
| 17:54:39 | 生成 `20261216T174019-daily-f6a8fd#r5` daily-data-report-v2，kind=formal_publication，状态「正式榜单已更新」 | reports/daily |
| 17:54+ | `verify --db --fast`：176 文件、problems=[]；API candidate qualified、formal Gen104 qualified | verify 输出 / API |
| 部署后 | 12 张生产截图、14 项断言全 pass、0 pageerror | audit/ui/stage627/deployed/checks.json |

## 发布产物

- 发布：Gen104，`31882e6c538642bc9c188132cf53e01e`，nav/metric 2026-12-15
- 榜单：稳健 3（019161、472007、009615）、增强 1（010803）、核心 5、核心10 1、长期 3、观察 99、持有期受限 11、新锐 30；八榜去重 148 只
- 新稳健榜样本：019161 +4.01%、472007 +3.06%、009615 +3.48%（页面四舍五入）
- 对比：472007 +3.0559%、013492 +1.9733%，均为 `unit_nav_total_return`；472007/013492 verified=true primary；008875 verified=false partial（distribution_inferred_rows:1）
- 同类分位：472007 n=316、as_of=2026-12-15、basis=raw_ratios_same_end_date；Calmar 21.594，分位 96.8%
- 自选：5 条保留，未在验收中写真实收藏

## 保护与未完成

- 未 force、未降 97%/88% 阈值、未改 Gen103、未删除异常记录；真实源缺失保持缺失。
- 自动 daily 在本轮被 snapshot guard 阻断后，采用定向采集 + 上下文 + 真实跨源校验 + 正常 publish 的受控恢复路径；这不是自然 scheduler 成功。
- 自然 3/3、policy 5 日、stable/latest 仍 PENDING。
- 2026-11-17 历史全市场缺口、公告级分红事件覆盖、策略成熟队列与 DSR 仍未完成。
