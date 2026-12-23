# Stage 6.41 下一步计划（基于 Stage 6.40 / 1.8.11 / Gen120 与补证结果）

依据：Gen120 单一债券基金表现榜已上线（可比较代表 2,157，入选 711，8 类），1.8.9 补齐受控重筛日报与旧链接证据，1.8.10 建立表现规则 forward cohort 控制组，1.8.11 修复 Windows restore 冒号文件名。Stage 6.40 收尾补证已完成：冻结回放、季度/冻结发布时间留出、日报、旧 publication、严格 PIT 边界与字段级影子、12 家族调查、压力复投、Q1/Q2 raw 核查。补证结论不支持“新规则能跑赢”：季度 365 日新规则落后同类等权 0.776pp（回撤更低），冻结发布 5/10/20 日新名单收益略低于旧正式榜、回撤更高，至 2026-12-21 基本持平。下一阶段重点是成熟前瞻与剩余外部依赖，而不是继续调门槛。

## P0：策略验证与真实前瞻（P1-B，保持 RESEARCH_ONLY）

1. **Gen120 固定前瞻 cohort（已建立）**：`20261222T200052-screen-3eedde`，formal 711 + control_style 1,446 + control_risk 2,133 = 4,290；`is_revision=1`、`revision_of=Gen117`。后续 30/90/180/365 日由 daily 的 `forward.evaluate(due_only=True)` 评估；同日修订 cohort 不计入独立成熟样本，需按自然交易日累积。
2. **成熟前瞻**：按自然交易日累积成熟 cohort；在达到当前契约成熟前瞻、Rank IC 95% CI 下界 >0、DSR ≥0.95 及全部硬门前，正式榜只表述为“历史表现筛选”，不宣称“选基技能”。
3. **时间留出扩展**：季度快照目前只有 2026-03-31（180 日）和 2026-06-30（90 日）两个校准后样本外快照；继续按季度追加，不反复调参；2026-09-30 之后补齐 90/180 日。保留季度对照中“收益未跑赢、回撤更低”的事实，不删不利结果。
4. **旧策略 PIT 重建**：2026-11 之前旧规则没有冻结输入，季度历史只能做新规则 vs 同类等权/全代表等权；若要与旧策略做长窗口对照，需先重建当时可投池/分类/费率的 PIT 输入，不能拿当前静态字段回填。

## P1：新规则的可解释性和边界

5. **分类审计与 style-2026.12.4 修复（代码完成，未部署）**：Gen121 入选 714 合同基准 100% 非空；`classification_audit_gen121_result.json` 的 3 只复核候选（018679/018830 混合二级→credit/rate；270044 基准 45% 企业债+45% 可转债+10% 国债，权重 45<50 回退误归 rate）已在 `fuse/style.py` 修复：`classify_benchmark` 显式权重无 >=50% 主导类返回 None（全无比例仍关键词兜底）；`classify` 中 benchmark credit/rate 不再覆盖混合二级；`CLASSIFIER_VERSION=style-2026.12.4`。复核：018679/018830→secondary，270044→primary；离线影响全库 9,273 只中 183 只变化（6 孤儿 + 177 当前基金；含 4 只边界副作用待评审：013140/021331/660016 中短债→pure、005610 长债→pure）、Gen121 714 只中 5 只变化（`style_fix_impact_result.json`）。定向 124 tests OK；**未构建/未部署，生产仍 1.8.13 + style-2026.12.3，Gen121 publication 未改写**。部署前需评审 177 只当前基金与 4 只边界副作用并保留旧 style 历史；**评审决定（`style_fix_review_decision_20261223.json`）：接受 4 只边界副作用（与同法律类型 551 只一致；005610 避免误归 rate），待 22:50 窗口 3/3 后构建部署 1.8.14**；部署后下一 run 生效。仍待：逐类抽查合同基准变更/新份额/转型基金纳入分类版本；2025-12-31 回撤上限历史分类近似待有历史分类表后重标并保留旧版本。
6. **数据边界复核**：Gen95/96/97 冻结输入 `metric_json` 的 1095 指标缺 `end_date`（2 个日期不可回放）；Gen121 入选 714 已复核（`selected_anomaly_audit_gen121_result.json`）：1095 指标缺失 0、年化全部 >0（min 0.0217%）、`undefined=0`、`basis_quality=primary`、`return_evidence=confirmed`、`unconfirmed_steps=0`、`metric_flags` 空、`n_obs` 705–727、无同族/同代码重复；唯一 gap>30 为 000497 731 天（2014-01-17→2016-01-18，3 年窗外）；暂停申购 60 只仅展示不误写为可买。后续按新 cohort 继续抽样复算。
7. **事件公告可见时间**：16,877 条事件中仅 9 条 `em_dividend` CONFIRMED（8 条 `announced_at`）；15,007 条 DERIVED_SERIES、1,791 条 VENDOR_CONSISTENT、49 条 VENDOR_DECLARED、21 条 CONFLICT 无公告日期。严格 PIT 只能按 `ex_date/available_at` 截止；继续补公告原文/发布时间/来源/哈希，未证字段保持未知。
8. **申购状态影响**：新规则不设申购门槛，Gen112/115/116/118 新名单中 61–63 只 `confirmed_no`（暂停申购，约 8.6%–8.9%），旧正式榜 0 只；在详情/列表保持冻结与当前申赎状态并列展示，不把“可比较”误写成“可买”。

