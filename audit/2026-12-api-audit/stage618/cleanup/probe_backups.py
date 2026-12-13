
import json, pathlib, sys
sys.path.insert(0, ".")
from fundana import backup, db as dbmod

root = pathlib.Path("backups")
rows = []
for p in sorted(root.iterdir(), key=lambda x: x.name):
    if not p.is_dir():
        continue
    man = p / "manifest.json"
    info = {"name": p.name, "manifest": man.is_file(), "protected": backup.is_protected(p)}
    if man.is_file():
        try:
            m = json.loads(man.read_text(encoding="utf-8"))
        except Exception as exc:
            m = {"_error": str(exc)}
        info.update({
            "valid": m.get("valid"), "schema": m.get("schema"),
            "gen": m.get("publication", {}).get("generation") if isinstance(m.get("publication"), dict) else m.get("generation"),
            "total_bytes": m.get("total_bytes"), "includes_raw": m.get("includes_raw"),
            "created_at": m.get("created_at"), "quick_check": (m.get("db") or {}).get("quick_check"),
        })
    else:
        db = p / "fundana.db"
        info.update({"db_present": db.is_file(), "db_bytes": db.stat().st_size if db.is_file() else 0,
                     "members": sorted(x.name for x in p.iterdir())[:8]})
    rows.append(info)

# 复算 prune_old 的 keep 集合（不删除）
all_dirs = [p for p in root.iterdir() if p.is_dir() and (p / "manifest.json").is_file()]
entries = sorted([p for p in all_dirs if backup.is_valid(p)], key=lambda p: p.name, reverse=True)
protected = [p for p in entries if backup.is_protected(p)]
unprot = [p for p in entries if not backup.is_protected(p)]
keep = {p.name for p in protected}
from datetime import datetime
for p in unprot[:backup.KEEP_DAILY]:
    keep.add(p.name)
weeks = set()
for p in unprot:
    stamp = p.name.split("-")[0]
    try:
        week = datetime.strptime(stamp[:8], "%Y%m%d").isocalendar()[:2]
    except ValueError:
        continue
    if week in weeks:
        continue
    weeks.add(week)
    if len(weeks) <= backup.KEEP_WEEKLY:
        keep.add(p.name)
would_prune = [p.name for p in unprot if p.name not in keep]
print(json.dumps({
    "keep_daily": backup.KEEP_DAILY, "keep_weekly": backup.KEEP_WEEKLY,
    "total_dirs": len(rows), "entries_valid": len(entries),
    "protected": [p.name for p in protected],
    "keep": sorted(keep),
    "would_prune": would_prune,
    "never_auto_pruned_no_manifest": [r["name"] for r in rows if not r["manifest"]],
}, ensure_ascii=False, indent=1))
pathlib.Path("audit/2026-12-api-audit/stage618/cleanup").mkdir(parents=True, exist_ok=True)
pathlib.Path("audit/2026-12-api-audit/stage618/cleanup/backup_inventory.json").write_text(json.dumps(rows, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
print("rows", len(rows))
