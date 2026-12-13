# -*- coding: utf-8 -*-
"""Stage 6.19 UI 证据包：user_journeys.json / screenshot_index.json / README.md + zip。

输入：
  audit/ui/stage619/_tools/capture619_facts.json      （capture619.mjs 产出）
  audit/ui/stage619/route_inventory.json              （build_ui_meta.py 产出）
  audit/ui/stage619/feature_entry_matrix.json         （build_ui_meta.py 产出）
  audit/ui/stage619/deployed/*.png                    （截图）
输出：
  audit/ui/stage619/user_journeys.json
  audit/ui/stage619/screenshot_index.json
  audit/ui/stage619/README.md
  audit/ui/stage619/ui_screenshots_stage619.zip
"""
import hashlib
import json
import pathlib
import zipfile

ROOT = pathlib.Path(__file__).resolve().parents[3]  # repo/
UI = ROOT / "audit" / "ui" / "stage619"
DEPLOYED = UI / "deployed"

JOURNEYS = [
    ("j01", "default_entry", "默认入口落到榜单", "空 hash 打开首页 → #/rankings；一级导航恰好 3 项（榜单/自选/对比），研究与系统为分组"),
    ("j02", "rankings_core", "核心 9 列＋操作列，不含 Sortino/Calmar", "榜单默认视图：代码+名称合并为「基金」列，Sharpe 在风险列组，Sortino/Calmar 不出现；对比/自选两个操作列在任何列组下都可见"),
    ("j03", "rankings_all", "列组=全部字段时原始值与截断标记可见", "切到 all：出现 sortino/calmar 及 sortino_raw/calmar_raw；触顶行带 sup.cap-mark（只由 cap_hit=1 决定）"),
    ("j04", "nav_group", "低频视图收进「研究与系统」", "15 个旧视图全部保留在分组里，深链不变"),
    ("j05", "fund_detail", "详情页 hero 紧凑", "hero 侧栏 4 项，成立日/净值区间/费率/申购状态收进 details.hero-facts"),
    ("j06", "compare", "对比页图表优先", "图表与年度收益在前，15 行指标表折叠进 details.cmp-table"),
    ("j07", "legacy_routes", "旧深链全部可达", "逐个访问旧 hash 路由，视图渲染成功"),
    ("j08", "csv", "CSV 与屏幕同口径", "每个比率后追加「原始值/显示口径/可靠性」三列，导出列数与表头一致"),
    ("j09", "mobile_rankings", "移动端只防回归", "390×844：卡片含收益/最大回撤/Sharpe/申赎，无横向溢出，表格横向滚动限制在容器内"),
    ("j10", "mobile_detail", "移动详情不溢出", "390×844 详情页 scrollWidth == innerWidth"),
]


