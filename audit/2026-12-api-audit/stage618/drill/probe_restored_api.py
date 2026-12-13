"""对恢复后的隔离实例做只读 API 探针，落 drill_api_probe.json。

注意：/rankings 与 /meta/boards 的 data 是**数组**，不是对象；/health/daily 在隔离副本里
会因为 scheduler 心跳是备份时的旧文件而返回 503（status=fail），这是忠实行为而不是恢复失败。
"""
import json
import urllib.request
from pathlib import Path

BASE = "http://127.0.0.1:18092"
OUT = Path(__file__).resolve().parent / "drill_api_probe.json"

PATHS = [
    "/api/v1/healthz",
    "/api/v1/publications/current",
    "/api/v1/rankings?board=bond_stable&limit=5",
    "/api/v1/funds/472007",
    "/api/v1/compare?codes=472007,007616",
    "/api/v1/meta/boards",
    "/api/v1/screen/thresholds",
    "/api/v1/strategy/evidence",
    "/api/v1/health/daily",
    "/api/v1/meta/datasets",
]


def get(path: str) -> dict:
    try:
        with urllib.request.urlopen(BASE + path, timeout=90) as r:
            body = r.read().decode("utf-8")
            return {"path": path, "status": r.status, "json": json.loads(body)}
    except urllib.error.HTTPError as exc:                 # 503 也带 JSON 体
        raw = exc.read().decode("utf-8", "replace")
        try:
            payload = json.loads(raw)
        except Exception:                                 # noqa: BLE001
            payload = {"raw": raw[:400]}
        return {"path": path, "status": exc.code, "json": payload}
    except Exception as exc:                              # noqa: BLE001
        return {"path": path, "status": None, "error": "%s: %s" % (type(exc).__name__, exc)}


res = [get(p) for p in PATHS]
by = {r["path"]: r for r in res}


def data_of(path):
    return ((by.get(path) or {}).get("json") or {}).get("data")


def dict_of(path) -> dict:
    d = data_of(path)
    return d if isinstance(d, dict) else {}


rows = data_of("/api/v1/rankings?board=bond_stable&limit=5") or []
boards = data_of("/api/v1/meta/boards") or []
daily = dict_of("/api/v1/health/daily")
fund = dict_of("/api/v1/funds/472007")
pub = dict_of("/api/v1/publications/current")
cmp_ = data_of("/api/v1/compare?codes=472007,007616")
facts = {
    "base": BASE,
    "endpoints": [{"path": r["path"], "status": r.get("status"), "error": r.get("error")}
                  for r in res],
    "ok_count": sum(1 for r in res if r.get("status") == 200),
    "total": len(res),
    "healthz": dict_of("/api/v1/healthz"),
    "publication": {k: pub.get(k) for k in ("generation", "publication_id", "run_id",
                                            "coverage_pct", "nav_as_of", "metric_as_of",
                                            "coverage_as_of")},
    "rankings_rows": len(rows),
    "rankings_first": ({k: rows[0].get(k) for k in ("fcode", "name", "metric_state",
                                                    "style_code", "nav_date")} if rows else None),
    "fund_472007": {"code": fund.get("code"), "name": fund.get("name"),
                    "metric_state": fund.get("metric_state"),
                    "compare_keys": sorted((fund.get("publication_metric_compare") or {}).keys())
                    if isinstance(fund.get("publication_metric_compare"), dict) else None},
    "boards": len(boards),
    "board_keys": sorted(boards[0].keys()) if boards else [],
    "thresholds_keys": sorted(dict_of("/api/v1/screen/thresholds").keys()),
    "strategy_evidence_keys": sorted(dict_of("/api/v1/strategy/evidence").keys()),
    "datasets_pool": dict_of("/api/v1/meta/datasets").get("pool"),
    "compare_shape": sorted(cmp_.keys()) if isinstance(cmp_, dict) else type(cmp_).__name__,
    "daily_status": {"http": (by.get("/api/v1/health/daily") or {}).get("status"),
                     "status": daily.get("status"),
                     "technical": daily.get("technical_status"),
                     "business": daily.get("business_status"),
                     "stale_minutes": daily.get("stale_minutes"),
                     "note": "隔离副本无 scheduler，心跳是备份时的旧文件 → fail 属预期"},
}
OUT.write_text(json.dumps(facts, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
print(json.dumps({k: facts[k] for k in ("ok_count", "total", "rankings_rows", "boards",
                                        "daily_status")}, ensure_ascii=False))
print(json.dumps(facts["publication"], ensure_ascii=False))
print(json.dumps(facts["rankings_first"], ensure_ascii=False))
print(json.dumps(facts["fund_472007"], ensure_ascii=False))
print(json.dumps({"thresholds": facts["thresholds_keys"][:8], "boards_keys": facts["board_keys"][:8],
                  "compare": facts["compare_shape"]}, ensure_ascii=False))
