# Stage 6.40 生产验收日志

- 验收时间：2026-12-22 20:00–22:40 +08:00（1.8.8 部署、Gen120 发布、1.8.9 日报、1.8.10 cohort、1.8.11 Windows restore、1.8.12 历史快照、1.8.13 重复 bond_code 聚合）
- 当前版本：`1.8.13`；镜像 `fundana:1.8.13` `sha256:9ec8a968017fa1083d3229f0f5514f8642040ceff9f0cfb887deecef04033fca`
- 部署提交：`28f43ac`；tag `v1.8.13` peeled `28f43ac`；Release <https://github.com/slowalker-uhi/fundana/releases/tag/v1.8.13>
- 基线版本：`1.8.12` `sha256:90472a…`（`c120fb8`，历史快照）、`1.8.11` `sha256:3fcad3…`（`2b5c5ef`，Windows restore）、`1.8.10` `sha256:bd46ad…`（`ee164dd`，cohort）、`1.8.9` `sha256:9869c0…`（`da2968b`，日报）、`1.8.8` `sha256:221974…`（`f74e6e1`）；回滚镜像保留
- 当前发布：**Gen120** `9cc7f33780c94fe8b3d6c6d234928125`，run `20261222T200052-screen-3eedde`，context `6383ec7ea2a24c40bc4a9563b19b0a5d`，nav/metric 2026-12-21

## 1. 准备与恢复点

- 保护性备份：`backups/20261222T185004-pre-1.8.8/20261222T185005-pre-1.8.8`；valid / PROTECTED / includes_raw；13,103,531,075 字节；elapsed 2703.6s；recovery_point `04bf943dde1c32b284cbcaae18345965`；备份时 Gen118 `135b8bb6…` 未变。
- 初次用 business_date=2026-12-22 的受控上下文出现 `coverage_denominator_mismatch / coverage_snapshot_inconsistent`（池成员 8,794 vs policy target 8,770）；未发布，改用与当前发布一致的 business_date=2026-12-21 重建上下文；失败的两次 run 标为 failed（保留记录，不伪装成功）。
- 部署 1.8.8：`docker compose up -d --no-build` 替换 api/scheduler；healthy；无新迁移（schema 0083/100 表）。
- 部署 1.8.9（日报迁移口径补丁）：构建 `fundana:1.8.9` → 镜像内全量测试 → `docker compose up -d --no-build`；api/scheduler healthy；无迁移；1.8.8 镜像保留回滚。

## 2. 受控重筛与发布

- 新上下文：run `20261222T193814-daily-e01b90` → 2,157 代表 / 711 入选；后因累计收益单位修正用新 run `20261222T200038-daily-19cdfc` → screen `20261222T200052-screen-3eedde` 重筛，计数仍 2,157 / 711。
- 发布 Gen120：`python -m fundana publish --run-id 20261222T200052-screen-3eedde`；输出 `generation=120`，counts `{bond_stable:711, 其他 7 榜:0}`；覆盖/日期/验证/恢复点门禁允许；无 `--force`。
- 记录：Gen119 `00c05ec3783f4aee985c0695a2603b71` 因隐藏 `total_return_3y_pct` 单位错误被 Gen120 向前替代；Gen118 及更早 publication/screen_decision/日报不改写。
- 发布门禁：0 block；warnings 为既有 `validation_cross_source / valuation_unavailable / stale_publication / board_drift / dsr_skill`；旧规则性检查（company_cap、board_ratio、batch_not_frozen、dynamic_boundary、enhanced_empty、long_board_5y）在表现名单上标 `not_applicable`，没有拿旧规则伪造通过。
- 受控重筛日报：1.8.8 初次生成 r2 时变更行仍列旧八榜；恢复 r1 后部署 1.8.9 重新生成 `20261222T200038-daily-19cdfc#r2`（2026-12-22T21:02:01+08:00），只比较正式名单，变化行为 `债券基金表现榜 +705/-8`；旧 r1 保留。

## 3. API 与数据库验收

