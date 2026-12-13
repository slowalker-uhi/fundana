# D-118 / F-69 影子配额（Stage 6.18）

任务书 §9 的 D-118 裁定为 CONDITIONAL_APPROVED：**先把“展示配额”与“质量判定”解耦，只做影子，不改正式入榜**。
本目录保存该影子实现的证据、复现方式与生产只读数字。

## 1. 这一轮做了什么（一句话）

在正式选榜之后，按“已通过全部门（L1–L9 + 风险门 L8R + 持仓门 L8H）”的合格窗口再算一次独立配额，
结果只写进新表 `board_quota_shadow`，**正式 `screen_pick` 一行不动**。

## 2. 三态表述

| 态 | 内容 | 状态 |
| --- | --- | --- |
| 代码实现 | `fundana/screen/quota.py`（纯函数）、`board_catalog` 的 cap/dedupe 口径、`engine` 的影子计算与写库、迁移 0074 | 完成 |
| 隔离验证 | 专项 25 测试 + 直接相关 96 测试；0074 二次 `db.migrate` 返回 `[]` | 通过 |
| 生产生效 | 生产镜像仍是 `fundana:1.0.29`（schema 0070），**未应用 0074，未产生任何影子行** | 未生效 |

生产只读探针给出的是“若影子生效会是多少”的**计数级重建**，不是已写入的影子行 —— 逐 code 的重建只在 run 内可用（`_dropped` 里有被截断的尾部），历史 run 只留 `board_trim_json` 的计数与前 20 个样例 code。

## 3. 影子口径（严格只扩容，不放宽）

- 合格集来源：`picks[board]` + 该榜因**配额**被截断的尾部（`formal_target_trim` / `watch_quota` / `locked_quota`）。
  质量门、风险门、持仓门、家族去重、公司上限、风格上限的落选**一律不进合格集**，只作为 `held_back` 的归因记录。
- `shadow_selected = min(cap, eligible)`；`cap` 只是上限，**不为填满放宽任何条件**。
- `eligible < cap` 时 `blocked_reason="insufficient_qualified"`，绝不补造候选。
- 影子集合必须包含全部正式成员：若出现 `lost` 非空，`detail.warnings` 记 `shadow_lost_formal_member`（测试锁死该行为）。
- 写库失败不阻断发布：异常 → rollback → 以 `blocked_reason="shadow_failed"` + `detail.error` 重试一次 → 仍失败则只返回，`run_screen` 照常返回结果。

### 3.1 各榜 cap 的来源

只有 Stable / Enhanced 是真扩容（这次解耦要解决的正是它们共用一个容量约束）；其余 6 榜的 cap 沿用既有配额常量，不借影子改业务口径。

| 榜 | cap | 依据 | 合格窗口重建 |
| --- | --- | --- | --- |
| bond_stable | 50 | D-118 独立展示上限 | `truncation_tail`（+`formal_target_trim`） |
| bond_enhanced | 50 | D-118 独立展示上限 | `truncation_tail` |
| bond_core | 50 | `CORE_QUOTA` | `picks_only` |
| bond_core10 | 10 | `CORE10_QUOTA` | `picks_only` |
| bond_long | 20 | `LONG_QUOTA` | `picks_only` |
| bond_watch | 150 | `WATCH_QUOTA` | `picks_only` |
| bond_locked | 60 | `LOCKED_QUOTA` | `picks_only` |
| bond_rookie | 30 | `ROOKIE_QUOTA` | `picks_only` |

`picks_only` 的理由：core / core10 / long / rookie 的选样还夹着风格上限、相关性剔除、5 年覆盖等约束，
按 code 级重建“配额截断前的顺序”不可靠；这些榜的 `held_back` 仍按原原因归因（`style_cap` / `company_cap` / `quality_gate`），绝不放宽。

## 4. 生产只读数字（gen102）

探针：`probe_shadow_check.py`，`sqlite3` URI `file:/app/var/db/fundana.db?mode=ro`（`uri=True`，**不用 `immutable=1`**），
运行方式 `docker exec -i fundana-api python - < probe_shadow_check.py`。输出落 `shadow_check.json`。

