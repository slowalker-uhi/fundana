# Stage 6.27 交付索引（唯一当前交付）

| 文件 | 字节 | sha256 |
| --- | ---: | --- |
| `audit_report.md` | 7719 | `bff35e9664eb557629d41bab099018ac53034cfba7b55af3122c6698d3c04ecc` |
| `source_test_results.json` | 3929 | `7673ce7d5abcc17bc588cf1f16cbdc954ac1d0620781f5779314b4900b0feeda` |
| `production_acceptance_log.md` | 3868 | `3c223be4587884929ac4de8a07c9ca7a962b7462ab0e9c7ce1aaeff71db652e4` |
| `findings_closure_matrix.md` | 3329 | `224bbffdf5c6703f057ea16ad4f8e29f1881cc390920d9152d2c11bd2c09119d` |
| `next_phase_plan.md` | 3002 | `2b7de28c73ceb6ee28e9b2edd1bb314c539f391316b2ce224a838b8dd1b93716` |
| `ui_screenshots_stage627_deployed.zip` | 1354722 | `63120acc6072031158d3f914a37e579551264a2852792cca9d387869ea774fc7` |
| `code_review_stage627.zip` | 357200 | `2b22f77aa19a363f06adc18f2e500d1ce402974fe6a15e5ffebbd93c245d7e3c` |

## 本轮结论

- **1.2.0 已部署**（`fundana:1.2.0`，image `sha256:b519fd0b…`，GIT_SHA `912ecb1`，CI `49766783316` 五 job 成功，api/scheduler healthy，schema 0081/98 表）。
- **收益精度修复**：`fundana-risk-2026.12.3` 普通日按单位净值环比、事件优先、Δacc 推断分配标 partial、结构比例防护；472007 3.2000%→**3.0559%**、013492 2.2036%→**1.9733%**、008875→**3.4839%**、004401→**−13.4201%**，与独立参考一致；指标/对比/回撤/tail/forward 同路径。全量 8,924 只重算，365 天 confirmed 7,378。
- **缺口与真实发布**：发现逻辑不再先 LIMIT 500；生产发现目标日 903 只、超 500 的 403 只全部入队。定向采集 20 只 ETF（20/20、14,676 行），strict **7752/7991=97.0091%**、full **7852/8746=89.7782%**；经真实跨源校验、上下文绑定和全门禁提交 **Gen104**（稳健 3、增强 1，八榜去重 148），报告 `#r5 formal_publication`；无 force、无降门槛、Gen103 保留。
- **分类/身份/对比**：472007 修正为利率债，active 利率债误分信用债 39→0；同类分位同截止日+raw 比率（472007 n=316、Calmar 21.594）；formal 只认稳健/增强，其他榜位进 published_boards；无效基金不再拖累对比窗口；长假不误报缺口，只保留真实 11-17 缺口。
- **UI**：移动端卡片 CSS 修复；生产 12 图、14 checks 全 pass、0 pageerror，390/360 无溢出。
- **验证/恢复**：本地全量 2186 OK skipped=13；CI 五 job 成功；`verify --db --fast` 176 文件 problems=[]；备份 valid=true 10.26GB 含 raw、PROTECTED 并登记恢复点。
- **PENDING**：17:38 自动 daily 被 snapshot_guard 正确阻断（供应商标签前移）；本轮为受控恢复发布，**自然 3/3、policy 5 日仍 PENDING**。11-17 全市场历史断层、公告级分红事件证据、策略 IC/DSR 与成熟前瞻队列仍未完成，见 `next_phase_plan.md`。

## 截图包

`ui_screenshots_stage627_deployed.zip`：12 张生产截图（overview/rankings/compare 1y+3m/detail 472007+008875/watchlist/report，390/360 移动端）、`checks.json`（14 项）、`facts.json`、`screenshot_index.json` 与采集脚本。

## 源码包

`code_review_stage627.zip`：基线 `2690672`→部署 `912ecb1` 的 diff/stat/name-status、21 个部署源码文件 bytes/sha256、manifest、review_notes；不含生产数据库/凭据/raw。
