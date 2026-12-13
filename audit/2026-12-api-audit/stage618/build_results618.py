"""生成 source_test_results.json 的 stage618 段（只嵌关键事实，不搬整份证据）。"""
import io
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
SEC = ROOT / "audit" / "2026-12-api-audit" / "stage618"
OUT = ROOT / "audit" / "reports" / "current" / "source_test_results.json"


def load(rel):
    return json.loads((SEC / rel).read_text(encoding="utf-8"))


hold = load("holdings/holdings_check.json")
quota = load("quota/shadow_check.json")
fwd = load("forward/reconcile.json")
fees = load("fees/fees_check.json")
flat = load("cleanup/backup_flatten.json")
restore = load("drill/drill_restore.json")
migrate = load("drill/drill_migrate.json")
dbf = load("drill/drill_db_facts.json")
api = load("drill/drill_api_probe.json")
ui = json.loads((ROOT / "audit" / "ui" / "stage618" / "_tools" / "capture618_facts.json")
                .read_text(encoding="utf-8"))
idx = json.loads((ROOT / "audit" / "ui" / "stage618" / "screenshot_index.json")
                 .read_text(encoding="utf-8"))

hold_summary = {
    "logic_version": hold.get("logic_version"),
    "latest_run": hold.get("latest_run"),
    "blast_radius": hold.get("blast_radius"),
    "conclusion": hold.get("conclusion"),
    "qualified": [{"code": c, **(hold["funds"][c].get("new_logic") or {})}
                  for c in ("009615", "017509") if c in hold.get("funds", {})],
    "insufficient_examples": {c: hold["funds"][c].get("new_logic") for c in
                              ("016662", "003039", "472007") if c in hold.get("funds", {})},
}
quota_summary = {k: quota.get(k) for k in ("publication_id", "generation", "nav_as_of", "universe",
                                           "l9_pass", "published_count", "published_now",
                                           "published_if_decoupled")}
quota_summary["boards"] = [{k: b.get(k) for k in ("board", "cap", "selected", "eligible",
                                                 "shadow_selected", "gained", "held_back_by_cap",
                                                 "blocked_reason")} for b in quota.get("boards", [])]
fwd_summary = {k: fwd.get(k) for k in ("schema", "inventory", "dedupe", "fanout_sources",
                                       "maturity", "input_hash", "research_set")}
fees_summary = {k: fees.get(k) for k in ("fees", "applicability", "share_class",
                                         "duplicate_boards", "short_bond")}

