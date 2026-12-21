# Stage 6.38 交付索引（1.8.6）

- 版本：`1.8.6`；镜像 `fundana:1.8.6`（image `sha256:e1c839a11bb7cc0e7a0e6b4c611e1878947d7ee98c662464e707c3049f0a223b`，GIT_SHA `18e5ff4`，tag `v1.8.6`）
- 正式榜单：**Gen116** `fa59b529443947e28d271e803f12b2cf`（run `20261221T073840-screen-16f92e`，context `ac1ab4b40a477a04e13d1216fb1bbed9`，nav/metric 2026-12-18；八榜 12/2/3/1/1/88/9/30；本轮未改 publication/screen_decision/日报）
- 迁移：无；schema 0083 / healthz 100 表；api/scheduler healthy；`verify --db` 170 文件 `ok=true`
- 测试：本地 **2271 tests OK（skipped=13，312.443s）**；镜像内 **2244 tests OK（skipped=13，289.532s）**；`tests/test_stage638.py` 15 项
- 验收：**36/36 checks**、14 张 1440/390 截图、0 pageerror（`audit/ui/stage638/deployed/`）
- CI：run `50715774546` success；artifact `browser-artifacts` 655,704 字节 `sha256:a82c9222…`

## 文件清单

| 文件 | 说明 | 字节 | sha256 |
|---|---|---:|---|
| `audit_report.md` | Stage 6.38 审计报告 | 14038 | `89acca1ad5640dd911eed57b76b214aa81268bc3d7962578164bc83c73407a76` |
| `findings_closure_matrix.md` | 闭环矩阵 | 5398 | `3231e7d16ce6324ea684e652582a093126a9b52a1c462aa48558755a644939ed` |
| `next_phase_plan.md` | Stage 6.39 下一步计划 | 4192 | `4d97c52b317a8a2e52712c1280e1fb9b89d752305bc03f43bd6ad0fb5a6ee2e0` |
| `production_acceptance_log.md` | 生产验收日志 | 6303 | `ba822604185849394d47357ccbf2721ece60d9683bc407f2086b53b1278c72f1` |
| `production_facts_stage638.json` | Gen116/八榜/动态研究/验收/CI/回放事实 | 12790 | `d26b74e2a65e55619c7e8da3c6ad4cf0fd6bbb7420fee19a2d6febb7aac9dc1f` |
| `source_test_results.json` | 本地/镜像测试、UI 验收、CI、verify 与回放摘要 | 4541 | `1fe9fd72ac209aa19517f3e4b2f739056d165531698e4ce09444e8102537bf77` |
| `ui_screenshots_stage638_deployed.zip` | 14 张 1440/390 截图 + checks/facts/index + 导出 CSV | 2120193 | `8fca91d4460ffa1faca3d6315478c62f36d5bf1b3738e66aa356d6c71055ccb8` |
| `code_review_stage638.zip` | c87a82f..18e5ff4 代码 diff + 部署提交文件（最终 git 对象） | 391399 | `4f4e27b91c1703ba487d3d78cd9afbf5626db15815807f9216345ae8ddd62ed5` |

## 关键结论

- **动态业绩门研究**：同风格 50/30/20 单一综合分 + 有效家族代表中位动态线；Gen116 动态过线 428 份额 / 229 家族 / 6 研究候选（含现有正式 2 只 + 旧准入未过 4 只），**RESEARCH_ONLY，不是正式增量**。
- **等价清理**：Gen112/115/116 冻结输入回放旧/新差异 0；Gen116 增强 894→26→18→2、仅去严格叠加诊断 55/41；稳健旧/新一致。
- **候选对比**：增强默认 18 份额 / 14 家族（正式 2 + 待核 12）；单项「单一信用发行人集中度」命中 15 份额；49 条近门槛单列；证据/对比/导出/分页与 390 首屏候选行通过。
- **分榜视角**：核心/长期筛选视角（3/1）、收益精选组合工具（1，暂无满足约束的分散组合）、观察 7 超限/78 待核、受限 9 待核、新锐 30 无结论。
- **未完成**：P1-B 样本外/前瞻（IC/DSR）、12 个待核家族补证、严格 PIT 逐字段、2027 日历、自然调度 3/3、Windows 恢复冒号文件名；本轮无数据写入未新建 PROTECTED 恢复点。

详见 `audit_report.md`、`findings_closure_matrix.md`、`production_acceptance_log.md`、`next_phase_plan.md` 与 `production_facts_stage638.json`。
