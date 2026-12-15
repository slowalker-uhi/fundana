# Fundana 审计报告（Stage 6.23，2026-12-15）

> 本目录是**唯一当前交付**：`audit/deliverables/stage623/`。历史轮次文字见 git 历史
> （`git log -- audit/deliverables/stage622`、`audit/deliverables/stage621` 等）；
> 原始证据与探针脚本在 `audit/2026-12-api-audit/`，不复制进本目录。
> 截图 ZIP 被 `.gitignore` 忽略，**不能**声称旧截图可从 git 恢复。

## 0.0 current_summary（2026-12-15 15:40 +08:00）

| 维度 | 当前值 |
| --- | --- |
| 软件版本 | **fundana:1.0.36**（image `sha256:effb1f93ea913e1df763c121f77b25cc6e19c25d1623481e8fb602ddb5002b1a`，GIT_SHA `4567d8c8…`，Actions run 49486928276，制品 tar.gz sha256 `4b080f6430a5a3dc6f3bf12f3ace088281de514656944c964677194b8ad11fa2`） |
| 历史版本 | 1.0.34（`67de3bd`，image `8715b6a1…`）已补 annotated tag `v1.0.34` 与 **prerelease**（https://github.com/slowalker-uhi/fundana/releases/tag/v1.0.34）；D-162 stable/latest 未达 |
| Schema / 表 | **0081**（81 迁移 / 98 表）；1.0.36 无新迁移 |
| 正式发布 | 仍为 **gen102** `414f6da355584fa7be935d61eb20e5ff`，nav/metric 2026-12-11，101 行；**publish hold active**（2026-12-15T11:51:12+08:00，actor stage6.22-lead，blocked_attempts=1） |
| 调度 | scheduler 1.0.36 healthy，07:30/22:50 +08:00，catch-up 12h；next run 22:50。12-14 22:50、12-15 07:30 为停机漏跑（历史事实） |
| 最近真实窗口 | 11:51:19 07:30 catch-up → run `20261215T115120-daily-8235ea` controlled_skip；15:15 与 15:25 两次**手工** daily（非自然窗口）验证 1.0.35/1.0.36 |
| 真实业务阻断 | **strict due 97% 未达**：7723/7987 = **96.6946%**，needed 7748，**shortfall 25**（full_88 7793/8746=89.1036% 通过）；日期/覆盖其它门保留 |
| 指标契约 | fundana-risk-2026.12.2；正式筛选 `screen-bond-v12.1-2026.12.15`（capped）；raw 影子 `screen-bond-v12raw-2026.12.14` |
| 自然窗口 | 1.0.36 为 **0/3**（hold 期间无新发布；首次恢复是 catch-up，不计自然） |
| 持仓证据 | 155 只旧 L8H 只读复算（新排序披露上界）：unknown **144** / limited **9** / no_data 2 / violation 0（旧口径 148/5/2/0） |
| 关键残留 | 匹配隔离 restore、D-159/D-160/D-161/D-119、F-146/F-152/F-153、全 L1–L10 逐基金复现、全 8 榜/移动 360 截图 |

## 32. Stage 6.23 本轮工作（2026-12-15）

### 32.1 开工核验（只读）

- HEAD `ef11844`（Stage 6.22 交付整合），工作树干净；api/scheduler 1.0.34 healthy。
- 11:53:44 启动的自动备份已在 **12:24:47 exit=0** 完成：`/backup/20261215T115344-daily`，
  ledger point `15d281a4a892b107e80c15bee13b9b0b`，verified。
- `publish-hold status` 的 `blocked_attempts` 真实为 **1**（11:54:01 `cli.publish` 反例，
  run `20261214T170125-screen-cd02fc`）；stage622 JSON 里的 null 是 facts 收集脚本
  PROBE 没取该字段，不是业务缺陷——本轮已在新 facts 中纠正。

### 32.2 DUE-01：strict due 读数丢失（根因 + 修复 + 生产验证）

**症状**：首个恢复 run 的 `coverage_evidence` 写成
`due_strict_97 = {den:0, num:0, pct:null, source:"unavailable", pass:false}`。

