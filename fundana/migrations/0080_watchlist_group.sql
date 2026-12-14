-- D-154（Stage 6.21）：自选工作台需要分组与备注编辑时间。
-- 只加列，不改语义：group_name 为空表示「未分组」，updated_at 记录最后一次备注/分组修改。
ALTER TABLE fund_watchlist ADD COLUMN group_name TEXT;
ALTER TABLE fund_watchlist ADD COLUMN updated_at TEXT;
