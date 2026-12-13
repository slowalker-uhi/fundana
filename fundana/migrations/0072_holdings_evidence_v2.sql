-- 0072: F-110/D-120 持仓证据 v2 —— 披露深度、版本、债券身份
--
-- 0068 只记录了 scope/n_holdings/sum_pct 三个数字，缺三样东西：
--   1) 深度分档（full/top10/top5/partial_deep/unknown）与 items_count/coverage_pct，
--      旧 scope 取值（complete/top5_partial/unknown_scope）无法表达 top10 与
--      "行数够多但合计对不上债券占净比"这两种真实情况；
--   2) 版本语义：available_at（该版何时可用）、content_hash（披露内容指纹）、
--      version（同一报告期内的第几版）、source（数据来源）。没有这三个字段，
--      "同一报告期被重灌成 5 行"这类事故无法在读取时被发现，只能靠事后人工比对；
--   3) 债券身份台账：bond_class=other 且名称无关键词时，旧 bond_kind 直接兜底成
--      信用债 —— 把未知当已知。本表显式登记已知身份，未登记即 unknown。
--
-- 迁移只加列/建表/回填，不删除任何历史行；旧行统一标 legacy=1 且 version=1，
-- 让读取侧能区分"0068 时期写入的旧口径"和"v2 写入的带版本口径"。
-- 迁移器（fundana/db.py migrate）按文件名顺序、单文件一个事务执行，失败整体回滚。

-- ── 1. 当前版本表：补深度/版本/指纹字段 ─────────────────────────────
ALTER TABLE fund_holding_disclosure ADD COLUMN scope_class TEXT;
ALTER TABLE fund_holding_disclosure ADD COLUMN depth_class TEXT;
ALTER TABLE fund_holding_disclosure ADD COLUMN items_count INTEGER;
ALTER TABLE fund_holding_disclosure ADD COLUMN coverage_pct REAL;
ALTER TABLE fund_holding_disclosure ADD COLUMN available_at TEXT;
ALTER TABLE fund_holding_disclosure ADD COLUMN content_hash TEXT;
ALTER TABLE fund_holding_disclosure ADD COLUMN version INTEGER;
ALTER TABLE fund_holding_disclosure ADD COLUMN source TEXT;
ALTER TABLE fund_holding_disclosure ADD COLUMN legacy INTEGER NOT NULL DEFAULT 0;

-- ── 2. 版本表：同上（version 为期内版本号，id 只保证全局唯一） ─────────
ALTER TABLE fund_holding_disclosure_version ADD COLUMN scope_class TEXT;
ALTER TABLE fund_holding_disclosure_version ADD COLUMN depth_class TEXT;
ALTER TABLE fund_holding_disclosure_version ADD COLUMN items_count INTEGER;
ALTER TABLE fund_holding_disclosure_version ADD COLUMN coverage_pct REAL;
ALTER TABLE fund_holding_disclosure_version ADD COLUMN available_at TEXT;
ALTER TABLE fund_holding_disclosure_version ADD COLUMN content_hash TEXT;
ALTER TABLE fund_holding_disclosure_version ADD COLUMN version INTEGER;
ALTER TABLE fund_holding_disclosure_version ADD COLUMN source TEXT;

-- ── 3. 旧行回填：scope 归一 + 标 legacy + 期内版本号 ─────────────────
UPDATE fund_holding_disclosure
   SET scope_class = CASE scope
                        WHEN 'complete' THEN 'full'
                        WHEN 'top5_partial' THEN 'top5'
                        WHEN 'suspect_sum' THEN 'suspect_sum'
                        ELSE 'unknown' END,
       depth_class = CASE
                        WHEN COALESCE(items_count, n_holdings) IS NULL THEN 'unknown'
                        WHEN COALESCE(items_count, n_holdings) <= 5 THEN 'top5'
                        WHEN COALESCE(items_count, n_holdings) <= 10 THEN 'top10'
                        ELSE 'partial_deep' END,
       items_count = COALESCE(items_count, n_holdings),
       coverage_pct = CASE
                        WHEN coverage_pct IS NOT NULL THEN coverage_pct
                        WHEN bond_alloc_pct > 0 AND sum_pct IS NOT NULL
                          THEN ROUND(sum_pct * 100.0 / bond_alloc_pct, 4)
                        ELSE NULL END,
       available_at = COALESCE(available_at, observed_at, determined_at),
       version = COALESCE(version, 1),
       source = COALESCE(source, 'legacy_0068'),
       legacy = 1
 WHERE legacy = 0;

