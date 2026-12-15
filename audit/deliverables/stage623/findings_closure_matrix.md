# 缺陷关闭矩阵（Stage 6.23 更新，2026-12-15）

> 历史 F01–F159 明细见 git：`git show HEAD~1:audit/deliverables/stage622/findings_closure_matrix.md`。
> 本文件只列本轮触及/复核的条目，状态口径：FIXED = 代码已改且有测试/证据；PARTIAL = 部分场景已修；
> OPEN = 已定位未修；PENDING = 本轮未动。

| 编号 | 级别 | 状态 | 位置 | 本轮证据 / 残留 |
|---|---|---|---|---|
| DUE-01（新，strict due 证据链） | P0 | **FIXED（证据链）/ 业务缺口 OPEN** | coverage_policy.py、coverage_evidence.py | decide() 漏顶层 due_strict → 证据写 unavailable/den0。修复后生产验证 7723/7987=96.6946%（shortfall 25）；真实缺口未消除 |
| HOLD-02（新，早退独立任务） | P0 | **FIXED（代码+隔离+生产）** | daily.py | 四处早退接 `_early_exit_tasks()`；1.0.36 手工 daily 实测 maintenance/raw_evidence/forward(2065 matured)/db_optimize ok。hold 释放的业务证据校验未做（PARTIAL） |
| forward 配置读取 | P0 | **FIXED** | forward.py `_f()` | `cfg.get("forward", {})` 把 {} 当键 → unhashable dict；1.0.36 修复 + 4 回归测试 |
| F-110 / F-156 | P0 | **PARTIAL** | holdings_evidence.py、engine.py | 排序披露收紧（top1 ub=lb；top10 ub=lb+min(unknown,(10-k)×last)）；155 L8H 复算 unknown 144/limited 9/no_data 2/violation 0（原 148/5/2/0）。残留：5/9 limited 原文核对、80/83/72 归因、全 L1–L10、待核组 PC 入口 |
| F-157 | P2 | **PARTIAL（未动）** | fees/model.py | 沿用 6.22 状态 |
| F-159 / D-158 | P2 | **PARTIAL（未动）** | metrics/contract_audit.py | 沿用 6.22；阈值 API 身份显式化未做 |
| F-129 / D-128 | P1 | **PARTIAL（代码已有，未验证）** | db.py、guards.py | 619e59a 已实现 migration_state 五态；本轮未做生产验证与隔离 restore |
| F-147 / RATIO-02 | P1 | **保持 6.22 结论** | thresholds.py | 正式 capped 未改；raw 影子不晋级 |
| F-148 / F-149 / D-159 | P1 | **PENDING** | — | 本轮未动 |
| F-146 / D-146 | P1 | **PENDING** | — | 本轮未动 |
| F-152 / F-153 / D-152/D-153 | P2 | **PENDING** | — | 本轮未动 |
| F-150 / D-160、F-151 / D-161 | P2 | **PENDING** | — | 本轮未动 |
| D-119 真实前瞻 | P1 | **PARTIAL** | forward.py | hold 期间 matured 2065 真实刷新；公平基准与准入未做 |
| D-162 自然验收 | P0 | **OPEN** | — | 0/3；hold 未解除 |
| UI-PC-01 | P0 | **PARTIAL** | web/app.js | 主榜 hold 状态已修并有真实截图；默认字段/比较共享路径/自选任务/待核组入口未做 |

**计数（Stage 6.23 第一批）**：新增/定位 3 个根因（DUE-01、HOLD-02、forward `_f`）→ FIXED 3（代码+生产验证），
业务缺口（strict 差 25 只）保持 OPEN；F-110/F-156 维持 PARTIAL；其余 PENDING。

**提醒**：155 只复算的 144/9/2/0 是只读研究，不是新正式榜；gen102 仍是 2026-12-11 的历史发布；
hold 未解除。
