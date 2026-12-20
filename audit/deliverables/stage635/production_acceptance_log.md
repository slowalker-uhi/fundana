# Stage 6.35 生产验收日志

时间：Asia/Shanghai；基线 `fundana:1.8.2`（`7b8e067`，Gen114）→ `fundana:1.8.3`（`7588c41`，Gen114 不变）。

| 时间 | 事件 | 证据 |
|---|---|---|
| 13:05–13:12 | 代码实现与定向测试：报价经济收益链、自选真实成本、覆盖文案、窄屏卡片、备份失败退避 | `tests/test_stage635.py` 7 项；`tests.test_fee`、`tests.test_stage621_watchlist`、`tests.test_holding_cost`、`tests.test_stage634`、`tests.test_stage612`、`tests.test_batch_e`、`tests.test_docker_scheduler` 回归 |
| 13:12–13:17 | 本地全量回归 | `python -m unittest discover -s tests -t .` → **2,244 tests OK（skipped=13，298.400s）** |
| 13:14–13:19 | 首个候选镜像 `fundana:1.8.3`（GIT_SHA `4cb91c7`）内全量 | **2,217 tests OK（skipped=13，294.472s）** |
| 13:22 | 只读生产卷金丝雀启动（`fundana:1.8.3`，端口 8092，`fundana-var`/`fundana-reports` 只读） | `/healthz` → `code_version=1.8.3`、100 表；`capture_stage635.cjs` 15/15 checks、0 pageerror |
| 13:24–13:27 | 修复分层「证据」链接作用域错误（`r is not defined`），提交 `7588c41` 并重建最终镜像 | `node --check web/app.js`；镜像 ID `sha256:f2232231…`、GIT_SHA `7588c41` |
| 13:27–13:32 | 最终镜像内全量回归 | **2,217 tests OK（skipped=13，291.956s）** |
| 13:32:50 | 更新 `.env` 到 `fundana:1.8.3`/image id，`docker compose up -d api scheduler`；无迁移、无生产数据写入 | `fundana-api`/`fundana-scheduler` healthy；`/healthz` 1.8.3、100 表；scheduler 下次运行 `2026-12-21T07:30:00` |
| 13:33 | 生产验收 capture（8091） | `audit/ui/stage635/deployed/`：**15/15 checks**、6 张 1440/390 截图、0 pageerror |
| 13:33 | 生产事实复核 | Gen114 `02ee93f8…` 与 r3 不变；严格到期 98.41%、普通到期 99.07%、缺行 78 归普通分母；003167 报价基础收益 2.702958%（截至 2026-12-18、unit_nav_total_return、confirmed）；自选 5 条成本与依据；备份仅 `20261220T111203-periodic` |
| 13:33 | CI（部署提交 `7588c41`） | run `50585789839` success；artifact `browser-artifacts` 661,333 字节 digest `sha256:c89af362153cfd085ce5b02ff15e27d60cd1baf3062340b6250b6ba7fbbec31b` |
| 13:34–13:37 | 全量验包（唯一 PROTECTED 恢复点） | `backup --verify backups\20261220T111203-periodic` → `ok=true`、`problems=[]`、`total_bytes=12,320,074,175`、Gen113、`quick_check=ok`（7 个产物 sha256 + SQLite 校验；未做隔离恢复启动） |

## 用户可见变化（已上线且可感知）

- **费用页基础回报口径**：基金详情「持仓与费用」的「基础区间回报（费用前）」显示持有窗口、截至日、口径与证据状态；003167 365 天报价基础收益从旧口径 2.8982% 回到与详情/对比一致的 2.7030%。
- **自选成本**：自选表显示「持续费 + 1 万档申购费」拆分与「较上一交易日」说明；缺档无挂牌价显示「成本待确认」；CSV 同步导出持续费、申购费与成本依据。
- **覆盖证据文案**：日报卡片与 Markdown 明确「普通到期证据构成（分母为普通到期，不等同严格到期）」，不再把缺行 78 误读为严格池缺行。
- **移动端待核列表**：390 宽直接看到基金、证据/对比/收藏操作与缺项；点击「证据」直达详情持仓风险证据卡片，无需横移。

## 已修复但仅后台/数据可见

- 报价接口 `nav_return_end_date / nav_return_basis / nav_return_evidence` 透传；无效窗口/事件失败不回退 365 天指标；旧库兼容路径显式标 `legacy_schema`。
- `effective_purchase_fees` 兼容缺 `raw_label` 的旧表；自选成本与当前费档同源。
- 备份失败退避从完成时刻计并持久化 `last_backup_try_at`；`backup_due/backup_ready` 可注入 `now`。

## 未在验收中执行 / 未完成

- 未执行生产数据写入、迁移或发布；Gen114 与 r3 保持不变，未使用 `--force`。
- 2027 年官方交易日历未登记（首个未登记日 2027-01-01），`calendar_unknown_year` 阻断保留；未按工作日猜测。
- 连续 3 个应披露交易日自然调度验收 0/3；下一次窗口 2026-12-21 07:30。
- 全量 `backup --verify` 已通过（`ok=true`、`quick_check=ok`）；隔离恢复启动未在本轮完成；未做生产写入，沿用已验证的 PROTECTED 恢复点。
- 稳健 95 / 增强 16 只持仓待核、完整组合/发行人/评级/久期、策略 IC/DSR、更早季度巡检与 Q1/Q2 raw_missing 10 仍遗留。
