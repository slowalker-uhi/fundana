# Stage 6.37 生产验收日志

时间：Asia/Shanghai；基线 `fundana:1.8.4`（`f3053c5`，Gen114）→ `fundana:1.8.5`（`ab7fa28`，Gen115）。本轮无新迁移。

| 时间 | 事件 | 证据 |
|---|---|---|
| 16:37–17:19 | 生产写入前新建卷外 PROTECTED 备份 `20261220T163758-pre-1.8.5`（`--include-raw --label pre-1.8.5`） | manifest valid=true/protected=true/includes_raw=true，12,440,091,785 字节，elapsed 2,491.1s，Gen114、reports 13,289、quick_check=ok；已登记 `recovery_point` |
| 16:40–16:46 | 本地全量回归（提交前代码） | `python -m unittest discover -s tests -t .` → **2,256 tests OK（skipped=13，324.166s）** |
| 16:46–16:47 | 构建候选镜像 `fundana:1.8.5`（GIT_SHA `ab7fa28`）并跑最终镜像全量 | image `sha256:10bef62b…`；**2,229 tests OK（skipped=13，274.475s）** |
| 16:53–16:58 | 首次/第二次生产部署，修复榜单证据按钮上下文与窄屏筛选溢出 | `capture_stage637.cjs` Gen114 曾 11/17→14/17→**17/17**；`node --check web/app.js` |
| 17:20–17:43 | 尝试容器内 `backup.restore` | 首次以非 root 写命名卷 `Permission denied`；改主机 `backup.restore` 后 DB/raw/state 成功（DB copy 68.3s），但 Windows 解 reports 因 `+08:00` 冒号文件名失败（92/13,289）；记入 OPEN |
| 17:45–18:00 | 隔离恢复启动 | 主机恢复 DB/raw/state + Linux 卷解包 reports 13,289 文件；`fundana-restore637` 挂载至 `/app/var`、`/app/reports`，端口 8092，health 1.8.5/100 表；`/publications/current` Gen114，稳健 9/待核 95/超限 2，增强 2/待核 16，`/review/holdings` 111，日报 r3；启动通过后清理临时容器与卷 |
| 17:58–18:04 | 生产 `report-evidence` 补证 | 首次 PowerShell 未引用 `--codes` 导致前导零丢失，6 只 `not_found`；加引号重跑后 014712 由缓存正文修复 `complete=1`；EM 公告正文端点 `RemoteDisconnected`，其余用公开 PDF 原文 + `db.put_raw` 哈希落库（run `20261220T180404-report-evidence-28cb68`） |
| 18:04–18:06 | 受控重筛（同业务日/同批次/新 context，不 `--force`） | run `20261220T180439-rescreen-25305a`，screen `20261220T180447-screen-00a2a5`，context `2b40f9a63e4a86db3aa675fba09299f9`，batch `daily-2026-12-18-v12.1`；universe 8,748；仅 4 只 L8H→L9（009219、003039、003040、020060）；稳健 12/增强 2 |
| 18:06 | 正常门禁发布 Gen115 | `publish --run-id 20261220T180447-screen-00a2a5` → Gen115 `f5583af497eb42e4b492be3292b1a4bb`；八榜 12/2/3/1/1/88/9/30；`verify --db` 170 文件 `ok=true` |
| 18:06 | 生成 Gen115 日报 | `manual-2026-12-20T18:06:46+08:00#r4`，`formal_publication`，Gen115；r3 保留 |
| 18:06–18:07 | 最终生产验收 | `capture_stage637.cjs` → **17/17 checks**、5 张 1440/390 截图、0 pageerror；截图/事实见 `audit/ui/stage637/deployed/` |
| 18:07 | CI/发布核对 | 部署提交 `ab7fa28` CI `50604510822` success；artifact 667,623 字节 `sha256:817ebac1…`；tag `v1.8.5` peeled `ab7fa28`；Release 已创建 |

## 用户可见变化（已上线且可感知）

- 稳健榜/增强榜显示「本榜漏斗」，候选分层、折叠原因与公司占位可直接核对；增强榜变化中心不再显示稳健榜的合格未展示。
- 榜单行「证据」打开筛选时冻结门槛与持仓证据；待核行显示约束已知/上界/限值，并可按缺项原因筛选。
- 稳健正式榜从 9 增至 12：新增广发集富纯债 A（003039）、鹏扬淳旭债券 A（020060）、大成彭博农发行债券 1–3 年指数 A（009219）；增强仍为 2 只。

## 已修复但仅后台/数据可见

- 持仓待核 API/CLI 默认冻结口径，历史 L2/L3 前缀不再混入；`source=current` 显式重算。
- `board_trim_json` 保存全部正式双榜折叠明细 `items`；`/rankings/changes` 支持 board 过滤。
- 定期报告解析容忍中文断行、支持地方政府债并纳入非利率上界扣减；缺失政策性金融债不再 complete。
- 新备份登记与隔离恢复启动；证据卡门槛/持仓字段随 decision API 下发。

## 未在验收中执行 / 未完成

- 未使用 `--force` 绕过门禁；未修改历史 publication/screen_decision/r3。
- 2027 官方交易日历未登记；自然调度 0/3（下窗 2026-12-21 07:30）；压力事件复投、严格 PIT、独立供应商可比、策略 IC/DSR、更早季度与 Q1/Q2 raw_missing 10 待完成。
- Windows 主机 `backup.restore` 解 reports 冒号文件名失败；Linux 卷解包启动通过，跨平台恢复脚本待修。
- EM 公告正文端点出口 `RemoteDisconnected`；本次补证采用公开 PDF 原文哈希，后续恢复正文采集。
- 稳健 91 / 增强 16 只持仓待核仍保留，不降低证据门禁。
