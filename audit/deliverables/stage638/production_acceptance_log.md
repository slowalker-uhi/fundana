# Stage 6.38 生产验收日志

时间：Asia/Shanghai；基线 `fundana:1.8.5`（`ab7fa28`，Gen116，100 表）→ `fundana:1.8.6`（`18e5ff4`，Gen116 不变）。本轮无新迁移、无生产数据写入（无补证/重筛/发布/日报改写）。

| 时间 | 事件 | 证据 |
|---|---|---|
| 10:04–10:26 | 只读复核 Gen112/115/116 冻结输入、基线回放与动态研究实现 | `baseline_replay_result.json`：三代旧/新差异 0、新/冻结差异 0；Gen116 增强 894→26→18→2、仅去严格叠加诊断 55/41；`dynamic_replay_result.json`：Gen116 428 过线/229 家族/6 研究候选 |
| 10:27 | 首次提交 `b1205b2`（Stage 6.38 代码/测试/审计脚本）并 push | 远端 main `b1205b2` |
| 10:29–10:33 | 构建候选镜像 `fundana:1.8.6`（`b1205b2`）并跑镜像全量 | 首次镜像 `sha256:766e2a27…`；镜像全量 2,244 tests OK（skipped=13，291.258s） |
| 10:34 | 首次生产部署并跑验收 | 33/36；发现路由未重置 layerFilters、390 首屏候选行位置与动态视图标题/首屏高度问题 |
| 10:36–10:41 | 修复：route 重置 layerFilters；窄屏压缩说明/折叠筛选、动态视图表格前置；保留动态视图标题 | 提交 `018bba8`、`18e5ff4`；`node --check web/app.js`；定向 29 项通过 |
| 10:40–10:41 | 构建最终镜像 `fundana:1.8.6`（`18e5ff4`）并重建 api/scheduler | image `sha256:e1c839a11bb7cc0e7a0e6b4c611e1878947d7ee98c662464e707c3049f0a223b`；api/scheduler healthy |
| 10:41–10:43 | 最终生产验收 `capture_stage638.cjs` | **36/36 checks**、14 张 1440/390 截图、0 pageerror；`audit/ui/stage638/deployed/` |
| 10:42 | 生产只读核对 `verify --db` | Gen116 `fa59b529…`，170 文件 `ok=true`；scheduler 心跳 next_run 2026-12-21 22:50、last_generation 116、last_status ok |
| 10:41–10:46 | 最终镜像内全量回归（后台） | `fundana:1.8.6` 内 **2244 tests OK（skipped=13，289.532s）** |
| 10:43 | CI 核对 | 部署提交 `18e5ff4` 的 run `50715774546` success；artifact `browser-artifacts` 655,704 字节 `sha256:a82c9222f904d5b15a01df2664492aac391285230ab9a4de6509fef34357ce93` |
| 10:44 | tag / Release | tag `v1.8.6` peeled `18e5ff4c69511f6665245dd0413009bdc223d3e7`；Release <https://github.com/slowalker-uhi/fundana/releases/tag/v1.8.6>（pre-release） |
| 10:46–10:52 | 最终本地全量回归（提交后工作树） | **2271 tests OK（skipped=13，312.443s）** |

## 生产事实（部署后核对）

- `/api/v1/healthz`：`code_version=1.8.6`、`status=ok`、100 表。
- `/api/v1/publications/current`：Gen116 `fa59b529443947e28d271e803f12b2cf`，run `20261221T073840-screen-16f92e`，nav/metric 2026-12-18；八榜 `12/2/3/1/1/88/9/30` 未变。
- `/api/v1/rankings/layers?board=bond_enhanced`：`formal=2/formal_families=2`、`holdings_pending=16/holdings_pending_families=12`、`research_candidates=18/research_families=14`、`near_miss=49`、`holdings_violation=0`；漏斗 `2921→894→26→2`。
- `/api/v1/rankings/layers?board=bond_stable`：`formal=12`、`holdings_pending=91/holdings_pending_families=65`、`holdings_violation=2`、`dedupe_excluded=4`、`near_miss=480`。
- `/api/v1/review/holdings?board=bond_enhanced&run_id=...`：16；`reason=credit_issuer`：15（`total_before_reason=16`，`by_constraint` 含 `credit_issuer`）。
- `/api/v1/research/enhanced_dynamic?run_id=...`：`research_only=true`、`status=ok`、`strategy=enhanced_dynamic_v1`、`dynamic_passed_shares=428`、`dynamic_passed_families=229`、`manager_blocked=129`、`risk_blocked=19`、`holdings_violation=0`、`holdings_pending=272`、`downstream_qualified=0`、`research_candidates=6`、`family_folded=2`。
- 动态研究候选 6 只：010803、003167、024095、290009、016670、530009（研究视图；不写正式榜）。
- 分榜：核心精选 3、收益精选 1（组合工具提示暂无分散组合）、长期核心 1；观察榜 88 行（7 已证超限、78 待核、3 有限披露）；受限榜 9（全部待核）；新锐榜 30（全部无冻结持仓结论）。
- `verify --db`：`ok=true`，revision 170 文件；scheduler heartbeat 正常。

## 用户可见变化（已上线且可感知）

- 增强榜默认打开研究候选对比：正式 2 家族 + 待核 12 家族（18 份额 / 14 家族），49 条近门槛单列。
- 缺项原因按单项包含筛选（如「单一信用发行人集中度」15 个份额），支持分页、证据弹窗、对比、CSV 导出；移动端 390 首屏可见候选行。
- 增强动态研究视图（RESEARCH_ONLY）：428 过线/229 家族/6 研究候选，显示绝对收益、费后净收益、同类超额、回撤、综合分/动态线/同类费后中位与实际风险；支持分风格汇总、筛选、分页、证据与导出。
- 核心精选/长期核心筛选视角、收益精选组合工具提示、观察/受限/新锐实际状态与无结论标注。

## 已修复但仅后台/证据可见

- Gen112/115/116 等价清理回放 0 差异；`fixed_checks/apply_dynamic/enhanced_checks/enhanced_relative_checks` 清理；历史冻结证据保持旧义。
- `holdings_review` 默认 publication run + `reason` 单项包含 + `board` 过滤；`decision.view` 默认 publication run。
- `/rankings` 持仓状态字段、`holdings_summary`、`board_view` 与 CSV 列；`/research/enhanced_dynamic` 新端点。
- 压力复投影子验算与严格 PIT 快照读数。

## 未在验收中执行 / 未完成

- 未使用 `--force`，未降低任何硬门，未修改历史 publication/screen_decision/日报/原归档。
- 动态策略正式切换（P1-B）未完成，保持 `RESEARCH_ONLY`；12 个增强待核家族补证未完成；严格 PIT 逐字段影子验算未完成；压力复投仅测量未改正式规则。
- 2027 官方交易日历未登记；自然调度连续 3 个应披露交易日仍 0/3（下一窗口 22:50）；Windows `backup.restore` reports 冒号文件名未修；Q1/Q2 `raw_missing=10`、更早季度巡检仍遗留。
- 本轮无生产数据写入，未新建覆盖 Gen116 的 PROTECTED 恢复点；现有 Gen116 日常包 `backups/20261221T074025-daily`（valid、含 raw、12,732,635,564 字节、未标 PROTECTED）与 Gen114 保护包 `backups/20261220T163758-pre-1.8.5` 保留。