- `/api/v1/healthz`：`status=ok`、`code_version=1.8.13`、`tables=100`。
- `/api/v1/publications/current`：Gen120、publication_id、run_id、screen_contract=`screen-bond-v13-performance-2026.12.22`、nav/metric 2026-12-21、counts stable 711/其余 0。
- `/api/v1/performance/ranking`：strategy `performance_v1`；counts universe 8748 / eligible_representatives 2157 / selected 711 / categories 8；8 类中位/回撤上限；首个 000047 三年年化 12.5417%、回撤 9.2454%、三年累计 42.5068%。
- `/api/v1/performance/fund?code=002807`：selected=true，rank 378，纯债同类 119/827，三年年化 3.2659%，回撤 1.0161%，规则检查三项均 pass。
- `/api/v1/report/daily`：`report_id=20261222T200038-daily-19cdfc#r2`，`facts.formal_publication.generation=120`，`facts.run.daily_run_id=20261222T200038-daily-19cdfc`、`screen_run_id=20261222T200052-screen-3eedde`、`context_id=6383ec7ea2a24c40bc4a9563b19b0a5d`；`changes` 含 `债券基金表现榜 +705/-8`，不含旧观察/新锐/受限。
- 旧 `run_id` 深链：`/api/v1/funds/003167/decision?run_id=20261222T073841-screen-3be3d1` 返回 Gen118、`board=bond_enhanced`、`board_label=增强债榜`、`passed=true`、`rank=2`；`/api/v1/performance/fund?run_id=<legacy>` 返回 404 `performance_not_published`（预期）。
- 旧 revision：112/115/116/118/119/120 的 revision 目录存在，`validated.json` sha256 与 `publication.manifest_sha256` 全部一致，`report.json` 均在。
- `python -m fundana verify --db`：`files.ok=true`、`checked=739`、`db.ok=true`、problems=[]、generation=120。

## 4. 浏览器验收（真实生产数据）

脚本 `audit/2026-12-api-audit/stage640/capture_stage640.cjs`，输出 `audit/ui/stage640/deployed/`；**21/21 checks**，7 张截图，0 pageerror：

1. 1.8.9 / 100 表；Gen120 契约与 711 计数；
2. API 单一名单 711 行；规则元数据、冻结上限、每行数值与分类计数一致；
3. 1440 首页：标题「债券基金表现榜」、摘要 711、页内无候选层/待核文案；截图 `performance-ranking-1440.png`；
4. 搜索首个代码命中；类型筛选可转债 59 行并与类型标签一致；截图 `performance-filter-1440.png`；
5. 回撤排序前 8 行单调递增；详情弹层显示规则核对/同类中位/回撤上限；截图 `performance-detail-1440.png`；
6. 选 2 只进入对比页；CSV 导出 712 行（表头 + 711）与 API 顺序一致；
7. 基金深链 `#/fund/000047?run_id=...` 正常加载且徽章为「债券基金表现榜」；截图 `fund-detail-1440.png`；
8. Gen120 日报绑定与单一榜单变更行：API 与 `/#/report` 页面均显示 `债券基金表现榜 +705/-8`，无旧观察/新锐/受限；截图 `daily-report-1440.png`；
9. 旧 `run_id` 深链 `#/fund/003167?run_id=20261222T073841-screen-3be3d1&tab=decision` 显示 Gen118「增强债榜 #2」；截图 `old-link-decision-1440.png`；页头徽章仍显示当前 Gen120（记录 UX-18）；
10. 390 页面：无横向溢出（scrollWidth≤innerWidth）、首行候选在首屏（top=468.6<844）、截图 `performance-ranking-390.png`。

## 5. 补证脚本与结果（只读）

