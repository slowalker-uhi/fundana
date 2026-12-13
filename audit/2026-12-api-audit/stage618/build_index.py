"""生成 audit/ui/stage618/screenshot_index.json（索引全部由真实文件与 facts 生成）。"""
import hashlib
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]          # fund/
UI = ROOT / "audit" / "ui" / "stage618"
FACTS = UI / "_tools" / "capture618_facts.json"
OUT = UI / "screenshot_index.json"

JOURNEYS = {
    "j01_overview.png": ("J1", "概览页（榜单摘要 + 覆盖门禁）"),
    "j02_rankings_stable.png": ("J2", "稳健榜桌面（36 行 36 列，指标口径第 8 列）"),
    "j03_rankings_filter_007.png": ("J3", "搜索 q=007 筛选后 3 行"),
    "j04_fund_472007_overview.png": ("J4", "472007 详情概览（6 页签）"),
    "j05_fund_472007_holdings.png": ("J5", "472007 持仓单期（44.75%，信用债 0）"),
    "j06_compare_bar_two.png": ("J6", "对比条 2/3 选中态"),
    "j07_compare_two.png": ("J7", "两只对比表"),
    "j08_compare_three.png": ("J8", "三只对比表"),
    "j09_watchlist.png": ("J9", "自选页（星标后 5 只）"),
    "j10_rankings_csv.png": ("J10", "榜单 CSV 入口（下载留证见 ci_browser/）"),
    "j11_forward.png": ("J11", "前瞻跟踪页"),
    "j12_quality.png": ("J12", "数据质量页"),
    "j13_api_health.png": ("J13", "API 健康页"),
    "j14_rankings_mobile_390.png": ("J14", "移动 390×844 榜单卡片（核心 4 格同屏）"),
    "j15_fund_mobile_390.png": ("J15", "移动 390×844 详情"),
}
CLOUD = {
    "desktop-rankings.png": ("CI-1", "云端 browser job 桌面榜单"),
    "mobile-390x844-core.png": ("CI-2", "云端 browser job 移动核心视图"),
    "mobile-390x844-allcols.png": ("CI-3", "云端 browser job 移动全部列"),
    "ci_rankings.csv": ("CI-4", "云端真实下载 CSV（2,124B / BOM / CRLF / 5 行）"),
    "ci_browser_facts.json": ("CI-5", "云端 browser job 断言事实"),
}


def entry(path: Path, jid: str, desc: str) -> dict:
    data = path.read_bytes()
    return {"journey": jid, "file": path.relative_to(UI).as_posix(), "desc": desc,
            "bytes": len(data), "sha256": hashlib.sha256(data).hexdigest()}


facts = json.loads(FACTS.read_text(encoding="utf-8"))
meta = dict(facts.get("meta") or {})
index = {
    "stage": "6.18",
    "captured_at": facts.get("captured_at"),
    "base": facts.get("base"),
    "meta": meta,
    "cloud": {"run": 49112201352, "job": "browser", "csv": "ci_browser/ci_rankings.csv"},
    "journeys_local": [entry(UI / "deployed" / n, *JOURNEYS[n])
                       for n in JOURNEYS if (UI / "deployed" / n).is_file()],
    "journeys_cloud": [entry(UI / "ci_browser" / n, *CLOUD[n])
                       for n in CLOUD if (UI / "ci_browser" / n).is_file()],
    "local_download_note": "本地 headless Chrome 下载保存被取消（bytes 收满后 state=canceled），"
                           "权威 CSV 证据取云端 browser job artifact；本地记录见 "
                           "_tools/capture618_facts.json 的 journeys[*].downloads。",
}
missing = [n for n in list(JOURNEYS) + list(CLOUD)
           if not (UI / ("deployed" if n in JOURNEYS else "ci_browser") / n).is_file()]
index["missing"] = missing
OUT.write_text(json.dumps(index, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
print(json.dumps({"index": str(OUT), "local": len(index["journeys_local"]),
                  "cloud": len(index["journeys_cloud"]), "missing": missing},
                 ensure_ascii=False))
