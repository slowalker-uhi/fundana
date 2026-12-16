# Fundana 当前 Session 断点（新会话先读本文件）

- 更新时间：2026-12-16 11:50 +08:00
- 阶段：**Stage 6.26 主要交付完成（AUTO-GAP-01 / ECON-PATH-01 / WATCHLIST-01 / STATUS-REPORT-01）；自然 3/3 与正式发布仍 PENDING**。
- 仓库：`C:\Users\nick\Documents\fund\fund`，main@**3318e65**（已推送；远端 main 同 SHA）
  - `d2a236d` 缺口有界补采 + 对比经济路径 + 自选分组 + 日报 v2（1.1.1 功能）
  - `4995f1d` 版本号 1.1.1 + 副标题断言对齐
  - `5442ad0` strict 覆盖率显示 + 候选 context_id + 日报身份修复
  - `0d34c61` 日报 markdown 补报告标识与修订号
  - `3318e65` AGENTS/README/CHANGELOG 同步 1.1.1 生产事实
- tag/release：**v1.1.1** annotated（peeled `0d34c61`，tag object `c0028c38…`），GitHub prerelease id **484229812**；旧 v1.1.0（peeled 18f2a68）未动。
- CI：**49709485906** attempt 1 五 job 成功（head 0d34c61）；backend 2178 tests OK skipped=1；browser 13/13；image-verify 2151 tests OK skipped=13；
  制品 `fundana-image.tar.gz` 54,559,021B，sha256 `9b2212bed69012214bfbdc6faf5784f079f367478479d0a03300c6a6fa49585f`。
- 生产（本文件写下时）：
  - `fundana:1.1.1`（image `sha256:864926703a0f0201ab7837da32adf2c7869278c6a21e80de9edf345e54adbde8`），api/scheduler healthy，端口 8091；schema 0081/98 表。
  - 正式 **gen103** `4558915fb1a141fba3e161ef68ddab5c`，nav/metric **2026-12-14**；hold inactive；旧 gen102 保留。
  - 12-15 22:50、12-16 07:30 自然窗口 controlled_skip；部署后 12-16 11:14 `20261216T111409-daily-0f8d91` 与 11:28 `20261216T112853-daily-9d97db`（context `1bb838814234742aad502741782b64af`）均 controlled_skip，blocked_by `due_strict_obligation_below_97`。
  - 12-15 当前候选：strict **7732/7991=96.7589% 需 7752 差 20（FAIL）**、普通 due 7732/7938=97.4049%、full 7832/8746=89.5495%；gen103 冻结 strict 7762/7987=97.1829%、普通 7762/7925=97.9432%。
  - 当前指标：`fund_metric_daily` max as_of **2026-12-15**，7,831 只；最新 NAV 12-15 7,833。472007 1y 3.200006%，013492 2.203641%。
  - 每日报告：`20261216T112853-daily-9d97db#r3`（daily-data-report-v2，data_update，status_label「正式榜待更新（本轮未达发布门槛）」，business_date 2026-12-16，prev `20261216T111409-daily-0f8d91#r2`）。
  - AUTO-GAP-01 已接线运行：11:14 run 入队 617/尝试 55/补上 2；11:28 run 入队 2/尝试 40/补上 0。
- 本轮代码结果：
  - 对比：核心 6 行直出（累计/年化/同窗 MDD/实际数据日期/跨度/质量依据/持有成本·费率·波动）+ 真实日期轴（缺口断线、tooltip）+ 3M/1Y/3Y aria-pressed 与 URL + 名称/代码添加 + 过期响应丢弃 + 专业 18 行折叠；472007/013492 90d 1.532%/0.5313%、365d 3.2000%/2.2036%、1095d 10.2436%/7.5931%。
  - 详情：仅当前 committed publication 成员标正式榜（formal_boards）；472007/013835/002924/007616/004401 无正式榜，008875 稳健#1；`research_decision` 单独标注不计入正式榜；回撤与指标同一经济路径，`valid/verified` 显式。
  - 自选：搜索 `q`、行内编辑分组/备注、分组改名/删除（不删基金）、CSV 跟随搜索、对比返回保留 from/group。
  - 状态与报告：状态栏「当前候选覆盖 89.55%（严格到期 96.76%（7,732/7,991，差 20 只），目标日 2026-12-15，unqualified）」「候选覆盖证据 不合格」「更新状态 正式榜待更新（当前候选覆盖未达门槛）」；正式发布冻结证据（合格·12-14·gen103）独立显示。
- 交付物：`audit/deliverables/stage626/`（五报告 + README + `ui_screenshots_stage626_deployed.zip` 2,217,425B sha `ceffe3c2…` + `code_review_stage626.zip` 609,690B sha `87018ab5…`）。截图工作目录 `audit/ui/stage626/deployed` 17 图 + 3 下载 + 32 checks 全过 0 pageerror。
- 证据：`audit/2026-12-api-audit/stage626/facts.json`、`repo/*.json`、`capture_after.py`、`prod_before/`、`prod_after/`（原始快照不入库）。
- 备份：部署前 `backups/20261216T104033` manifest valid=true、10,070,586,299B、includes_raw=false、gen103、db sha256 5a944df6…；隔离 restore 已验证（源 `backups/20261216T073359-daily` 含 raw gen103，RTO 267.6s，RPO≈0，reports_consistent=true，startable=true）。
- 下一步：
  1. 12-15 strict 差 20（余 206 unknown/unverified due）：继续有限补采/证据核实，全门过立即无 force 发布。
  2. 自然 3/3、policy 5 日、stable/latest（D162）继续独立计数。
  3. D159 事件（013835/002924/007616）与 D160 费用/份额下一轮。
  4. 旧回滚镜像与 `.tmp` 残留按依赖核对清理（本轮已清 `.tmp/restore626` 等与 1.0.36–1.0.39 镜像，C: 可用 301.53→320.77GB；保留 1.1.1/1.1.0/1.0.40/1.0.34）。
- 工具：Chrome/Playwright 用 desktop node_modules/playwright-core；截图脚本 `audit/ui/stage626/deployed/_tools/capture_stage626.cjs`（副本 `.tmp/capture_stage626.cjs`），交付构建脚本 `.tmp/build_stage626_evidence.py`。
- 关键文件：AGENTS §8 / README 当前生产 / CHANGELOG 1.1.1 / stage626 交付 / 本断点。
