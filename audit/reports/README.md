# 审计与研究报告（唯一目录）

本目录是 fund 项目所有审计、评估、验收、研究**报告**的唯一存放位置。2026-12-14 起不再有 `current/` 与 `archive/` 两层：**只有这一个文件夹**，每轮原地更新，旧轮次报告不在本地留副本（需要追溯时从 git 历史取）。

## 固定 5 份文件

| 文件 | 内容 | 谁在用 |
| --- | --- | --- |
| `audit_report.md` | 本轮审计主报告：结论、缺陷清单、证据、判定、教训 | 对外交付 |
| `source_test_results.json` | 与主报告同源的结构化结果（按 `stageNN` 分段的顶层键） | 复核、脚本 |
| `findings_closure_matrix.md` | 缺陷关闭矩阵：编号、三态（代码实现/隔离验证/生产生效）、残留风险 | 追踪 F-xx |
| `next_phase_plan.md` | 未完成项、候选版本、待决策项（D-xxx）、下一阶段工作包 | 排期 |
| `production_acceptance_log.md` | 生产验收台账：每个自然窗口、覆盖率、发布、备份、心跳 | 日常运营 |

## 更新规则

1. 新一轮开始**不复制、不新建目录**，直接改这 5 份；历史版本由 git 保存。
2. 新阶段内容：`audit_report.md` 加一节，`source_test_results.json` 加一个 `stageNN` 键，矩阵加一张表，计划重写，台账追加上一条。
3. 只有出现「与这 5 份并列的独立交付物」时（例如独立回滚手册），才允许在本目录增加第 6 个固定文件名，并在上表登记。
4. 本目录已不受 `.gitignore` 影响（`.gitignore` 的 `reports/` 限定为仓库根目录），提交无需 `git add -f`。

## 历史处理（2026-12-14）

- 删除本地 `audit/reports/archive/`：round1(3)、round2(6)、round3(6)、round4(5)、stage5(9)、stage6(4) 共 33 份历史报告，以及 `archive/releases/` 的 Release 说明副本。
- 删除 `audit/reports/current/` 这一层，5 份文件上移到 `audit/reports/`。
- 删除只影响本地工作区：内容都在 git 历史里（`git log -- audit/reports/archive`），Release 说明正文仍在 GitHub Releases 页面。
- 报告正文里指向旧 archive 的引用已改为「历史报告，见 git 历史」，不保留失效路径。

## 证据与脚本不在这里

原始响应、数据库副本、回放/探针脚本、UI 截图仍是**数据**，按阶段存放在 `audit/2026-12-api-audit/` 与 `audit/ui/`，不搬动、不重复。检索顺序：先看本目录 5 份报告，需要原始证据时按报告里的路径跳转。
