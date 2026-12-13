"""Stage 6.19 UI 元数据：路由清单 + 功能入口矩阵（静态解析 + 旅程证据绑定）。

只读 web/index.html 与 web/app.js，不启动服务、不连库。
输出：audit/ui/stage619/route_inventory.json、audit/ui/stage619/feature_entry_matrix.json
"""
from __future__ import annotations

import datetime as dt
import json
import pathlib
import re

REPO = pathlib.Path(__file__).resolve().parents[3]
UI = REPO / "audit" / "ui" / "stage619"
INDEX = (REPO / "web" / "index.html").read_text(encoding="utf-8")
APP = (REPO / "web" / "app.js").read_text(encoding="utf-8")


def nav_entries() -> tuple[list[dict], list[dict]]:
    primary_html = INDEX[INDEX.index('class="nav-group nav-primary"'):INDEX.index('id="nav-more-btn"')]
    primary = []
    for href, view, text in re.findall(
            r'<a href="#/([a-z0-9-]+)" data-view="([a-z0-9-]+)"[^>]*>([^<]+)</a>', primary_html):
        primary.append({"view": view, "label": text.strip(), "hash": "#/" + href,
                        "nav": "primary"})
    more_html = INDEX[INDEX.index('id="nav-more"'):INDEX.index("</nav>")]
    groups = []
    for block in re.finditer(
            r'<div class="nav-group"[^>]*aria-label="([^"]+)">(.*?)</div>', more_html, re.S):
        aria, body = block.group(1), block.group(2)
        title = re.search(r'<span class="nav-group-title">([^<]+)</span>', body)
        items = [{"view": v, "label": t.strip(), "hash": "#/" + h, "nav": "more"}
                 for h, v, t in re.findall(
                     r'<a href="#/([a-z0-9-]+)" data-view="([a-z0-9-]+)"[^>]*>([^<]+)</a>', body)]
        groups.append({"group": title.group(1).strip() if title else aria, "aria": aria,
                       "views": [i["view"] for i in items], "items": items})
    return primary, groups


def views_map() -> dict:
    body = APP[APP.index("const VIEWS = {"):]
    body = body[:body.index("};")]
    out = {}
    for q, bare, fn in re.findall(r'(?:"([a-z0-9-]+)"|([a-z0-9-]+)):\s*([A-Za-z0-9_]+),', body):
        out[q or bare] = fn
    return out


JOURNEY_EVIDENCE = {
    "rankings": "j01/j02/j03",
    "watchlist": "j07",
    "compare": "j06",
    "overview": "j07",
    "tracker": "j07",
    "research": "j07",
    "forward": "j07",
    "report": "j07",
    "locked": "j07",
    "holdings": "j07",
    "diagnostics": "j07",
    "quality": "j07",
    "alerts": "j07",
    "api-health": "j07",
    "runs": "j07",
    "database": "j07",
}

FEATURES = [
    ("榜单浏览与排序", "主导航「基金榜单」", "#/rankings", "j02", "桌面 36 行 + 移动卡片"),
    ("列组切换（核心/风险/区间/全部）", "榜单工具栏 #col-group 下拉", "#col-group", "j02/j03", "四档，全部字段含 Sortino/Calmar 与原始值"),
    ("基金对比入口", "榜单「比」列 + #cmp-bar「去对比」", "#/compare?codes=", "j06", "勾选 2-3 只"),
    ("对比页图表优先", "对比页 .cmp-chart", "#/compare", "j06", "指标对照表折进 details.cmp-table"),
    ("自选/星标", "榜单星标 → 主导航「我的自选」", "#/watchlist", "j07", "本地存储 + 服务端自选"),
    ("详情页紧凑头部", "榜单行 → 详情", "#/fund/<code>", "j05", "hero 4 项 + details.hero-facts"),
    ("CSV 导出", "榜单工具栏「导出 CSV」/ fmt=csv", "#/rankings", "j08", "服务端 60 列，含原始值/显示口径/可靠性"),
    ("研究与系统低频入口", "导航「研究与系统」下拉", "#nav-more", "j04", "12 项，分研究/系统两组"),
    ("旧深链全部保留", "15 个视图路由", "#/<view>", "j07", "概览/跟踪/研究/前瞻/报告/持有期/诊断/质量/告警/API健康/运行/数据库/锁定榜"),
    ("移动端卡片视图", "390px 断点", "#/rankings", "j09/j10", "收益/回撤/Sharpe/申赎同屏，无横向溢出"),
]


def main() -> None:
    primary, groups = nav_entries()
    views = views_map()
    nav_views = [p["view"] for p in primary] + [i["view"] for g in groups for i in g["items"]]
    routes = []
    for view, renderer in views.items():
        item = next((p for p in primary if p["view"] == view), None)
        group = next((g["group"] for g in groups if view in g["views"]), None)
        entry = next((i for g in groups for i in g["items"] if i["view"] == view), None)
        routes.append({
            "view": view,
            "hash": "#/" + view,
            "renderer": renderer,
            "nav": "primary" if item else ("more" if entry else None),
            "nav_label": (item or entry or {}).get("label"),
            "nav_group": group,
            "evidence_journey": JOURNEY_EVIDENCE.get(view),
        })
    DETAIL_VIEWS = {"fund"}   # 详情路由，不是导航入口
    for r in routes:
        r["kind"] = "detail" if r["view"] in DETAIL_VIEWS else "view"
    missing_nav = [r["view"] for r in routes
                   if r["nav"] is None and r["kind"] != "detail"]
    inventory = {
        "generated_at": dt.datetime.now().astimezone().isoformat(timespec="seconds"),
        "source": {"index": "web/index.html", "app": "web/app.js"},
        "counts": {"views": len(routes), "primary": len(primary),
                   "groups": len(groups),
                   "more_items": sum(len(g["items"]) for g in groups)},
        "primary": primary,
        "groups": [{"group": g["group"], "aria": g["aria"], "views": g["views"]} for g in groups],
        "routes": routes,
        "checks": {
            "all_views_have_nav_entry": not missing_nav,
            "missing_nav": missing_nav,
            "nav_covers_exactly_views": sorted(nav_views) == sorted(
                v for v in views if v not in DETAIL_VIEWS),
            "duplicate_nav_views": sorted({v for v in nav_views if nav_views.count(v) > 1}),
            "default_route": re.search(
                r'state\.view = VIEWS\[view\] \? view : "([a-z-]+)"', APP).group(1),
        },
    }
    (UI / "route_inventory.json").write_text(
        json.dumps(inventory, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")

    matrix = {
        "generated_at": inventory["generated_at"],
        "features": [{"feature": f, "entry": e, "selector_or_hash": s,
                      "evidence_journey": j, "note": n} for f, e, s, j, n in FEATURES],
        "coverage": {
            "features": len(FEATURES),
            "with_journey_evidence": sum(1 for f in FEATURES if f[3]),
            "unverified": [f[0] for f in FEATURES if not f[3]],
        },
    }
    (UI / "feature_entry_matrix.json").write_text(
        json.dumps(matrix, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    print(json.dumps({"routes": len(routes), "primary": len(primary),
                      "groups": len(groups), "missing_nav": missing_nav,
                      "nav_covers_exactly_views": inventory["checks"]["nav_covers_exactly_views"],
                      "features": len(FEATURES)}, ensure_ascii=False))


if __name__ == "__main__":
    main()
