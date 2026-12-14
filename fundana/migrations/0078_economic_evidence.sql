-- 0078：经济收益证据、步骤级留痕与快照不可变（Stage 6.21 / D-146 · D-148 · D-152 · D-153）
--
-- 三件事同批落地，因为它们是同一条链：指标怎么算（证据）→ 怎么记（步骤留痕）
-- → 发布时怎么冻结（快照不覆盖）。
--
-- 1) fund_metric 加经济证据列。旧实现（≤1.0.32）只有 dropped_obs 与
--    split_unproven 两个计数，无法回答"这段收益是被确认真实行情、被事件结算，
--    还是被隔离"。
--      return_evidence     confirmed / unconfirmed
--      unconfirmed_steps   该窗口内"经济收益无法确认"的观测步数
--    历史行的证据状态不可回溯，一律留 NULL（不伪填 confirmed）。
ALTER TABLE fund_metric ADD COLUMN return_evidence TEXT;
ALTER TABLE fund_metric ADD COLUMN unconfirmed_steps INTEGER;
--
-- calc_sha = 实现指纹（metrics 包内实际执行源码的规范化 sha）+ 有效配置（契约 id、
-- caps、无风险利率、MAR、交易日数、年化基数）+ 经济输入（净值签名、口径、事件数）。
-- 目的不是"看起来严谨"，而是让"同 nav_sig、不同结果"这种漂移可以定位到
-- 实现变更 / 配置变更 / 输入变更三者之一（F-146 的 72 行差异就是缺这一层）。
ALTER TABLE fund_metric ADD COLUMN calc_sha TEXT;

-- 2) nav_step_evidence：逐观测步骤的异常证据。只存"带拆分签名 / 被隔离"的步，
--    正常日不入库，否则 8,742 只 × 250 交易日会把库撑爆。
--    主键含 period_days：同一跳变会出现在 1y/3y 等窗口里，各自独立判定。
CREATE TABLE IF NOT EXISTS nav_step_evidence (
    fcode            TEXT    NOT NULL,
    period_days      INTEGER NOT NULL,
    formula_contract TEXT    NOT NULL,
    prev_date        TEXT    NOT NULL,
    nav_date         TEXT    NOT NULL,
    step_class       TEXT    NOT NULL,
    decision         TEXT    NOT NULL,
    reason           TEXT,
    ratio            REAL,
    level_pct        REAL,
    growth_pct       REAL,
    gap_days         INTEGER,
    as_of            TEXT,
    computed_at      TEXT    NOT NULL,
    PRIMARY KEY (fcode, period_days, formula_contract, prev_date, nav_date, step_class)
);
CREATE INDEX IF NOT EXISTS ix_nav_step_evidence_class
    ON nav_step_evidence(step_class, computed_at);
CREATE INDEX IF NOT EXISTS ix_nav_step_evidence_fund
    ON nav_step_evidence(fcode, nav_date);

-- 3) publication_metric_snapshot 不可变（D-152）。旧实现按
--    (run_id, fcode, period_days, formula_contract) ON CONFLICT DO UPDATE，
--    同一 run 重复写会静默覆盖已冻结的值 —— 发布后"快照"就跟 live 指标走，
--    等于没有冻结。这里加写时元数据，实际写入改为"只插入、冲突即留痕"：
--      written_at          本条快照的首次写入时间（不可重写）
--      source_computed_at  源 fund_metric 行的 computed_at
--      source_row_id       源行标识（fcode|period_days|formula_contract|computed_at）
--      content_sha         规范化后 values_json 的 sha256（同内容幂等，异内容可发现）
--      calc_sha            计算实现 + 有效配置 + 经济输入的指纹（D-146）
ALTER TABLE publication_metric_snapshot ADD COLUMN written_at TEXT;
ALTER TABLE publication_metric_snapshot ADD COLUMN source_computed_at TEXT;
ALTER TABLE publication_metric_snapshot ADD COLUMN source_row_id TEXT;
ALTER TABLE publication_metric_snapshot ADD COLUMN content_sha TEXT;
ALTER TABLE publication_metric_snapshot ADD COLUMN calc_sha TEXT;
UPDATE publication_metric_snapshot SET written_at = snapshot_at WHERE written_at IS NULL;

-- 4) publication_metric_assessment：当同一定义出现不同内容时，不覆盖 live，
--    而是追加一条独立评估记录，说明"哪个 run 在哪一刻给出了不同值、差异在哪里"。
CREATE TABLE IF NOT EXISTS publication_metric_assessment (
    assessment_id   INTEGER PRIMARY KEY AUTOINCREMENT,
    run_id          TEXT NOT NULL,
    fcode           TEXT NOT NULL,
    period_days     INTEGER NOT NULL,
    formula_contract TEXT NOT NULL,
    kind            TEXT NOT NULL,          -- content_mismatch / provenance_backfill
    live_content_sha TEXT,
    new_content_sha  TEXT,
    live_written_at  TEXT,
    detail_json      TEXT,
    created_at       TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS ix_pub_metric_assessment_run
    ON publication_metric_assessment(run_id, fcode);

-- 5) fund_metric_daily 同步证据列：日快照是筛选链的读入口，如果它不携带
--    return_evidence，不可确认的窗口在日频侧就变成"只是缺值"，看不出原因。
ALTER TABLE fund_metric_daily ADD COLUMN return_evidence TEXT;
ALTER TABLE fund_metric_daily ADD COLUMN unconfirmed_steps INTEGER;
