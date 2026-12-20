# Stage 6.36 生产验收日志

时间：Asia/Shanghai；基线 `fundana:1.8.3`（`7588c41`，Gen114）→ `fundana:1.8.4`（`f3053c5`，Gen114 不变）。

| 时间 | 事件 | 证据 |
|---|---|---|
| 15:00–15:12 | 代码实现与定向测试：报价缺口上限、推断分红部分口径、重放费用语义、冻结榜单字段、当前申购分离、PIT 补全披露、策略契约成熟度 | `tests/test_stage636.py` 7 项；273 项定向回归通过（skipped=1） |
| 15:12–15:18 | 本地全量回归 | `python -m unittest discover -s tests -t .` → **2,251 tests OK（skipped=13，305.679s）** |
| 15:18–15:24 | 构建唯一候选镜像 `fundana:1.8.4`（GIT_SHA `f3053c5`，image `sha256:baa15985…`）并跑镜像内全量 | **2,224 tests OK（skipped=13，291.897s）** |
| 15:22 | 只读生产卷金丝雀（端口 8092） | `/healthz` 1.8.4/100 表；`capture_stage636.cjs` 12/12 checks、0 pageerror |
| 15:27 | 更新 `.env` 到 `fundana:1.8.4`/image id，`docker compose up -d api scheduler`；无迁移、无生产数据写入 | api/scheduler healthy；`/healthz` 1.8.4、100 表；scheduler 下次运行 `2026-12-21T07:30:00` |
| 15:28 | 生产验收 capture（8091） | `audit/ui/stage636/deployed/`：**12/12 checks**、3 张 1440/390 截图、0 pageerror |
| 15:28 | 生产事实复核 | Gen114/r3 不变；008146/021569 报价 null+invalid；000032 3.8407%+partial；010803 797 天/限大额/当前可申购；000469 31.13 亿/暂停申购；策略 LEVEL_1_RESEARCH（当前契约成熟 0 / 全库 13） |
| 15:29 | CI（部署提交 `f3053c5`） | run `50595947249` success；artifact `browser-artifacts` 661,744 字节 `sha256:73886f964671a777c5ded59687e8db3921a1512633ec84ba6eded3614e79c96b` |

## 用户可见变化（已上线且可感知）

- **报价证据更诚实**：008146 费用页基础区间回报为「—」，直接显示「持有窗口内没有可用收益」及推断分红原因；000032 显示「部分口径（含推断分红）」。
- **榜单字段回到筛选当时**：010803 榜单/CSV 经理任期 797 天（不再显示 758），申购标签显示筛选时「限大额」，悬停同时给出当前「可申购」；000469 观察榜规模 31.13 亿。
- **策略证据等级如实**：当前公式契约成熟队列 0，等级 `LEVEL_1_RESEARCH`，不再把旧契约 13 个成熟队列当作当前策略证据。

## 已修复但仅后台/数据可见

- `fees.model.quote` 缺口上限从配置传入；`nav_return_evidence=partial`。
- `screen.pit._candidate` 缺档费用语义修复；重放基础门差异从 1,668 降到 1,657（仅余后置持仓原因）。
- `publish/builder.py`、`api/rankings.py`、`api/server.py` 使用冻结 `screen_run_input` 字段并分离当前申购状态。
- `metrics/pit.py` 记录 `filled_periods`/`daily_undefined_rows`，门禁详情明示 26,588 行补全。
- `strategy_evidence.snapshot` 按契约统计成熟队列并保留 `all_matured_*`。

## 未在验收中执行 / 未完成

- 未执行生产数据写入、迁移或发布；Gen114 与 r3 保持不变，未使用 `--force`。
- 2027 官方交易日历未登记；连续 3 个应披露交易日自然调度仍 0/3；隔离恢复启动未完成（全量验包已通过）。
- 压力风险仍用累计净值比；PIT 仍保留最新表补全，仅增加披露；独立供应商可比仍为 0。
- 稳健 95 / 增强 16 只持仓待核、策略 IC/DSR、更早季度巡检与 Q1/Q2 raw_missing 10 仍遗留。
