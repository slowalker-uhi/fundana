-- 0075：费率适用性 + 实体-份额关系（Stage 6.18 F-121~F-124 / D-121）
--
-- 现状问题：
-- 1) fund_fee_meta 把费率压成 redemption_1y_pct / redemption_3y_pct 两个快照点，
--    fund_profile.max_sub_fee_pct / max_red_fee_pct 取阶梯最大值。真实合同是
--    (fee_kind, 份额类别, 持有期/金额档位, 生效时点) 四元组，同一只基金 A/C 份额的
--    管理费、销售服务费不同，同一份额 7 天与 30 天赎回费不同。
-- 2) fund_share_class.family_id 由名称拼接，已出现三类缺陷：
--    「…债券A/B」只剥了 B（family 变成 "…债券A/"）、「(后端)」另立一族、
--    法定全名「…证券投资基金」里的"18个月"被抠成数字份额字母。
--
-- 本迁移只建两张**候选表**（CREATE 语义，不迁移、不回填、不动既有表）：
-- - fund_fee_term    : 一条可定位的费率条款（天数/金额区间 + 份额 + 置信度）
-- - fund_share_family: 名称/公司推断出的族键与份额，带 confidence 与 evidence
--
-- 写入方尚未接入发布链路：D-121 的结论是"研究可进、正式筛选需先补证据"，
-- 因此这里不建触发器、不写默认值、不建物化视图。
-- 幂等：全部 IF NOT EXISTS，可重复执行。

CREATE TABLE IF NOT EXISTS fund_fee_term (
  fcode           TEXT    NOT NULL,
  fee_kind        TEXT    NOT NULL CHECK (fee_kind IN
                    ('purchase','redeem','manage','custody','service','sales')),
  -- 天数区间：生产 fund_fee_tier.days_lo/days_hi 是闭区间，band_hi_closed 保留原始开闭
  band_low_days   REAL,
  band_high_days  REAL,
  band_hi_closed  INTEGER NOT NULL DEFAULT 1 CHECK (band_hi_closed IN (0,1)),
  -- 申购金额档（元），hi 按生产口径为开区间
  amount_low_cny  REAL,
  amount_high_cny REAL,
  rate_pct        REAL    CHECK (rate_pct IS NULL OR rate_pct >= 0),
  fixed_cny       REAL    CHECK (fixed_cny IS NULL OR fixed_cny >= 0),
  discount_pct    REAL,
  share_class     TEXT,
  stage           TEXT,   -- purchase 下区分 purchase/subscription
  tier_no         INTEGER,
  source          TEXT,
  available_at    TEXT,   -- 抓取/观察时间，不等于合同生效时间
  effective_from  TEXT,
  effective_to    TEXT,
  confidence      TEXT    NOT NULL DEFAULT 'unknown'
                    CHECK (confidence IN ('confirmed','derived','inferred','unknown')),
  raw_json        TEXT,
  PRIMARY KEY (fcode, fee_kind, band_low_days, band_high_days,
               share_class, stage, tier_no, available_at)
);

CREATE INDEX IF NOT EXISTS idx_fund_fee_term_kind
  ON fund_fee_term (fee_kind, fcode);
CREATE INDEX IF NOT EXISTS idx_fund_fee_term_class
  ON fund_fee_term (fcode, share_class, fee_kind);
-- 同一 (fcode, kind, 区间, 份额, 阶段, 档号, 观察时刻) 视为同一条款；
-- 用表达式索引吸收 NULL（NULL 在普通 UNIQUE 里互不相等，会导致重复行堆积）。
CREATE UNIQUE INDEX IF NOT EXISTS uq_fund_fee_term_identity
  ON fund_fee_term (
    fcode, fee_kind,
    COALESCE(band_low_days, -1), COALESCE(band_high_days, -1),
    COALESCE(share_class, ''), COALESCE(stage, ''),
    COALESCE(tier_no, -1), COALESCE(available_at, '')
  );

CREATE TABLE IF NOT EXISTS fund_share_family (
  fcode          TEXT    NOT NULL PRIMARY KEY,
  family_key     TEXT    NOT NULL,
  share_class    TEXT,
  confidence     TEXT    NOT NULL DEFAULT 'unknown'
                   CHECK (confidence IN ('confirmed','derived','inferred','unknown')),
  evidence_json  TEXT,
  created_at     TEXT    NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%f+08:00','now'))
);

CREATE INDEX IF NOT EXISTS idx_fund_share_family_key
  ON fund_share_family (family_key);
CREATE INDEX IF NOT EXISTS idx_fund_share_family_class
  ON fund_share_family (family_key, share_class);
