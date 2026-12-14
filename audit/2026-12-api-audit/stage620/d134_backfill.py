
"""D-134 首批回填：把 raw_object 归档的 em_jjfl 响应按真实抓取时刻写成 PIT 条款。

硬约束（写进代码，不是写进文档）：
1. available_at 只取 raw_object.fetched_at（缺失时回落 fetch_log.started_at）；没有任何 now()/today() 参与写值——today() 仅用于 today_guard 排除当天，now() 仅用于输出文件的 generated_at。
2. 每行 raw_json 带 raw_sha256 + url + fetched_at，可回查原始响应。
3. effective_from 一律 NULL：jjfl 页面没有任何生效日期字段，不得编造。
4. available_at 日期必须早于当天，否则该观测跳过并计数（防止"今天冒充历史"）。
5. 只写 fund_fee_term，source='em_jjfl_archive'；不碰 fund_fee_meta / fund_fee_tier / publication。
"""
import sqlite3, json, datetime, sys, urllib.request

RW = "/app/var/db/fundana.db"
SOURCE = "em_jjfl_archive"
TODAY = datetime.date.today().isoformat()
sys.path.insert(0, "/app")
from fundana.fees.model import Tier, pick_redemption

sel = json.load(open("/tmp/d134_selection.json"))
before = json.load(open("/tmp/d134_before.json"))
assert before["selection_fingerprint"] == sel["selection_fingerprint"], "selection drift"

conn = sqlite3.connect(RW, timeout=120)
conn.row_factory = sqlite3.Row
conn.execute("PRAGMA busy_timeout=120000")

counts_before = {t: conn.execute(f"SELECT COUNT(*) FROM {t}").fetchone()[0]
                 for t in ("fund_fee_meta", "fund_fee_tier", "fund_fee_term", "fund_fee_schedule", "publication")}

rows, skipped, per_code = [], [], {}
for item in sel["selected"]:
    code = item["code"]
    per_code[code] = {"obs": 0, "rows": 0, "dates": []}
    for o in item["obs"]:
        avail = o["available_at"]
        if not avail or avail[:10] >= TODAY:
            skipped.append({"code": code, "available_at": avail, "reason": "not_historical"})
            continue
        prov = {"pit": "archive_replay", "raw_sha256": o["sha256"], "url": o["url"],
                "fetched_at": avail, "effective_from": None,
                "effective_from_reason": "jjfl page carries no effective-date field"}
        p = o["parsed"]
        n = 0
        for kind, target, stage in (("purchase", "purchase", "purchase"),
                                    ("subscription", "purchase", "subscription"),
                                    ("redemption", "redeem", None)):
            for i, t in enumerate(p.get(kind) or [], 1):
                raw_json = dict(prov)
                raw_json["tier"] = t
                raw_json["field"] = f"{kind}[{i}]"
                rows.append((code, target, t.get("days_lo"), t.get("days_hi"),
                             t.get("amount_lo_cny"), t.get("amount_hi_cny"),
                             t.get("rate_pct"), t.get("fixed_cny"), t.get("discount_pct"),
                             None, stage, i, SOURCE, avail, None, None, "derived",
                             json.dumps(raw_json, ensure_ascii=False, default=str)))
                n += 1
        op = p.get("operating") or {}
        for fee_kind, key in (("manage", "mgr_fee_pct"), ("custody", "trust_fee_pct"),
                              ("service", "sales_fee_pct")):
            if op.get(key) is None:
                continue
            raw_json = dict(prov); raw_json.update({"field": key, "value": op[key]})
            rows.append((code, fee_kind, None, None, None, None, op[key], None, None,
                         None, None, 1, SOURCE, avail, None, None, "derived",
                         json.dumps(raw_json, ensure_ascii=False)))
            n += 1
        per_code[code]["obs"] += 1
        per_code[code]["rows"] += n
        per_code[code]["dates"].append(avail[:10])

# 二次校验：每行 provenance 的 (sha, fetched_at) 必须与 raw_object 完全一致
sel_shas = sorted({o["sha256"] for item in sel["selected"] for o in item["obs"]})
sha_map = {r["sha256"]: r["fetched_at"] for r in conn.execute(
    "SELECT sha256, fetched_at FROM raw_object WHERE sha256 IN (%s)" % ",".join("?" * len(sel_shas)),
    sel_shas)}
prov_bad = [r[0] + ":" + r[13] for r in rows
            if sha_map.get(json.loads(r[17])["raw_sha256"]) != json.loads(r[17])["fetched_at"]]
assert not prov_bad, f"provenance mismatch: {prov_bad[:5]}"

conn.execute("BEGIN IMMEDIATE")
conn.executemany(
    "INSERT OR REPLACE INTO fund_fee_term(fcode, fee_kind, band_low_days, band_high_days,"
    " band_hi_closed, amount_low_cny, amount_high_cny, rate_pct, fixed_cny, discount_pct,"
    " share_class, stage, tier_no, source, available_at, effective_from, effective_to,"
    " confidence, raw_json) VALUES(?,?,?,?,1,?,?,?,?,?,?,?,?,?,?,?,?,?,?)", rows)
