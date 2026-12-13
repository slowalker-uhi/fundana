"""CI 隔离 fixture 数据库构建器（D-CI-01）。

用途：给 GitHub Actions 的 browser job 提供一份**完全合成**的 SQLite 库，
让 fundana.api.server 能在没有生产数据、没有网络的前提下同源托管 web/ 静态页
并回答 /api/v1/rankings 等接口。

铁律：
* 只写临时目录（默认 build/ci-fixture/fundana.db），绝不指向生产库；
* 数据全部合成（fixture 值），不复制、不推导任何生产净值（AGENTS.md §10.1）；
* 字段集合以迁移后的真实 schema 为准，多余/缺失字段直接报错，避免 fixture 与
  schema 悄悄漂移（漂移会让 browser job 变成"永远绿"的假测试）。

用法：
  python scripts/ci/fixture_db.py --out build/ci-fixture/fundana.db [--json]
"""
from __future__ import annotations

import argparse
import json
import sqlite3
import sys
from datetime import date, timedelta
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
if str(REPO) not in sys.path:
    sys.path.insert(0, str(REPO))

from fundana import db as db_mod            # noqa: E402
from fundana import config as config_mod    # noqa: E402
from fundana.metrics.tail import TAIL_CONTRACT, TAIL_WINDOW_DAYS   # noqa: E402

BUSINESS_DATE = "2026-12-11"
RUN_ID = "ci-fixture-20261211"
PUBLICATION_ID = "ci-fixture-pub-1"
BOARD = "bond_stable"

# (fcode, name, style_code, family_id, buyable_state, buyable_label)
# 代码含 "007" 的正好 3 只 —— 前端搜索用例 q=007 期望 3 行。
FUNDS = [
    ("007001", "短债精选A", "short_duration", "FAM-007", "confirmed_yes", "开放申购"),
    ("007002", "短债精选C", "short_duration", "FAM-007", "confirmed_no", "暂停申购"),
    ("007003", "中短债稳健", "short_duration", "FAM-007B", "unknown", "状态未知"),
    ("004000", "中长期纯债", "medium_duration", "FAM-004", "conflicting", "口径冲突"),
    # 004001 故意不给 fund_buyable_daily 行 —— 前端应显示「未提供」而不是空白/崩溃
    ("004001", "一级债基增利", "primary_enhanced", "FAM-004B", None, None),
]


def _contract() -> str:
    cfg = config_mod.load_config(REPO)
    return str(cfg.get("risk", "formula_contract"))


def _insert(conn: sqlite3.Connection, table: str, rows: list[dict]) -> None:
    cols = [r[1] for r in conn.execute("PRAGMA table_info(%s)" % table)]
    if not cols:
        raise SystemExit("fixture: 表 %s 不存在（schema 漂移？）" % table)
    for row in rows:
        unknown = sorted(set(row) - set(cols))
        if unknown:
            raise SystemExit("fixture: %s 出现 schema 里没有的列 %s" % (table, unknown))
        keys = list(row)
        conn.execute(
            "INSERT OR REPLACE INTO %s(%s) VALUES(%s)"
            % (table, ",".join(keys), ",".join("?" * len(keys))),
            [row[k] for k in keys],
        )


def _business_days(end: str, n: int) -> list[str]:
    d = date.fromisoformat(end)
    out: list[str] = []
    while len(out) < n:
        if d.weekday() < 5:
            out.append(d.isoformat())
        d -= timedelta(days=1)
    return sorted(out)


def build(out_path: Path) -> dict:
    contract = _contract()
    out_path.parent.mkdir(parents=True, exist_ok=True)
    for suffix in ("", "-wal", "-shm"):
        p = Path(str(out_path) + suffix)
        if p.exists():
            p.unlink()

    conn = sqlite3.connect(str(out_path))
    conn.row_factory = sqlite3.Row
    try:
        applied = db_mod.migrate(conn)
        _seed(conn, contract)
        conn.commit()
        counts = {}
        for table in ("fund", "screen_pick", "fund_nav_daily", "fund_metric",
                      "fund_buyable_daily", "publication"):
            counts[table] = conn.execute("SELECT COUNT(*) FROM %s" % table).fetchone()[0]
    finally:
        conn.close()
    return {
        "db": str(out_path),
        "business_date": BUSINESS_DATE,
        "run_id": RUN_ID,
        "board": BOARD,
        "formula_contract": contract,
        "tail_contract": TAIL_CONTRACT,
        "migrations_applied": len(applied),
        "counts": counts,
    }


