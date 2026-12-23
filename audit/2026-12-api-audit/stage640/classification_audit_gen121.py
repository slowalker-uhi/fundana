# -*- coding: utf-8 -*-
"""Stage 6.40: Gen121 入选 714 只分类与合同基准一致性只读抽查。"""
import json
import re
import sqlite3

DB = "file:/app/var/db/fundana.db?mode=ro&uri=true"
RUN = "20261222T231153-screen-1e6bb1"

c = sqlite3.connect(DB, timeout=30)
c.row_factory = sqlite3.Row
c.execute("PRAGMA query_only=ON")

rows = [dict(r) for r in c.execute(
    """SELECT s.fcode, i.style_code, f.name, f.type_text, p.benchmark_text,
              st.evidence_json AS style_evidence
       FROM screen_pick s
       JOIN screen_run_input i ON i.run_id=s.run_id AND i.fcode=s.fcode
       LEFT JOIN fund f ON f.fcode=s.fcode
       LEFT JOIN fund_profile p ON p.fcode=s.fcode
       LEFT JOIN fund_style st ON st.fcode=s.fcode
       WHERE s.run_id=? ORDER BY i.style_code, s.fcode""", (RUN,))]
for r in rows:
    try:
        ev = json.loads(r.get("style_evidence") or "{}")
    except (TypeError, ValueError):
        ev = {}
    r["legal_type"] = ev.get("legal_type") or r.get("type_text") or "?"
    r["rule"] = ev.get("rule")
    r["benchmark_style"] = ev.get("benchmark_style")

PAT = {
    "equity": re.compile(r"沪深300|中证800|中证500|中证1000|创业板|科创|上证50|股票"),
    "convertible": re.compile(r"可转|可交换"),
    "credit": re.compile(r"信用"),
    "rate": re.compile(r"国债|政策性|金融债|利率"),
    "index": re.compile(r"指数"),
    "deposit": re.compile(r"定期存款|活期存款"),
}
styles = {}
for r in rows:
    bm = r.get("benchmark_text") or ""
    s = styles.setdefault(r["style_code"], {"n": 0, "benchmark_missing": 0, "kw": {}, "flags": []})
    s["n"] += 1
    if not bm.strip():
        s["benchmark_missing"] += 1
    for k, pat in PAT.items():
        if pat.search(bm):
            s["kw"][k] = s["kw"].get(k, 0) + 1
    if r["style_code"] in ("bond_pure", "bond_rate", "bond_credit", "bond_short") and PAT["equity"].search(bm):
        s["flags"].append({"fcode": r["fcode"], "name": r["name"], "benchmark": bm[:160], "flag": "equity_in_bond_style"})
    if r["style_code"] == "bond_index" and not PAT["index"].search(bm):
        s["flags"].append({"fcode": r["fcode"], "name": r["name"], "benchmark": bm[:160], "flag": "index_style_without_index"})
    if r["style_code"] == "bond_convertible" and not PAT["convertible"].search(bm):
        s["flags"].append({"fcode": r["fcode"], "name": r["name"], "benchmark": bm[:160], "flag": "convertible_style_without_convertible_benchmark"})
    if r["style_code"] == "bond_credit" and not PAT["credit"].search(bm):
        s["flags"].append({"fcode": r["fcode"], "name": r["name"], "benchmark": bm[:160], "flag": "credit_style_without_credit_benchmark"})
    if r["style_code"] == "bond_rate" and not PAT["rate"].search(bm):
        s["flags"].append({"fcode": r["fcode"], "name": r["name"], "benchmark": bm[:160], "flag": "rate_style_without_rate_benchmark"})

out = {
    "stage": "6.40",
    "run_id": RUN,
    "picks": len(rows),
    "benchmark_present": sum(1 for r in rows if (r.get("benchmark_text") or "").strip()),
    "styles": styles,
    "note": "只读抽查：分类样式的合同业绩基准关键词覆盖；flag 仅提示需人工复核，不自动改分类/不改规则。",
}

xtab = {}
review = []
for r in rows:
    st = r["style_code"]
    lt = r["legal_type"]
    xtab.setdefault(st, {})
    xtab[st][lt] = xtab[st].get(lt, 0) + 1
    bm = r.get("benchmark_text") or ""
    if lt == "债券型-混合二级" and st not in ("bond_secondary_enhanced", "bond_convertible"):
        review.append({"fcode": r["fcode"], "name": r["name"], "style_code": st,
                       "legal_type": lt, "rule": r["rule"], "benchmark": bm[:180],
                       "flag": "mixed_secondary_outside_secondary_or_convertible"})
    if st == "bond_rate" and "可转债" in bm:
        review.append({"fcode": r["fcode"], "name": r["name"], "style_code": st,
                       "legal_type": lt, "rule": r["rule"], "benchmark": bm[:180],
                       "flag": "rate_with_convertible_benchmark"})
out["legal_type_xtab"] = xtab
seen = set()
out["review_candidates"] = []
for x in review:
    key = (x["fcode"], x["flag"])
    if key not in seen:
        seen.add(key)
        out["review_candidates"].append(x)
out["note"] = ("只读抽查：714 只合同基准 100% 非空；分类按 style-2026.12.3。"
               "review_candidates 标出法律类型为混合二级却未归入二级/转债，或利率类基准含可转债的样本，"
               "仅提示人工复核；分类修正属于规则/契约变更，本轮不改写 Gen121 publication。")
print(json.dumps(out, ensure_ascii=False, indent=2))
open("/tmp/classification_audit_gen121_result.json", "w", encoding="utf-8").write(
    json.dumps(out, ensure_ascii=False, indent=2))
