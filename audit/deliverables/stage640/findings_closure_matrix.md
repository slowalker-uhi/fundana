# Stage 6.40 发现闭环矩阵

| 编号 | 发现 / 目标 | 本轮处理 | 隔离与生产证据 | 状态 |
|---|---|---|---|---|
| UI-TIER-01 | 八榜/候选分层让用户无法直接获得结论；观察/待核/近门槛混在主入口 | 新单一表现榜 `/#/rankings`；不再生成/展示旧候选分层与派生榜；历史旧发布保留 | UI 18/18：页面无 `#rank-layers`、无“候选分层/持仓待核”文案；711 行单一列表；截图 `performance-ranking-1440/390.png` | **CLOSED（生产生效）** |
| RULE-02 | 旧规则依赖公开 API 无法提供的完整组合/发行人/评级/久期等字段，且门槛重叠 | `performance_v1`：同一截止日三年复权年化、同类中位、同窗回撤上限；固定代表份额；不按外部细节淘汰 | Gen120：8,748 → 2,157 代表 → 711 入选；8 类统计与原因计数；`tests/test_stage640.py` 6 项 | **CLOSED（生产生效）** |
| DATA-03 | 三年窗口/截止日/不可比/场内机构份额混入 | 强制指标截止日等于筛选日、有效年数≥2.9、可比性旗标排除、ETF/LOF/场内代码与机构 T/I 份额排除 | Gen120：指标截止日不一致 148、可比旗标 114、场内 301、机构 582 被排除；生产 API `all_rows_have_numbers` 通过 | **CLOSED（生产生效）** |
| API-04 | 缺少单一名单 API 与详情证据入口 | 新增 `/api/v1/performance/ranking`（分页/搜索/类型/CSV）与 `/api/v1/performance/fund`（规则核对/同类中位/回撤上限） | 生产 API 返回 Gen120/711；CSV 712 行（含表头）与 API 一致；详情 002807 通过；UI 18/18 | **CLOSED（生产生效）** |
| UI-05 | 详情页仍用旧「纯债稳健榜」标签，误导用户 | 按当前 run 契约映射为「债券基金表现榜」与同类名次；旧发布保留原标签 | 详情截图徽章「债券基金表现榜」；`decision.view`/`_fund`/`insights` 兼容映射；本地回归 62+ 通过 | **CLOSED（生产生效）** |
| MOBILE-06 | 390 首屏只看得到标题与筛选，候选行在屏外 | 移动端隐藏类型卡片、压缩摘要、筛选折叠，保留搜索/类型/排序/导出折叠区 | `capture_stage640.cjs` 390 检查通过；`performance-ranking-390.png` 首行完整可见；无横向溢出 | **CLOSED（生产生效）** |
| REPORT-07 | 旧报告模板继续描述八榜/旧规则 | 生产报告改走 `_performance_report`，保留结构契约章节 id；事实数与旧发布分离 | Gen120 发布成功、`verify --db` 739 文件 `ok=true`；报告 schema 校验通过 | **CLOSED（生产生效）** |
| RELEASE-08 | 版本、镜像、备份、CI、tag/Release 需可追溯 | 保护性备份、构建并部署 1.8.8、CI、tag v1.8.8 + pre-release | 恢复点 13,103,531,075 字节 / PROTECTED / raw；image `221974…`；CI `51053756085` success；tag peeled `f74e6e1` | **CLOSED（生产生效）** |
| CORRECT-09 | Gen119 隐藏累计收益字段误做百分数换算 | 修复单位并向前发布 Gen120；不改写 Gen119/Gen118 历史行 | Gen120 API 首位 000047 `total_return_3y_pct=42.5068`（此前 4250.6778 错误值被替代）；Gen119 superseded | **CLOSED（向前替代，历史保留）** |
| TEST-10 | 旧单测与新前端/报告分派 | 增加 `test_stage640.py`；修复配置/标签/旧 board 缺失/报告 row 接口；CI fixture 在 legacy 发布仍走旧视图 | 本地 2,284 OK、镜像 2,257 OK、CI `51053756085` success | **CLOSED** |
| P1B-11 | 策略样本外/前瞻/IC/DSR 未验证 | 本版仅历史表现筛选，不宣称预测能力；证据等级 `LEVEL_1_RESEARCH` | 说明见 `production_facts`、报告/页面；成熟前瞻 0、历史 Rank IC −0.019（CI 含 0） | **OPEN（策略有效性问题，未影响本轮历史表现名单）** |
| DATA-12 | 12 个旧增强待核家族、严格 PIT 逐字段、压力复投扩展、2027 日历、自然 3/3、Windows restore 冒号文件名、Q1/Q2 raw_missing | 本轮不降也不伪造这些数据证据；不将其作为本版用户准入门槛；继续待办 | 见 `next_phase_plan.md`；本轮未改动旧审计数据链 | **OPEN / DEFERRED** |
