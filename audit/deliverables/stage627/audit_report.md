# Stage 6.27 审计报告 — 数据完整性、精确收益与分类口径

- 轮次：Stage 6.27（AUTO-GAP / ECON-PRECISION / STYLE-PEER / FORMAL-SCOPE / UI-MOBILE）
- 仓库：https://github.com/slowalker-uhi/fundana ，main
- 部署代码提交：`912ecb1dc5d259b4042d653142fe56b9fbf848ec`（镜像 `fundana:1.2.0`，image `sha256:b519fd0b…`，linux/amd64）
- 评审基线：`2690672`（v1.1.1 后的文档头）→ 部署 `912ecb1`；期间代码提交 `7c51980`、`902b252`、`3a4366e`、`912ecb1`
- 生产：api/scheduler healthy，`code_version 1.2.0`，schema 0081 / 98 表
- 新发布：generation **104**，publication `31882e6c538642bc9c188132cf53e01e`，nav/metric **2026-12-15**，committed 2026-12-16T17:54:18+08:00
- 正式榜：稳健 3、增强 1；同发布八榜去重 148 只。全部榜位保留在 `published_boards`，正式成员只认 `FORMAL_BOARDS`
- 策略证据：仍为 `RESEARCH_ONLY / INSUFFICIENT`，本轮不宣称策略已获科学验证

## 1. 本轮修复

### 1.1 缺口发现不再被 500 条截断

旧 `ops_health.discover_gaps.missing_on()` 先按代码排序再 `LIMIT 500`，真实当天缺失 914 只时大量 `not_due` 挤掉真正到期的日频基金/ETF。修复为完整候选进入发现集合，再由 `plan_gaps` 按状态、优先级与预算消费；`candidate_count / over_limit_candidates` 明确区分发现与消费。

生产验证：`_gap_recovery_round` 对目标日发现 `missing_on_as_of=903`、`over_limit_candidates=403`，新入队 403（其余已在队），证明超过 500 的候选不再消失；该轮有界尝试 100、补上 0（外部源仍未给出更多可确认值），属于真实结果而非失败隐藏。

另对审计确认有公开净值的 20 只 ETF 执行 `collect --domain nav --codes ... --force`：20/20 成功、14,676 行历史响应入库，目标日 2026-12-15 全部补齐。覆盖变化：

- 修复前：strict 7732/7991 = 96.7589%，差 20；全量 7832/8746 = 89.5495%
- 修复后：strict **7752/7991 = 97.0091%**，slack 0；全量 **7852/8746 = 89.7782%**

### 1.2 收益公式契约 fundana-risk-2026.12.3

旧链路连续交易日优先采用供应商两位小数 `growth_pct` 复利，240 次复利把舍入噪声滚成 10–20bp 年收益偏差。新契约：

- 普通连续日按四位单位净值环比计算经济收益；
- 已登记事件优先，按 `(unit_cur × split + dividend) / unit_prev − 1`；
- 未登记分配仅在 `Δacc−Δnav > 1e-4` 且 Δacc 在合理范围内由 `Δacc/unit_prev` 还原，并计 `distribution_inferred_rows`，质量标 partial；
- `acc = k·unit (k≠1)` 结构性比例不误当分红；
- 单位净值缺失才退回 growth，首行无基期不计收益；
- 指标、对比、回撤、尾部指标（`fundana-tail-2026.12.3`）、前瞻（`forward-observe-2026.12.3`）使用同一路径；旧契约指标保留不覆盖。

生产 365 天对照（as_of 2026-12-15）：

| 基金 | 旧 v2026.12.2 | 新 v2026.12.3 | 独立参考/公开披露 | 备注 |
|---|---:|---:|---:|---|
| 472007 | 3.2000% | **3.0559%** | 3.0559%（汇添富官网 3.06%） | 精确一致 |
| 013492 | 2.2036% | **1.9733%** | 1.9733%（天天基金 1.97%） | 精确一致 |
| 008875 | 3.6187% | **3.4839%** | 3.4839%（含 0.01 分红） | distribution inferred → partial |
| 004401 | −13.2019% | **−13.4201%** | −13.4201%（含两次分红） | partial |
| 019161 | — | 4.0059% | 4.0059% | 含分红 partial |
| 009615 | — | 3.4765% | 3.4765% | 登记事件 confirmed |