## P2：保留的旧数据/运维待办

9. **旧动态研究/增强待核（调查完成，仍待核）**：12 家族逐家族证据已留档（`pending_families_evidence.json`）；公开 2026Q3 季报 5.5 仅前五大债券/类别合计，2026 中期报告与 2025 年度报告同样仅「前五名债券投资明细」（519188 中报 15 页 5 行、年报 19 页 4 行，无全部债券明细；`pending_families_midyear_probe_result.json`），缺发行人级明细，12 家族全部维持 `holdings_unknown`（006896 credit_issuer limited_pass 但 top10 unknown）。后续需发行人级/完整前十债券证据，未证前不放宽。
10. **严格 PIT 字段级边界**：Gen116/118/120 字段级影子已交付（`pit_field_shadow_result.json`、`pit_provenance_result.json`）；历史表字段基本一致，但 Gen116 buyable 22/purchase 41、Gen118 purchase 2 不一致；asset_scale 279/281、share_scale 39 无 as-of 回退；费率 observed_at 全部 ≤12-14，且 src_jbgk_profile 提供 10,423 只决策前原始概况观察，其中 8,843 只与 fund_profile 三项费率逐项一致（0 差异；余 425 只无 JBGK 观察）；身份字段 full_name/company_name/estab_date 决策前观察覆盖 8,861/9,273 只、0 差异（412 只无观察）；无逐日版本表；profile/fund 多数 updated_at 12-22 07:38（Gen116 后），identity_status/family_id 无时间戳 current_only。后续需历史版本表。
11. **运维遗留**：2027 交易日历已按用户决定改用国务院 2027 放假通知 + 周末休市规则推导（`DERIVED_HOLIDAYS[2027]`，18 个工作日休市；`state=derived`、`usable=true`，2027-01-04 起门禁可用）；**用户 2026-12-23 指示取消 2027 官方休市通知复查（12:30 自动任务已删除，22:55 任务已移除该项）**；2028 仍缺表保持 `calendar_unknown_year` 阻断；连续 3 个应披露日自然调度已 **3/3**（12-21/12-22/12-23；12-23 22:50 自然窗口成功并发布 Gen122 714 只 nav 2026-12-23；下一窗口 2026-12-24 07:30）；1.8.14 已于 2026-12-24 00:02 部署（style-2026.12.4 + 2027 推导日历）；更早季度逐键修复已完成（累计 50,878 键，含 97 键/827 重复行聚合，postcheck mismatched=0；备份 `backups/stage640-holdings-pre-repair-20261222T220522/holdings_pre_repair.sqlite`）。Windows restore 冒号文件名、Q1/Q2 当前 raw_missing、压力复投、Gen120/Gen121 cohort 基线已关闭。
12. **旧链接页头 UX（已关闭）**：1.8.12 旧 `run_id` 深链页头显示历史 board/rank 与「历史快照」，与决策快照一致；当前 run 仍显示当前发布绑定。

## 验收口径

- 新榜发布：同一截止日的可核验复权净值链；覆盖/日期/原子发布/恢复点门禁继续生效；显示名单、API、CSV 成员与计数一致。
- 研究验证：历史表现筛选与未来预测能力分开；未达到样本外/前瞻验收线前不对外宣称预测能力、不自动切换为“已验证策略”。
- 每轮交付：`audit/deliverables/stageNNN/` 报告、矩阵、测试、验收日志、截图包、代码审查包与 README 索引；旧产物从 git 历史追溯，不覆盖历史发布。
