"""D-120/F-110 生产只读核对（容器内运行，不写库）。

用法：
  docker exec -i fundana-api python - < audit/2026-12-api-audit/stage618/holdings/probe_20_check.py > holdings_check.json

口径说明：
  * 旧结论 = 生产镜像 1.0.29 的 risk_gate.assess（bond_kind 无关键词默认 credit）。
  * 新结论 = fundana/holdings_evidence.py（logic v2.1.0）逐行内联复算：镜像里没有
    新模块，所以 classify_scope / 身份锚 / 最坏情况推断 / 资格规则在这里原样重写，
    数字与单测口径一致（tests/test_stage618_holdings.py）。
  * 全程只读：file:...?mode=ro + uri=True，不建表、不写行。
"""
import json
import re
import sqlite3
from datetime import date, datetime, timedelta, timezone

from fundana import risk_gate as rg
from fundana.screen import thresholds as T
from fundana.disclosure import disclosure_lag_days, period_end

DB = "file:/app/var/db/fundana.db?mode=ro"
AS_OF = "2026-12-13"
LOGIC_VERSION = "holdings_evidence/2.1.0 (inline mirror)"

COMPLETE_RATIO = 0.85
SUSPECT_SUM = 110.0
MAX_AGE_DAYS = 270
CLASSES = ("convertible", "rate", "credit", "other", "unknown")
CAPITAL_WORDS = ("二级资本债", "二级资本", "二级", "永续债", "资本债")
RATE_WORDS = ("国债", "地方政府债", "地方债", "政金债", "国开", "农发", "进出口", "口行",
              "政策性金融债")
FORM_WORDS = ("中期票据", "短期融资券", "超短期融资券", "企业债", "公司债", "次级债")
FORM_PAT = re.compile(r"(MTN|PPN|SCP|CP)\d", re.I)
CONV_PAT = re.compile(r"转\d|转债")

# 0072 迁移的 4 条 unknown 种子（生产尚未应用 0072，这里按种子内容复算）
AUDIT_SEEDS = {
    ("180310", "18进出10"): {"candidate_issuer": "中国进出口银行",
                            "candidate_basis": "发行人口径：中国进出口银行（政策性金融债）"},
    ("260308", "26进出08"): {"candidate_issuer": "中国进出口银行",
                            "candidate_basis": "发行人口径：中国进出口银行（政策性金融债）"},
    ("230310.IB", "23进出10"): {"candidate_issuer": "中国进出口银行",
                               "candidate_basis": "发行人口径：中国进出口银行（政策性金融债）"},
    ("019789", "25特国06"): {"candidate_issuer": "中国政府（特别国债）",
                            "candidate_basis": "名称含特国二字，指向特别国债，待登记确认"},
}

# 任务书 §6 的 6 组 11 只基金与 12-12 事件前的旧口径（历史记录，仅作对照）
AUDIT_BEFORE = {
    "016662": {"items": 14, "sum_pct": 71.40, "conclusion": "PURE_CONVERTIBLE_BLOCK 拦截"},
    "003039": {"items": 14, "sum_pct": 167.14, "conclusion": "top10 138% 拦截"},
    "009309": {"items": 16, "sum_pct": 55.10, "conclusion": "block:top1"},
    "009310": {"items": 16, "sum_pct": 55.10, "conclusion": "block:top1"},
    "019715": {"items": 47, "sum_pct": 64.83, "conclusion": "block:top1"},
    "019716": {"items": 47, "sum_pct": 64.83, "conclusion": "block:top1"},
    "007429": {"items": 40, "sum_pct": 45.82, "conclusion": "ok（状态未变）"},
    "007430": {"items": 40, "sum_pct": 45.82, "conclusion": "ok（状态未变）"},
    "472007": {"items": 10, "sum_pct": 83.46, "conclusion": "watch→ok，排名未变"},
}
FUNDS = ["016662", "003039", "009309", "009310", "019715", "019716",
         "007429", "007430", "472007"]


def anchor(name):
    name = str(name or "")
    if CONV_PAT.search(name):
        return "convertible"
    if any(w in name for w in CAPITAL_WORDS):
        return "credit"
    if any(w in name for w in FORM_WORDS) or FORM_PAT.search(name):
        return "credit"
    if any(w in name for w in RATE_WORDS):
        return "rate"
    return None


