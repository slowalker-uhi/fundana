import json
import urllib.request

with urllib.request.urlopen("http://127.0.0.1:18092/api/v1/funds/472007", timeout=60) as r:
    d = json.load(r)["data"]
print(type(d).__name__, sorted(d.keys())[:24])
pmc = d.get("publication_metric_compare")
print("metric_state=", d.get("metric_state"))
print("pmc_type=", type(pmc).__name__)
if isinstance(pmc, dict):
    print("pmc_keys=", sorted(pmc.keys())[:10])
    periods = pmc.get("periods") or pmc.get("rows") or []
    print("pmc_periods=", len(periods), json.dumps(periods[:1], ensure_ascii=False)[:300])
print("code=", d.get("code"), "name=", d.get("name"))
