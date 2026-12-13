-- F-131（Stage 6.19 / RATIO-01）：比率公式的中间量从未落库。
--
-- 症状：risk.py::compute 一直返回 freq / mar_per / mar_annual / downside_dev_dec，
-- 但 engine.py 的 INSERT 列清单里没有这四列，数据库也没有对应列。于是
--   * 事后无法从库里复现 sortino 的分母（下行偏差）用的是哪种频率与 MAR 换算；
--   * 只能读代码"猜"当年口径，公式契约变更后旧行无法自证；
--   * 前端也无法判断"分母是否接近报价精度"，只能从等于 cap 反推截断（D-124 禁止）。
--
-- 处理：只加列，不改任何已存数值，也不回填历史行（旧行保持 NULL，不伪造当时口径）。
--   freq             年化用的观测频率（obs/年）
--   mar_per          每期目标收益（(1+mar)^(1/freq)-1）
--   mar_annual       年化 MAR
--   downside_dev_dec 年化下行偏差（sortino 分母）
ALTER TABLE fund_metric ADD COLUMN freq REAL;
ALTER TABLE fund_metric ADD COLUMN mar_per REAL;
ALTER TABLE fund_metric ADD COLUMN mar_annual REAL;
ALTER TABLE fund_metric ADD COLUMN downside_dev_dec REAL;
