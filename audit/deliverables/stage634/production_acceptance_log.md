# Stage 6.34 生产验收日志

时间：Asia/Shanghai；基线 `fundana:1.8.1`（`f222997`，Gen113）→ `fundana:1.8.2`（`7b8e067`，Gen114）。详细事实见 `production_facts_stage634.json`。

| 时间 | 事件 | 证据 |
|---|---|---|
| 11:04–11:11 | 构建唯一候选镜像 `fundana:1.8.2`（GIT_SHA `7b8e067`，image `sha256:c0bb6ad1…`）并在镜像内跑全量回归 | 2,210 tests OK（skipped=13，297.172s）；标签校验 `7b8e067` / `1.8.2` |
| 11:12:03 | 更新 `.env` 到 `fundana:1.8.2`，`docker compose up -d api scheduler`；scheduler 启动后检测到距上次备份 35.6h，自动触发周末周期备份（新轮换参数 `--keep-daily 1 --keep-weekly 0 --include-raw`） | healthz `code_version=1.8.2`、100 表；容器 healthy（备份进行中 scheduler health 待完成） |
| 11:12–11:53 | 自动周期备份 `20261220T111203-periodic` 完成（elapsed 2,469.4s）；新轮换先落 manifest，`pruned` 清理两份旧日常包（`20261218T230009-daily`、`20261218T073421-daily`） | 备份目录只剩 1 份；manifest valid、includes_raw、Gen113 快照、quick_check=ok、consistency 通过；scheduler heartbeat last_backup_exit=0 且恢复 healthy |
| 11:54 | 对唯一恢复点执行 `backup.protect` + `guards.record(kind=protected)` | `backups/20261220T111203-periodic` 带 PROTECTED 标记；`recovery_point` point_id `df57dca4…`、protected=1、includes_raw=1；`select_recovery_point(CRITICAL)` 命中 |
| 11:57 | 受控修复指标：`repair-metrics --as-of 2026-12-18 --codes 009615,003167 --contract fundana-risk-2026.12.6` | archived=18、recomputed=2、failed=0；009615 365d 6.0024%→3.2573%、730d 6.9324%→4.1631%、1095d 10.2028%→7.3489%；003167 730d 6.5358%→4.0388%、1095d 10.8660%→8.2675%；tail 两只重算；comparability 刷新 9,002 行 |
| 11:57:32–11:57:40 | 受控重筛 `stage634/rescreen.py`（business_date 2026-12-18） | rescreen `20261220T115732-rescreen-f18cbf` → screen `20261220T115740-screen-dd3f5c`；context `f401261f…`；cross batch `daily-4caab74b1895f032` 17,239 行；formal 14 / published 11 / 八榜 stable 9/enhanced 2/core 2/core10 1/long 1/watch 88/locked 9/rookie 30 |
| 11:59:25 | 正常门禁发布 `publish --run-id 20261220T115740-screen-dd3f5c`（未用 `--force`） | **Gen114** `02ee93f81c644b20b1803f9f681727cc`；0 block / 4 warn（validation_cross_source、valuation_unavailable、stale_publication、dsr_skill）；`validation_hard_block` 同日可比 8,448 行 0 不一致；`validation_formal_target` 11/11；`validation_date_alignment` 疑似 1 / 无法定位 214 / 占 2.46%；`coverage_policy` 严格到期 8,351/8,486=98.41%（普通到期 8,351/8,429 仅对照）；tracker entered 0 / held 11 / returned 0 / exited 2，superseded Gen113 |
| 11:59:33 | 生成绑定 Gen114 的日报 | `manual-2026-12-20T11:59:33+08:00#r3`（`formal_publication`，business_date 2026-12-18，screen `dd3f5c`，context `f401261f…`；指标 8,528/8,008/7,377/7,354/23；覆盖证据构成 8,351/0/0/78） |
| 11:59–12:00 | 生产验收 capture（最终部署） | `audit/ui/stage634/deployed/`：**28/28 checks**、9 张 1440/390 截图、0 pageerror；含分层切换状态同步、排序标签与指标截止日、成本构成、成本对比/报价/榜单一致性、备份有界（1 个 PROTECTED 包） |
| 12:02 | CI（部署提交 `7b8e067`） | run `50573648131` success：backend / browser / frontend-static-verified success；image/image-verify 默认 skipped；artifact `browser-artifacts` 651,297 字节 digest `sha256:23fdb9c9…` |
| 12:05 | 本地全量回归 | `python -m unittest discover -s tests -t .` → **2,237 tests OK（skipped=13，304.990s）** |
| 12:06 | CI（文档提交 `797f6c2`） | run `50578987877` success；artifact `browser-artifacts` 651,300 字节 digest `sha256:cdeb6f78…` |
| 12:07 | Tag 与 Release | tag `v1.8.2` annotated object `54398544…` peeled `7b8e067`；Release `v1.8.2` prerelease 已发布；交付物 `audit/deliverables/stage634/` |

## 用户可见变化（已上线且可感知）

- **稳健榜研究候选/持仓待核**：切换分层后按钮、说明与列表同步；列表顶部显示当前排序指标、实际指标截止日；成本显示「持续费 + 申购费」构成或「成本待确认（缺申购费档）」。
- **收益修正**：009615 近一年收益从虚高的 6.00% 回到 3.26%，正式榜单 Gen114 按修正后指标发布。
- **成本一致性**：对比页 022842 365 天成本 1.03%、010803 0.46%，010053 不再显示被固定 1000 元费档污染的负收益；榜单/详情/对比使用同一 1 万元档口径。
- **日报/门禁**：严格到期 98.41% 与普通到期 99.07% 分开标注；日期诊断如实显示疑似错位 1 / 无法定位 214。

## 已修复但仅后台/数据可见

- 分红事件同日同金额多来源去重（保留双源证据，收益只计一次）；`fund_metric`/`fund_metric_daily` 重算 2 只；tail 重算。
- 备份先 manifest 后轮换、失败包上限 1、手动 retention 计划不保留无效包挤掉有效包；周末备份独立到期；备份失败 600s 退避。
- `validate.cross.summarize` 诊断完整；`coverage_policy` strict 读数；研究 API 透传 `metric_end_date`/费用字段。

## 未在验收中执行 / 未完成

- 未用 `publish --force`；Gen114 经正常门禁发布，历史 Gen113 保留不可变。
- 连续 3 个应披露交易日自然调度验收仍未完成（本轮 12-20 为周日，自动调度只触发周期备份，未跑 daily）。
- 稳健 95 / 增强 16 只持仓待核；完整组合/发行人集中度/评级/精确久期/历史逐日限购仍不可得；策略消融仍 `RESEARCH_ONLY`。
- 更早季度巡检、Q1/Q2 `raw_missing=10`、10GB `backup --verify` 超时与多契约清理仍遗留。
