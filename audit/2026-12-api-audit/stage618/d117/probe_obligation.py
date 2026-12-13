import json, sqlite3
conn = sqlite3.connect("file:/app/var/db/fundana.db?mode=ro", uri=True)
conn.row_factory = sqlite3.Row
cols = [r[1] for r in conn.execute("PRAGMA table_info(publication)")]
print("cols", cols)
pub = conn.execute("SELECT * FROM publication ORDER BY created_at DESC LIMIT 1").fetchone()
print("pub", pub["publication_id"], pub["created_at"], pub["coverage_evidence_id"], pub["coverage_as_of"], pub["coverage_pct"], pub["coverage_basis"])
row = conn.execute("SELECT * FROM coverage_evidence WHERE evidence_id=?", (pub["coverage_evidence_id"],)).fetchone()
if row is None:
    print("no coverage_evidence row"); raise SystemExit
print("ev cols", row.keys())
ev = json.loads(row["evidence_json"] if "evidence_json" in row.keys() else row["coverage_evidence_json"])
print(json.dumps({k: ev.get(k) for k in ["business_date","as_of","policy_version","full_universe_size","due_universe_size","verified_due_covered","unknown_or_unverified_due","due_pass","full_pass","blocked_by"]}, ensure_ascii=False))
print("params", json.dumps({k: ev.get("params",{}).get(k) for k in ["due_min","full_min","grace_days","new_fund_days","pool_size","covered_on_date","no_series_count","due_basis_mix"]}, ensure_ascii=False))
print("legacy", json.dumps(ev.get("legacy_coverage_90"), ensure_ascii=False))
