# Stage 6.24 交付文件夹（唯一当前交付）

> 每轮一个文件夹 `audit/deliverables/stageNNN/`；旧轮次本地清除，历史文字见 git 历史。
> 截图 ZIP 与 PNG 被 .gitignore 忽略，不能声称可从 git 恢复。原始证据在 `audit/2026-12-api-audit/stage624/`。

## 文件索引（真实 bytes / SHA256）

| 文件 | 字节 | sha256 |
| --- | --- | --- |
| `audit_report.md` | 13266 | `be38cb3d3352388c4790016dc5b3f3f941797dca15c18510e89b0e872a2894d0` |
| `source_test_results.json` | 12259 | `c8c64f44da3e3cce81f69d06e4f8155e91971bf09949e6c8533250fdb2765c6f` |
| `production_acceptance_log.md` | 6392 | `a733904ed562c10b1f039e26dff89b7e64c97082513dd62e963da8a0d7f2881e` |
| `findings_closure_matrix.md` | 3430 | `ff1a1d638aa0d180c339200dc450da1ecfcd2c7ac0352d758083366762b59bdd` |
| `next_phase_plan.md` | 2995 | `0aeb422cdd8d2a2a1642f6c38b0a0136c76b6f32249219607467eea29498bbbc` |
| `ui_screenshots_stage624_deployed.zip` | 2537214 | `d65c7b11313324a03052a4bb6e2e0ee4a9df0f24124ad781b2c2c87d9bc0e447` |

`ui_screenshots_stage624_deployed.zip`：**fundana:1.0.40**（image `sha256:888683cb…`，GIT_SHA `95ed946`，gen103，nav/metric 2026-12-14）真实生产：
17 张 PC/移动截图（8 榜、自选、详情、每日报告、持仓待核全部/违规、待核→对比、472007 vs 013492、移动 390/360）、
3 个真实下载（榜单 CSV / 自选 CSV / 每日报告 MD）、`screenshot_index.json`、`facts.json`、`checks.json`、
`README.md`；并含 `before/` 5 张 Stage 6.23 截图（1.0.36 / gen102 / 12-11）作同视口前后对照。

## 本轮一句话结论

正式榜单从 gen102/12-11 恢复到 **gen103/12-14**（到期 7762/7925=97.9432%，全量 7832/8746=89.5495%，gate blocks=[]）；
最新 NAV 7,833 只、当前指标 8,426 只、每日业务报告 2026-12-15 已生成；A（核心列/日期/自选/详情/九周期）与
B（持仓待核筛选/对比）已在生产上线并经真实 Playwright 验收。自然 3/3、12-15 22:50 自然窗口、C（统一对比经济路径）、
隔离恢复演练与历史 F/D 研究仍为 PENDING，未写成已完成。

## 历史保留规则

- 旧 `audit/deliverables/stage623/` 本地目录已按约定删除；需要时从 git 历史取（截图 ZIP 不在 git，旧包曾实交用户）。
- 原始缺口清单 `audit/2026-12-api-audit/stage624/gap_2026-12-14.json`、事实 `facts.json` 与脚本保留在证据目录/临时脚本区。
- 备份目录不自动清理 PROTECTED/唯一证据；本轮不执行全局 prune。
