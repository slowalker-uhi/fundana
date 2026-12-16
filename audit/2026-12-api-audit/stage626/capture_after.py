"""Stage 6.26 post-deploy read-only production capture (no writes)."""
from __future__ import annotations
import json, sys, urllib.request, urllib.parse
from pathlib import Path

BASE = "http://127.0.0.1:8091/api/v1"
OUT = Path(__file__).resolve().parent / "prod_after"
OUT.mkdir(parents=True, exist_ok=True)


def get(path: str, raw: bool = False):
    req = urllib.request.Request(BASE + path, headers={"Accept": "*/*"})
    with urllib.request.urlopen(req, timeout=60) as resp:
        body = resp.read()
        if raw:
            return body.decode("utf-8", "replace")
        return json.loads(body.decode("utf-8"))


def main() -> int:
    calls = [
        ("healthz.json", "/healthz"),
        ("coverage_status.json", "/coverage/status"),
        ("hold.json", "/publish/hold"),
        ("report_daily.json", "/report/daily"),
        ("watchlist.json", "/watchlist"),
        ("compare_90.json", "/compare?codes=472007,013492&days=90"),
        ("compare_365.json", "/compare?codes=472007,013492&days=365"),
        ("compare_1095.json", "/compare?codes=472007,013492&days=1095"),
        ("funds_472007.json", "/funds/472007"),
        ("funds_008875.json", "/funds/008875"),
        ("funds_013835.json", "/funds/013835"),
        ("funds_002924.json", "/funds/002924"),
        ("funds_007616.json", "/funds/007616"),
        ("funds_004401.json", "/funds/004401"),
        ("drawdown_472007.json", "/funds/472007/drawdown?days=1095"),
        ("drawdown_008875.json", "/funds/008875/drawdown?days=1095"),
        ("overview.json", "/overview"),
    ]
    summary = {}
    for name, path in calls:
        try:
            data = get(path)
            (OUT / name).write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding="utf-8")
            summary[name] = "ok"
        except Exception as exc:  # noqa: BLE001
            summary[name] = "ERR: %s" % exc
    md = get("/report/daily?format=md", raw=True)
    (OUT / "report_daily.md").write_text(md, encoding="utf-8")
    print(json.dumps(summary, ensure_ascii=False, indent=1))
    return 0


if __name__ == "__main__":
    sys.exit(main())
