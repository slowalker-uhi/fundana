import json, pathlib, shutil, sys
sys.path.insert(0, ".")
from fundana import backup

root = pathlib.Path("backups")
report = {"flattened": [], "skipped": [], "removed_half_package": None}
for wrapper in sorted(root.iterdir()):
    if not wrapper.is_dir() or (wrapper / "manifest.json").is_file():
        continue
    inner = [c for c in sorted(wrapper.iterdir()) if c.is_dir() and (c / "manifest.json").is_file()]
    if len(inner) != 1:
        report["skipped"].append({"wrapper": wrapper.name, "innner": [c.name for c in inner]})
        continue
    child = inner[0]
    target = root / child.name
    if target.exists():
        report["skipped"].append({"wrapper": wrapper.name, "conflict": child.name})
        continue
    before = {"wrapper": wrapper.name, "inner": child.name,
              "protected": backup.is_protected(child),
              "valid": backup.is_valid(child),
              "total_bytes": json.loads((child / "manifest.json").read_text(encoding="utf-8")).get("total_bytes")}
    shutil.move(str(child), str(target))
    rest = [p.name for p in wrapper.iterdir()]
    if rest:
        report["flattened"].append({**before, "left_behind": rest})
    else:
        wrapper.rmdir()
        report["flattened"].append({**before, "removed_wrapper": True})

half = root / "20261212T130405-daily"
if half.is_dir() and not (half / "manifest.json").is_file():
    files = {p.name: p.stat().st_size for p in half.iterdir()}
    backup.protect(half) if False else None
    shutil.rmtree(half)
    report["removed_half_package"] = {"dir": half.name, "files": files}

out = pathlib.Path("audit/2026-12-api-audit/stage618/cleanup/backup_flatten.json")
out.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
print(json.dumps(report, ensure_ascii=False, indent=1))
print("entries now:", len(backup.iter_backups(root)))
