-- D-147（Stage 6.21）：筛选与发布改用原始（未截断）比率做分位与阈值判定，
-- 但日快照 fund_metric_daily 一直没有 raw_* 列，PIT 读取层只能拿截断值。
-- 加列而不改语义：历史行为 NULL，表示"当时没有记录原始值"，不得回填成当前值。
ALTER TABLE fund_metric_daily ADD COLUMN raw_sharpe REAL;
ALTER TABLE fund_metric_daily ADD COLUMN raw_sortino REAL;
ALTER TABLE fund_metric_daily ADD COLUMN raw_calmar REAL;
ALTER TABLE fund_metric_daily ADD COLUMN sharpe_cap_hit INTEGER;
ALTER TABLE fund_metric_daily ADD COLUMN sortino_cap_hit INTEGER;
ALTER TABLE fund_metric_daily ADD COLUMN calmar_cap_hit INTEGER;
