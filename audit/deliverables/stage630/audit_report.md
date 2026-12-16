# Stage 6.30 审计与交付报告 — 榜单候选分层、双榜独立名额、收益尖峰修复与自然快照恢复

- 部署版本：`1.5.0`；镜像 `fundana:1.5.0`，image `sha256:9dcc9b9c2f1119c0b770f8964ed66bd0008c4c6ba2b1936acf7d5f18cba76cf6`
- 部署提交：`c169557a06b317af93df23bc2401354acb4a625c`（`ec7c284..c169557`：`3b409eb` 功能 → `538976e` → `1b5a1a1` → `c169557`）
- CI：`49852419610`（backend / browser / frontend-static 成功；image 两 job 默认手动跳过）；前序 `49838550224`（3b409eb）成功
- 当前指标契约：`fundana-risk-2026.12.6`（tail `fundana-tail-2026.12.6`，forward `forward-observe-2026.12.6`）
- 当前正式发布：Gen104 `31882e6c…`（冻结 `fundana-risk-2026.12.3`）——12.6 尚未进入新 publication（见第 5 节）
- 恢复点：`backups/20261216T235245-pre-1.5.0`（Gen104，valid/protected，10,613,488,525 字节，recovery_point `a2edf20b850fd4344cca3d56152100db`）
- 生产验收：28/28 检查通过、10 张截图、0 pageerror（`audit/ui/stage630/deployed/`）

## 1. 执行总览

| 计划项（Stage 6.30） | 状态 | 生产证据 |
|---|---|---|
| 双榜独立展示上限 | ✅ 代码与策略上线 | `FORMAL_BOARD_QUOTA_MODE=independent`，稳健/增强各 50；`board_ratio` 在独立模式 not_applicable；下次成功发布生效 |
| `GET /api/v1/rankings/layers` + 榜单页「候选分层」 | ✅ 上线 | 稳健：正式 3 / 全部合格 12 / 未展示 9 / 折叠 4 / 持仓待核 101 / 接近门槛 623；增强：1 / 1 / 0 / 0 / 17 / 66 |
| 增强观察池真实性 | ✅ 上线 | 由写死 `<6` 改为 `checks_total − checks_passed == 1`：显示 36 / **66**（原 417）；说明改为「正式榜当前 1 只」；列名改为评价年化(1/3年混合)/最大回撤；`strict_overlay` 中文化 |
| 收益尖峰脏行修复（12.6） | ✅ 上线 | 006934 5 年 19.1925%→**15.652089%**、009284 3/5 年 **10.771007%/14.711921%**（与公开分红逐笔复算一致）；000465 5 年 39.979%→18.112832%（降级，不再 178 次伪分配） |
| 同类分位排除降级/不可比 | ✅ 上线 | 161626 分位母体 405（排除 9）；010803 1084（排除 4）；basis 标 `comparable` |
| 市场概览同截止日可比 | ✅ 上线 | as_of 2026-12-16，n_metric 6754，excluded 2195，distribution 计数和 = n_metric |
| 三年图抽稀保留缺口 | ✅ 上线 | `_thin_path` 保留 `missing_trade_days>0` 的点及其前一点；单测覆盖 |
| 自然快照新鲜获取 | ✅ 上线 | `collect_nav_snapshot` `allow_cache=False`；00:32 daily 真实联网写 12-16 NAV **7849 行**（此前 22:50 复用 17:38 空快照） |
| 12.6 通过合格 daily 发布 | ❌ 未完成 | 12-16 严格到期覆盖 7732/7998=**96.6742% < 97%**（差 27 只）→ `controlled_skip`（真实覆盖门，未降门槛） |
| 正式榜候选从 3 变 12 | ⏳ 待发布 | 候选分层已展示 12 只合格（3 正式 + 9 合格未展示）；独立名额待下一次成功发布（预计 07:30 自然窗口） |

## 2. 榜单机制整改

- 根因（上轮审计确认）：`coupled` 模式用 `较小榜 ≥ 25%` 反向压制稳健榜，增强 1 只 → 稳健 12 只合格只展示 3 只；另有 118 只 L8H（101 稳健 + 17 增强）与 623/66 只仅差一项被藏在诊断页。
- 独立名额：`thresholds.FORMAL_BOARD_QUOTA_MODE="independent"`、`FORMAL_BOARD_TARGETS={bond_stable:50, bond_enhanced:50}`；`gate.board_ratio_stats` 增加 `mode` 参数，独立模式返回 not_applicable；`daily` 发布签名本就含 `quota_mode`/`board_targets`，政策切换会产生新 publication。
- 候选分层 API（`board_layers.board_layers`）：只读读最新 committed publication 的 `screen_decision`/`screen_run_input`/`screen_pick`：
  - `formal`：screen_pick；
  - `qualified`：formal + 去重折叠（同家族代表 / 每公司 2 只）后仅受展示名额未展示的候选（`qualified_hidden`）；
  - `dedupe_excluded`：通过全部门但按家族/公司折叠掉的份额（稳健 4：003268/019369/018137 同家族、008783 公司上限）；
  - `holdings_pending`：停在 L8H、`risk_json.holdings_eligibility` 证据 unknown（稳健 101 / 增强 17），带 scope、有效覆盖率、报告期与待核项目中文说明；
  - `near_miss`：恰好差一项（增强 L6E 66；稳健 L6C/L7/L8 单原因 623），原因中文。
