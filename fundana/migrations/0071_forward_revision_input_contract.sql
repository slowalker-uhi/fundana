-- 0071：前瞻修订台账的口径/配置/输入指纹与修订链（F-109 / D-119）
--
-- 0065 建台账时只留了「结论变了」这件事本身：prev/new 载荷 + inputs_version + reason。
-- 生产 20,670 条修订里，能回答"按哪版口径、哪套配置、哪批输入算出来的"的一条都没有
-- —— inputs_version 是 publication_id，只说明用了哪天的净值，说明不了公式与配置。
-- 本迁移把这三样补进台账，并给修订链一个显式指针。
--
-- 同时明确一条纪律：**不回填**。forward_observation.input_hash 在 0069 之后仍是
-- 218,064 行全 NULL（历史计算没有指纹可写）。NULL 的含义是 unknown，不是"无输入"；
-- 用当前输入批量 UPDATE 一遍会把 2026-11 的旧结论伪造成"按今天的输入算的"。
-- 因此本迁移只有 ALTER / CREATE INDEX，没有一条 UPDATE。
--
-- 兼容性：SQLite 没有 ADD COLUMN IF NOT EXISTS，列是否存在的判断落在代码侧
-- （forward.record_revision 用 PRAGMA table_info 按列实况拼 INSERT）。

ALTER TABLE forward_observation_revision ADD COLUMN formula_contract TEXT;
ALTER TABLE forward_observation_revision ADD COLUMN config_hash TEXT;
ALTER TABLE forward_observation_revision ADD COLUMN input_hash TEXT;
ALTER TABLE forward_observation_revision ADD COLUMN prev_input_hash TEXT;
ALTER TABLE forward_observation_revision ADD COLUMN "trigger" TEXT;
ALTER TABLE forward_observation_revision ADD COLUMN supersedes_revision_id TEXT;

-- 按输入指纹回溯：同一 observation 什么时候换了输入、换过几次。
CREATE INDEX IF NOT EXISTS idx_fwd_rev_input_hash
    ON forward_observation_revision(observation_id, input_hash);