- publication_id：`414f6da355584fa7be935d61eb20e5ff`
- run_id：`20261212T225733-screen-d8fcf4`，generation 102
- nav_as_of 2026-12-11 / metric_as_of 2026-12-11，l9_pass 161，published 48

| 榜 | cap | selected | 配额截断尾部 | 合格窗口 | shadow_selected | 增量 | cap 挤掉 | blocked_reason |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| bond_stable | 50 | 36 | 34 | 70 | 50 | +14 | 20 | — |
| bond_enhanced | 50 | 12 | 0 | 12 | 12 | 0 | 0 | insufficient_qualified |
| bond_core | 50 | 42 | 0 | 42 | 42 | 0 | 0 | insufficient_qualified |
| bond_core10 | 10 | 10 | 0 | 10 | 10 | 0 | 0 | — |
| bond_long | 20 | 20 | 0 | 20 | 20 | 0 | 0 | — |
| bond_watch | 150 | 105 | 0 | 105 | 105 | 0 | 0 | insufficient_qualified |
| bond_locked | 60 | 13 | 0 | 13 | 13 | 0 | 0 | insufficient_qualified |
| bond_rookie | 30 | 30 | 0 | 30 | 30 | 0 | 0 | — |

**发布规模：48 → 62（+14，全部来自 Stable）**。Enhanced 12 只已是全部合格候选，扩容无对象；
这正是“不为填满而放宽”的可观测结果 —— 影子在 Enhanced 上返回 `insufficient_qualified` 而不是硬凑 50。

`board_trim_json`（正式口径的落选原因）：`family_rep_lost` 37（stable 33 / enhanced 4）、`company_cap` 42（stable）、`formal_target_trim` 34（stable）。
Stable 的 70 = 36 正式 + 34 被总名额截断；家族/公司上限已在这 70 之前生效，影子没有再放宽它们。

## 5. 复现

```bash
# 专项 + 直接相关测试（只跑这些，不跑全量）
.venv/Scripts/python.exe -m unittest discover -s tests -t . -p "test_stage618_quota.py" -v
.venv/Scripts/python.exe -m unittest -v tests.test_board_catalog tests.test_board_scope tests.test_screen tests.test_rank_turnover

# 生产只读探针（不改生产库）
docker exec -i fundana-api python - < audit/2026-12-api-audit/stage618/quota/probe_shadow_check.py
```

本地隔离验证（测试内完成，无需手工）：临时库 → `db.migrate` 应用 0074 → 再次 `db.migrate` 返回 `[]`；
`board_quota_shadow` 8 列 + PK `(run_id, board)` + 索引 `idx_bqs_run_board`。

## 6. 未解问题 / 留给下一轮

1. **生产未生效**：镜像 `fundana:1.0.29` 是 schema 0070，0074 与新代码都未部署。影子数字目前是只读重建，不是落库结果；要落库必须构建新镜像 → 应用迁移 → 跑一次 screen，届时 `screen_run` 里才有真实的逐 code 归因。
2. **核心榜窗口只能到 `picks_only`**：core / core10 / long / rookie 的合格窗口无法从历史 run 复原到 code 级。要 code 级复原，需要在 `_rank` 里把“配额截断前的顺序”一并留证（例如 `board_trim_json` 记完整 code 序列而非前 20 样例），这是下一轮很小的改动。
3. **Enhanced 结构性缺货**：12/50 的缺口不是配额问题。放开名额不会让 Enhanced 变多，真正约束是风格上限与 `enhanced_total_quota` 之外的合格候选总量；D-118 若要“Enhanced 展示更多”，得回到候选池质量与风格配比，而不是继续调 cap。
4. **Stable 影子 50 里有 20 只被 cap 挤掉**：说明放开到 50 仍未用尽 70 的合格窗口。cap 定为 50 是决策值，不是推导值；若后续要评估 60/70，只需改 `DISPLAY_CAPS` 一行并重跑影子，不影响正式榜。
5. **正式榜与影子的差异解释**：本轮只在 run 内可得逐 code 的 `held_back`（cap / family_dedupe / company_cap / quality_gate）。历史 run 只能给计数，审计时要区分这两种粒度，不要把计数当逐只证据。