UPDATE fund_holding_disclosure_version
   SET scope_class = CASE scope
                        WHEN 'complete' THEN 'full'
                        WHEN 'top5_partial' THEN 'top5'
                        WHEN 'suspect_sum' THEN 'suspect_sum'
                        ELSE 'unknown' END,
       items_count = COALESCE(items_count, n_holdings),
       available_at = COALESCE(available_at, observed_at, recorded_at),
       source = COALESCE(source, 'legacy_0068')
 WHERE scope_class IS NULL;

UPDATE fund_holding_disclosure_version
   SET version = (
        SELECT t.rn FROM (
          SELECT id, ROW_NUMBER() OVER (
                   PARTITION BY fcode, report_period ORDER BY id) AS rn
            FROM fund_holding_disclosure_version) t
         WHERE t.id = fund_holding_disclosure_version.id)
 WHERE version IS NULL;

-- ── 4. 债券身份台账 ────────────────────────────────────────────────
-- identity_state: resolved（已核验）/ unknown（明确未闭环，禁止猜）。
-- 未登记且名称无关键词锚的债券一律按 unknown 处理，不再默认信用债。
CREATE TABLE IF NOT EXISTS fund_holding_bond_identity (
  bond_code        TEXT NOT NULL,
  bond_name        TEXT NOT NULL,
  issuer           TEXT,
  issuer_type      TEXT,              -- policy_bank / government / corporate / ...
  bond_type        TEXT,              -- rate / credit / convertible / other
  rating           TEXT,
  identity_state   TEXT NOT NULL,     -- resolved / unknown
  candidate_issuer TEXT,              -- 候选发行人（未核验，禁止当结论用）
  candidate_basis  TEXT,              -- 候选依据（代码前缀/发行公告等）
  source           TEXT,              -- 身份来源（公告/募集说明书/审计推断）
  evidence         TEXT,              -- 证据摘要
  first_seen_at    TEXT,
  updated_at       TEXT,
  PRIMARY KEY(bond_code, bond_name)
);

CREATE INDEX IF NOT EXISTS ix_hh_identity_code
  ON fund_holding_bond_identity(bond_code, identity_state);
CREATE INDEX IF NOT EXISTS ix_hh_identity_state
  ON fund_holding_bond_identity(identity_state);

-- ── 5. 4 只未闭环债券的显式 unknown 记录（2026Q3 生产事实） ──────────
-- 只登记"身份未闭环"这一事实与候选发行人，不写 bond_type：宁缺勿猜。
INSERT OR IGNORE INTO fund_holding_bond_identity
  (bond_code, bond_name, issuer, issuer_type, bond_type, rating, identity_state,
   candidate_issuer, candidate_basis, source, evidence, first_seen_at, updated_at)
VALUES
  ('180310', '18进出10', NULL, NULL, NULL, NULL, 'unknown',
   '中国进出口银行', '代码前缀 18 + 名称含"进出"，与政金债命名一致，未核验发行公告',
   'audit_2026_12_stage618',
   '472007 2026Q3 第 5 大持仓 6.99%，bond_class=other，名称无类别关键词；发行人待公告核验',
   '2026-12-13T00:00:00+08:00', '2026-12-13T00:00:00+08:00'),
  ('260308', '26进出08', NULL, NULL, NULL, NULL, 'unknown',
   '中国进出口银行', '代码前缀 26 + 名称含"进出"，与政金债命名一致，未核验发行公告',
   'audit_2026_12_stage618',
   '007429/007430 2026Q3 持仓 9.04%，bond_class=other；发行人待公告核验',
   '2026-12-13T00:00:00+08:00', '2026-12-13T00:00:00+08:00'),
  ('230310.IB', '23进出10', NULL, NULL, NULL, NULL, 'unknown',
   '中国进出口银行', '代码后缀 .IB 为银行间代码 + 名称含"进出"，未核验发行公告',
   'audit_2026_12_stage618',
   '003039 2026Q3 持仓 4.72%，bond_class=other；发行人待公告核验',
   '2026-12-13T00:00:00+08:00', '2026-12-13T00:00:00+08:00'),
  ('019789', '25特国06', NULL, NULL, NULL, NULL, 'unknown',
   '中国政府（特别国债）', '名称含"特国"，上交所代码段 019xxx 为国债，未核验发行公告',
   'audit_2026_12_stage618',
   '009309/009310 2026Q3 持仓 7.11%，bond_class=other；特别国债待公告核验',
   '2026-12-13T00:00:00+08:00', '2026-12-13T00:00:00+08:00');
