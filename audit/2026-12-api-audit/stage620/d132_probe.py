# D-132 前置核查：publication_metric_snapshot 是否保存「发布当时的历史指标证据」
# 只读连接；比对全部在 SQL 内聚合，不逐行 python。结果 JSON 打到 stdout。
import json, sqlite3

DB = "file:/app/var/db/fundana.db?mode=ro"
RUN = "20261212T225733-screen-d8fcf4"
FIELDS = ("annual_dec", "vol_dec", "mdd_dec", "sharpe", "sortino", "calmar_dec",
          "raw_sharpe", "raw_sortino", "raw_calmar")
CORE = FIELDS[:6]
# fund_metric_daily 只落核心列（0042 迁移没有 raw_*/cap_hit）
DAILY_HAS = set(CORE)
OUT = {}

conn = sqlite3.connect(DB, uri=True)
conn.row_factory = sqlite3.Row
q = lambda sql, a=(): conn.execute(sql, a).fetchall()
one = lambda sql, a=(): conn.execute(sql, a).fetchone()
d = lambda row: None if row is None else dict(row)

# ---------- 0. 基本事实 ----------
OUT["meta"] = {
    "run_id": RUN,
    "publication": d(one("SELECT publication_id, generation, created_at, status,"
                         " formula_contract, metric_as_of, nav_as_of FROM publication"
                         " WHERE run_id=? ORDER BY generation DESC LIMIT 1", (RUN,))),
    "run": d(one("SELECT universe_count, base_pass_count, formal_count, locked_count,"
                 " published_count, profile, screen_contract, metric_as_of, business_date"
                 " FROM screen_run WHERE run_id=?", (RUN,))),
    "snapshot_table": d(one("SELECT COUNT(*) rows, COUNT(DISTINCT fcode) codes,"
                            " COUNT(DISTINCT run_id) runs, MIN(end_date) e0, MAX(end_date) e1,"
                            " MIN(snapshot_at) s0, MAX(snapshot_at) s1"
                            " FROM publication_metric_snapshot")),
    "provenance_breakdown": [d(r) for r in q(
        "SELECT run_id, provenance, formula_contract, COUNT(*) n, COUNT(DISTINCT fcode) codes,"
        " MIN(snapshot_at) s0, MAX(snapshot_at) s1 FROM publication_metric_snapshot"
        " GROUP BY 1,2,3 ORDER BY n DESC")],
    "period_rows": [d(r) for r in q(
        "SELECT period_days, COUNT(*) n, COUNT(DISTINCT fcode) codes FROM"
        " publication_metric_snapshot WHERE run_id=? GROUP BY 1 ORDER BY 1", (RUN,))],
}

# ---------- 1. 221 只是谁 ----------
OUT["scope"] = {
    "screen_pick": d(one("SELECT COUNT(*) n, COUNT(DISTINCT fcode) codes,"
                         " COUNT(DISTINCT board) boards FROM screen_pick WHERE run_id=?", (RUN,))),
    "screen_pick_by_board": [d(r) for r in q(
        "SELECT board, COUNT(*) n, COUNT(DISTINCT fcode) codes FROM screen_pick"
        " WHERE run_id=? GROUP BY 1 ORDER BY n DESC", (RUN,))],
    "snap_codes_not_in_pick": d(one(
        "SELECT COUNT(*) n FROM (SELECT DISTINCT fcode FROM publication_metric_snapshot"
        " WHERE run_id=? EXCEPT SELECT fcode FROM screen_pick WHERE run_id=?)", (RUN, RUN))),
    "pick_codes_not_in_snap": d(one(
        "SELECT COUNT(*) n FROM (SELECT DISTINCT fcode FROM screen_pick WHERE run_id=?"
        " EXCEPT SELECT fcode FROM publication_metric_snapshot WHERE run_id=?)", (RUN, RUN))),
    "counts": d(one("SELECT (SELECT COUNT(DISTINCT fcode) FROM screen_pick WHERE run_id=?) picks,"
                    " (SELECT COUNT(DISTINCT fcode) FROM fund_metric) metric_codes,"
                    " (SELECT COUNT(DISTINCT fcode) FROM fund_metric_daily"
                    "   WHERE as_of='2026-12-11') daily_codes", (RUN,))),
}

# ---------- 2. 三方比对（SQL 批量） ----------
sel = ",\n".join(
    ["json_extract(s.values_json,'$.%s') v_%s" % (f, f) for f in FIELDS]
    + ["m.%s m_%s" % (f, f) for f in FIELDS]
    + [("d.%s d_%s" % (f, f)) if f in DAILY_HAS else ("NULL d_%s" % f) for f in FIELDS])
