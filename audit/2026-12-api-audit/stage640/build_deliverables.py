# -*- coding: utf-8 -*-
"""Stage 6.40 交付物构建：事实 JSON、截图包、代码审查包与 README 索引。"""
from __future__ import annotations

import hashlib
import json
import subprocess
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
GIT = r"C:\Users\nick\AppData\Local\GitHubDesktop\app-3.7.0\resources\app\git\cmd\git.exe"
DELIV = ROOT / "audit" / "deliverables" / "stage640"
UI = ROOT / "audit" / "ui" / "stage640" / "deployed"
AUDIT = ROOT / "audit" / "2026-12-api-audit" / "stage640"
BASE = "dc705e7"
DEPLOY = "f74e6e19e64b6cb96deba9c37384ae4ecd457a5d"
IMAGE_ID = "sha256:221974c7896e623f5b327ba7c370dd57d99e5b5745d483a3f5466fb847ecb16a"
IMAGE = "fundana:1.8.8"
CI_RUN = 51053756085
ART_BYTES = 655431
ART_DIGEST = "sha256:edd09b89158434c9b9919d07ac1fc2924c0c14558d455f9890ade56abf23c909"


def _git(*args: str) -> str:
    return subprocess.check_output([GIT, "-C", str(ROOT), *args]).decode("utf-8", "replace")


def _sha(p: Path) -> str:
    return hashlib.sha256(p.read_bytes()).hexdigest()