**根因**：`coverage_policy.decide()` 只把 `summarize()` 的子集拷进 policy 顶层，漏了
`due_strict`；真实读数一直在 `policy["params"]["due_strict"]` 里。
`coverage_evidence.build()` 读 `policy.get("due_strict")` 读不到 → 写成 unavailable/den0。
**不是**"市场没有到期义务"，也**不是**日期/日历问题。

**修复**：
- `decide()` 顶层补齐 `due_strict`、`due_strict_pass`、`due_attainment`、`full_attainment`、
  `grace_not_due`、`due_obligation_mix`。
- `coverage_evidence.build()` 顶层优先、缺失回落同一份 `params.due_strict`，并记录
  `source_path`（`policy.due_strict` / `policy.params.due_strict`）；都没有时仍如实 unavailable。

**生产验证（1.0.35 手工 daily，run `20261215T151528-daily-41fee0`，context `a4e8da67…`；
1.0.36 手工 daily，run `20261215T152517-daily-7abec0`，context `ff4d95f1…`）**：
`due_strict_97 = {num:7723, den:7987, pct:96.6946, threshold:97.0, needed:7748,
shortfall:25, slack:0, source:"policy_due_strict", source_path:"policy.due_strict", pass:false}`；
`full_88 = 7793/8746 = 89.1036% pass`；`status=unqualified`，`blocked_by=["due_strict_obligation_below_97"]`。
→ 门禁结论仍是阻断，但理由从"无法计算"变成**真实缺口 25 只**。没有用旧覆盖/90%/补分母/降门槛。

**未解决的真实业务缺口**：12-14 有 264 只到期义务无净值（due 7925，covered 7723；
strict 分母 7987 含 62 unknown_lifecycle），离 97% 差 25 只。需要真实补采集或等下一披露日，
不能改分母。

### 32.3 HOLD-02：早退分支的独立任务（根因 + 修复 + 生产验证）

**根因**：daily 在 `run_context` 覆盖门禁、`deferred_pending_disclosure`、
`coverage_evidence` 不合格、`skip_decision`（no_new_effective_date）四处提前 return，
到不了 hold 分支，维护采集/raw 证据/生命周期/成熟前瞻全部停摆。

**修复**：新增 `_early_exit_tasks()`，复用 `_post_publish_independent(screen_run=None,
publication_id=None)`，四处早退都调用；无 screen_run 时 shadow_rank 记
`skipped:no_screen_run`，shadow_forward 记 `publication_hold`。

**生产验证（1.0.36，run `20261215T152517-daily-7abec0`，skipped/controlled_skip）**：
- `maintenance`: ok, status=not_due, codes=186
- `raw_evidence`: ok, scanned 500, missing 500, refetched attempted 20 / ok 12 / failed 8
- `forward`: **ok**，`refresh_matured 2065`、`refresh_not_ready 6`、`refresh_unverifiable 0`、
  `refresh_skipped {horizon_not_due:91, already_matured:24979}`，`cohort_skipped: publication_hold`
- `shadow_rank`: skipped no_screen_run；`shadow_forward`: skipped publication_hold；`db_optimize`: ok
- `independent_tasks_on_early_exit`: ok

**附带发现的真实 bug**：`forward._f()` 写 `cfg.get("forward", {})`，把 `{}` 当第二个键传给
`Config.get(*keys, default=None)` → `TypeError: unhashable type: 'dict'`（config 有 `forward:`
段时必现），导致**所有 daily 的成熟前瞻刷新一直被 try/except 吞成 stage 失败**。
1.0.36 修复（None/dict/Config 三态），新增 4 条回归测试；上述 forward ok 即修复后的真实结果。

### 32.4 D-157 数学验证与排序披露收紧

- 同类多笔合计：`_class_sums` 逐行求和（3%+3% 转债=6% > 5% → known_violation），不是 max。
- 排序披露收紧（`ranked = bool(pcts)`）：季报前五/半年报前十是按权重排序披露，未披露单券
  ≤ 已披露末位 → **top1 上界 = 下界**；**top10 上界 = 已披露合计 + min(未观测质量, (10-k)×末位权重)**。
  完整披露/非排序不套用。发行人与类别约束仍用 `lb + 未观测 + 身份未知`。
