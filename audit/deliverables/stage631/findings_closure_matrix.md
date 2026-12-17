# Stage 6.31 闭环矩阵

| 编号 | 上轮审计项 | 本轮实现 | 隔离验证 | 生产生效 |
|---|---|---|---|---|
| HOLD-DATA-01 | 持仓跨季度污染 | `collect.py` 整期替换；`fuse/style.py` 删除该期后重写；`holdings_repair.py` `repair_from_raw`（raw SHA256、按报告期、披露版本追加） | ✅ `tests/test_stage631.py` 3 项；146 只候选/186 期修复 | ✅ 010803 2026Q3 5 行 45.41%；Gen106 |
| STYLE-02 | 110/132 代码前缀误判 | `classify_bond_name` 名称优先、六位交易所代码才用前缀 | ✅ 110209/132380049/132580007/127084.SZ/2128025 断言 | ✅ 014257/015771 纠正为 bond_pure |
| GAP-03 | 目标日 ETF 补采被代码顺序饿死 | `plan_gaps(prefer_etf=True)` + batch 80/cap 120 | ✅ 09:12 daily 补采 53 只 ETF | ✅ 严格 97.3368%、全量 90.2238%，Gen105/106 |
| PUB-04 | 12.6 + 独立名额未进入正式发布 | 目标日补采 + 门禁自然通过后发布 | ✅ `publication_gate` 全部通过 | ✅ Gen106 `2b9a08ee…`，独立模式 cap 50 |
| LAYER-05 | 旧发布 coupled 误显示独立 50 | `board_layers` 读 `publication_gate` 冻结模式 | ✅ Gen104 显示 coupled；Gen106 显示 independent | ✅ API/页面一致 |
| VIOL-06 | 已知超限显示为持仓待核 | `holdings_violation` 独立列表/计数/按钮 | ✅ 017509、002807 在超限层，不在待核层 | ✅ 稳健超限 2、待核 102 |
| UI-07 | 主表在变化中心下方、切榜 URL 不同步、分层 CSV 错 | 主表上移；`setBoard` 同步 URL/清 layer；分层 CSV 导出 | ✅ 19/19 检查；首行 `rowTop < changesTop` | ✅ 截图 `rankings-stable-formal-1440.png` 等 |
| REPORT-08 | 日报需绑定真实 daily | Gen106 报告 `#r7` 绑定 daily/screen/context | ✅ facts 核对 | ✅ 报告页可见 |
| BACKUP-09 | 生产写入前恢复点 | `backup --include-raw` | ✅ valid/protected/raw，7 制品 sha256 | ✅ recovery_point `2182752883f34ae6d2799f60ffa16182` |
| LIMIT-10 | 增强榜证据来源 | 仅修复污染，未降门槛 | ❌ 15 只持仓待核、0 只正式 | ⏳ 下一阶段新增合同/完整持仓来源 |
