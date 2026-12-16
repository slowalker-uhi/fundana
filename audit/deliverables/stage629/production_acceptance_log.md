# Stage 6.29 生产验收日志

时区 Asia/Shanghai。发布基线：`fundana:1.3.0`（dc729b3，Gen104 冻结 12.3）→ `fundana:1.4.0`（93b6fcd）。
发布路径：`2039775`（Stage 6.28 文档）→ `76fdefd`（功能）→ `776f8c1`（版本 1.4.0）→ `93b6fcd`（日报阻塞原因优先级）。

## 时间线

| 时间 | 事件 | 证据 |
|---|---|---|
| 21:55:59–22:28:08 | 部署前备份 `20261216T215559-pre-1.4.0`（`--include-raw`，10,543,663,499 字节） | manifest `valid=true`、`protected=true`、generation 104、publication `31882e6c…`、`db.quick_check=ok`；recovery_point `4b7cb6dac8798c860462d4359cc3e549` verified |
| 22:29–22:34 | 运行 `backup --verify`（对 10GB 库重跑 quick_check + sha256 超过 300s，转后台；随后容器重建中断） | 改用 `sha256sum` 逐件核对：fundana.db `0448ca40…`、reports.tar.gz `bcaef9ae…`、raw.tar.gz `6f5637cd…`、state.tar.gz `c58fb5fb…` 与 manifest 一致（4/4） |
| 22:31–22:34 | 构建并部署 `fundana:1.4.0`（提交 776f8c1，image `a27b3714…`）；`docker compose up -d api scheduler` | 两容器 healthy；`/api/v1/healthz` code_version=1.4.0 |
| 22:36:26 | `nav-fuse --source dj_nav --codes 000003,009615,010803,019161,472007,485119 --as-of 2026-12-15`，run `20261216T223626-nav-fuse-d2eaac` | inserted 7（6 只 11-17 + 019161 2023-10-11），skipped_existing 12070，conflicts 0，errors 0；`date_evidence=provider_dated` |
| 22:37:03–22:39:27 | 全量 `metrics`（契约 `fundana-risk-2026.12.5`，8,924 只）与 `tail`（`fundana-tail-2026.12.5`，8,924 行） | 12.5：80,316 行 / 8,924 只；1 年实际截止 12-15 有值 6,925；comparability comparable 7,846；tail mdd 非空 5,557 |
| 22:39–22:42 | 生产 API 核验 | 010803 3/5 年 10.016401/16.041737；472007 5 年 17.248167；008875 10.003309/15.942084；161626 −2.659740；720002 −14.504751；159110 2.465098；013835 三周期 null/unconfirmed；观察榜 000465 8.8147 第 1、99 行 0 逆序；CSV 首行 000465；watchlist CSV 5/1/1/1 |
| 22:50:00–22:50:03 | 调度器自然 daily `20261216T225000-daily-1216d5` | `controlled_skip`，`unverified_snapshot_label`，verdict=unknown / insufficient_sample，showday `["2026-12-16","2026-12-15"]`；生成报告 `20261216T225000-daily-1216d5#r7`（data_update） |
| 22:52:40 | 人工报告修订 `20261216T225240-report_fix-62be58#r8` | 绑定 daily=22:50 运行 + 12.5 计数；此时阻塞原因仍显示 `coverage_evidence_missing` |
| 22:54 | 首次生产 capture：26/27 | 1 项失败为验收脚本 DOM 选择器（桌面端为表格而非卡片）；修正脚本后重跑 |
| 22:55–22:56 | 修复 `_business_status` 原因优先级（提交 93b6fcd），重建镜像 `fundana:1.4.0` → `sha256:59295c27…`，`docker compose up -d api scheduler` | 两容器 healthy |
| 22:57:12 | 人工报告修订 `20261216T225712-report_fix-a8aab3#r9` | `blocked_by=unverified_snapshot_label`；`run.daily_run_id=20261216T225000-daily-1216d5`、`run.report_run_key=20261216T225712-report_fix-a8aab3`；计数 8,924 / 8,027 / 7,378 / 6,925 / 453 |
| 22:57:23–22:57:39 | 生产 capture 重跑：27/27 通过，10 张截图，0 pageerror | `audit/ui/stage629/deployed/checks.json`、`screenshot_index.json`、`facts.json` |

## 用户可见变化

- 基金详情新增「收益依据与数据可信度」卡片（010803：近1年 +3.57% / 近3年 +10.02% / 近5年 +16.04%，三行「部分口径」及推断次数；161626：三行「降级」；013835：3/5 年「不出数」）。
- 观察榜按近1年收益降序：展示 8.81% 的 000465 排第 1 行（原第 19 行），CSV 同序。
- 首页「本期退出 7」点击 → 自动筛选并展开 7 只退出基金与原因；「合格但未展示 13」→ 13 只；变化中心五个分类按钮 + 每行对比/自选操作。
- 自选「本期有变化 1」→ 仅 472007，刷新保持；CSV 导出与页面一致（5/1/1/1）。
- 跟踪榜 472007、010803 显示「回归」。
- 报告页显示有效指标拆分（记录 8,924 / 至少一周期有值 8,027 / 近1年有值 7,378 / 近1年实际截止同日 6,925 / 截止更早 453）与真实 daily 身份。

## 未完成与风险

- 22:50 自然 daily 仍被 `snapshot_guard` 阻断（`unverified_snapshot_label`），12.5 指标尚未通过新 publication 冻结；正式榜仍为 Gen104（冻结 12.3，正式 4 只 1 年值一致）。
- 降级窗口从 3,851/1,366 只降到 206/33 只；161626/720002 仍 partial 降级。
- 010803/472007/008875 分红为未公告推断（部分口径）；159110 事件金额 0.9984 为派生值。
- 11-17 其余候选缺口（7,183 只筛选口径）未批量修复；11-17 全市场 348 行。
- `peer_rank` 未排除降级模型；新契约 forward cohort 未建立；IC/DSR 仍 RESEARCH_ONLY。
- `backup --verify` 在 10GB 库上耗时过长且受容器重建影响，本轮以 manifest + sha256sum 核对替代。