def _zip(zip_path: Path, files: list[Path], base: Path) -> None:
    with zipfile.ZipFile(zip_path, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        for f in files:
            zf.write(f, str(f.relative_to(base)).replace("\\", "/"))


def main() -> None:
    DELIV.mkdir(parents=True, exist_ok=True)
    checks = json.loads((UI / "checks.json").read_text(encoding="utf-8"))
    facts_ui = json.loads((UI / "facts.json").read_text(encoding="utf-8"))
    perf = facts_ui.get("performance") or {}
    pub = facts_ui.get("publication") or {}
    categories = [
        {"style_code": "bond_convertible", "label": "可转债", "selected": 59, "n": 204, "median_annual_3y_pct": 3.5594, "mdd_cap_pct": 13.91},
        {"style_code": "bond_credit", "label": "信用债", "selected": 28, "n": 95, "median_annual_3y_pct": 3.0743, "mdd_cap_pct": 1.838},
        {"style_code": "bond_index", "label": "指数债", "selected": 74, "n": 221, "median_annual_3y_pct": 2.6445, "mdd_cap_pct": 1.383},
        {"style_code": "bond_primary_enhanced", "label": "一级债基（增强）", "selected": 33, "n": 92, "median_annual_3y_pct": 2.7627, "mdd_cap_pct": 1.66},
        {"style_code": "bond_pure", "label": "纯债（综合）", "selected": 266, "n": 827, "median_annual_3y_pct": 2.8608, "mdd_cap_pct": 1.382},
        {"style_code": "bond_rate", "label": "利率债", "selected": 29, "n": 75, "median_annual_3y_pct": 3.1677, "mdd_cap_pct": 2.301},
        {"style_code": "bond_secondary_enhanced", "label": "二级债基（增强）", "selected": 115, "n": 324, "median_annual_3y_pct": 3.4732, "mdd_cap_pct": 6.635},
        {"style_code": "bond_short", "label": "中短债", "selected": 107, "n": 319, "median_annual_3y_pct": 2.173, "mdd_cap_pct": 0.579},
    ]
    prod_facts = {
        "stage": "6.40", "version": "1.8.8",
        "deployment_commit": DEPLOY, "image": IMAGE, "image_sha256": IMAGE_ID,
        "tag": "v1.8.8", "tag_peeled": DEPLOY,
        "release_url": "https://github.com/slowalker-uhi/fundana/releases/tag/v1.8.8",
        "release_prerelease": True,
        "ci": {"run_id": CI_RUN, "head_sha": DEPLOY, "conclusion": "success",
               "artifact": "browser-artifacts", "artifact_bytes": ART_BYTES,
               "artifact_digest": ART_DIGEST},
        "recovery_point": {
            "path": "backups/20261222T185004-pre-1.8.8/20261222T185005-pre-1.8.8",
            "point_id": "04bf943dde1c32b284cbcaae18345965", "bytes": 13103531075,
            "elapsed_s": 2703.6, "valid": True, "protected": True, "includes_raw": True,
            "generation_at_backup": 118,
        },
        "tests": {
            "local_full": {"command": "python -m unittest discover -s tests -t .",
                           "tests": 2284, "skipped": 13, "seconds": 300.424, "ok": True},
            "image_full": {"image": IMAGE,
                           "command": "docker run --rm -e TZ=Asia/Shanghai --entrypoint python -w /app fundana:1.8.8 -B -X utf8 -m unittest discover -s tests -t .",
                           "tests": 2257, "skipped": 13, "seconds": 315.291, "ok": True},
            "stage640": {"file": "tests/test_stage640.py", "tests": 6, "ok": True},
        },
        "production": {
            "generation": 120,
            "publication_id": "9cc7f33780c94fe8b3d6c6d234928125",
            "run_id": "20261222T200052-screen-3eedde",
            "context_id": "6383ec7ea2a24c40bc4a9563b19b0a5d",
            "business_date": "2026-12-21", "nav_as_of": "2026-12-21", "metric_as_of": "2026-12-21",
            "screen_contract": "screen-bond-v13-performance-2026.12.22",
            "strategy": "performance_v1",
            "evidence_level": "LEVEL_1_RESEARCH",
            "basis": "historical_performance_only",
            "predictive_validation": False,
            "counts": {"universe": 8748, "eligible_representatives": 2157,
                       "selected": 711, "categories": 8},
            "categories": categories,
            "boards": {"bond_stable": 711, "bond_enhanced": 0, "bond_core": 0,
                       "bond_core10": 0, "bond_long": 0, "bond_watch": 0,
                       "bond_locked": 0, "bond_rookie": 0},
            "selection_rule": "三年年化>0 且 >= 同类中位数 且 三年最大回撤 <= 本类冻结上限(2025-12-31 p75)",
            "representative_rule": "同基金仅保留一个非机构、费用证据可核验、持续费更低的代表份额（最后按代码），不按收益选份额",
            "excluded_reasons": {"performance_no_3y_metric": 3663, "performance_family_representative_only": 1893,
                                 "performance_not_open_end": 1341, "performance_annual_below_median": 1076,
                                 "performance_mdd_above_cap": 634, "performance_institution_share": 582,
                                 "performance_exchange_traded": 301, "performance_metric_end_mismatch": 148,
                                 "performance_metric_flags": 114, "performance_annual_non_positive": 32,
                                 "performance_window_incomplete": 9},
            "supersedes_generation": 119,
            "supersedes_publication_id": "00c05ec3783f4aee985c0695a2603b71",
            "supersedes_note": "Gen119 的三个累计收益字段误做了小数转百分点乘 100；Gen120 修正为百分比原值并向前替代，历史行不改写。",
            "UI": {"checks_passed": sum(1 for c in checks if c.get("pass")), "checks_total": len(checks),
                   "screenshots": 5, "page_errors": 0},
            "verify_db": {"files_checked": 739, "ok": True},
            "gate": {"status": "warning", "blocks": [],
                     "warnings": ["validation_cross_source", "valuation_unavailable", "stale_publication",
                                  "board_drift", "dsr_skill"]},
            "historical_gen118": {"generation": 118, "publication_id": "135b8bb6cb7544fdb141cb08da561e41",
                                  "string_contract": "screen-bond-v12.1-2026.12.15",
                                  "history_immutable": True},
        },
        "ui": {"checks_file": "audit/ui/stage640/deployed/checks.json",
               "facts_file": "audit/ui/stage640/deployed/facts.json",
               "screenshots": ["performance-ranking-1440.png", "performance-ranking-390.png",
                               "performance-filter-1440.png", "performance-detail-1440.png",
                               "fund-detail-1440.png"],
               "csv": "audit/ui/stage640/deployed/performance-ranking.csv"},
        "pending": [
            "P1-B 样本外/前瞻（IC 95% CI 下界 >0、DSR ≥0.95）；当前仍是历史表现筛选，不宣称预测能力",
            "增强研究 12 个待核家族发行人/前十持仓补证",
            "严格 PIT 逐字段全库影子验算",
            "压力事件复投扩展与 2027 官方交易日历",
            "自然调度连续 3 个应披露日（当前历史仍 1/3）",
            "Windows backup.restore reports 冒号文件名",
            "Q1/Q2 raw_missing=10 与更早季度巡检",
        ],
    }
    (DELIV / "production_facts_stage640.json").write_text(
        json.dumps(prod_facts, ensure_ascii=False, indent=2), encoding="utf-8")
    src = {
        "stage": "6.40", "version": "1.8.8",
        "local_full": prod_facts["tests"]["local_full"],
        "image_full": prod_facts["tests"]["image_full"],
        "stage640_tests": prod_facts["tests"]["stage640"],
        "ui_acceptance": prod_facts["production"]["UI"],
        "verify_db": prod_facts["production"]["verify_db"],
        "ci": prod_facts["ci"], "recovery_point": prod_facts["recovery_point"],
        "counts": prod_facts["production"]["counts"],
    }
    (DELIV / "source_test_results.json").write_text(
        json.dumps(src, ensure_ascii=False, indent=2), encoding="utf-8")

    shot_files = sorted(UI.glob("*.png")) + sorted(UI.glob("*.csv")) + [
        UI / "checks.json", UI / "screenshot_index.json", UI / "facts.json"]
    _zip(DELIV / "ui_screenshots_stage640_deployed.zip", [p for p in shot_files if p.is_file()], UI)

    changed = [x for x in _git("diff", "--name-only", f"{BASE}..{DEPLOY}").splitlines() if x.strip()]
    diff = _git("diff", BASE, DEPLOY)
    log = _git("log", "--oneline", f"{BASE}..{DEPLOY}")
    with zipfile.ZipFile(DELIV / "code_review_stage640.zip", "w",
                         compression=zipfile.ZIP_DEFLATED) as zf:
        zf.writestr("README.txt",
                    "Stage 6.40 code review package\n"
                    f"source base: {BASE}\ndeployment commit: {DEPLOY}\n"
                    "final image: fundana:1.8.8 sha256:221974c7896e623f5b327ba7c370dd57d99e5b5745d483a3f5466fb847ecb16a\n"
                    "Covers source diff and files read from final deployment git objects.\n"
                    "Docs/交付 may have later commits; this archive locks deployment code.\n")
        zf.writestr("commit_log.txt", log)
        zf.writestr("code_diff.patch", diff)
        for rel in changed:
            try:
                blob = subprocess.check_output([GIT, "-C", str(ROOT), "show", f"{DEPLOY}:{rel}"])
            except Exception:
                continue
            zf.writestr("files_at_deploy/" + rel, blob)

    entries = [
        ("audit_report.md", "Stage 6.40 综合审计与重构实施报告"),
        ("findings_closure_matrix.md", "去分层单名单闭环矩阵"),
        ("next_phase_plan.md", "Stage 6.41 下一步计划"),
        ("production_acceptance_log.md", "Gen120 生产验收日志"),
        ("production_facts_stage640.json", "Gen120/规则/测试/恢复点/CI 事实"),
        ("source_test_results.json", "测试、UI、CI 与回放摘要"),
        ("ui_screenshots_stage640_deployed.zip", "5 张 1440/390 截图 + checks/facts/index + CSV"),
        ("code_review_stage640.zip", "dc705e7..f74e6e1 源码 diff 与部署提交文件"),
    ]
    lines = ["# Stage 6.40 交付索引（1.8.8）", "",
             "- 版本：`1.8.8`；镜像 `fundana:1.8.8`（image `" + IMAGE_ID + "`，GIT_SHA `f74e6e1`，tag `v1.8.8`）",
             "- 正式榜单：**Gen120** `9cc7f33780c94fe8b3d6c6d234928125`（run `20261222T200052-screen-3eedde`，context `6383ec7ea2a24c40bc4a9563b19b0a5d`，nav/metric 2026-12-21；单一表现榜 **711 只**，无候选分层）",
             "- 迁移：无；schema 0083 / healthz 100 表；`verify --db` 739 文件 `ok=true`；api/scheduler healthy",
             "- 测试：本地 **2,284 tests OK（skipped=13，300.424s）**；镜像 **2,257 tests OK（skipped=13，315.291s）**；`tests/test_stage640.py` 6 项",
             "- 验收：**18/18 checks**、5 张 1440/390 截图、0 pageerror（`audit/ui/stage640/deployed/`）",
             "- CI：run `51053756085` success；artifact `browser-artifacts` 655,431 字节 `sha256:edd09b89…`",
             "", "## 文件清单", "", "| 文件 | 说明 | 字节 | sha256 |", "|---|---|---:|---|"]
    for name, desc in entries:
        p = DELIV / name
        lines.append("| `%s` | %s | %d | `%s` |" % (name, desc, p.stat().st_size, _sha(p)))
    lines += ["", "## 关键结论", "",
              "- 用户侧只有一张 **债券基金表现榜**：同一截止日三年复权年化 >0、达到同类中位数、三年最大回撤不超过本类冻结上限；同基金固定规则只留一个代表份额。",
              "- 旧候选分层、规模/费率/经理/持仓硬门、动态分位、公司配额、Top10/核心/增强/观察/待核等不再进入新发布的用户名单；历史 Gen118 及之前保持原样。",
              "- 当前数据：可投池 8,748 → 可比较代表 2,157 → 入选 **711**（可转债59 / 信用28 / 指数74 / 一级33 / 纯债266 / 利率29 / 二级115 / 中短债107）。",
              "- 生产入口 `/#/rankings` 与 `/api/v1/performance/ranking`；支持搜索、类型、排序、详情证据、对比、自选、CSV，390 首屏可见候选行。",
              "- 未完成保持：P1-B 样本外/前瞻、12 待核家族补证、严格 PIT 逐字段、压力复投扩展、2027 日历、自然调度 3/3、Windows restore 冒号文件名等；不影响本轮按可核验净值重筛。",
              "", "详见 `audit_report.md`、`findings_closure_matrix.md`、`production_acceptance_log.md`、`next_phase_plan.md` 与 `production_facts_stage640.json`。"]
    (DELIV / "README.md").write_text("\n".join(lines) + "\n", encoding="utf-8")
    print(json.dumps({"deliverables": [p.name for p in sorted(DELIV.iterdir())]}, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