def resolve(code, name, has_table):
    if has_table:
        row = conn.execute(
            "SELECT * FROM fund_holding_bond_identity WHERE bond_code=? AND bond_name=?",
            (code, name)).fetchone()
        if row is not None:
            d = dict(row)
            if d.get("identity_state") == "resolved" and d.get("bond_type"):
                return {"state": "resolved", "bond_type": d["bond_type"],
                        "source": d.get("source")}
            return {"state": "unknown", "bond_type": None,
                    "candidate_issuer": d.get("candidate_issuer"),
                    "source": d.get("source")}
    seed = AUDIT_SEEDS.get((str(code or ""), str(name or "")))
    if seed:
        return {"state": "unknown", "bond_type": None, "source": "audit_seed_pending_0072",
                "candidate_issuer": seed["candidate_issuer"]}
    a = anchor(name)
    if a:
        return {"state": "derived", "bond_type": a, "source": "name_keyword"}
    return {"state": "unknown", "bond_type": None, "source": None}


def row_kind(code, name, stored, has_table):
    info = resolve(code, name, has_table)
    if info["state"] in ("resolved", "derived") and info.get("bond_type"):
        return str(info["bond_type"])
    if info["state"] == "unknown":
        return "unknown"
    return stored or "other"


def depth_from_rows(n):
    n = int(n or 0)
    if n <= 0:
        return "unknown"
    if n <= 5:
        return "top5"
    if n <= 10:
        return "top10"
    return "partial_deep"


def classify_scope(n, s, alloc):
    if not n or s is None:
        return "unknown", "no_rows"
    if s > SUSPECT_SUM:
        return "suspect_sum", "sum=%.2f>110" % s
    if alloc and alloc > 0:
        ratio = s / alloc
        if ratio >= COMPLETE_RATIO:
            return "full", "sum/alloc=%.3f" % ratio
        return depth_from_rows(n), "sum/alloc=%.3f,rows=%d" % (ratio, n)
    if n > 5 and s >= 90.0:
        return "full", "rows=%d,sum=%.2f" % (n, s)
    return "unknown", "no_alloc,rows=%d" % n


def limits_for(style):
    # 必须与 fundana/screen/engine.py:_holdings_limits 逐条一致：
    # 利率/指数（rg.RATE_LIKE_STYLES，不含 bond_short）只查集中度；
    # 增强债（T.ENHANCED_STYLES）用 ENH_*；其余纯债用 PURE_*。
    if style in rg.RATE_LIKE_STYLES:
        return {"convertible_block": float("inf"), "credit_issuer_block": float("inf"),
                "credit_top3_block": float("inf"),
                "top1_block": rg.RATE_TOP1_BLOCK, "top10_block": rg.RATE_TOP10_BLOCK}
    if style in T.ENHANCED_STYLES:
        return {"convertible_block": rg.ENH_CONVERTIBLE_BLOCK,
                "credit_issuer_block": rg.ENH_CREDIT_ISSUER_BLOCK,
                "credit_top3_block": float("inf"),
                "top1_block": rg.ENH_TOP1_BLOCK, "top10_block": rg.ENH_TOP10_BLOCK}
    return {"convertible_block": rg.PURE_CONVERTIBLE_BLOCK,
            "credit_issuer_block": rg.PURE_CREDIT_ISSUER_BLOCK,
            "credit_top3_block": rg.PURE_CREDIT_TOP3_BLOCK,
            "top1_block": rg.PURE_TOP1_BLOCK, "top10_block": rg.PURE_TOP10_BLOCK}


def alloc_of(code):
    try:
        return rg._alloc(conn, code, AS_OF).get("bond_pct")
    except Exception:
        return None


def usable_periods(code):
    rows = conn.execute(
        "SELECT report_period, COUNT(*) n, SUM(pct_nav) s FROM fund_holding_bond"
        " WHERE fcode=? GROUP BY report_period", (code,)).fetchall()
    out = []
    for r in rows:
        end = period_end(r["report_period"])
        if end is None:
            continue
        lag = disclosure_lag_days(r["report_period"])
        if (end.toordinal() + lag) > date.fromisoformat(AS_OF).toordinal():
            continue
        age = (date.fromisoformat(AS_OF) - end).days
        if age > MAX_AGE_DAYS:
            continue
        out.append({"report_period": r["report_period"], "period_end": end.isoformat(),
                    "age_days": age, "n": int(r["n"]), "s": r["s"]})
    out.sort(key=lambda x: x["period_end"], reverse=True)
    return out


def period_rows(code, period):
    return [{"code": r["bond_code"], "name": r["bond_name"], "stored": r["bond_class"],
             "pct": float(r["pct_nav"])}
            for r in conn.execute(
                "SELECT bond_code, bond_name, bond_class, pct_nav FROM fund_holding_bond"
                " WHERE fcode=? AND report_period=? AND pct_nav IS NOT NULL",
                (code, period)).fetchall()]


