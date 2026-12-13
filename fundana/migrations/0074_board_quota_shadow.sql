-- 0074：展示配额影子结果（D-118 / Stage 6.18 §9，CONDITIONAL_APPROVED）
--
-- 问题：正式榜的展示名额与"小榜至少占 25%"共用一个容量约束
-- （engine._formal_board_counts：total<=FORMAL_TARGET_MAX 且 min(stable,enhanced)/total>=0.25）。
-- 结果是稳健榜的价格由增强榜的数量决定：gen102 增强榜只有 12 只合格，稳健榜就被压到 36 只，
-- 另有 34 只合格候选（formal_target_trim）仅仅因为配额比例被挡在榜外。
-- 这不是"基金变差"，而是"展示配额"与"质量判定"被绑在了一起。
--
-- 本表只存影子算术结果，服务于"解耦之前先证明解耦会带来什么"：
--   selected         正式榜实际规模（照抄 screen_pick，一个字节都不改）
--   shadow_selected  若该榜有独立展示上限时的规模
--   blocked_reason   insufficient_qualified（合格候选不足，影子就短）/
--                    shadow_failed（影子自身算错或写库出错，仅记录不阻断发布）
--   detail_json      逐只 held_back 的 code 与原因（cap / family_dedupe /
--                    company_cap / quality_gate / style_cap）与完整对照
--
-- 三条纪律写进结构里：
--   1) 只读影子，正式入榜成员、排序、rank、score 全都不由本表驱动；
--   2) 影子只允许在"已通过全部质量/风险/持仓门"的候选里扩到 cap，
--      cap 是上限不是目标数，候选不足时宁可短，绝不补造；
--   3) 写这张表失败不影响发布——engine 侧 try/except 兜住，失败写 shadow_failed。
--
-- 只 CREATE，不 UPDATE 任何既有表；迁移器单文件一个事务，失败整体回滚。

CREATE TABLE IF NOT EXISTS board_quota_shadow (
  run_id          TEXT    NOT NULL,          -- screen_run.run_id（同一 run 可重算覆盖）
  board           TEXT    NOT NULL,          -- thresholds 的榜名，如 bond_stable
  cap             INTEGER NOT NULL,          -- 该榜展示上限（board_catalog.DISPLAY_CAPS）
  selected        INTEGER NOT NULL,          -- 正式榜规模（screen_pick 计数）
  shadow_selected INTEGER NOT NULL,          -- 影子规模
  blocked_reason  TEXT,                      -- NULL / insufficient_qualified / shadow_failed
  detail_json     TEXT,                      -- 完整对照与逐只 held_back 归因
  created_at      TEXT    NOT NULL,          -- 写入时刻（Asia/Shanghai ISO8601）
  PRIMARY KEY (run_id, board)
);

-- 读取模式：按 run 取全榜对照（验收/审计），按榜看跨 run 的规模走势。
CREATE INDEX IF NOT EXISTS idx_bqs_run_board ON board_quota_shadow (run_id, board);
CREATE INDEX IF NOT EXISTS idx_bqs_board_created ON board_quota_shadow (board, created_at);
