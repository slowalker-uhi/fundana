import json, sqlite3
from fundana import coverage_policy
from fundana.config import load_config

conn = sqlite3.connect("file:/app/var/db/fundana.db?mode=ro", uri=True)
conn.row_factory = sqlite3.Row
cfg = load_config()
out = {}
for bd in ("2026-12-11", "2026-12-10"):
    ev = coverage_policy.evaluate_day(conn, cfg, bd, as_of=bd)
    keep = {k: ev.get(k) for k in ("business_date","as_of","full_universe_size","due_universe_size",
        "verified_due_covered","unknown_or_unverified_due","due_pass","full_pass","blocked_by",
        "due_attainment","full_attainment","due_obligation_mix","due_basis_mix","legacy_coverage_90")}
    keep["exact_date_coverage"] = ev.get("exact_date_coverage")
    keep["params"] = {k: (ev.get("params") or {}).get(k) for k in ("due_min","full_min","pool_size","covered_on_date","no_series_count","grace_days","new_fund_days")}
    out[bd] = keep
print(json.dumps(out, ensure_ascii=False, indent=1))