- 新增 `tests/test_stage623_holdings_math.py` 7 条反例（多笔合计、top1/top10 排序、
  同一发行人合计、杠杆 130% 不 clamp、alloc 缺失→unknown）。
- **真实复算 155 只 L8H**（run `20261214T170125-screen-cd02fc`，新代码只读）：
  unknown **144** / limited **9** / no_data 2 / violation 0（原 148/5/2/0）；
  unknown 命中：convertible 146、credit_issuer 145、credit_top3 126、top10 5、top1 2；
  limited 命中：top1 153、top10 150、credit_top3 4、credit_issuer 1。
  → 旧口径 formal=2；新口径下 9 只可凭"有限披露+上界满足"成为候选（算术合计 11，**非**新全链结果）。

### 32.5 UI：主榜显示发布暂停（1.0.35）

- `web/app.js` 新增 `getHold()` / `holdBannerText()` / `markHeldStatus()`；主榜 meta 行在
  hold active 时显示「当前正式榜暂停更新（原因，自 时间）」，并把「状态：合格」改写为
  「状态：发布当时通过 · 当前暂停更新」。
- 真实生产截图（1.0.36，1440×900）确认：`共 36 条 · 第 1–36 条 · 当前正式榜暂停更新
  （Stage 6.22: 正式发布待逐约束持仓证据与日期证据复核（D-157/F-156），自 2026-12-15 11:51）
  · 正式净值日 2026-12-11 · 覆盖 95.8%（到期 99.1%）· 状态：发布当时通过 · 当前暂停更新 · 指标 2026-12-11`。
- 历史 gen102 的 36 只仍是历史成员；当前风险/待核状态未逐行重算（见 §32.7）。

### 32.6 CI、Git、Release、测试

- 1.0.35 CI 49483915448：backend 失败于 `test_stage616.RecoveryIdentityTest`（固定
  created_at 超 72h，时间腐烂）；`fundana/lock.py` `Lease.beat()` 两次 `_now()` 跨秒使
  `last_beat_at != DB`（test_batch_e 1.1s 断言偶发失败的真实机制）。修复后 15 tests OK，
  run 49484790050 五 job success。
- 1.0.36 CI **49486928276**：backend / frontend-static / browser / image / image-verify 五 job success
  （含同候选镜像内全量回归）。
- tag `v1.0.34` → `67de3bd`，Release **prerelease**（notes 披露 hold、0/3、首次 CI 失败 rerun）。
- 新增测试：`test_stage623_due_strict_evidence`(4)、`test_stage623_hold02_early_exit`(3)、
  `test_stage623_holdings_math`(7)、`test_stage623_forward_config`(4)。

### 32.7 未完成（如实记录）

| 项 | 状态 | 说明 |
| --- | --- | --- |
| 161→2 逐基金归因 / 同输入全 L1–L10 | 未做 | 只做了 155 只 L8H 的逐约束复算；72/83/80 集合交集未对账 |
| 「持仓待核」消费者 / PC 入口 | 未做 | 后端 `holdings_review` + API 已存在（67de3bd），前端未接 review_group |
| 默认字段减量 / 比较页共享经济路径 / 自选任务 | 未做 | 本轮只修主榜 hold 状态 |
| D-159 公告级事件、D-146/D-152/D-153、D-160/D-161、D-119 | 未动 | 仍 PENDING |
| F-129 生产验证 + 一次匹配隔离 restore | 未做 | 恢复点 110431 与 daily 备份有效；隔离恢复未执行 |
| 全 8 榜/详情各分区/移动 360 截图 | 未做 | 本轮 5 张（榜单/自选/对比/详情/移动 390） |
| 自然窗口 | 0/3 | hold 未解除，未产生新发布 |

### 32.8 交付

`audit/deliverables/stage623/`：本报告、`source_test_results.json`、`production_acceptance_log.md`、
`findings_closure_matrix.md`、`next_phase_plan.md`、`ui_screenshots_stage623_deployed.zip`、`README.md`。
旧 `audit/deliverables/stage622/` 已本地清除（git 历史保留）。
