# Stage 6.26 交付索引（唯一当前交付）

> 旧轮次本地清除（git 保留报告文字）；截图/源码证据 ZIP 被 `.gitignore` 忽略，不能称可从 git 恢复。

| 文件 | 字节 | sha256 |
| --- | --- | --- |
| `audit_report.md` | 14582 | `78f95bd0be8c7270811d01522346bced53089a40eb24ecd4673f45c73e81a8a6` |
| `source_test_results.json` | 19634 | `f2e095926c8afa2f17ed06165ae3b31bafb389d6ef5fde29157cfc9dc06f5670` |
| `production_acceptance_log.md` | 11919 | `c73d8abb44ddb0fd75714cea1644987d45934b5b955fec5620230ef18dceaa2c` |
| `findings_closure_matrix.md` | 7258 | `999835de33cd4649ab79b58e5c56f83107801b3c655540fab8ae3c10a4a04370` |
| `next_phase_plan.md` | 3240 | `15bf6b2931ead925a43580e3dda803e61f6a53cfba2ad2540bd059b54d5cc138` |
| `ui_screenshots_stage626_deployed.zip` | 2217425 | `ceffe3c20cf6df80b2223495b2b8790e7f31e62514f62e39d3a8d3b2a2a265c8` |
| `code_review_stage626.zip` | 609690 | `87018ab5fb4dea2cad6f8f024b60440decef4084e9d50b4222740589756f5bc3` |

## 本轮结论

- **1.1.1 上线**（`fundana:1.1.1`，image `sha256:86492670…`，git `0d34c61`，CI run `49709485906` 五 job 成功）：候选覆盖与正式冻结分开显示、状态栏「更新状态 正式榜待更新（当前候选覆盖未达门槛）」、严格到期 96.76% 差 20 只动态显示；日报 `daily-data-report-v2`（`20261216T112853-daily-9d97db#r3`，business_date 2026-12-16，data_update，含 run 身份/8 榜/候选覆盖/缺口补采/跨日 prev）；对比核心 6 行直出 + 真实日期轴（缺口断线、tooltip）+ 3M/1Y/3Y 选中态与 URL + 名称/代码添加；详情只认当前 committed publication 的正式榜成员，回撤与指标同一经济收益路径；自选搜索/行内编辑/分组改名删除/CSV 跟随搜索/对比返回保留。
- **AUTO-GAP-01 真实运行**：部署后两次生产 daily 均执行缺口发现→有界补采→复评（11:14 run：入队 617、尝试 55、补上 2；11:28 run：入队 2、尝试 40、补上 0）；12-15 strict 7732/7991=96.7589%（需 7752，差 20 只）未过 → `controlled_skip`，**未 force、未伪造发布**，gen103（12-14）不可变保留。
- **隔离验证**：本地定向 92 tests OK（stage626 12 项）；CI backend 2178 OK skipped=1、browser 13/13（含 compare-core-and-dates、watchlist-journey）、image-verify 2151 OK skipped=13；`node --check` OK、`check_ui_contract` 全部一致；生产截图 17 张、32 checks 全 pass、0 pageerror。
- **恢复/备份**：部署前备份 `backups/20261216T104033`（valid=true，10,070,586,299B，includes_raw=false）；隔离恢复（源 `backups/20261216T073359-daily` 含 raw，gen103）通过：RTO 267.6s、RPO≈0、reports_consistent=true、startable=true。
- **PENDING**：12-15 正式发布（strict 差 20 只，余 206 unknown/unverified due）、自然 3/3、policy 5 日、`verified=true` 事件确认、stable/latest（D162 条件未达）。历史失败保留（CI 49702151095、r2 context_id=None 已修）。

## 截图包

`ui_screenshots_stage626_deployed.zip`：17 张最终生产镜像（1.1.1 / 0d34c61 / image sha256:86492670…）截图（overview 1440/1280、rankings 1440、compare 1y/3y/3m/3 只、detail 472007/008875 及各自 risk、watchlist、report-daily、mobile 390×3 + 360×1）+ 3 个真实下载（核心榜单 CSV、自选 CSV、每日报告 MD）+ `screenshot_index.json`（route/time/timezone/viewport/zoom/bytes/sha256/scenario）+ `checks.json`（32 项）+ `_tools/capture_stage626.cjs`（采集脚本）。

## 源码包

`code_review_stage626.zip`：manifest（base 18f2a68 → deployed 0d34c61，remote/local head，release v1.1.1，CI 49709485906，artifact sha256，41 个源码文件 bytes/sha256）、`review_notes.md`、`changes.diff`（base..deployed）、`diff_stat.txt`、`name_status.txt`、`repo/*.json`（ls_remote、main commit、commits、releases、CI）、`source/deployed/` 相关完整源码。
