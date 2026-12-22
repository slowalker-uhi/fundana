# Stage 6.39 生产验收日志

时间：Asia/Shanghai；基线 `fundana:1.8.6`（`18e5ff4`，Gen118）→ `fundana:1.8.7`（`51d462f`，Gen118 不变）。本轮无新迁移、无生产数据写入。

| 时间 | 事件 | 证据 |
|---|---|---|
| 08:17–08:40 | 只读复核 Gen118 与 Stage 6.38 报告：v1 重复扣持续费、四窗口口径、硬门缺口、基金深链、动态证据串卡 | 只读 SQL/API/浏览器实测；动态 v2 复算中位：二级 +0.2585%、一级 +2.1385%、转债 −0.7516% |
| 08:45–09:00 | 实现 v2 费用/事件复权收益链/硬门/strict PIT/前端证据与深链修复；本地全量 | 本地 **2,278 tests OK（skipped=13，322.273s）**；`test_stage639.py` 6 项 |
| 09:01–09:07 | 提交 `51d462f`、构建镜像 `fundana:1.8.7`（`sha256:8b23d1c6…`）、镜像全量 | 镜像内 **2,251 tests OK（skipped=13，311.595s）** |
| 09:07–09:08 | 部署 api/scheduler 并核对健康 | healthz `code_version=1.8.7`、100 表；Gen118 八榜 12/2/3/1/1/87/9/30 未变 |
| 09:08–09:09 | 最终生产验收 `capture_stage639.cjs` | **17/17 checks**、5 张 1440/390 截图、0 pageerror；`audit/ui/stage639/deployed/` |
| 09:09 | 生产只读核对 `verify --db` 与动态 API | `verify --db` 170 文件 `ok=true`；动态 v2 422 过线/226 家族/4 研究候选 |
| 09:09 | CI / 发布 | CI run `50940578887` success；artifact `browser-artifacts` 655,502 字节 `sha256:3ccde23a…`；tag `v1.8.7` peeled `51d462f`；Release pre-release |

## 用户可见变化（已上线）

- 动态研究视图升级 v2：展示 422 过线/226 家族、原3年历史阻断 87、绝对回撤阻断 55、经理阻断 81、风险阻断 6、待核 188、研究候选 4；费用/收益链/四窗口/硬门在独立「研究证据」弹窗中展示。
- 动态行区分「研究证据」与「正式证据」；基金名/详情 `run_id` 深链修复，不再出现“未找到基金”；榜单异步加载计数与行数一致。
- 016670 显示绝对回撤上限阻断（11.57%），024095 显示原 3 年历史门阻断。

## 已修复但仅后台/证据可见

- 净收益使用 `fees.model.net_return_decimal` 真实现金流口径，持续费不再二次扣除；事件按 `available_at` 截断；`metrics.pit.resolve(mode="strict", decision_at=...)` 严格路径。
- Gen116/117/118 v2 回放结果 `audit/2026-12-api-audit/stage639/dynamic_replay_v2_result.json`。

## 未在验收中执行 / 未完成

- 未使用 `--force`，未修改历史 publication/screen_decision/日报/原归档。
- P1-B 样本外/前瞻（IC/DSR）未完成，动态策略保持 `RESEARCH_ONLY`；12 个待核家族补证、严格 PIT 逐字段影子、压力复投扩展、2027 交易日历、自然调度 3/3（当前 1/3）、Windows `backup.restore` 冒号文件名、Gen118 保护点隔离演练仍 OPEN。
