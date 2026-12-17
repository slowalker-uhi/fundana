# Stage 6.33 生产验收日志

时间：Asia/Shanghai；基线 `fundana:1.7.0`（`39c08e0`，Gen109）→ `fundana:1.8.0`（`db2d670`，Gen111）。详细事实见 `production_facts_stage633.json`。

| 时间 | 事件 | 证据 |
|---|---|---|
| 13:19:18–13:59:00 | 建立并验证 `pre-1.8.0` 恢复点（`backup --out /backup --label pre-1.8.0 --include-raw`，耗时 2,382.2s） | `backups/20261217T131918-pre-1.8.0`：valid=true、PROTECTED、含 raw；11,434,909,489 字节；7 件制品 sha256；recovery_point `79b2632269baa7c98601fd329678b784`；备份期间 publication 稳定 Gen109、reports 指针一致 |
| 13:59–14:07 | 部署 `fundana:1.8.0` 候选镜像，执行 `migrate --apply` 应用 `0083_purchase_fee_snapshot.sql`（low risk）；启动 api/scheduler | schema_migration 记录 `0083_purchase_fee_snapshot.sql` @ 14:07:00 sha256 `684fc4cf…`；容器 healthy；healthz `code_version=1.8.0`、tables=100 |
| 14:07:53–14:08:02 | `nav-evidence-repair --date 2026-12-16` | run `20261217T140753-nav-evidence-repair-aaa9b0`：lsjz 10/10 resolved；2026-12-16 7,902 行 `date_evidence` NULL=0（provider_dated 1,639 / change 6,263，flat_unproven 0） |
| 14:09:23–14:10:44 | `report-evidence` 重点 11 只复跑 | run `20261217T140923-report-evidence-1946ae`：11 只 ok=11；`fund_report_evidence` 2026Q3 最终 18 行/18 完整（旧 complete 记录未被覆盖） |
| 14:11:04–14:11:42 | `holdings-repair --from-raw --periods 2026Q1,2026Q2` dry-run/实跑/复跑 | 实跑 `20261217T141123-holdings-repair-edf08e`：15,275 键、mismatched 4,250、src_replaced 377、canonical_replaced 4,250、ledger_written 4,250、unresolved=0、errors=0；复跑 `1ea287` mismatched=0；raw_missing 10 |
| 14:21:33–14:22:52 | `dividends --codes 010803,019161,009615,003167 --pages 14` | run `20261217T142133-dividends-a4741f`：4 codes ok=4；events=8、confirmed=4（010803 06-15 0.0122 / 09-28 0.0063 / 12-10 0.0069；019161 11-09 0.013 均公告匹配 CONFIRMED）；009615/003167 与历史未匹配事件为 VENDOR_DECLARED |
| 14:23:14–14:23:45 | `collect --domain status --mode daily`（30,000 行 fresh，整日替换）→ `fuse --business-date 2026-12-17` | run `d22822` / `ac4c5a`；status API 30,000 行（hard cap，小于 directory 30,927）；fuse 完成新 style 分布（bond_rate 305 / bond_index 752 / bond_secondary_enhanced 1,735 等） |
| 14:23:45–14:24:26 | 首次受控 rescreen + `publish` | rescreen `297de7` → screen `2b39dd`，cross batch `daily-20db890814f9351d`；`publish` 以 `publication_blocked: validation_formal_target` 被正确阻断（正式候选缺目标日 pass），生产仍 Gen109；定位旧快照 raw 覆盖目标日 |
| 14:24–14:27 | 提交并部署 `9a8b9f0`（collect 整日替换）；重跑 rescreen + publish | 首次因未重采 status 仍被阻断（batch `daily-355e57082c1f116b` unit_nav non_target 8,000+）；随后重新 collect 修复 raw；rescreen `9b0107` → screen `8c5790`，batch `daily-b2f6c9e5c0d204bf`：unit_nav pass 7,897；`publish` 成功 **Gen110** `7beaa14f…`（中间发布，后被替换） |
| 14:31:46 | 为 Gen110 生成中间日报 | `manual-2026-12-17T14:31:46+08:00#r9`（后由 r10 取代，保留历史） |
| 14:34:15–14:35:33 | 修正固定费无边界档（`076149d`）部署后受控重筛 + 发布 | rescreen `20261217T143415-rescreen-bb8eeb` → screen **`20261217T143419-screen-693f33`**；cross batch `daily-6b18ef9bfa0846ff` 17,183 行，unit_nav pass 7,897 / non_target 570 / undetermined 249 / 0 mismatch；门禁 0 block / 5 warn（validation_cross_source、valuation_unavailable、stale_publication、board_drift、dsr_skill）；发布 **Gen111** `3d0892f54a0f422a8072aa64face434f`（formula 12.6，nav/metric 2026-12-16，正式 stable 11 / enhanced 2；tracker entered 1 / held 4 / returned 8 / exited 0，superseded Gen110） |
| 14:35:34 | 生成绑定 Gen111 的日报 | `manual-2026-12-17T14:35:33+08:00#r10`（`formal_publication`，Gen111，screen `693f33`，context `e01bddc6…`；指标 8,478/8,000/7,381/6,960/421；到期证据构成 7,795/0/0/144） |
| 14:38–14:47 | UI/API 修复迭代（`f3c3bd4`、`619076b`、`db2d670`）；最终镜像 `sha256:3ffd7c79…`（GIT_SHA `db2d670`）部署 | 修复分层 UTF-8 控件/详情展示、funnel 与列表一致、15 列 CSV、分层缓存、`coverage/status` 跟随 rescreen；api/scheduler healthy；healthz 1.8.0/100 表；`/api/v1/coverage/status` qualified、evidence `d6ed5478…`、due_strict 97.4619%、full 90.2238% |
| 14:52 | 生产验收 capture（最终部署） | `audit/ui/stage633/deployed/`：**20/20** checks、8 张 1440×900/390×844 截图、0 pageerror；包含真实 Sharpe/1月/费率排序、三维筛选 68→50 行、分页、CSV 116 行 15 列、010803 风险/阈值证据、日报 Gen111 与证据构成、390 移动端 |
| 15:0x | 最终镜像内全量测试 | `docker run --rm ... python -m unittest discover -s tests -t .` → **2,198 tests OK（skipped=13，285.966s）** |
| 15:0x | 本地定向回归 | `tests.test_stage626 tests.test_stage633 tests.test_release_version` → 28 tests OK；本地全量测试结果见 `source_test_results.json` |
| 15:0x | CI（部署提交 `db2d670`） | run `49995392402` success：backend / browser / frontend-static-verified 均 success；image/image-verify 默认手动 skipped；artifact `browser-artifacts` 651,245 字节，digest `sha256:88c0658f…` |
| 15:0x | 生产只读核对 | `/api/v1/publications/current` Gen111；`/api/v1/report/daily` r10；`/api/v1/healthz` 1.8.0；`/api/v1/rankings/layers` 两榜 counts/funnel 一致；2026-12-16 NAV 7,902 行 NULL=0；2026Q3 report evidence 18/18 complete；scheduler heartbeat slots 07:30/22:50、next_run 2026-12-17T22:50:00，last_outcome controlled_skip（07:30，`due_strict_obligation_below_97`，修复前覆盖不足） |
| 15:0x | 文档/交付提交、tag 与 Release | 部署提交 `db2d670`；文档提交见 `production_facts_stage633.json` 的 `final_main_commit`；tag `v1.8.0` peeled `db2d670`；Release `v1.8.0`（prerelease）；交付物 `audit/deliverables/stage633/` |

