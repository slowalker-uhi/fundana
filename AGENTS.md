# AGENTS.md · 项目执行规范

本文件是本仓库的长期执行规范，新会话、新协作者（含 AI 代理）先读这里，再读 `README.md`。

## 1. 仓库与分支

- 正式仓库：**https://github.com/slowalker-uhi/fundana.git**（2026-12-13 迁移，唯一推送目标；旧地址 `lebond2021/fundana` 与 `DaDaDa12138/fund-lite` 均已废弃，保留为只读镜像/历史）。
- 默认分支：`main`。日常提交直接进 `main`，不开长期并行分支。
- 推送前确认 `git remote -v` 的 fetch 与 push 都是上述地址；不得存在 URL 重写或旧 pushurl。

## 2. GitHub Actions（2026-12-13 起启用，仅做验证）

用户于 2026-12-13 明确要求：全量测试与前端构建尽量走 GitHub Actions，减少本地主机重型构建。据此调整如下（原"禁用 Actions"条款作废）：

- **允许**：`.github/workflows/ci.yml`（push/PR/manual）跑全量单元测试、语法编译、前后端契约、前端静态检查。
- **仍禁止**：
  - 用 Actions 做生产部署、发布、数据采集、写生产库或访问生产凭据；
  - 在 workflow 里存放任何真实 Token/密钥/证书；不使用 `secrets` 做业务调用；
  - 恢复 `daily.yml` 这类定时采集/建站工作流 —— 定时采集仍由 `compose.yaml` 的 `scheduler` 负责。
- **职责边界**：Actions 只回答"代码是否通过测试与契约"；镜像构建、迁移、部署、回滚仍在开发机与既有 Docker 环境执行，版本标签以实际部署镜像为准。
- 重型验证（镜像内全量回归、恢复演练）按需在本地执行，不放进 Actions 以免占用额度。
- 本地仍保留同样的入口，便于离线复现：
  - 全量测试：`PYTHONIOENCODING=utf-8 .venv/Scripts/python.exe -m unittest discover -s tests -t .`
  - 镜像内测试：`docker run --rm -e TZ=Asia/Shanghai --entrypoint python -w /app <image> -m unittest discover -s tests -t .`
  - 语法/契约：`bash scripts/ci.sh`

## 3. 交付节奏

- 有效代码修改及时 `git commit` 并 `git push`，提交信息写清动机与影响面。
- 满足安全条件后直接部署，不逐项等待审批；只有未知部署目标、权限不足、不可逆删除、重大架构变更、付费服务、外置存储、未授权系统操作才暂停请示。
- 上线后用**真实生产日志**驱动修复：先读 scheduler 心跳、run/run_context、publication、health 接口，再改代码。
- 每次部署保留完整备份与可回滚镜像；重大变更前建立 PROTECTED 状态包并验证。
- **VISIBLE-DELIVERY-01（Stage 6.24 起长期生效）**：每轮至少交付一个用户能在生产页面/API
  真实操作或看到的数据/功能变化（例如最新可信指标、可用筛选、可用对比/自选工作流），
  并用真实数据与部署前后证据验收；后台测试通过、影子排序、状态文字、版本号本身不算。
- **DATA-FRESH-01 / DATA-METRIC-01**：每个应披露交易日自动推进最新净值 -> 当前可信指标 ->
  当日业务报告；全市场发布门禁不阻止单基金最新可信指标更新；正式榜只在全部门通过时更新，
  节假日/未到披露时点不得制造净值或假发布。发布恢复后自然 3/3 与策略研究仍独立验收。
- **DAILY-REPORT-01 / STATUS-REPORT-01（Stage 6.25 起）**：每日报告必须记录 `daily_run_id /
  screen_run_id / context_id` 与完整 8 榜；状态展示区分「最新 daily 候选覆盖」与「正式发布冻结快照」，
  不得用旧 screen_run 的合格结论覆盖当前候选状态；报告写 `runs/<run>` 不可变 + `latest` 单调。
- **AUTO-GAP-01（Stage 6.26 起）**：缺口发现/补采独立于 qualified `nav_as_of`，每键有界重试
  （目标日 ≤2 次）+ 单轮预算，补采解决后重建候选上下文再评估门禁；不得因覆盖不足把缺口补采和门禁一起跳过。
