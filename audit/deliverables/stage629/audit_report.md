# Stage 6.29 审计与交付报告 — 收益依据可核验、榜单排序一致、研究流程联动

- 部署版本：`1.4.0`；镜像 `fundana:1.4.0`，image `sha256:59295c27d73269c33488ac1f625a49973d5788a5858c5d27ce1552e3abeb3246`
- 部署提交：`93b6fcd5be7378df1dec7ea40a814c3ee9b1ee64`；CI `49825648746`（backend / browser / frontend-static 成功；image 两 job 按默认手动关闭跳过）
- 当前指标契约：`fundana-risk-2026.12.5`（tail `fundana-tail-2026.12.5`，forward `forward-observe-2026.12.5`）
- 当前正式发布：Gen104 `31882e6c…`（冻结契约 `fundana-risk-2026.12.3`，未因本轮变更而改写）
- 恢复点：`backups/20261216T215559-pre-1.4.0`（Gen104，valid、protected、含 raw，10,543,663,499 字节，recovery_point `4b7cb6dac8798c860462d4359cc3e549`）
- 生产验收：27 项检查全部通过、10 张生产截图、0 pageerror（`audit/ui/stage629/deployed/`）

## 1. 本轮计划执行总览

| 计划项 | 状态 | 生产证据 |
|---|---|---|
| 收益模型回归修复（真实分红基金长周期被误拒） | ✅ 已上线 | 010803 3/5 年 10.0164%/16.0417%、472007 5 年 17.2482%、008875 3/5 年 10.0033%/15.9421%，与公开分红逐笔复算一致 |
| 161626/720002 保持降级不回归 | ✅ 已上线 | −2.6597% / −14.5048%，证据卡显示「降级」 |
| 榜单排序/分页与发布快照一致 | ✅ 已上线 | 观察榜按 1 年收益降序：000465（8.81%）第 1 行，99 行 0 逆序；CSV 首行 000465 |
| 基金详情「收益依据与数据可信度」 | ✅ 已上线 | `/api/v1/funds/<code>.return_basis_card` + 详情页卡片（周期/依据/证据状态/事件/缺口） |
| 首页摘要直达筛选 | ✅ 已上线 | 点击「本期退出 7」→ `#/rankings?change=exited`，自动展开 7 行；「合格但未展示 13」→ 13 行 |
| 榜单变化中心分类筛选 + 对比/自选操作 | ✅ 已上线 | 全部变化/正式入选/重新入榜/本期退出/合格未展示 五个筛选按钮 + 操作列 |
| 自选快捷筛选与 CSV 导出联动 + 刷新保持 | ✅ 已上线 | 页面「本期有变化 1」→ 1 行、刷新后仍 1 行；CSV `quick=changed|formal|unavailable` = 1/1/1，全部 5 |
| 跟踪榜区分首次/回归 | ✅ 已上线 | 472007、010803 显示「回归」而非「首次」 |
| 历史缺口修复（正式榜与自选重点基金） | ✅ 已上线 | 6 只 × 2026-11-17 + 019161 2023-10-11，共 7 行，独立来源 dj_nav，`provider_dated`；11-17 全市场 342→348 |
| 日报真实运行身份与有效指标计数 | ✅ 已上线 | r9：daily=`20261216T225000-daily-1216d5`、修订运行=`20261216T225712-report_fix-a8aab3`；记录 8,924 / 至少一周期有值 8,027 / 近1年有值 7,378 / 近1年实际截止同日 6,925 / 截止更早 453 |
| forward / tail 继承未确认步骤失效合同 | ✅ 已上线 | 013835 主指标/前瞻/尾部均为不出数；7 只基金 tail 全空、completeness 0 |
| Gen104 完整恢复点 | ✅ 已完成 | pre-1.4.0 备份 valid/protected/含 raw，四件制品 sha256 与 manifest 一致 |
| 自然 daily 恢复（snapshot_guard） | ❌ 未完成 | 22:50 自然运行 `20261216T225000-daily-1216d5` controlled_skip（`unverified_snapshot_label` / `insufficient_sample`） |

