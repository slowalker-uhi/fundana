# Stage 6.19 UI 证据包

生成时间：2026-12-13T19:29:19.061Z
被测实例：http://127.0.0.1:8091/

## 实例信息

| 项 | 值 |
| --- | --- |
| 版本 | 1.0.31 |
| 镜像 | fundana:1.0.31 sha256:fd280401edf91e5c241afaee35930f281e24959c0ebf53f3676431804acbc49e |
| GIT_SHA（采集机工作树） | cff435fd3f7c1ec765558bcc03c1d76e79890187 |
| 表数量 | 94 |
| publication | 414f6da355584fa7be935d61eb20e5ff |
| generation | 102 |
| 覆盖率 | 95.7559% |
| 指标日 / 净值日 | 2026-12-11 / 2026-12-11 |
| 公式契约 | fundana-risk-2026.12.1 |
| 前端 | STATIC_ASSET_VERIFIED（无打包器：web/app.js + web/styles.css 直接下发） |

## 用户旅程（10 条）

| ID | 旅程 | 路由 | 截图 |
| --- | --- | --- | --- |
| j01 | 默认入口落到榜单 | (空 hash → #/rankings) | j01_default_entry.png |
| j02 | 核心 9 列＋操作列，不含 Sortino/Calmar | #/rankings?board=bond_stable | j02_rankings_core_9cols.png |
| j03 | 列组=全部字段时原始值与截断标记可见 | #/rankings?board=bond_stable&cols=all | j03_rankings_allcols.png |
| j04 | 低频视图收进「研究与系统」 | #/rankings | j04_nav_research_group.png |
| j05 | 详情页 hero 紧凑 | #/fund/472007 | j05_fund_detail_compact.png |
| j06 | 对比页图表优先 | #/compare | j06_compare_chart_first.png |
| j07 | 旧深链全部可达 | #/quality | j07_legacy_quality.png |
| j08 | CSV 与屏幕同口径 | #/rankings?board=bond_stable | j08_rankings_csv_cols.png |
| j09 | 移动端只防回归 | #/rankings?board=bond_stable | j09_mobile_rankings_390.png |
| j10 | 移动详情不溢出 | #/fund/472007 | j10_mobile_detail_390.png |

## 路由清单

视图 0 个（含详情路由），一级导航 None 个，分组 None 个，分组内条目 None 个。
默认路由：rankings。

## 功能入口矩阵

10 个功能入口，未绑定证据的：无。

## 文件

- screenshot_index.json：每张图的字节数、sha256、路由、视口
- user_journeys.json：10 条旅程的断言与实测值
- route_inventory.json：旧视图 → 新导航的映射与保留证明
- feature_entry_matrix.json：功能入口 → 旅程证据

截图缺失：无。
