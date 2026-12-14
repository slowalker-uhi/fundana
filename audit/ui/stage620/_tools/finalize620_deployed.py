# -*- coding: utf-8 -*-
"""Stage 6.20 收尾：CSV 校验 -> facts -> README -> ZIP -> sha256。
只读 8091 的既有响应转储（%TEMP%），产物全部落在 audit/ui/stage620/。"""
import csv, hashlib, io, json, os, tempfile, zipfile
from datetime import datetime

ROOT = os.path.join("audit", "ui", "stage620", "deployed")
TOOLS = os.path.join(ROOT, "_tools")
RAW = os.path.join(TOOLS, "_facts_raw.json")
BT = chr(96)   # 反引号，避免与模板字符串冲突

def sha256(path):
    h = hashlib.sha256()
    with open(path, "rb") as fh:
        for chunk in iter(lambda: fh.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()

with io.open(RAW, encoding="utf-8") as fh:
    facts = json.load(fh)

# 1. CSV：用标准库 csv 解析真实响应（文件在 %TEMP%，不进仓库）
csv_tmp = facts["meta"].get("csv_tmp") or os.path.join(tempfile.gettempdir(), "fundana_rankings_stage620.csv")
a9 = facts["assertions"]["a9_csv"]
with io.open(csv_tmp, encoding="utf-8-sig", newline="") as fh:
    rows = list(csv.reader(fh))
header = rows[0] if rows else []
body = [r for r in rows[1:] if any((c or "").strip() for c in r)]
dups = sorted({h for h in header if header.count(h) > 1})
pct_fields = [h for h in header if "(%)" in h]
widths = sorted({len(r) for r in body})
a9["csv"].update({
    "header_cells": len(header),
    "header_sample": header[:8],
    "data_rows": len(body),
    "row_widths": widths,
    "duplicate_headers": dups,
    "pct_headers_with_unit": len(pct_fields),
    "pct_header_sample": pct_fields[:6],
})
rows_on_screen = facts["assertions"]["a2_1440_rankings"]["table"]["rows"]
a9["pass"] = bool(
    a9["csv"]["status"] == 200 and body and not dups and pct_fields
    and widths == [len(header)] and len(body) == rows_on_screen
)
a9["expect"] = "CSV 200；表头无重复；百分比列带 (%%)；每行列数一致；行数 == 屏幕行数(%d)" % rows_on_screen

facts["all_pass"] = all(v.get("pass") is True for v in facts["assertions"].values())
facts["meta"]["facts_note"] = ("ZIP 内的 facts 先于 ZIP 生成；磁盘副本额外记录 meta.artifact.zip_sha256"
                              "（ZIP 自身哈希只能在打包后算出），其余字段完全一致。")

facts_path = os.path.join(ROOT, "capture620_facts.json")
def dump(path):
    with io.open(path, "w", encoding="utf-8") as fh:
        json.dump(facts, fh, ensure_ascii=False, indent=1)
        fh.write("\n")
dump(facts_path)

# 2. README
def yn(v):
    return "PASS" if v is True else "FAIL"

notes = {
    "a1_1280_rankings": "顶栏只显示 3 个入口 + 「研究与系统」按钮；面板 hidden（可见链接数=3）",
    "a2_1440_rankings": "可见链接=3；表头 10 个数据列（含新增 scale 家族规模）；首屏 14 行",
    "a2b_column_menu": "列组下拉 4 项，首项文案「核心 10 列」；headless 截不到原生 select 弹层，临时把 #col-group 设 size=6 渲染成 listbox",
    "a3_navmore_open": "展开后可见链接=15（3+12），研究 6 + 系统 6 全部 rect 非零；aria-expanded=true",
    "a4_navmore_closed": "Esc 后面板 hidden+inert、12 项 rect=0、Tab 4 次进不去、programmatic focus 无效",
    "a5_fund_detail": "首屏 h1 = 汇添富利率债 + 472007；kicker 含类型与公司；hero 高度在 facts",
    "a6_compare_default": "默认口径=复投累计（含分红再投）：legend +10.24% / +7.65%，aria/图注/页脚均写明口径",
    "a6b_compare_basis_unit": "切到价格路径：legend +2.33% / +7.05%，aria 写明不含分红",
    "a7_mobile": "390×844：scrollWidth==390，按钮可见可点，展开后 12 项全部可见",
    "a8_watchlist": "我的自选页只读渲染，h1=我的自选，顶栏仍是 3 个入口",
}
L = []
L.append("# Stage 6.20 生产 UI 取证（fundana:1.0.32 容器，a1-a8 + a2b/a6b）")
L.append("")
L.append("截图由 %s_tools/capture620_deployed.mjs%s（headless Chrome + CDP）直接抓取生产容器 "
         "%shttp://127.0.0.1:8091/%s（同源 %sweb/%s + 只读 GET API，1.0.32）生成；不写库、不改容器。"
         % (BT, BT, BT, BT, BT, BT))
L.append("")
L.append("断言原始数据见 %scapture620_facts.json%s（UTF-8，键英文、值可中文）。" % (BT, BT))
L.append("")
L.append("## 文件与断言")
L.append("")
L.append("| 截图 | 视口 | 路由 | 断言 | 结果 |")
L.append("|---|---|---|---|---|")
for shot in facts["shots"]:
    base = shot["file"].split("_", 1)[0]
    akey = next((k for k in facts["assertions"] if k.startswith(base)), None)
    res = yn(facts["assertions"][akey]["pass"]) if akey else "-"
    vp = "×".join(str(x) for x in shot["viewport"])
    L.append("| %s%s%s | %s | %s%s%s | %s | %s |" % (BT, shot["file"], BT, vp, BT, shot["route"], BT, notes.get(akey, ""), res))
L.append("")
L.append("## 对比口径（a6 / a6b 的数字来源）")
L.append("")
L.append("- 曲线序列：%sGET /api/v1/funds/<code>/nav/rows%s（nav_date / unit_nav / acc_nav / growth_pct）。" % (BT, BT))
L.append("- 复投累计：逐日 growth_pct 链式复利，缺失日按 1 + Δacc/unit_prev 补齐 → 与 metrics[1095].total_return_pct 同源。")
L.append("- 472007：复投 +10.24% / 累计净值 +8.82% / 价格路径 +2.33%；013492：+7.65% / +7.05% / +7.05%（无分红）。")
L.append("- 旧页只画价格路径却与 365 天年化并列，是三套口径混用；现在默认复投累计，三行并列且互不相减。")
L.append("")
L.append("## CSV 校验（a9，不在截图里）")
L.append("")
L.append("- CSV 内容只写 %TEMP%，不进仓库；用标准库 csv 解析，结果见 facts 的 assertions.a9_csv。")
L.append("- 断言：HTTP 200、表头无重复、百分比列带 (%)、每行列数一致、行数等于屏幕行数。")
L.append("")
L.append("## 未做")
L.append("")
L.append("- 自选工作台（分组、批量操作、拖拽排序）属于后续阶段；本阶段只保证只读渲染与导航一致。")
L.append("- 列组菜单是原生 select，headless 无法截取系统弹层，用 listbox 形态截图说明选项；真实浏览器交互不变。")
readme_path = os.path.join(ROOT, "README.md")
with io.open(readme_path, "w", encoding="utf-8") as fh:
    fh.write("\n".join(L) + "\n")

# 3. ZIP
zip_path = os.path.join(ROOT, "ui_screenshots_stage620_deployed.zip")
pngs = sorted(os.path.join(ROOT, f) for f in os.listdir(ROOT) if f.lower().endswith(".png"))
with zipfile.ZipFile(zip_path, "w", zipfile.ZIP_DEFLATED) as z:
    for p in pngs:
        z.write(p, os.path.basename(p))
    z.write(facts_path, "capture620_facts.json")
    z.write(readme_path, "README.md")
zip_sha = sha256(zip_path)
zip_bytes = os.path.getsize(zip_path)

# 4. sha256 台账
pngs_sha = {os.path.basename(p): sha256(p) for p in pngs}
facts["meta"].setdefault("artifact", {})
facts["meta"]["artifact"].update({
    "zip": os.path.basename(zip_path),
    "zip_sha256": zip_sha,
    "zip_bytes": zip_bytes,
    "zip_members": len(pngs) + 2,
    "facts_sha256": sha256(facts_path),
    "readme_sha256": sha256(readme_path),
    "png_sha256": pngs_sha,
    "built_at": datetime.now().isoformat(timespec="seconds"),
})
dump(facts_path)

sums = ["%s  %s" % (pngs_sha[os.path.basename(p)], os.path.basename(p)) for p in pngs]
sums.append("%s  capture620_facts.json" % sha256(facts_path))
sums.append("%s  README.md" % sha256(readme_path))
sums.append("%s  ui_screenshots_stage620_deployed.zip" % zip_sha)
with io.open(os.path.join(ROOT, "SHA256SUMS.txt"), "w", encoding="utf-8") as fh:
    fh.write("\n".join(sums) + "\n")

print(json.dumps({
    "all_pass": facts["all_pass"],
    "assertions": {k: v["pass"] for k, v in facts["assertions"].items()},
    "csv_rows": a9["csv"]["data_rows"],
    "zip_sha256": zip_sha,
    "zip_bytes": zip_bytes,
    "shots": len(pngs),
}, ensure_ascii=False, indent=1))