- **ECON-PATH-01（Stage 6.26 起）**：对比/详情回撤/指标计算共用 `build_window/resolve_returns` 有效性
  合同（fatal reasons、unconfirmed_steps、events_error 不出数）；图表使用真实日期轴；前端不得自算经济路径。
- **REPO-REVIEW-01**：每轮开始与结束用真实 `git ls-remote`、`gh api` 查询主分支 commit、release/tag peeled、
  CI run 与制品 sha；交付 `code_review_stageNNN.zip` 或等价证据，区分已审/未审范围；旧失败记录不得抹除。
- **VISIBLE-ITERATION-01（Stage 6.28 起长期生效，优先级高于后台实验）**：
  - 每轮至少交付 1–2 项普通用户能在生产页面直接使用、解决实际问题的可见变化；仅有后台测试、影子榜、版本号、报告、状态文字或颜色微调不算完成。
  - 每轮开始必须独立复核上一轮报告与最新生产截图，先确认“报告写完成的问题在生产是否真的生效”，再根据真实数据与用户流程动态调整优先级；不得机械延续过期计划。
  - 默认投入参考：可见功能与交互 45%、数据真实性与指标修复 30%、测试与生产验证 15%、文档与审计 10%；发现影响投资判断的错误时优先修复，并在前端同步展示证据。
  - 限制无意义实验与重复测试：每轮科学研究最多 1–2 项；优先用真实正式榜、自选与异常样本验证；无操作结论的实验停止重复；不为增加测试数量堆冗余单测；完整回归在候选稳定后执行，等待自然交易日期间继续开发独立前端功能。
  - 前端验收必须使用生产真实数据完成实际加载与操作；必须检查更新前后截图。加载中、空白、错误页、数据未渲染的截图不得计为通过；性能优化须记录优化前后耗时。
  - 每轮报告必须分别列出“已上线且用户可感知的变化 / 已修复但仅后台可见 / 未完成或仍有风险”，并在下一轮根据最新生产证据重新排序。

## 4. 质量门禁不可降

- 不得为通过而降低门禁阈值、扩大容差、伪造日期证据、删除异常记录或人工 `--force` 制造成功。
- 数据不满足发布资格时保持当前 publication，安全等待下一次披露。
- 覆盖率门禁按**全量应披露池**计算（90%），日期异常率门禁 5%；诊断性阈值（如日期证据 25%/85%）只用于告警，不得作为放行依据。
- 状态记录分三态：**代码实现 / 隔离验证 / 生产生效**，不得混写。

## 5. 资源纪律

- 单体重型任务 2 vCPU（必要时 4），单容器 2–4GB，并发重型任务 ≤1，临时容器 ≤2，全尺寸库副本 ≤2。
- 临时空间软预算 30GB；宿主可用磁盘保持 ≥30GB 或 ≥15%。
- 后台任务结束即退出；每轮结束清理确认属于本项目的临时容器、卷、镜像。
- 禁止 `docker system prune -a --volumes`、未核对用途的 `volume prune`、宿主批量删除、`git reset --hard`、`git clean -fdx`、未授权 force push。
- 区分 Docker 逻辑占用、虚拟磁盘实际大小与宿主可用空间，不把内部释放等同于宿主释放。

## 6. 禁止入库的内容

- 不提交：`.env` 及任何真实配置值、Token/私钥/证书、SQLite 库与 WAL/SHM、生产备份、原始 API 响应转储、含用户或生产环境敏感细节的日志。
- 报告可以入库，但需先确认不含凭据与私有部署信息；证据文件按必要性提交，单文件控制在合理体积内。
- 不无限增加测试脚本、代码副本和重复报告；新结论并入既有报告，不新建平行目录。

## 7. 目录与报告约定

- 每轮交付唯一位置：`audit/deliverables/stageNNN/` —— **一个文件夹**整合该轮固定 5 份报告（`audit_report.md`、`source_test_results.json`、`findings_closure_matrix.md`、`next_phase_plan.md`、`production_acceptance_log.md`）、截图包 `ui_screenshots_stageNNN_deployed.zip` 与 `README.md` 索引。2026-12-15 起每轮新建一个 stageNNN 文件夹；**旧轮次的报告与截图包本地清除**（需要时从 git 历史取），不再保留 `audit/reports/` 或 `audit/ui/stageNNN/` 的旧副本。
- 原始证据与探针脚本留在 `audit/2026-12-api-audit/` 对应阶段目录，不搬动、不重复。
- 生产运维入口：`compose.yaml` + `deploy/docker/`（Dockerfile、entrypoint、scheduler、healthcheck、hygiene）。