def new_view(code, style, has_identity):
    periods = usable_periods(code)
    alloc = alloc_of(code)
    if not periods:
        return {"available": False, "reasons": ["no_holdings"], "qualified": False,
                "holdings_scope": None, "holdings_evidence_quality": "insufficient"}
    for p in periods:
        p["scope"], p["basis"] = classify_scope(p["n"], p["s"], alloc)
    cur = periods[0]
    rows = period_rows(code, cur["report_period"])
    sums = dict.fromkeys(CLASSES, 0.0)
    items = []
    unknown_pct = 0.0
    for r in rows:
        k = row_kind(r["code"], r["name"], r["stored"], has_identity)
        sums[k] = sums.get(k, 0.0) + r["pct"]
        info = resolve(r["code"], r["name"], has_identity)
        if info["state"] == "unknown":
            unknown_pct += r["pct"]
        items.append({"bond_code": r["code"], "bond_name": r["name"],
                      "pct": round(r["pct"], 4), "stored_class": r["stored"],
                      "kind": k, "identity_state": info["state"],
                      "candidate_issuer": info.get("candidate_issuer")})
    lim = limits_for(style)
    reasons = []
    if cur["scope"] != "full":
        reasons.append("scope_%s" % cur["scope"])
    # 生产台账 0 行 → version_state=unversioned，不算 mismatch
    worst = []
    if unknown_pct > 0:
        conv = sums.get("convertible", 0.0)
        credit = sums.get("credit", 0.0)
        if conv <= lim["convertible_block"] and conv + unknown_pct > lim["convertible_block"]:
            worst.append("convertible")
        if credit <= lim["credit_issuer_block"] and credit + unknown_pct > lim["credit_issuer_block"]:
            worst.append("credit_issuer")
        if credit <= lim["credit_top3_block"] and credit + unknown_pct > lim["credit_top3_block"]:
            worst.append("credit_top3")
        if worst:
            reasons.append("insufficient_identity")
    identity_state = "insufficient_identity" if "insufficient_identity" in reasons else (
        "resolved" if unknown_pct <= 0 else "bounded_unknown")
    coverage = round(cur["s"] * 100.0 / alloc, 4) if alloc else None
    quality = "insufficient" if reasons else (
        "limited" if (coverage is not None and coverage < 95.0
                      or identity_state == "bounded_unknown") else "qualified")
    src = conn.execute(
        "SELECT MAX(observed_at) FROM src_zqcc_holding WHERE code=? AND report_period=?",
        (code, cur["report_period"])).fetchone()
    return {
        "available": True,
        "report_period": cur["report_period"],
        "period_end": cur["period_end"],
        "age_days": cur["age_days"],
        "items_count": cur["n"],
        "sum_pct": round(cur["s"], 2),
        "bond_alloc_pct": alloc,
        "coverage_pct": coverage,
        "scope": cur["scope"],
        "scope_basis": cur["basis"],
        "version": 0,
        "version_state": "unversioned",
        "available_at": src[0] if src and src[0] else None,
        "identity_state": identity_state,
        "identity_unknown_pct": round(unknown_pct, 4),
        "identity_items": items,
        "classes": {k: round(v, 4) for k, v in sums.items()},
        "worst_case_dims": worst,
        "qualified": not reasons,
        "reasons": reasons,
        "holdings_scope": cur["scope"],
        "holdings_coverage_pct": coverage,
        "holdings_identity_state": identity_state,
        "holdings_evidence_quality": quality,
        "label": ("持仓证据不足（%s）" % "、".join(reasons)) if reasons else "持仓证据完整",
    }


conn = sqlite3.connect(DB, uri=True)
conn.row_factory = sqlite3.Row


def has_table(name):
    return conn.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name=?",
                        (name,)).fetchone() is not None


def has_col(table, col):
    return any(r[1] == col for r in conn.execute("PRAGMA table_info(%s)" % table).fetchall())


has_identity = has_table("fund_holding_bond_identity")
ledger_rows = conn.execute("SELECT COUNT(*) FROM fund_holding_disclosure").fetchone()[0] \
    if has_table("fund_holding_disclosure") else None
version_rows = conn.execute("SELECT COUNT(*) FROM fund_holding_disclosure_version").fetchone()[0] \
    if has_table("fund_holding_disclosure_version") else None
run = conn.execute(
    "SELECT run_id, business_date, universe_count, base_pass_count, l9_pass_count,"
    " published_count FROM screen_run ORDER BY created_at DESC LIMIT 1").fetchone()
