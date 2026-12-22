# Stage 6.39 交付索引（1.8.7）

- 版本：`1.8.7`；镜像 `fundana:1.8.7`（image `sha256:8b23d1c6dd52b81f92a0d4358e046bf6aadbc472bd719a7945a53867e49b83a3`，GIT_SHA `51d462f`，tag `v1.8.7`）
- 正式榜单：**Gen118** `135b8bb6cb7544fdb141cb08da561e41`（run `20261222T073841-screen-3be3d1`，context `0acc584eae3df8081083513507e86e42`，nav/metric 2026-12-21；八榜 12/2/3/1/1/87/9/30；本轮未改 publication/screen_decision/日报）
- 迁移：无；schema 0083 / healthz 100 表；`verify --db` 170 文件 `ok=true`；api/scheduler healthy
- 测试：本地 **2,278 tests OK（skipped=13，322.273s）**；镜像内 **2,251 tests OK（skipped=13，311.595s）**；`tests/test_stage639.py` 6 项、`tests/test_stage638.py` 15 项
- 验收：**17/17 checks**、5 张 1440/390 截图、0 pageerror（`audit/ui/stage639/deployed/`）
- CI：run `50940578887` success；artifact `browser-artifacts` 655,502 字节 `sha256:3ccde23a…`

## 文件清单

| 文件 | 说明 | 字节 | sha256 |
|---|---|---:|---|
| `audit_report.md` | Stage 6.39 审计报告 | 7309 | `191904abbe8220838413361646ab7952d214828ef694e83a5d5bb3d5ac3b8f02` |
| `findings_closure_matrix.md` | 闭环矩阵 | 2990 | `e3c205b3cc453660d206141ee795d8b9604c17111b5af9cb52825ceaddd2d80f` |
| `next_phase_plan.md` | Stage 6.40 下一步计划 | 4209 | `96d314171bf7ba16dbd48c099ad8b46dd96921d12e41d9ad4aa193bf8dd4c2a7` |
| `production_acceptance_log.md` | 生产验收日志 | 2841 | `323712752f20787049370c185521b96f358aaf464c5599a5ba2926948b037f22` |
| `production_facts_stage639.json` | Gen118/v2 动态/验收/CI/回放事实 | 9509 | `452924d0040ef23dc910c3f246a4426b6c3705ab8c4d954c934ee9ff62dcfe41` |
| `source_test_results.json` | 本地/镜像测试、UI 验收、CI 与回放摘要 | 4560 | `1e28594cd4e65d263f57ebd84cc3b188929563f2b30460d2990610d4ed086e04` |
| `ui_screenshots_stage639_deployed.zip` | 5 张 1440/390 截图 + checks/facts/index + 导出 CSV | 743209 | `d776e10c14cfce329ef31445174cba41b0d89f6268ab9fc2f0505d463e928c63` |
| `code_review_stage639.zip` | 86905c6..51d462f 源码 diff + 部署提交文件（最终 git 对象） | 245956 | `697089deaf52fa906955f9f87a07e98272025f9bdfbfaf94af169eca495ee4d7` |

## 关键结论

- **动态研究 v2**：净收益按真实 1 万元/365 日申购赎回现金流（持续费不再重复扣）；365 日/回撤/四窗口共用事件复权经济链并按 as_of 截断事件；独立硬门为原3年历史、规模时点、绝对回撤 8%/8%/5%、经理、风险与持仓。Gen118 过线 422 份额/226 家族，硬门后研究候选 4（010803、003167、290009、530009）；016670 绝对回撤阻断、024095 历史阻断；RESEARCH_ONLY。
- **严格 PIT 路径**：`metrics.pit.resolve(mode="strict", decision_at=...)` 只接受决策时刻前原始行，补全需可证；事后补全计入 `posthoc_unavailable_rows`。
- **用户入口**：基金名/详情 `run_id` 深链修复；动态「研究证据」与「正式证据」分离；异步加载计数一致；390 首屏候选行通过。
- **未完成**：P1-B 样本外/前瞻（IC/DSR）、12 个待核家族补证、严格 PIT 逐字段影子、压力复投扩展、2027 日历、自然调度 3/3（1/3）、Windows 恢复冒号文件名、Gen118 PROTECTED 恢复点。

详见 `audit_report.md`、`findings_closure_matrix.md`、`production_acceptance_log.md`、`next_phase_plan.md` 与 `production_facts_stage639.json`。
