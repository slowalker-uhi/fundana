"""汇总恢复演练事实：库结构/行数/迁移台账，与生产只读值对照。"""
import json
import sqlite3
from pathlib import Path

DB = Path(__file__).resolve().parents[4] / "runs" / "drill618" / "var" / "db" / "fundana.db"
OUT = Path(__file__).resolve().parent / "drill_db_facts.json"

conn = sqlite3.connect(str(DB))
conn.row_factory = sqlite3.Row
q = lambda sql, *a: conn.execute(sql, a).fetchone()[0]

facts = {
    "db_bytes": DB.stat().st_size,
    "quick_check": q("PRAGMA quick_check"),
    "tables": q("SELECT COUNT(*) FROM sqlite_master WHERE type='table'"),
    "migrations": q("SELECT COUNT(*) FROM schema_migration"),
    "schema_head": q("SELECT version FROM schema_migration ORDER BY version DESC LIMIT 1"),
    "generation": q("SELECT MAX(generation) FROM publication"),
    "publication": dict(conn.execute(
        "SELECT publication_id, run_id, generation, status, created_at FROM publication"
        " ORDER BY generation DESC LIMIT 1").fetchone()),
    "nav_rows": q("SELECT COUNT(*) FROM fund_nav_daily"),
    "nav_max_date": q("SELECT MAX(nav_date) FROM fund_nav_daily"),
    "funds": q("SELECT COUNT(*) FROM fund"),
    "metric_rows": q("SELECT COUNT(*) FROM fund_metric"),
    "new_tables": {t: q("SELECT COUNT(*) FROM " + t) for t in
                   ("publication_metric_snapshot", "board_quota_shadow", "fund_fee_term",
                    "fund_share_family", "fund_holding_bond_identity", "fund_holding_disclosure")},
    "recovery_point_rows": q("SELECT COUNT(*) FROM recovery_point"),
}
conn.close()
OUT.write_text(json.dumps(facts, ensure_ascii=False, indent=2, default=str) + "\n",
                encoding="utf-8")
print(json.dumps(facts, ensure_ascii=False, indent=2, default=str))