## 2. 收益真实性修复（P0-01 / P0-02）

### 2.1 根因

`fundana/metrics/window.py::_return_series_precise` 的“高频伪分配整窗拒绝”用
`candidates > max(3, 5% × steps)` 判定模型不成立，而 `steps` 排除了
`_is_constant_acc_scale` 判为“比例恒定”的步。真实分红基金 `acc = unit + 累计分红`，
累计分红累积后 `acc/unit` 比例缓慢变化，大量非除息日被误判为恒定比例，`steps` 只剩
几十步 —— 010803 的 17 次真实分红超过上限 9，被整窗拒绝并回退供应商两位小数增长率，
3/5 年偏差 +8.48 / +15.53 bp；472007 5 年 +56.84 bp；008875 3/5 年 +44.56 / +74.41 bp。

### 2.2 修复（2026.12.5 契约）

- 用「累计分配 d = acc − unit 的漂移占比」判定模型是否成立：真实分红基金 d 仅在除息日阶梯跳升（漂移占比 0.3%–1.4%），伪分配基金 d 几乎每天漂移（78.8%–91.1%）。
- 只对非结构性缩放报价窗口检测（中位 acc/unit ∈ [0.2, 5]），缩放报价基金（159110 等）不受影响。
- 阈值：`steps ≥ 20 且 drift > max(5, 25% × steps)` 才拒绝；实测真实分红基金 0.3%–1.4%，伪分配基金 78.8%–91.1%，区分度充足。
- 契约升 `fundana-risk-2026.12.5`（tail/forward 同步）。

### 2.3 生产结果（as_of 2026-12-15）

| 基金 | 周期 | 修复前(12.4) | 修复后(12.5) | 独立复算 | 证据状态 |
|---|---:|---:|---:|---:|---|
| 010803 | 1年 | 3.571180% | 3.571180% | 3.571180% | 部分口径（3 次未公告分红推断） |
| 010803 | 3年 | 10.101182% | **10.016401%** | 10.016401% | 部分口径（10 次） |
| 010803 | 5年 | 16.196995% | **16.041737%** | 16.041737% | 部分口径（17 次） |
| 472007 | 5年 | 17.816560% | **17.248167%** | 17.248167% | 部分口径（4 次） |
| 008875 | 3年 | 10.448956% | **10.003309%** | 10.003309% | 部分口径（7 次） |
| 008875 | 5年 | 16.686183% | **15.942084%** | 15.942084% | 部分口径（12 次） |
| 161626 | 1年 | −2.659740% | −2.659740% | −2.697640% | 降级（模型拒绝，回退日增长率） |
| 720002 | 1年 | −14.504751% | −14.504751% | −14.520958% | 降级（模型拒绝，回退日增长率） |
| 159110 | 1年 | 2.465098% | 2.465098% | 2.466694%（按每份 1 元） | 主口径（事件 0.9984 元为供应商一致派生值） |
| 013835 | 1/3/5年 | 365 有值、3/5 年空 | 全部 `unconfirmed` 不出数 | — | 未确认（1 步） |

- 触发 `distribution_model_rejected` 的窗口：**3,851 条 / 1,366 只 → 206 条 / 33 只**（下降 94.7%）。
- 12.5 全量：80,316 行 / 8,924 只；近1年实际截止 12-15 有值 6,925 只（与 12.4 同日有效数一致）。
- 四只正式入选基金的一年收益不变，未影响 Gen104 冻结值。

### 2.4 仍存在的口径边界（如实列出）