- `replay_frozen_rule.py` → `frozen_replay_result.json`：Gen112/115/116/118 回放入选 714/710/710/711；**Gen118 与 Gen120 生产 711 逐只一致**；旧正式榜 6 留 8 去；新名单 695 只不在旧八榜；冻结申购状态含 61 只暂停。
- `holdout_forward.py` → `holdout_forward_result.json`：季度 12 快照（2023-12-31..2026-09-30）90/180/365 日新−同类 −0.017/−0.132/−0.776pp，回撤低于全代表；2026 样本外留出仅 1–2 快照；21 个 legacy 冻结发布中 19 个可回放（12-08/12-09 缺 end_date），5/10/20 日新−旧正式 −0.077/−0.130/−0.028pp，至 12-21 +0.006pp；生命周期事件 0、暂停申购 61–72 只（旧正式 0）。
- `strict_pit_shadow.py` → `strict_pit_shadow_result.json`：三表 `computed_at` 空 0；事件 16,877 条，`announced_at` 空 16,869、`available_at/observed_at` 空 0；009615 在 as_of=12-18 排除、12-21 纳入；Gen118/120 strict 与冻结输入 0 值差，Gen116 2,404 行事后不可补。
- 旧 revision 校验：`revision_check.py` → `revision_check_result.json`，6 代（112/115/116/118/119/120）全部存在且 manifest sha 一致、report.json 存在。

## 6. 回归与 CI

- 最终镜像全量：`Ran 2261 tests in 320.565s` / `OK (skipped=13)`（1.8.11；1.8.10 为 2,260 / 293.230s）。
- 本地全量：见 `source_test_results.json`（1.8.11 收尾运行）。
- `tests/test_stage640.py`：10 项通过（原 6 项规则 + 2 项日报迁移 + 1 项 cohort 控制组 + 1 项 Windows restore）。
- CI 最终提交 `2b5c5ef`：run `51068441091` success；1.8.10 `ee164dd` run `51066664179` success；中间 `23fe1c7` CI failure、`6ef2005` cancelled，记录保留；旧 `f74e6e1` run `51053756085` success。
- 旧 fixture 兼容：CI browser job 成功（旧历史 publication 仍渲染旧视图）。

## 7. 未完成 / 限制

- P1-B 样本外/前瞻、成熟 cohort、IC 95% CI 下界、DSR 未完成；本版不宣称预测能力。时间留出对照未显示新规则跑赢。
- 12 个旧增强待核家族、严格 PIT 全库逐字段/事件公告可见时间、压力复投扩展、2027 官方日历、自然调度 3/3（已 2/3）、更早季度全量复核（已逐键修复）仍保留/部分关闭（见闭环矩阵）。
- 旧 `run_id` 深链页头历史快照徽章已在 1.8.12 关闭（UX-18）；旧八榜在历史迁移日报 r1 中保留，r2 已修复。
- 本次 20:00 为同一公开净值日的受控重筛与发布；2026-12-22 22:50 自然窗口已随后成功发布 Gen121（见第 10 节）。

## 8. 1.8.10 / 1.8.11 追加验收

- **1.8.10（cohort 控制组）**：`forward.create_cohort` 对 `screen-bond-v13-performance*` 取 `passed=0` 且原因仅含表现规则失败项的可比较代表；镜像 `sha256:bd46ad…` 全量 2,260 tests OK（293.230s）；部署提交 `ee164dd`、CI `51066664179` success；生产 healthz `1.8.10`。
- **Gen120 固定 cohort**：`20261222T200052-screen-3eedde`，formal 711 + control_style 1,446 + control_risk 2,133 = 4,290；`is_revision=1`、`revision_of=20261221T231329-screen-f4d4aa`；`forward.evaluate(due_only=True)` 跳过 4 个未到期 horizon；`/api/v1/forward/cohorts` 返回。
- **1.8.11（Windows restore）**：`backup._safe_tar_members` Windows 下把 reports 成员名 `:` 换 `_`；镜像 `sha256:3fcad32b…` 全量 2,261 tests OK（320.565s）；部署提交 `2b5c5ef`、CI `51068441091` success；生产 healthz `1.8.11` / 100 表；tag `v1.8.11` peeled `2b5c5ef`；Release pre-release。
- **Windows restore 端到端**：`windows_restore_check.json`，合成备份含 `manual-2026-12-20T18:06:46+08:00.json`，`restore ok=true`、`reports_renamed` 1 条，恢复为 `manual-2026-12-20T18_06_46+08_00.json`。
- **12 家族补证调查**：`pending_families_evidence.json`，12 家族全部维持 `holdings_unknown`；006896 credit_issuer limited_pass、top10 unknown；公开 2026Q3 季报 5.5 仅前五大债券/类别合计。
- **严格 PIT 字段级影子**：`pit_field_shadow_result.json`，Gen116/118/120 历史表字段基本一致；Gen116 buyable 22、purchase 41 不一致，Gen118 purchase 2；asset_scale 279/281、share_scale 39 无 as-of 回退；费率/家族/身份 current_only。
- **事件公告可见时间**：16,877 条事件仅 9 条 CONFIRMED（8 条 announced_at）；15,007 DERIVED_SERIES、1,791 VENDOR_CONSISTENT、49 VENDOR_DECLARED、21 CONFLICT 无公告日期。
- **压力复投**：`pressure_replay_stage640_result.json`，31 只 / 89 窗口；005138/005139 worst60_5y ok→watch（−6.17/−6.27%）；最大差异 2.04bp；缺 growth_pct 0。
- **Q1/Q2 raw_missing**：当前 Q1 86,394 行、Q2 85,531 行 raw_sha256 missing=0，quarantine=0；历史 10 个缺失版本均被替代 raw 解决。
- **2027 日历 / 自然调度**：沪深交易所 2027 休市通知截至 2026-12-22 23:08 复查仍未发布（上交所页面最新 2026-09-17 的 2026 通知，无 2027），保持 `calendar_unknown_year`；2026-12-22 22:50 自然窗口成功并发布 Gen121，应披露净值日连续计数 2/3（见第 10 节）。
- **UI 复验（1.8.11）**：`capture_stage640.cjs` **21/21 checks**、7 张截图、0 pageerror（health 1.8.11；日报、旧链接、390 首屏等全过）。

