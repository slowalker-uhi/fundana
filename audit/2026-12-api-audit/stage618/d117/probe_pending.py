import json, sqlite3
from fundana import coverage_policy, universe
from fundana.config import load_config
conn = sqlite3.connect("file:/app/var/db/fundana.db?mode=ro", uri=True)
conn.row_factory = sqlite3.Row
cfg = load_config()
pools = universe.build_pools(conn, cfg, "2026-12-11")
rows = coverage_policy.classify_funds(conn, cfg, "2026-12-11", as_of="2026-12-11", pools=pools)
pend = [r for r in rows if r["in_pool"] and r["schedule_class"] == coverage_policy.LIFECYCLE_PENDING]
from collections import Counter
c = Counter((r["pool_reason"], "series" if r["obs"] > 0 else "no_series") for r in pend)
print("pending", len(pend), dict(c))
strict = [r for r in pend if r["obs"] > 0]
print("pending_with_series", len(strict), "no_series", len(pend) - len(strict))
due = [r for r in rows if r["in_pool"] and r["due"]]
print("due", len(due), "covered", sum(1 for r in due if r["nav_on_date"] and r["evidence_kind"] != "unproven"))
print("strict_den(with series)", len(due) + len(strict))
# unknown_lifecycle rows counted in due?
unk = [r for r in rows if r["in_pool"] and r["pool_reason"] == "unknown_lifecycle"]
print("unknown_lifecycle", len(unk), "due", sum(1 for r in unk if r["due"]))