- 010803/472007/008875 的分红来自 `Δacc−Δnav` 推断（未公告级事件），证据卡标「部分口径」；数值与独立复算一致，但证据等级低于公告确认。
- 161626/720002 回退供应商两位小数日增长率，仍有 3.8 bp / 1.6 bp 舍入差，标「降级」。
- 159110 的事件金额 0.9984 为供应商一致派生值（公开每份 1 元），偏差 0.16 bp，未做公告级修正。
- `peer_rank` 同类分位母体仍未排除 `distribution_model_rejected` 基金（本轮未改动，列入 6.30）。

## 3. 榜单排序与快照一致（P0-03）

- 根因：`server._rankings` 先用实时 `fund_metric` 排序/分页，再 `apply_ranking_rows` 用发布快照覆盖展示值，导致「按一年收益降序、展示 8.81% 的 000465 排第 19 行」且 CSV 同错序。
- 修复：SQL 只按 `p.rank` 取该榜全量（单榜 ≤ 百余只），快照回放后由 `sorting.sort_rows` 按同一白名单排序（NULLS LAST、rank 升序 tiebreak）再分页/导出。
- 生产验证：观察榜 `sort=ret_1y&order=desc` 前 5 为 000465 8.8147 / 006997 7.5290 / 005485 6.3956 / 015315 6.0287 / 015316 5.7613，99 行 0 逆序；CSV 首行 `000465`。
- 同时补齐 `ROW_SQL` 中排序白名单引用但未 SELECT 的 tail 字段（worst180 / worst_day / worst_week / positive_month / max_underwater），Python 排序可用。

## 4. 基金详情「收益依据与数据可信度」

- 新 API 字段：`GET /api/v1/funds/<code>` 返回 `return_basis_card`：
  - `periods[]`：周期、区间累计、年化、回撤、观测数、起止日、`return_basis`/`basis_quality`/`return_evidence`、`status_label`（可核验/部分口径/降级/不出数）、`note`、`reasons`；
  - `events[]`：近 5 年公司行为（除息日、类型、金额/比例、验证状态、来源）；
  - `gaps[]` / `gap_summary`：近一年按交易日历的净值缺口（不含长假）。
- 前端详情页概览新增 `#return-basis-card`：三周期证据表 + 降级/部分口径说明 + 分红拆分事件表 + 近一年缺口。
- 生产实测：010803 卡片显示近3年 +10.02%、近5年 +16.04%、三行「部分口径」及推断次数；161626 三行「降级」并显示「近一年缺口 2026-11-16→2026-11-18 缺 1 个交易日」（该基金 11-17 缺口尚未修复，如实暴露）；013835 3/5 年「不出数」。
- 指标查询同时补出 `return_basis` 等证据列（按实际表结构动态拼列，旧库/测试桩兼容）。

## 5. 首页 → 榜单 → 自选研究流程联动

- 首页研究摘要四个入口改为 `#/rankings?change=formal|returned|exited|hidden`；「我的自选动态」新增「只看有变化 →」`#/watchlist?quick=changed`。
- 榜单变化中心：五个筛选按钮（全部变化 11 / 正式入选 4 / 重新入榜 2 / 本期退出 7 / 合格未展示 13）；筛选结果自动展开对应明细；每行新增「对比」「☆」操作；`setChangeFilter` 同步 URL。
- 真实点击验收：首页「本期退出」→ `#/rankings?change=exited`、7 行、含配额原因；「合格但未展示」→ 13 行。
- 自选：快捷筛选进入 URL（`?quick=`），刷新保持；`exportWatchlistCsv` 带 `quick`；后端 `_watchlist` 支持 `quick=changed|formal|unavailable`，CSV 与页面同口径（5/1/1/1）。
- 跟踪榜：`trkChange(delta,row)` 对 `score_delta == null && appearances > 1` 显示「回归」，472007/010803 不再误显示「首次」。

## 6. 历史缺口修复（2026-11-17）

