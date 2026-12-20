# Stage 6.34 交付 — 分红去重、真实成本统一、日期诊断与备份轮换

- 版本：`1.8.2`；部署镜像 `fundana:1.8.2`（image `sha256:c0bb6ad1405e8990156fc61b3afccea6d575d34d2a9c80fa88ab5c715f483f35`，GIT_SHA `7b8e067`，标签 `v1.8.2`）。
- 部署提交：`7b8e067c68310303955a46f55df71bbdcd596fe1`；最终文档提交：`797f6c292038119db9cd24352906abffd031d445`（CI `50578987877` success）。
- tag：`v1.8.2` annotated object `5439854485284577f19f4d8993a0a522602c3b2e`，peeled `7b8e067`；Release：<https://github.com/slowalker-uhi/fundana/releases/tag/v1.8.2>（prerelease）。
- 恢复点/备份：`backups/20261220T111203-periodic`（valid/PROTECTED/含 raw，12,320,074,175 字节，elapsed 2,469.4s，point `df57dca42d0a18096b22b27302fdd496`；新轮换清理两份旧日常包，仅保留此份）。
- 迁移：无新迁移；schema 0083 / healthz 100 表；api/scheduler healthy。
- 当前发布：**Gen114** `02ee93f81c644b20b1803f9f681727cc`（run `20261220T115740-screen-dd3f5c`，context `f401261f40b06d29a2b87ab4e6c71f6f`，nav/metric 2026-12-18，`fundana-risk-2026.12.6`；门禁 0 block / 4 warn）。
- 日报：`manual-2026-12-20T11:59:33+08:00#r3`（`formal_publication`，Gen114，business_date 2026-12-18）。
- 测试：本地全量 **2,237 tests OK（skipped=13，304.990s）**；最终镜像内全量 **2,210 tests OK（skipped=13，297.172s）**；`tests/test_stage634.py` 7 项 + 前瞻测试日期健壮性修正；CI 部署 `50573648131` success、文档 `50578987877` success。
- 生产验收：**28/28 checks**、9 张 1440/390 截图、0 pageerror（`audit/ui/stage634/deployed/`）。

## 交付文件

| 文件 | 说明 | 字节 | sha256 |
|---|---|---:|---|
| `audit_report.md` | Stage 6.34 总审计报告（分红去重/成本/日期诊断/备份轮换/UI） | 13593 | `b57ffd0b00d601c1cad36b4f7cc4592e5ef13cdbe88df85714c1ffaacd14533f` |
| `findings_closure_matrix.md` | 问题与闭环矩阵（代码实现/验证证据/生产生效） | 3864 | `ebb9547f4faa01622a76208c719f3836ce0570532d7923e41516a5d8577c4d84` |
| `production_acceptance_log.md` | 生产部署、自动备份、指标修复、受控重筛、发布与验收日志 | 5810 | `7cd20d41758a2b9dd6f212a868ce30293d00589aa4dee157c33249b991311718` |
| `next_phase_plan.md` | Stage 6.35 下一阶段计划与硬约束 | 3971 | `692a8a2c5144a45762be37750391a5a2c25c286191b15abceef6dfd25be0f71c` |
| `production_facts_stage634.json` | 镜像/备份/Gen114/八榜/校验/覆盖/成本/分红/API/UI/测试/CI 事实 | 17381 | `4b0d264488ba9a4896777efcfd6ee4ef527647008fe2dba4eb76aa3d62af6f5c` |
| `source_test_results.json` | 本地全量、镜像全量、定向测试与 CI run/artifact | 3668 | `1fc7cb67ca054fa092f82fb1fc3653a68c1e1eaa2e247516206d8d3177470a60` |
| `strategy_ablation_result.json` | Gen114 截面消融（RESEARCH_ONLY，未改正式阈值） | 1593 | `59e89216058e543cd6e069f801866a7869ade449cd59ae44ed4755c5868cdf0a` |
| `ui_screenshots_stage634_deployed.zip` | 9 张 1440/390 生产截图 + checks/facts/index/CSV | 1484263 | `12cd738c8c2af1eb0ea068b23caf9fc2bd8550f5b9da593c798b356b71856fc6` |
| `code_review_stage634.zip` | diff 7b31f59..7b8e067 + git log + 变更源码 + 审计脚本/结果 + 验收证据 | 744941 | `4f4e63f04e3576969beade637c51a7732cd3af223f5aecaaf284871e66122cf5` |

## 关键事实

- 分红去重：`009615` 一年收益 6.0024%→3.2573%；`003167` 730d 6.5358%→4.0388%、1095d 10.8660%→8.2675%；`repair-metrics` archived 18 / recomputed 2；Gen114 正式发布。
- Gen114：稳健正式 9 / 研究候选 104 / 持仓待核 95 / 持仓超限 2 / 接近门槛 481；增强正式 2（010803、003167）/ 研究候选 18 / 持仓待核 16 / 接近门槛 49；八榜 stable 9/enhanced 2/core 2/core10 1/long 1/watch 88/locked 9/rookie 30。
- 覆盖与校验：严格到期 8,351/8,486=98.41%、全量 8,455/8,770=96.41%、证据构成 8,351/0/0/78；`daily-4caab74b1895f032` unit_nav pass 8,448 / non_target 62 / undetermined 214 / date_shift 1；`validation_formal_target` 11/11。
- 成本：022842 对比 365d 1.03%、010803 0.46%、010053 null + `purchase_tier_not_found`；对比/榜单/报价一致。
- 备份：scheduler 周末自动周期备份 20261220T111203-periodic（2,469.4s）并清理两份旧包，随后 protect + record；目录仅 1 份 PROTECTED；scheduler 恢复 healthy。
- 策略：Gen114 消融 A 固定综合分失败 415→动态后 0 通过；B strict_overlay 失败 29→min4 可入准入 11 只但下游真实复核 0 通过；`RESEARCH_ONLY`。

## 未完成 / 下一阶段重点

- 连续 3 个应披露交易日自然调度验收（12-20 为周日，本轮只验证了周末周期备份）。
- 稳健 95 / 增强 16 只持仓待核；API 无法获得的完整组合/发行人/评级/久期；更早季度巡检与 Q1/Q2 raw_missing 10。
- 策略 IC 置信区间下界与 DSR≥0.95 / 样本外滚动验证；10GB `backup --verify` 超时与多契约清理；`coverage_evidence` detail 普通/严格到期文案统一。

详见 `audit_report.md`、`findings_closure_matrix.md`、`production_acceptance_log.md`、`next_phase_plan.md` 与 `production_facts_stage634.json`。