def _seed(conn: sqlite3.Connection, contract: str) -> None:
    stamp = BUSINESS_DATE + "T18:00:00+08:00"
    nav_dates = _business_days(BUSINESS_DATE, 40)

    _insert(conn, "fund", [
        {
            "fcode": fcode,
            "name": name,
            "type_text": "债券型",
            "type_group": "bond",
            "estab_date": "2018-01-04",
            "company_name": "合成基金公司%d" % (i + 1),
            "fund_status": "active",
            "identity_status": "ok",
            "first_seen_date": "2026-01-05",
            "last_seen_date": BUSINESS_DATE,
            "updated_at": stamp,
        }
        for i, (fcode, name, _style, _fam, _bs, _bl) in enumerate(FUNDS)
    ])

    _insert(conn, "fund_profile", [
        {
            "fcode": fcode,
            "full_name": name + "债券型证券投资基金",
            "asset_scale_billion": round(3.5 + i, 2),
            "asset_scale_src": "fixture",
            "asset_scale_obs": BUSINESS_DATE,
            "share_scale_billion": round(2.8 + i, 2),
            "share_scale_src": "fixture",
            "mgr_fee_pct": 0.3,
            "trust_fee_pct": 0.1,
            "sales_fee_pct": 0.0,
            "recurring_fee_pct": round(0.4 + 0.02 * i, 4),
            "max_sub_fee_pct": 0.0,
            "max_red_fee_pct": 1.5,
            "benchmark_text": "中债综合财富(1-3年)指数",
            "manager_count": 1,
            "manager_career_min_days": 1200,
            "manager_career_max_days": 2600,
            "updated_at": stamp,
        }
        for i, (fcode, name, _style, _fam, _bs, _bl) in enumerate(FUNDS)
    ])

    _insert(conn, "fund_style", [
        {
            "fcode": fcode,
            "style_code": style,
            "confidence": "high",
            "evidence_json": "{}",
            "classifier_version": "fixture-v1",
            "updated_at": stamp,
        }
        for fcode, _name, style, _fam, _bs, _bl in FUNDS
    ])

    _insert(conn, "fund_share_class", [
        {
            "fcode": fcode,
            "family_id": fam,
            "class_letter": fcode[-1] if fcode[-1].isalpha() else "",
            "is_primary": 1 if fcode.endswith("A") or not fcode[-1].isalpha() else 0,
        }
        for fcode, _name, _style, fam, _bs, _bl in FUNDS
    ])

    _insert(conn, "fund_fee_meta", [
        {
            "fcode": fcode,
            "mgr_fee_pct": 0.3,
            "trust_fee_pct": 0.1,
            "sales_fee_pct": 0.0,
            "has_discount": 0,
            "source": "fixture",
            "observed_at": BUSINESS_DATE,
            "redemption_1y_pct": 0.1,
            "redemption_3y_pct": 0.0,
        }
        for fcode, *_ in FUNDS
    ])

    _insert(conn, "fund_fee_tier", [
        {
            "fcode": fcode,
            "kind": "redemption",
            "tier_no": tier_no,
            "days_lo": lo,
            "days_hi": hi,
            "rate_pct": rate,
            "observed_at": BUSINESS_DATE,
        }
        for fcode, *_ in FUNDS
        for tier_no, lo, hi, rate in ((1, 0, 6, 1.5), (2, 7, 29, 0.1), (3, 30, None, 0.0))
    ])

    _insert(conn, "fund_manager_tenure", [
        {
            "fcode": fcode,
            "mgr_id": "MGR-%s" % fcode,
            "mgr_name": "合成经理%d" % (i + 1),
            "start_date": "2021-03-01",
            "end_date": None,
            "days": 1500,
            "is_current": 1,
            "src": "fixture",
        }
        for i, (fcode, *_rest) in enumerate(FUNDS)
    ])

    # ── 净值：40 个工作日，合成平滑曲线（不是任何真实净值） ──
    nav_rows = []
    for i, (fcode, *_rest) in enumerate(FUNDS):
        base = 1.0 + 0.01 * i
        for j, d in enumerate(nav_dates):
            unit = round(base * (1.0 + 0.0004 * j + 0.0002 * i), 6)
            nav_rows.append({
                "fcode": fcode,
                "nav_date": d,
                "unit_nav": unit,
                "acc_nav": round(unit + 0.05 * i, 6),
                "growth_pct": 0.04 if j % 3 else -0.02,
                "nav_source": "fixture",
                "revision_no": 0,
            })
    _insert(conn, "fund_nav_daily", nav_rows)

    # ── 指标：7 个周期全覆盖（榜单 SQL 要 7/30/90/180/365/1095/1825） ──
    metric_rows = []
    for i, (fcode, *_rest) in enumerate(FUNDS):
        for k, period in enumerate((7, 30, 90, 180, 365, 1095, 1825)):
            metric_rows.append({
                "fcode": fcode,
                "period_days": period,
                "formula_contract": contract,
                "end_date": BUSINESS_DATE,
                "n_obs": period,
                "years": round(period / 365.0, 4),
                "total_return_pct": round(1.2 + 0.1 * i + 0.5 * k, 4),
                # *_dec 是小数比率（0.039 = 3.9%），CSV/页面再乘 100 —— fixture 保持同一口径
                "annual_dec": round(0.031 + 0.0015 * i + 0.002 * k, 6),
                "vol_dec": round(0.006 + 0.0005 * i, 6),
                "positive_ratio_pct": round(58.0 + i, 2),
                "mdd_dec": round(-(0.008 + 0.001 * i + 0.0005 * k), 6),
                "sharpe": round(1.4 + 0.05 * i, 4),
                "sortino": round(2.1 + 0.05 * i, 4),
                "calmar_dec": round(3.0 + 0.1 * i, 4),
                "computed_at": stamp,
                "dropped_obs": 0,
                "risk_estimable": 1,
                "return_basis": "fixture",
                "basis_quality": "fixture",
            })
    _insert(conn, "fund_metric", metric_rows)

    _insert(conn, "fund_tail_metric", [
        {
            "fcode": fcode,
            "window_days": TAIL_WINDOW_DAYS,
            "formula_contract": TAIL_CONTRACT,
            "end_date": BUSINESS_DATE,
            "n_obs": 720,
            "mdd_dec": round(-(0.012 + 0.001 * i), 6),
            "worst_rolling90d_pct": round(-(0.7 + 0.05 * i), 4),
            "worst_rolling180d_pct": round(-(0.9 + 0.05 * i), 4),
            "cvar5_dec": round(-(0.003 + 0.0002 * i), 6),
            "worst_day_pct": -0.12,
            "positive_month_ratio_pct": 66.7,
            "months_total": 36,
            "months_positive": 24,
            "max_underwater_obs": 180,
            "ongoing_drawdown": 0,
            "completeness": 0.98,
            "computed_at": stamp,
        }
        for i, (fcode, *_rest) in enumerate(FUNDS)
    ])

    _insert(conn, "fund_metric_comparability", [
        {
            "fcode": fcode,
            "period_days": 365,
            "formula_contract": contract,
            "as_of": BUSINESS_DATE,
            "flags_json": "[]",
            "is_comparable": 1,
            "computed_at": stamp,
        }
        for fcode, *_ in FUNDS
    ])

    _insert(conn, "fund_buyable_daily", [
        {
            "fcode": fcode,
            "business_date": BUSINESS_DATE,
            "purchase_status": state,
            "redemption_status": "open",
            "buyable_state": state,
            "next_open_date": None,
            "min_purchase": "10",
            "fee_pct": "0",
        }
        for fcode, _name, _style, _fam, state, _label in FUNDS
        if state is not None
    ])

    # ── 发布 + 运行 + 榜单 ──
    _insert(conn, "screen_run", [{
        "run_id": RUN_ID,
        "profile": "formal",
        "config_hash": "fixture",
        "code_version": "ci-fixture",
        "formula_contract": contract,
        "screen_contract": "fixture-screen",
        "universe_count": len(FUNDS),
        "base_pass_count": len(FUNDS),
        "formal_count": len(FUNDS),
        "locked_count": 0,
        "published_count": len(FUNDS),
        "status": "committed",
        "created_at": stamp,
        "business_date": BUSINESS_DATE,
        "nav_as_of": BUSINESS_DATE,
        "metric_as_of": BUSINESS_DATE,
        "freshness_json": None,
    }])

    _insert(conn, "publication", [{
        "publication_id": PUBLICATION_ID,
        "run_id": RUN_ID,
        "generation": 1,
        "created_at": stamp,
        "revision_path": "var/reports/ci-fixture/publication.json",
        "manifest_sha256": "0" * 64,
        "status": "committed",
        "screen_contract": "fixture-screen",
        "formula_contract": contract,
        "nav_as_of": BUSINESS_DATE,
        "metric_as_of": BUSINESS_DATE,
    }])

    _insert(conn, "screen_pick", [
        {
            "run_id": RUN_ID,
            "board": BOARD,
            "rank": i + 1,
            "fcode": fcode,
            "formal_score": round(88.0 - i, 2),
            "rank_score": round(90.0 - i, 2),
            "stability_rank": round(1.0 + i, 2),
            "confidence": round(0.95 - 0.01 * i, 4),
        }
        for i, (fcode, *_rest) in enumerate(FUNDS)
    ])

    _insert(conn, "screen_decision", [
        {
            "run_id": RUN_ID,
            "fcode": fcode,
            "layer_reached": "formal",
            "passed": 1,
            "reason_codes_json": "[]",
            "style_code": style,
            "thresholds_json": "{}",
            "scores_json": json.dumps({"long_score": round(80.0 - i, 2)}, ensure_ascii=False),
            "confidence": round(0.95 - 0.01 * i, 4),
            "risk_json": json.dumps({"status": "ok"}, ensure_ascii=False),
            "data_quality_score": round(0.9 - 0.01 * i, 4),
        }
        for i, (fcode, _name, style, _fam, _bs, _bl) in enumerate(FUNDS)
    ])

    _insert(conn, "screen_run_input", [
        {
            "run_id": RUN_ID,
            "fcode": fcode,
            "as_of": BUSINESS_DATE,
            "layer_reached": "formal",
            "passed": 1,
            "reason_codes_json": "[]",
            "style_code": style,
            "style_source": "fixture",
            "identity_status": "ok",
            "estab_date": "2018-01-04",
            "company_name": "合成基金公司%d" % (i + 1),
            "family_id": fam,
            "asset_scale_billion": round(3.5 + i, 2),
            "share_scale_billion": round(2.8 + i, 2),
            "scale_source": "fixture",
            "recurring_fee_pct": round(0.4 + 0.02 * i, 4),
            "max_sub_fee_pct": 0.0,
            "max_red_fee_pct": 1.5,
            "has_discount": 0,
            "fee_source": "fixture",
            "manager_tenure_min_days": 1500,
            "tenure_source": "fixture",
            "effective_days": 2600,
            "lockup_type": "open",
            "buyable_state": state,
            "purchase_status": state,
            "nav_points": len(nav_dates),
            "nav_first_date": nav_dates[0],
            "nav_last_date": nav_dates[-1],
            "freshness_days": 0,
            "gap_max_days": 3,
            "created_at": stamp,
            "redemption_1y_pct": 0.1,
        }
        for i, (fcode, _name, style, fam, state, _bl) in enumerate(FUNDS)
    ])


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="构建 CI 隔离 fixture 数据库")
    ap.add_argument("--out", default=str(REPO / "build" / "ci-fixture" / "fundana.db"))
    ap.add_argument("--json", action="store_true", help="只输出一行 JSON 摘要")
    args = ap.parse_args(argv)
    info = build(Path(args.out).resolve())
    if args.json:
        print(json.dumps(info, ensure_ascii=False))
    else:
        print("fixture DB: %s" % info["db"])
        print("  business_date=%s run=%s board=%s" % (info["business_date"], info["run_id"], info["board"]))
        print("  formula_contract=%s tail=%s" % (info["formula_contract"], info["tail_contract"]))
        print("  migrations=%d counts=%s" % (info["migrations_applied"], info["counts"]))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