styles = {}
if run is not None:
    for r in conn.execute("SELECT fcode, style_code FROM screen_decision WHERE run_id=?",
                          (run["run_id"],)).fetchall():
        styles[r["fcode"]] = r["style_code"]

out = {
    "generated_at": datetime.now(timezone(timedelta(hours=8))).isoformat(timespec="seconds"),
    "as_of": AS_OF,
    "db": "/app/var/db/fundana.db (mode=ro)",
    "logic_version": LOGIC_VERSION,
    "schema_state": {
        "ledger_rows": ledger_rows,
        "version_rows": version_rows,
        "disclosure_has_scope_class": has_col("fund_holding_disclosure", "scope_class"),
        "identity_table": has_identity,
        "migration_0072_applied": bool(has_col("fund_holding_disclosure", "scope_class")
                                       and has_identity),
    },
    "latest_run": dict(run) if run is not None else None,
    "funds": {},
}

for code in FUNDS:
    name_row = conn.execute("SELECT name FROM fund WHERE fcode=?", (code,)).fetchone()
    style = styles.get(code) or "bond_pure"
    hr = rg.holdings_risk(conn, code, AS_OF)
    try:
        old = rg.assess(conn, code, style, AS_OF,
                        name=name_row[0] if name_row else None)["summary"]
    except Exception as exc:                      # noqa: BLE001
        old = {"status": "error", "error": "%s: %s" % (type(exc).__name__, exc)}
    nv = new_view(code, style, has_identity)
    out["funds"][code] = {
        "name": name_row[0] if name_row else None,
        "style": style,
        "audit_before_1212": AUDIT_BEFORE.get(code),
        "old_logic": {
            "holdings_scope": hr.get("scope"),
            "report_period": hr.get("report_period"),
            "items_count": hr.get("n_holdings"),
            "sum_pct": hr.get("sum_pct"),
            "top1_pct": hr.get("top1_pct"),
            "top10_pct": hr.get("top10_pct"),
            "credit_pct": hr.get("credit_pct"),
            "credit_issuer_top_pct": hr.get("credit_issuer_top_pct"),
            "convertible_pct": hr.get("convertible_pct"),
            "rate_pct": hr.get("rate_pct"),
            "certified_absence": hr.get("certified_absence"),
            "assess_blocked": old.get("blocked"),
            "assess_blocked_flags": old.get("blocked_flags"),
            "assess_watch_flags": old.get("watch_flags"),
            "conclusion": ("block" if old.get("blocked") else
                           ("watch" if old.get("watch") else "pass")),
        },
        "new_logic": nv,
    }

# 影响面：当前 run 的候选域里，新逻辑会让多少只从"通过"变"证据不足"
blast = {"universe": 0, "old_pass": 0, "new_pass": 0, "insufficient": 0,
         "by_reason": {}, "by_scope": {}, "examples": []}
if run is not None:
    passed = [r["fcode"] for r in conn.execute(
        "SELECT fcode FROM screen_decision WHERE run_id=? AND passed=1",
        (run["run_id"],)).fetchall()]
    blast["universe"] = conn.execute(
        "SELECT COUNT(*) FROM screen_decision WHERE run_id=?", (run["run_id"],)).fetchone()[0]
    blast["old_pass"] = len(passed)
    for code in passed:
        nv = new_view(code, styles.get(code) or "bond_pure", has_identity)
        if nv.get("qualified"):
            blast["new_pass"] += 1
            blast.setdefault("qualified", []).append(
                {"fcode": code, "style": styles.get(code),
                 "scope": nv.get("holdings_scope"), "sum_pct": nv.get("sum_pct")})
        else:
            blast["insufficient"] += 1
            for rsn in nv.get("reasons") or ["no_holdings"]:
                blast["by_reason"][rsn] = blast["by_reason"].get(rsn, 0) + 1
            sc = nv.get("holdings_scope") or "none"
            blast["by_scope"][sc] = blast["by_scope"].get(sc, 0) + 1
            if len(blast["examples"]) < 25:
                blast["examples"].append({"fcode": code, "style": styles.get(code),
                                          "scope": nv.get("holdings_scope"),
                                          "items": nv.get("items_count"),
                                          "sum_pct": nv.get("sum_pct"),
                                          "reasons": nv.get("reasons")})
out["blast_radius"] = blast
out["conclusion"] = {
    "note": "旧结论来自镜像 risk_gate.assess；新结论来自内联复算的新口径。"
            "生产库未应用 0072（ledger 0 行、无 identity 表），因此 version_state 一律"
            " unversioned、身份只看名称锚与审计种子。",
}
print(json.dumps(out, ensure_ascii=False, indent=1, default=str))
