# Stage 6.30 生产验收日志

时区 Asia/Shanghai。基线：`fundana:1.4.0`（93b6fcd，Gen104 冻结 12.3）→ `fundana:1.5.0`（c169557）。

## 时间线

| 时间 | 事件 | 证据 |
|---|---|---|
| 12-16 23:45–23:51 | 盘点：线上 1.4.0/Gen104；`audit/deliverables/stage629` 7 个文本文件已入库、两个 ZIP 仅本地 | git ls-remote `ec7c284`；本地 checks 27/27 |
| 23:52:45–00:26:12 | 清理 22:50 旧容器遗留的半成品备份 `20261216T225004-daily`（3.9GB 无 manifest）与 stale lock；建立 `20261216T235245-pre-1.5.0`（`--include-raw`） | manifest valid=true、protected=true、generation 104、10,613,488,525 字节；4 制品 sha256 全匹配；recovery_point `a2edf20b850fd4344cca3d56152100db` |
| 00:05–00:29 | 代码提交 `3b409eb`（独立名额 / 候选分层 / 12.6 / 快照新鲜化 / 观察池 / peer / 市场）→ `538976e` → 镜像 1.5.0（`sha256:3276a0db…`）；CI `49838550224`（3b409eb）成功 | push main；本地全量 2206 tests OK（skipped 13） |
| 00:27–00:29 | 首次部署 `fundana:1.5.0`（image `3276a0db…`），api/scheduler healthy，healthz 1.5.0 | docker ps；healthz |
| 00:29–00:31 | `metrics`（12.6，8,924 只，80,316 行） | comparability refresh：7846 comparable |
| 00:32:10–00:36:46 | manual daily `20261217T003210-daily-07a089`：新快照（真实联网）写 12-16 NAV **7849 行**；context built；覆盖不达标 → controlled_skip | notes：`due_strict_obligation_below_97`，7732/7998=96.6742%（差 27） |
| 00:37–00:42 | `nav-fuse --source dj_nav --as-of 2026-12-16` 补 44 只到期披露基金 110 行（provider_dated） | fusion inserted 110、0 errors；12-16 当日未披露基金 DJ 侧亦无值 |
| 00:42:25–00:46:24 | manual daily `20261217T004225-daily-ce1545`：仍 controlled_skip（strict 96.6742%） | context `fed4a937…` |
| 00:46–00:48 | `tail --as-of 2026-12-15`（12.6，8,924 行，mdd 5,557） | fund_tail_metric |
| 00:49–01:05 | 修复候选分层计数（排除家族/公司折叠 4 只；pending 采用 frozen risk_json；按 trim 示例选家族代表）提交 `1b5a1a1`、`c169557`；重建镜像 `9dcc9b9c…` 并重新部署；CI `49852419610`（c169557）成功 | healthz 1.5.0；layers 稳健 3/12/9/4/101/623、增强 1/1/0/0/17/66 |
| 00:50:49 | report_fix `20261217T005049-report_fix-829083#r3` 绑定 004225 daily、contract 12.6、counts 8924/8027/7378/6925/453 | `/api/v1/report/daily` |
| 01:05–01:12 | 生产 capture：28/28 checks、10 张截图、0 pageerror | `audit/ui/stage630/deployed/` |

## 用户可见变化

- 稳健榜 / 增强榜页新增「候选分层」条：**正式入选 3 · 全部合格候选 12 · 持仓待核 101 · 接近门槛 623**（增强榜 1 / 1 / 17 / 66）；点击即见 12 只合格（9 只标「合格未展示」及原因）、101/17 只持仓待核（待核项目中文、披露范围、有效覆盖、报告期）、623/66 只仅差一项（原因中文）。
- 增强观察池：显示 36 / 66 只真实「仅差一项」（10/11），说明改为「正式榜当前 1 只」，列名纠正为「评价年化(1/3年混合)/最大回撤」。
- 006934 5 年、009284 3/5 年收益修正为与公开分红逐笔复算一致；000465 5 年从 39.98% 修正为 18.11% 并标「降级」。
- 详情页同类分位提示「已排除 N 只收益降级/不可比样本」；市场概览同日可比（6,754 只）。

## 未完成与风险

- 12-16 严格到期覆盖 96.6742%（差 27 只）→ 12.6 尚未进入新 publication；正式榜仍 Gen104（3+1）；07:30 自然窗口是下一次机会。
- 000465 仍为 growth 降级近似；010803 等分红仍为未公告推断（部分口径）；159110 事件 0.9984 派生值。
- 11-17 其余缺口未批量修复；新契约 forward cohort 未建立；策略 IC/DSR 仍 RESEARCH_ONLY；变化中心默认视图仍在榜单主体上方。