section = {
    "generated_at": "2026-12-13T23:05:00+08:00",
    "task_book": "C:/Users/nick/Downloads/Fundana_Stage_6.18_Complete_Codex_Prompt.md (298 lines)",
    "release": {
        "version": "1.0.30",
        "image": "sha256:bd6c412315363ad7c424d17813d4d58def24d04d5e8c585cb26aa4cda98d8d37",
        "git_sha": "cf7531a",
        "built_by": "github-actions image job (dispatch build_image=true)",
        "other_artifact": {"image": "sha256:1b0012ae4ba4...", "git_sha": "d7f2caf"},
    },
    "ci": {
        "workflow": ".github/workflows/ci.yml",
        "jobs": ["backend", "frontend-static-verified", "browser", "image", "image-verify"],
        "frontend_verdict": "STATIC_ASSET_VERIFIED (no bundler: web/app.js has 0 import/export)",
        "failures": [
            {"run": 49108638450, "cause": "browser_checks.mjs untracked", "fix": "639d7c6"},
            {"run": 49109181848, "cause": "assertion column key fcode vs data-col code", "fix": "8695d60"},
            {"run": 49109972250, "cause": "compare-two timeout: cmp column core:false", "fix": "8695d60"},
            {"run": 49109972250, "cause": "image-verify sha256 written with full path", "fix": "d7f2caf"},
        ],
        "green": [{"run": 49110746162, "commit": "d7f2caf", "duration": "1m9s"},
                  {"run": 49110955705, "note": "dispatch"},
                  {"run": 49112424032, "note": "dispatch + build_image, 2m37s"}],
        "cloud_backend": {"ran": 1936, "skipped": 1, "seconds": 72},
    },
    "regression": {"host": {"ran": 1989, "skipped": 12, "seconds": 219.8},
                   "image": {"ran": 1962, "skipped": 13, "seconds": 246.2}},
    "migrations": {"applied": migrate["applied"], "risk": migrate["risk"],
                   "ledger_backfill": migrate["ledger_backfill"], "tables_after": 96,
                   "schema_head": dbf["schema_head"]},
    "backup_pre_deploy": {"path": "backups/20261213T205521-pre-1.0.30",
                          "total_bytes": 9565038113, "elapsed_s": 1828.9, "valid": True,
                          "includes_raw": True, "quick_check": "ok", "reports_vs_db": True,
                          "nav_rows": 10468775, "funds": 9219,
                          "recovery_point": "9bdfef1c823b55d854c0ff6a79e75ef6",
                          "protected": True},
    "deploy": {"healthz": {"tables": 94, "code_version": "1.0.30"},
               "sqlite_master_tables": 96,
               "publication": {"generation": 102,
                               "publication_id": "414f6da355584fa7be935d61eb20e5ff",
                               "nav_as_of": "2026-12-11", "metric_as_of": "2026-12-11",
                               "coverage_pct": 95.7559},
               "new_tables": dbf["new_tables"]},
    "drill": {"restore": restore, "migrate": migrate, "db_facts": dbf,
              "api": {k: api[k] for k in ("ok_count", "total", "healthz", "publication",
                                          "rankings_rows", "rankings_first", "boards",
                                          "daily_status")},
              "note": "restore_s 1,916.2 全为 Windows bind mount I/O；Stage 6.16 在 Docker 卷上为 477.8"},
    "metric_contract": {
        "probe": "stage618/metric_contract/probe_pub_metric_drift.py",
        "gen102_periods": 365, "picks": 221,
        "identical": 206, "revised_after_publication": 15, "only_current": 0, "only_archived": 0,
        "conclusion": "009605 六期数字是 2026.11.6 → 2026.12.1 契约差，不是发布后漂移；"
                      "180d 0.9095/0.4521 完全一致，其余差 0.01pp 量级",
        "db_wide_gt_0_5pp": {"rows": 57523, "changed": 2},
        "snapshot_table_rows": 0,
    },
    "holdings": hold_summary,
    "quota_shadow": quota_summary,
    "forward": fwd_summary,
    "coverage_decision_b": {
        "rule": "BLOCK_DUE_STRICT=due_strict_obligation_below_97",
        "denominator": "due + (grace_new_fund|unknown_lifecycle) 非 due；不含 estab_future_unverified",
        "as_of_2026_12_11": {"covered": 8295, "denominator": 8625, "needed": 8367,
                             "shortfall": 72, "strict": "blocked",
                             "due_97": {"covered": 8295, "denominator": 8374, "slack": 172},
                             "full_88": {"covered": 8348, "denominator": 8742, "slack": 655}},
        "as_of_2026_12_10": {"covered": 7774, "denominator": 8184, "needed": 7939,
                             "shortfall": 165},
    },
    "calendar": {"official_years": [2026], "missing_years": [2027, 2028], "missing_days": 382,
                 "first_missing": "2027-01-01", "is_trading_day_2027_01_01": True,
                 "ops_health_block": "top-level calendar (not inside blocks)"},
    "fees": fees_summary,
    "backup_layout": {"flattened": flat.get("flattened"), "skipped": flat.get("skipped"),
                      "removed_half_package": flat.get("removed_half_package")},
    "ui": {"meta": ui.get("meta"), "captured_at": ui.get("captured_at"),
           "local_shots": len(idx.get("journeys_local") or []),
           "cloud_shots": len(idx.get("journeys_cloud") or []),
           "cloud_csv": {"bytes": 2124, "sha256_prefix": "735c65b7eb677080",
                         "run": 49112201352},
           "local_download": "canceled (headless save phase), 见 facts.journeys[*].downloads"},
    "cleanup": {"volumes": "66 → 15", "images": "35 → 23", "backups": "125G → 118G",
                "host_free": "385G", "playwright_image_removed": "3.32GB"},
    "git": {"head": "cf7531a", "remote": "slowalker-uhi/fundana", "pushed": True,
            "commits": ["321eb2b", "01a28a1", "8cc0a9d", "d73ed08", "38c48c2", "098072b",
                        "639d7c6", "196eda0", "1eb79fb", "8695d60", "d7f2caf", "cf7531a"]},
    "judgments": {"git": "COMMITTED/PUSHED", "production": "DEPLOYED",
                  "date_integrity": "PARTIAL", "metric_integrity": "PARTIAL",
                  "backup_restore": "PASS", "source_pilot": "PARTIAL",
                  "screening_quality": "RESEARCH_ONLY", "resource_governance": "PASS"},
    "open_findings": ["F-103 PARTIAL", "F-110 PARTIAL", "F-118 PARTIAL", "F-69 PARTIAL",
                      "F-124 OPEN", "F-117 OPEN", "F-129 OPEN", "F-130 OPEN"],
}

doc = json.loads(OUT.read_text(encoding="utf-8"))
doc["stage618"] = section
OUT.write_bytes((json.dumps(doc, ensure_ascii=False, indent=1) + "\n").encode("utf-8"))
print(json.dumps({"keys": len(doc), "bytes": OUT.stat().st_size,
                  "stage618_keys": len(section)}, ensure_ascii=False))