conn.commit()

counts_after = {t: conn.execute(f"SELECT COUNT(*) FROM {t}").fetchone()[0]
                for t in ("fund_fee_meta", "fund_fee_tier", "fund_fee_term", "fund_fee_schedule", "publication")}

codes = [x["code"] for x in sel["selected"]]
qmarks = ",".join("?" * len(codes))
written = conn.execute(
    "SELECT COUNT(*), COUNT(DISTINCT fcode) FROM fund_fee_term WHERE source=?", (SOURCE,)).fetchone()

# 归档最新观测 vs 当前 fund_fee_meta 的差异（只报告，不改 meta）
meta = {r["fcode"]: dict(r) for r in conn.execute(
    "SELECT * FROM fund_fee_meta WHERE fcode IN (%s)" % qmarks, codes)}
mismatch = []
for item in sel["selected"]:
    code = item["code"]
    latest = max(item["obs"], key=lambda o: o["available_at"])
    p, op = latest["parsed"], latest["parsed"].get("operating") or {}
    m = meta.get(code)
    if not m:
        mismatch.append({"code": code, "reason": "no_fund_fee_meta"})
        continue
    diffs = {}
    for key, col in (("mgr_fee_pct", "mgr_fee_pct"), ("trust_fee_pct", "trust_fee_pct"),
                     ("sales_fee_pct", "sales_fee_pct")):
        a, b = op.get(key), m.get(col)
        if (a is None) != (b is None) or (a is not None and abs(float(a) - float(b)) > 1e-9):
            diffs[col] = {"archive": a, "meta": b}
    tiers = [Tier(**{k: t.get(k) for k in Tier.__dataclass_fields__})
             for t in (p.get("redemption") or [])]
    t1 = pick_redemption(tiers, 365)
    r1 = None if t1 is None else t1.rate_pct
    if (r1 is None) != (m.get("redemption_1y_pct") is None) or (
            r1 is not None and abs(float(r1) - float(m["redemption_1y_pct"])) > 1e-9):
        diffs["redemption_1y_pct"] = {"archive": r1, "meta": m.get("redemption_1y_pct")}
    if diffs:
        mismatch.append({"code": code, "archive_available_at": latest["available_at"],
                         "meta_observed_at": m.get("observed_at"), "diffs": diffs})

def api(code):
    try:
        with urllib.request.urlopen(f"http://127.0.0.1:8091/api/v1/funds/{code}", timeout=20) as r:
            return json.load(r).get("data", {}).get("fee_schedule")
    except Exception as e:
        return {"error": str(e)}

api_after = {c: api(c) for c in codes}
api_diff = [c for c in codes if json.dumps(before["api"].get(c), sort_keys=True, ensure_ascii=False)
            != json.dumps(api_after.get(c), sort_keys=True, ensure_ascii=False)]

result = {
    "generated_at": datetime.datetime.now().astimezone().isoformat(timespec="seconds"),
    "constraint": {
        "available_at_source": "raw_object.fetched_at (fetch_log.started_at fallback)",
        "now_used_as_available_at": False,
        "effective_from": "NULL for every row (jjfl has no effective-date field)",
        "today_guard": f"rows with available_at >= {TODAY} are skipped",
        "provenance": "raw_json.raw_sha256 + raw_json.url + raw_json.fetched_at",
        "rollback": "DELETE FROM fund_fee_term WHERE source='em_jjfl_archive'",
    },
    "selection": {"limit": sel["limit"], "archive_rows": sel["archive_rows"],
                  "distinct_funds": sel["distinct_funds"], "multi_obs_funds": sel["multi_obs_funds"],
                  "changed_funds": sel["changed_funds"], "selected": len(codes),
                  "avail_dates": sel["avail_dates"],
                  "fingerprint": sel["selection_fingerprint"]},
    "write": {"rows_attempted": len(rows), "skipped": skipped,
              "term_rows_source_total": written[0], "term_funds_source_total": written[1],
              "per_code": per_code},
    "counts_before": counts_before, "counts_after": counts_after,
    "archive_vs_meta_mismatch": mismatch,
    "api_diff_codes": api_diff,
}
json.dump(result, open("/tmp/d134_after.json", "w"), ensure_ascii=False, default=str)
print(json.dumps({
    "rows": len(rows), "skipped": len(skipped),
    "term_before": counts_before["fund_fee_term"], "term_after": counts_after["fund_fee_term"],
    "other_tables_unchanged": {k: counts_before[k] == counts_after[k] for k in counts_before if k != "fund_fee_term"},
    "mismatch": len(mismatch), "api_diff": len(api_diff),
    "written": written,
}, ensure_ascii=False, default=str))