- 使用受控多源融合 `fundana nav-fuse --source dj_nav`（蛋卷分页历史，独立来源，只填空档，`provider_dated` 证据），run `20261216T223626-nav-fuse-d2eaac`：
  - 6 只重点基金 2026-11-17：000003 0.9190、009615 1.0342、010803 1.0139、019161 1.0725、472007 1.0778、485119 1.5437（与公开 PZD 逐只一致），growth_pct 0.11/0.08/0.17/0.17/0.11/−0.02；
  - 019161 补 2023-10-11（1.0116）；共插入 7 行，0 冲突、0 错误。
- 11-17 全市场净值行数 342 → 348；正式榜 4/4 与自选 3/3 的重点缺口均已补齐。
- 修复后重算：009615 3/5 年 7.4841%/12.8351%、019161 3 年 12.9158%，与含 11-17 的独立复算一致；4 只正式基金 1 年收益不变。
- 说明：剩余 11-17 候选缺口（7,183 只候选，按前后日夹缺筛选）本轮未批量修复，仅处理有明确证据的重点基金；全部历史完整性巡检列入 6.30。

## 7. 日报修复

- `_metric_of_run` 旧签名缺 `cfg`，`cfg.get(...)` 的 `NameError` 被宽泛 except 吞掉，回退到不按契约/周期/有值过滤的计数（8,924 条记录被说成 8,924 只有效指标）。现改为 `_metric_of_run(conn, cfg, result, stages)`，并给出：
  - `record_count` 8,924 · `any_period_count` 8,027 · `one_year_count` 7,378 · `one_year_as_of_count` 6,925 · `one_year_stale_count` 453。
- `_coverage`：明确指定但查不到的 `context_id` 直接返回 `None`，不再回退到「最近一次合格」。
- 报告修订可显式绑定真实业务运行：`result.business_daily_run_id` → `run.daily_run_id` 记录真实 daily，`run.report_run_key` 记录修订运行；MD 与 JSON 同步。
- `_business_status`：controlled_skip 分支优先使用本轮自身 `reason`（如 `unverified_snapshot_label`），不被早退导致的 `coverage_evidence_missing` 覆盖。
- 生产报告链：自然 22:50 运行生成 `20261216T225000-daily-1216d5#r7`（data_update，controlled_skip）；人工修订 `#r8`（22:52）、`#r9`（22:57，最终）绑定真实 daily + 12.5 计数 + 正确阻塞原因。

## 8. forward / tail 口径统一

- `forward._chain` 复用 `_return_series_precise` 时传入窗口对象并继承未确认步骤失效：`unconfirmed_steps > 0` 时返回 `None`，`_observe` 标 `unverifiable` / `unconfirmed_steps_N`，不再产出 matured 数值。
- `tail.compute` 在 `win.unconfirmed_steps > 0` 时返回 `_null`（completeness 0），与主指标一致。
- 生产验证：013835 主指标 365/1095/1825 全部 `unconfirmed` 不出数；7 只基金（002924、013835、016295、019568、019569、020069、020070）tail `mdd_dec` 全为 NULL、completeness 0；forward `_observe(013835, 90d)` 返回 `unverifiable / unconfirmed_steps_1`。

## 9. 恢复点与部署

- 备份 `20261216T215559-pre-1.4.0`：created_at 22:28:08，generation 104，publication `31882e6c…`，valid=true，protected=true，含 raw.tar.gz，total 10,543,663,499 字节；`fundana.db`/`reports.tar.gz`/`raw.tar.gz`/`state.tar.gz` 的 sha256 与 manifest 一致（`backup --verify` 因耗时 >300s 转后台后随容器重建中止，改用 `sha256sum` 逐件核对，全部匹配）。
- 恢复点台账：generation 104、verified=1、protected=1、includes_raw=1。
- 镜像构建：`DOCKER_BUILDKIT=0 docker build --pull=false -f deploy/docker/Dockerfile --build-arg GIT_SHA=93b6fcd… --build-arg BUILD_VERSION=1.4.0` → `fundana:1.4.0` `sha256:59295c27…`；`docker compose up -d api scheduler`，两容器 healthy，`/api/v1/healthz` code_version=1.4.0。
- 全量重算：`fundana metrics`（12.5，8,924 只，含 comparability refresh：comparable 7,846）与 `fundana tail`（12.5，8,924 行，mdd 非空 5,557）。