## 用户可见变化（已上线且可感知）

- 榜单分层研究候选：修复 UTF-8 筛选控件后可按「近1年收益/回撤/成本/规模/经理任职/申购状态」多维筛选；真实排序（Sharpe、近1月、费率）不再回退到近1年字段；分页与 15 列 CSV 导出可用（含申购状态、1年成本%、夏普、规模、经理任职天）。
- 基金详情：阈值改为「通过 x/y」与「未通过项」中文说明；010803 等仍显示持仓风险证据/定期报告证据。
- 日报：显示 Gen111 与新的到期证据构成「已验证 7,795 · 历史兼容 0 · 未证 0 · 缺行 144」。

## 已修复但仅后台/数据可见

- 净值交叉校验目标日过滤、状态快照整日替换、成本快照列与真实申购费、`coverage/status` 跟随 rescreen、Q1/Q2 持仓按 raw 修复、分红事件表、lsjz 日期证据升级、调度器槽位/重试/心跳、签名 fail-closed。

## 未在验收中执行 / 未完成

- **未用 `publish --force`**；Gen111 由 `rescreen` + `publish` 正常门禁产出（`publish` 被阻断后只修复数据/代码再重跑，未绕过）；历史 Gen109/110 与 screen_decision 保留不可变。
- **连续 3 个应披露交易日自然调度验收未完成**：今日 07:30 调度为修复前覆盖不足的 controlled_skip；14:35 为手工受控重筛日报；需在 22:50 与后续自然交易日验证。
- 未对稳健 104 只/增强 13 只持仓待核放宽阈值；未把 RESEARCH_ONLY 消融结果写入正式规则；未伪造完整组合/发行人/评级/久期/历史逐日限购。
- 14:13 的探索性 `dividends` run `722ec3`（旧代码异常中断）仍为 running，等待下一次 daily 的 `ops_health.reap` 回收；未手工删改历史。
- 更早季度持仓巡检、Q1/Q2 `raw_missing=10` 版本归档、10GB `backup --verify` 超时与多契约清理仍未完成。
