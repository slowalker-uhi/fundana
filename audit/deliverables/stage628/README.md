# Stage 6.28 交付索引（唯一当前交付）

| 文件 | 字节 | sha256 |
| --- | ---: | --- |
| `audit_report.md` | 6128 | `261f9da1f652998bd3f2204a8a44f1fb118a4736e68447e85a29479b27157d44` |
| `source_test_results.json` | 3077 | `a868737bc78cb6711f219c8ecec93af8a2a336547e1444b5201b59ce02f96b6a` |
| `production_acceptance_log.md` | 2659 | `6235eb6c21ab0bbdf078ead1e3c686086a0f80829725336b912264a33043d205` |
| `findings_closure_matrix.md` | 2315 | `d9dda6ecc41222be9c489873054a3b5cc6e900a1c32c8b154fac158e109b9068` |
| `next_phase_plan.md` | 1949 | `ebae59c7eb0bf8d22c093e5af16affe1309115c03da0f7f69d73f821c3e946ea` |
| `ui_screenshots_stage628_deployed.zip` | 731805 | `a85a4686e69339e7907992f48069925264c9a995a6f9ffcebcb76f1a33eebeb4` |
| `code_review_stage628.zip` | 305519 | `adc89d2f2fe5c0edaf95bf038cc1b79162d57c0adb8ea956f21a9a54df98d27c` |

## 本轮结论（用户可见）

- **首页**：首屏新增「今日研究摘要」：正式入选 4、重新入榜 2、本期退出 7、合格但未展示 13；展示正式候选与自选动态。
- **榜单**：新增「本期榜单变化」：008875 等 6 只明确显示受正式榜配额限制；011880 显示综合评分未达门槛；可展开 13 只合格未展示原因。
- **自选**：新增“本期榜单”列与快速查看（全部/本期有变化/正式入选/不可申购待确认）；真实 5 条加载完成，不再停在“加载中”；API 1.4–2.0s → 约 22ms，单次请求。
- **收益真实性**：公式契约 `fundana-risk-2026.12.4`；161626 +12.94%→**−2.6597%**、720002 −7.52%→**−14.5048%**（均 partial，模型拒绝）；159110 1.47%→**2.4651%**；前瞻分红步 −99.9%→**+0.08479%**；20 ETF 指标实际截止日更新到 12-15。
- **日报**：r5 不覆盖，新增可追溯修订 `#r6`（formal_publication，qualified，指标日 12-15）；这是 report_fix 修订，不冒充自然 daily。
- **规则**：AGENTS.md 写入 `VISIBLE-ITERATION-01`。
- **验证**：CI `49793148378` 五 job 成功；生产 7 图、16 checks 全 pass、0 pageerror；verify 176 文件 problems=[]。
- **限制**：新备份 1200s 超时无 manifest，不声明成功（既有 17:32 PROTECTED 回滚点仍有效）；自动 daily snapshot_guard、11-17 历史断层、Gen104 前瞻 cohort、策略 IC/DSR 仍未完成。

## 截图包

7 张生产截图：overview-1440、rankings-changes-1440、compare-fixed-1440、watchlist-1440、report-daily-1440、overview-mobile-390、rankings-mobile-390；含 checks.json（16 项）、facts.json、screenshot_index.json 与采集脚本。

## 源码包

部署提交 `dc729b3`（v1.3.0）相对 `d7766f3` 的 diff/stat/name-status、20 个部署源码文件 bytes/sha256、manifest、review_notes；不含生产数据库/凭据/raw。