JOIN = ("""
WITH j AS (
  SELECT s.fcode, s.period_days pd, s.end_date, s.values_json,
         m.fcode IS NOT NULL AS has_m, m.computed_at AS m_computed, m.end_date AS m_end,
         m.return_basis AS m_basis, m.basis_quality AS m_bq, m.nav_sig AS m_sig,
         d.fcode IS NOT NULL AS has_d, d.end_date AS d_end,
         """ + sel + """
    FROM publication_metric_snapshot s
    LEFT JOIN fund_metric m ON m.fcode=s.fcode AND m.period_days=s.period_days
         AND m.formula_contract=s.formula_contract
    LEFT JOIN fund_metric_daily d ON d.fcode=s.fcode AND d.period_days=s.period_days
         AND d.formula_contract=s.formula_contract AND d.as_of=s.end_date
   WHERE s.run_id=?
)""")

TPL = """
SELECT '@F@' AS field, COUNT(*) AS n,
       SUM(v_@F@ IS NULL) AS snap_null,
       SUM(@X@@F@ IS NULL) AS live_null,
       SUM(v_@F@ IS NOT NULL AND @X@@F@ IS NOT NULL
           AND abs(v_@F@-@X@@F@) <= 1e-9) AS eq,
       SUM(v_@F@ IS NOT NULL AND @X@@F@ IS NOT NULL
           AND abs(v_@F@-@X@@F@) > 1e-9) AS ne,
       SUM(v_@F@ IS NOT NULL AND @X@@F@ IS NOT NULL
           AND abs(v_@F@-@X@@F@) > 1e-9 AND abs(v_@F@-@X@@F@) < 1e-6) AS b_lt1e6,
       SUM(v_@F@ IS NOT NULL AND @X@@F@ IS NOT NULL
           AND abs(v_@F@-@X@@F@) >= 1e-6 AND abs(v_@F@-@X@@F@) < 1e-3) AS b_1e6_1e3,
       SUM(v_@F@ IS NOT NULL AND @X@@F@ IS NOT NULL
           AND abs(v_@F@-@X@@F@) >= 1e-3 AND abs(v_@F@-@X@@F@) < 0.01) AS b_1e3_1e2,
       SUM(v_@F@ IS NOT NULL AND @X@@F@ IS NOT NULL
           AND abs(v_@F@-@X@@F@) >= 0.01) AS b_ge1e2,
       MAX(abs(v_@F@-@X@@F@)) AS max_abs_diff,
       AVG(abs(v_@F@-@X@@F@)) AS avg_abs_diff
  FROM j"""

def compare(side):
    x = "m_" if side == "fund_metric" else "d_"
    out = []
    for f in FIELDS:
        sql = JOIN + TPL.replace("@F@", f).replace("@X@", x)
        row = d(one(sql, (RUN,)))
        out.append(row)
    return out

OUT["vs_fund_metric"] = compare("fund_metric")
OUT["vs_fund_metric_daily"] = compare("fund_metric_daily")

cond_m = " AND ".join("(v_%s IS m_%s OR abs(v_%s-m_%s)<=1e-9)" % (f, f, f, f) for f in CORE)
cond_d = " AND ".join("(v_%s IS d_%s OR abs(v_%s-d_%s)<=1e-9)" % (f, f, f, f) for f in CORE)
OUT["row_level"] = d(one(JOIN + """
SELECT COUNT(*) rows,
       SUM(CASE WHEN """ + cond_m + """ THEN 1 ELSE 0 END) AS rows_all6_eq_metric,
       SUM(CASE WHEN has_m=0 THEN 1 ELSE 0 END) AS rows_no_metric,
       SUM(CASE WHEN has_d=1 THEN 1 ELSE 0 END) AS rows_with_daily,
       SUM(CASE WHEN has_d=1 AND """ + cond_d + """ THEN 1 ELSE 0 END) AS rows_all6_eq_daily
  FROM j""", (RUN,)))

# 差异行按周期分布（与 fund_metric 比较，任一核心字段不等即算差异行）
anydiff = " OR ".join("(v_%s IS NOT m_%s AND abs(v_%s-m_%s)>1e-9)" % (f, f, f, f) for f in CORE)
OUT["diff_rows_by_period"] = [d(r) for r in q(JOIN + """
SELECT pd AS period_days, COUNT(*) rows,
       SUM(CASE WHEN """ + anydiff + """ THEN 1 ELSE 0 END) AS diff_rows
  FROM j GROUP BY 1 ORDER BY 1""", (RUN,))]

