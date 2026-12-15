# 下一阶段计划（Stage 6.23 候选）

> 状态口径延续三态：**代码实现 / 隔离验证 / 生产生效**。本轮（Stage 6.22 第一批）
> 只完成前两项 + 一次真实部署与观察；凡未在生产验证的一律写「未生效」。
> 承接 Stage 6.21 结论（`audit_report.md` §30）与本轮 §31。

## 一、本轮已经落地（不要再重复做）

1. **独立发布 hold（D-157 / OPS-01 / F-110·F-156 的一部分）**
   - 代码：0081 迁移 + `publish/hold.py` + `publish/commit.py` 闸门 + daily held 分支；
     CLI `publish-hold status|activate|release`；API `GET /api/v1/publish/hold`。
   - 已提交 `18d05ac`，CI run 49447093437 五 job 通过（含同候选镜像内全量回归）。
   - 生产：`publish-hold` 已激活、scheduler 已按 hold 模式恢复（见 §36）。
2. **逐约束持仓证据（D-157）**
   - `holdings_evidence.evaluate_constraints()`：五条硬门各自给下界/上界/限值/判定；
     `eligibility()` 输出 `holdings_qualified / limited / unknown / violation / no_data`。
   - 真实复算（12-11、run `20261214T170125-screen-cd02fc`）：155 只 L8H =
     **148 unknown / 5 limited / 2 no_data / 0 known_violation**；
     unknown 归因 convertible 146 / top1 150 / credit_issuer 145 / top10 138 / credit_top3 126。
     → 旧口径 2 只正式，新口径下 **5 只可凭"有限披露 + 上界满足"进入正式候选**，
     其余 148 只进「持仓待核」，不再一律拒之门外，也不放宽任何一条硬门。
3. **正式比率口径回到 capped（RATIO-02）**
   - `SCREEN_CONTRACT=screen-bond-v12.1-2026.12.15`、`RATIO_BASIS=capped`；
     raw + 2% 相对滞回 = 独立影子（`SCREEN_SHADOW_CONTRACTS`），需独立 batch_id。
   - 真实影子（同 run，8,428 决策 / 21,750 配对观测）：分位最大位移 **31.46**、
     均值 0.79、位移≥0.05 的观测 **2,274**、最小 Spearman **0.866**；
     cap_hit：sharpe 165 / sortino 1,592 / calmar 543。
     → 证明「ceiling 反事实最终榜相同」不等于两种口径等价，raw 切换缺预声明研究。
4. **D-158 日表多契约盘点**
   - `metrics/contract_audit.py` + CLI `contract-audit`；12-11 实测
     12.1 与 12.2 **各 62,265 行 / 8,895 只**，跨契约重复键 **62,265**（每个键两份）。
   - 读取侧（`metrics/pit.py`、`api/rankings.py`）本来就按 `formula_contract` 锁定，
     本轮补的是"这件事可被数出来、可被报告引用"。

## 二、必须先解决（P0）

1. **161→2 的逐基金归因与完整影子重筛**（F-156 未闭合部分）
   - 现状：已有 155 只的逐约束归因；缺 80 identity 与 83 scope 取消的逐只对账、
     72 只反事实是否含无持仓/冲突，以及 L1–L10 全链在同输入下的复现。
   - 验收：一份可复跑的脚本输出逐 fcode 的层/原因/证据，且 155+2+72 的数字能互相解释。
2. **「持仓待核」成为可查询分组**（不新增主页面）
   - 现状：`screen_decision` 已带 `holdings_unknown:<constraint>` 原因码，但没有独立列表。
   - 做法：在观察池（`bond_watch`）下增加 `review_group=holdings_pending` 的筛选视图，
     与正式榜严格分开；不占正式名次、不进正式统计。
3. **正式发布恢复**：hold 解除条件 = 逐约束证据 + 真实日期证据 + 恢复点 + 全门通过。
   - 只有满足后才 `publish-hold release --evidence ...`，并在同一天观察 publication 指针。
   - 自然窗口从解除后的下一个交易日 22:50 重新起算（**当前 0/3**）。

## 三、按授权继续推进（P1）

- **D-159 公告级事件**：接入基金管理人公告/分红送配源，先 200 只样本做事件级覆盖；
  10 条 zero_split / 1,529 use_growth 需要真实事件分母，不得用派生数据充当公告级证据。
- **D-160 份额代表影子**：54 个受影响身份 + 剩余 LO，先影子对比折叠前后榜单与费率差异；
  机构专属份额不得代表零售。
- **D-161 费率生效日与消费者接线**：`fee_term_applicability` 的 20,031 档里
  lo/hi 为 NULL 的判定语义要落到 API/榜单/详情/对比/前瞻的同一处；每批 ≤200 只。
- **D-119 真实前瞻**：用 0071 唯一经济观察与合法角色引用，对已成熟旧冻结预测做
  due-only 刷新；本轮的 hold 分支已经做到"不发布也刷新"，还缺 30/90/180/365 天的
  真实到期统计与公平基准对照。
- **F129**：`pending_migrations` 的 ok/unreadable/no_ledger 三态与只读 WAL 权限反例；
  本轮未动，仍列为下一轮开工第一项。
- **一次匹配隔离恢复**：以 `backups/20261215T103150-pre-1.0.34` 为准，恢复到隔离卷、
  迁移到 0081、起 API 做 verify/snapshot/持仓/日表/自选端点核验，记录 RPO/RTO。
- **PC UI**：主榜/详情的"历史合格 vs 当前暂停/待核"状态、对比页共享后端经济路径、
  自选真实分组/备注/批量对比/导出落盘。本轮未改前端。

## 四、明确不做

- 不为了让榜单"有人"而放宽任一硬门、身份最坏情况或覆盖率门槛。
- 不把 raw 口径或 2% 相对滞回直接扶正为正式规则（缺预声明研究与准入证据）。
- 不删除 12.1 历史日表、不改写旧 publication、不用 `MAX(computed_at)` 混母体。
- 不在 hold 未按证据解除时发布新 generation，也不用停 scheduler 代替风险控制。
