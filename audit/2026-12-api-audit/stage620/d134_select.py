
"""D-134 选择器（只读）：从 raw_object 归档的 em_jjfl 响应里挑出首批 ≤200 只可回填基金。

判定口径：
- available_at 只能取 raw_object.fetched_at（真实抓取时刻），脚本内禁止 now()。
- 每只基金按 (是否出现过费率变化, 观测次数, 最早观测时间, fcode) 排序，取前 N。
- 只保留能在 fetch_log 里对上 (source_id='em_jjfl', key=fcode, raw_sha256) 的响应。
"""
import sqlite3, gzip, json, hashlib, sys, os

RO = "file:/app/var/db/fundana.db?mode=ro"
LIMIT = int(os.environ.get("D134_LIMIT", "200"))

conn = sqlite3.connect(RO, uri=True)
conn.row_factory = sqlite3.Row
rows = conn.execute("""
    SELECT f.key AS code, f.started_at, r.fetched_at, r.url, r.sha256, r.bytes_gz
    FROM fetch_log f JOIN raw_object r ON r.sha256 = f.raw_sha256
    WHERE f.source_id='em_jjfl' AND f.status='ok'
""").fetchall()

sys.path.insert(0, "/app")
from fundana.fetch import parsers

def fp(p):
    blob = json.dumps({k: p.get(k) for k in ("operating", "purchase", "subscription", "redemption")},
                      ensure_ascii=False, sort_keys=True, default=str)
    return hashlib.sha256(blob.encode()).hexdigest()[:16]

per = {}
for r in rows:
    raw = gzip.decompress(r["bytes_gz"]) if r["bytes_gz"][:2] == b"\x1f\x8b" else r["bytes_gz"]
    p = parsers.parse_jjfl(raw.decode("utf-8", "ignore"))
    avail = r["fetched_at"] or r["started_at"]
    per.setdefault(r["code"], []).append({
        "available_at": avail, "sha256": r["sha256"], "url": r["url"],
        "fp": fp(p), "parsed": p,
    })

ranked = []
for code, obs in per.items():
    obs.sort(key=lambda o: o["available_at"])
    fps = {o["fp"] for o in obs}
    ranked.append({
        "code": code,
        "n_obs": len(obs),
        "changed": len(fps) > 1,
        "first_obs": obs[0]["available_at"],
        "last_obs": obs[-1]["available_at"],
        "obs": obs,
    })
ranked.sort(key=lambda x: (not x["changed"], -x["n_obs"], x["first_obs"], x["code"]))
sel = ranked[:LIMIT]

out = {
    "limit": LIMIT,
    "archive_rows": len(rows),
    "distinct_funds": len(per),
    "multi_obs_funds": sum(1 for x in ranked if x["n_obs"] > 1),
    "changed_funds": sum(1 for x in ranked if x["changed"]),
    "selected": sel,
    "selection_fingerprint": hashlib.sha256(
        ",".join(f"{x['code']}:{','.join(o['sha256'] for o in x['obs'])}" for x in sel).encode()
    ).hexdigest(),
    "avail_dates": sorted({o["available_at"][:10] for x in sel for o in x["obs"]}),
}
print(json.dumps({k: v for k, v in out.items() if k != "selected"}, ensure_ascii=False))
with open("/tmp/d134_selection.json", "w") as f:
    json.dump(out, f, ensure_ascii=False)
print("WROTE /tmp/d134_selection.json bytes", os.path.getsize("/tmp/d134_selection.json"))
print("SEL_SAMPLE", [(x["code"], x["n_obs"], x["changed"]) for x in sel[:8]])