## 9. 1.8.12 追加验收（UX-18）

- **1.8.12（旧链接历史快照徽章）**：`fundHero` 在 `run_id` 非当前 publication 且决策快照已加载时显示历史 board/rank + 「历史快照」；当前 run 仍显示当前发布绑定。镜像 `sha256:90472a7b…` 全量 **2,261 tests OK（skipped=13，346.831s）**；本地全量 **2,288 tests OK（skipped=13，321.840s）**；部署提交 `c120fb8`、CI `51073553604` success；healthz `1.8.12`；tag `v1.8.12`。
- **UI 复验**：`capture_stage640.cjs` **21/21 checks**、7 张截图、0 pageerror；旧链接检查断言 `增强债榜 #2` + `历史快照` + `12-22 07:38`；截图 `old-link-decision-1440.png`。
- **补证补充**：`pit_provenance_result.json`（费率 observed_at ≤12-14、profile/fund 多数 12-22 更新、share_class 无时间戳）；`holdings_period_consistency.json`（43 期 canonical/src 行数 1,836,664 与 pct_nav 合计全部一致）；深交所 2027 休市通知亦未发布。
- **更早季度逐键修复**：先备份 5 张表到 `backups/stage640-holdings-pre-repair-20261222T220522/holdings_pre_repair.sqlite`（673,918,976 字节）；dry-run 162,949 键、mismatched 50,878；第一次实际修复 50,781 键，剩 97 键因 raw 重复 `bond_code` 失败；1.8.13 增加 `_merge_duplicate_bonds` 后重跑，97 键/827 重复行聚合修复；累计 canonical 50,878、src 98、ledger 50,878；postcheck `mismatched=0`、`errors=0`、`unresolved=0`、raw_missing 180（均有替代 raw）；2026Q1/Q2/Q3 未变（mismatched 0）。结果：`holdings_repair_duplicates_actual_result.json`、`holdings_repair_postcheck_result.json`。

## 10. 2026-12-22 22:50 自然调度窗口验收

