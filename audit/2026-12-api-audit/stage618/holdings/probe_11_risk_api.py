import json, sqlite3
from fundana import risk_gate as rg
c = sqlite3.connect("file:/app/var/db/fundana.db?mode=ro", uri=True); c.row_factory = sqlite3.Row
names = [n for n in dir(rg) if n.isupper()]
print("consts:", {n: getattr(rg, n) for n in names if isinstance(getattr(rg, n), (int, float))})
hr = rg.holdings_risk(c, "472007", "2026-12-13")
print("holdings_risk keys:", sorted(hr.keys()))
print("472007:", json.dumps({k: v for k, v in hr.items() if not isinstance(v, (list, dict))}, ensure_ascii=False))
a = rg.assess(c, "472007", "bond_pure", "2026-12-13")
print("assess summary:", json.dumps(a.get("summary"), ensure_ascii=False, default=str)[:900])
print("bond_kind(18进出10, other):", rg.bond_kind("18进出10", "other"))
