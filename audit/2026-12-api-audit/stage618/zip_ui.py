
import json, zipfile
from pathlib import Path
root = Path("audit/ui/stage618")
out = root / "ui_screenshots_stage618.zip"
files = sorted([p for p in root.rglob("*") if p.is_file() and p.suffix.lower() in (".png", ".csv", ".json")
                and "_tools" not in p.parts and p.name != out.name])
with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as z:
    for p in files:
        z.write(p, p.relative_to(root).as_posix())
with zipfile.ZipFile(out) as z:
    bad = z.testzip()
    names = z.namelist()
print(json.dumps({"zip": str(out), "bytes": out.stat().st_size, "entries": len(names),
                  "images": sum(1 for n in names if n.endswith(".png")),
                  "testzip": bad}, ensure_ascii=False))