## 8. 生产事实（维护时同步更新）

- 生产镜像：`fundana:1.8.1`（image `sha256:c685c6702490663e39393b6985abbd50ef02d7f3805d797d3e29bf3260445eb3`，GIT_SHA `f222997`，CI `50213568742` success），schema 0083/healthz 100 表；api/scheduler healthy。
- 发布基线：Gen112 `f61a47095355426f8f7cd0cd0263b3f0`（run `20261217T225902-screen-53c1a5`，nav/metric 2026-12-17，冻结 `fundana-risk-2026.12.6`；稳健正式 11、研究候选 112、持仓待核 101、持仓超限 2、接近门槛 569；增强正式 2（010803、003167）、研究候选 15、持仓待核 13、接近门槛 56；八榜 stable 11/enhanced 2/core 3/core10 1/long 1/watch 92/locked 8/rookie 30）。12-17 严格到期覆盖 7,815/8,033=97.2862%、全量 7,920/8,756=90.4523%、到期证据构成 7,815/0/0/159。
- 当前指标：`fundana-risk-2026.12.6`（nav/metric 2026-12-16）；2026-12-16 NAV 7,902 行、日期证据 NULL=0（provider_dated 1,639 / change 6,263，flat_unproven 0）。2026Q1/Q2 持仓按 raw 修复 run `20261217T141123-holdings-repair-edf08e`：15,275 键、mismatched 4,250、src_replaced 377、canonical_replaced 4,250、ledger_written 4,250、unresolved=0、errors=0；复跑 `1ea287` mismatched=0、raw_missing=10；2026Q3 保持上一轮修复。分红 run `20261217T142133-dividends-a4741f`：4 codes/8 events/4 CONFIRMED（010803 三次、019161 一次）。
- 报告证据：`fund_report_evidence` 2026Q3 18 只/18 行全部 complete=1；010803 债券合计 94.07、政策性金融债 62.60、可转债 0、非利率上界 10.02；003167 非利率上界 7.23。增强榜 2 只正式成员均 `holdings_limited`；其余 13 只仍持仓待核（credit_issuer 等未证）。
- 用户可见：稳健榜/增强榜「候选分层」含正式入选/全部合格候选/研究候选/持仓待核/持仓超限/接近门槛；研究候选支持真实排序（Sharpe/近1月/费率等）、多维筛选（收益/回撤/成本/规模/经理任职/申购状态）、分页与 15 列 CSV；漏斗计数与列表一致；详情显示阈值通过/未通过项及持仓风险证据；日报卡片显示到期证据构成。
- 报告：最新 `20261218T073000-daily-187f3c#r1`（`data_update`，Gen112，business_date 2026-12-18，screen=`20261217T225902-screen-53c1a5`，context 以报告 facts 为准；指标 8,503/8,000/7,377/6,967/410）。
- 回滚/备份：当前仅保留 `backups/20261218T073421-daily`（valid、includes_raw、schema 0083、Gen112、quick_check=ok，12,139,354,401 字节 / 11.31GB）；1.8.1 起日常备份默认 `keep_daily=1, keep_weekly=0`（调度器显式传参，可用 `FUNDANA_BACKUP_KEEP_DAILY/WEEKLY` 覆盖），`pre-*`/`milestone-*` 仍自动 PROTECTED；旧 28 份备份已清理（释放 257.86GB）；未使用 Docker 镜像/构建缓存已清理。
- 研究实验：`audit/2026-12-api-audit/stage633/strategy_ablation.py` 当前截面消融（Gen111，RESEARCH_ONLY）：A 固定综合分失败 520 只，动态门槛后仍 520 只失败（0 通过）；B 严格外层失败 42 只，若七项中 4 项可入准入 21 只/17 家族，但按当前下游 manager/holdings/risk 复核 0 只通过；IC/DSR 未完成，不改正式阈值。
- API 能力边界：`api_audit_result.json` 17 源 HTTP 200；em_status_snapshot 硬上限 30,000 < directory 30,927；lsjz 1,405 条分页；em_pzd 全历史；dj_nav/tx_nav 独立性未证实；fundgz 下线；无法获得完整组合/发行人集中度/评级/精确久期/历史逐日限购。矩阵见 `audit/deliverables/stage633/api_capability_matrix.json`。
- PENDING：稳健 104 只/增强 13 只持仓待核的完整持仓/合同级来源、更早季度巡检、连续 3 个应披露交易日自然调度验收（今日 07:30 为修复前 controlled_skip）、新契约 forward cohort、策略 IC 置信区间下界/DSR≥0.95、Q1/Q2 raw_missing 10、10GB `backup --verify` 超时与多契约清理、僵尸 run `722ec3` 待 daily reap。

