import json, pathlib, datetime

B = pathlib.Path("audit/2026-12-api-audit/stage620")
R = pathlib.Path("audit/reports/source_test_results.json")

def load(p):
    return json.loads(pathlib.Path(p).read_text(encoding="utf-8"))

ratio = load(B / "ratio_study_result.json")
ref = load(B / "refcalc200_result.json")
d132 = load(B / "d132_result.json")
d133 = load(B / "d133_result.json")
d134 = load(B / "d134_result.json")
split = load(B / "_split_impact.json")
facts_local = load("audit/ui/stage620/capture620_facts.json")
facts_prod = load("audit/ui/stage620/deployed/capture620_facts.json")

def facts_brief(f):
    return {
        "stage": f["stage"],
        "served_from": f["served_from"],
        "captured_at": f["captured_at"],
        "all_pass": f["all_pass"],
        "assertions": {k: v.get("pass") for k, v in f["assertions"].items()},
        "shots": [{"file": s["file"], "viewport": s["viewport"], "route": s["route"]} for s in f["shots"]],
        "artifact": f["meta"].get("artifact", {}),
    }

stage = {
    "stage": "6.20",
    "generated_at": datetime.datetime.now().astimezone().isoformat(timespec="seconds"),
    "scope": {
        "task_source": "Fundana_Stage_6.20_Complete_Codex_Prompt.md（用户上传，261 行；§10/§11 缺失）",
        "p0_ratio": "F-131/F-144 中间量真实填充 + 独立复算 200 只 + A/B/C/D 四候选真实跑",
        "p0_ui": "桌面三入口 / 主榜任务化 / 自选工作台 / 对比三口径 / 详情首屏身份",
        "d132": "publication_metric_snapshot 1,547 行来源核验",
        "d122_d123": "strict 覆盖率语义统一 + 三态日历",
        "d133": "份额族合并可行性",
        "d134": "历史费率条款回填首批 200 只",
    },
    "environment": {
        "repo": "C:/Users/nick/Documents/fund/fund",
        "branch": "main",
        "head_before": "c8cd351",
        "head_after": "6f5627e79bbdef02d5e9698024f5e2312671c140",
        "tag": "v1.0.32 -> 4a9c19a226966ba7c418f622185ef3c60d3b8992",
        "image": "fundana:1.0.32",
        "image_id": "sha256:67f098f2cddee69e23320fed38c076be4982b7c10bef4e61a5d7eb0d305d57ee",
        "schema": "0077（77 迁移 / 94 表，本轮无新迁移）",
        "publication": "414f6da355584fa7be935d61eb20e5ff（gen 102，nav/metric 2026-12-11）",
    },
    "tests": {
        "host": {"ran": 2062, "skipped": 12, "result": "OK", "elapsed_s": 251.478, "log": ".tmp/tests620c.log"},
        "github_actions_backend": {"ran": 2062, "skipped": 1, "result": "OK", "elapsed_s": 90.872, "run": 49199666828},
        "related_suite": {"ran": 82, "result": "OK"},
        "new_tests": ["tests/test_stage620_d122.py（12 项）", "tests/test_stage620_fund_identity.py（3 项）"],
        "note": "宿主 skip 12 与云端 skip 1 的差异沿用既有口径（.github/ 与镜像形状相关），不是丢测试。",
    },
    "ratio_middle_fill": {
        "command": "docker exec -i fundana-api python -m fundana metrics --as-of 2026-12-11",
        "elapsed_s": 118.7,
        "before": {"rows": 76032, "funds": 8448, "four_columns_null_pct": 100.0},
        "after": {"rows": 80055, "funds": 8895, "four_columns_null": 22475, "four_columns_non_null": 57580, "downside_dev_zero_rows": 6002},
        "identity_check": {"rows": 20000, "violations": 0, "expr": "raw_sortino == (annual_dec - mar_annual) / downside_dev_dec"},
        "dry_run_diff": {"funds": 30, "max_abs_diff": 0.0, "fields": ["annual", "vol", "mdd", "sharpe", "sortino", "calmar"]},
        "cap_symmetry": {"rows_cap_hit_value_not_10": 93, "all_are_minus_10": True, "example": "000736 7 日 raw -10.0269"},
        "null_distribution": {"365": 1510, "1095": 3795, "1825": 5439, "note": "全部落在窗口证据不足行"},
    },
    "cap_study": {
        "pool": ratio["study"],
        "fidelity": ratio["fidelity"],
        "cap_effect": ratio["cap_effect"],
        "short_style": ratio["short_style"],
        "coverage": ratio["coverage"],
        "candidates": {
            "A": "现行：Sortino/Calmar 按 ±10 截断后进评分（复现生产 rank_score）",
            "B": "消融：去掉 Sortino 与 Calmar，只用未截断指标",
            "C": "替代：直接下行风险 / MDD / 亏损频率",
            "D": "可靠性筛选后，在同风格内用未截断值分位",
        },
        "impact": ratio["impact"],
        "boards": ratio["boards"],
    },
    "refcalc200": {
        "summary": ref["summary"],
        "attribution": ref["attribution"],
        "conclusion": ref["conclusion"],
        "split_impact": split,
        "artifacts": ["refcalc200.py", "refcalc200_result.json", "refcalc200_findings.md"],
    },
    "snapshot_d132": {
        "verdict": d132["summary"]["verdict"],
        "one_line": d132["summary"]["one_line"],
        "write_path": d132["summary"]["write_path"],
        "evidence": d132["summary"].get("evidence"),
        "artifacts": ["d132_probe.py", "d132_result.json", "d132_findings.md"],
    },
    "calendar_d122": {
        "decision": "D-122 strict 分母 = 真实到期义务 + 未知生命周期（不含 grace_new_fund），门槛 97%；D-123 无官方年表年份返回 calendar_unknown_year 并阻断放行",
        "code": ["fundana/cn_calendar.py:99-115 三态", "fundana/ops_health.py:678-705 _expected_business_day", "fundana/ops_health.py:845-862 _coverage_semantics", "fundana/coverage_policy.py:499-516 / :722-733", "fundana/health.py:80-86", "fundana/universe.py:12-13 / :342-348"],
        "tests": "tests/test_stage620_d122.py 12 项 OK",
        "production": {
            "health_daily_business_state": "blocked",
            "consecutive_blocked_windows": 3,
            "reasons": ["no_new_effective_date"],
            "calendar": {"official_years": [2026], "missing_years": [2027, 2028], "missing_days": 383, "first_missing": "2027-01-01", "gate_effect": "blocked: calendar_unknown_year"},
            "new_keys_present": ["expected_business_date_state", "coverage_semantics", "min_coverage_basis", "calendar_unknown"],
        },
    },
    "shares_d133": {
        "verdict": d133["verdict"],
        "inventory": {k: d133["inventory"][k] for k in ("as_of_nav", "fund_rows", "fund_family_rows", "singleton_families", "singleton_share_pct", "multi_member_families", "size_distribution", "class_letter_counts")},
        "full_scan": {k: d133["full_scan"][k] for k in ("scanned_families", "scanned_members", "pairs", "families_assessed", "families_no_data", "fam_fail_unit", "fam_fail_growth", "pairs_fail_growth_and_gap", "families_with_quality_flag", "members_with_quality_flag", "flag_counts", "mgr_fee_conflict_families", "fam_divergent", "fam_same_fee_diff_letter")},
        "impact": d133["impact"],
        "artifacts": ["d133_shares.py", "d133_result.json", "d133_raw.json", "d133_findings.md"],
    },
    "fees_d134": {
        "verdict": d134["verdict"],
        "numbers": d134["numbers"],
        "diffs": d134["diffs"],
        "limitations": d134["limitations"],
        "rollback": d134["rollback"],
        "artifacts": ["d134_backfill.py", "d134_result.json", "d134_findings.md"],
    },
    "ui": {
        "local_static": facts_brief(facts_local),
        "production_deployed": facts_brief(facts_prod),
        "web_assets_in_image": {"index.html": {"bytes": 3314, "sha256": "4b649e65e8b7493997809bfa12de0a4bf066ba3af7c6e5bf4d40521e95ca088c"}, "app.js": {"bytes": 287987, "sha256": "e330828f233bafa25e518bbb12f1f0bf12f78e9fc34fd498e2ee87de1bd7c638"}, "styles.css": {"bytes": 41750, "sha256": "18e3170c622552111c39cea6f131d0359eb96d17cbd3aefa662a25cfadc07125"}},
        "csv": {"url": "/api/v1/rankings?board=bond_stable&fmt=csv&sort=rank&order=asc", "bytes": 16659, "rows": 36, "columns": 60, "duplicate_headers": 0, "pct_headers_with_unit": 17},
    },
    "deploy": {
        "image": "fundana:1.0.32",
        "image_id": "sha256:67f098f2cddee69e23320fed38c076be4982b7c10bef4e61a5d7eb0d305d57ee",
        "git_sha": "6f5627e79bbdef02d5e9698024f5e2312671c140",
        "actions_run": 49199666828,
        "artifact_sha256": "b0df2b07d78d884e27ad2806be0ef86c0a6ec1ec22730db55a1fb19b1c808843",
        "backup": {"dir": "backups/20261214T095215-pre-1.0.32", "total_bytes": 9612663599, "elapsed_s": 1936.0, "valid": True, "protected": True, "includes_raw": True, "recovery_point": "07b783310678d4a66d8374bf235883be"},
        "migrate": {"risk": "none", "pending": [], "ledger_available": True, "ok": True},
        "window": "2026-12-14 10:44-10:52（约 8 分钟）",
        "healthz": {"status": "ok", "tables": 94, "code_version": "1.0.32"},
        "publication_unchanged": True,
    },
    "verdicts": {
        "git": "PUSHED（6f5627e + tag v1.0.32；Actions run 49199666828 五 job success）",
        "production": "DEPLOYED（1.0.32，schema 0077，双容器 healthy）",
        "date_integrity": "PASS（F-39 未证实行不进指标；生产 12-11 为最后有效净值日）",
        "metric_integrity": "PARTIAL（中间量已真实填充且恒等式 0 违例；冻结快照 72 行漂移 F-146、拆分启发式 U1 未修）",
        "backup_restore": "PASS（状态包 9.61GB 含 raw、verify ok、PROTECTED；Stage 6.18 恢复演练仍有效）",
        "source_pilot": "PARTIAL（DJ-03 / TX-01 / EID 均未开新写；本轮无新增源）",
        "resource_governance": "PASS（单候选镜像、并发 1、无 prune）",
        "natural_window": "PENDING 0/3（1.0.32 自 2026-12-14 22:50 起算）",
    },
    "open_findings": ["F-146 冻结快照算式漂移（72/1,547）", "F-147 同类分位用截断值", "F-148 拆分启发式误删真实涨跌（U1）", "F-149 分红事件表缺失（U2）", "F-150 份额族 family_id 三类缺陷", "F-151 费率 effective_from 不可回溯", "F-152 快照缺 return_basis 证据", "F-153 自选工作台未深化"],
}

d = json.loads(R.read_text(encoding="utf-8"))
d["stage620"] = stage
R.write_text(json.dumps(d, ensure_ascii=False, indent=1), encoding="utf-8")
print("stage620 written; file bytes:", R.stat().st_size, "top keys:", len(d))
