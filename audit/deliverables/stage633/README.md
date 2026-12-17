# Stage 6.33 交付 — 目标日校验、API 能力矩阵、分红与成本、研究筛选

- 版本：`1.8.0`；部署镜像 `fundana:1.8.0`（image `sha256:3ffd7c79f3520aac7e8b2595a6ef27106d5ee06bc63362118e237e6ea8128004`，GIT_SHA `db2d670`，标签 `v1.8.0`）。
- 部署提交：`db2d670adddd2cbb87644f1d1739b78a715249af`；文档提交：`3bea34e073a80bbf4e1c8264e344f6b51e4b23d1`（CI `49997492788` success，artifact `browser-artifacts` sha256 `4075b3fa…`）。
- tag：`v1.8.0` annotated object `38a272f27f605c040b2c826b81f176e3622b9dd0`，peeled `db2d670`；Release：<https://github.com/slowalker-uhi/fundana/releases/tag/v1.8.0>（prerelease）。
- 恢复点：`backups/20261217T131918-pre-1.8.0`（valid/protected/含 raw；11,434,909,489 字节，耗时 2,382.2s，recovery_point `79b2632269baa7c98601fd329678b784`）。
- 迁移：`0083_purchase_fee_snapshot.sql`（low risk；新增 `screen_run_input.purchase_fee_pct`；schema 0083 / healthz 100 表）。
- 当前发布：**Gen111** `3d0892f54a0f422a8072aa64face434f`（run `20261217T143419-screen-693f33`，context `e01bddc6…`，nav/metric 2026-12-16，`fundana-risk-2026.12.6`；门禁 0 block / 5 warn）。
- 日报：`manual-2026-12-17T14:35:33+08:00#r10`（`formal_publication`，Gen111，screen `693f33`，context `e01bddc6…`；受控重筛后绑定生成）。
- 测试：本地全量 **2,225 tests OK（skipped=13，287.676s）**；最终镜像内全量 **2,198 tests OK（skipped=13，285.966s）**；`tests/test_stage633.py` 9 项 + `tests/test_stage626.py` 1 项；CI 部署提交 `49995392402` success、文档提交 `49997492788` success。
- 生产验收：**20/20 checks**、8 张 1440/390 截图、0 pageerror（`audit/ui/stage633/deployed/`）。

## 交付文件

| 文件 | 说明 | 字节 | sha256 |
|---|---|---:|---|
| `audit_report.md` | Stage 6.33 总审计报告（目标日/API/成本/分类/分红/UI/调度） | 18875 | `8ebd965e3e39fb0f7204a284d9446a0d5815469208b790a51b70f3eff9d4868f` |
| `findings_closure_matrix.md` | 问题与闭环矩阵（代码实现/验证证据/生产生效） | 7048 | `d55ce7f7d94edf175b523d633e8a88bfa2ceb7f21cd4dfb8447ecea9d7794451` |
| `production_acceptance_log.md` | 生产受控部署与验收日志（含未完成项） | 8008 | `f892ccd425eade786226cb778c08a9f71b60f3d3a44684e507b29d3789b614c0` |
| `next_phase_plan.md` | Stage 6.34 下一阶段计划与硬约束 | 4336 | `26edb48f77cbf79606d52c67f16064711d2c6cbffb8c90e10d1a3933216b5b5b` |
| `production_facts_stage633.json` | 镜像/恢复点/迁移/Gen111/八榜/校验/覆盖/分红/API/UI/测试/CI 事实 | 22447 | `429f80c5f3fde0124e92a720dede41e2de719ad7387eaa67af97a8380086ecf0` |
| `source_test_results.json` | 本地全量、镜像全量、定向测试与 CI run/artifact | 3880 | `96bbc18ff40f33c148fa4f61ff6e0165718e60dc3abfd64e058b465a4aa60466` |
| `api_capability_matrix.json` | 17 个公开 API 实测能力、字段与限制矩阵 | 18910 | `a940780558adfda13feb7801c6a51756131791608812108fb563482199ec223f` |
| `data_dependency_matrix.json` | 数据产品依赖/日期口径/门禁/失败处理矩阵 | 12390 | `0637130ded6227d271a45cef6b6426b8ff261381384ecc796b7b897f731eee52` |
| `strategy_ablation_result.json` | Gen111 截面消融（RESEARCH_ONLY，未改正式阈值） | 1573 | `757a507bb4ecc2a2e8e3bfa36c1a6ed6dca70f7c8316d7a1a943a7846199cb96` |
| `ui_screenshots_stage633_deployed.zip` | 8 张 1440/390 生产截图 + checks/facts/index/CSV | 1298424 | `936aa60a5399d8916f392a405f74c19c3c5c6adcbcd5f21a89f36fe63c231dc0` |
| `code_review_stage633.zip` | diff 9abe009..db2d670 + git log + 变更源码 + 审计脚本/结果 + 验收证据 | 582722 | `1c0fc018a4ac730aa593f3d492612e835644d5ea619667437d5133b2cee9700e` |

## 关键事实

- 目标日校验：`daily-6b18ef9bfa0846ff` 17,183 行；`unit_nav` 同日 pass **7,897**、non_target_date 570、undetermined 249、不一致 0.00%；13/13 正式候选目标日通过。修复前曾以 `validation_formal_target` 正确阻断，未用 `--force` 绕过。
- Gen111：稳健正式 11 / 合格 11 / 去重排除 3 / 研究候选 115 / 持仓待核 104 / 持仓超限 2 / 接近门槛 592；增强正式 2（010803、003167）/ 研究候选 15 / 持仓待核 13 / 接近门槛 67；八榜 counts stable11/enhanced2/core3/core10 1/long1/watch94/locked12/rookie30。
- 覆盖：due_strict 7,795/7,998=97.4619%、due_97 7,795/7,939=98.1862%、full 7,900/8,756=90.2238%；到期证据构成 7,795/0/0/144。
- 数据：2026-12-16 NAV 7,902 行日期证据 NULL=0（provider_dated 1,639 / change 6,263）；2026Q3 报告证据 18/18 complete；Q1/Q2 持仓修复 15,275 键/修复 4,250/复跑 mismatched=0（raw_missing 10）；分红 8 events / 4 CONFIRMED（010803 三次、019161 一次）。
- API 边界：17 源 HTTP 200；em_status_snapshot 硬上限 30,000 < directory 30,927；em_nav_snapshot 26,048；lsjz 1,405 条分页；dj_nav/tx_nav 独立性未证实；fundgz 下线；无完整组合/发行人集中度/评级/精确久期/历史逐日限购。
- 策略：Gen111 截面消融 A 固定综合分失败 520 只→动态门槛后仍 0 通过；B strict_overlay 失败 42 只→min4 可入准入 21 只但下游真实复核 0 通过；`RESEARCH_ONLY`，正式阈值未改。

## 未完成 / 下一阶段重点

- 连续 3 个应披露交易日自然调度验收（今日 07:30 为修复前 controlled_skip；r10 为手工受控重筛日报）。
- 稳健 104 / 增强 13 只持仓待核；API 无法获得的完整组合/发行人/评级/久期；更早季度巡检与 Q1/Q2 raw_missing 10。
- 策略 IC 置信区间下界与 DSR≥0.95 / 样本外滚动验证；10GB `backup --verify` 超时与多契约清理；僵尸 run `722ec3` 待 daily reap。

详见 `audit_report.md`、`findings_closure_matrix.md`、`production_acceptance_log.md`、`next_phase_plan.md` 与 `production_facts_stage633.json`。
