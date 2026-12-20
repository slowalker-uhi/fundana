# Stage 6.35 交付 — 费用情景收益统一、自选成本、覆盖文案与移动端证据入口

- 版本：`1.8.3`；部署镜像 `fundana:1.8.3`（image `sha256:f2232231069144c61146cb0d0286f35c496ddafbc1d84df7f074caf61364a2c6`，GIT_SHA `7588c41`，tag `v1.8.3`）。
- 部署提交：`7588c41cb4db7a0869a3ac22459f7de31e18d6b2`；本轮文档与交付提交见本目录所在 git 历史。
- 当前发布：**Gen114** `02ee93f81c644b20b1803f9f681727cc`（run `20261220T115740-screen-dd3f5c`，nav/metric 2026-12-18；八榜 stable 9/enhanced 2/core 2/core10 1/long 1/watch 88/locked 9/rookie 30）。
- 日报：`manual-2026-12-20T11:59:33+08:00#r3`（`formal_publication`，Gen114，business_date 2026-12-18）。
- 迁移：无新迁移；schema 0083 / healthz 100 表；api/scheduler healthy。
- 测试：本地全量 **2,244 tests OK（skipped=13，298.400s）**；最终镜像内全量 **2,217 tests OK（skipped=13，291.956s）**；`tests/test_stage635.py` 7 项。
- 生产验收：**15/15 checks**、6 张 1440/390 截图、0 pageerror（`audit/ui/stage635/deployed/`）。
- CI（部署提交）：run `50585789839` success；artifact `browser-artifacts` 661,333 字节 `sha256:c89af362…`。

## 交付文件

| 文件 | 说明 | 字节 | sha256 |
|---|---|---:|---|
| `audit_report.md` | Stage 6.35 总审计报告（报价收益统一/自选成本/覆盖文案/移动端证据入口/备份退避） | 10356 | `61a996b10c7cb213595ac1e5015683e7c50a0debd7299a2df8a93ad8a6b446cf` |
| `findings_closure_matrix.md` | 问题与闭环矩阵（代码实现/验证证据/生产生效） | 3792 | `0a1b5821af305c4a481b30f289834bfb35e3308979d70c41503630a0c9bc805c` |
| `production_acceptance_log.md` | 生产部署、金丝雀、验收与未完成日志 | 4564 | `d9e325303af19ef25ba87eb9d11cf3ab44a7d1b14653f01ece0611acf0de26aa` |
| `next_phase_plan.md` | Stage 6.36 下一阶段计划与硬约束 | 3956 | `2e088e25a1d1d2e56504c9dd5a4afcaf46a8f51125188db45b4f51cfba548075` |
| `production_facts_stage635.json` | 镜像/健康/Gen114/覆盖/报价/自选/UI/测试/CI/调度事实 | 11226 | `93971744d807b538a7b1210173f9448a43450b7b7698ce814fa92faf9f599138` |
| `source_test_results.json` | 本地全量、最终镜像全量、定向测试、金丝雀与 CI | 2468 | `c66cd5d6de7132c505eb34a5d1fcae846abcbabf37666474a9753af9e3d8688f` |
| `ui_screenshots_stage635_deployed.zip` | 6 张 1440/390 生产截图 + checks/facts/index | 717253 | `51e94e3098898051447971f3dca5f01616c3e7229c00499c64fe17ea81716feb` |
| `code_review_stage635.zip` | 5dd11bd..7588c41 diff + 变更源码 + 审计脚本/验收证据 | 284229 | `3a40bfb4128e78cb0f5a1c3dcfb4a273abb56575c02bb25ec9d1a0f04d127004` |

## 关键事实

- **报价收益统一**：`003167` 同截至 2026-12-18、同 365 天，报价基础收益 **2.7030%** 与详情/对比一致（旧报价 2.8982%）；`009615` 3.2573%、`022842` 5.0123%、`010803` 3.2328%、`010053` 4.5412% 且申购档未知。
- **自选成本**：5 条自选 0.31/0.44/0.48/1.03/0.53%，显示持续费 + 1 万档申购费；缺档显示成本待确认；未改自选数据。
- **覆盖文案**：严格 8,351/8,486=98.41%；普通 8,351/8,429=99.07%；缺行 78 明确归普通到期分母；阈值/分母/门禁判断未改。
- **移动端**：390 宽候选分层卡片化，操作区/状态区在视口内，点击证据直达详情持仓风险证据卡片。
- **备份退避与验包**：失败按结束时刻计 600s 退避并持久化 `last_backup_try_at`；唯一备份 `20261220T111203-periodic` 全量 `backup --verify` 通过（`ok=true`、`problems=[]`、`quick_check=ok`，12.32GB）。
- **未完成**：2027 官方交易日历未取得；自然调度 3/3 待 12-21 起观察；隔离恢复启动待做；持仓待核 95/16；策略 `RESEARCH_ONLY`。

详见 `audit_report.md`、`findings_closure_matrix.md`、`production_acceptance_log.md`、`next_phase_plan.md` 与 `production_facts_stage635.json`。
