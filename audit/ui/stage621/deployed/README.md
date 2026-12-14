# Stage 6.20 生产 UI 取证（fundana:1.0.33 容器，a1-a8 + a2b/a6b）

截图由 `_tools/capture621_deployed.mjs`（headless Chrome + CDP）直接抓取生产容器 `http://127.0.0.1:8091/`（同源 `web/` + 只读 GET API，1.0.33）生成；不写库、不改容器。

断言原始数据见 `capture621_facts.json`（UTF-8，键英文、值可中文）。

## 文件与断言

| 截图 | 视口 | 路由 | 断言 | 结果 |
|---|---|---|---|---|
| `a1_rankings_1280x720.png` | 1280×720 | `#/rankings` | 顶栏只显示 3 个入口 + 「研究与系统」按钮；面板 hidden（可见链接数=3） | PASS |
| `a2_rankings_1440x900.png` | 1440×900 | `#/rankings` | 可见链接=3；表头 10 个数据列（含新增 scale 家族规模）；首屏 14 行 | PASS |
| `a2b_column_menu_1440x900.png` | 1440×900 | `#/rankings (列组菜单展开)` | 列组下拉 4 项，首项文案「核心 10 列」；headless 截不到原生 select 弹层，临时把 #col-group 设 size=6 渲染成 listbox | PASS |
| `a3_navmore_open_1440x900.png` | 1440×900 | `#/rankings (面板展开)` | 展开后可见链接=15（3+12），研究 6 + 系统 6 全部 rect 非零；aria-expanded=true | PASS |
| `a4_navmore_closed_1440x900.png` | 1440×900 | `#/rankings (Esc 后)` | Esc 后面板 hidden+inert、12 项 rect=0、Tab 4 次进不去、programmatic focus 无效 | PASS |
| `a5_fund_472007_1440x900.png` | 1440×900 | `#/fund/472007` | 首屏 h1 = 汇添富利率债 + 472007；kicker 含类型与公司；hero 高度在 facts | PASS |
| `a6_compare_default_tr_1440x900.png` | 1440×900 | `#/compare?codes=472007,013492` | 默认口径=复投累计（含分红再投）：legend +10.24% / +7.65%，aria/图注/页脚均写明口径 | PASS |
| `a6b_compare_basis_unit_1440x900.png` | 1440×900 | `#/compare?codes=472007,013492 (切价格路径)` | 切到价格路径：legend +2.33% / +7.05%，aria 写明不含分红 | PASS |
| `a7_mobile_rankings_390x844.png` | 390×844 | `#/rankings (390 宽，面板展开)` | 390×844：scrollWidth==390，按钮可见可点，展开后 12 项全部可见 | PASS |
| `a8_watchlist_1440x900.png` | 1440×900 | `#/watchlist` | 我的自选页只读渲染，h1=我的自选，顶栏仍是 3 个入口 | PASS |

## 对比口径（a6 / a6b 的数字来源）

- 曲线序列：`GET /api/v1/funds/<code>/nav/rows`（nav_date / unit_nav / acc_nav / growth_pct）。
- 复投累计：逐日 growth_pct 链式复利，缺失日按 1 + Δacc/unit_prev 补齐 → 与 metrics[1095].total_return_pct 同源。
- 472007：复投 +10.24% / 累计净值 +8.82% / 价格路径 +2.33%；013492：+7.65% / +7.05% / +7.05%（无分红）。
- 旧页只画价格路径却与 365 天年化并列，是三套口径混用；现在默认复投累计，三行并列且互不相减。

## CSV 校验（a9，不在截图里）

- CSV 内容只写 %TEMP%，不进仓库；用标准库 csv 解析，结果见 facts 的 assertions.a9_csv。
- 断言：HTTP 200、表头无重复、百分比列带 (%)、每行列数一致、行数等于屏幕行数。

## 未做

- 自选工作台（分组、批量操作、拖拽排序）属于后续阶段；本阶段只保证只读渲染与导航一致。
- 列组菜单是原生 select，headless 无法截取系统弹层，用 listbox 形态截图说明选项；真实浏览器交互不变。
