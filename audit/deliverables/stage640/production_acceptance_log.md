# Stage 6.40 生产验收日志

- 验收时间：2026-12-22 20:00–20:10 +08:00（部署后）
- 版本：`1.8.8`；镜像 `fundana:1.8.8` `sha256:221974c7896e623f5b327ba7c370dd57d99e5b5745d483a3f5466fb847ecb16a`
- 部署提交：`f74e6e1`；tag `v1.8.8` peeled `f74e6e1`；Release <https://github.com/slowalker-uhi/fundana/releases/tag/v1.8.8>
- 当前发布：**Gen120** `9cc7f33780c94fe8b3d6c6d234928125`，run `20261222T200052-screen-3eedde`，context `6383ec7ea2a24c40bc4a9563b19b0a5d`，nav/metric 2026-12-21

## 1. 准备与恢复点

- 保护性备份：`backups/20261222T185004-pre-1.8.8/20261222T185005-pre-1.8.8`；valid / PROTECTED / includes_raw；13,103,531,075 字节；elapsed 2703.6s；recovery_point `04bf943dde1c32b284cbcaae18345965`；备份时 Gen118 `135b8bb6…` 未变。
- 初次用 business_date=2026-12-22 的受控上下文出现 `coverage_denominator_mismatch / coverage_snapshot_inconsistent`（池成员 8,794 vs policy target 8,770）；未发布，改用与当前发布一致的 business_date=2026-12-21 重建上下文；失败的两次 run 标为 failed（保留记录，不伪装成功）。
- 部署：`docker compose up -d --no-build api scheduler` 替换为 1.8.8；api/scheduler healthy；无新迁移（schema 0083/100 表）。

## 2. 受控重筛与发布

- 新上下文：run `20261222T193814-daily-e01b90` → 2,157 代表 / 711 入选；后因累计收益单位修正用新 run `20261222T200038-daily-19cdfc` → screen `20261222T200052-screen-3eedde` 重筛，计数仍 2,157 / 711。
- 发布 Gen120：`python -m fundana publish --run-id 20261222T200052-screen-3eedde`；输出 `generation=120`，counts `{bond_stable:711, 其他 7 榜:0}`；覆盖/日期/验证/恢复点门禁允许；无 `--force`。
- 记录：Gen119 `00c05ec3783f4aee985c0695a2603b71` 因隐藏 `total_return_3y_pct` 单位错误被 Gen120 向前替代；Gen118 及更早 publication/screen_decision/日报不改写。
- 发布门禁：0 block；warnings 为既有 `validation_cross_source / valuation_unavailable / stale_publication / board_drift / dsr_skill`；旧规则性检查（company_cap、board_ratio、batch_not_frozen、dynamic_boundary、enhanced_empty、long_board_5y）在表现名单上标 `not_applicable`，没有拿旧规则伪造通过。

## 3. API 与数据库验收

- `/api/v1/healthz`：`status=ok`、`code_version=1.8.8`、`tables=100`。
- `/api/v1/publications/current`：Gen120、publication_id、run_id、screen_contract=`screen-bond-v13-performance-2026.12.22`、nav/metric 2026-12-21、counts stable 711/其余 0。
- `/api/v1/performance/ranking`：strategy `performance_v1`；counts universe 8748 / eligible_representatives 2157 / selected 711 / categories 8；8 类中位/回撤上限；首个 000047 三年年化 12.5417%、回撤 9.2454%、三年累计 42.5068%。
- `/api/v1/performance/fund?code=002807`：selected=true，rank 378，纯债同类 119/827，三年年化 3.2659%，回撤 1.0161%，规则检查三项均 pass。
- `python -m fundana verify --db`：`files.ok=true`、`checked=739`、`db.ok=true`、problems=[]、generation=120。

## 4. 浏览器验收（真实生产数据）

脚本 `audit/2026-12-api-audit/stage640/capture_stage640.cjs`，输出 `audit/ui/stage640/deployed/`；**18/18 checks**，5 张截图，0 pageerror：

1. 1.8.8 / 100 表；Gen120 契约与 711 计数；
2. API 单一名单 711 行；规则元数据、冻结上限、每行数值与分类计数一致；
3. 1440 首页：标题「债券基金表现榜」、摘要 711、页内无候选层/待核文案；截图 `performance-ranking-1440.png`；
4. 搜索首个代码命中；类型筛选可转债 59 行并与类型标签一致；截图 `performance-filter-1440.png`；
5. 回撤排序前 8 行单调递增；详情弹层显示规则核对/同类中位/回撤上限；截图 `performance-detail-1440.png`；
6. 选 2 只进入对比页；CSV 导出 712 行（表头 + 711）与 API 顺序一致；
7. 基金深链 `#/fund/000047?run_id=...` 正常加载且无不存在的基金；截图 `fund-detail-1440.png`，徽章为「债券基金表现榜」；
8. 390 页面：无横向溢出（scrollWidth≤innerWidth）、首行候选在首屏（top<844）、截图 `performance-ranking-390.png`。

## 5. 回归与 CI

- 本地全量：`Ran 2284 tests in 300.424s` / `OK (skipped=13)`。
- 最终镜像全量：`Ran 2257 tests in 315.291s` / `OK (skipped=13)`。
- `tests/test_stage640.py`：6 项通过（规则、回撤上限/负收益、固定代表份额、身份/场内/定开/截止日/可比性排除、机构份额、小类不排名、累计收益单位）。
- CI 部署提交 f74e6e1：run `51053756085` success；artifact `browser-artifacts` 655,431 字节 `sha256:edd09b89158434c9b9919d07ac1fc2924c0c14558d455f9890ade56abf23c909`。
- 旧 fixture 兼容：CI browser job 成功（旧历史 publication 仍渲染旧视图）。

## 6. 未完成 / 限制

- P1-B 样本外/前瞻、成熟 cohort、IC 95% CI 下界、DSR 未完成；本版不宣称预测能力。
- 12 个旧增强待核家族、严格 PIT 逐字段、压力复投扩展、2027 官方日历、自然调度 3/3、Windows `backup.restore` 冒号文件名、Q1/Q2 raw_missing=10 仍在下一阶段。
- 本次为同一公开净值日的受控重筛与发布，不是新交易日自然调度；下一自然交易日仍按覆盖门禁自动推进。