## 10. 生产验收（27/27）

`audit/ui/stage629/deployed/checks.json`：27 项全部通过，10 张截图，0 pageerror。覆盖：
- 版本 1.4.0；010803/472007/008875 长周期修正；161626 降级；013835 不出数；compare 不变；证据卡字段与 UI；
- 榜单排序单调且首行 000465；CSV 首行 000465；自选 CSV quick 计数；
- 首页「本期退出」真实点击 → 7 行、URL change=exited；「合格但未展示」→ 13 行；
- 基金详情证据卡 UI（010803 部分口径、161626 降级）；
- 自选快捷筛选 → 1 行 472007、刷新保持、恢复全部 5 行；
- 跟踪榜回归；报告页指标计数拆分；移动端 390 无溢出、变化中心可用。

截图：overview-1440、rankings-exited-1440、rankings-watch-sort-1440、fund-010803-evidence-1440、fund-161626-evidence-1440、watchlist-quick-1440、tracker-1440、report-daily-1440、overview-mobile-390、rankings-mobile-390。

## 11. 未完成与风险（诚实清单）

1. **自然 daily 仍被 snapshot_guard 阻断**：22:50 运行 `20261216T225000-daily-1216d5` controlled_skip（showday `["2026-12-16","2026-12-15"]`，verdict unknown / insufficient_sample）。因此 12.5 指标尚未通过正式发布冻结，正式榜仍为 Gen104（冻结 12.3；正式 4 只 1 年数值与 12.5 一致）。
2. **12.5 指标未进入新 publication**：需要在 snapshot_guard 恢复后的合格 daily 中自然发布（不绕过门禁）。
3. **同类分位母体未排除降级模型**：`peer_rank` 仍包含 `distribution_model_rejected` 基金（205/219 只仍被 `fund_metric_comparability` 判可比）。
4. **事件证据仍非公告级**：010803 等分红仍为 `Δacc−Δnav` 推断（部分口径）；159110 金额为派生值 0.9984。
5. **11-17 其余缺口**：全市场 11-17 仅 348 行（约 7,183 只候选缺口未批量修复）；161626 等基金证据卡已如实显示该缺口。
6. **forward cohort / 策略验证**：新契约尚无对应 `forward_cohort`；策略 IC/DSR 仍 RESEARCH_ONLY。
7. **历史契约行**：`fund_metric` 中 12.3/12.4/12.5 三套共存（各 80,316 行），未执行 `prune-contracts --apply`（保留可复现）。

## 12. 状态分类

**已上线且用户可感知**
- 基金详情「收益依据与数据可信度」卡片（周期收益、依据、证据状态、事件、缺口）；
- 010803/472007/008875 等真实分红基金长周期收益修正（详情/对比/分位可见）；
- 观察榜等榜单按展示值正确排序（000465 8.81% 第 1 行）且 CSV 一致；
- 首页四个摘要入口直达筛选结果；榜单变化中心筛选 + 对比/自选操作；
- 自选快捷筛选进 URL、刷新保持、CSV 同口径导出；跟踪榜「回归」；
- 报告页指标计数拆分与真实运行身份。

**已修复但仅后台可见**
- 伪分配检测算法（1,366→33 只）、tail/forward 未确认步骤失效、`_coverage` 缺上下文不回退、`_business_status` 原因优先级；
- Gen104 恢复点（backup pre-1.4.0）与 `dj_nav` 缺口融合（7 行 `provider_dated`）。

**未完成或仍有风险**
- snapshot_guard 自然日更、12.5 新 publication、peer 母体排除降级模型、公告级分红事件、11-17 其余缺口、新契约 forward cohort 与策略验证。
