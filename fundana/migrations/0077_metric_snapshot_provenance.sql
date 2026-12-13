-- 0077：指标快照的来源标记（Stage 6.19 / D-129 CONDITIONAL）
--
-- 0073 的快照表只有 snapshot_at，没有说明这一行是"发布当刻真实冻结"还是
-- "事后按归档回填"。两者在审计上不等价：回填行只能证明"发布当时可见的归档值"，
-- 不能声称当时确实写过快照。这里加一列 provenance：
--   live     —— 发布事务内 write_snapshot 写的（真实冻结）
--   backfill —— reconstruct 从 fund_metric / fund_metric_invalid 按
--               computed_at <= published_at 还原的（有条件回填）
-- 幂等：IF NOT EXISTS 语义用 PRAGMA 无法表达，故用 DEFAULT 'live' 回填历史行；
-- 历史行在 0073 期间全部来自 live 或早期 reconstruct，统一标 live 会高估，
-- 因此历史行标 'unknown'，只有新写入才带明确来源。
ALTER TABLE publication_metric_snapshot ADD COLUMN provenance TEXT;
UPDATE publication_metric_snapshot SET provenance = 'unknown' WHERE provenance IS NULL;
