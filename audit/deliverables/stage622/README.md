# Stage 6.22 交付文件夹（每轮一个，旧轮本地清除）

> 2026-12-15 起的新约定：**每轮的审计报告 + 截图 ZIP 只放在一个文件夹**
> `audit/deliverables/stageNNN/`，旧轮次的报告与截图包本地清除（需要时从 git 历史取）。
> 原始证据与探针脚本仍在 `audit/2026-12-api-audit/`，不进这里。

## 固定内容

| 文件 | 说明 |
| --- | --- |
| `audit_report.md` | 审计报告：§0.0 current_summary + 本轮 §31 |
| `source_test_results.json` | 结构化证据：`current` + `stage622` |
| `production_acceptance_log.md` | 生产验收日志：§36 |
| `findings_closure_matrix.md` | 缺陷矩阵：Stage 6.22 段 |
| `next_phase_plan.md` | 下一阶段计划（Stage 6.23 候选） |
| `ui_screenshots_stage622_deployed.zip` | 本轮真实生产截图包（3 张 1440×900 + facts.json + README；非完整交付包） |
| `README.md` | 本索引 |

## 本轮文件实际哈希（2026-12-15）

| 文件 | 字节 | sha256 |
| --- | --- | --- |
| `audit_report.md` | 387149 | `bba53493a5a5d141e1fd47c2ac34422c00615a5aeff3cb6f88c1441e6dfb67dd` |
| `source_test_results.json` | 1045096 | `70453c1f47a7141fe423f6125f80d6f52a1f376c8c6e34438945adab32a017ea` |
| `production_acceptance_log.md` | 108662 | `e880b07a8fb000e96896f5e6fddbd063c1a31e92485aa816bff744308abc6cfb` |
| `findings_closure_matrix.md` | 154381 | `d2a671d288a7aa25b2df2e16af72991ecfb41567c4b84d867123d71e334e0793` |
| `next_phase_plan.md` | 5482 | `5667de6ebbd166d6db660107c824c6ff850711abadb4a5a1ae960b959e2c7f6f` |
| `ui_screenshots_stage622_deployed.zip` | 313531 | `dc8f2c34e54fbada199482992cfd2477d67760bb986c7d59f7fb6e83f4b9c15a` |

## 更新规则

1. 新一轮开工时新建 `audit/deliverables/stageNNN/`，把 5 份报告 + 截图 ZIP + README 放进去；
   旧的 stageNNN 文件夹本地删除（git 历史保留）。
2. 不改写旧轮次报告；报告里的历史事实以存档为准。
3. 截图 ZIP 与 PNG 不进 git（`.gitignore` 已忽略 `audit/deliverables/**/*.zip|*.png`），
   报告、JSON 与 README 进 git。
4. 原始证据、回放、探针脚本仍留在 `audit/2026-12-api-audit/`，不复制进交付文件夹。
