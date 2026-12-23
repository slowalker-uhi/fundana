# Fund-ANA V2 · 债券型基金研究与可信发布系统

> 以**可信数据**为基础的辅助投资决策系统：从数千只债券型基金里，按可复核的指标与规则筛出候选，并把"当时看到什么、为什么入选、后来表现如何"完整留痕。
>
> 本系统**不预测收益、不构成投资建议**。所有榜单都带证据等级与数据可信度，未通过前瞻验证的策略只标为研究/观察。

[![ci](https://github.com/slowalker-uhi/fundana/actions/workflows/ci.yml/badge.svg)](https://github.com/slowalker-uhi/fundana/actions/workflows/ci.yml)
[![tests](https://img.shields.io/badge/tests-2,237%20passed-brightgreen)](#测试与验证)
[![schema](https://img.shields.io/badge/schema-0083-blue)](#架构与目录)
[![image](https://img.shields.io/badge/image-fundana%3A1.8.14-informational)](#维护升级与恢复)

---

## 最新筛选口径（Stage 6.40 / 1.8.14 候选）

当前唯一公开榜单是**债券基金表现榜**：同一截止日的三年复权年化为正、达到同类中位数、且三年最大回撤不超过本类冻结上限。每只基金只保留一个按固定规则选出的代表份额；不再向用户展示候选分层、规模/费率/经理/持仓硬门、动态分位、公司配额或 Top10/核心派生榜。

- 页面入口：`/#/rankings`（单一名单，搜索、类型筛选、排序、详情、对比、自选、CSV 导出）
- API：`GET /api/v1/performance/ranking`、`GET /api/v1/performance/fund?code=<代码>`
- 规则实现：`fundana/screen/performance.py`；历史旧发布与旧规则代码仅用于追溯，不再作为新发布口径。
- 生产基线（2026-12-22 22:50 自然窗口，Gen121）：入选 **714 只**；8 个类型同类比较，无候选分层。上一基线 Gen120 为 711 只（补证对照）。

## 1. 简介

Fund-ANA V2 是一个**单机可跑、生产可运维**的基金研究系统。它做四件事：

1. **采集**：多源抓取净值、持仓、费率、公司行为、生命周期公告，逐行留 raw 证据与哈希；
2. **计算**：在冻结的公式契约下算九周期风险收益指标（收益/波动/回撤/Sharpe/Sortino/Calmar/VaR/CVaR…）；
3. **筛选**：单一债券基金表现榜（三年复权年化/回撤/同类中位）；历史 L1–L10 与八榜保留供追溯；
4. **发布**：把一轮结果原子提交为不可变 publication，之后用真实净值做前瞻跟踪，全程可回溯。

工程上有两条硬约束贯穿全仓库：

* **不可变优先**：发布记录、运行上下文、覆盖证据都只追加不改写；修正走"向前重发"而不是改历史；
* **门禁不可降**：覆盖率/日期证据/契约一致性不达标时，宁可保持上一版发布、等下一次披露。

## 2. 核心功能

| 能力 | 说明 | 入口 |
|---|---|---|
| 多源采集 | 天天基金 / 腾讯 / 蛋卷 / 中债 / 证监会 EID，逐源隔离、可撤源 | `fundana collect` |
| 净值融合 | 只填空档、逐行写证据、支持整源撤回（`fund_nav_retracted`） | `fundana nav-fuse` |
| 指标计算 | 九周期（30/90/180/365/730/1095/1825…）风险收益指标，公式契约版本化 | `fundana metrics` |
| 规则筛选 | 单一表现榜（三年收益/回撤/同类中位）；旧 L1–L10 八榜仅供历史追溯 | `fundana screen` |
| 不可变发布 | `publication` 原子提交 + 校验 + 追踪榜 + 前瞻 cohort | `fundana publish` |
| 覆盖证据 | 同日同快照冻结：分母/分子/模式/阻断原因，API 与 UI 一致展示 | `GET /api/v1/coverage/status` |
| 数据集日期语义 | 冻结值 / 当前横截面 / 落库时间三分离，禁止互相回填 | `GET /api/v1/meta/datasets` |
| 前瞻验证 | 按 cohort 冻结，30/90/180/365 天真实净值评价 | `fundana forward` |
| 研究能力 | 影子榜、IC/DSR、组合诊断、幸存者偏差、容量曲线 | `fundana shadow-rank` 等 |
| 生产守卫 | 迁移与重大写入的技术前置条件（恢复点台账） | `fundana migrate` / `guard-check` |
| Web 界面 | 16 个视图，普通 / 研究 / 专业三层 | `http://127.0.0.1:8091/` |

## 3. 界面展示

> 截图取自本机生产实例，数据为公开基金代码与指标，无账号、无密钥。

| 概览 | 榜单 | 基金详情 |
|---|---|---|
| ![概览](docs/images/overview.png) | ![榜单](docs/images/rankings.png) | ![详情](docs/images/fund.png) |

概览顶部只有**一条**状态栏：正式净值日、指标日、覆盖状态、陈旧度。点开才看到每个数据集的 as_of / available_at / 是否冻结——这三个值不允许互相回填。

### 每日更新与可见交付（长期原则）

- **最新可靠数据日 / 当前指标日 / 上次正式榜单日** 分开显示：净值日不是指标日，当前指标日
  也不是发布冻结日；榜单行使用发布冻结口径，自选/详情使用最新可信指标并标出指标截至日。
- 每日任务在主窗口（07:30 / 22:50 +08:00）自动更新：最新可信 NAV -> 单基金当前指标 ->
  当日数据/指标状态；只有覆盖（全量 ≥88% 且严格到期 ≥97%）、日期证据、风险等全部门通过
  才更新正式榜单与日报。门禁未过时保留上一版正式榜并在页面如实标注，不降门槛、不伪造日期。
- 每轮开发至少交付一个用户可见且可用的生产变化（`VISIBLE-DELIVERY-01`），不以后台测试、
  影子排序或版本号代替。使用说明与限制见 CHANGELOG 与报告页。

**当前生产（2026-12-22 23:15 +08:00，`fundana:1.8.13`，image `sha256:9ec8a968…`，GIT_SHA `28f43ac`，tag `v1.8.13`）**：唯一正式榜单 **Gen121**（`ac35099f4010488eabd319e4cc6b5cfa`，run `20261222T231153-screen-1e6bb1`，context `701272f456913cee3609318874ab2fdf`，nav/metric 2026-12-22，契约 `screen-bond-v13-performance-2026.12.22`）；**入选 714**（8 类：可转债59/信用30/指数74/一级33/纯债265/利率28/二级117/中短债108）。`verify --db` 742 文件 `ok=true`（generation 121）；UI 21/21、7 张截图、0 pageerror；本地 2,290 tests OK（skipped=13，311.347s）；镜像全量 2,263 tests OK（skipped=13，347.073s）。2026-12-22 22:50 自然窗口 `20261222T225000-daily-cf6b9b`（trigger=auto、force=False）成功，gate blocks=[]（warning: validation_cross_source / valuation_unavailable / stale_publication / dsr_skill），应披露净值日自然调度 **2/3**（12-23 07:30 因 no_new_effective_date 受控跳过、不计入；下一窗口 2026-12-23 22:50）。受控重筛日报 `20261222T200038-daily-19cdfc#r2` 绑定 Gen120（711，正式名单变化 `债券基金表现榜 +705/-8`）；旧 `run_id` 深链可回看 Gen118 增强榜 #2，1.8.12 页头同步显示「历史快照」。Gen120 固定 cohort `20261222T200052-screen-3eedde`（正式 711 + control_style 1,446 + control_risk 2,133 = 4,290）已补评估 8,628 条 not_ready / 0 matured；Gen121 cohort `20261222T231153-screen-1e6bb1` 自动创建并记录 8,628 条 not_ready。恢复点 `backups/20261222T185004-pre-1.8.8/20261222T185005-pre-1.8.8`（valid / PROTECTED / includes_raw，13,103,531,075 字节）。历史 Gen118 及以前 publication/screen_decision/日报不变；更早季度逐键修复已完成（50,878 键，postcheck mismatched=0）。P1-B 样本外/前瞻、2027 推导日历（国务院通知+周末规则，state=derived；2028 官方未发布）、自然 3/3（2/3）、12 家族发行人级明细、严格 PIT current_only 字段/事件公告可见时间仍为后续项。

## 4. 快速开始

### 4.1 Docker Compose（推荐）

前置：Docker Desktop / Docker Engine + Compose v2。

```bash
git clone https://github.com/slowalker-uhi/fundana.git
cd fundana

# 1) 配置（只需端口与绑定地址；密钥类配置不要提交）
cp .env.example .env 2>/dev/null || true
#    FUNDANA_BIND=0.0.0.0   # 需要局域网访问时改成这个
#    FUNDANA_PORT=8091

# 2) 起 API + 调度器（首次会自动建库并跑迁移）
docker compose up -d
docker compose ps

# 3) 打开界面
#    http://127.0.0.1:8091/
```

首次建库是空库，需要采集：

```bash
docker compose exec api python -m fundana collect --source auto
docker compose exec api python -m fundana metrics --as-of 2026-12-10
docker compose exec api python -m fundana screen
docker compose exec api python -m fundana publish --run-id <上一步的 run_id>
```

### 4.2 本机 Python（开发）

```bash
python -m venv .venv && . .venv/bin/activate    # Windows: .venv\Scripts\activate
pip install -r requirements.txt

python -m fundana bootstrap
python -m fundana daily --source auto          # 快照→指标→融合→筛选→发布→跟踪
python -m fundana serve                        # http://127.0.0.1:8091/
```

> Windows 原生跑 SQLite 与定时任务有已知坑（只读句柄 fsync、CRLF、路径大小写），生产请用 Docker。

## 5. 使用指南

### 5.1 界面（16 个视图，三层）

| 层 | 视图 | 说明 |
|---|---|---|
| 普通 | `#/overview` `#/rankings` `#/tracker` `#/compare` `#/watchlist` `#/fund/<code>` | 看结论、看基金、做对比 |
| 研究 | `#/research` `#/forward` `#/report` | 影子榜、前瞻结果、发布报告 |
| 专业 | `#/diagnostics` `#/quality` `#/alerts` `#/api-health` `#/runs` `#/database` `#/locked` | 运维与数据质量 |

### 5.2 命令行（节选）

```bash
python -m fundana daily --source auto          # 日更（scheduler 内部调用的同一条链路）
python -m fundana screen --profile formal      # 只筛选不发布
python -m fundana verify                       # 校验当前发布产物与哈希
python -m fundana stats                        # 各表行数
python -m fundana guard-check                  # 变更风险 / 恢复点 / 自动迁移开关
python -m fundana backup --out /backups/x --include-raw --label manual
python -m fundana migrate --apply --backup-root /backups/x
```

### 5.3 API（节选）

| 端点 | 用途 |
|---|---|
| `GET /api/v1/overview` | 概览（含 `datasets` 日期语义块） |
| `GET /api/v1/coverage/status` | 覆盖证据状态（qualified / unqualified / incomplete / inconsistent / unbound） |
| `GET /api/v1/meta/datasets` | 每个数据集的 as_of / available_at / 冻结值 |
| `GET /api/v1/publications/current` | 当前不可变发布记录 + `meta.coverage` |
| `GET /api/v1/rankings?board=bond_core` | 榜单 |
| `GET /api/v1/strategy/evidence` | 策略证据强度（IC/DSR/cohort 数） |
| `GET /api/v1/healthz` | 存活探针（注意不是 `/health`） |

完整路由见 `fundana/api/server.py` 顶部清单。

## 6. 数据来源与方法

**来源**：天天基金（净值/持仓/费率/公司行为）、腾讯行情（指数与备用净值）、蛋卷（备用净值）、中债（收益率曲线）、证监会 EID（清盘/合并公告）。每个响应落 `var/raw/sha256/`，行级记录 `raw_sha256`，可按哈希复现。

**净值口径**：

* 收益用**单位净值 + 公司行为**还原总收益，不拿累计净值当收益（累计净值含分红再投资差异）；
* 分红事件存公告原文金额与"每 N 份"基准，标准化到每份；拆分用 `split_factor`（份额倍数），不把因子当收益率；
* 缺失就是缺失：不补造、不插值、不用今日日期回填。跨缺口只在两端净值水平可比时还原整段，并标 `dropped_obs`。

**指标口径**：公式契约 `fundana-risk-2026.12.2`。年化按实际跨度、Sharpe/Sortino 用无风险利率与最小可接受收益（MAR）逐期折算，超界值按契约对称截断并标 `cap_hit`。契约变更会归档旧指标（`fund_metric_invalid`）而不是就地覆盖。

**发布口径**：一轮发布必须同时满足

1. 覆盖门禁：到期覆盖率 ≥97%、全量覆盖率 ≥88%（`active_pilot` 档；`formal` 档还要求旧 90% 线）；
2. 覆盖证据：**同一天、同一快照、同一基金池**算出来的冻结证据，与发布净值日一致；
3. 日期证据：未证实的净值行不得进正式指标；
4. 空榜/坍缩检查：非空榜单不能盖过覆盖不合格。

任一条不满足 → 保持上一版发布，`run` 记 `skipped` 并写明阻断原因。

**分类口径**：短债 / 中长期纯债 / 一级债基 / 二级债基 / 可转债等风险敞口不同，不跨类横比；同一基金不同份额按家族去重，费率差异单独展示。

## 7. 架构与目录

```
fundana/
├── collect.py / navfusion.py      采集与净值融合（多源隔离、可撤源）
├── metrics/                       指标引擎（window/risk/consistency/contract）
├── screen/                        L1–L10 筛选、阈值、榜单、PIT 快照
├── publish/                       build / commit / gate / emptycheck / recovery
├── coverage_evidence.py           同日同快照覆盖证据（F-78）
├── datasets.py                    数据集日期语义清单（F-84）
├── guards.py                      迁移与重大写入的技术前置守卫（F-80）
├── runcontext.py                  运行上下文（不可变，绑定证据）
├── api/server.py                  HTTP API + 静态前端
├── migrations/                    83 个有序迁移（schema 0083）
└── web/                           原生 JS 前端（无构建步骤）
deploy/docker/                     Dockerfile / entrypoint / scheduler / healthcheck
audit/deliverables/stageNNN/ 每轮一个交付文件夹：五份固定报告 + 截图 ZIP + README 索引
docs/                              运维手册与截图
```

数据落 SQLite（WAL），默认在命名卷 `fundana-var`；发布产物在 `fundana-reports`。

## 8. 维护升级与恢复

**升级流程**（不可跳步）：

```bash
docker compose stop scheduler api                 # 1) 停写
docker run --rm --entrypoint python \
  -v fundana-var:/app/var -v fundana-reports:/app/reports:ro \
  -v "$PWD/backups:/backups" fundana:<当前版本> \
  -m fundana backup --out /backups/$(date +%Y%m%dT%H%M)-pre-<新版本> --include-raw --label pre-<新版本>
# 2) 备份必须 --entrypoint python（否则 entrypoint 会直接起 serve）；两个卷都要挂，否则一致性校验失败
docker run --rm --entrypoint python -v fundana-var:/app/var \
  -v "$PWD/backups:/backups" fundana:<新版本> \
  -m fundana migrate --apply --backup-root /backups/<上一步的包>    # 3) 显式迁移
# 4) 改 .env 的 FUNDANA_IMAGE / FUNDANA_IMAGE_ID，再起服务
docker compose up -d api scheduler
curl -s localhost:8091/api/v1/healthz
```

**守卫（F-80）**：迁移与重大写入（`repair-metrics`、`holdings-repair`、`corporate-actions`、`nav-retract`、`republish`、`publish`、`prune-contracts`…）在入口处要求**可用恢复点**：critical 需 24h 内含 raw 且 PROTECTED，high 需 24h 内含 raw，medium 需 72h 内。台账不存在时不是"默认放行"，而是拒绝。`FUNDANA_AUTO_MIGRATE` 已废弃：任何环境都不隐式迁移。

**恢复**：

```bash
docker run --rm --user 0 -v fundana-var:/app/var -v "$PWD/backups:/backups" \
  fundana:<版本> python -m fundana backup --restore /backups/<包> --target /app/var
```

恢复后必须 `chown -R 10001:10001 /app/var`（否则 WAL 只读报错），再 `--verify --db` 校验。

**保留策略**：日常 3 份 + 最近 2 个自然周各 1 份（同周同 generation 去重），PROTECTED 永不自动删。`python -m fundana backup-retention --apply` 只删带 `manifest.json` 的包。

## 9. 版本更新

版本号规则：`fundana:X.Y.Z` 是镜像标签，`vX.Y.Z` 是 Git annotated tag，两者与 `GIT_SHA` 必须一致；`schema` 迁移号与 publication `generation` 是另外两条独立序列，不混用。

* 变更记录：[CHANGELOG.md](CHANGELOG.md)
* 版本追溯：`git tag -n` / GitHub Releases（每个 tag 附验证方式与已知限制）
* 当前生产：见 `audit/deliverables/stage627/audit_report.md`（镜像、GIT_SHA、schema、generation、自然验收进度）

本仓库使用 **GitHub Actions 做云端验证与候选镜像构建**（backend / frontend / browser / image /
image-verify 五个 job），不在 Actions 里部署或写生产；部署、迁移与恢复演练仍在开发机与既有
Docker 环境执行（见 [AGENTS.md](AGENTS.md) §2）。

---

**免责声明**：本项目是研究工具。榜单与指标反映历史数据，不保证未来表现；任何投资决策与后果由使用者自行承担。