OUT["diff_rows_by_field"] = [d(r) for r in q(JOIN + """
SELECT 'annual_dec' field, SUM(v_annual_dec IS NOT m_annual_dec
         AND abs(v_annual_dec-m_annual_dec)>1e-9) n FROM j
UNION ALL SELECT 'vol_dec', SUM(v_vol_dec IS NOT m_vol_dec
         AND abs(v_vol_dec-m_vol_dec)>1e-9) FROM j
UNION ALL SELECT 'mdd_dec', SUM(v_mdd_dec IS NOT m_mdd_dec
         AND abs(v_mdd_dec-m_mdd_dec)>1e-9) FROM j
UNION ALL SELECT 'sharpe', SUM(v_sharpe IS NOT m_sharpe
         AND abs(v_sharpe-m_sharpe)>1e-9) FROM j
UNION ALL SELECT 'sortino', SUM(v_sortino IS NOT m_sortino
         AND abs(v_sortino-m_sortino)>1e-9) FROM j
UNION ALL SELECT 'calmar_dec', SUM(v_calmar_dec IS NOT m_calmar_dec
         AND abs(v_calmar_dec-m_calmar_dec)>1e-9) FROM j""", (RUN,))]

OUT["diff_top20"] = [d(r) for r in q(JOIN + """
SELECT fcode, pd AS period_days, v_annual_dec, m_annual_dec,
       v_sharpe, m_sharpe, v_calmar_dec, m_calmar_dec, m_computed
  FROM j WHERE """ + anydiff + """
 ORDER BY max(abs(coalesce(v_sharpe,0)-coalesce(m_sharpe,0)),
              abs(coalesce(v_annual_dec,0)-coalesce(m_annual_dec,0))) DESC
 LIMIT 20""", (RUN,))]

# ---------- 3. 写入路径证据：computed_at 闸门 + 归档链 ----------
OUT["computed_at_gate"] = d(one("""
WITH j AS (
  SELECT s.fcode, s.period_days, s.end_date, s.snapshot_at,
         m.computed_at AS m_computed,
         (SELECT p.created_at FROM publication p WHERE p.run_id=s.run_id
          ORDER BY p.generation DESC LIMIT 1) AS published_at
    FROM publication_metric_snapshot s
    LEFT JOIN fund_metric m ON m.fcode=s.fcode AND m.period_days=s.period_days
         AND m.formula_contract=s.formula_contract
   WHERE s.run_id=?)
SELECT COUNT(*) rows,
       SUM(m_computed IS NULL) AS no_metric_row,
       SUM(m_computed <= published_at) AS metric_computed_before_publish,
       SUM(m_computed > published_at) AS metric_recomputed_after_publish,
       SUM(snapshot_at = m_computed) AS snap_at_eq_computed_at,
       MIN(published_at) AS published_at
  FROM j""", (RUN,)))

# 快照行能否在 fund_metric_invalid 里按 computed_at=snapshot_at 找到同一行（归档链可证）
OUT["archive_chain"] = d(one("""
WITH s AS (SELECT * FROM publication_metric_snapshot WHERE run_id=?),
a AS (
  SELECT i.fcode, i.period_days, i.formula_contract, i.computed_at, i.invalid_at,
         i.invalid_reason, i.annual_dec, i.sharpe, i.sortino, i.calmar_dec, i.mdd_dec,
         i.vol_dec
    FROM fund_metric_invalid i
    JOIN s ON s.fcode=i.fcode AND s.period_days=i.period_days
     AND s.formula_contract=i.formula_contract AND i.computed_at=s.snapshot_at)
SELECT COUNT(*) matched_rows,
       SUM(a.invalid_at > (SELECT created_at FROM publication WHERE run_id=?
                           ORDER BY generation DESC LIMIT 1)) AS invalidated_after_publish,
       SUM(abs(coalesce(a.annual_dec,0)-coalesce(json_extract(s.values_json,'$.annual_dec'),0))<=1e-9
           AND abs(coalesce(a.sharpe,0)-coalesce(json_extract(s.values_json,'$.sharpe'),0))<=1e-9
           AND abs(coalesce(a.calmar_dec,0)-coalesce(json_extract(s.values_json,'$.calmar_dec'),0))<=1e-9)
           AS archive_values_equal_json
  FROM a JOIN publication_metric_snapshot s
    ON s.fcode=a.fcode AND s.period_days=a.period_days
   AND s.snapshot_at=a.computed_at AND s.run_id=?""", (RUN, RUN, RUN)))

OUT["invalid_reasons"] = [d(r) for r in q("""
WITH s AS (SELECT * FROM publication_metric_snapshot WHERE run_id=?)
SELECT i.invalid_reason, COUNT(*) n, COUNT(DISTINCT i.fcode) codes
  FROM fund_metric_invalid i
  JOIN s ON s.fcode=i.fcode AND s.period_days=i.period_days
   AND s.formula_contract=i.formula_contract AND i.computed_at=s.snapshot_at
 GROUP BY 1 ORDER BY n DESC""", (RUN,))]

