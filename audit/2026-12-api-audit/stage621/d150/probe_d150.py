# D-150：share_class 名称修复前后身份对比（只读副本）
import json, re, sqlite3, sys
from collections import Counter, defaultdict
from pathlib import Path

ROOT = Path(r"C:/Users/nick/Documents/fund/fund")
sys.path.insert(0, str(ROOT))
from fundana.fuse.identity import split_class as new_split  # noqa: E402

DB = r"file:C:/Users/nick/Documents/fund/fund/.tmp/shadow621/var/db/fundana.db?mode=ro"
conn = sqlite3.connect(DB, uri=True); conn.row_factory = sqlite3.Row
rows = conn.execute("SELECT fcode, name, company_name, last_seen_date FROM fund WHERE last_seen_date IS NOT NULL").fetchall()
OLD = re.compile(r"([A-Z])$")

def old_split(name):
    s = (name or "").strip()
    m = OLD.search(s)
    if m:
        return s[:-1], m.group(1)
    return s, None

def build(fn):
    fams = defaultdict(list)
    for r in rows:
        base, letter = fn(r["name"] or "")
        fams[f"{(r['company_name'] or 'UNKNOWN')}::{base}"].append((r["fcode"], letter, r["name"]))
    return fams

old, new = build(old_split), build(new_split)
def stats(fams):
    multi = {k: v for k, v in fams.items() if len(v) > 1}
    return {"funds": len(rows), "families": len(fams), "multi_member": len(multi),
            "max_members": max((len(v) for v in fams.values()), default=0)}
res = {"old": stats(old), "new": stats(new)}
res["defects_before"] = {
    "base_has_slash": sum(1 for k in old if "/" in k.split("::",1)[1]),
    "base_has_backend": sum(1 for k in old if "后端" in k.split("::",1)[1]),
    "base_ends_letter_run": sum(1 for k in old if re.search(r"[A-Z]{2}$", k.split("::",1)[1])),
}
res["defects_after"] = {
    "base_has_slash": sum(1 for k in new if "/" in k.split("::",1)[1]),
    "base_has_backend": sum(1 for k in new if "后端" in k.split("::",1)[1]),
    "base_ends_letter_run": sum(1 for k in new if re.search(r"[A-Z]{2}$", k.split("::",1)[1])),
}
# 合并示例：旧族被并到新族的组
merged, changed_code = [], 0
for i, r in enumerate(rows):
    b0, l0 = old_split(r["name"] or ""); b1, l1 = new_split(r["name"] or "")
    if (b0, l0) != (b1, l1):
        changed_code += 1
        if len(merged) < 12:
            merged.append({"fcode": r["fcode"], "name": r["name"], "old": [b0, l0], "new": [b1, l1]})
res["changed_funds"] = changed_code
res["examples"] = merged
out = ROOT / "audit/2026-12-api-audit/stage621/d150/d150_result.json"
out.parent.mkdir(parents=True, exist_ok=True)
out.write_text(json.dumps(res, ensure_ascii=False, indent=1), encoding="utf-8")
print(json.dumps({k: res[k] for k in ("old","new","defects_before","defects_after","changed_funds")}, ensure_ascii=False, indent=1))
print(out)
