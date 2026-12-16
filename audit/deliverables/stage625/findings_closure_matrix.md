# Stage 6.25 发现/决策矩阵

> 状态分列实现/隔离验证/生产生效/自然或科学研究；未做保持 PENDING。

| 标签/编号 | 主题 | 本轮状态 | 证据/说明 |
|---|---|---|---|
| REPO-REVIEW-01 | 真实远端、Release、CI、源码审查 | **已实现/已交付（本地导出，外部独立访问未验证）** | remote/local/deployed=18f2a68；v1.1.0 id 484108858；CI 49687842636 五 job；code_review_stage625.zip 323,182B sha 9e6cfeec… |
| FIX-RANK-01 | 详情旧榜位误显示 | **已实现+生产生效** | _fund pick/decision 绑定当前 publication run；472007/013492 未入选 + pick_history；008875 #1；018594 watch 非阻断 |
| EXPORT-01 | 下载与页面不一致 | **已实现+生产生效** | 核心 CSV 16 列含 Gen/publication/日期；全部字段独立；自选 CSV 核心列+指标日；公式注入防护；真实下载 9行/5行验证 |
| COMPARE-01 | 后台经济收益路径对比 | **已实现+生产生效（旧三口径保留对照）** | compare 使用 engine.load_series/build_window/resolve_returns/events；1年 472007 3.20%、013492 2.2036% 与 fund_metric 一致；3M/1Y/3Y/移除可用 |
| DAILY-REPORT-01 | 报告运行身份/8榜 | **已实现+生产生效** | 2026-12-15 报告 daily_run_id 20261215T164717-daily-cfd12f，8 榜含增强0；下载 1,155B |
| DATA-FRESH-01 | 自然日更 | **自然运行已执行；正式发布被真实覆盖阻断** | 12-15 22:50 / 12-16 07:30 两次 controlled_skip；12-15 strict 7730/7991=96.75% 差22；gen103 保持 |
| 严格覆盖分母 | Gen103 7762/7925 vs 重算 | **已复核，无证据表明 Gen103 不合格** | 12-14 当前重算 7770/7986=97.30% 通过；full 7832/8746；旧冻结 7762/7925 保留；163 strict 未覆盖仍跟踪 |
| WATCHLIST-01 | 自选真实管理/导出 | **部分：生产只读+隔离合同测试** | 生产 5 条未改；CSV 核心列/指标日验证；写操作仅既有隔离单元/API 测试（65 项定向通过），未做生产写截图 |
| D159/F148/F149 | 经济事件恢复 | **PENDING（本轮仅复用生产事件链）** | 013835/002924/007616 未新查证；compare 标 proxy/drop quality/warnings |
| D160/D161 | 费用/份额身份 | **PARTIAL/PENDING** | 018594 真实约束核对；472007/013492 仍 L8H holdings_unknown；未系统费用/份额研究 |
| 隔离恢复 F-129 | 一次匹配 restore | **PENDING** | 171439 包 valid 但无 raw、未 rehash；旧 115344 含 raw；未执行 restore |
| D162/自然 3/3 | 稳定晋级 | **PENDING** | 两次自然均合法 skip；自然 3/3=0；policy5 未起算 |
| 旧 F/D 历史 | 155 L8H 等 | **未在本轮推进** | 不因新版本关闭历史研究 |
| 资源清理 | 定向清理 | **PARTIAL** | 测试容器已删；CI 包/工作目录/旧临时 shadow621 待清；未全局 prune |
