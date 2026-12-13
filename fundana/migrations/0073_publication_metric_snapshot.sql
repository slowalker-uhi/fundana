-- 0073：发布时的指标值快照（Stage 6.18 §5.3）
--
-- fund_metric 的主键是 (fcode, period_days, formula_contract)，没有 as_of：
-- 任何一次事后重算都原地改写同一 end_date 的数值，于是"发布当时的分数"
-- 和"现在读到的指标"必然错配。这张表把入榜基金在发布瞬间看到的指标值冻结下来，
-- 读端据此区分「已发布快照」与「发布后修订」，不再静默把新数配旧分。
--
-- 历史发布用 fund_metric_invalid 的真实归档按
--   computed_at <= 发布时刻 < invalid_at
-- 还原，不补造、不重算。
CREATE TABLE IF NOT EXISTS publication_metric_snapshot (
  run_id            TEXT    NOT NULL,
  fcode             TEXT    NOT NULL,
  period_days       INTEGER NOT NULL,
  formula_contract  TEXT    NOT NULL,
  end_date          TEXT,
  values_json       TEXT    NOT NULL,
  snapshot_at       TEXT    NOT NULL,
  PRIMARY KEY (run_id, fcode, period_days, formula_contract)
);
CREATE INDEX IF NOT EXISTS idx_pms_fcode_period
  ON publication_metric_snapshot (fcode, period_days);
CREATE INDEX IF NOT EXISTS idx_pms_run ON publication_metric_snapshot (run_id);