OUT["invalid_at_dist"] = [d(r) for r in q("""
WITH s AS (SELECT * FROM publication_metric_snapshot WHERE run_id=?)
SELECT substr(i.invalid_at,1,13) hour, COUNT(*) n FROM fund_metric_invalid i
  JOIN s ON s.fcode=i.fcode AND s.period_days=i.period_days
   AND s.formula_contract=i.formula_contract AND i.computed_at=s.snapshot_at
 GROUP BY 1 ORDER BY n DESC LIMIT 10""", (RUN,))]

OUT["metric_computed_dist"] = [d(r) for r in q("""
SELECT substr(computed_at,1,13) hour, COUNT(*) n FROM fund_metric
 WHERE fcode IN (SELECT fcode FROM publication_metric_snapshot WHERE run_id=?)
 GROUP BY 1 ORDER BY n DESC LIMIT 10""", (RUN,))]

# ---------- 4. 快照自身一致性 ----------
OUT["self_consistency"] = d(one("""
SELECT COUNT(*) rows,
       SUM(json_extract(values_json,'$.end_date') = end_date) AS json_end_eq_col,
       SUM(values_json LIKE '%_computed_at%') AS has_internal_computed_at,
       SUM(values_json LIKE '%_source%') AS has_internal_source,
       SUM(json_extract(values_json,'$.sharpe_cap_hit') IS NOT NULL) AS has_cap_hit,
       SUM(json_extract(values_json,'$.raw_sharpe') IS NOT NULL) AS has_raw_sharpe
  FROM publication_metric_snapshot WHERE run_id=?""", (RUN,)))

OUT["sample"] = [d(r) for r in q(
    "SELECT fcode, period_days, end_date, provenance, snapshot_at, values_json"
    " FROM publication_metric_snapshot WHERE run_id=? ORDER BY fcode, period_days LIMIT 2", (RUN,))]


# ---------- 5. 差异成因：basis_reset 与窗口 ----------
OUT["null_by_period"] = [d(r) for r in q("""
SELECT period_days, COUNT(*) rows,
       SUM(json_extract(values_json,'$.annual_dec') IS NULL) annual_null,
       SUM(json_extract(values_json,'$.sharpe') IS NULL) sharpe_null,
       SUM(json_extract(values_json,'$.sortino') IS NULL) sortino_null
  FROM publication_metric_snapshot WHERE run_id=? GROUP BY 1 ORDER BY 1""", (RUN,))]

anydiff = " OR ".join("(v_%s IS NOT m_%s AND abs(v_%s-m_%s)>1e-9)" % (f, f, f, f) for f in CORE)
# fund_metric_invalid 不归档 return_basis/basis_quality（_archive_copy_columns 取交集），
# 所以快照里也没有口径字段 —— 这是 D-132 的证据缺口，单独量化。
OUT["basis_evidence"] = d(one("""
SELECT COUNT(*) rows,
       SUM(values_json LIKE '%return_basis%') AS json_has_return_basis,
       SUM(values_json LIKE '%basis_quality%') AS json_has_basis_quality
  FROM publication_metric_snapshot WHERE run_id=?""", (RUN,)))
OUT["diff_rows_current_basis"] = [d(r) for r in q(JOIN + """
SELECT m_basis AS current_basis, m_bq AS current_quality, COUNT(*) rows
  FROM j WHERE """ + anydiff + """
 GROUP BY 1,2 ORDER BY rows DESC""", (RUN,))]

OUT["metric_end_date_dist"] = [d(r) for r in q(JOIN + """
SELECT m_end, COUNT(*) rows FROM j GROUP BY 1 ORDER BY rows DESC""", (RUN,))]


# ---------- 6. 差异是否来自输入修订（nav_sig） ----------
OUT["basis_all_rows"] = [d(r) for r in q(JOIN + """
SELECT m_basis, m_bq, COUNT(*) rows FROM j GROUP BY 1,2 ORDER BY rows DESC""", (RUN,))]

OUT["sig_vs_diff"] = [d(r) for r in q(JOIN + """
SELECT CASE WHEN a.nav_sig = m_sig THEN 'nav_sig_same' ELSE 'nav_sig_changed' END AS sig,
       CASE WHEN """ + " OR ".join("(v_%s IS NOT m_%s AND abs(v_%s-m_%s)>1e-9)" % (f, f, f, f) for f in CORE) + """
            THEN 'values_differ' ELSE 'values_same' END AS vals,
       COUNT(*) rows
  FROM j JOIN fund_metric_invalid a
    ON a.fcode=j.fcode AND a.period_days=j.pd
   AND a.computed_at=(SELECT s2.snapshot_at FROM publication_metric_snapshot s2
                      WHERE s2.run_id=? AND s2.fcode=j.fcode AND s2.period_days=j.pd)
 GROUP BY 1,2 ORDER BY rows DESC""", (RUN, RUN))]

print(json.dumps(OUT, ensure_ascii=False, default=str))