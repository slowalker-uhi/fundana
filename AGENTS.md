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

- 生产镜像：`fundana:1.2.0`（image `sha256:b519fd0bc571f1a9a2c4341093998d2918d17825f4d03f3e137e5ee9479ac362`，GIT_SHA `912ecb1`，GitHub Actions run `49766783316` 构建，2026-12-16 17:54 +08:00 部署），schema 0081（81 迁移 / 98 表）；api/scheduler healthy；回滚镜像 1.1.1 / 1.1.0 / 1.0.40 / 1.0.34。
- 发布基线：gen104 `31882e6c538642bc9c188132cf53e01e`（nav/metric **2026-12-15**，formula `fundana-risk-2026.12.3`，screen `screen-bond-v12.1-2026.12.15`；稳健 3、增强 1、核心 5、核心10 1、长期 3、观察 99、持有期受限 11、新锐 30，八榜去重 148，正式入选 4）。Gen103 与旧契约指标保留。
- 覆盖：12-15 strict 7752/7991=97.0091%、full 7852/8746=89.7782%、qualified；补齐 20 只 ETF（14,676 行）。17:38 自动 daily 因 snapshot_guard `unverified_snapshot_label/insufficient_sample` controlled_skip；受控恢复发布 Gen104，**自然 3/3、policy 5 日 PENDING**。
- 指标：`fundana-risk-2026.12.3` 全量 8,924 只（2 no_nav）；365 天 confirmed 7,378、unconfirmed 4、no_series 1,542。472007 3.0559%、013492 1.9733%、008875 3.4839%（partial）、004401 −13.4201%。尾部 `fundana-tail-2026.12.3` 8,924 行，前瞻 `forward-observe-2026.12.3`。
- 分类/分位：classifier `style-2026.12.3`，472007=bond_rate；active 利率债误分信用债 39→0。同类分位同契约/同截止日/confirmed/raw 比率，472007 n=316、Calmar 21.594。
- 报告：`20261216T174019-daily-f6a8fd#r5`（formal_publication，正式榜单已更新）。scheduler 07:30/22:50 +08:00。
- CI：最近 run `49766783316` 五 job 成功；本地全量 2186 tests OK skipped=13；制品 sha256 `de446c19672ccd75ad8cde1bbfea0e13b0cb86ceae25e858a15fd5fd8093d17b`。
- Release：`v1.2.0` prerelease（→ 912ecb1）；历史 v1.1.1 / v1.1.0 等不移动。
- 备份：`backups/20261216T170321-pre-1.2.0/20261216T170322-pre-1.2.0` valid=true、10,257,685,821B、includes_raw=true、PROTECTED、恢复点 b26466f7…。
- 卷与入口：`fundana-var`、`fundana-reports`、宿主 `./backups`；Web/API `http://127.0.0.1:8091`。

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