- **自然触发**：scheduler 日志 `触发 22:50 窗口` → `daily start: python -m fundana daily --quiet --source auto`；daily run `20261222T225000-daily-cf6b9b`（mode=daily、notes `types=bond force=False trigger=auto`、code_version 1.8.13），started 22:50:00、finished 23:15:11 status=success（scheduler 记录 `daily done: exit=0 status=ok elapsed=2931.0s`、`本轮结论：success ... pub=published`）；post-publish 阶段至 23:38:50（maintenance / raw_evidence / forward / shadow_rank / shadow_forward / db_optimize 均 ok）。
- **publication 推进**：screen run `20261222T231153-screen-1e6bb1`（universe 8,772、formal 714）；publish_signature `reason=material_change`；publish_precheck ok（counts bond_stable 714）；publish gate `status=warning`、`blocks=[]`（全部 block 检查 pass；warning：validation_cross_source / valuation_unavailable / stale_publication / dsr_skill）；coverage_policy 严格到期 7,869/8,090=97.27%（线 97%）、全量 7,975/8,794=90.69%（线 88%）；publication_attempt id 25 committed generation 121；**Gen121** `ac35099f4010488eabd319e4cc6b5cfa`，run `20261222T231153-screen-1e6bb1`，nav/metric 2026-12-22，context `701272f456913cee3609318874ab2fdf`，manifest `539476090c59f54253d7f60803e80bd55bc104a4a18c0f778e39985f1bc55f9a`；publish_verify `pointer_kind=symlink`、`problems=[]`。
- **forward 评估**：自然 daily forward 阶段自动创建 Gen121 cohort `20261222T231153-screen-1e6bb1`（members 4,299、distinct 2,157）并写入 8,628 条 not_ready（30/90/180/365 各 2,157）、matured 0；Gen120 cohort `20261222T200052-screen-3eedde` 因 4 个 horizon 未到期被 `due_only` 跳过（无 obs 行），随后 `fundana forward --cohort 20261222T200052-screen-3eedde` 写入 8,628 条 not_ready、matured 0（`forward_gen120_evaluate_stdout.txt`、`natural_2250_verify_result.json`）。
- **应披露净值日连续计数**：12-21、12-22 两个应披露净值日已自然成功 → **2/3**；12-23 07:30 自然窗口运行 `20261223T073000-daily-adf1f5`（07:30→07:34:26）但 `nav_date=2026-12-22` 与 `prev_max_nav_date` 相同，`controlled_skip` / `no_new_effective_date`，不计入；scheduler 下一窗口 `2026-12-23T22:50:00+08:00`。
- **日终备份**：22:50 daily 完成后 scheduler 自动备份 `backups/20261222T233851-daily`（exit 0，00:25:23 完成，recovery point `a0281bc23e55675a8a874e3d6b548aff`，verified，含 raw）。
- **2027 交易日历复查（当时）**：23:08 复查上交所休市列表（无 2027，最新公告日 2026-09-17）、深交所公告页（无 2027）；`calendar_2027_recheck_result.json`；当时保持 `calendar_unknown_year` 阻断。后续 09:2x 按用户决定启用推导表，见第 13 节。
- **证据文件**：`audit/2026-12-api-audit/stage640/natural_2250_verify.py`、`natural_2250_verify_result.json`、`scheduler_heartbeat_after_2250.json`、`calendar_2027_recheck.py`、`calendar_2027_recheck_result.json`、`forward_gen120_evaluate_stdout.txt`。

## 11. 追加只读补证（2026-12-23 上午）

