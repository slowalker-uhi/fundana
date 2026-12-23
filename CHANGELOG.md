# Changelog

本文件记录**软件版本**（镜像 `fundana:X.Y.Z` 与 Git tag `vX.Y.Z`）的可观察变更。
开发审计的"阶段"（Stage 6.x）不是软件版本，两者的对应关系见每条版本末尾的追溯行。

格式参考 [Keep a Changelog](https://keepachangelog.com/zh-CN/1.1.0/)；版本号遵循语义化版本。
每条版本的"验证"只写实际执行过的检查，未执行的一律标 PENDING。

## [1.8.14] - 2026-12-23

Stage 6.40 分类器 + 2027 推导日历补丁（已部署 2026-12-24 00:02）：`style-2026.12.4`。

### Added
- `fundana/cn_calendar.py`：2027 年交易日历推导表 `DERIVED_HOLIDAYS[2027]`（18 个工作日休市）+ `DERIVED_SOURCES[2027]`，来源为国务院 2027 放假通知（国办发明电〔2026〕10号，2026-11-05）+ 周末休市规则（含调休上班周末不开市）。
- `cn_calendar.calendar_source()/is_known()`；`coverage()` 增加 `derived_years`；`trading_day_state()` 对 2027 返回 trading/closed（2028 仍 unknown）。
- `coverage_policy.calendar_state()` 返回 `state=derived`、`official=false`、`usable=true`、`code=None`，门禁接受 2027 推导日历；`ops_health._expected_business_day()` 返回 `state=derived`。

### Fixed
- `fundana/fuse/style.py::classify_benchmark`：显式权重拆分但最大类别权重 <50% 时返回 `None`，不再用关键词兜底（修复 270044 等 45% 企业债+45% 可转债+10% 国债 被误判 `rate`）；全部 part 未写比例时仍保留关键词兜底。
- `classify`：benchmark `credit/rate` 不再覆盖法律类型 `债券型-混合二级`（018679/018830 归 `bond_secondary_enhanced`）；`债券型-混合一级` 仍按 benchmark 覆盖。
- `CLASSIFIER_VERSION` 升 `style-2026.12.4`；保留 `style-2026.12.3` 历史行，不改写 Gen121 publication。

### Verification
- 新增 `tests/test_stage640.py::ClassificationBenchmarkFallbackTest` 3 项、`tests/test_stage618_calendar.py::DerivedCalendar2027Test` 5 项；定向 192 tests OK。
- 离线影响（`style_fix_impact_result.json`）：全库 9,273 只中 183 只变化（6 孤儿 + 177 当前基金；4 只边界副作用已评审接受），Gen121 入选 714 只中 5 只变化。
- 评审决定：`style_fix_review_decision_20261223.json`；2026-12-23 22:50 自然窗口 3/3 达成（Gen122，nav 2026-12-23，714 只）后，于 2026-12-24 00:02 部署 `fundana:1.8.14`（image `sha256:75a425b2c92a812ca99389d7c0f8f9d914eb35e5d6e4e03c2e976f1d24ec5105`，tag `v1.8.14`，code commit `145a812`）：api/scheduler healthy，healthz `1.8.14` / 100 表，`verify --db` 742 文件 `ok=true`（generation 122），Gen122 未改写、Gen121 与 style-2026.12.3 历史保留。

## [1.8.13] - 2026-12-22

Stage 6.40 补丁：历史持仓逐键修复对同报告期重复 `bond_code` 行做敞口聚合。

### Fixed
- `holdings_repair._merge_duplicate_bonds`：同一报告期同一 `bond_code` 多行时，`pct_nav` 与 `market_value_wan` 分别相加；任意一侧缺失保持 `None`（不填 0）；名称保留首条非空。写入结果带 `duplicate_rows_merged` 与 `duplicate_samples`。
- 新增 `tests/test_stage640.py::HoldingsRepairDuplicateTest`；修复前剩 97 个重复键，修复后 dry-run 目标为 0。

### Verification
- `tests/test_stage640.py` 12 项；本地全量 **2,290 tests OK（skipped=13，311.347s）**；镜像 `fundana:1.8.13`（image `sha256:9ec8a968017fa1083d3229f0f5514f8642040ceff9f0cfb887deecef04033fca`，GIT_SHA `28f43ac`）全量 **2,263 tests OK（skipped=13，347.073s）**。
- 实际重跑全期修复：97 键/827 重复行聚合修复；累计 canonical 50,878、src 98、ledger 50,878；postcheck `mismatched=0`、`errors=0`、`unresolved=0`、raw_missing 180（均有替代 raw）。
- 生产 healthz `1.8.13` / 100 表；`verify --db` 739 文件 `ok=true`；CI `51080178742` success；tag `v1.8.13` peeled `28f43ac`。

## [1.8.12] - 2026-12-22

Stage 6.40 补丁：旧 `run_id` 深链页头与历史决策快照一致（UX-18）。

### Fixed
- `fundHero`：当 `?run_id=` 指向非当前 publication 的历史 run 且决策快照已加载时，页头徽章显示历史 board/rank（如「增强债榜 #2」）与「历史快照」，不再显示当前 Gen120「未入选正式榜」；当前 run 仍显示当前发布绑定。
- `capture_stage640.cjs` 旧链接检查增加「增强债榜 #2」与「历史快照」断言。

### Verification
- `tests/test_stage640.py` 10 项；本地全量 **2,288 tests OK（skipped=13，321.840s）**；镜像 `fundana:1.8.12`（image `sha256:90472a7b79412c51ab437c9db1d02b1e097850221bd5d5daad2c8b5d9a597d72`，GIT_SHA `c120fb8`）全量 **2,261 tests OK（skipped=13，346.831s）**。
- 生产 UI 21/21 checks：旧链接页头「增强债榜 #2 + 历史快照」通过；healthz `1.8.12`；CI `51073553604` success；tag `v1.8.12`。

## [1.8.11] - 2026-12-22

Stage 6.40 补丁：Windows `backup.restore` 安全处理 reports 中带冒号的 manual 日报文件名。

### Fixed
- `backup._safe_tar_members`：在 Windows（`os.name == "nt"`）解包 reports 时把成员名中的 `:` 换成 `_`，只改成员名、不改内容；返回 `reports_renamed` 映射留痕。Linux 生产解包保持原名不变。
- 新增 `tests/test_stage640.py::BackupWindowsRestoreTest`，覆盖带冒号 manual 日报 tar 的安全改名与解包。

### Verification
- `tests/test_stage640.py` 10 项；本地全量 **2,288 tests OK（skipped=13，324.629s）**；镜像 `fundana:1.8.11`（image `sha256:3fcad32b21009bfaf621dd3e368ff8ce036b66edee830cd7937345ce699f6501`，GIT_SHA `2b5c5ef`）全量 **2,261 tests OK（skipped=13，320.565s）**。
- Windows restore 端到端：合成备份 `restore ok=true`、`reports_renamed` 1 条，`manual-2026-12-20T18:06:46+08:00.json` 恢复为 `manual-2026-12-20T18_06_46+08_00.json`（`windows_restore_check.json`）。
- 生产 healthz `1.8.11` / 100 表；CI `51068441091` success；tag `v1.8.11` peeled `2b5c5ef`，Release pre-release。

## [1.8.10] - 2026-12-22

Stage 6.40 补丁：表现规则 forward cohort 支持控制组；建立 Gen120 固定前瞻 cohort。

### Changed
- `forward.create_cohort`：当 run 的 `screen_contract` 为 `screen-bond-v13-performance*` 时，控制组取 `screen_decision.passed=0` 且 `reason_codes_json` 只含表现规则失败项（低于中位/回撤超限/年化非正/同类不足）的可比较代表，不再依赖旧 `NON_FORMAL_LAYERS=("L6C","L7","L8")`；无 3 年指标/机构/定开/场内等预排除项不进入控制组。
- 新增 `tests/test_stage640.py::PerformanceForwardCohortTest`：正式名单 2、控制组 2、预排除 2 的隔离用例。

### Verification
- `tests/test_stage640.py` 9 项；镜像 `fundana:1.8.10`（image `sha256:bd46adcc2bd587503fb648139ff6df86ea64af44f924228b00d7b335a1a7b81f`，GIT_SHA `ee164dd`）全量 **2,260 tests OK（skipped=13，293.230s）**。
- 生产 Gen120 固定 cohort：`20261222T200052-screen-3eedde`，正式 711、control_style 1,446、control_risk 2,133（合计 4,290）；同日修订 `is_revision=1`，指向 Gen117 `20261221T231329-screen-f4d4aa`；CI `51066664179` success。

## [1.8.9] - 2026-12-22

Stage 6.40 补丁：受控重筛日报按单一表现榜记录正式成员变化，不再把旧观察/受限/新锐榜当作正式榜进出。

### Fixed
- `daily_report._board_changes`：当新旧 publication 任一为 `screen-bond-v13-performance*` 时，只比较正式名单（旧规则=稳健+增强，表现规则=债券基金表现榜），不再把旧观察/受限/新锐等非正式榜计入“正式榜单进出”。
- 日报 Markdown 的筛选快照对表现规则只显示「债券基金表现榜=711」，JSON 的 8 榜键保留用于旧契约兼容。
- 新增 `tests/test_stage640.py` 两个日报迁移用例；受控重筛日报用 `daily_run_id=20261222T200038-daily-19cdfc` 重新生成，绑定 Gen120。

### Verification
- `tests/test_stage640.py` 8 项；本地全量 **2,286 tests OK（skipped=13，301.470s）**；镜像 `fundana:1.8.9`（image `sha256:9869c007923249db7c5156865174b2370d775b9cb437ebf5512368b33e53461f`，GIT_SHA `da2968b`）全量 **2,259 tests OK（skipped=13，293.318s）**。
- 生产 healthz `1.8.9` / 100 表；Gen120 仍为 `9cc7f33780c94fe8b3d6c6d234928125` / 711 只；`verify --db` 739 文件 `ok=true`。
- 生产 UI 验收 **21/21 checks**、7 张 1440/390 截图、0 pageerror：新增 `daily_report_binds_gen120`、`daily_report_ui_single_board`（`债券基金表现榜 +705/-8`，无旧观察/新锐字样）、`old_run_link_frozen_view`（Gen118 增强榜 #2）。
- 受控重筛日报 `20261222T200038-daily-19cdfc#r2`（2026-12-22 21:02:01 +08:00）已绑定 Gen120，`run.daily_run_id/screen_run_id/context_id` 齐全。
- CI 最终提交 `da2968b` run `51062845071` success；tag `v1.8.9` peeled `da2968b`，Release pre-release；中间提交 `23fe1c7` 的 CI 因版本号未同步失败（已由后续提交修正，失败记录保留）。
- 补证：Gen112/115/116/118 冻结输入回放 714/710/710/711，Gen118 回放与 Gen120 生产 711 完全一致；季度快照 365 日新规则未跑赢同类等权（−0.776pp、回撤更低）；21 个冻结发布中 19 个可回放，5/10/20 日新名单收益略低于旧正式榜、回撤更高，至 2026-12-21 基本持平；严格 PIT 在 Gen118/120 复现冻结输入（0 值差），Gen116 有 2,404 行事后不可补；事件 `announced_at` 仅 8/16,877 非空，公告可见时间仍是边界。

## [1.8.8] - 2026-12-22

Stage 6.40：按最新规划把筛选重构为单一债券基金表现榜，去掉用户侧候选分层与旧规则门槛。

### Changed
- 新增 `screen.performance_v1` / `screen-bond-v13-performance-2026.12.22`：同一截止日三年复权年化为正、达到同类中位数、三年最大回撤不超过本类冻结上限（2025-12-31 季度快照 p75）；同基金只保留一个固定规则代表份额。
- 用户侧不再展示候选分层、规模分档、固定费率线、经理任职、持仓披露深度、动态分位、公司配额、Top10、核心榜与增强榜；未入选原因仅在详情中说明。
- 新增 `/api/v1/performance/ranking` 与 `/api/v1/performance/fund`；默认榜单入口改为单一表现榜，支持搜索、类型筛选、排序、详情证据、最多 3 只对比、自选、CSV；1440 与 390 首屏均可见候选行。
- 详情页当前正式身份统一显示为「债券基金表现榜」，不再用旧「纯债稳健榜」标签；历史发布仍保留旧标签与旧规则，不重写历史。

### Verification
- `tests/test_stage640.py` 6 项；本地全量 **2,284 tests OK（skipped=13，300.424s）**；最终镜像 `fundana:1.8.8`（image `sha256:221974c7896e623f5b327ba7c370dd57d99e5b5745d483a3f5466fb847ecb16a`，GIT_SHA `f74e6e1`）内全量 **2,257 tests OK（skipped=13，315.291s）**。
- 生产恢复点 `backups/20261222T185004-pre-1.8.8/20261222T185005-pre-1.8.8`：valid / PROTECTED / includes_raw，13,103,531,075 字节，recovery_point `04bf943dde1c32b284cbcaae18345965`。
- 生产发布 **Gen120** `9cc7f33780c94fe8b3d6c6d234928125`（run `20261222T200052-screen-3eedde`，context `6383ec7ea2a24c40bc4a9563b19b0a5d`，nav/metric 2026-12-21）：可比较代表 2,157，入选 **711**（8 类），无旧候选分层；`verify --db` 739 文件/`ok=true`；最终 **18/18 checks**、5 张截图、0 pageerror。
- CI 部署提交 `f74e6e1` run `51053756085` success；artifact `browser-artifacts` 655,431 字节 `sha256:edd09b89158434c9b9919d07ac1fc2924c0c14558d455f9890ade56abf23c909`；tag `v1.8.8` peeled `f74e6e1`，Release pre-release。
- 交付：`audit/deliverables/stage640/`（报告、闭环矩阵、测试结果、验收日志、截图包、代码审查包、README 索引）。

## [1.8.7] - 2026-12-22

Stage 6.39：修正增强动态研究费用/收益链/时点与硬门，修复候选证据入口与页面深链。

### Fixed
- **动态研究净收益不再重复扣持续费**：`screen.dynamic_enhanced` 升级 `enhanced_dynamic_v2`，按 `fees.model.net_return_decimal` 的真实 1 万元/365 日申购赎回现金流口径计算；管理/托管/销售服务费已在净值中计提，只展示不二次扣除；缺申购/赎回证据仍记 `missing_fee`，不填 0。
- **统一经济收益链**：365 日收益、同窗回撤与四个不重叠 90 日子窗共用 `metrics.window`/`totalreturn` 的事件复权收益链；事件按 `available_at` 截止到运行日，缺窗口/未确认步骤不参与评分。
- **独立硬门**：动态研究在业绩线后独立执行原 3 年历史、规模时点、增强绝对回撤上限（8%/8%/5%）、经理、风险与持仓资格；`holdings_no_data`/未知不冒充合格，已知持仓超限优先标注并保留与风险门重叠事实；候选按份额计分、折叠前记录合格数。
- **证据与深链**：修复基金名/详情链接把 `run_id` 拼在路径导致“未找到基金”；动态研究行新增「研究证据」独立弹窗（费用、收益链、四窗口、硬门），与「正式证据」分开；榜单异步加载加请求序号防止旧响应覆盖计数。

### 验证
- 本地全量 `python -m unittest discover -s tests -t .` → **2,278 tests OK（skipped=13，322.273s）**；最终镜像 `fundana:1.8.7`（image `sha256:8b23d1c6dd52b81f92a0d4358e046bf6aadbc472bd719a7945a53867e49b83a3`，GIT_SHA `51d462f`）内全量 → **2,251 tests OK（skipped=13，311.595s）**；`tests/test_stage639.py` 6 项 + `tests/test_stage638.py` 15 项。
- Gen116/117/118 v2 回放：Gen118 动态过线 422 份额/226 家族，硬门后研究候选 4（010803、003167、290009、530009）；016670 绝对回撤阻断、024095 3 年历史阻断；详见 `audit/2026-12-api-audit/stage639/dynamic_replay_v2_result.json`。
- 生产验收：**17/17 checks**、5 张 1440/390 截图、0 pageerror；`verify --db` 170 文件 `ok=true`；CI `50940578887` success，artifact `browser-artifacts` 655,502 字节 `sha256:3ccde23a…`；tag `v1.8.7` peeled `51d462f`，Release pre-release；详见 `audit/deliverables/stage639/`。

## [1.8.6] - 2026-12-21

Stage 6.38：增强榜单一动态业绩门研究（RESEARCH_ONLY）、等价清理、候选对比与分榜视角。

### Added
- **增强动态研究视图（RESEARCH_ONLY）**：`screen.dynamic_enhanced` 用同风格单一综合分（365 日费后净超额分位 50% + 同窗回撤分位 30% + 四个不重叠季度胜出比例分位 20%）和有效家族代表综合分中位线，复用原经理/持仓/独立风险门全链复核；净收益扣除持续费、1 万档申购费与满 1 年赎回费，缺费/缺窗口单独记原因；只读、不写 publication/screen_decision。
- **候选对比入口**：增强/稳健默认打开研究候选视图，分别展示正式入选、持仓待核、接近门槛与动态研究；支持单项约束包含筛选（如「单一信用发行人集中度」命中 15 个份额）、分页、证据弹窗、对比与导出；证据/详情绑定冻结 run。
- **分榜视角**：核心精选/长期核心为筛选视角，收益精选为组合工具（不足分散条件时明确提示），观察/受限按实际状态展示冻结持仓结论（已证超限单独标红），新锐按短历史标注无冻结结论。

### Changed
- **等价清理（名单/排序/资格/风险不变）**：增强 L6E 正式路径去掉与 L5 重复且恒过的规模票（6 项≥4 等价旧 5/7，历史冻结证据保留旧义）；稳健固定综合分 62 合并进 L7 动态 composite 实际较严阈值（保留 exit 滞回、缺阈值与动态线高于固定线语义），同一综合分只比较一次。
- **发布绑定**：`holdings_review.pending` 默认取最新已提交 publication run（研究 run 不串版），支持 `reason` 单项包含与 `board` 过滤；`decision.view` 默认同样绑定 publication run。
- **榜单行持仓状态**：`/rankings` 与 CSV 增加 `holdings_state/holdings_label/unknown_constraints/violated_constraints`，观察榜已证超限不再被读成可投候选。

### 验证
- 本地全量 `python -m unittest discover -s tests -t .` → **2,271 tests OK（skipped=13，312.443s）**；最终镜像 `fundana:1.8.6`（image `sha256:e1c839a11bb7cc0e7a0e6b4c611e1878947d7ee98c662464e707c3049f0a223b`，GIT_SHA `18e5ff4`）内全量 → **2,244 tests OK（skipped=13，289.532s）**；`tests/test_stage638.py` 15 项。
- 基线回放：Gen112/115/116 冻结输入逐份额/逐家族回放，旧/新等价清理差异 0；Gen116 增强 894→26→18→2、仅去严格叠加诊断 55 份额/41 家族；动态研究回放 428 过线份额/229 家族/6 研究候选（RESEARCH_ONLY，不是正式增量）。
- 生产验收：**36/36 checks**、14 张 1440/390 截图、0 pageerror；`verify --db` 170 文件 `ok=true`；CI `50715774546` success，artifact `browser-artifacts` 655,704 字节 `sha256:a82c9222…`；tag `v1.8.6` peeled `18e5ff4`，Release pre-release；详见 `audit/deliverables/stage638/`。

## [1.8.5] - 2026-12-20

Stage 6.37：冻结持仓待核口径、双榜漏斗与分榜变化、榜单行「筛选时证据」、定期报告中文断行与地方政府债解析。

### Fixed
- **持仓待核默认读冻结决策**：`screen.holdings_review.pending` 默认只返回最终 L8H 且冻结状态为 `holdings_unknown` 的份额；历史 L2/L3 原因码前缀扫到的早期淘汰/已证超限不再混入。`/api/v1/review/holdings` 与 `fundana holdings-review` 默认 `source=frozen`，显式 `source=current` 才按当前输入重算并标 `current_recomputed`。
- **双榜漏斗与折叠解释**：`api/board_layers` 返回全量→基础门→业绩准入→动态/经理→待核/超限→全门通过→正式的分层计数；家族折叠显示代表份额与名次，公司上限显示本榜已占名额的同公司基金；接近门槛显示增强严格七项通过数/要求。`screen.engine` 的 `board_trim_json` 保留全部正式双榜折叠明细 `items`。
- **变化中心按榜隔离**：`api/changes.ranking_changes(board=...)` 与页面请求按当前正式榜过滤；增强榜不再显示稳健榜的「合格未展示 3 只」。
- **榜单行筛选时证据**：正式榜与候选分层行可打开只读证据卡，显示冻结门槛逐项通过/失败、持仓约束下界/上界/限值与报告证据；`api/decision.view` 返回冻结 `holdings_eligibility` 与 `risk_summary`。
- **定期报告解析**：`report_evidence.parse_allocation` 容忍中文词内空格/换行（修复「政策 性金融债」漏读），支持报告模板单列的「地方政府债」并从非利率上界扣减；缺失政策性金融债行不再标 `complete=1`。`PARSER_VERSION=report-evidence-2026.12.2`。

### 验证
- 本地全量 `python -m unittest discover -s tests -t .` → **2,256 tests OK（skipped=13，324.166s）**；最终候选镜像 `fundana:1.8.5`（image `sha256:10bef62bed54371504574be01d76d01731fa28d27dbb39dbc197ce74c8a98045`，GIT_SHA `ab7fa28`）内全量 → **2,229 tests OK（skipped=13，274.475s）**；`tests/test_stage637.py` 5 项。
- 生产验收（Gen115，8091）：**17/17 checks**、5 张 1440/390 截图、0 pageerror；稳健 12 / 增强 2、持仓待核 91/16（冻结复核 107）、折叠 4/0、变化中心增强榜 `合格未展示 0`、待核约束上下界与证据弹窗可用；`verify --db` 通过（170 文件，`ok=true`）。
- 证据补录：`009219`/`003039`/`003040`/`020060` 四只 PDF 原文哈希落库（`official_report_pdf`），重筛仅 4 只 L8H→L9、稳健正式 +3（003039、020060、009219），003040 同家族折叠；增强不变。014712 断行修复后 `complete=1`（政策性金融债 10.94%、非利率上界 110.66%）仍待核。
- 备份/恢复：`backups/20261220T163758-pre-1.8.5`（valid、PROTECTED、含 raw、12,440,091,785 字节、Gen114）已登记；主机恢复 DB/raw/state + Linux 卷解包 reports，隔离 8092 启动 1.8.5 核对 Gen114 9/2、待核 111、日报 r3 通过；Windows 主机直接解 reports 因 `+08:00` 冒号文件名失败，跨平台恢复脚本仍待修。
- CI：部署提交 `ab7fa28` 的 run `50604510822` success，artifact `browser-artifacts` 667,623 字节 digest `sha256:817ebac1…`；tag `v1.8.5` 指向 `ab7fa28`，Release 已创建；详见 `audit/deliverables/stage637/`。
- 未完成：2027 官方交易日历、自然调度 3/3、压力事件复投、严格 PIT、独立供应商可比、持仓待核 91/16、策略 IC/DSR、更早季度巡检与 Q1/Q2 raw_missing 10、Windows 主机 `backup.restore` reports 冒号文件名。

## [1.8.4] - 2026-12-20

Stage 6.36：收紧报价缺口口径、区分推断分红证据、修复筛选重放费用语义、冻结榜单输入字段并分离当前申购状态，策略成熟度按当前契约统计。

### Fixed
- **报价缺口口径**：`fees.model.quote` 接受 `max_gap_days/coverage_grace_days`，API 传入生产 `risk.max_gap_days`；`008146`、`021569` 等超过 14 天缺口的窗口不再出“已确认”基础收益。
- **推断分红证据**：窗口含 `distribution_inferred_rows` 或累计模型降级时 `nav_return_evidence=partial`，与详情「部分口径」一致；不再标 `confirmed`。
- **筛选重放费用**：`screen.pit._candidate` 在快照无申购档且无挂牌价时保持 `cost_1y_pct=None`；有挂牌价按挂牌原价，修复 `010053` 重放误算 0.90% 的 L4 差异。
- **发布冻结输入**：`publish/builder.py` 的榜单 CSV 改用 `screen_run_input` 的规模/份额/费率/经理任期/申购状态/家族；`api/rankings.py` 不再从当前 `fund_manager_tenure` 读取任期；`api/server.py` 保留冻结 `buyable_state/purchase_status`，当前状态另列 `current_buyable_*`。
- **PIT 补全披露**：`metrics/pit.py` 记录 `filled_periods`、`daily_total_rows`、`daily_undefined_rows`，门禁 `pit_provenance` 明示最新表补全行数；不改变现有指标可用性判定。
- **策略证据范围**：`strategy_evidence.snapshot(formula_contract=...)` 的成熟队列/观测只统计当前契约，另列 `all_matured_*`；Gen114 当前契约成熟队列 0，等级回到 `LEVEL_1_RESEARCH`。

### 验证
- 本地全量 `python -m unittest discover -s tests -t .` → **2,251 tests OK（skipped=13，305.679s）**；最终候选镜像 `fundana:1.8.4`（image `sha256:baa15985…`，GIT_SHA `f3053c5`）内全量 → **2,224 tests OK（skipped=13，291.897s）**；`tests/test_stage636.py` 7 项；定向回归 273 项通过（skipped=1）。
- 只读生产卷金丝雀与部署后生产（8091）均 **12/12 checks**、3 张 1440/390 截图、0 pageerror；008146/021569 报价 null+invalid，000032 3.8407%+partial，010803 797 天/限大额/当前可申购，000469 31.13 亿，策略 `LEVEL_1_RESEARCH`（当前契约成熟 0 / 全库 13）。
- CI：部署提交 `f3053c5` 的 run `50595947249` success，artifact `browser-artifacts` 661,744 字节 digest `sha256:73886f96…`；Gen114/r3 保持不变，备份仍仅 `20261220T111203-periodic`；详见 `audit/deliverables/stage636/`。
- 未完成：2027 官方交易日历、自然调度 3/3、隔离恢复启动、压力事件复投、严格 PIT、独立供应商可比、持仓待核 95/16、策略 IC/DSR、更早季度巡检与 Q1/Q2 raw_missing 10。

## [1.8.3] - 2026-12-20

Stage 6.35：统一费用情景的收益/成本口径，补齐自选成本、覆盖分母文案、窄屏证据入口与备份失败退避。

### Fixed
- **报价基础收益统一经济收益链**：`fees.model.quote` 在生产库改用 `metrics.engine.load_series`、`window.build_window`、`totalreturn.load_events` 与 `window.resolve_returns`，与详情/对比同截止日、同窗口；不再用供应商两位小数日增长率替代。窗口无效、事件证据不可用或存在未确认步骤时返回空并带原因，不再用 365 天指标顶替请求持有期。报价附带 `nav_return_end_date / nav_return_basis / nav_return_evidence`，详情费用卡展示。
- **自选成本与当前费用同源**：自选列表/CSV 改用 `effective_purchase_fees + holding_cost` 计算 1 年成本，显示持续费与 1 万元档申购费；缺档且无挂牌价显示成本待确认，不按一折或 0 估算。
- **覆盖证据严格/普通到期分开**：`publish.gate.coverage_evidence_check` 优先展示严格到期并标注普通到期仅对照；日报 Markdown 与页面把「缺行 78」明确归到普通到期分母。
- **候选分层窄屏可用**：≤760px 时候选分层表改为卡片布局，首屏直接看到基金、状态/缺项、对比与「证据」入口；证据入口直达详情持仓风险证据卡片。
- **备份失败退避**：退避从失败结束时刻起算并持久化 `last_backup_try_at`；长失败/重启不会立即重试；`backup_due/backup_ready` 支持显式 `now`，便于确定性测试。

### 验证
- 本地全量 `python -m unittest discover -s tests -t .` → **2,244 tests OK（skipped=13，298.400s）**；最终候选镜像 `fundana:1.8.3`（image `sha256:f2232231…`，GIT_SHA `7588c41`）内全量 → **2,217 tests OK（skipped=13，291.956s）**；`tests/test_stage635.py` 7 项（报价经济收益链、无效窗口不回退、事件表失败、自选真实成本/缺档、覆盖证据严格措辞、备份失败退避）；`tests.test_release_version` 通过。
- 只读生产卷金丝雀（端口 8092）与部署后生产（8091）均 **15/15 checks**、6 张 1440/390 截图、0 pageerror；`003167` 365 天报价基础收益 2.7030% 与详情/对比一致；自选 5 条成本与依据一致；覆盖严格 98.41% / 普通 99.07% 未变。
- CI：部署提交 `7588c41` 的 run `50585789839` success，artifact `browser-artifacts` 661,333 字节 digest `sha256:c89af362…`；Gen114/r3 保持不变，备份仍仅 `20261220T111203-periodic`；详见 `audit/deliverables/stage635/`。
- 全量 `backup --verify` 通过（`ok=true`、`problems=[]`、`quick_check=ok`，12.32GB）；隔离恢复启动、自然调度 3/3、2027 官方交易日历、持仓待核 95/16、策略 IC/DSR、更早季度巡检与 Q1/Q2 raw_missing 10 待完成。

## [1.8.2] - 2026-12-20

Stage 6.34：修复分红重复计入、统一真实成本口径、补全日期诊断、备份轮换与周末调度、研究分层状态与证据展示。

### Fixed
- **收益链分红去重**：同一除息日同金额的多来源分红（`em_dividend` + `em_pzd`）只计一次，避免 009615/003167 等一年/两年/三年收益被重复抬高。
- **成本口径统一**：基金对比页、发布产物 `decisions/*.json`、同家族份额比较都改用 1 万元档真实申购费；缺费率档且无挂牌价时成本未知，不按 0 或一折估算；`fees.model.pick_purchase` 跳过无金额边界的固定费档。
- **日期诊断完整**：`validate.cross.summarize` 不再用目标日 SQL 过滤提前丢弃非目标/无法判定/疑似错位行；`date_issue`/`date_buckets` 与 `comparable` 分开，发布门禁摘要明确区分严格到期与普通到期。
- **备份有界轮换**：先落 manifest 再轮换，日常备份真正只留最新 1 份；无效/失败包不占日常名额且最多保留 1 份；`guards.retention_plan` 不再让无效新包挤掉有效旧包。
- **调度备份独立运行**：等待下一个交易窗口期间也检查备份到期；周末/节假日按 20h 间隔补备；备份失败按 600s 退避重试，不再忙循环。
- **研究页状态与证据**：分层切换后按钮与说明同步更新；分层卡片显示当前排序指标、实际指标截止日、成本构成（持续费+申购费）或「成本待确认」。

### 验证
- 本地全量 `python -m unittest discover -s tests -t .` → **2,237 tests OK（skipped=13，304.990s）**；最终候选镜像 `fundana:1.8.2`（image `sha256:c0bb6ad1…`，GIT_SHA `7b8e067`）内全量 → **2,210 tests OK（skipped=13，297.172s）**；`tests/test_stage634.py` 7 项（分红去重/成本一致性/日期诊断/门禁口径）、`tests/test_stage618_forward.py` 日期健壮性修正。
- CI：部署提交 `7b8e067` 的 run `50573648131` success（backend/browser/frontend-static-verified），artifact `browser-artifacts` 651,297 字节 digest `sha256:23fdb9c9…`；tag `v1.8.2` 指向 `7b8e067`。
- 生产：Gen114 `02ee93f8…`（稳健正式 9 / 研究 104 / 待核 95 / 超限 2 / 接近 481；增强正式 2 / 研究 18 / 待核 16 / 接近 49；八榜 stable 9/enhanced 2/core 2/core10 1/long 1/watch 88/locked 9/rookie 30）；覆盖严格到期 8,351/8,486=98.41%、全量 8,455/8,770=96.41%、证据构成 8,351/0/0/78；日期诊断疑似 1 / 无法定位 214 / 2.46%；009615 一年收益 6.0024%→3.2573%；022842 对比成本 1.03%、010803 0.46%、010053 成本未知；日报 `manual-2026-12-20T11:59:33+08:00#r3`；备份仅 `20261220T111203-periodic`（PROTECTED，含 raw，旧两份已清理）；生产验收 28/28 checks、9 张 1440/390 截图、0 pageerror；详见 `audit/deliverables/stage634/`。
- 未完成：连续 3 个应披露交易日自然调度验收、策略 IC 置信区间下界与 DSR≥0.95、稳健 95/增强 16 只持仓待核、更早季度巡检与 Q1/Q2 raw_missing 10、10GB `backup --verify` 超时。

## [1.8.1] - 2026-12-18

Stage 6.33.1：备份有界保留，防止备份目录无限累积。

### Fixed
- 日常备份默认保留策略由 `keep_daily=7 + keep_weekly=4` 收紧为 **只保留最新 1 份**（`keep_daily=1, keep_weekly=0`）；`fundana backup` 与 `fundana backup-retention` 默认值同步。
- 容器调度器 `run_backup` 显式传入 `--keep-daily 1 --keep-weekly 0`，并支持 `FUNDANA_BACKUP_KEEP_DAILY` / `FUNDANA_BACKUP_KEEP_WEEKLY` 覆盖；`compose.yaml` 写入默认值 1/0。
- 迁移前/里程碑的 `pre-*` / `milestone-*` 备份仍自动标 `PROTECTED` 并独立保留，不受日常保留策略删除。
- 新增回归测试：调度备份 argv 有界、默认 `prune_old()` 只保留最新一份。

### 验证
- `tests.test_release_version`、`tests.test_batch_e`、`tests.test_stage618_backup_layout`、`tests.test_stage612`、`tests.test_docker_scheduler` 共 130 项通过（skipped=1）；1.8.1 已部署，`/api/v1/healthz` 返回 `code_version=1.8.1`，调度器 `backup-retention` dry-run 显示只保留最新 1 份。

## [1.8.0] - 2026-12-17

Stage 6.33：净值校验目标日纠错、外部 API 能力矩阵、分红事实与日期证据、基金分类/真实成本修复、研究筛选与自动调度可靠性。

### Added / Fixed
- 净值交叉校验：状态快照强制实时获取（禁缓存）；`check_daily` 仅把 `date_a == date_b == nav_as_of` 计入可比/通过，非目标日独立 `non_target_date`；门禁缺少目标日可比或正式候选未逐只完成目标日校验时阻断；统一 `validation.cross_sample_n`。
- API 能力矩阵：新增 `audit/2026-12-api-audit/stage633/api_audit.py` 实测全部关键公开接口；记录30000条接口上限与字段/分页/来源独立性；缺申购费不再默认免费。
- 日期证据与分红：`em_lsjz_nav` 解析 FSRQ/DWJZ/LJJZ/JZZZL/SGZT/SHZT/FHFCZ/FHFCZ10/FHSP；`navresolve.confirm_from_lsjz` 与 `nav-evidence-repair` 逐只核验升级 `provider_dated`；`universe._evidence_block` 计入 `provider_dated`。新增 `dividends` 采集（历史净值 + 分红公告核验）写 `fund_corporate_action`；收益链优先确认分红，避免与派生分红重复计入。
- 基金分类：清理“中国债券总指数”误命中“国债”的字符串匹配；`risk_gate.is_rate_like` 不再把全部指数基金自动当利率债；风格证据记录法律类型/管理方式/实际敞口。
- 持仓证据：完整披露门槛 85%→98%；不再仅凭持仓合计>110% 判污染（需同时显著超债券占净比）；报告证据不完整抓取不覆盖既有完整记录。
- 真实成本：新增迁移 `0083_purchase_fee_snapshot.sql`；`effective_purchase_fees` 按真实金额匹配 `fund_fee_tier` 的 `discount_pct/rate_pct/fixed_cny`；取消统一一折假设；筛选快照与榜单 SQL 使用有效申购费。
- 研究体验：候选分层 API 返回 1周/1月/3月/6月/1年收益、真实 Sharpe/Sortino/Calmar、成本、规模、任职天数、申购状态与风险报告期；前端修复排序字段（不再回退 ret_1y），新增分层多维筛选（收益/回撤/成本/规模/任职/申购状态）与 CSV 字段；详情展示通过项/未通过项。
- 调度与发布：容器调度器改为 07:30/22:50，按交易日跳过节假、受控跳过（覆盖不足/未证实标签）有界重试、失败告警；心跳记录 generation/publication/refresh/screen/publish 阶段；`signature.should_skip` 禁止 force 重发相同内容；签名仅读取本轮公式契约；签名/预检查异常 fail-closed。

### 验证
- 本地全量 `python -m unittest discover -s tests -t .` → **2,225 tests OK（skipped=13，287.676s）**；最终候选镜像 `fundana:1.8.0`（image `sha256:3ffd7c79…`，GIT_SHA `db2d670`）内全量 → **2,198 tests OK（skipped=13，285.966s）**；`tests/test_stage633.py` 9 项（目标日/分类/成本/签名/分红/证据口径）、`tests/test_stage626.py` 新增 1 项（collect 运行不遮蔽 rescreen 上下文）。
- CI：部署提交 `db2d670` 的 run `49995392402` success（backend/browser/frontend-static-verified），artifact `browser-artifacts` 651,245 字节 digest `sha256:88c0658f…`；tag `v1.8.0` 指向 `db2d670`。
- 生产：Gen111 `3d0892f5…`（稳健 11/研究 115/待核 104/超限 2/接近 592；增强 2/研究 15/待核 13/接近 67）；目标日校验 unit_nav pass 7,897、non_target 570、undetermined 249、0 不一致，13/13 正式候选通过；覆盖到期 97.4619%、全量 90.2238%；2026-12-16 NAV 7,902 行日期证据 NULL=0；2026Q3 报告证据 18/18 完整；Q1/Q2 持仓修复 15,275 键/修复 4,250/复跑 0；分红 4 confirmed；日报 `manual-2026-12-17T14:35:33+08:00#r10`；生产验收 20/20 checks、8 张 1440/390 截图、0 pageerror；总报告见 `audit/deliverables/stage633/`。
- 未完成：连续 3 个应披露交易日自然调度验收、策略 IC 置信区间下界与 DSR≥0.95、稳健 104/增强 13 只持仓待核证据、无法获得完整组合/发行人集中度/评级/精确久期/历史逐日限购等 API 边界。

## [1.7.0] - 2026-12-17

Stage 6.32：全量持仓污染治理、定期报告债券分类证据、持仓风险上界修正、净值日期证据与双榜研究体验升级。

### Added / Fixed
- 持仓修复：`holdings_repair.repair_from_raw` 真实重算 raw SHA256、按抓取时间选择当时有效版本（不再按行数最多）、SQL 报告期过滤、`offset/as_of` 分批、逐键 SAVEPOINT 原子事务、raw 缺失隔离到 `fund_holding_quarantine` 并记录原因；`--from-raw` 支持全量 2026Q3 巡检。
- 新增 `fund_report_evidence` 表与 `report_evidence` 模块：抓取定期报告公告列表/正文（原始响应落 raw_object），解析 5.4 按债券品种分类的债券投资组合，保存公告 ID、披露日期、原始 SHA、政策性金融债子项、可转债披露（明确区分“—/0”与缺失）、非利率类上界；解析不完整显式标 `complete=0`。
- 持仓风险证据：同一报告期报告分类可收紧可转债与信用发行人上界（不改阈值）；`partial_deep` 不再把全部行数当作完整前十大排序；`report_evidence` 随持仓资格输出；已知超限仍优先于未知。
- `collect_pzd_one` 新采集净值写入 `provider_dated`（保留已有更强证据）；新增 `nav-evidence-repair` 逐条核对原始响应后修复历史 NULL 日期证据；覆盖证据新增到期证据构成（已证/历史兼容/未证/缺行），日报显式列示。
- 榜单/前端：候选分层新增「研究候选」；API 返回筛选漏斗与 `research_candidates`；分层视图支持搜索、风格、同家族去重、排序、分页；CSV 最大回撤按百分比输出；增强榜空榜解释改为真实筛选漏斗（准入/未通过/经理门/持仓待核/正式），移除旧 7 项硬编码与 418 误计数；详情新增「持仓风险证据」卡片（下界/上界/限值/结论/报告证据）。
- 研究实验：`audit/2026-12-api-audit/stage632/strategy_ablation.py` 提供当前截面消融（A 稳健综合分重复约束、B 增强严格七项边际价值），明确标记 RESEARCH_ONLY；未改正式阈值。

### 验证
- 本地全量：`python -m unittest discover -s tests -t .` → **2,215 tests OK（skipped=13，307.2s）**；`tests/test_stage632.py` 6 项（报告分类解析、raw SHA 校验、`decide` 证据构成透传、日报覆盖证据读取）与相关覆盖/持仓测试通过。
- CI：`49965092592`（部署提交 `39c08e0`）backend / frontend-static-verified / browser 全部 success；artifact `browser-artifacts` sha256 `077fc019…`。
- 生产（`fundana:1.7.0`，image `sha256:c1911a1a…`，迁移 0082）：2026Q3 全量持仓修复 `20261217T103825-holdings-repair-6de646` 扫描 7,897 键、修复 3,135 键、unresolved=0、sha_errors=0；复跑 dry-run `mismatched=0`（20 个缺失 raw sha 版本被跳过，所有键均有可用版本，quarantine 0）。定期报告证据 15 只增强 L8H 候选/010803：10 只 `complete=1`（含 010803 债券合计 94.07、政策性金融债 62.60、可转债 0、非利率上界 10.02；003167 非利率上界 7.23），5 只解析不完整显式 `complete=0`。净值日期证据修复后 2026-12-16 共 7,902 行、`date_evidence` NULL=0（provider_dated 1,629 / change 6,263 / flat_unproven 10）。11:00 daily 正常门禁发布 **Gen109** `0f64cdef…`（`20261217T110543-screen-d5bbc0`），稳健正式 11 / 研究候选 114，增强正式 2（010803、003167）/ 持仓待核 13；日报 `20261217T110002-daily-652e87#r8` 显示证据构成（已证 7,785 / 历史兼容 0 / 未证 10 / 缺行 144）。
- 生产页面验收：`audit/ui/stage632/deployed/` 17/17 checks、8 张 1440/390 截图、0 pageerror。

## [1.6.0] - 2026-12-17

Stage 6.31：持仓跨季度污染修复、债券分类纠正、目标日 ETF 补采、Gen105/106 正式发布（12.6 + 独立名额）与榜单真实性/布局修正。

### Added / Fixed
- 持仓跨季度污染：`collect_zqcc_one`/`collect_zqcc_year` 改为整期替换；`fuse.style` 重写 canonical 前先删除该期旧行；新增 `holdings-repair --from-raw`（校验 raw SHA256，按报告期重建 `src_zqcc_holding` / `fund_holding_bond` / 披露版本台账），不重新请求、不猜测数据。修复 146 只风险候选、186 个报告期键：80 个 src 期被整期替换、186 个 canonical 期重写、185 条 `cross_quarter_repair` 版本；010803 2026Q3 从 9 行 65.63% 恢复为原始披露 5 行 45.41%。
- 债券分类：`classify_bond_name` 先认名称（国开/农发/国债、二级资本债/永续债、转债），代码前缀仅用于六位交易所代码；修复 110209（11国开09）被误判可转债、132380049 等九位银行间代码被误判可转债；014257/015771 由 `bond_convertible` 纠正为 `bond_pure`。
- 目标日缺口补采：`plan_gaps` 支持 `prefer_etf`，目标日优先 53 只日频债券 ETF；`gap_recovery_batch` 40→80、`round_cap` 100→120。09:12 daily 补采 53 只 ETF 净值，12-16 严格到期覆盖 7,785/7,998=97.3368%、全量 7,900/8,756=90.2238%，正式发布 Gen105（随后 Gen106 为修复 9 只新增风险候选的持仓重跑）。
- 榜单分层：`board_layers` 从已发布版本 `publication_gate` 读取冻结的配额模式（Gen104 coupled 不再冒充独立 50 只）；`holdings_violation` 与 `holdings_pending` 分离（017509、002807 等已知超限不再显示为待核）；前端新增「持仓超限」分层、切榜 URL 同步、候选分层 CSV 导出、榜单主表上移到变化中心之前；增强榜 0 只时如实显示 0 与 15 只持仓待核/64 只接近门槛。
- 正式发布 Gen105（`a81f7024…`）→ Gen106（`2b9a08ee…`）：冻结 `fundana-risk-2026.12.6`、nav/metric 2026-12-16、双榜独立名额（各 50）；稳健榜正式 **11** 只、合格未展示 0、持仓待核 102、持仓超限 2、接近门槛 594；增强榜正式 0 只（010803 修复后证据不足，15 只持仓待核、64 只接近门槛）。

### 验证
- CI `49945012106`/`49943763163` 失败原因仅为 CHANGELOG 顶版本仍为 1.5.0（`test_changelog_top_version_matches`）；补齐本节后 CI `49952403466`（0af7c76）backend/browser/frontend-static success，image 两 job 默认手动跳过；artifact browser-artifacts sha256 `8e7e97f6…`。
- 本地：全量 2209 tests OK（skipped 13，293.7s）；`tests/test_stage631.py` 3 项通过；相关持仓测试 55 项通过。
- 生产验收：`audit/ui/stage631/deployed/` 19/19 checks、8 张截图、0 pageerror；覆盖 Gen106/12.6/独立名额、稳健 11 只、增强 0 只、持仓超限分层、主表首屏、切榜 URL、移动端无溢出。
- 恢复点：`backups/20261217T083733-pre-1.6.0`（valid/protected/含 raw，10,750,992,665 字节，recovery_point `2182752883f34ae6d2799f60ffa16182`）。

## [1.5.0] - 2026-12-17

Stage 6.30：榜单候选分层与双榜独立名额、持仓待核与接近门槛可见、收益尖峰脏行修复、自然日更恢复。

### Added / Fixed
- 双榜改为独立展示上限（`FORMAL_BOARD_QUOTA_MODE=independent`，稳健/增强各 50 只）：稳健榜 12 只合格候选不再因增强榜 1 只被压到 3 只；`board_ratio` 在独立模式不适用。
- 新增 `GET /api/v1/rankings/layers?board=` 与榜单页「候选分层」条：正式入选 / 全部合格候选 / 持仓待核 / 接近门槛，均带未展示原因与对比/自选操作，`layer=` 可深链。
- 增强观察池修正：按 `checks_total − checks_passed == 1` 取真实仅差一项（原写死 `<6` 混入 8–10/11），说明改为动态正式数量；评价年化列不再冒称「1年年化」。
- 收益契约 `fundana-risk-2026.12.6`：剔除孤立累计分配尖峰脏行（006934 2022-01-16、009284 2024-02-25 周末异常观测）；剔除后 d 仍下降的窗口拒绝模型退回 growth（000465 5 年伪分配 178 次 → 降级 18.11%）。
- 同类分位母体排除降级/不可比样本；市场概览只统计同实际截止日、可比、非降级样本；三年图抽稀保留真实缺口标记。
- 自然净值快照不再复用缓存（`allow_cache=False`）：17:38 空快照被 22:50 复用导致 controlled_skip；日更每天仅两次请求。

### 验证
- CI `49838550224`（3b409eb）与 `49852419610`（c169557）backend/browser/frontend-static 成功（image 两 job 默认手动跳过；browser artifact sha256 `9b722318…`）；本地全量 2206 tests OK（skipped 13），新增 `tests/test_stage630.py` 6 项。
- 生产 `fundana:1.5.0`（image `sha256:9dcc9b9c2f1119c0b770f8964ed66bd0008c4c6ba2b1936acf7d5f18cba76cf6`，GIT_SHA `c169557`）：28/28 检查通过、10 张截图、0 pageerror；候选分层 稳健 3/12/9/4/101/623、增强 1/1/0/0/17/66；增强观察池 36/66；收益 006934 5 年 15.652089%、009284 3/5 年 10.771007%/14.711921%、000465 5 年 18.112832%（降级）；00:32 daily 真实写 12-16 NAV 7,849 行。
- Gen104 恢复点 `backups/20261216T235245-pre-1.5.0`（valid/protected/含 raw，recovery_point `a2edf20b…`）；12-16 严格到期覆盖 96.6742%（差 27 只）→ 两次 manual daily `controlled_skip`，12.6 与独立名额尚未进入新 publication（Gen104 仍冻结 12.3）。tail `fundana-tail-2026.12.6` 已生成。交付见 `audit/deliverables/stage630/`。

## [1.4.0] - 2026-12-16

Stage 6.29：收益依据可核验、榜单排序与发布快照一致、首页→榜单→自选研究流程联动。

### Added / Fixed
- 修复真实分红基金长周期被误判回退：高频伪分配检测改用「累计分配 d=acc−unit 的漂移占比」判定（真实分红基金 <2%、伪分配基金 >75%），010803 3/5 年回到 10.0164%/16.0417%、472007 5 年 17.2482%、008875 3/5 年 10.0033%/15.9421%，与公开分红逐笔复算一致；161626/720002 仍按 partial 降级。公式契约升 `fundana-risk-2026.12.5`（tail/forward 同步 2026.12.5）。
- 榜单排序/分页改在发布快照回放之后（`sorting.sort_rows`），修复「按一年收益降序、展示 8.81% 的 000465 排第 19 行」及 CSV 同错序。
- 基金详情新增「收益依据与数据可信度」卡片（`/api/v1/funds/<code>` 的 `return_basis_card`）：逐周期收益依据、证据状态（可核验/部分口径/降级/不出数）、分红拆分事件证据、近一年交易日缺口。
- 首页研究摘要四个入口分别直达 `#/rankings?change=formal|returned|exited|hidden`；榜单变化中心支持分类筛选与对比/自选操作；自选快捷筛选进 URL 并随 CSV 导出；跟踪榜区分首次与回归。
- 日报修复 `_metric_of_run` 缺 cfg 的 NameError 回退：分别记录记录数/至少一周期有值/近1年有值/近1年实际截止同日；`_coverage` 对明确但查不到的 context 不再回退到最新合格；报告修订可显式绑定真实业务 daily（`business_daily_run_id`）。
- forward `_chain` 与 tail 继承主指标的未确认步骤失效合同：存在未确认步骤时不出数。
- 日报 `_business_status`：controlled_skip 优先使用本轮自身原因（不再被早退导致的 `coverage_evidence_missing` 覆盖）。
- 历史缺口：`nav-fuse --source dj_nav` 补齐 6 只重点基金 2026-11-17 + 019161 2023-10-11 共 7 行（`provider_dated`）。
- 验证：CI 49825648746（93b6fcd）backend/browser/frontend-static 成功（image 两 job 默认手动跳过）；本地全量 2200 tests OK；生产 27/27 checks、10 张截图、0 pageerror；Gen104 恢复点 `backups/20261216T215559-pre-1.4.0` valid/protected/含 raw；自然 22:50 daily 仍被 snapshot_guard 阻断（12.5 尚未进入新 publication）。交付见 `audit/deliverables/stage629/`。

## [1.3.0] - 2026-12-16

Stage 6.28：收益真实性回归修复、榜单变化中心、退出原因、首页研究工作台与自选增强。

### Added / Fixed
- 修正收益推断模型：高频伪分配（如 161626 106 次、720002 105 次）整窗拒绝并退回 growth，159110 保留供应商确认的现金分红；前瞻 `_chain` 直接复用生产精确收益路径。公式契约升为 `fundana-risk-2026.12.4`（tail/forward 同步 2026.12.4），旧 12.3 保留。
- 补齐 20 只 ETF 后 `--changed-only` 会按 NAV 签名/截止日识别并重算真实过期指标。
- 新增 `/api/v1/rankings/changes`：正式榜进出、重入、退出原因、通过筛选但受配额/公司/家族约束未展示的基金。
- 榜单页新增「本期榜单变化」卡片；首页新增「今日研究摘要」工作台（正式候选、自选动态、变化计数）；自选增加本期变化列、快速筛选并消除重复请求与全表 NAV 扫描。
- 规则：AGENTS.md 新增 VISIBLE-ITERATION-01，每轮必须有生产可见交付，按最新报告与截图调整优先级，限制无意义实验。

- 验证：CI 49793148378 五 job success（backend/browser/frontend/image/image-verify）；生产 7 图 16 checks 全 pass、0 pageerror；日报 r6 qualified；当前指标 12.4 全量 8,924。限制：新备份 1200s 超时无 manifest，不声明成功；自动 daily snapshot_guard、11-17 历史断层、前瞻 cohort 与策略 IC/DSR 未完成。

## [1.2.0] - 2026-12-16

Stage 6.27：数据完整性、经济收益精度、分类口径与正式榜范围修复。

### Added / Fixed
- 缺口发现不再先按代码截断 500 只；完整候选进入优先级队列，生产目标日发现 903 只、超预算的 403 只全部入队。
- 定向补齐 20 只 ETF 目标日净值（20/20、14,676 行），strict 覆盖 7752/7991=97.0091%、full 7852/8746=89.7782%，提交 Gen104。
- 公式契约 `fundana-risk-2026.12.3`：普通日按四位单位净值环比，登记事件优先，未登记分配由 Δacc−Δnav 还原并标 partial；指标、对比、回撤、tail 与 forward 同路径。472007=3.0559%、013492=1.9733%、008875=3.4839%、004401=−13.4201%。
- 详情/对比 formal_member 只认 FORMAL_BOARDS，其他同版本榜位只进 published_boards。
- 政策性金融债不再先命中“金融债”被误分信用债；同类分位限定同契约、同截止日、confirmed，并使用 raw 比率。
- 对比截止日不再被无效基金拖回旧日期；交易日历缺口标记使长假不误报、真实 11-17 缺失仍断线。
- 移动端榜单卡片 CSS 字面量 `\\n` 修复；手工 publish 按绑定上下文读取 pools。
- 验证：本地 2186 tests OK skipped=13；CI 49766783316 五 job success；生产 verify --db --fast 176 文件 problems=[]；12 图 14 checks 全 pass。
- 已知限制：自动 daily 被 snapshot_guard 正确阻断，本轮 Gen104 为受控恢复发布，自然 3/3 与 policy 5 日仍 PENDING；11-17 历史断层、公告级事件证据与策略 IC/DSR 未完成。

## [1.1.1] - 2026-12-16

Stage 6.26：缺口补采与候选覆盖脱钩、可信经济对比与真实日期轴、自选分组/搜索工作流、每日状态报告 v2。

### Fixed / Added
- **AUTO-GAP-01**：daily 在候选上下文建立后执行有界缺口补采（`_gap_recovery_round`：discover → refresh_gap_states → 目标日优先补采 → 其余历史/从未披露）；目标日每键最多 2 次尝试、单轮预算 100；`plan_gaps/consume_gaps` 支持 `gap_date/exclude_gap_date/attempts_below`；有补采解决时重建 run_context_v2；`nav_gap_discover` 仅做幂等同步。
- **ECON-PATH-01（后端）**：`/api/v1/compare` 与 `/funds/<code>/drawdown` 与 `compute_fund` 共用 `build_window/resolve_returns` 合同：fatal reasons / unconfirmed_steps / events_error 时不出数；返回 `valid/verified/quality`、`fatal_reasons`、真实日期点；共同窗口只取有效经济路径的基金；`events_seen = events_applied`；CAGR 用 `return_span_days`；正式榜成员只认当前 committed publication（`formal_boards`、`formal_member`，研究结论单独放 `research_decision`）。
- **ECON-PATH-01（前端）**：对比页默认直接显示核心对照 6 行（同窗累计 / 同窗年化 / 同窗最大回撤同一收益路径 / 实际数据日期 / 数据质量依据 / 持有成本·费率·波动），专业 18 行与年度收益折叠；图表真实 UTC 日期轴、缺口断线、悬停 tooltip、口径切换同步选中态；3M/1Y/3Y 周期写入 URL 并同步按钮态；按代码或名称添加、去重与上限 3 提示、过期响应丢弃；自选→对比→返回自选保留分组。
- **WATCHLIST-01**：自选行内编辑备注/分组（失败保留输入可重试）、搜索框且 CSV 跟随搜索过滤、分组整组改名/删除（基金保留为未分组）；新 API `PATCH/DELETE /api/v1/watchlist/groups/<name>`、`GET /api/v1/watchlist?q=`。
- **STATUS-REPORT-01**：`coverage_evidence.latest_status` 以最新 daily 候选 run_context 为准（`scope=candidate`，发布冻结快照在 `formal`）；`daily_report.py` 重写为 `daily-data-report-v2`：run 身份、候选覆盖、gap_recovery、business_status 8 态、跨日 changes（真实 board enter/exit）、`runs/<run>` 不可变 + `daily_update`/`latest` 单调守卫；日报生成在 daily lease 内完成；报告卡/概览状态栏/榜单页读候选覆盖；`fundHero`/`pick` 只展示真实 committed 成员。
- 配置：`collect.gap_recovery_batch=40`、`gap_recovery_round_cap=100`、`gap_target_max_attempts=2`；`runcontext.build(..., refresh=True)`。
- 部署后修复（5442ad0 / 0d34c61）：候选覆盖证据未达门槛时保留具体阻塞码 `due_strict_obligation_below_97` 并携带 `due_strict_97`；daily 早退路径回填 `context_id`；日报 Markdown 增加「严格到期 需/差 X 只」与报告标识（report_id · 修订 · schema）；状态栏/概览/榜单/报告卡改用严格到期覆盖率动态显示（96.76%，差 20 只）。

### 验证
- 隔离 fixture 真实浏览器 13/13 通过（含 `compare-core-and-dates`、`watchlist-journey`、移动端无横向溢出、0 page error）。
- 本地定向后端 62 tests OK（`tests.test_stage626` + `test_watchlist` + `test_stage621_watchlist` + `test_ops_health` + `test_daily`），补丁后 92 tests OK；`compileall`、`check_ui_contract`、`node --check` 通过。
- CI run `49709485906`（head 0d34c61，workflow_dispatch build_image=true）：backend 2178 tests OK skipped=1、browser 13/13、frontend-static、image、image-verify 2151 tests OK skipped=13 全 success。
- 生产部署 `fundana:1.2.0`（image `sha256:864926703a0f0201ab7837da32adf2c7869278c6a21e80de9edf345e54adbde8`，GIT_SHA 0d34c61）；生产验收与隔离恢复结果见 Stage 6.26 交付记录。

## [1.1.0] - 2026-12-16

Stage 6.25：正式身份修复、可信对比经济路径、核心导出、每日报告身份与严格覆盖复核。

### Fixed
- **FIX-RANK-01**：`GET /funds/<code>` 的 `pick`/`decision` 绑定当前 committed publication 的 run_id；
  472007/013492 不再显示旧 Gen102 的稳健榜 #1/#2（改为未入选 + `pick_history` 标历史轮次）；018594 的
  watch 仅是受限披露的非阻断关注，holdings_eligible=true。
- **EXPORT-01**：主榜默认「导出核心 CSV」输出与页面核心列一致的近3月/近1年/回撤/成本/可投/风险 +
  Gen/publication/nav/metric 日期；「全部字段」保留专业 60 列。自选 CSV 改为核心列 + 指标截止日/净值日；
  用户文本做 CSV 公式注入防护。
- **DAILY-REPORT-01**：报告 run 分开记录 `daily_run_id/screen_run_id/context_id`，完整 8 榜含增强 0；
  旧版缺 daily_run_id 的同日报告重新生成时不做“无变化”对照。
- **COMPARE-01（后端）**：`/api/v1/compare` 以生产 metrics 同一 `load_series/build_window/resolve_returns`
  事件路径生成共同窗口财富序列（累计/CAGR/路径回撤/收益依据/质量/缺失），不再用前端 growth 自行复利；
  end 对齐当前指标日（12-15），窗口 90/365/1095。

### 验证
- 88 项定向测试（watchlist/UI 合同/stage619）通过；隔离只读生产库核对 472007/013492 的详情绑定与
  1/3 年经济收益（472007 1y 3.20%、013492 2.2036% 与 fund_metric 一致）。
- 每日报告隔离生成：daily_run_id/screen_run_id/context 正确、8 榜含增强 0。

## [1.0.40] - 2026-12-15

Stage 6.24 移动端默认列与 PC 核心列一致：卡片去掉 Sharpe，改为近3月收益。

### Changed
- `rankCard()` 第二指标由 Sharpe 改为近3月区间累计；近1年/最大回撤/可申购保留。
- 移动端卡片与桌面「核心 10 列」同口径，不把风险比率重新带回默认视图。

### 验证
- `node --check web/app.js`、`scripts/check_ui_contract.py`、UI 合同测试通过；
  真实生产 390/360 截图无横向溢出。

## [1.0.39] - 2026-12-15

Stage 6.24 持仓待核工作流收尾：研究页的「持仓待核」勾选加入对比后显示对比条，可直接进入对比页。

### Fixed
- `renderResearch()` 增加 `#cmp-bar` 并在渲染后调用 `renderCompareBar()`；此前待核表格的
  复选框只改本地 `state.compareCodes`，研究页没有对比条/去对比按钮，用户无法从待核直接对比。
- 与主榜共用 `toggleCompare` / `goCompare`，不写生产自选。

### 验证
- Playwright 真实生产：待核页勾选 2 只 → 对比条显示已选 2/3 → 点击去对比 → 跳转 `#/compare`。

## [1.0.38] - 2026-12-15

Stage 6.24 可见交付收尾：修正主榜顶部日期口径，精简详情 hero 与默认九周期表。

### Fixed
- **主榜顶部日期口径**：`loadRankings()` 原用 `freshness_current`（旧 90% 有效日口径），
  在 12-14 全量 89.55% 下回退显示 12-11，与已发布 gen103 / 当前指标 12-14 矛盾。
  改为从 `/api/v1/meta/datasets` 取 `nav`/`metric_daily` 的 `as_of`，与概览状态栏一致。
- **详情 hero 去重与去内部路径**：右侧不再重复近1年累计/回撤/费用，改为
  「当前指标截至 / 持有条件 / 当前风险状态」；风险状态来自最新筛选结论，与「可投」分开。
- **默认九周期表**：概览改为区间累计（未年化）+ 同窗最大回撤 + 观测；
  年化/波动/夏普/索提诺/卡玛/日胜率保留在「业绩与净值」「风险与因子」专业分组。

### 验证
- `node --check web/app.js`、`scripts/check_ui_contract.py`、
  `tests.test_ui_contract`、`tests.test_stage619` 共 51 项通过。

## [1.0.37] - 2026-12-15

Stage 6.24：恢复每日最新净值/指标链路，并把可见成果做到 PC 主榜与自选页。

### Data / Daily
- **DATA-METRIC-01**：`daily` 在发布门禁（coverage/hold）未通过时仍对当日已有可信 NAV
  的基金刷新当前指标（`metrics_current`，同一 `metrics_engine.compute_fund` 与
  2026.12.2 契约）；发布冻结合同/旧 publication 不改。`deferred_pending_disclosure`
  早退分支补跑 `_early_exit_tasks`，不再冻结全部独立任务。
- **DATA-FRESH-01（本轮真实）**：按缺口清单对 12-14 补采 `em_pzd`（39/40 可补），
  到期覆盖 7723/7987 -> 7762/7925（97.94%）、全量 7832/8746（89.55%），
  screen_run `20261215T163131-screen-ad4ba6` nav/metric as_of 2026-12-14，gate blocks=[]。

### API / Web（VISIBLE-DELIVERY-01 A + B）
- 主榜核心默认列：基金代码与名称、风格、近3月累计、近1年累计、1年最大回撤、
  1年持有成本（单值）、可申购、风险；Sharpe/Sortino/Calmar/规模移入列组。
- 主榜 meta 与概览状态栏：最新可靠数据日 / 当前指标日 / 上次正式榜单日（版本）/
  更新状态 / 榜单指标日（发布冻结）分开显示，不再把净值日当指标日。
- 自选默认列：近3月累计、近1年累计、1年最大回撤、1年持有成本、指标截至日，
  并支持按累计收益/回撤排序；`/api/v1/watchlist` 增加 `ret_3m_pct`、`ret_1y_pct`、
  `metric_end_date`、`metric_as_of`。
- 基金详情 hero：当前指标截至日、同窗1年回撤、持续计提费；/api/v1/funds 增加
  `metric_as_of` 与指标 `start_date/end_date/computed_at`。
- 研究页新增「持仓待核」观察分组（复用 `/api/v1/review/holdings`，按 unknown /
  limited / violation / no_data 筛选，可进详情/加自选/加对比），不占正式榜位；
  接口项补基金名称。

## [1.0.36] - 2026-12-15

Stage 6.23 修正：成熟前瞻刷新长期被配置读取 bug 挡住（`unhashable type: 'dict'`），
HOLD-02 早退独立任务首次真实跑通后暴露出来；同时修两条不稳定测试。

### Fixed
- **`forward._f()` 配置读取**：`cfg.get("forward", {})` 把 `{}` 当作第二个键传给
  `Config.get(*keys, default=None)` → `TypeError: unhashable type: 'dict'`（`config/app.yaml`
  有 `forward:` 段时必现）。所有 daily 的 forward 刷新都被 try/except 吞成 stage 失败。
  改为：None 返回 default；dict 用 `cfg.get("forward") or {}`；Config 用
  `cfg.get("forward", default={}) or {}`。
- **`Lease.beat()` 心跳时间一致**：两次 `_now()` 跨秒会让 `last_beat_at` 与
  `daily_lock.heartbeat_at` 不一致（CI 1.1s 定时断言偶发失败的真实机制）→ 用同一个 now。
- **`test_stage616._write_manifest`** 默认 `created_at` 固定日期已超 RISK_MEDIUM 72h →
  默认改为 now-1h，避免测试随日历腐烂（CI 2026-12-15 真实失败）。

### 验证
- tests/test_stage623_forward_config.py（4）、test_stage623_hold02_early_exit（3）、
  test_stage623_due_strict_evidence（4）、test_stage623_holdings_math（7）通过；
  tests.test_stage616.RecoveryIdentityTest、tests.test_batch_e.LockTest 15 项通过。

## [1.0.35] - 2026-12-15

Stage 6.23 第一批：修 strict due 证据链（DUE-01）与早退分支的独立任务（HOLD-02），
按排序披露收紧持仓集中度上界（D-157 数学），并在主榜显示发布暂停状态。

### Fixed
- **DUE-01 strict due 读数丢失**：`coverage_policy.decide()` 只把 summarize() 的子集拷进
  policy 顶层，漏了 `due_strict`，`coverage_evidence.build()` 读不到 → 证据写成
  `due_strict_97={den:0, source:"unavailable"}`。真实 12-14 读数是 7723/7987=96.6946%
  （needed 7748，shortfall 25），门禁仍是阻断，但理由从"无法计算"变成真实缺口。
  build() 顶层优先、缺失回落同一份 `params.due_strict` 并记 `source_path`。
- **HOLD-02 早退分支独立任务停摆**：daily 在 run_context 覆盖门禁、deferred_pending_disclosure、
  coverage_evidence 不合格、skip_decision（no_new_effective_date）四处提前 return，到不了
  hold 分支。新增 `_early_exit_tasks()` 复用 `_post_publish_independent(screen_run=None,
  publication_id=None)`，四处早退都跑维护采集/raw 证据/生命周期/成熟前瞻刷新；
  无 screen_run 时 shadow_rank 记 `skipped:no_screen_run`。

### Changed
- **D-157 排序披露收紧集中度上界**：季报前五/半年报前十是按权重排序的披露，未披露单券不可能
  大于已披露末位 → top1 上界=下界；top10 上界=已披露合计+min(未观测质量,(10-k)×末位权重)。
  155 只 L8H 只读复算：unknown 148→144、limited 5→9、no_data 2、violation 0。
- **主榜显示发布暂停**：`web/app.js` 读取 `GET /api/v1/publish/hold`，hold 生效时在榜单
  meta 行显示「当前正式榜暂停更新（原因，自 …）」，并把历史"状态：合格"改写为
  「发布当时通过 · 当前暂停更新」——历史发布与当前状态分开。

### 验证（实际执行）
- 新增 tests/test_stage623_due_strict_evidence.py（4）、test_stage623_hold02_early_exit.py（3）、
  test_stage623_holdings_math.py（7）全部通过；holdings/daily/policy_skip 相关用例通过。
- 只读重建 12-15 context 证据：due_strict_97=7723/7987=96.6946%，source=policy_due_strict。
- 前端：node --check、scripts/ci/static_assets.py、scripts/check_ui_contract.py 通过。

## [1.0.34] - 2026-12-15

Stage 6.22 的第一批软件载体：把「暂停发布」与「采集停摆」拆开，纠正上一轮把比率
口径正式切到 raw 的越界，并把持仓证据从"scope 是不是 full"改成逐风险约束的上下界。
生产状态、遮断与真实窗口见 `audit/deliverables/stage622/`（本轮报告生成时点另行标注）。

### Added
- **独立发布暂停（0081 / OPS-01 / D-157）**：`publish_hold` + `publish_hold_event`
  两张表与 `fundana/publish/hold.py`；`publish/commit.py`（唯一写 publication 的位置）
  前置闸门覆盖 daily / 手工 publish / 同日 revision / recovery republish。
  `force` 不能解除 hold；解除必须 `publish-hold release --actor --reason --evidence`。
- **CLI**：`publish-hold status|activate|release`、`ratio-shadow`（RATIO-02 只读影子）、
  `contract-audit`（D-158 日表多契约盘点）。
- **API**：`GET /api/v1/publish/hold`（只读；切换只走 CLI 显式 release）。
- **逐约束持仓证据（D-157 / F-110 / F-156）**：`evaluate_constraints()` 对
  convertible / credit_issuer / credit_top3 / top1 / top10 分别给出可靠下界、保守上界、
  限值与判定（verified_pass / limited_pass / unknown / known_violation / not_applicable）。
  未观测与身份未知一律不默认 0、不并入 credit；`unknown` 进观察池「持仓待核」，
  不占正式榜位；有限披露但上界可靠满足者可正式并标注。

### Changed
- **正式比率口径回到 capped（RATIO-02）**：`SCREEN_CONTRACT = screen-bond-v12.1-2026.12.15`，
  `RATIO_BASIS = "capped"`（与原 v11 同尺度，复用已修好的分位算法）；`raw` 与 2% 相对
  滞回降为独立候选，必须显式 `ratio_basis="raw"` 且用独立 batch_id，不复用正式冻结阈值。
- **daily 在 hold 期间照常采集**：维护采集 / raw 证据巡检 / 生命周期 / 成熟前瞻刷新 /
  v9 shadow / DB optimize 抽成 `_post_publish_independent()`，两条路径共用；hold 期间
  不冻结新 cohort、不写 publication，`run.notes` 记 `publish_hold:<reason>`。

### Fixed
- CI `image-verify` 恢复「同一候选镜像内全量回归」（Stage 6.20/6.21 退化为只查健康与版本）。
- 修正 `apply_dynamic` / `with_band` 在 basis 切换时的口径混用（阈值尺度与取值尺度必须一致）。

### 验证（实际执行）
- `python -m unittest tests.test_stage622_publish_hold`（10）、`tests.test_stage622_holdings_constraints`（7）、
  `tests.test_stage622_ratio_shadow`（3）、`tests.test_stage622_contract`（4）新增用例通过；
  holdings / percentile / screen / daily 相关既有用例全部通过；本地全量 discover 通过。
- GitHub Actions run 49447093437（head b53be2e）五 job success，含**同候选镜像内全量回归**。

### 未完成（如实记录，不放宽门禁）
- 161→2 的逐基金归因（155 只 L8H / 80 身份 / 83 scope / 72 反事实）与完整影子重筛；
- 「持仓待核」尚未做成独立可查询分组；D-159 公告级事件、D-160 份额影子、
  D-161 费率消费者接线、D-161/D-119 真实前瞻、F129 与一次匹配隔离恢复仍待执行。

## [1.0.33] - 2026-12-14

Stage 6.21（F-148 / F-149 / D-146 / D-147 / D-150 / D-151 / D-152 / D-153 / D-154）的软件载体。
判据与证据见 `audit/reports/` 五份报告与 `audit/2026-12-api-audit/stage621/`。

### Added
- **单步证据模型**（F-148）：新增 `fundana/metrics/evidence.py` 与 `nav_step_evidence` 表（迁移 0078），
  把每一次净值跳变判成 USE_EVENT / USE_GROWTH / ZERO_SPLIT / DROP_UNCONFIRMED / NORMAL 之一并留痕。
  未证实的跳变（极端位移、growth 缺失或恒 0、growth 与幅度矛盾）不再进入收益链，
  该基金该周期指标整体置 NULL 并在 `undefined_reasons_json` 记 `unconfirmed_steps:N`；
  `fund_metric.return_evidence` 取 confirmed / unconfirmed / no_series 三态。
- **指标身份指纹**（D-146）：`fundana/metrics/identity.py` 给出实现指纹（contract/evidence/window/risk/totalreturn
  去注释归一后的 sha）、经济输入、有效配置与 `calc_sha`，随指标与快照落库（迁移 0078）。
- **发布快照不可变**（D-152 / D-153）：`publication_metric_snapshot` 增加 written_at / source_computed_at /
  source_row_id / content_sha / calc_sha；同键重复写入内容不同时保留 live 行并写 `publication_metric_assessment`，
  不再 ON CONFLICT 覆盖。
- **筛选原始比率口径**（D-147）：`fund_metric_daily` 增加 raw_sharpe / raw_sortino / raw_calmar 与三个 cap_hit 列（迁移 0079），
  分位与动态阈值改读未截断值（`SCREEN_CONTRACT = screen-bond-v12-2026.12.14`），
  三比率键加 2% 迟滞带；原始值缺失时回落截断列并计入 `raw_fallback_rows`。
- **自选工作台**（D-154）：自选支持分组与备注（迁移 0080 `fund_watchlist.group_name / updated_at`）、
  分组过滤、CSV 导出与 PATCH 更新接口，前端自选页可按组查看并直接发起对比。

### Changed
- **公式契约升到 `fundana-risk-2026.12.2`**：同比例跳变的处理规则变了，数值会变，必须换标签重算；
  `config/app.yaml` 的 risk.formula_contract 同步。
- **费用档天数区间**（D-151）：赎回档 `(days_lo, days_hi)` 双边皆 NULL 视为区间未知（`band_known=False`），
  不再按「0 到无上限」参与选择；`quote()` 在存在未知档时给 `redemption_band_unknown:N`。
- **份额族识别**（D-150）：`split_class` 处理末尾斜杠、两位类别（LO）、`A/B` 与「（后端）」标记，
  修正 41 个带斜杠基名、32 个「后端」族与 1 个残留两位字母族；ETF/LOF 形态词不被误切。
- **分红事件缩放闸**（F-149）：`totalreturn.load_events` 对 unit/acc 比值越界（<0.2 或 >5）的派生分红不再采信，
  计入 `ignored_ratio_scale_dividends`；政策性金融债名称识别补「进出」。

### Verification
- 宿主全量（e6e0728）：**2,112 tests / skipped 12 / OK / 292.5s**（`PYTHONIOENCODING=utf-8 .venv/Scripts/python.exe -m unittest discover -s tests -t .`）。
- 云端（GitHub Actions run 49242325897）：backend **2,112 tests / skipped 1 / OK / 71.5s**；frontend-static-verified / browser / image / image-verify 全 success。平台差 skipped 12 vs 1 沿用既有归因（Linux 缺部分 Windows 专用夹具）。
- 镜像：Actions 制品 54,861,668B，docker load 后 `fundana:1.0.33` = sha256:60d61e42add3ecf2a030afbd7e42fb83b3fa541b5b459d4637aa4fb78b23ac95；容器内 `fundana.__version__` = 1.0.33。
- 生产：12-14 16:52 完成迁移 0078–0080（schema 0080 / 96 表），healthz code_version 1.0.33；repair-metrics 重建 8,895 只（archived 80,055，failed 0）；publication 仍 414f6da3… / gen 102。
- 生产 UI：audit/ui/stage621/deployed/ 10/10 断言通过，ZIP sha256 f9825783b25bc1ecfec48b04ed57fbd17d8bce9ae891e92f8b685aa2865e3fd9。
- 未生效：持仓证据门（F-156）使正式榜 161→2，scheduler 保持停机，自然窗口 0/3 未起算。

## [1.0.32] - 2026-12-14

Stage 6.20（P0-RATIO / P0-UI / D-132 / D-122 / D-123 / D-133 / D-134）的软件载体。
判据与证据见 `audit/reports/` 五份报告与 `audit/2026-12-api-audit/stage620/`。

### Added
- **比率中间量真实落库**（F-131 / F-144）：`fund_metric` 的 `freq / mar_per / mar_annual / downside_dev_dec`
  由 NULL 变为真实值（非空 57,580 行，仅窗口证据不足行保留 NULL）；恒等式
  `raw_sortino = (annual_dec - mar_annual) / downside_dev_dec` 在 20,000 行抽样中 0 违例。
- **对比页三种区间口径**：复投累计（含分红再投，默认）/ 累计净值（分红计入不再投）/ 价格路径（不含分红）；
  默认口径与 `fund_metric[1095].total_return_pct` 精确对账，三种口径并列显示、互不相减。
- **指标分位三口径**（D-124 后续）：分位卡同时给出截断值分位、原始值分位、可靠性 ok 子集分位，并标样本量。
- **详情首屏身份块**：h1 基金名称 + 代码、kicker 类型与公司、成立日、右侧 4 项 kv。

### Changed
- **桌面导航真正收敛**（P0-UI-1）：`.nav-more` 在宽屏不再内联展开，改为绝对定位下拉；
  「研究与系统」按钮任意宽度可见；面板默认 `[hidden] + inert`，只有 `.open` 才 flex。
  1440×900 实测可见入口 3 个（此前 15 个）。
- **主榜默认列任务化**（P0-UI-2）：默认「核心 10 列」= 基金 / 风格 / 近 1 年收益 / 1 年最大回撤 /
  Sharpe / 家族规模(亿) / 费率%（1/3/5 年）/ 可申购；费率只保留一个口径；家族规模进默认视图。
- **我的自选改成工作台**（P0-UI-3）：新增 名称 / 风格 / 加入时间 / 1 年年化 / 夏普 / 1 年回撤 /
  日胜率 / 家族规模 / 当日申购 / 操作 十列，不再只是代码 + 备注。
- **日历三态**（D-123 收口）：`trading_day_state` 返回 trading / closed / unknown；
  unknown 年份不再按「工作日即交易日」放行，health 文本与返回值同步改口径，
  新增 `historical_gap_unknown_calendar_days` 与 `calendar_unknown` 阻断码。

### Fixed
- **F-155**：`api/server.py::_fund()` 的 `for row in metrics` 把身份行变量覆盖成最后一个周期的
  指标行，`data.fund` 实际返回指标 dict（缺 name/type_text）。改循环变量并加 AST 守卫测试。
- **F-148 拆分启发式**（研究口径）：`window.py` 对 acc==unit 基金的 >5% 真实涨跌判为拆分并丢弃观测，
  全库识别 56 只 / 128 日；本轮完成归因，修复排入 Stage 6.21（D-148）。
- **F-146 算式漂移**：同契约名下 72/1,547 冻结行数值发生变化（窗口与 nav_sig 逐值相同），
  判定为实现漂移；指纹化排入 Stage 6.21（D-146）。

### 验证
- 宿主全量（版本 bump 后）：**2,062 tests / skipped 12 / OK / 251.5s**。
- 前端：audit/ui/stage620/ 10 张截图 + 11 项断言 all_pass=true（1280×720、1440×900、390×844）；
  CSV 用标准 csv 解析 60 列 / 36 行 / 行宽一致 / 无重复表头。
- 云端（GitHub Actions run 49199666828）：backend **2,062 tests / skipped 1 / OK / 90.9s**；frontend-static-verified / browser / image / image-verify 全 success。
- 生产（fundana:1.0.32，2026-12-14 10:52 部署）：healthz 自报 1.0.32 / 94 表；`/funds/472007` 身份行恢复；`/health/daily` 返回 calendar.gate_effect；生产 UI 复采 11/11 断言通过（audit/ui/stage620/deployed/）。

### 追溯
Stage 6.20；决策 P0-RATIO / P0-UI / D-122 / D-123 / D-132 / D-133 / D-134。

## [1.0.31] - 2026-12-14

Stage 6.19（RATIO-01 / UI-PC-01 / F-110 / F-119 / F-130 / D-122 / D-123 / D-127 / D-129 / D-CI-01）的软件载体。
判据与证据见 `audit/reports/` 五份报告与 `audit/2026-12-api-audit/stage619/`。

### Added
- **比率语义层**（RATIO-01）：新增 `fundana/metrics/reliability.py`，把 Sharpe/Sortino/Calmar
  拆成"值 + 状态 + 可靠性"：状态 observed / capped_upper / capped_lower / undefined，
  可靠性 ok / coarse_denominator / short_span / low_frequency / insufficient_evidence。
  **截断只认存储的 `*_cap_hit`，绝不从"数值等于 cap"反推**；截断值显示为 `≥10（评分截断）`，
  原始值另列。榜单/对比/详情三个接口挂同一视图，CSV 每个比率后追加"原始值 / 显示口径 / 可靠性"三列。
- **快照来源**（D-129 CONDITIONAL）：迁移 0077 给 `publication_metric_snapshot` 加 `provenance`，
  区分 live（发布当刻写入）/ backfill（按归档还原）/ unknown（历史未标记）/ mixed；
  `reconstruct` 遇两个来源签名不一致即 `skipped_ambiguous`，不猜。
- **费率条款与份额族真实写入**（D-127）：`write_fee_terms` 写 `fund_fee_term`（申购/赎回/管理/托管/销售服务），
  `write_share_family` 写 `fund_share_family`；读端 `terms_from_fee_term` 做 PIT 过滤，
  `terms_from_db` 优先新表，旧表仅作回退。
- **持仓披露台账采集即记账**（F-110）：`holdings_evidence.record_period` 在采集现场按内容指纹幂等写入，
  不再依赖手工 CLI。

### Changed
- **PC 导航**（UI-PC-01）：主导航 15 项收敛为 3 项（基金榜单 / 我的自选 / 基金对比）+「研究与系统」下拉，
  15 个视图与 hash 深链全部保留；默认首页改为 `#/rankings`。
- **默认榜单列**：9 个逻辑列（代码+名称合并为一列），Sortino/Calmar 退出默认视图，Sharpe 归入"风险比率"列组；
  列组下拉可选 核心 / ＋风险比率 / ＋区间收益 / 全部字段；工具栏两行合一。
- **对比页**：图表与年度收益前置，15 行指标表折叠进 `<details>`；**详情页**侧栏由 8 项压到 4 项，
  成立日/净值区间/费率/申购状态收进折叠 facts。
- **strict 分母语义**（D-122）：`grace_new_fund`（成立未满宽限期、从未有净值）不再计入 strict 分母，
  改为可见的 `grace_not_due` 计数；97% 阈值不变，legacy 90% 仍不参与放行。
- **日历未知即阻断**（D-123）：无官方交易日历的年份返回 `calendar_unknown` 并阻断放行。
- `compare_fund` 恒返回结构体（no_table / no_publication / no_snapshot / no_rows 四态带原因），不再用 `None` 表示失败。

### Fixed
- F-131：`risk.py` 早已返回 `freq / mar_per / mar_annual / downside_dev_dec`，但 `engine.py` 从未落库；
  迁移 0076 补列并条件写入，中间量可复核。
- F-132：移动卡片年化取错字段（2.97 vs 2.98），改用统一的 `rankPeriodCell`。

### CI
- `image-verify` 对同一候选追加**镜像内全量回归**与版本自校验，artifact 校验不再只证明"字节没坏"。

### 验证
- 宿主全量（版本 bump 前）：2,043 tests / skipped 12 / OK / 272.0s。
- 云端 backend（commit cff435f，run 49151467626）：**2,047 tests / skipped 1 / OK / 81.4s**。
- 镜像内全量（image-verify，同一候选 fd280401）：**2,020 tests / skipped 13 / OK / 89.3s**；
  27 项差异来自 `.dockerignore` 排除 `.github/` 导致 `test_ci_meta` 模块级跳过（F-140 BY-DESIGN）。
- 迁移 0076 / 0077 在状态包恢复库上演练通过；生产部署记录见 `production_acceptance_log.md` §33。

### 追溯
Stage 6.19；决策 RATIO-01 / UI-PC-01 / D-122 / D-123 / D-124 / D-125 / D-127 / D-128 / D-129 / D-130 / D-CI-01。

## [1.0.30] - 2026-12-13

Stage 6.18（D-117B / D-118 / D-119 / D-120 / D-121 / D-CI-01 / F-118）的软件载体。
判据与证据见 `audit/reports/` 五份报告与 `audit/2026-12-api-audit/stage618/`。

### Added
- **发布指标快照**（§5.3）：迁移 0073 `publication_metric_snapshot`，commit 时冻结 7 个窗口的
  指标向量（含 365 期榜单字段）；榜单 CSV、详情、对比、决策按 `metric_state` 标出
  `publication_snapshot` / `snapshot_live_revised` / `live_unnsnapshotted` / `snapshot_partial`，
  不再让发布后重算的数值静默顶替冻结值。历史发布可用 `fund_metric_invalid` 归档还原
  （只取 `computed_at<=published_at<invalid_at`）。
- **持仓证据门 L8H**（D-120）：迁移 0072，披露范围 full/top10/top5/partial_deep/unknown、
  版本 `available_at`、`content_hash` 建模；债券身份按「显式登记 > 名称锚 > unknown」解析；
  证据不足按 `insufficient` / `insufficient_identity` 隔离资格，而不是加一条 warn 后放行。
- **展示配额影子**（D-118）：迁移 0074 `board_quota_shadow`，Stable 容量与 Enhanced 数量解耦，
  只在已通过全部门禁的候选里扩到上限（默认 50），不足时记 `insufficient_qualified`，不补造。
- **到期义务 strict 口径**（D-117 决策 B）：`coverage_policy` 新增 `due_strict`——应披露行
  加上 `grace_new_fund`/`unknown_lifecycle` 的未到期行都进分母，单独 97% 门禁
  （`due_strict_obligation_below_97`）；`coverage_evidence` 输出 `due_strict_97`。
- **日历覆盖度**（F-118）：`cn_calendar.coverage()` + `calendar-status` 子命令 + health 顶层
  `calendar` 块；2027/2028 未登记年份显式标 warn。
- **费用适用性研究**（D-121）：`fundana/fees/`（`applicability`/`share_family`/`short_bond`）
  与迁移 0075，按持有期与份额实体判断费用是否真实适用；推断带 confidence，未知仍记 unknown。
- `GET /api/v1/health/daily` 之外新增只读入口：`calendar-status`、`publish-metric-snapshot`
  （回填/演练）。

### Fixed
- **前瞻观测重复计数**（D-119 / F-105~F-109）：`forward.evaluate` 不再用 observation⋈member
  放大合法多角色成员，改按 (cohort, fcode, horizon) 单次计数并单独输出
  `fanout_excess_rows`；新增 `last_attempted_at`/`last_computed_at`/`last_value_changed_at`
  与 `input_hash`（只对新计算写入，历史 NULL 不回填），修订链经 0071 保留 prev/new/reason。
- **窄屏榜单信息缺失**（§11）：390px 下改为每只基金一张卡片，1 年年化、最大回撤、Sharpe、
  可申购进首屏；桌面端仍保留 35 列表格与全字段开关。
- **指标口径可见性**（§5.3）：榜单新增「指标口径」列，详情概览新增「发布快照 vs 当前指标」
  对照卡，对比页与决策卡标注是否被修订。

### Changed
- 覆盖率门禁语义：全量池 90%（legacy）与 88%（pilot）之外，到期义务另有 97% strict 门禁；
  生产 2026-12-11 为 8295/8625（缺 72），因此仍会如实阻断，不放宽。

### Verified
- 宿主全量回归 1,936 tests（skipped 12）；对应代码见提交 321eb2b…639d7c6。
- GitHub Actions：backend / frontend-static-verified / browser / image / image-verify 五 job
  （云端首跑结论见 `audit/reports/audit_report.md` §27）。

## [1.0.29] - 2026-12-13

### Fixed
- **F-111 健康与告警语义**：`ops_health._run_block` 改为分类驱动——最近一轮只取 `mode='daily'`，
  gate 拦截/受控跳过不再算 fail、abandoned 与看门狗超时算 fail、超长运行按 2×max_run_minutes 判级；
  `_stall_block` 的 BUSY/PENDING 不再切断连续计数；新增 `status_effective` 统一
  `checks.run` 与 `technical.last_run_outcome` 的口径，两者不一致时抬到 warn 并写 problem；
  `/api/v1/health/daily` 的 503 判据改用 `status_effective` 并输出可读原因。
- **F-111 告警计数**：`publish/gate.py` 的 gate 结果新增 `blocking_count`/`warning_count`/
  `blocking_codes`/`warning_codes`，`health` 的 `publish` 块不再只给一句 status。
- **F-111 证据等级门限**：`strategy_evidence.evidence_level` 用 `ACCEPTANCE["min_matured_cohorts"]`
  （=2）判定，不再「有 1 个成熟队列就是 LEVEL_2」；同时把 `matured_cohorts`（distinct 队列数）
  与 `matured_observations`（行数）分开命名，旧字段把行数当队列数，语义放大 200 倍。

- **F-94 交付闸（影子对照后加）**：`metrics/totalreturn.load_events` 增加两道闸——
  ① 缩放报价基金（`unit_nav/acc_nav` 中位比不在 0.75–1.5）的现金分红一律不采信，
  因为 `Δacc−Δnav` 在这类基金上等于 `(scale−1)·Δnav`，每次下跌都会伪造一笔分红；
  ② 同日 split + dividend 以拆分为准。没有这两道闸时影子对照显示 26 只基金被改错、
  511380 的 365d 收益从 −10.18% 虚增到 +102.61%。被闸掉的事件数写入
  `undefined_reasons`（`ignored_scaled_dividends` / `ignored_split_dividends`）。

### Added
- `GET /api/v1/forward/cohorts`：只读列出前瞻队列与其观测计数，供前端与审计共用。
- `tests/test_stage617_f111.py`（17 项）覆盖上述分类、停滞、生效状态、gate 计数、证据命名与路由。

### Verified
- 宿主全量回归 1,809 tests（skipped 12）；镜像内同数。
- 生产验证：部署后 `/api/v1/health/daily` 的 `status_effective`、`checks.publish.blocking_count`、
  `/api/v1/strategy/evidence` 的 `matured_cohorts` 三处取真值。

## [1.0.28] - 2026-12-12

### Added
- **覆盖率证据投影（F-99）**：迁移 0067_projection_and_identity.sql 新增
  `screen_run_coverage_projection` 台账。publish/commit.py 在写 publication 的同一事务里
  把 coverage_as_of / coverage_evidence_id / coverage_pct 投影回 screen_run，写之前先做
  七项一致性校验（证据 id、上下文一致、nav_as_of 一致、百分比非空、分母求和一致、分母非空）。
  校验失败不写三列但**一定**记台账（含 provenance），因此「screen_run 三列 NULL」不会再无声无息。
  历史空行用 `coverage-project` 受控补齐：只补 NULL、按冻结 evidence 重算 id 比对，标 derived_backfill。
- **发布口径与当前候选口径并列（F-100）**：/api/v1/health 的 nav 段新增 coverage 块，
  同时给出 published（冻结上下文）与 current_candidate（按发布业务日重算）两个百分比与分母，
  并逐只列出成员 added/removed 及原因。旧的 0.5pp 容差判断已删除：成员漂移 >=50 只或
  百分数差 >=1pp 直接升级 warn。
- **成立日核验（F-83/F-103，D-105 方案 B）**：未来成立日必须有出处（`estab_source`/`estab_verified_at`）
  才移出应披露池，否则先进池并标 `estab_future_unverified` / unknown_lifecycle，
  避免供应商占位成立日（例如 2027-01-01 一批 19 只）抬高覆盖率。
  CLI：`estab-verify --list | --code 代码 --evidence "公告出处" [--source official|announcement|verified]`。
- **恢复点内容身份（F-101）**：point_id 改为包内容指纹（manifest 产物 name|bytes|sha256 + generation
  + schema），路径哈希降级为 legacy 别名；同包异路径写 `recovery_point_alias`，不再产生重复点，
  也不删除任何历史台账行。
- **备份在途保护（F-102）**：`IN_FLIGHT.json` 标记 + 心跳 + 原子 manifest + 互斥锁
  （`.backup.lock`）+ `backup.sweep`。中断包可被标 `INTERRUPTED`，`state_of()` 区分
  missing/complete/invalid/failed/interrupted/in_flight/partial/empty 八态；
  同一输出根目录并发备份直接拒绝（exit 4）而不是互相覆盖。

### Verification
- 宿主全量：`PYTHONIOENCODING=utf-8 .venv/Scripts/python.exe -m unittest discover -s tests -t .`
  → **1,766 tests OK（skipped 12）/ 192.7s**；`python -m compileall -q fundana` 与
  `scripts/check_ui_contract.py` 全通过。
- 镜像内全量与生产验证：PENDING（本条目在构建与部署前写入，交付时补记）。

### Traceability
- Stage 6.16 P0 工作包（F-99/F-100/F-83/F-101/F-102）；对应报告
  `audit/reports/audit_report.md` 第 25 节。
## [1.0.27] - 2026-12-12

### Added
- **公司行为缺失发现队列（F-94）**：迁移 0066_corporate_action_gap.sql +
  fundana/actiongap.py。净值序列里出现「累计净值跳升但事件表无记录」（分红）、
  「单位净值腰斩而累计净值不动」（折算/拆分）的基金日，现在会进入
  corporate_action_gap 工单队列，附原始值、单位、来源、可用时刻、优先级与
  attempts；状态机 detected → confirmed_event / amount_unknown / conflict /
  not_event / insufficient_evidence → resolved，变更 append-only 写
  corporate_action_gap_revision。队列内金额只是核对线索，不参与正式收益。
  CLI：fundana action-gap [--dry-run | --resolve GAP_ID --status ...]。
- **技术健康与业务健康分离（F-96）**：fundana/health.py 四层判据
  （success / controlled_skip / busy / failed）。门禁拦截、无新有效日、等待披露
  不再算技术故障，但仍计入业务阻断窗口；心跳新增 last_outcome 等字段，
  容器 healthcheck 以分层结论判死。
- **到期风险视图（F-83）**：coverage_policy.summarize() 输出 due_risk：
  宽限到期（first_seen+31 天）、有成立日却零净值的应披露基金、未来成立日、
  未知披露计数。

### Fixed
- **基金详情债券持仓跨报告期相加（P0）**：server.py::_holdings_block 绑定单一
  报告期（优先已到披露日的最新季），返回 holding_meta（报告期、披露期限、
  是否已披露、单季合计、是否超净值、是否与发布冻结口径一致）；前端环图中心
  显示报告期与单季合计，>100% 如实标注不截断。生产 472007 由 2021.95% 修正为
  44.75%（2026Q3、5 条）。
- **池日期回退最新上下文（F-84/F-92）**：datasets 的池按
  publication.context_id 绑定，缺失即 unbound；另设 pool_candidate 标注
  未发布候选。质量页净值年龄改用发布净值日口径，概览数据集计数不再把
  非 ok 状态一律算异常。
- **成立日只在供应商快照里（F-83）**：navcadence.load_meta 用
  src_jbgk_profile 兜底并记录 estab_source；238 只基金的 90 天成立宽限
  恢复生效，24 只未来成立日不再计入到期分母。

### Changed
- **晚间窗口 21:30 → 22:50**（F-95 取证）：主源批量文件在 21:30 时尚未更新
  （pingzhongdata 文件头注释 22:51:50），21:30 采集会稳定丢掉当日约 160 只基金，
  占 12-11 到期缺口的 45%。07:30 盘前窗口不变。
- 到期分母进入日口径写死为 **first_seen+31**（first_seen+30 当天仍 pending），
  2027-01-07 增量为 0，真实台阶是 2027-01-08（+251 只）。
- 无 API 破坏性变化；新增迁移 0066（low，纯新增表）。

### 验证
- 宿主全量回归 1,730 tests / skipped 12 / OK（186.5s）。
- 生产口径复算：12-11 due 8,020/8,374=95.77%；2027-01-08 due 8,724（+251）。
- 缺口分解：354 = 采集时点 160 + 场内 ETF 源 53 + 证据规则 43 + 幻影份额 32；
  回补采集时点即 97.68%。
- 队列探针（生产只读、258 只候选、60 天）：46 条 acc_divergence、39 只基金。
- 调度窗口单一来源测试：config/app.yaml scheduler.at == scheduler.DEFAULT_AT。

### 追溯
- 镜像 fundana:1.0.27；schema 0066；契约 fundana-risk-2026.12.1；Stage 6.15。

## [1.0.26] - 2026-12-11

### Fixed
- **覆盖门禁拦截不再记 failed**：`fundana/daily.py::policy_block_outcome`。runcontext 在
  覆盖政策不合格时清空 `nav_as_of`，daily 落进 `not as_of` 分支后，原先只看
  `pending_disclosure_decision.defer`，于是把"采集已完成、当日数据不满足发布资格"
  记成 `failed`（exit 1）。2026-12-11 21:30 的窗口就是这样被记成失败：due
  8,020/8,374 = 95.77% < 97%，而全量 92.78% 是近期最高。现在按 `controlled_skip`
  + `coverage_below_publish_threshold` 记账，失败只留给真正的异常。

### Changed
- 无 API/契约/schema 变化；无迁移。

### 验证
- `tests/test_stage614_policy_skip.py` 4 例（无拦截、政策拦截、仅旧线拦截、拦截分支先于 failed）。
- 宿主与镜像全量回归 1,695 tests / skipped 12 / OK。

### 追溯
- 镜像 `fundana:1.0.26`；schema 0065；契约 `fundana-risk-2026.12.1`；Stage 6.14。

## [1.0.25] - 2026-12-11

### Fixed
- **生命周期分类补成立日来源（§5.3 / F-83）**：`fundana/lifecycle_state.py::classify` 在
  `fund.estab_date` 为空时回退到 `src_jbgk_profile` 的最新非空 `estab_date`，并在 `evidence`
  里记 `estab_source`。此前 314 只 2026-11/12 新成立基金被判 `UNKNOWN/NOT_CHECKED`，
  现在按真实成立日归为 `UNKNOWN/NO_VENDOR_NAV_SERIES`（有成立日、无净值序列）或
  `NOT_EFFECTIVE`（成立日在未来），两者都不进到期分母。
  缺 `src_jbgk_profile` 表的老库容错为不补（`except sqlite3.Error`）。

### Changed
- 无 API/契约/schema 变化；本轮无迁移。

### 验证
- `tests/test_stage614_lifecycle_estab.py` 5 例（jbgk 补缺、fund 优先、取最新、空串不覆盖、缺表容错）。
- 宿主与镜像全量回归 1,691 tests / skipped 12 / OK。
- 生产回填：`collect --domain profile --codes <314>` → 285/285 ok；`lifecycle-sync` →
  NOT_CHECKED 314→72、NO_VENDOR_NAV_SERIES 40→230、NOT_EFFECTIVE 0→24。
  证据 `audit/2026-12-api-audit/stage614/f83_lifecycle_verification.json`。

### 追溯
- 镜像 `fundana:1.0.25`；schema 0065；契约 `fundana-risk-2026.12.1`；Stage 6.14。

## [1.0.24] - 2026-12-11

### Added
- **事件驱动总收益引擎（shadow）**：`fundana/metrics/totalreturn.py`，单笔收益按证据分级
  （已登记公司行为 → 累计口径显示分配 → 与净值比一致的供应商增长率 → 净值水平比），
  并提供 `daily_growth / event / accum / price` 四口径对照与独立参考比对。
  **未接入生产指标链路**：§4.3 五条件未全部满足，生产口径仍是 `daily_growth`。
- **前瞻留痕（§8）**：迁移 `0065_forward_revision.sql` + `forward_observation_revision` 台账，
  `record_revision()` 成为唯一写入口，记录首版、结论字段变化、同日修订链与输入版本。
- **发布评估台账（§5.1）**：`fundana/publish/assessment.py` + `publication_assessment` 落行，
  `assess-publications` CLI 与 `/api/v1/publications/current` 的 `meta.assessment` 暴露
  reconstructed 评估（重建时间、目标净值日、policy/context/universe 身份、分子分母、
  与发布记录值的差异）。没有冻结证据时 qualified 一律降为 incomplete，不冒充合格。

### Fixed
- 累计净值被供应商重置（如 007488 的 1.1505→0.1279）不再算出 −100% 总收益。
- 周更基金 `growth_pct` 全年为 0.0 时不再被当作"没涨"抹平整年收益（008012）。
- 分红事件按 `(前值, 当前]` 区间归属，周更/定开基金的分红不再因除息日不是观测日而丢失。
- **迁移评级误判**：`guards.classify_pending` 只看会执行的 SQL（剔除注释、按标识符边界匹配表名），
  0065 这类"注释提到 publication、新表有 publication_id 列"的纯加表迁移不再被判 high。
  要求本身未放松：动关键表仍是 high，无 WHERE 的 DELETE 仍是 critical。
- **覆盖数据集语义**：`/api/v1/meta/datasets` 把「数据集是否冻结」与「覆盖证据是否合格」拆成
  `status` / `evidence_status` 两个字段；证据缺失时显式 `status=unverified` 并给出原因，
  不再留空被读成"有日期"。

### Changed
- **UI（§9.3–§9.6）**：导航收成 4 个任务入口 + 「更多」分组抽屉（15 条路由不变）；
  窄屏榜单只渲染核心 7 列，首行从 811px 提到 389px（844 视口），九榜改下拉切换；
  概览把 run_id/generation 降为 details 并补发布净值日/指标日/覆盖/数据集/证据；
  基金详情 10 页签并成 6 组并保留旧深链；quality 页区分五个日期口径；
  零调用显示「无调用」；数据库页标明容器内口径；运行页区分「成功」与「僵尸回收」。

### 验证
- 宿主全量回归 1,667 tests / skipped 12 / OK。
- 榜单 DOM 对账四模式（桌面核心 / 桌面排序 / 全部字段 / 移动核心）mismatch 0，33 行逐列。
- 版本单一来源四处同步（`config/app.yaml`、`fundana/__init__.py`、`Dockerfile ARG`、README 徽章）。

### 追溯
- 镜像 `fundana:1.0.24`；tag `v1.0.24`；schema 0065；契约 `fundana-risk-2026.12.1`；Stage 6.14。

## [1.0.23] - 2026-12-11

### Fixed
- **榜单表头与单元格错位（F-91，P0）**：简洁视图里 472007 的「近1年年化」显示 0.15%（其实是 1 年最大回撤）、
  「最大回撤」显示 2.93（Sharpe）、「Sharpe」显示 10.00*（Sortino）、「Sortino」显示 19.43（Calmar）。
  根因是表头与单元格各写一份核心列标记：表头把 annual_1y 标成核心列，cell() 却把每个收益单元格
  固定标成 col-extra，折叠模式隐藏了单元格却保留表头，整行自「近1年年化」起左移一列。
- 列数文案写死「默认 12 个核心列」，与实际可见列数（12 或 13，取决于是否显示「名次」）不符。

### Changed
- web/app.js 的 RANK_COLUMN_SPECS 成为榜单列的**唯一来源**：表头、单元格、格式、排序键、可见性、
  列计数全部由同一份 spec 派生；col-extra 只由 spec.core 决定，结构上不可能再错位。
- 列开关按钮改为表达当前视图（「核心视图 / 全部字段」）并带 aria-pressed；表格说明写明
  「当前视图显示 X / 共 Y 列」、收益口径（区间收益 / 年化）、哪些列受口径切换影响。
- CSV 导出说明改为实际口径：导出**全部字段**（与页面列选择无关）、表头带单位、小数比率换算成百分点、
  缺失写空串、Sortino/Calmar 不截断（页面会按 CAPS 标 *）。

### 验证
- tests/test_stage614_ui_schema.py（8 例）：核心列集合 = spec 里 core: true 的集合、rankTable 不再手写单元格、
  列数文案不得写死、CSV 表头带单位且不重复。
- DOM 逐列对账（未部署代码 + 生产数据，4 种模式 × 33 行）：audit/ui/stage614/rank_dom_check.json，
  核心视图 12 列 / 全部字段 36 列 / 排序后补出「名次」列 13 列，0 处不一致。
- 全量回归 1,608 例（跳过 12）。

### 版本追溯
- tag v1.0.23 · 镜像 fundana:1.0.23 · schema 0064（无迁移）· 公式契约 fundana-risk-2026.12.1
- Stage 6.14 的 P0 部分；同阶段的收益引擎与证据链改动在其后版本交付。

## [1.0.22] - 2026-12-11

### Changed
- **版本号单一来源（F-87）**：`config/app.yaml:code_version`、`fundana.__version__`、Dockerfile `BUILD_VERSION`、README 徽章与 CHANGELOG 顶部版本由 `tests/test_release_version.py` 交叉校验；镜像标签、Git tag 与 `/api/v1/healthz` 返回的 `code_version` 不再各说一套。

### Fixed
- `/api/v1/healthz` 长期返回 `code_version: 0.1.0`，与镜像 `fundana:1.0.x` 脱节。

### 版本追溯
- tag `v1.0.22` · 镜像 `fundana:1.0.22` · schema 0064（无迁移）· 公式契约 `fundana-risk-2026.12.1`
- 本次只改版本声明与测试，不含业务逻辑变更；升级不需要维护窗口。

## [1.0.21] - 2026-12-11

### Added
- `GET /api/v1/meta/datasets`：数据集日期语义清单（F-84）。逐数据集给出 scope / as_of / available_at / 来源 / 版本 / 是否冻结 / 冻结值，冻结值与当前横截面不一致时标 `drift` 并写 warning。
- `fundana/datasets.py`：上述清单的只读实现，概览接口复用同一份数据，禁止用 `MAX(nav_date)` 或今日日期回填。
- `fundana guards guard-check`：一次输出变更风险、待迁移项、恢复点台账、自动迁移开关状态。
- 榜单行内的可申购状态：按 `fund_buyable_daily` 最新 `business_date` 批量补齐 `buyable_state` / `buyable_label` / `buyable_as_of`，缺失保持"未提供"，旧日期不冒充今天。

### Changed
- 概览的"指标日"改为以**已发布净值日**为参照（此前取旧 90% 覆盖路径的 effective_date，导致概览显示 12-04、榜单显示 12-10 的口径分裂）。
- `guards.points()` 改为按 `cursor.description` 组行，修复无 Row 工厂的连接下"台账里查不到恢复点"的误判。
- 前端信息架构：导航按"普通 / 研究 / 专业"三组排列（15 个入口全保留），概览顶部改为单行可信状态栏 + 可展开的十数据集明细，榜单默认 12 个核心列（其余 24 列可切换），基金详情空态统一为"该基金没有此项数据"，报告页改为安全 Markdown 渲染 + 标题导航 + 原文下载。

### Fixed
- 概览与榜单的净值/指标日期不一致（F-84）。
- 无 Row 工厂的连接下恢复点查询静默失败（守卫误判为"没有备份"）。
- 榜单"可申购"列 33 行全部显示"未提供"，而同一时刻基金详情页显示"可申购"——接口没 join 可申购表（F-86）。

### 版本追溯
- tag `v1.0.21` · 镜像 `fundana:1.0.21` · schema 0064 · 公式契约 `fundana-risk-2026.12.1`
- `fundana:1.0.20` 是未打 tag 的中间镜像（同一批 UI 改造的首次部署），已被 1.0.21 取代，不再单独记录。

## [1.0.19] - 2026-12-11

### Added
- **覆盖证据同日绑定（F-78 / 迁移 0064）**：`coverage_evidence` 把"同一天、同一快照、同一基金池"的分母/分子/模式/阻断原因冻结成不可变证据，绑定 `run_context_v2`、`screen_run`、`publication`（新增 5 列）。
- 覆盖状态五分类：`qualified` / `unqualified` / `incomplete` / `inconsistent` / `unbound`，API `GET /api/v1/coverage/status` 与 UI 同源展示。
- **迁移守卫（F-80）**：`fundana/guards.py` 恢复点台账（`recovery_point` 表）+ 变更风险分级；缺可用恢复点时拒绝迁移，`FUNDANA_AUTO_MIGRATE` 废弃。
- `fundana migrate`（评估 / `--apply` / `--backfill-ledger`）与 `fundana backup-retention`（日常 3 份 + 近 2 周各 1 份，PROTECTED 不删）。

### Changed
- `publish/commit`、`publish/gate`、`publish/emptycheck` 一律要求覆盖证据；`force` 只跳过"内容无变化"的幂等判断，不绕过覆盖硬门。
- 非空榜单不再盖过覆盖不合格：`emptycheck` 先判 `coverage_unqualified`。
- `run_context.build` 在证据与发布日不一致或不合格时清空有效净值日（四件套同时清），历史快照保留但只能作为历史状态。

### Fixed
- 备份 manifest 未落盘 `protected`/`includes_raw`（F-77），导致守卫认领失败、`migrate --apply` 被自己拦住。
- `scan_backups` 不识别 `--out` 产生的嵌套包（F-81）。
- UI：概览数据状态改读 `/api/v1/coverage/status`；研究页写死"增强债正式榜 0 只"；跟踪榜写死"只积累 1 个交易日"；`#/fund/999999` 裸错误码；移动端 390 宽横向溢出；榜单 31 列无冻结列。

### Upgrade
- 需要迁移 0064（high）。升级前必须有 24h 内含 raw 的恢复点；`migrate --apply --backup-root <包>` 会自动把磁盘包认领进台账。
- 旧上下文（0064 之前）没有冻结证据，覆盖状态如实返回 `unbound/unverified`，下一次真实发布才写入证据。

## [1.0.18] - 2026-12-11

### Added
- `fund_lifecycle_state`（0063）：生命周期三态分离（lifecycle/disclosure/availability），未知不再等同 NOT_DUE。
- 前瞻评估支持 `due_only` 刷新（F-69），已成熟 cohort 不再每次全量重算。

### Changed
- `split_factor` 语义统一为**份额倍数**（0062），旧行按新语义反转。
- 赎回费六档（30/90/180/365/1095/1825）统一计算，删除"持有 ≥365 天费率为 0"的硬编码。

### Fixed
- 参考计算与契约的对称截断不一致（CAPS）。
- 持仓解析按 `td` 序号取列导致的列错位（`parsers._zqcc_rows`）。

## [1.0.15] - 2026-12-10

### Added
- 覆盖率三档策略（`legacy` / `active_pilot` / `formal`）：到期 ≥97%、全量 ≥88%，旧 90% 线仅在 `formal` 档叠加。
- `fund_metric_daily.end_date`（0059）与 `data_flags.metric_end_date`。
- 家族（`fund_family`）修复：成员、主份额、空家族一次性归零重建。

### Fixed
- 前瞻评估只刷新新建 cohort，导致 `forward_observation` 长期停在 `not_ready`。
- 决策置信度饱和在 80.954（数据质量项目标数 10、实际 8 键）。

## [1.0.11] - 2026-12-10

### Added
- `fund_holding_bond` 权重与隐含净值偏离校验、`fund_scale_history` 口径修正。
- 榜单目录 API `/api/v1/meta/boards` 与策略证据 API `/api/v1/strategy/evidence`。

### Changed
- 覆盖率门禁接入 `run_context` 与 `daily.publish_gate`，`active_pilot` 档下允许"全量不足但到期达标"的发布。

## [1.0.10] - 2026-12-10

### Added
- 公司行为事件表（0061）：分红/拆分事件带来源与哈希。
- 披露日历（F-60）：周更/不规则/未知披露节奏分类，到期覆盖率与全量覆盖率分开计算。

### Fixed
- 分红口径：累计净值 ≠ 总收益，改为"单位净值 + 公司行为"还原。
- 拆分被误记为收益（`split_ratio` 记 0 并标注）。

## [1.0.7] - 2026-12-10

### Changed
- 指标契约升级到 `fundana-risk-2026.12.1`：收益窗口禁止零补齐、跨缺口按净值水平还原整段、`dropped_obs` 与 `return_basis` 落库。
- Sortino 分子改为 `(年化收益 − MAR)`，MAR 按频率折算；超界值按契约对称截断并标 `cap_hit`。
- 零回撤不再产生无穷 Calmar，改为 `not_applicable_zero_drawdown`。

### Fixed
- 阈值三层混用（母体分位 / 冻结 floor / 动态开关）不可复现。
- 榜单冗余（`stable` ⊃ `core` ⊃ `core10`）与六榜共用同一分数。

## [1.0.3] - 2026-12-10

### Added
- 发布恢复（`publication_recovery`）：失败轮次向前重发，历史指纹校验。
- 运行上下文 v2 与基金池快照（`universe_scope_v2`）、验证批次（`validation_batch`）不可变。

### Fixed
- 有效净值日回退到旧日期（F-37）。
- 净值日期证据缺失（`flat_unproven` / `unproven_no_reference`）仍进正式指标（F-39）。

## [1.0.0] – [1.0.2] - 2026-12-08 ~ 2026-12-10

首个可运维版本：多源采集、九周期指标、L1–L10 筛选、不可变发布与校验、Docker Compose 双容器（api + scheduler）、状态包备份与恢复。
细节见 `audit/reports/` 与 `docs/OPERATIONS.md`。

---

## 追溯约定

| 概念 | 例子 | 说明 |
|---|---|---|
| 软件版本 | `v1.0.19` / `fundana:1.0.19` | Git annotated tag 与镜像标签必须一致，且指向同一 `GIT_SHA` |
| schema 迁移号 | `0064_coverage_evidence_and_guard.sql` | 与软件版本独立递增，只增不改 |
| publication generation | `gen 100` | 每次成功发布 +1，与版本无关 |
| 开发审计阶段 | `Stage 6.13` | 内部审计批次，不是发布物 |

对应关系以 `audit/reports/audit_report.md` §0.0 的"当前生产"表为准。
