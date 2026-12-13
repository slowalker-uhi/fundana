"""生产快照导出（只读）：供本地模块在真实数据上复算。

只读连接 uri=True & mode=ro，不写库；输出 JSON 到 stdout，由宿主侧落盘/压缩。
"""
import json
import sqlite3

db = sqlite3.connect("file:/app/var/db/fundana.db?mode=ro", uri=True)
db.row_factory = sqlite3.Row


def rows(sql, params=()):
    return [dict(r) for r in db.execute(sql, params)]


out = {}
out["fund"] = rows(
    "SELECT fcode, name, company_name, estab_date, identity_status FROM fund")
out["share"] = rows(
    "SELECT fcode, family_id, class_letter, is_primary FROM fund_share_class")
out["meta"] = rows(
    "SELECT fcode, mgr_fee_pct, trust_fee_pct, sales_fee_pct, has_discount,"
    " source, observed_at, redemption_1y_pct, redemption_3y_pct FROM fund_fee_meta")
out["tier"] = rows(
    "SELECT fcode, kind, tier_no, amount_lo_cny, amount_hi_cny, days_lo, days_hi,"
    " rate_pct, discount_pct, fixed_cny, observed_at, raw_label FROM fund_fee_tier")
out["profile"] = rows(
    "SELECT fcode, asset_scale_billion, share_scale_billion, mgr_fee_pct,"
    " trust_fee_pct, sales_fee_pct, recurring_fee_pct, max_sub_fee_pct, max_red_fee_pct"
    " FROM fund_profile")
out["style"] = rows("SELECT fcode, style_code FROM fund_style")
out["style_short_ev"] = rows(
    "SELECT fcode, evidence_json FROM fund_style WHERE style_code='bond_short'")
out["metric_latest"] = rows(
    "SELECT m.fcode, m.period_days, m.sortino, m.raw_sortino, m.sortino_cap_hit,"
    " m.n_obs, m.annual_dec, m.mdd_dec, m.computed_at, m.formula_contract"
    " FROM fund_metric m"
    " WHERE m.computed_at = (SELECT MAX(x.computed_at) FROM fund_metric x"
    "   WHERE x.fcode=m.fcode AND x.period_days=m.period_days"
    "     AND x.formula_contract=m.formula_contract)")
out["pick"] = rows("SELECT run_id, board, rank, fcode FROM screen_pick")
out["threshold"] = rows(
    "SELECT batch_id, scope, metric, enter_value, exit_value, n, quantile"
    " FROM screen_threshold")

print(json.dumps(out, ensure_ascii=False, separators=(",", ":")))
