# Fundana 当前 Session 断点（新会话先读本文件）

- 更新时间：2026-12-16 09:15 +08:00
- 阶段：**Stage 6.25 主要交付完成；补采/restore/自然3-3 等 PENDING**。
- 仓库：`C:\Users\nick\Documents\fund\fund`，main@**18f2a68**（已推送；远端 main 同 SHA）
  - `32223bc` 详情身份绑定 / compare 经济路径 / 核心 CSV / 日报身份（1.1.0）
  - `18f2a68` browser 契约测试与部分年度标签；之前 `af94acf`(6.24 docs)、`95ed946`(v1.0.40)
- tag/release：**v1.1.0** annotated（peeled 18f2a68），GitHub prerelease id **484108858**；v1.0.40 id 482973857 保留。
- CI：**49687842636** attempt 1 五 job 成功（head 18f2a68）；backend 2166 tests OK skipped=1；image-verify 2139 tests OK skipped=13；
  制品 `fundana-image.tar.gz` 54,968,515B，sha256 `41351812fa793e7c4786e57a2b5e8418e5e8b60b0361eae81d8490b97948a5ce`。
- 生产（本文件写下时）：
  - `fundana:1.1.0`（image `sha256:05bb5cd7cfcdd153cdbacb9212fb2834d51dcc1e9384030e0bb4fd5dd5ed0589`），api/scheduler healthy，端口 8091；schema 0081/98 表。
  - 正式 **gen103** `4558915fb1a141fba3e161ef68ddab5c`，nav/metric **2026-12-14**；hold inactive；旧 gen102 保留。
  - **12-15 22:50** run `20261215T225000-daily-698314`、**12-16 07:30** run `20261216T073000-daily-015eb2` 均真实 controlled_skip，blocked_by `due_strict_obligation_below_97`。
  - 12-15 当前重算：due 7730/7938、strict **7730/7991=96.75% 差22（FAIL）**、full 7830/8746 通过。
  - 12-14 当前重算：due 7770/7933、strict **7770/7986=97.30% 通过**、full 7832/8746；Gen103 冻结 7762/7925=97.94% 保留（差62来自 universe/生命周期分类变化，非删基金）。
  - 当前指标：`fund_metric_daily` max as_of **2026-12-15**，7,829 只；最新 NAV 12-15 7,831。472007 1y 3.200006%，013492 2.203641%。
  - 每日报告 2026-12-15 已重生成（09:00:44）：daily_run_id `20261215T164717-daily-cfd12f`、screen_run_id `20261215T165239-screen-6dc802`、context `05196d9ed7d181509596fed630d1219e`、8 榜含增强 0。
- 本轮代码结果：
  - 详情：472007/013492 pick=None + pick_history Gen102 #1/#2；008875 current #1；018594 current #4，watch 非阻断（holdings_eligible=true，top1 55.83<60，top10 upper86.22<120）。
  - compare：生产 metrics 同链经济路径；共同窗口 12-15；1年 472007 3.20% / 013492 2.2036%；3年 10.2436% / 7.5931%；3月 1.532% / 0.5313%；页面 3M/1Y/3Y、移除、economic 默认。
  - 导出：核心榜单 CSV 16 列（Gen/publication_id/日期/近3月/近1年/回撤/成本/风险）；全部字段独立 view=full；自选 CSV 核心列+指标日；公式注入防护。
- 交付物：`audit/deliverables/stage625/`（五报告 + README + `ui_screenshots_stage625_deployed.zip` 1,757,098B sha `5b9ed71b…` + `code_review_stage625.zip` 323,182B sha `9e6cfeec…`）。
  截图工作目录 `audit/ui/stage625/deployed` 9 图 + 3 下载；before 5 图。
- 证据：`audit/2026-12-api-audit/stage625/strict_reconciliation.json`、`facts.json`、`repo/*.json`（repo/main_commit/commits/releases/ci_49687842636/ls_remote）。
- 备份：`backups/20261215T171439` gen103 valid manifest、9.3GB、includes_raw=false、rehash PENDING；含 raw 有效 115344-daily；保护包 110431。**隔离 restore PENDING**。
- 下一步：
  1. 12-15 strict 差 22：按 fund_code×12-15 有限补采/证据核实，全门过立即无 force 发布。
  2. 自选生产外隔离真实写验收（WATCHLIST-01）；D159 事件（013835/002924/007616）与 D160 费用/份额下一轮。
  3. 12-16 22:50 自然窗口；自然 3/3、policy5 继续独立计数。
  4. 隔离 restore（171439 或 115344）；完成 171439 全量 rehash；清理 .tmp/ci-49687842636、audit/ui/stage625、旧回滚镜像按依赖评估。
- 工具：compress 工具本会话持续 404；Chrome/Playwright 用 desktop node_modules/playwright-core；截图脚本 `.tmp/capture_stage625.cjs`，源码包脚本 `.tmp/build_code_review_625.py`。
- 关键文件：AGENTS §8 / README 当前生产 / CHANGELOG 1.1.0 / stage625 交付 / 本断点。