- **12 家族中报/年报粒度**：519188 的 2026 中期报告（15 页，2026-08-29）与 2025 年度报告（19 页，2026-03-30）均只列「前五名债券投资明细」（中报 5 行、年报 4 行），无「所有债券」明细；其余 11 只批量探测被公告正文接口限流（RemoteDisconnected），未获正向证据。12 家族仍全部 `holdings_unknown`（`pending_families_midyear_probe_result.json`）。
- **身份字段 PIT 观察**：`pit_provenance_result.json` 新增 `identity_pit_readings`：决策前 jbgk 原始概况观察覆盖 fund 表 8,861/9,273 只（412 只无观察），full_name/company_name/estab_date 与当前 fund/fund_profile 逐项一致（0 差异，Gen112/116/118/120 同）；identity_status（运作状态）与 family_id（fund_share_class）无时间戳仍 current_only。12-23 复核：`identity_status` 全库 9,273 只均为 `ok`（无变异）；`family_id` 由当前 `fund.name` + `company_name` 经 `fuse/identity.py::run_share_classes` 生成（9,273 行 / 5,070 个家族），无历史短名版本表。
- **事件可见时间当前分布**：`external_blocked_rechecks_20261223.json`，`fund_corporate_action` 16,977 条中 `announced_at` 非空 47 条（均为 `em_dividend` CONFIRMED）；其余 14,980 DERIVED_SERIES、1,799 VENDOR_CONSISTENT、59+43 split 派生等无公告日期。Gen120 时点严格 PIT 仍以 8/16,877 为准；新增 39 条仅对之后 cohort 可用。
- **Gen121 入选异常复核**：`selected_anomaly_audit_gen121_result.json`。714 只 1095 日指标缺失 0、年化 0.0217%–12.498% 全部 >0、`undefined=0`、primary/confirmed 714、`unconfirmed_steps=0`、`metric_flags` 空、`n_obs` 705–727、`events_applied` 0–12、`nav_points`≥709、freshness 0、无同族/同代码重复；唯一 gap>30 为 000497 731 天（2014-01-17→2016-01-18，3 年窗外）；可买：开放 467 / 限大额 187 / 暂停 60。
- **Gen121 分类/合同基准抽查**：`classification_audit_gen121_result.json`。714 只基准 100% 非空；3 只复核候选：018679（混合二级→credit）、018830（混合二级→rate）、270044（45% 企业债+45% 可转债+10% 国债，权重 45<50 回退后归 rate）；未改写 Gen121，列入 Stage 6.41 分类版本处理（`CLS-30` OPEN）。

## 12. 分类器修复（style-2026.12.4，代码/测试完成，未部署）

- **代码**：`fundana/fuse/style.py` `classify_benchmark` 显式权重无 >=50% 主导类时返回 `None`（不再关键词兜底；全无比例仍关键词兜底）；`classify` 中 benchmark credit/rate 不再覆盖法律类型 `债券型-混合二级`（混合一级仍按 benchmark 覆盖）；`CLASSIFIER_VERSION` 升 `style-2026.12.4`（旧 `style-2026.12.3` 生产历史行保留）。
- **复核 3 只**：018679 招商安和债券A → `bond_secondary_enhanced`（`type_secondary`）；018830 汇添富稳健回报债券A → `bond_secondary_enhanced`（`type_secondary`）；270044 广发双债添利债券A → `bond_primary_enhanced`（`type_primary`）。
- **离线影响**：`style_fix_impact_result.json`：全库 9,273 只中 **183** 只风格变化（6 只无 fund 行孤儿 style 行 + **177** 只当前基金；credit→secondary 104、convertible→primary 22、rate→secondary 14、convertible→secondary 14、short→primary 8、其他 21）；Gen121 入选 714 中 **5** 只变化（008936/015239/018679/018830→secondary，270044→primary）。
- **评审备注**：4 只边界副作用待确认——013140/021331（法律中短债，benchmark_short→pure）、660016（中短债，benchmark_credit→pure）、005610（长债，benchmark_rate→pure）；其余为预期修复方向（混合二级→secondary 132、混合一级→primary 30、持仓转债→convertible 8）。部署前需确认是否接受或补法律类型短债映射。
- **测试**：`tests/test_stage640.py::ClassificationBenchmarkFallbackTest` 3 项、`DerivedCalendar2027Test` 5 项；定向 **192 tests OK**；镜像全量 **2,271 tests OK（skipped=13，290.280s）**。
- **评审决定（`style_fix_review_decision_20261223.json`）**：接受 4 只边界副作用——013140/021331/660016（中短债→pure）与当前库同法律类型 551 只已按 default_pure 处理一致；005610（长债→pure）避免“40% 国债即 rate”误归；不追加关键词映射。待 22:50 窗口 3/3 后构建部署 1.8.14（style-2026.12.4），不改写 Gen121 publication，保留 style-2026.12.3 历史行。
- **状态**：候选镜像 `fundana:1.8.14` 已构建（`sha256:811b5a7b…`）并通过镜像全量 2,266 tests OK；**未部署**；生产仍 `fundana:1.8.13` + `style-2026.12.3`，Gen121 publication 未改写。

## 13. 2027 交易日历推导表（用户 2026-12-23 决定）

