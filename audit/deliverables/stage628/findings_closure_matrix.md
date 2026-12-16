# Stage 6.28 发现闭环矩阵

| 编号 | 修复/交付 | 已实现 | 隔离验证 | 生产生效 | 用户可感知 |
|---|---|---|---|---|---|
| RET-MODEL-01 | 高频伪分配整窗拒绝 + growth 回退 + partial | ✅ | ✅ stage628/CI | ✅ 161626 −2.6597%、720002 −14.5048%，public partial | ✅ 详情/对比数值修正 |
| ETF-DIV-01 | 缩放报价保留供应商确认且合理现金分红 | ✅ | ✅ F94/CI | ✅ 159110 +2.4651%，public primary | ✅ 对比页 2.47% |
| FWD-PARITY-01 | forward._chain 复用生产精确收益 | ✅ | ✅ 真实 008875 分红步 +0.08479% | ✅ 新契约 forward 12.4 | 后台，未建 Gen104 cohort |
| METRIC-REFRESH-01 | changed-only 比较 nav_sig/end_date | ✅ | ✅ CI | ✅ 20 ETF 指标实际 end_date 更新 12-15 | ✅ 详情/对比日期一致 |
| REPORT-BIND-01 | 日报 coverage/metric 绑定自身 context | ✅ | ✅ 626/627/CI | ✅ 新修订 r6 qualified、指标日 12-15 | ✅ 日报不再显示未刷新/unverified |
| CHANGES-API-01 | /rankings/changes 进出/退出/隐藏原因 | ✅ | ✅ 生产 API | ✅ 4 正式/2 重入/7 退出/13 合格未展示；008875 配额 | ✅ 榜单页变化中心 |
| HOME-WORKBENCH-01 | 首页今日研究摘要、正式候选与自选动态 | ✅ | ✅ 生产截图 | ✅ 首屏 4 计数 + 两张真实表 | ✅ 首页显著变化 |
| WATCH-ENHANCE-01 | 自选变化列、快速筛选、单次请求、索引点查 | ✅ | ✅ 生产 API/截图 | ✅ API 22ms、5 行加载完成、仅 1 次请求 | ✅ 不再停在加载中，可直接筛选 |
| VISIBLE-RULE-01 | AGENTS.md 长期规则 | ✅ | — | ✅ 已提交 | 约束后续轮次 |
| HISTORY-GAP-01 | 11-17 全市场断层回补 | ❌ | 待做 | 仍 342 行 | ❌ |
| SNAPSHOT-GUARD-01 | 自动 daily 供应商标签前移 | ❌ | 待做 | 仍 controlled_skip | 自然窗口 PENDING |

## 剩余优先级

1. 历史 11-17 断层与全历史完整性工作台（后台修复 + 前端数据质量页可见）。
2. snapshot_guard 字段语义交叉验证/备用快照，恢复自然 daily。
3. 公告级公司行为证据与 1366 个窗口 conservative fallback 的逐只复核。
4. Gen104/新发布的前瞻 cohort 冻结与成熟跟踪；策略证据仍 RESEARCH_ONLY。
5. 新备份改为更轻量/可靠路径，清理超时残留目录。
