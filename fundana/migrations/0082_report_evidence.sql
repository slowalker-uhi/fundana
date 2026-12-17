-- 0082（Stage 6.32）：基金定期报告结构化证据。
-- 仅保存从公开定期报告正文解析出的可核对数字；原始响应仍以 raw_sha256 指向 raw_object。
CREATE TABLE IF NOT EXISTS fund_report_evidence (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  fcode TEXT NOT NULL,
  report_period TEXT NOT NULL,
  announcement_id TEXT NOT NULL,
  title TEXT,
  publish_date TEXT,
  source TEXT NOT NULL DEFAULT 'em_fund_announcement',
  raw_sha256 TEXT,
  page_count INTEGER,
  complete INTEGER NOT NULL DEFAULT 0,
  bond_total_pct REAL,
  government_pct REAL,
  financial_pct REAL,
  policy_financial_pct REAL,
  corporate_pct REAL,
  short_term_pct REAL,
  medium_term_pct REAL,
  convertible_pct REAL,
  convertible_disclosed INTEGER NOT NULL DEFAULT 0,
  interbank_cd_pct REAL,
  other_pct REAL,
  non_rate_upper_pct REAL,
  parsed_at TEXT NOT NULL,
  parser_version TEXT,
  detail_json TEXT,
  UNIQUE(fcode, report_period, announcement_id)
);
CREATE INDEX IF NOT EXISTS idx_fund_report_evidence_period
  ON fund_report_evidence(fcode, report_period, publish_date DESC);

-- 无法从原始响应核实的持仓期：不参与正式资格，原因可追溯。
CREATE TABLE IF NOT EXISTS fund_holding_quarantine (
  fcode TEXT NOT NULL,
  report_period TEXT NOT NULL,
  reason TEXT NOT NULL,
  raw_sha256 TEXT,
  detected_at TEXT NOT NULL,
  detail_json TEXT,
  PRIMARY KEY(fcode, report_period)
);
