
import sqlite3, gzip, json, hashlib
from fundana.fetch import parsers

conn = sqlite3.connect("file:/app/var/db/fundana.db?mode=ro", uri=True)
cur = conn.cursor()
cur.execute("""SELECT f.key, f.started_at, r.bytes_gz, r.sha256
               FROM fetch_log f JOIN raw_object r ON r.sha256=f.raw_sha256
               WHERE f.source_id='em_jjfl' AND f.status='ok'""")
rows = cur.fetchall()
print("rows", len(rows))

def fp(parsed):
    def norm(x):
        return json.dumps(x, ensure_ascii=False, sort_keys=True, default=str)
    return hashlib.sha256(norm(parsed.get("operating")).encode() + b"|" +
                          norm(parsed.get("purchase")).encode() + b"|" +
                          norm(parsed.get("subscription")).encode() + b"|" +
                          norm(parsed.get("redemption")).encode()).hexdigest()[:16]

per = {}
fails = 0
for key, ts, blob, sha in rows:
    try:
        raw = gzip.decompress(blob) if blob[:2] == b"\x1f\x8b" else blob
        p = parsers.parse_jjfl(raw.decode("utf-8", "ignore"))
        per.setdefault(key, []).append((ts, fp(p)))
    except Exception as e:
        fails += 1
print("parsed_ok", len(rows) - fails, "fails", fails)
multi = {k: v for k, v in per.items() if len(v) > 1}
changed = {k: v for k, v in multi.items() if len({x[1] for x in v}) > 1}
print("multi_obs", len(multi), "value_changed", len(changed))
for k, v in list(changed.items())[:5]:
    print(k, [(t[:19], f) for t, f in sorted(v)])
# 单次观测基金数
print("single_obs", sum(1 for v in per.values() if len(v) == 1))