- **来源**：国务院办公厅《关于2027年部分节假日安排的通知》（国办发明电〔2026〕10号，2026-11-05）+ 周末休市规则（含调休上班周末不开市）。沪深交易所 2027 官方全年休市通知截至 08:38 复查仍未发布。
- **代码**：`fundana/cn_calendar.py` 新增 `DERIVED_HOLIDAYS[2027]`（18 个工作日休市：元旦 1/1、春节 2/5 + 2/8–2/12、清明 4/5、劳动 5/3–5/5、端午 6/9、中秋 9/15、国庆 10/1 + 10/4–10/7）与 `DERIVED_SOURCES[2027]`；新增 `calendar_source()/is_known()`；`coverage()` 增加 `derived_years`；`trading_day_state()` 对 2027 返回 trading/closed。
- **门禁**：`coverage_policy.calendar_state()` 返回 `state=derived`、`official=false`、`usable=true`、`code=None`；`summarize` 接受 derived；`ops_health._expected_business_day()` 对 2027 返回 `state=derived`。2028 仍 `unknown` → `calendar_unknown_year` 阻断。
- **测试**：`tests/test_stage618_calendar.py::DerivedCalendar2027Test` 5 项；更新 `test_stage620_d122`/`test_stage618_calendar` 的 unknown 用例改用 2028；定向 192 tests OK（stage640/screen/stage633/stage627/fuse/release_version/stage618/stage620/ops_health）。
- **状态**：代码在 1.8.14 候选中（需重建镜像）；未部署，生产仍 1.8.13；**用户 2026-12-23 指示取消 2027 官方通知复查**（12:30 自动任务已删除，22:55 任务已移除该项）；2027 使用推导表，2028 仍 unknown。

## 14. 1.8.14 候选镜像

- 版本文件同步 `1.8.14`（config/app.yaml、fundana/__init__.py、Dockerfile、README badge、CHANGELOG、docs/screening-rules.md）。
- 候选镜像 `fundana:1.8.14`：`sha256:75a425b2c92a812ca99389d7c0f8f9d914eb35e5d6e4e03c2e976f1d24ec5105`；镜像全量 **2,271 tests OK（skipped=13，290.280s）**；记录 `candidate_1_8_14_build.json`。
- 未部署；待 22:50 窗口 3/3 后重建含日历推导的最终候选并部署。

## 15. 2026-12-23 22:50 窗口与 1.8.14 部署

- **自然调度 3/3**：daily `20261223T225000-daily-3d3b1a`（trigger=auto、force=False）22:50→23:14:26 success；screen run `20261223T231123-screen-9318ce`（universe 8,777、formal 714）；publish_signature material_change；publish_precheck ok；gate `blocks=[]`、`status=warning`（validation_cross_source / valuation_unavailable / stale_publication / dsr_skill）；coverage 严格到期 7,883/8,104=97.27%（线 97%）、全量 7,975/8,799=90.64%（线 88%）；**Gen122** `057b68b1f1e4476091873e6b4320359c`，nav/metric 2026-12-23，committed，manifest `94a42fdf…`，context `bf0c9e0d34190c4f163f31c1f41f420f`；publish_verify ok。
- **forward**：daily forward 自动创建 Gen122 cohort `20261223T231123-screen-9318ce`（members 4,299、not_ready 8,628、matured 0）；Gen120/Gen121/Gen122 cohort 均 8,628 条 not_ready / 0 matured。
- **日终备份**：`backups/20261223T231447-daily`，00:00:55 完成，valid、includes_raw、13,766,365,219 字节，generation 122、nav 2026-12-23、app 1.8.13。
- **1.8.14 部署**：2026-12-24 00:02 更新 `.env`（FUNDANA_IMAGE=fundana:1.8.14、FUNDANA_IMAGE_ID=sha256:75a425b2…）→ `docker compose up -d --no-build`；api/scheduler 均 `fundana:1.8.14` healthy；healthz `1.8.14` / 100 表；`verify --db` 742 文件 `ok=true`、generation 122；publication Gen122 未被改写；Gen121 保留；`fund_style_history` style-2026.12.3 52,740 行保留（Gen121 as_of 2026-12-22 8,808 行），style-2026.12.4 行将在下一 fuse run 生效；回滚镜像 `fundana:1.8.13` 保留。证据 `deploy_1_8_14_result.json`。
