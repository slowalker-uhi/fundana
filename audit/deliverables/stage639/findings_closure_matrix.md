# Stage 6.39 闭环矩阵

| 编号 | 问题 / 目标 | 处理 | 验证 | 状态 |
|---|---|---|---|---|
| DYN-FEE-01 | v1 从已计提持续费的 NAV 收益再扣持续费，并用费率近似相减，导致同风格中位方向反转 | `dynamic_enhanced.py` 升级 v2：净收益使用 `fees.model.net_return_decimal` 的真实 1 万/365 日申购赎回现金流；持续费只展示不二次扣；缺费记 `missing_fee` | `test_stage639.py`；Gen118 中位：二级 +0.2585%、一级 +2.1385%、转债 −0.7516%；生产 API/页面 17/17 | **CLOSED（生产只读展示）** |
| DYN-CHAIN-02 | 四段窗口直接读当前累计净值、缺时混用单位净值；事件未按可见时间过滤 | `_economic_chain` 用 `metrics.window`/`totalreturn` 同一事件复权链计算 365 日/回撤/四窗口；`load_events(as_of=...)` 按 `available_at` 截断；缺窗口/未确认不评分 | `test_stage639.py`；Gen118 缺窗口 5、缺费 27；窗口证据随候选返回 | **CLOSED（当前运行 as_of 截断）；逐字段严格 PIT 影子 OPEN** |
| DYN-GATE-03 | v1 未把原 3 年历史、绝对回撤、`hold_block`/`holdings_no_data` 作为独立硬门；风险与持仓重叠被首因掩盖 | v2 在业绩线后独立执行 history_3y、scale_pit、绝对回撤 8%/8%/5%、经理、风险、持仓资格；违规优先标注并记录 `risk_holdings_overlap_violation`；`holdings_no_data` 不冒充合格；折叠前记录合格数 | Gen118：历史阻断 87、绝对回撤阻断 55、经理阻断 81、风险阻断 6、待核 188、无数据 0、折叠前合格 5、研究候选 4；016670 绝对回撤阻断、024095 历史阻断；`test_stage639.py` | **CLOSED（研究视图）** |
| PIT-04 | `metrics.pit` 的 snapshot 模式仍会从最新表补全，无法证明当时可见 | 新增 `resolve(mode="strict", decision_at=...)`：只接受决策时刻前原始行；补全仅在 `computed_at <= decision_at` 时记为可证；事后行计入 `posthoc_unavailable_rows` | `test_stage639.py::StrictPitTest`；未做全库逐字段影子回放 | **PARTIAL（路径已实现；全库影子验算 OPEN）** |
| UI-05 | 基金名/详情链接把 `&run_id=` 拼在路径，点击基金名“未找到基金”；动态证据打开正式旧规则卡 | `web/app.js` 统一查询参数；新增 `showDynamicEvidence` 独立弹窗（费用/收益链/四窗口/硬门/动态线）；动态行区分「研究证据」「正式证据」；`loadRankings` 请求序号防旧响应覆盖计数 | `capture_stage639.cjs` 17/17：基金名深链进入详情、动态/正式证据分离、计数与行数一致、390 首屏候选行 | **CLOSED（生产生效）** |
| REL-06 | 版本、镜像、CI、tag、Release 与交付可追溯 | 版本 1.8.7；镜像 `fundana:1.8.7` sha256:8b23d1c6…；提交 51d462f；CI 50940578887 success；artifact 655,502 字节 digest 3ccde23a… | 本地 2,278 OK；镜像 2,251 OK；17/17 验收；`verify --db` 170 文件 ok | **CLOSED（生产生效）** |