def sha256(path):
    h = hashlib.sha256()
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def main():
    facts = json.loads((UI / "_tools" / "capture619_facts.json").read_text(encoding="utf-8"))
    routes = json.loads((UI / "route_inventory.json").read_text(encoding="utf-8"))
    matrix = json.loads((UI / "feature_entry_matrix.json").read_text(encoding="utf-8"))
    meta = facts.get("meta") or {}
    jr = facts.get("journeys") or {}

    shots = {s["file"]: s for s in facts.get("shots") or []}
    journeys = []
    for jid, key, title, expectation in JOURNEYS:
        match = [name for name in shots if name.startswith(jid + "_")]
        file = match[0] if match else None
        shot = shots.get(file) or {}
        journeys.append({
            "id": jid,
            "key": key,
            "title": title,
            "expectation": expectation,
            "route": shot.get("route"),
            "viewport": shot.get("viewport"),
            "screenshot": file if (file and (DEPLOYED / file).exists()) else None,
            "observed": jr.get(key),
        })

    index = []
    for path in sorted(DEPLOYED.glob("*.png")):
        shot = shots.get(path.name) or {}
        index.append({
            "file": path.name,
            "bytes": path.stat().st_size,
            "sha256": sha256(path),
            "route": shot.get("route"),
            "note": shot.get("note"),
            "viewport": shot.get("viewport"),
        })

    expected = [j[0] for j in JOURNEYS]
    present = {p.name.split("_")[0] for p in DEPLOYED.glob("*.png")}
    missing = [j for j in expected if j not in present]

    (UI / "user_journeys.json").write_text(json.dumps({
        "stage": "6.19",
        "captured_at": facts.get("captured_at"),
        "base": facts.get("base"),
        "meta": meta,
        "journeys": journeys,
        "count": len(journeys),
    }, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

    (UI / "screenshot_index.json").write_text(json.dumps({
        "stage": "6.19",
        "captured_at": facts.get("captured_at"),
        "base": facts.get("base"),
        "meta": meta,
        "screenshots": index,
        "count": len(index),
        "expected": expected,
        "missing": missing,
    }, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

    as_of = meta.get("as_of") or {}
    checks = routes.get("checks") or {}
    lines = [
        "# Stage 6.19 UI 证据包",
        "",
        "生成时间：%s" % (facts.get("captured_at") or "?"),
        "被测实例：%s" % (facts.get("base") or "?"),
        "",
        "## 实例信息",
        "",
        "| 项 | 值 |",
        "| --- | --- |",
        "| 版本 | %s |" % (meta.get("code_version") or "?"),
        "| 镜像 | %s |" % (meta.get("image") or "?"),
        "| GIT_SHA（采集机工作树） | %s |" % (meta.get("git_sha") or "?"),
        "| 表数量 | %s |" % (meta.get("tables") or "?"),
        "| publication | %s |" % (meta.get("publication_id") or "?"),
        "| generation | %s |" % (meta.get("generation") or "?"),
        "| 覆盖率 | %s%% |" % (meta.get("coverage_pct") or "?"),
        "| 指标日 / 净值日 | %s / %s |" % (as_of.get("metric"), as_of.get("nav")),
        "| 公式契约 | %s |" % (meta.get("formula_contract") or "?"),
        "| 前端 | %s |" % (meta.get("frontend") or "?"),
        "",
        "## 用户旅程（10 条）",
        "",
        "| ID | 旅程 | 路由 | 截图 |",
        "| --- | --- | --- | --- |",
    ]
    for j in journeys:
        lines.append("| %s | %s | %s | %s |" % (j["id"], j["title"], j["route"], j["screenshot"] or "缺失"))
    lines += [
        "",
        "## 路由清单",
        "",
        "视图 %s 个（含详情路由），一级导航 %s 个，分组 %s 个，分组内条目 %s 个。" % (
            routes.get("views_count") or len(routes.get("views") or []),
            routes.get("primary_count"), routes.get("group_count"), routes.get("more_items_count")),
        "默认路由：%s。" % (checks.get("default_route") or "?"),
        "",
        "## 功能入口矩阵",
        "",
        "%d 个功能入口，未绑定证据的：%s。" % (
            len(matrix.get("features") or []),
            ", ".join(matrix.get("unverified") or []) or "无"),
        "",
        "## 文件",
        "",
        "- screenshot_index.json：每张图的字节数、sha256、路由、视口",
        "- user_journeys.json：10 条旅程的断言与实测值",
        "- route_inventory.json：旧视图 → 新导航的映射与保留证明",
        "- feature_entry_matrix.json：功能入口 → 旅程证据",
        "",
        "截图缺失：%s。" % (", ".join(missing) or "无"),
        "",
    ]
    (UI / "README.md").write_text("\n".join(lines), encoding="utf-8")

    zip_path = UI / "ui_screenshots_stage619.zip"
    members = [UI / "README.md", UI / "screenshot_index.json", UI / "user_journeys.json",
               UI / "route_inventory.json", UI / "feature_entry_matrix.json"]
    members += sorted(DEPLOYED.glob("*.png"))
    with zipfile.ZipFile(zip_path, "w", zipfile.ZIP_DEFLATED) as zf:
        for path in members:
            zf.write(path, path.name)
    with zipfile.ZipFile(zip_path) as zf:
        bad = zf.testzip()
        names = zf.namelist()
    print(json.dumps({
        "journeys": len(journeys),
        "screenshots": len(index),
        "missing": missing,
        "zip": str(zip_path.relative_to(ROOT)).replace(chr(92), "/"),
        "zip_bytes": zip_path.stat().st_size,
        "zip_entries": len(names),
        "zip_testzip": "ok" if bad is None else bad,
    }, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