全量重算：8,924 只（2 只无 NAV），365 天指标 confirmed 7,378、unconfirmed 4、no_series 1,542；同 as_of 新旧均有数的 7,377 对，收益差中位 −5.79bp、绝对中位 6.38bp、≥10bp 2,516 只、≥20bp 686 只（含事件口径差异，逐只异常仍需事件复核）。尾部新契约 8,924 行、5,564 行有 MDD。

### 1.3 分类与同类分位

- 基准解析先判利率/政策性金融债，再判信用债，并从信用关键词移除泛化“金融债”；政策性金融债不再被误分信用债。
- 472007 生产分类从 `bond_credit` 修正为 `bond_rate`，classifier `style-2026.12.3`；活跃利率债基金中误分信用债从 39 降为 0。全量风格重算 8,764 只。
- 同类分位限定：同风格、同公式契约、同 `end_date`、active、return_evidence=confirmed、risk_estimable=1；比率用 raw_sharpe/raw_calmar。472007 分位样本 316 只、as_of=2026-12-15、basis=`raw_ratios_same_end_date`，Calmar 21.594（旧分位用截断值 20）。

### 1.4 正式身份、对比窗口与图表

- 详情与对比 `formal_member/formal_boards` 只认 `FORMAL_BOARDS`（稳健/增强）；同发布其他榜位只进 `published_boards`。验证：013265 仅观察榜，formal=false、published_boards=[观察榜#1]；472007 本轮已真实进入稳健榜 #2。
- 对比截止日取当前指标横截面日，不再取 `min(每只最新日)`。002924、013835 无效不拖累有效基金，仍为 2026-12-15；未对齐共同窗口的基金标 `common_window_mismatch`、不出数。
- 后端输出 `missing_trade_days`，前端结合自然日与交易日历断线：春节/国庆不再误报缺口，真实 2026-11-17 缺失在 11-18 标 1 个交易日缺口。

### 1.5 移动端卡片与手动发布门禁

- 修复 `web/styles.css` 中字面量 `\n` 导致的整段移动端卡片 CSS 失效；390/360 生产截图恢复边框、圆角、两列指标与操作区。
- 手工 `publish --run-id <screen_run>` 的覆盖门禁原先只按 `run_context.run_id` 查 pools，而 screen run 通过 `screen_run_id/context_id` 绑定，误报 policy_unqualified；已修查询并生产发布验证。

## 2. 真实发布过程（不隐藏阻断）

1. 17:38 自动入口 `daily` 在 snapshot_guard 因供应商快照字段标签 `showday=[12-16,12-15]` 但值落在 prev 字段而 `unverified_snapshot_label / insufficient_sample`，按规则 controlled_skip，未写 NAV。
2. 使用已验证 20 只 ETF 的定向采集补齐目标日；完整重算新契约指标、尾部、风格。
3. 建立候选上下文 `af2619706c2dd269e94155397b7a5f24`：strict 7752/7991 qualified、full 7852/8746 qualified、blocked_by=[]。
4. 绑定上下文执行 screen `20261216T174042-screen-ece394`：as_of/metric_as_of=2026-12-15，L9 通过 17、正式发布 4（公司/家族/配额折叠 13）。
5. 执行真实跨源核对：daily batch 17,158 行 mismatch 0；外部样本 12 只（蛋卷）1,416 行 mismatch 0。绑定校验批次后手工 publish；没有 `--force`，没有降阈值，没有改旧 Gen103。
6. 发布 Gen104 并生成 `daily-data-report-v2` 报告 `20261216T174019-daily-f6a8fd#r5`（formal_publication，正式榜单已更新）。`fundana verify --db --fast`：176 文件、problems=[]。

## 3. 验证与限制

- 本地全量：**2186 tests OK, skipped=13**；CI run `49766783316` 五 job success（backend/browser/frontend/image/image-verify）。
- 生产浏览器：12 图、14 checks 全 pass、0 pageerror；390/360 无横向溢出，移动端卡片 computed border=solid、圆角生效。
- 备份：`backups/20261216T170321-pre-1.2.0/20261216T170322-pre-1.2.0`，valid=true、10,257,685,821B、includes_raw=true、已 PROTECTED 并登记恢复点。
- **PENDING**：自然 3/3、policy 5 日仍未达成；本轮 publication 是 snapshot guard 阻断后的受控恢复发布，不冒充自然窗口。11-17 历史净值断层尚未全市场回补。事件表覆盖不全（部分分红仍由累计净值差额推断，标 partial）。策略 IC/DSR 与前瞻成熟队列仍未验收。
- 历史冻结 Gen103 与旧契约指标保留；没有清理历史契约行（80,298 行），留给后续受控 prune。
