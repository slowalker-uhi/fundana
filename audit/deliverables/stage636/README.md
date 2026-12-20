# Stage 6.36 交付 — 报价证据收紧、重放费用语义与发布冻结字段

- 版本：`1.8.4`；部署镜像 `fundana:1.8.4`（image `sha256:baa1598509073207aab48616dd57e565180b2af1e4412c1f0a411e7810d43beb`，GIT_SHA `f3053c5`，tag `v1.8.4`）。
- 部署提交：`f3053c5b18097a1d7a7f98efd9b355f432907334`；本轮文档与交付提交见本目录所在 git 历史。
- 当前发布：**Gen114** `02ee93f81c644b20b1803f9f681727cc`（run `20261220T115740-screen-dd3f5c`，nav/metric 2026-12-18；八榜 stable 9/enhanced 2/core 2/core10 1/long 1/watch 88/locked 9/rookie 30）。
- 日报：`manual-2026-12-20T11:59:33+08:00#r3`（`formal_publication`，Gen114，business_date 2026-12-18）。
- 迁移：无新迁移；schema 0083 / healthz 100 表；api/scheduler healthy。
- 测试：本地全量 **2,251 tests OK（skipped=13，305.679s）**；最终镜像内全量 **2,224 tests OK（skipped=13，291.897s）**；`tests/test_stage636.py` 7 项。
- 生产验收：**12/12 checks**、3 张 1440/390 截图、0 pageerror（`audit/ui/stage636/deployed/`）。
- CI（部署提交）：run `50595947249` success；artifact `browser-artifacts` 661,744 字节 `sha256:73886f96…`。

## 交付文件

| 文件 | 说明 | 字节 | sha256 |
|---|---|---:|---|
| `audit_report.md` | Stage 6.36 总审计报告 | 9079 | `ac2bc057d8e1c471df16e30ff780ff3ec438803199bb705b854a4185311dd49f` |
| `findings_closure_matrix.md` | 问题与闭环矩阵 | 3023 | `533adfce4b3179516814508340a9ee092a8c83364023d12cf0a543bdda362c87` |
| `production_acceptance_log.md` | 生产部署与验收日志 | 3480 | `38360cd724317bab97a066a58c5b2649b1cb376fffaaf61a8e285bf46bf2e422` |
| `next_phase_plan.md` | Stage 6.37 下一阶段计划 | 3482 | `142e017bbe4602f487a04b184a992e62ff1fc0755ff774b0de9f502f903bc2ab` |
| `production_facts_stage636.json` | 镜像/健康/Gen114/报价/榜单/策略/UI/测试/CI 事实 | 9311 | `8f61be23fe371b04646a3207cf2db1d3beeda756733f54257337c1f24a19e623` |
| `source_test_results.json` | 本地全量、镜像全量、定向测试、金丝雀与 CI | 1852 | `2946182e181b26de4e5c175ed5d98e864e328b3ee2cb674ff194afcc62ce962e` |
| `ui_screenshots_stage636_deployed.zip` | 3 张 1440/390 生产截图 + checks/facts/index | 442648 | `b7644a6bd645f4e3fc322c616a8098b383fc592b9598c71bce1b90978d3be666` |
| `code_review_stage636.zip` | 44daf30..f3053c5 diff + 变更源码 + 审计脚本/验收证据 | 291896 | `ac98126341c7c27a66e9bd7395c637fda7cf7b9261b363f14f8cccb8d032fb5e` |

## 关键事实

- **报价缺口**：`008146`/`021569` 超过 14 天缺口，报价返回 null + `invalid` + `nav_return_window_unavailable`；详情/对比/报价统一不出数。
- **推断分红**：`000032` 365 天 3.8407% 标 `partial`（4 次推断）；官方页 10 个净值日与 4 笔分红金额与库一致；`003167`/`009615` 仍 `confirmed`。
- **冻结榜单字段**：`010803` 经理任期 797 天、筛选时「限大额」、当前「可申购」；`000469` 规模 31.13 亿、暂停申购。
- **重放费用**：`010053` 缺档成本保持 `None`；重放基础门差异 1,668→1,657（仅余后置持仓原因）。
- **策略证据**：当前契约成熟队列 0、全库历史 13；`LEVEL_1_RESEARCH`、`research_only=true`。
- **未完成**：2027 官方日历、自然 3/3、隔离恢复启动、压力事件复投、严格 PIT、独立源、持仓待核 95/16、策略样本外。

详见 `audit_report.md`、`findings_closure_matrix.md`、`production_acceptance_log.md`、`next_phase_plan.md` 与 `production_facts_stage636.json`。
