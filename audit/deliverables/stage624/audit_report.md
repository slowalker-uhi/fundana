# Fundana 审计报告（Stage 6.24，2026-12-15）

> 唯一当前交付 `audit/deliverables/stage624/`；历史见 git（`git log -- audit/deliverables/stage623`）。
> 截图 ZIP 被 .gitignore 忽略，不能称可从 git 恢复。

## 0.0 本轮真实状态（2026-12-15 16:05 +08:00）

- 生产 `fundana:1.0.36`（image `effb1f93…`，GIT_SHA `4567d8c`），api/scheduler healthy；schema 0081。
- 正式发布仍 gen102 `414f6da3…`，nav/metric 2026-12-11；**publish hold active**（11:51:12）。
- 最新真实 NAV：12-14 共 7,794 只（DB），12-11 8,353；指标日表 `.2` max_as_of 仍 12-11。

## 1. DATA-FRESH-01 缺口实查（只读，未补采）

context `ff4d95f1dd69d4bcaa13f00e14da5d89`（15:25 手工 daily）：
- `universe_scope_v2` 中 `reason=included/disclosure_expected=yes/active` 但 `nav_on_date=0`：**633 只**（有应披露义务、12-14 无净值）。
- 覆盖门禁真实读数：strict **7723/7987 = 96.6946%**（needed 7748，差 **25**）；full_88 7793/8746=89.1036% 通过。
- by_class：daily due 7826/covered 7707（差 119）；unknown_schedule due 72/covered 4（差 68）；irregular due 20/covered 10（差 10）；weekly due 7/covered 2（差 5）→ 合计 202 只 due-uncovered。
- strict 分母 7987 = due 7925 + 62 unknown_lifecycle；82 unknown 中含 grace 等未到期不进分母。
- **本轮未做**：未建立 `fund_code×target_nav_date` 缺口工作队列（12-14 尚无 nav_gap_queue 行）、未做有界补采、未验证这 202 只源侧是否有 12-14 NAV、未做重试自动复评。

## 2. DATA-METRIC-01 / DAILY-REPORT-01 / HOLD-RELEASE-01

- 均**未做**：daily 仍因 coverage 门禁提前返回，12-14 未计算 `.2` 指标；未生成每日业务报告；hold 未解除（真实缺口 25 只未消除，且 1.0.36 无 release 业务证据校验）。

## 3. VISIBLE-DELIVERY-01（A 部分）

- 已完成并由静态检查（node --check、check_ui_contract）：
  - 主榜核心默认列：`RANK_CORE_KEYS = [idx, rank, fund, style, ret_3m, annual_1y, mdd, fee, buyable]`；Sharpe、家族规模移出默认（仍可在风险/全部列组与 CSV）；`ret_3m` 设为 core。
  - 自选默认列去掉 夏普 / 日胜率 / 家族规模，保留 1年、同窗回撤、可申购；分组/备注按需。
- 提交 `2ed18f0`（main，已推送）；CI run `49491252695` 派发时仍 pending。**尚未构建产物、尚未部署 → 用户当前不可见**。
- 未做：主榜/自选顶部日期口径改造（最新可靠数据日/当前指标日/上次正式榜日）、详情 hero、B（待核入口）、C（共享对比/自选任务）、stage624 截图 ZIP。

## 4. 未完成（如实）

缺口补采与复评、指标独立刷新、每日业务报告、正式发布恢复、hold release 业务证据、一次匹配隔离 restore、D-159/D-146/D-152/D-153/D-160/D-161/D-119、v1.0.36 tag/prerelease、截图 ZIP。