- 前端：`#rank-layers` 分层条（正式入选 / 全部合格候选 / 持仓待核 / 接近门槛 按钮带计数），`layer=` 深链；分层视图隐藏变化中心避免下推；每行对比/自选。
- 增强观察池：`_enhanced_watch` 过滤 `total - passed == 1`；meta 动态给 formal_count 与 generation；`CHECK_CN` 扩展 `strict_overlay/history_3y/scale_pit/fee`，各研究表头「评价年化(1/3年混合)/最大回撤」。

## 3. 收益 12.6（尖峰与反向漂移）

- 机制（`window._return_series_precise`）：
  1. **孤立分配尖峰**：`d=acc−unit` 相对前后两侧都突变且近似完全回冲（同向、幅度接近）→ 跳过该观测，跨缺口用单位净值/事件还原。修复 006934（2022-01-16 周日：unit 1.078/acc 1.16）与 009284（2024-02-25 周日：unit 1.0/acc 1.0）。
  2. **反向漂移拒绝**：剔除尖峰后 `d` 仍出现下降（加法累计分红模型下不可能）→ 整窗拒绝、退回 growth 并标 `distribution_model_rejected`。修复 000465（定期支付 178 次伪分配 → 5 年 39.979% → 18.112832%，降级）。
- 12.6 在 metrics 首次全量重算（00:29，as_of 2026-12-15）：80,316 行 / 8,924 只；1 年实际截止同日 6,925；降级窗口 521 条 / 115 只。00:32 daily 写入 12-16 NAV 后 12.6 刷新为 80,559 行 / 8,951 只，1 年截止 2026-12-16 6,754 只有效、触发拒绝 526 条 / 115 只（12.5 为 206/33）。
- 样本（as_of 12-15 12.6，独立复算）：006934 5 年 15.652089、009284 3/5 年 10.771007/14.711921、010803 3/5 年 10.016401/16.041737、472007 5 年 17.248167、008875 5 年 15.942084、161626 −2.65974、720002 −14.504751、159110 2.465098、013835 三周期 unconfirmed。
- 当日（12-16，00:32 daily 之后）API 当前值：006934 5 年 15.672934、009284 3/5 年 10.706455/14.62246、000465 5 年 17.99472（降级）、010803 3 年 9.88614、161626 −2.464434。

## 4. 可比性与展示

- `peer_rank`：LEFT JOIN `fund_metric_comparability`（同契约/同 as_of）+ 排除 `distribution_model_rejected`；返回 `excluded`；详情页提示「已排除 N 只收益降级/不可比样本」。生产：161626 母体 405（排除 9）、010803 1084（排除 4）。
- `market_summary`：只取 `MAX(end_date)`、confirmed、risk_estimable、非拒绝、`is_comparable`；返回 `as_of/excluded/unfiltered`。生产：as_of 2026-12-16，n_metric 6754，excluded 2195（含截止日更早/不可比/降级），unfiltered 8949；中位年化 2.201%，正收益 87.79%，分布计数和 6754。
- `_thin_path`：抽稀保留缺口标记点及其前一点（三年图 11-17 缺口不再消失）。

## 5. 自然日更与覆盖门

