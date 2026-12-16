# Stage 6.25 交付索引（唯一当前交付）

> 历史轮次本地清除（git 保留报告文字）；截图/源码证据 ZIP 被 .gitignore 忽略，不能称可从 git 恢复。

| 文件 | 字节 | sha256 |
| --- | --- | --- |
| `audit_report.md` | 9068 | `81f6ab671922032497268b2c43e23d3cd18e3cf8feda3ee579743124081b7268` |
| `source_test_results.json` | 13125 | `f202fa804fb0629cb4515691af14408d516195d53b5c780cb8fda9d08c1cc62c` |
| `production_acceptance_log.md` | 5492 | `f3ac45ec21773a2a08ef071b1f91868276c32f47e6d264575896bee8f96e8e6d` |
| `findings_closure_matrix.md` | 2808 | `14b177424c2d93c901f31cb0692108b0fe2af5dcb1a300808d2cb8ec47c8176f` |
| `next_phase_plan.md` | 1698 | `0787b5c167a5ac3e6694334cc9a9f0ea529eb5d1711c82c85f2587b560f973f1` |
| `ui_screenshots_stage625_deployed.zip` | 1757098 | `5b9ed71b9522d4ffe37926b1338f4fac2f2950ad91733cbf7ddebba61a07f547` |
| `code_review_stage625.zip` | 323182 | `9e6cfeec54b08acc798fb2cdd5b92a772610a1e00ca7aa9aae6467e5d96a519e` |

## 本轮结论

- **1.1.0 上线**：详情榜位绑定当前 publication（472007/013492 未入选，008875 #1）；对比默认后台经济路径（1年 472007 +3.20%、013492 +2.20%）；主榜/自选核心 CSV；日报运行身份与 8 榜修复。
- **自然日更真实执行**：12-15 22:50、12-16 07:30 两次合法 controlled_skip；12-15 strict 7730/7991=96.75% 差 22；gen103/12-14 保留；当前指标已更新到 12-15（7,829 只）。
- **源码审查**：远端/本地/构建 18f2a68；v1.1.0 prerelease id 484108858；CI 49687842636 五 job 成功；code_review zip 含 21 个完整源码、真实 diff、远端记录。
- **PENDING**：12-15 补采发布、自然 3/3、policy5、隔离 restore、备份 rehash、D159 事件、D160/161 全量费用份额、自选生产写（隔离 fixture）。

## 截图包

9 张本轮真实生产图 + 5 张 6.24 before 对照 + 3 个真实下载（核心榜单 CSV / 核心自选 CSV / 每日报告 MD）+ screenshot_index/checks/facts/README。