## 9. 变更流程

1. 复现/取证（生产只读优先：`docker exec -i fundana-api python - < script.py` + `mode=ro`）。
2. 最小修复 + 专项测试；涉及数据库结构先写迁移并验证原子性。
3. `commit` → `push` → 构建唯一候选镜像（`DOCKER_BUILDKIT=0`）→ 全量回归 → 受控部署 → 生产验证。
4. 版本标签与实际交付镜像一致，不覆盖、不移动已发布标签。
## 10. 核心业务目标（Stage 6.7 起长期有效）

Fundana 不是抓取 + 排行榜工具，而是**以可信数据为基础的辅助投资决策系统**：从大量基金里识别有投资价值、风险收益特征合理、长期稳定、实际可持有的候选。工程可靠性是地基，但不能长期替代分析与筛选能力建设。

建设优先级（高→低）：

1. 原始数据准确性与可信度
2. 指标计算准确性
3. 分类与同类比较科学性
4. 筛选条件与评价体系合理性
5. 排序模型与评分策略有效性
6. 风险控制、成本与持有体验
7. 样本外验证与真实前瞻表现
8. 结果可解释性
9. 生产稳定性与多源容灾

### 10.1 指标准确性

- 审查范围：单位/累计净值与复权、分红拆分、日收益与区间收益、年化收益/波动、最大回撤与回撤持续期、Sharpe/Sortino/Calmar、下行与尾部风险、滚动收益稳定性、同类相对表现、基准与超额、费率与实际持有成本、缺失净值与低频披露处理。
- 必须用独立参考计算、公开可验证案例、真实样本与针对性测试证明准确。
- **禁止**补造净值、错误填充缺失值、用不可靠累计净值制造平滑曲线。

### 10.2 分类与筛选

- 短债 / 中长期纯债 / 一级债基 / 二级债基 / 可转债等风险敞口不同的基金，不得用统一收益标准横比。
- 识别同一基金不同份额的关联与费率差异，避免多份额重复占榜。
- 筛选维度应覆盖：数据质量、实际风险类型、存续与可投性、收益能力、风险调整收益、回撤控制、多周期稳定性、风险环境适应性、规模与管理稳定性、费用与持有成本。
- 数据不足时允许不评价或进观察池；**不强制凑固定数量**。

### 10.3 策略有效性

- 保留既有事实：IC 置信区间与 DSR 未达验收线，工程成功 ≠ 策略有效。
- 逐步开展：回测、walk-forward、训练/验证/最终留出划分、等权基准、低费率基准、随机对照、IC/RankIC 与置信区间、DSR 与多重试验控制、参数敏感性、市场环境分层、费用与申赎限制模拟、真实前瞻跟踪。
- 严防未来数据泄漏、存续偏差、重复样本与重叠持有期失真；最终留出集不得反复调参。
- 未通过验证的策略只能标为研究/观察，不得宣传为已证实能稳定筛出优质基金。

### 10.4 前瞻跟踪与可解释性

- 复用 publication / tracker / forward / research 基础设施，保存发布当时不可变信息，用真实后续净值评价。
- 每只候选应可解释：入选理由、核心优势、主要风险、同类排名、关键指标、多周期稳定性、数据可信度、策略证据强度、适用风险目标与持有期、不确定性。
- 综合评分不得是黑箱。

### 10.5 交付纪律

- 及时 commit / push；满足安全条件即部署；用真实生产日志与真实筛选表现驱动修复。
- 控制 CPU/内存/磁盘/容器/镜像/数据库副本；不做无限参数搜索；不无限新建研究脚本与临时副本；研究任务不得影响正式生产。
- 研究策略先独立验证，达标后再进正式筛选链路。
