# Stage 6.29 发现闭环矩阵

上一轮（Stage 6.28 独立复审）发现 → 本轮处理状态。状态三态：**已实现 / 隔离验证 / 生产生效**。

| 编号 | 发现（Stage 6.28 复审） | 本轮修复 | 已实现 | 隔离验证 | 生产生效 | 用户可感知 |
|---|---|---|---|---|---|---|
| RET-REGRESSION-01 | 伪分配检测分母被比例模型过滤，010803/472007/008875 长周期被误拒 | 改为「d=acc−unit 漂移占比」判定（真实分红 <2%，伪分配 >75%），只对非缩放报价窗口检测；契约 12.5 | ✅ `window.py` | ✅ `test_stage629` 9 项 + 全量回归 + CI 49825648746 | ✅ 010803 10.0164%/16.0417%、472007 17.2482%、008875 10.0033%/15.9421% | ✅ 详情/对比/分位数值修正 |
| RET-SCOPE-02 | 降级窗口 3,851 条 / 1,366 只；主指标仍 `primary/confirmed` 与对比页 partial 分裂 | 新算法下降级窗口 206 条 / 33 只；详情证据卡逐周期展示真实证据状态（部分口径/降级/不出数） | ✅ | ✅ | ✅ 33 只降级；010803「部分口径」、161626「降级」 | ✅ 证据卡 |
| RANK-SORT-03 | 榜单按实时值排序、按快照展示：000465（8.81%）排第 19 行，CSV 同错序 | SQL 取全量 → 快照回放 → `sorting.sort_rows` 排序 → 分页/导出 | ✅ `server.py` `sorting.py` `rankings.py` | ✅ `test_stage629` 排序用例 | ✅ 观察榜 99 行 0 逆序、首行 000465；CSV 首行 000465 | ✅ 榜单/CSV |
| GAP-1117-04 | 11-17 仅 342 行；正式榜 4/4、自选 3/3 夹缺；补采队列 0 | `nav-fuse --source dj_nav` 补 6 只重点基金 11-17 + 019161 2023-10-11，共 7 行 `provider_dated` | ✅ | ✅ 数值与公开 PZD 逐只一致；0 冲突 | ✅ 11-17 342→348；009615/019161 重算一致 | ✅ 证据卡缺口消失（010803/472007/009615/019161） |
| REPORT-IDENTITY-05 | `_metric_of_run` 缺 cfg → NameError 被吞，8,924 记录当有效指标；缺 context 回退最新合格；report_fix 冒充 daily | 传 cfg + 五项计数拆分；缺 context 返回 None；`business_daily_run_id` 绑定真实 daily；blocked_by 优先本轮 reason | ✅ `daily_report.py` | ✅ `test_stage629`、`test_stage626`、全量回归 | ✅ r9：daily=22:50 运行、修订运行独立、计数 8,924/8,027/7,378/6,925/453、阻塞=unverified_snapshot_label | ✅ 报告页 |
| FWD-TAIL-06 | 013835 等未确认步骤主指标不出数，forward 仍 matured、tail 仍有回撤且 completeness=1.0 | `forward._chain` 继承未确认失效；`tail.compute` 返回 null | ✅ `forward.py` `tail.py` | ✅ `test_stage629` | ✅ 013835 三周期 unconfirmed、tail 7 只全空、forward unverifiable | 部分（详情不出数） |
| HOME-LINK-07 | 首页四个摘要都指向 `#/rankings`，无筛选 | 四个入口带 `change=formal|returned|exited|hidden`；变化中心五类筛选 + 对比/自选操作 | ✅ `app.js` | ✅ 浏览器实测点击 | ✅ 7 行退出 / 13 行未展示 | ✅ |
| WATCH-EXPORT-08 | 自选快捷筛选仅客户端，CSV 仍导 5 行；刷新丢筛选 | 快捷筛选进 URL + CSV `quick` 参数 + 后端过滤 | ✅ `server.py` `app.js` | ✅ API + 浏览器刷新 | ✅ 页面/CSV 5/1/1/1，刷新保持 | ✅ |
| TRACKER-09 | 重新入榜显示「首次」 | `trkChange(delta,row)` 按 appearances 区分「回归」 | ✅ `app.js` | ✅ 浏览器 | ✅ 472007/010803「回归」 | ✅ |
| EVIDENCE-CARD-10 | 详情无可信度/收益依据展示 | `return_basis_card` API + 详情页卡片 | ✅ | ✅ `test_stage629` | ✅ 010803/161626/013835 实测 | ✅ |
| BACKUP-11 | 无 Gen104 完整恢复点 | `backup --include-raw --label pre-1.4.0`，valid/protected，sha256 核对一致，recovery_point 已登记 | ✅ | ✅ manifest + sha256sum | ✅ Gen104 恢复点 | 后台 |
| SNAPSHOT-GUARD-12 | 自动 daily 快照标签前移 → controlled_skip | 本轮未修 | ❌ | — | 22:50 仍 controlled_skip | ❌ |
| PEER-DEGRADED-13 | 同类分位母体未排除降级模型（219 只，205 判可比） | 本轮未改（列入 6.30） | ❌ | — | 仍存在 | ❌ |
| EVENTS-14 | 分红事件非公告级（010803 部分口径、159110 0.9984） | 本轮未改（列入 6.30） | ❌ | — | 仍存在 | 已如实标注 |
| GAP-ALL-15 | 11-17 其余 7,183 只候选缺口 | 仅重点 6 只 + 1 行 | 🟡 部分 | — | 348 行 | 证据卡可见缺口 |
| STRATEGY-16 | Gen104 无新契约 forward cohort；IC/DSR 未达线 | 未变 | ❌ | — | 仍 RESEARCH_ONLY | 页面标注 |

## 本轮新发现（生产验收中确认）

| 编号 | 发现 | 处理 |
|---|---|---|
| STATUS-BLOCKED-17 | controlled_skip 早退后 coverage 的 `coverage_evidence_missing` 盖过真实原因 `unverified_snapshot_label` | ✅ 已修 `_business_status` + 测试；r9 生效 |
| VERIFY-SLOW-18 | `backup --verify` 对 10GB 库重跑 quick_check + sha256 超过 300s，且容器重建会中断 exec 会话 | 记录；改用 manifest + `sha256sum` 逐件核对（4/4 一致）；6.30 评估更轻量的 verify 路径 |
| 010803-INFERRED-19 | 010803 卡片显示「部分口径」（17 次未公告分红推断） | 数值已与独立复算一致；升级为公告级事件列入 6.30 |