- 快照：`collect_nav_snapshot` 不再用 6h TTL 缓存（强制真实请求）。00:32 的 daily 拉取到 showday `["2026-12-16","2026-12-15"]` 且当日值完整 → 写 12-16 NAV **7,849 行**（date_evidence/source 分布：change/em_b1 6,257、change/em_pzd 6、provider_dated/em_b1 1,570、provider_dated/em_pzd 2、flat_unproven/em_b1 10、无证据/em_pzd 4）。
- 覆盖：12-16 `should_disclose` 池 8756；全量覆盖 7847/8756=89.62%（≥88% pass）；严格到期 7732/7998=**96.6742% < 97%**，差 27 只 → `controlled_skip / coverage_below_publish_threshold`（00:32 与 00:42 两次）。
- 缺口补采尝试：`nav-fuse --source dj_nav --as-of 2026-12-16` 补 44 只到期披露基金 110 行（provider_dated，含历史缺失），但 12-16 当日未披露的 670 只 DJ 侧同样没有当日净值；严格覆盖未变，如实保留阻断。
- 结论：自动日更阻塞点已从「缓存复用空快照」前移到「真实的当日披露覆盖不足 97%」。预计 12-17 白天披露补齐后，07:30 自然窗口可首次在 12.6 + 独立名额下发布（Gen105）。本轮**未降低任何门槛、未 force 发布**。
- 日报：自然 daily 生成报告；另以 `report_fix` 生成 `20261217T005049-report_fix-829083#r3`（data_update，绑定真实 daily `20261217T004225-daily-ce1545`、contract 12.6、counts 8,924/8,027/7,378/6,925/453）。

## 6. 备份与部署

- 清理 22:50 旧容器遗留的未完成备份 `20261216T225004-daily`（无 manifest，3.9GB 半成品）与其 stale lock 后，成功建立 `20261216T235245-pre-1.5.0`：created 00:26:12，generation 104，valid=true，protected=true，含 raw，10,613,488,525 字节；4 个制品 sha256 与 manifest 逐一匹配（fundana.db `7c51b920…`、reports `3cf020b4…`、raw `2e01fdd5…`、state `7653bd12…`）；recovery_point 已登记并 verified。
- 镜像 `fundana:1.5.0` 由 `c169557` 构建（DOCKER_BUILDKIT=0），部署后 api/scheduler healthy，`/api/v1/healthz` code_version 1.5.0。
- 运行：`metrics`（12.6，8,924→每日后 8,951）、`tail`（12.6，8,924 行，mdd 5,557）、两次 manual daily（均 controlled_skip）、nav-fuse 3 次成功（44 只 110 行 + dry-run 若干）。

## 7. 生产验收（28/28）

`audit/ui/stage630/deployed/checks.json`：28 项全部通过，10 张截图，0 pageerror。覆盖：
- 1.5.0 healthz；分层计数一致；稳健合格-正式差=未展示 9 且原因齐全；独立政策 + cap 50；增强分层 formal≥1、pending 17、near 66；pending 原因 `holdings_unknown`；增强 near_miss 原因文字。
- 增强观察池：行均 `total−passed==1`、66 条、note 含「正式榜当前 1 只」、无「为 0 只」。
- 收益：006934 5 年非降级（12–20%）、009284 3/5 年非降级、000465 5 年降级（13–23%）、010803/008875/161626/159110 区间保持。
- peer 排除（161626/010803 excluded≥1 且 basis comparable）；market 同截止日/排除/分布和一致；report 12.6 计数。
- 浏览器：首页工作台；稳健榜分层条 4 按钮、合格候选 12 行、持仓待核 101 行（含持仓证据不足文字）、接近门槛可达；增强榜正式 1 行、持仓待核 17 行；增强观察池文字与列名；006934/000465 证据卡；报告页；移动端 390 分层无溢出。

截图：overview-1440、rankings-stable-formal-1440、rankings-stable-qualified-1440、rankings-stable-pending-1440、rankings-enhanced-pending-1440、enhanced-watch-1440、fund-006934-evidence-1440、fund-000465-evidence-1440、report-daily-1440、rankings-mobile-390。

## 8. 未完成与风险（诚实清单）

1. **12.6 尚未进入正式发布**：Gen104 仍冻结 12.3；正式榜仍 3+1。下一次成功 daily（预计 12-17 07:30）会把 12.6 与独立名额一起冻结为 Gen105；在此之前榜单页的「全部合格候选 12」来自候选分层而非正式榜。
2. **12-16 到期覆盖 96.67%（差 27 只）**：被真实门禁阻断；如需提前发布只能在数据补齐后自然通过，不得 force。
3. **000465 仍为降级近似**：growth 回退 18.11%（12-16 为 17.99%），不代表定期支付份额折算后的精确收益，证据卡标「降级」。
4. 010803/472007/008875/006934/009284 的分红仍为未公告推断（部分口径）；159110 事件金额 0.9984 为派生值。
5. 11-17 其余缺口（约 7,177 只候选、八榜 108 只）未批量修复；010803 等 6 只重点已修。
6. 新契约 forward cohort 仍未建立（publication_hold 字段在 daily 早退时出现），策略 IC/DSR 仍 RESEARCH_ONLY。
7. 榜单页面变化中心仍在默认视图占据首屏较大空间（仅在候选分层视图隐藏）；布局重构列入 6.31。
8. `fund_metric` 多契约共存（12.3–12.6 各 8 万行），未执行 `prune-contracts --apply`。
