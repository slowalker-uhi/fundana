# 生产验收日志（Stage 6.23，2026-12-15）

> 历史窗口见 git 历史：`git show HEAD~1:audit/deliverables/stage622/production_acceptance_log.md`
> （Stage 6.22 §36 等）。本文件只记本轮真实窗口与操作。

## 37. Stage 6.23（2026-12-15）

### 37.1 开工只读核验（~15:00 +08:00）

- api/scheduler 1.0.34 healthy；hold active（set_at 2026-12-15T11:51:12+08:00，actor stage6.22-lead）。
- scheduler 日志：11:53:44 启动的自动备份已于 **12:24:47 exit=0** 完成，
  `/backup/20261215T115344-daily`，ledger point `15d281a4a892b107e80c15bee13b9b0b`（verified）。
- `publish-hold status`：`blocked_attempts=1`（11:54:01 `cli.publish`，run
  `20261214T170125-screen-cd02fc`）——stage622 JSON 的 null 为 facts 收集脚本未取该字段，
  此处纠正。
- 12-14 22:50、12-15 07:30 两次窗口为停机漏跑（历史事实，不改写）；11:51 的 07:30 触发是 catch-up。

### 37.2 DUE-01 根因定位（只读）

- 读 `fundana/coverage_evidence.build()`：`_strict = policy.get("due_strict") or {}`。
- 读 `fundana/coverage_policy.decide()`：out 只拷 summarize() 子集，无顶层 due_strict。
- 生产 context `902ae1759ee0dea608a7447da1d803f3` 的 `pools_json.coverage_policy`：
  无顶层 due_strict；`params.due_strict = {covered:7723, denominator:7987, needed:7748,
  shortfall:25, pass:false}`；policy.qualified=false、blocked_by=[due_strict_obligation_below_97]。
- 结论：证据写 `unavailable/den0` 是**读数搬运缺失**，不是市场没有到期义务；
  真实阻断是 7723/7987=96.6946% < 97%，差 25 只。

### 37.3 修复与 1.0.35 部署（15:05–15:15）

- 代码：decide() 顶层补齐 due_strict 等；build() 顶层优先、回落 params 并记 source_path；
  daily 四处早退接 `_early_exit_tasks()`；D-157 排序披露收紧；主榜 hold 状态。
- 提交 `0632c2e`（DUE-01+HOLD-02）、`bdf919a`（D-157 数学）、`e465c9a`（UI+1.0.35）、
  `25f2eba`（flaky 修复）。
- CI 49483915448 backend 失败于 `test_stage616` 时间腐烂；修后 49484790050 五 job success。
- 部署：`.ci-image-623` sha256 `4534e9d1…` → tag `fundana:1.0.35`
  （id `sha256:e159c1af709bcaa1bc34df154361c58e48858faeeebd12d2c2caf4dc84e854e1`）→ .env → compose up api/scheduler。
- 手工 daily（非自然窗口）`20261215T151528-daily-41fee0`：controlled_skip，context `a4e8da67…`；
  due_strict_97=7723/7987=96.6946%（source policy_due_strict）；早退任务跑通；
  **forward 阶段失败 `unhashable type: 'dict'`**。

### 37.4 forward 配置 bug 与 1.0.36 部署（15:15–15:26）

- 根因：`forward._f()` 写 `cfg.get("forward", {})` → `Config.get(*keys, default=None)` 把 `{}`
  当第二个键 → `{} not in node` 抛 TypeError（config 有 `forward:` 段时必现）。所有 daily 的
  成熟前瞻刷新一直被 try/except 吞成 stage 失败。
- 修复 `_f()` + 4 条回归测试；版本 1.0.36；提交 `4567d8c`；CI **49486928276** 五 job success；
  产物 `.ci-image-636` sha256 `4b080f6430a5a3dc6f3bf12f3ace088281de514656944c964677194b8ad11fa2`；
  tag `fundana:1.0.36` id `sha256:effb1f93ea913e1df763c121f77b25cc6e19c25d1623481e8fb602ddb5002b1a`；
  部署后 healthz `code_version=1.0.36`、tables 98。
- 手工 daily `20261215T152517-daily-7abec0`（15:25:17→15:26:18，skipped/controlled_skip）：
  - context `ff4d95f1dd69d4bcaa13f00e14da5d89`；due_strict_97=7723/7987=96.6946%（shortfall 25）；
    full_88=7793/8746=89.1036%；blocked_by=[due_strict_obligation_below_97]；
  - stages：maintenance ok/not_due/codes 186；raw_evidence ok（scanned 500, missing 500,
    refetch 20/12 ok/8 fail）；**forward ok**（refresh_matured 2065、not_ready 6、unverifiable 0、
    skipped horizon_not_due 91 / already_matured 24979、cohort_skipped publication_hold）；
    shadow_rank skipped no_screen_run；shadow_forward skipped publication_hold；db_optimize ok；
    independent_tasks_on_early_exit ok。
  - publication 仍 101 行 / gen102；hold 仍 active（无新 blocked attempt）。

### 37.5 Git / Release

- annotated tag `v1.0.34` → `67de3bd73d797345dbf6256ce9902ace2db7c4ae`；prerelease
  https://github.com/slowalker-uhi/fundana/releases/tag/v1.0.34 （notes 披露 hold、0/3、
  首次 CI image-verify 失败 rerun、已知限制）。
- 1.0.35、1.0.36 未建 tag/Release（1.0.36 为当前部署版本；stable 条件未达）。

### 37.6 未完成

- 一次匹配隔离 restore（110431 包）；F-129 生产验证；D-159/D-146/D-152/D-153/D-160/D-161/D-119；
  全 L1–L10 复现；待核组 PC 入口、默认字段减量、比较共享经济路径、自选任务；全 8 榜/移动 360 截图。
- 真实业务缺口：12-14 到期义务差 25 只（strict 96.69% < 97%）；hold 不解除，22:50 窗口继续观察。
