# Stage 6.30 闭环矩阵

来源：Stage 6.30 计划（榜单 2.0 / 候选真实可见 / 收益尖峰修复 / 自动日更恢复）。

| 编号 | 计划项 | 本轮实现 | 隔离验证 | 生产生效 |
|---|---|---|---|---|
| QUOTA-01 | 双榜独立展示上限，稳健不再被增强数量牵制 | `thresholds.py`：`independent`，`FORMAL_BOARD_TARGETS` 各 50；`gate.board_ratio_stats(mode)` 独立模式 not_available；`test_stage610` 更新、`test_stage630` 复现 coupled 12/1→3/1 vs independent 12/1 | ✅ CI 49852419610 + 本地 2206 tests | ⏳ 策略与发布签名已生效；新 publication 待 12-16 覆盖达标后自然产生 |
| LAYERS-02 | 榜单页直接可见 正式/全部合格/持仓待核/接近门槛 | `api/board_layers.py` + `GET /api/v1/rankings/layers` + `#rank-layers` 分层条 + `renderRankLayer` + `layer=` 深链 | ✅ 生产 28/28；稳健 3/12/9/4/101/623、增强 1/1/0/0/17/66 | ✅ 已上线 |
| WATCH-03 | 增强观察池按真实「仅差一项」与正确列名 | `_enhanced_watch` 过滤 `total−passed==1`；meta 动态 formal_count；`CHECK_CN` 中文；表头「评价年化(1/3年混合)/最大回撤」 | ✅ 生产 36/66 行、10/11、严格七项不足 | ✅ 已上线 |
| RET-SPIKE-04 | 周末异常行（006934/009284）不再制造伪收益 | `window.py` 尖峰检测（同向双突变+回冲）跳过观测 | ✅ `test_stage630` + 独立复算 15.652089/10.771007/14.711921 | ✅ 12.6 生产值一致 |
| RET-DRIFT-05 | 剔除尖峰后 d 仍下降 → 拒绝模型（000465） | 负漂移拒绝 → growth 回退 + `distribution_model_rejected` | ✅ 12.6：18.112832%（原 39.979%） | ✅ 降级证据卡 |
| PEER-06 | 同类分位排除降级/不可比 | `peer_rank` LEFT JOIN comparability + NOT LIKE rejected；返回 excluded | ✅ `test_stage630`；生产 161626 405/排 9、010803 1084/排 4 | ✅ 已上线（详情提示） |
| MARKET-07 | 市场概览同截止日可比 | `market_summary` 取 MAX(end_date)+confirmed+risk+非拒绝+is_comparable；返回 as_of/excluded | ✅ 生产 as_of 12-16，6754，excluded 2195 | ✅ 已上线 |
| THIN-08 | 三年图抽稀保留缺口 | `_thin_path` 保留缺口点及前一点 | ✅ `test_stage630` | ✅ 已上线 |
| FRESH-09 | 净空快照缓存导致 22:50 复用 17:38 空响应 | `collect_nav_snapshot` `allow_cache=False` + 说明 | ✅ 00:32 daily 真实联网写 12-16 NAV 7849 行 | ✅ 已上线 |
| COVER-10 | 12.6 进入新 publication | — | ❌ 12-16 严格覆盖 96.6742%（差 27）→ controlled_skip | ❌ 待 07:30 自然窗口 |
| BACKUP-11 | pre-1.5.0 恢复点 | 清理 22:50 遗留未完成备份 + stale lock；新备份 valid/protected/含 raw | ✅ 4 制品 sha256 与 manifest 一致 | ✅ recovery_point `a2edf20b…` |
| REPORT-12 | 日报计数与真实 daily 绑定 | report_fix r3 绑定 004225 daily + 12.6 counts | ✅ facts 一致 | ✅ 页面可见 |
