"""本地只读 API + 静态前端（stdlib http.server）。

统一响应：{ok, data, meta, error}。
路由：
  GET  /                            静态前端（web/index.html）
  GET  /api/v1/healthz              存活与表数
  GET  /api/v1/publications/current 当前发布 manifest
  GET  /api/v1/publications/summary 当前发布 summary.md 原文
  GET  /api/v1/diagnostics          当前发布的诊断 CSV 列表
  GET  /api/v1/diagnostics/<name>   单个诊断 CSV（最多 500 行）
  GET  /api/v1/research/enhanced_watch   增强债观察池（research_only）
  GET  /api/v1/research/enhanced_shadow  增强债影子榜（换窗口复算，research_only）
  GET  /api/v1/overview             首页聚合（漏斗/风格/榜单规模/可申购）
  GET  /api/v1/universe/coverage    覆盖统计
  GET  /api/v1/meta/datasets        数据集日期语义清单（F-84：as_of/available_at/冻结值）
  GET  /api/v1/rankings             榜单（board/limit/offset/q/style）
  GET  /api/v1/meta/labels          中文标签字典（前端下拉框/图例）
  GET  /api/v1/funds/<code>         单基金档案 + 九周期指标 + 风格因子暴露
  GET  /api/v1/funds/<code>/nav/rows 逐日净值明细分页（可按日期区间）
  GET  /api/v1/funds/<code>/periods 周/月/年净值涨跌聚合
  GET  /api/v1/funds/<code>/peer    同风格分位（好于同类多少）
  GET  /api/v1/funds/<code>/drawdown 回撤曲线（水下深度）
  GET  /api/v1/search               代码/名称搜索（顶栏联想）
  GET  /api/v1/market/summary       全市场横截面（收益分布/风格中位）
  GET  /api/v1/compare?codes=a,b,c  并排对比（档案+指标+归一化净值）
  GET  /api/v1/stats/storage        数据库/raw/freeze/reports 体量与表级占用
  GET  /api/v1/schema               表结构（查询控制台补全）
  GET  /api/v1/runs                 运行历史
  GET  /api/v1/operations/status    运行 + 抓取状态分布
  GET  /api/v1/api-health          API 健康页（注册表 + fetch_log 延迟/成功率/新鲜度）
  GET  /api/v1/alerts              产品告警（净值/经理/规模/回撤/风格漂移）
  POST /api/v1/query                只读 SQL 查询（闸门见 query.py）
"""
from __future__ import annotations

import csv
import hmac
import json
import mimetypes
import os
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, unquote, urlparse

from .. import (db, factors as factors_mod, freshness, fundtypes, quality as quality_mod,
               strategy_evidence)
from ..audit import exposure as exposure_mod
from ..publish.verify import verify as verify_publication
from ..publish import PublicationError, current_revision
from ..publish import metric_snapshot
from ..screen import thresholds as screen_thresholds
from . import api_health as api_health_mod
from . import changes as changes_mod
from . import decision as decision_mod
from . import diagnostics as diagnostics_mod
from . import insights as insights_mod
from . import locked as locked_mod
from . import rankings as rankings_mod
from . import labels as labels_mod
from . import metrics_meta
from . import sorting
from . import periods as periods_mod
from . import query as query_mod
from . import series as series_mod
from . import storage as storage_mod
from . import csv_export
from . import watchlist as watchlist_mod
from ..fees import model as fee_model
from ..metrics.tail import TAIL_CONTRACT, TAIL_WINDOW_DAYS
from ..metrics import reliability as reliability_mod

JSON_TYPE = "application/json; charset=utf-8"


def _response(ok: bool, data=None, error=None, meta=None) -> bytes:
    body = {"ok": ok, "data": data, "meta": meta or {}, "error": error}
    return json.dumps(body, ensure_ascii=False, default=str).encode("utf-8")


# ── 只读响应缓存 ───────────────────────────────────────────
# 首页/质量页/组合体检每次请求都会做全表扫描或重算相关矩阵，实测 1.7–8.1s。
# 这些数据在两次发布之间是静态的：以 publication revision 为 key，TTL 只用于
# 兜底数据库直写（例如手工补数）；发布切换后 key 变化，旧缓存自然失效。
import copy as _copy
import threading as _threading
import time as _time

_CACHE: dict[str, tuple[float, object]] = {}
_CACHE_LOCK = _threading.Lock()
_CACHE_MAX_ENTRIES = 256


def cache_get(key: str, ttl: float = 60.0):
    now = _time.monotonic()
    with _CACHE_LOCK:
        item = _CACHE.get(key)
        if item is None:
            return None
        created, value = item
        # ttl <= 0 一律视为已过期：Windows 的 monotonic 只有 ~15.6ms 粒度，
        # 刚写入的条目 `now - created` 会是 0.0，用 `>` 比较永远判不出过期。
        if ttl <= 0 or now - created > ttl:
            _CACHE.pop(key, None)
            return None
        return _copy.deepcopy(value)


def cache_put(key: str, value) -> None:
    with _CACHE_LOCK:
        if len(_CACHE) >= _CACHE_MAX_ENTRIES:
            # 简单淘汰：先清过期项，仍超限则丢掉最早写入的一半。
            now = _time.monotonic()
            expired = [k for k, (t, _) in _CACHE.items() if now - t > 600]
            for k in expired:
                _CACHE.pop(k, None)
            if len(_CACHE) >= _CACHE_MAX_ENTRIES:
                oldest = sorted(_CACHE.items(), key=lambda kv: kv[1][0])
                for k, _ in oldest[: max(1, len(oldest) // 2)]:
                    _CACHE.pop(k, None)
        _CACHE[key] = (_time.monotonic(), _copy.deepcopy(value))


def cache_clear() -> None:
    with _CACHE_LOCK:
        _CACHE.clear()


def _as_float(value, default=float("-inf")) -> float:
    try:
        return float(value)
    except (TypeError, ValueError):
        return default


# ── 可选鉴权（ADR-092）──────────────────────────────────────
# 默认关闭（auth_token 为空），保持内网只读用法；配置后所有 /api/v1 接口（healthz 除外）
# 都要求 Authorization: Bearer <token>。静态前端本身不含数据，仍可公开加载。
def extract_token(headers) -> str:
    auth = (headers.get("Authorization") or "").strip()
    if auth.lower().startswith("bearer "):
        return auth[7:].strip()
    return (headers.get("X-API-Key") or "").strip()


def authorized(cfg, headers) -> bool:
    expected = str(cfg.get("api", "auth_token", default="") or "")
    if not expected:
        return True
    provided = extract_token(headers)
    return hmac.compare_digest(provided, expected)


def _publication_row(conn, manifest: dict):
    """取当前发布行，用于补齐 manifest 里没有的日期字段（F-116）。"""
    try:
        return conn.execute(
            "SELECT nav_as_of, metric_as_of, coverage_as_of, coverage_pct"
            "  FROM publication"
            " WHERE publication_id=? OR run_id=?"
            " ORDER BY generation DESC LIMIT 1",
            (manifest.get("publication_id"), manifest.get("run_id"))).fetchone()
    except Exception:
        return None


def _merge_publication_dates(manifest: dict, row) -> dict:
    """manifest（validated.json）不含日期，前端 hero 只能显示"未提供"。

    日期是发布冻结事实，库里 publication 行才有；这里只补缺失字段，不覆盖
    manifest 已有值，避免把旁证写成冻结证据（F-116）。
    """
    if not row:
        return manifest
    for key in ("nav_as_of", "metric_as_of", "coverage_as_of", "coverage_pct"):
        if manifest.get(key) not in (None, ""):
            continue
        try:
            manifest[key] = row[key]
        except (IndexError, KeyError):
            continue
    return manifest


def _daily_unhealthy_message(data: dict) -> str:
    """503 的原因要指向真正变红的那个面，不能固定回落到 run 块（F-111）。"""
    checks = data.get("checks") or {}
    run = checks.get("run") or {}
    if run.get("status") == "fail" and run.get("detail"):
        return str(run["detail"])
    tech = data.get("technical") or {}
    if tech.get("status") == "fail" and tech.get("detail"):
        return str(tech["detail"])
    return str(run.get("detail") or tech.get("detail") or "daily_unhealthy")


class Handler(BaseHTTPRequestHandler):
    cfg = None
    server_version = "fundana/0.2"

    def log_message(self, fmt, *args):        # 静音默认访问日志
        return

    # ── 输出 ───────────────────────────────────────────────
    def _send(self, code: int, payload: bytes, ctype: str = JSON_TYPE,
              extra: dict | None = None) -> None:
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(payload)))
        self.send_header("Cache-Control", "no-store")
        for key, value in (extra or {}).items():
            self.send_header(key, value)
        self.end_headers()
        if self.command != "HEAD":
            self.wfile.write(payload)

    def _json(self, code: int, ok: bool, data=None, error=None, meta=None) -> None:
        self._send(code, _response(ok, data, error, meta))

    # ── 路由 ───────────────────────────────────────────────
    def do_GET(self):                          # noqa: N802 - http.server 约定
        parsed = urlparse(self.path)
        path = unquote(parsed.path)
        qs = parse_qs(parsed.query)
        if (path.startswith("/api/v1/") and path.rstrip("/") != "/api/v1/healthz"
                and not authorized(self.cfg, self.headers)):
            self._json(401, False, error={"code": "unauthorized",
                                          "message": "需要 Authorization: Bearer <token>"})
            return
        try:
            if path.startswith("/api/v1/"):
                self._api(path.rstrip("/"), qs)
            else:
                self._static(path)
        except Exception as exc:              # noqa: BLE001 - 统一错误封装
            self._json(500, False, error={"code": "internal_error", "message": str(exc)})

    def do_POST(self):                         # noqa: N802
        parsed = urlparse(self.path)
        path = parsed.path.rstrip("/")
        if path not in ("/api/v1/query", "/api/v1/watchlist"):
            self._json(404, False, error={"code": "not_found", "message": parsed.path})
            return
        if not authorized(self.cfg, self.headers):
            self._json(401, False, error={"code": "unauthorized",
                                          "message": "需要 Authorization: Bearer <token>"})
            return
        try:
            length = int(self.headers.get("Content-Length") or 0)
            raw = self.rfile.read(length) if length else b"{}"
            body = json.loads(raw.decode("utf-8") or "{}")
        except (ValueError, UnicodeDecodeError) as exc:
            self._json(400, False, error={"code": "bad_request", "message": str(exc)})
            return
        if not isinstance(body, dict):
            self._json(400, False, error={"code": "bad_request", "message": "请求体必须是 JSON 对象"})
            return
        if path == "/api/v1/watchlist":
            self._watchlist_add(body)
            return
        try:
            result = query_mod.run(self.cfg.db_path, body.get("sql", ""),
                                   body.get("limit", query_mod.DEFAULT_LIMIT))
            self._json(200, True, result, meta={"mode": "read_only"})
        except query_mod.QueryRejected as exc:
            self._json(400, False, error={"code": "query_rejected", "message": str(exc)})

    def do_PATCH(self):                        # noqa: N802
        parsed = urlparse(self.path)
        prefix = "/api/v1/watchlist/"
        if not parsed.path.startswith(prefix):
            self._json(404, False, error={"code": "not_found", "message": parsed.path})
            return
        if not authorized(self.cfg, self.headers):
            self._json(401, False, error={"code": "unauthorized",
                                          "message": "需要 Authorization: Bearer <token>"})
            return
        try:
            length = int(self.headers.get("Content-Length") or 0)
            raw = self.rfile.read(length) if length else b"{}"
            body = json.loads(raw.decode("utf-8") or "{}")
        except (ValueError, UnicodeDecodeError) as exc:
            self._json(400, False, error={"code": "bad_request", "message": str(exc)})
            return
        if not isinstance(body, dict):
            self._json(400, False, error={"code": "bad_request", "message": "请求体必须是 JSON 对象"})
            return
        target = unquote(parsed.path[len(prefix):]).strip("/")
        try:
            if target.startswith("groups/"):
                self._watchlist_group_update(target[len("groups/"):], body)
            else:
                self._watchlist_update(target, body)
        except Exception as exc:              # noqa: BLE001
            self._json(500, False, error={"code": "internal_error", "message": str(exc)})

    def do_DELETE(self):                       # noqa: N802
        parsed = urlparse(self.path)
        prefix = "/api/v1/watchlist/"
        if not parsed.path.startswith(prefix):
            self._json(404, False, error={"code": "not_found", "message": parsed.path})
            return
        if not authorized(self.cfg, self.headers):
            self._json(401, False, error={"code": "unauthorized",
                                          "message": "需要 Authorization: Bearer <token>"})
            return
        target = unquote(parsed.path[len(prefix):]).strip("/")
        try:
            if target.startswith("groups/"):
                self._watchlist_group_delete(target[len("groups/"):])
            else:
                self._watchlist_remove(target)
        except Exception as exc:              # noqa: BLE001
            self._json(500, False, error={"code": "internal_error", "message": str(exc)})

    # ── API 分派 ───────────────────────────────────────────
    def _api(self, path: str, qs) -> None:
        if path == "/api/v1/healthz":
            self._healthz()
        elif path == "/api/v1/health/daily":
            self._health_daily(qs)
        elif path == "/api/v1/publications/current":
            self._publication()
        elif path == "/api/v1/publications/summary":
            self._summary()
        elif path == "/api/v1/publish/hold":
            self._publish_hold()
        elif path == "/api/v1/review/holdings":
            self._review_holdings(qs)
        elif path == "/api/v1/report/current":
            self._report_current()
        elif path == "/api/v1/report/daily":
            self._daily_report(qs)
        elif path == "/api/v1/methodology":
            self._methodology()
        elif path == "/api/v1/portfolio/diagnostics":
            self._portfolio_diagnostics(qs)
        elif path.startswith("/api/v1/publications/files/"):
            self._publication_file(path.split("/api/v1/publications/files/", 1)[1])
        elif path == "/api/v1/tracker":
            self._tracker(qs)
        elif path.startswith("/api/v1/tracker/"):
            self._tracker_fund(path.split("/api/v1/tracker/", 1)[1])
        elif path == "/api/v1/diagnostics":
            self._diagnostics_list()
        elif path.startswith("/api/v1/diagnostics/"):
            self._diagnostic(path.split("/api/v1/diagnostics/", 1)[1], qs)
        elif path == "/api/v1/research/enhanced_watch":
            self._enhanced_watch(qs)
        elif path == "/api/v1/research/enhanced_dynamic":
            self._enhanced_dynamic(qs)
        elif path == "/api/v1/research/enhanced_shadow":
            self._enhanced_shadow(qs)
        elif path == "/api/v1/research/shadow_rank":
            self._shadow_rank(qs)
        elif path == "/api/v1/validation/summary":
            self._validation()
        elif path == "/api/v1/forward/summary":
            self._forward(qs)
        elif path == "/api/v1/shadow-forward/summary":
            self._shadow_forward(qs)
        elif path == "/api/v1/survivorship":
            self._survivorship(qs)
        elif path == "/api/v1/capacity":
            self._capacity(qs)
        elif path == "/api/v1/research/oos":
            self._oos(qs)
        elif path == "/api/v1/quality":
            self._quality(qs)
        elif path == "/api/v1/api-health":
            self._api_health(qs)
        elif path == "/api/v1/alerts":
            self._alerts(qs)
        elif path == "/api/v1/overview":
            self._overview()
        elif path == "/api/v1/universe/coverage":
            self._coverage()
        elif path == "/api/v1/coverage/status":
            self._coverage_status()
        elif path == "/api/v1/meta/datasets":
            self._datasets()
        elif path == "/api/v1/performance/ranking":
            self._performance_ranking(qs)
        elif path == "/api/v1/performance/fund":
            self._performance_fund(qs)
        elif path == "/api/v1/rankings":
            self._rankings(qs)
        elif path == "/api/v1/strategy/evidence":
            self._strategy_evidence()
        elif path == "/api/v1/forward/cohorts":
            self._forward_cohorts(qs)
        elif path == "/api/v1/screen/thresholds":
            self._threshold_evidence(qs)
        elif path == "/api/v1/meta/boards":
            from .. import board_catalog
            board = (qs.get("board") or [""])[0].strip() or None
            self._json(200, True, board_catalog.catalog(board),
                       meta={"total": len(board_catalog.BOARDS),
                             "note": "榜单契约：目标/风险定位/持有期/排序键/父子关系；"
                                     "不构成投资建议"})
        elif path == "/api/v1/meta/multisource":
            from .. import multisource as ms_mod
            conn = db.connect(self.cfg)
            try:
                rows = conn.execute(
                    "SELECT at, source, as_of, codes, inserted, conflicts, dry_run, note"
                    " FROM fusion_event ORDER BY at DESC LIMIT 5").fetchall()
            except Exception:                            # noqa: BLE001 - 老库无表时降级
                rows = []
            self._json(200, True,
                       {"config": ms_mod.status(self.cfg),
                        "recent": [dict(r) for r in rows]},
                       meta={"note": "多源自动任务默认关闭；打开后先 dry_run，"
                                     "取得 5 个真实交易日合格证据再写 canonical"})
        elif path == "/api/v1/locked":
            self._locked(qs)
        elif path.startswith("/api/v1/funds/") and path.endswith("/rank-history"):
            self._rank_history(path[len("/api/v1/funds/"):-len("/rank-history")])
        elif path.startswith("/api/v1/funds/") and path.endswith("/decision"):
            self._decision(path[len("/api/v1/funds/"):-len("/decision")], qs)
        elif path.startswith("/api/v1/funds/") and path.endswith("/cost"):
            self._cost(path[len("/api/v1/funds/"):-len("/cost")], qs)
        elif path.startswith("/api/v1/funds/") and path.endswith("/peer"):
            self._peer(path[len("/api/v1/funds/"):-len("/peer")])
        elif path.startswith("/api/v1/funds/") and path.endswith("/drawdown"):
            self._drawdown(path[len("/api/v1/funds/"):-len("/drawdown")], qs)
        elif path == "/api/v1/search":
            self._search(qs)
        elif path == "/api/v1/market/summary":
            self._market()
        elif path == "/api/v1/rankings/changes":
            conn = db.connect(self.cfg)
            board = (qs.get("board") or [""])[0].strip() or None
            try:
                data = changes_mod.ranking_changes(conn, self._contract(), board=board)
            except ValueError:
                self._json(400, False, error={"code": "unknown_board", "board": board,
                                              "allowed": sorted(changes_mod.FORMAL)})
                return
            self._json(200, True, data, meta={"board": board, "read_only": True})
        elif path == "/api/v1/rankings/layers":
            # 2026.12.6（Stage 6.30）：榜单候选分层 —— 正式入选 / 全部合格 / 持仓待核 / 接近门槛
            from . import board_layers
            board = (qs.get("board") or ["bond_stable"])[0].strip()
            conn = db.connect(self.cfg)
            try:
                data = board_layers.board_layers(conn, board, self._contract())
            except ValueError:
                self._json(400, False, error={"code": "unknown_board", "board": board,
                                              "allowed": list(board_layers.FORMAL_BOARDS)})
                return
            self._json(200, True, data,
                       meta={"source": "publication+screen_decision+holdings_review",
                             "read_only": True})
        elif path == "/api/v1/compare":
            self._compare(qs)
        elif path == "/api/v1/meta/labels":
            self._json(200, True, labels_mod.labels_payload())
        elif path == "/api/v1/meta/metrics":
            nav_age = int(self.cfg.get("quality", "nav_age_limit_days", default=10))
            self._json(200, True, metrics_meta.payload(nav_age_limit_days=nav_age))
        elif path == "/api/v1/watchlist":
            self._watchlist(qs)
        elif path.startswith("/api/v1/funds/") and path.endswith("/nav/rows"):
            self._nav_rows(path[len("/api/v1/funds/"):-len("/nav/rows")], qs)
        elif path.startswith("/api/v1/funds/") and path.endswith("/periods"):
            self._periods(path[len("/api/v1/funds/"):-len("/periods")], qs)
        elif path.startswith("/api/v1/funds/") and path.endswith("/nav"):
            self._nav_series(path[len("/api/v1/funds/"):-len("/nav")], qs)
        elif path.startswith("/api/v1/funds/"):
            self._fund(path.rsplit("/", 1)[-1])
        elif path == "/api/v1/stats/storage":
            self._json(200, True, storage_mod.storage(self.cfg))
        elif path == "/api/v1/schema":
            self._json(200, True, storage_mod.schema(self.cfg))
        elif path == "/api/v1/runs":
            self._runs(qs)
        elif path == "/api/v1/operations/status":
            self._operations()
        else:
            self._json(404, False, error={"code": "not_found", "message": path})

    # ── 静态文件 ───────────────────────────────────────────
    def _web_root(self) -> Path:
        root = Path(self.cfg.get("api", "web_dir", default="web"))
        return root if root.is_absolute() else Path(self.cfg.root) / root

    def _static(self, path: str) -> None:
        root = self._web_root().resolve()
        rel = "index.html" if path in ("/", "") else path.lstrip("/")
        target = (root / rel).resolve()
        if not str(target).startswith(str(root)) or not target.is_file():
            self._json(404, False, error={"code": "not_found", "message": path})
            return
        ctype = mimetypes.guess_type(target.name)[0] or "application/octet-stream"
        if ctype.startswith("text/") or ctype in ("application/javascript", "application/json"):
            ctype += "; charset=utf-8"
        self._send(200, target.read_bytes(), ctype)

    # ── handlers ───────────────────────────────────────────
    def _healthz(self) -> None:
        conn = db.connect(self.cfg)
        tables = conn.execute(
            "SELECT COUNT(*) AS c FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%'"
        ).fetchone()["c"]
        self._json(200, True, {"status": "ok", "tables": tables, "db": str(self.cfg.db_path),
                               "code_version": self.cfg.code_version})

    def _health_daily(self, qs) -> None:
        """日更健康（P0-1）：最近一次日更 / 僵尸 run / 净值滞后 / 发布门禁 / 调度器心跳。

        默认只读；?reap=1 时顺手把心跳超时的 running run 回收成 abandoned
        （与日更开跑时的看门狗同一套判据），供运维一键清理僵尸。
        """
        from .. import ops_health
        conn = db.connect(self.cfg)
        reap_first = (qs.get("reap") or ["0"])[0] in ("1", "true", "yes")
        data = ops_health.snapshot(conn, self.cfg, reap_first=reap_first)
        # F-111：判据必须含 technical（blocks 之外的进程/心跳/僵尸面），
        # 否则 technical_status=fail 时端点仍返回 200。
        effective = data.get("status_effective") or data.get("status")
        healthy = effective != "fail"
        self._json(200 if healthy else 503, healthy, data,
                   error=None if healthy else
                   {"code": "daily_unhealthy",
                    "message": _daily_unhealthy_message(data)})

    def _review_holdings(self, qs) -> None:
        """D-157：持仓待核分组（只读）。证据不足以证明每条适用硬门满足的基金，
        不占正式榜位、不参与正式排名；返回逐约束的下界/上界/限值与原因。
        """
        from ..screen import holdings_review
        conn = db.connect(self.cfg)
        run_id = (qs.get("run_id") or [None])[0]
        try:
            limit = int((qs.get("limit") or ["500"])[0])
            source = (qs.get("source") or ["frozen"])[0].strip().lower() or "frozen"
            reason = (qs.get("reason") or [None])[0]
            board = (qs.get("board") or [None])[0]
            data = holdings_review.pending(conn, run_id, limit=limit, source=source,
                                           reason=reason, board=board)
        except ValueError as exc:
            self._json(400, False, error={"code": "bad_holdings_review",
                                          "message": str(exc)})
            return
        self._json(200, True, data,
                   meta={"source": data.get("basis"), "read_only": True,
                         "frozen_decision": data.get("source") == "frozen"})

    def _publish_hold(self) -> None:
        """正式发布暂停状态（OPS-01 / D-157）。只读：切换只允许走 CLI 的显式 release。

        `active=true` 表示“采集照常、正式发布暂停”。前端据此显示
        「上次正式发布 X；当前暂停更新/风险证据复核中」，而不是笼统的“合格”。
        """
        from ..publish import hold as hold_mod
        conn = db.connect(self.cfg)
        st = hold_mod.status(conn)
        st["blocked_attempts"] = hold_mod.blocked_attempts(conn)
        st["events"] = hold_mod.events(conn, limit=10)
        self._json(200, True, st)

    def _publication(self) -> None:
        try:
            verify_publication(self.cfg, full=False)
            rev = current_revision(self.cfg)
            manifest = json.loads((rev / "validated.json").read_text(encoding="utf-8"))
            state_path = Path(self.cfg.report_root) / "publication_state.json"
            if state_path.is_file():
                state = json.loads(state_path.read_text(encoding="utf-8"))
                manifest["generation"] = state.get("generation")
                manifest["committed_at"] = state.get("committed_at")
            conn = db.connect(self.cfg)
            from .. import coverage_evidence
            from ..publish import assessment as assessment_mod
            manifest = _merge_publication_dates(manifest, _publication_row(conn, manifest))
            self._json(200, True, manifest,
                       meta={"revision": str(rev),
                             "coverage": coverage_evidence.latest_status(conn, self.cfg),
                             "assessment": self._assessment(conn, manifest, assessment_mod),
                             "strategy": strategy_evidence.snapshot(
                                 conn, formula_contract=self._contract())})
        except PublicationError as exc:
            self._json(503, False, error={"code": "publication_unavailable", "message": str(exc)})

    def _assessment(self, conn, manifest: dict, assessment_mod) -> dict | None:
        """§5.1：把最近一次发布评估挂到 current 上，并标明 basis。

        评估行是 reconstructed 时，只能证明"当下能否复现"，不能替换冻结证据；
        因此这里只做旁证展示，不改 manifest 里的冻结字段。
        """
        try:
            row = conn.execute(
                "SELECT publication_id FROM publication WHERE run_id=?"
                " ORDER BY generation DESC LIMIT 1", (manifest.get("run_id"),)).fetchone()
            if not row:
                return None
            latest = assessment_mod.latest(conn, row[0])
        except Exception:                                      # noqa: BLE001
            return None
        if not latest:
            return None
        return {
            "basis": latest.get("basis"),
            "verdict": latest.get("verdict"),
            "assessed_at": latest.get("assessed_at"),
            "target_nav_date": latest.get("target_nav_date"),
            "coverage_pct": latest.get("coverage_pct"),
            "due_pct": latest.get("due_pct"),
            "codes": latest.get("codes"),
            "note": ("reconstructed 评估使用当前库内 cadence 与净值重建，"
                     "不等于发布当时冻结的覆盖证据" if latest.get("basis") == "reconstructed"
                     else None),
        }

    def _summary(self) -> None:
        try:
            rev = current_revision(self.cfg)
            text = (rev / "summary.md").read_text(encoding="utf-8")
            self._json(200, True, {"summary_md": text, "revision": rev.name})
        except (PublicationError, OSError) as exc:
            self._json(503, False, error={"code": "publication_unavailable", "message": str(exc)})

    def _report_current(self) -> None:
        try:
            rev = current_revision(self.cfg)
            report_path = rev / "report.json"
            if not report_path.is_file():
                self._json(404, False, error={"code": "report_not_found",
                                              "message": "当前发布没有 report.json"})
                return
            report = json.loads(report_path.read_text(encoding="utf-8"))
            md_path = rev / "report.md"
            data = {"report": report,
                    "markdown": md_path.read_text(encoding="utf-8") if md_path.is_file() else None}
            self._json(200, True, data, meta={"revision": rev.name})
        except (PublicationError, OSError, ValueError) as exc:
            self._json(503, False, error={"code": "publication_unavailable", "message": str(exc)})

    def _methodology(self) -> None:
        try:
            rev = current_revision(self.cfg)
            report_path = rev / "report.json"
            if not report_path.is_file():
                self._json(404, False, error={"code": "report_not_found",
                                              "message": "当前发布没有 report.json"})
                return
            report = json.loads(report_path.read_text(encoding="utf-8"))
            method = next((s for s in report.get("sections", []) if s.get("id") == "method"), {})
            run = report.get("run") or {}
            self._json(200, True, {
                "screen_contract": run.get("screen_contract"),
                "formula_contract": run.get("formula_contract"),
                "method_markdown": method.get("markdown"),
                "sections": [{"id": s.get("id"), "title": s.get("title")}
                             for s in report.get("sections", [])],
            }, meta={"revision": rev.name})
        except (PublicationError, OSError, ValueError) as exc:
            self._json(503, False, error={"code": "publication_unavailable", "message": str(exc)})

    def _daily_report(self, qs) -> None:
        """DAILY-REPORT-01：每日业务数据更新报告（正式榜未更新时身份独立）。"""
        import re as _re
        date = (qs.get("date") or [""])[0].strip()
        fmt = (qs.get("format") or [""])[0].strip().lower()
        if date and not _re.fullmatch(r"\d{4}-\d{2}-\d{2}", date):
            self._json(400, False, error={"code": "bad_date", "message": "date 需为 YYYY-MM-DD"})
            return
        root = Path(self.cfg.report_root) / "daily"
        jp = root / (("daily_update_%s.json" % date) if date else "latest.json")
        mp = root / (("daily_update_%s.md" % date) if date else "latest.md")
        if not jp.is_file():
            self._json(404, False, error={"code": "daily_report_not_found",
                                          "message": "还没有生成每日业务报告"})
            return
        try:
            report = json.loads(jp.read_text(encoding="utf-8"))
        except (OSError, ValueError) as exc:
            self._json(503, False, error={"code": "daily_report_unreadable",
                                          "message": str(exc)[:200]})
            return
        md = mp.read_text(encoding="utf-8") if mp.is_file() else ""
        if fmt == "md":
            name = "fundana_daily_%s.md" % (report.get("business_date") or date or "latest")
            self._send(200, md.encode("utf-8"), "text/markdown; charset=utf-8",
                       {"Content-Disposition": 'attachment; filename="%s"' % name})
            return
        history = sorted(p.name[len("daily_update_"):-len(".json")]
                         for p in root.glob("daily_update_*.json"))[-14:]
        self._json(200, True, {"report": report, "markdown": md, "history": history},
                   meta={"source": "reports/daily"})

    def _portfolio_diagnostics(self, qs) -> None:
        board = (qs.get("board") or ["bond_core10"])[0]
        cached = cache_get(self._cache_key("portfolio", board), ttl=600.0)
        if cached is not None:
            self._json(200, True, cached)
            return
        try:
            rev = current_revision(self.cfg)
            manifest = json.loads((rev / "validated.json").read_text(encoding="utf-8"))
            run_id = manifest.get("run_id")
            # 发布时 report_v2 已经算过 core10 的相关矩阵/久期桶；直接读发布快照，
            # 避免每次打开“组合体检”都全量 collect_rows + 重算 8 秒。
            if board == "bond_core10":
                report_path = rev / "report.json"
                if report_path.is_file():
                    report = json.loads(report_path.read_text(encoding="utf-8"))
                    section = next((s for s in report.get("sections", [])
                                    if s.get("id") == "portfolio"), None)
                    data = (section or {}).get("data") or {}
                    if data.get("portfolio"):
                        out = dict(data)
                        out.update({"board": board, "run_id": run_id,
                                    "n_rows": int((out.get("portfolio") or {}).get("requested") or 0)})
                        cache_put(self._cache_key("portfolio", board), out)
                        self._json(200, True, out, meta={"revision": rev.name,
                                                         "source": "report.json"})
                        return
            conn = db.connect(self.cfg)
            try:
                run = conn.execute("SELECT * FROM screen_run WHERE run_id=?", (run_id,)).fetchone()
                if run is None:
                    self._json(404, False, error={"code": "run_not_found", "message": str(run_id)})
                    return
                from ..publish import builder as builder_mod
                from ..publish import report_v2 as report_v2_mod
                boards = builder_mod.collect_rows(conn, run_id, self.cfg)
                rows = boards.get(board) or []
                if not rows:
                    self._json(404, False, error={"code": "board_empty", "message": board})
                    return
                data = report_v2_mod._portfolio(conn, run, rows) or {}
                data.update({"board": board, "run_id": run_id, "n_rows": len(rows)})
                cache_put(self._cache_key("portfolio", board), data)
                self._json(200, True, data, meta={"revision": rev.name,
                                                  "source": "computed"})
            finally:
                conn.close()
        except (PublicationError, OSError, ValueError) as exc:
            self._json(503, False, error={"code": "publication_unavailable", "message": str(exc)})

    def _publication_file(self, rel: str) -> None:
        """只允许下载当前 manifest 里登记过的文件，杜绝目录穿越。"""
        try:
            rev = current_revision(self.cfg)
        except PublicationError as exc:
            self._json(503, False, error={"code": "publication_unavailable", "message": str(exc)})
            return
        manifest = json.loads((rev / "validated.json").read_text(encoding="utf-8"))
        allowed = {f.get("path") for f in manifest.get("files", [])}
        rel = unquote(rel)
        if rel not in allowed:
            self._json(404, False, error={"code": "file_not_in_manifest", "message": rel})
            return
        target = (rev / rel).resolve()
        root = rev.resolve()
        if not str(target).startswith(str(root)) or not target.is_file():
            self._json(404, False, error={"code": "not_found", "message": rel})
            return
        ctype = mimetypes.guess_type(target.name)[0] or "application/octet-stream"
        if ctype.startswith("text/") or ctype in ("application/json", "application/xml"):
            ctype += "; charset=utf-8"
        self._send(200, target.read_bytes(), ctype,
                   extra={"Content-Disposition": f'attachment; filename="{target.name}"'})

    def _diagnostics_list(self) -> None:
        try:
            files = diagnostics_mod.list_files(self.cfg)
        except diagnostics_mod.DiagnosticError as exc:
            self._json(503, False, error={"code": "publication_unavailable", "message": str(exc)})
            return
        self._json(200, True, files)

    def _diagnostic(self, name: str, qs) -> None:
        raw_limit = (qs.get("limit") or [""])[0]
        limit = int(raw_limit) if raw_limit.isdigit() else diagnostics_mod.DEFAULT_ROWS
        try:
            data = diagnostics_mod.load(self.cfg, unquote(name), limit=limit)
        except diagnostics_mod.DiagnosticError as exc:
            msg = str(exc)
            code = 400 if "invalid" in msg else 404 if "not found" in msg else 503
            self._json(code, False, error={"code": "diagnostic_unavailable", "message": str(exc)})
            return
        self._json(200, True, data)

    def _enhanced_dynamic(self, qs) -> None:
        """Stage 6.38 research-only enhanced dynamic admission (read-only)."""
        from ..screen import dynamic_enhanced
        run_id = (qs.get("run_id") or [None])[0]
        if (qs.get("refresh") or [""])[0] in ("1", "true", "yes"):
            dynamic_enhanced.clear_cache()
        conn = db.connect(self.cfg)
        data = dynamic_enhanced.compute(conn, run_id)
        if data.get("status") == "unknown_run":
            self._json(404, False, error={"code": "unknown_run", "message": run_id})
            return
        if data.get("status") == "no_publication":
            self._json(200, True, data, meta={"research_only": True, "read_only": True})
            return
        self._json(200, True, data,
                   meta={"research_only": True, "read_only": True,
                         "source": "screen_run_input+fund_nav_daily+risk_gate",
                         "strategy": data.get("strategy")})

    def _enhanced_watch(self, qs) -> None:
        """增强债观察池：只读 diagnostics/enhanced_near_miss.csv，research_only，不进正式榜。

        2026.12.6：旧实现写死 `passed < 6`（对应七项检查时代 6/7 的“只差一项”），
        增强准入变成 11 项后把所有 8–10/11 的基金都算进来（显示 417 只，实际仅差一项 66 只）。
        现在按 `checks_total - checks_passed == 1` 取真实“仅差一项”。
        """
        limit = max(1, min(int((qs.get("limit") or ["36"])[0]), 200))
        try:
            data = diagnostics_mod.load(self.cfg, "enhanced_near_miss.csv",
                                        limit=diagnostics_mod.MAX_ROWS)
        except diagnostics_mod.DiagnosticError as exc:
            self._json(503, False, error={"code": "diagnostic_unavailable", "message": str(exc)})
            return
        rows = []
        for r in data["rows"]:
            try:
                passed = int(r.get("checks_passed") or 0)
                total = int(r.get("checks_total") or 11)
            except ValueError:
                continue
            if total - passed != 1:
                continue
            rows.append(r)
        rows.sort(key=lambda r: (-(int(r.get("checks_passed") or 0)),
                                 -_as_float(r.get("annual_1y_pct"))))
        conn = db.connect(self.cfg)
        formal_n, gen = 0, None
        try:
            pub = conn.execute("SELECT publication_id, run_id, generation FROM publication"
                               " WHERE status='committed' ORDER BY generation DESC LIMIT 1").fetchone()
            if pub:
                gen = pub["generation"]
                formal_n = conn.execute(
                    "SELECT COUNT(*) FROM screen_pick WHERE run_id=? AND board='bond_enhanced'",
                    (pub["run_id"],)).fetchone()[0]
        except Exception:                                     # noqa: BLE001
            pass
        self._json(200, True, rows[:limit], meta={
            "research_only": True,
            "note": "增强债正式榜当前 %d 只（generation %s）；本池为未通过且仅差 1 项的观察名单，"
                    "不构成正式入选" % (formal_n, gen if gen is not None else "—"),
            "formal_count": formal_n, "generation": gen,
            "total_near_miss": len(rows),
            "source": "diagnostics/enhanced_near_miss.csv",
        })

    def _enhanced_shadow(self, qs) -> None:
        """增强债影子榜：读 reports/analysis/enhanced_shadow_<window>d.{csv,json}，research_only。"""
        try:
            window = int((qs.get("window") or ["1095"])[0])
        except ValueError:
            window = 1095
        if window not in (365, 730, 1095, 1825):
            self._json(400, False, error={"code": "invalid_window", "message": "window 只能是 365/730/1095/1825"})
            return
        try:
            limit = max(1, min(int((qs.get("limit") or ["60"])[0]), 500))
        except ValueError:
            limit = 60
        base_dir = (Path(self.cfg.report_root) / "analysis").resolve()
        csv_path = base_dir / ("enhanced_shadow_%dd.csv" % window)
        meta_path = base_dir / ("enhanced_shadow_%dd.json" % window)
        if base_dir not in csv_path.parents or not csv_path.exists():
            self._json(404, False, error={"code": "shadow_unavailable",
                                          "message": "尚未生成 %dd 影子榜，请先运行 fundana shadow --window %d" % (window, window)})
            return
        meta = {}
        if meta_path.exists():
            meta = json.loads(meta_path.read_text(encoding="utf-8"))
        with csv_path.open(encoding="utf-8-sig", newline="") as fh:
            rows = list(csv.DictReader(fh))
        meta.update({"research_only": True, "window_days": window, "total": len(rows),
                     "note": "同一套增强准入阈值换窗口复算；不写库、不进 screen_pick、不影响正式发布"})
        self._json(200, True, rows[:limit], meta=meta)

    def _shadow_rank(self, qs) -> None:
        """v9/v10 排序影子（research_only）：读 reports/analysis/shadow_rank 最新一轮。"""
        from ..screen import shadow_rank as shadow_mod
        try:
            limit = max(1, min(int((qs.get("limit") or ["40"])[0]), 200))
        except ValueError:
            limit = 40
        data = shadow_mod.latest(self.cfg.report_root, limit=limit)
        if not data:
            self._json(404, False, error={
                "code": "shadow_rank_unavailable",
                "message": "尚无 shadow_rank 产物；daily 成功发布后会自动生成"})
            return
        self._json(200, True, data["rows"],
                   meta={**data["meta"], "total": data["total"], "research_only": True})

    def _threshold_evidence(self, qs=None) -> None:
        """F-48：按批次读回阈值证据（原始分位值 / 固定底线 / 母体规模 / winsor）。"""
        from ..screen import engine as screen_engine
        qs = qs or {}
        conn = db.connect(self.cfg)
        batch_id = (qs.get("batch_id") or [""])[0].strip()
        if not batch_id:
            row = conn.execute(
                "SELECT batch_id FROM screen_batch ORDER BY frozen_at DESC LIMIT 1").fetchone()
            batch_id = row["batch_id"] if row else None
        if not batch_id:
            self._json(404, False, error={"code": "no_frozen_batch",
                                           "message": "尚无冻结批次"})
            return
        data = screen_engine.threshold_evidence(conn, batch_id)
        self._json(200, True, data)

    def _forward_cohorts(self, qs) -> None:
        """前瞻队列一览（F-111 附带）：forward.cohort_list 一直存在，但没接线，
        /api/v1/forward/cohorts 长期 404，前端与验收只能读 summary。"""
        from .. import forward as forward_mod
        try:
            limit = int((qs.get("limit") or ["20"])[0])
        except (TypeError, ValueError):
            limit = 20
        limit = max(1, min(limit, 200))
        conn = db.connect(self.cfg)
        try:
            rows = forward_mod.cohort_list(conn, limit=limit)
        except Exception as exc:                          # noqa: BLE001 - 老库无表时降级
            self._json(200, True, {"cohorts": [], "limit": limit},
                       meta={"note": "前瞻队列不可用：%s" % exc})
            return
        self._json(200, True, {"cohorts": rows, "limit": limit},
                   meta={"total": len(rows),
                         "note": "只读；成员数与观测状态按 cohort 现算，不改任何记录"})

    def _strategy_evidence(self) -> None:
        """策略证据（F-50）：把工程有效与研究有效分开，research_only 显式可见。"""
        conn = db.connect(self.cfg)
        self._json(200, True, strategy_evidence.snapshot(
            conn, formula_contract=self._contract()))

    def _contract(self) -> str:
        """当前指标契约。fund_metric 按 (fcode, period_days, formula_contract) 存多版本，
        任何 JOIN 都必须锁定契约，否则同一只基金会出两行（gen12 实测的重复行 bug）。"""
        return str(self.cfg.get("risk", "formula_contract", default="") or "")

    def _tail_contract(self) -> str:
        """当前尾部指标契约。fund_tail_metric 与 fund_metric 一样按 formula_contract
        多版本共存（换契约后旧行不会自动消失），JOIN/COUNT 都必须锁定契约。"""
        return TAIL_CONTRACT

    def _cache_key(self, name: str, extra: str = "") -> str:
        """发布切换即失效：revision 是缓存的第一段 key。"""
        try:
            rev = current_revision(self.cfg).name
        except PublicationError:
            rev = "no-publication"
        return "%s:%s:%s" % (name, rev, extra)

    def _overview(self) -> None:
        cached = cache_get(self._cache_key("overview"), ttl=600.0)
        if cached is not None:
            self._json(200, True, cached)
            return
        conn = db.connect(self.cfg)
        run = conn.execute("SELECT run_id, created_at, base_pass_count, business_date,"
                           " nav_as_of, metric_as_of FROM screen_run"
                           " ORDER BY created_at DESC LIMIT 1").fetchone()
        data: dict = {"screen_run": dict(run) if run else None}
        if run:
            details = {d["code"]: d["detail"] for d in metrics_meta.layer_details()}
            data["layers"] = [{"code": r["layer_reached"],
                               "label": labels_mod.label_layer(r["layer_reached"]),
                               "detail": details.get(r["layer_reached"], ""),
                               "count": r["c"]} for r in conn.execute(
                "SELECT layer_reached, COUNT(*) AS c FROM screen_decision WHERE run_id=?"
                " GROUP BY 1 ORDER BY c DESC", (run["run_id"],))]
            data["boards"] = {r["board"]: r["c"] for r in conn.execute(
                "SELECT board, COUNT(*) AS c FROM screen_pick WHERE run_id=? GROUP BY 1",
                (run["run_id"],))}
            data["styles"] = [{"code": r["style_code"],
                               "label": labels_mod.label_style(r["style_code"]),
                               "count": r["c"]} for r in conn.execute(
                "SELECT style_code, COUNT(*) AS c FROM fund_style GROUP BY 1 ORDER BY c DESC")]
            data["reasons"] = [{"code": r["reason"],
                                "label": labels_mod.label_reason(r["reason"]),
                                "count": r["c"]} for r in conn.execute(
                "SELECT je.value AS reason, COUNT(*) AS c FROM screen_decision,"
                " json_each(screen_decision.reason_codes_json) AS je"
                " WHERE run_id=? GROUP BY 1 ORDER BY c DESC LIMIT 12", (run["run_id"],))]
        clause, tparams = fundtypes.where(column="type_group", cfg=self.cfg)
        data["funds"] = conn.execute(
            f"SELECT COUNT(*) AS c FROM fund WHERE {clause}", tparams).fetchone()["c"]
        types = fundtypes.resolve(cfg=self.cfg)
        nav_cov = freshness.nav_coverage(conn, types=types)
        effective = nav_cov.get("effective_date")
        # F-84：指标横截面的参照日必须是**发布冻结的净值日**，不是重算出来的
        # 旧口径 effective_date。否则概览显示「指标日 12-04」而榜单按 12-10 展示，
        # 两个日期在同一个页面上互相矛盾。
        pub_ref = None
        try:
            row = conn.execute("SELECT nav_as_of FROM publication WHERE status='committed'"
                               " ORDER BY generation DESC LIMIT 1").fetchone()
            pub_ref = row["nav_as_of"] if row else None
        except Exception:                                      # noqa: BLE001
            pub_ref = None
        metric_ref = pub_ref or effective
        metric_cov = (freshness.metric_coverage(
            conn, metric_ref, formula_contract=self.cfg.get("risk", "formula_contract", default=None),
            types=types) if metric_ref else {})
        data["nav"] = dict(conn.execute(
            "SELECT COUNT(*) AS rows, COUNT(DISTINCT fcode) AS funds, MAX(nav_date) AS max_date"
            " FROM fund_nav_daily").fetchone())
        data["nav"].update({
            "last_date": effective or data["nav"].get("max_date"),
            "effective_date": effective,
            "max_date": data["nav"].get("max_date"),
            "coverage_pct": nav_cov.get("effective_coverage_pct"),
            "max_coverage_pct": nav_cov.get("max_coverage_pct"),
            "partial_latest": bool(data["nav"].get("max_date") and effective
                                   and str(data["nav"]["max_date"]) > str(effective)),
        })
        data["freshness"] = {"nav": nav_cov, "metric": metric_cov,
                             "as_of": metric_ref,
                             "as_of_basis": ("published_nav_as_of" if pub_ref else "recomputed"),
                             "recomputed_effective_date": effective,
                             "metric_as_of": metric_cov.get("metric_as_of")}
        try:
            from .. import coverage_evidence
            data["coverage"] = coverage_evidence.latest_status(conn, self.cfg)
        except Exception as exc:                               # noqa: BLE001
            data["coverage"] = {"qualified": None, "status": "unverified",
                                "note": "覆盖证据不可用：%s" % exc}
        try:
            from .. import datasets as datasets_mod
            data["datasets"] = datasets_mod.inventory(
                conn, self.cfg, business_date=(run["business_date"] if run else None))
        except Exception as exc:                               # noqa: BLE001
            data["datasets"] = {"datasets": [], "warnings": ["数据集清单不可用：%s" % exc]}
        data["buyable"] = {r["buyable_state"]: r["c"] for r in conn.execute(
            "SELECT buyable_state, COUNT(*) AS c FROM fund_buyable_daily"
            " WHERE business_date=(SELECT MAX(business_date) FROM fund_buyable_daily) GROUP BY 1")}
        data["holdings"] = dict(conn.execute(
            "SELECT COUNT(DISTINCT code) AS funds, COUNT(*) AS rows FROM src_zqcc_holding").fetchone())
        data["tail"] = dict(conn.execute(
            "SELECT COUNT(*) AS funds,"
            " SUM(CASE WHEN completeness>=1.0 THEN 1 ELSE 0 END) AS full,"
            " ROUND(AVG(completeness),4) AS avg_completeness"
            " FROM fund_tail_metric WHERE window_days=? AND formula_contract=?",
            (TAIL_WINDOW_DAYS, self._tail_contract())).fetchone())
        data["fees"] = dict(conn.execute(
            "SELECT (SELECT COUNT(*) FROM fund_fee_meta) AS funds,"
            " (SELECT COUNT(DISTINCT fcode) FROM fund_fee_tier) AS with_tiers,"
            " (SELECT COUNT(*) FROM fund_fee_tier) AS tiers").fetchone())
        cache_put(self._cache_key("overview"), data)
        self._json(200, True, data)

    def _datasets(self) -> None:
        """F-84：逐数据集列出 scope / as_of / available_at / 来源 / 版本 / 是否冻结。"""
        from .. import datasets as datasets_mod
        conn = db.connect(self.cfg)
        data = datasets_mod.inventory(conn, self.cfg)
        self._json(200, True, data,
                   meta={"source": "datasets.inventory",
                         "note": "frozen_value 是发布时冻结的业务日期；as_of 是库内当前可用日期；"
                                 "available_at 是落库/计算时间，三者不可互相回填"})

    def _coverage_status(self) -> None:
        """F-78：正式净值日 + 覆盖证据 + 资格状态（单一来源，UI 只用这一个）。"""
        from .. import coverage_evidence
        conn = db.connect(self.cfg)
        data = coverage_evidence.latest_status(conn, self.cfg)
        self._json(200, True, data,
                   meta={"source": "coverage_evidence.latest_status",
                         "policy_version": coverage_evidence.SCHEMA_VERSION,
                         "note": "nav_as_of 只由同一天、同一快照、同一基金池的证据证明；"
                                 "qualified=false 表示这一天不满足发布资格"})

    def _coverage(self) -> None:
        conn = db.connect(self.cfg)
        clause, tparams = fundtypes.where(column="type_group", cfg=self.cfg)
        row = conn.execute(f"SELECT COUNT(*) AS funds FROM fund WHERE {clause}",
                           tparams).fetchone()
        nav = conn.execute("SELECT COUNT(*) AS rows, MAX(nav_date) AS max_date"
                           " FROM fund_nav_daily").fetchone()
        types = fundtypes.resolve(cfg=self.cfg)
        nav_cov = freshness.nav_coverage(conn, types=types)
        effective = nav_cov.get("effective_date")
        styles = [{"code": r["style_code"], "label": labels_mod.label_style(r["style_code"]),
                   "count": r["c"]} for r in conn.execute(
            "SELECT style_code, COUNT(*) AS c FROM fund_style GROUP BY 1 ORDER BY c DESC")]
        # Stage 6.2 §六：四口径覆盖率 + 披露节奏分布（只读影子口径，不改生产覆盖率）
        disclosure = None
        try:
            from .. import navcadence as nc_mod
            bd = effective or nav["max_date"]
            ev = nc_mod.evaluate(conn, self.cfg, bd, as_of=bd)
            disclosure = {"as_of": ev.get("as_of"), "pool": ev.get("pool"),
                          "classes": ev.get("classes"), "coverage": ev.get("coverage")}
        except Exception as exc:                         # noqa: BLE001
            disclosure = {"error": str(exc)[:200]}
        self._json(200, True, {"bond_funds": row["funds"],
                               "uncovered_types": fundtypes.uncovered(conn),
                               "nav_rows": nav["rows"],
                               "nav_last_date": effective or nav["max_date"],
                               "nav_effective_date": effective,
                               "nav_max_date": nav["max_date"],
                               "nav_coverage_pct": nav_cov.get("effective_coverage_pct"),
                               "nav_partial_latest": bool(nav["max_date"] and effective
                                                          and str(nav["max_date"]) > str(effective)),
                               "disclosure": disclosure,
                               "styles": styles})

    def _locked(self, qs) -> None:
        conn = db.connect(self.cfg)
        fmt = (qs.get("fmt") or [""])[0].strip().lower()
        page_max = int(self.cfg.get("api", "page_size_max", default=200))
        if fmt == "csv":
            limit, offset = csv_export.MAX_ROWS, 0
        else:
            limit = max(1, min(int((qs.get("limit") or ["200"])[0]), page_max))
            offset = max(0, int((qs.get("offset") or ["0"])[0]))
        lockup = (qs.get("lockup") or [""])[0].strip() or None
        bucket = (qs.get("bucket") or [""])[0].strip() or None
        sort_key = (qs.get("sort") or ["rank"])[0]
        order = (qs.get("order") or ["asc"])[0].lower()
        out = locked_mod.rows(conn, self._contract(), lockup=lockup, bucket=bucket,
                              limit=limit, offset=offset, sort=sort_key, order=order)
        if fmt == "csv":
            body = csv_export.build(csv_export.LOCKED_COLUMNS, out["rows"])
            self._send(200, body, "text/csv; charset=utf-8",
                       {"Content-Disposition": 'attachment; filename="%s"'
                        % csv_export.filename("bond_locked", lockup or "all")})
            return
        self._json(200, True, out, meta={"board": "bond_locked", "total": out["total"]})

    def _decision(self, fcode: str, qs) -> None:
        conn = db.connect(self.cfg)
        row = conn.execute("SELECT 1 FROM fund WHERE fcode=?", (fcode,)).fetchone()
        if not row:
            self._json(404, False, error={"code": "fund_not_found", "message": fcode})
            return
        run_id = (qs.get("run_id") or [None])[0]
        # prev= 指定要对比的历史轮次；不传则默认对比上一轮
        prev_run = (qs.get("prev") or [""])[0].strip() or None
        key = self._cache_key("decision", "%s|%s|%s" % (fcode, run_id or "latest",
                                                         prev_run or "auto"))
        cached = cache_get(key, ttl=600.0)
        if cached is not None:
            self._json(200, True, cached)
            return
        view = decision_mod.view(conn, fcode, run_id, prev_run=prev_run)
        if view is not None:
            # §5.3：决策记录里的指标同样是当前口径；标注发布快照状态，
            # 让"这条决策当时基于的数"和"现在库里的数"能区分。
            view["metric_snapshot"] = metric_snapshot.codes_state(
                conn, [fcode], formula_contract=self._contract())
        if view is None:
            self._json(404, False, error={"code": "no_decision",
                                          "message": "该基金还没有决策记录"})
            return
        cache_put(key, view)
        self._json(200, True, view)

    def _rank_history(self, fcode: str) -> None:
        conn = db.connect(self.cfg)
        row = conn.execute("SELECT 1 FROM fund WHERE fcode=?", (fcode,)).fetchone()
        if not row:
            self._json(404, False, error={"code": "fund_not_found", "message": fcode})
            return
        self._json(200, True, decision_mod.rank_history(conn, fcode))

    def _rankings(self, qs) -> None:
        conn = db.connect(self.cfg)
        board = (qs.get("board") or ["bond_stable"])[0]
        if board not in screen_thresholds.ALL_BOARDS:
            self._json(400, False, error={
                "code": "unknown_board", "board": board,
                "allowed": list(screen_thresholds.ALL_BOARDS)})
            return
        fmt = (qs.get("fmt") or [""])[0].strip().lower()
        page_max = int(self.cfg.get("api", "page_size_max", default=200))
        if fmt == "csv":
            limit, offset = csv_export.MAX_ROWS, 0
        else:
            limit = max(1, min(int((qs.get("limit") or ["50"])[0]), page_max))
            offset = max(0, int((qs.get("offset") or ["0"])[0]))
        keyword = (qs.get("q") or [""])[0].strip()
        style = (qs.get("style") or [""])[0].strip()
        # 排序白名单：只允许已知列，避免拼接注入；NULL 永远排最后
        # 排序白名单覆盖页面上每一个可点列：任何新增列都必须在这里登记，
        # 否则前端点了没反应（或退化成按 rank 排），用户会以为排序坏了。
        sort_map = {
            "rank": "p.rank", "formal_score": "p.formal_score", "rank_score": "p.rank_score",
            "long_score": "json_extract(d.scores_json, '$.long_score')",
            "confidence": "p.confidence",
            "annual_1y": "m.annual_dec", "sharpe": "m.sharpe", "mdd": "m.mdd_dec",
            "sortino": "m.sortino", "calmar": "m.calmar_dec", "positive": "m.positive_ratio_pct",
            "flat": "m.flat_ratio_pct", "non_negative": "m.non_negative_ratio_pct",
            "mdd_3y": "t.mdd_dec", "worst90": "t.worst_rolling90d_pct",
            "tail": "t.completeness", "worst180": "t.worst_rolling180d_pct",
            "worst_day": "t.worst_day_pct", "worst_week": "t.worst_week_pct",
            "month_positive": "t.positive_month_ratio_pct",
            "underwater": "t.max_underwater_obs",
            "scale": "i.asset_scale_billion",
            # 排序按 1 年持有期总成本（ADR-059），与列表展示的 cost_1y_pct 列一致
            "fee": rankings_mod.COST_1Y_SQL,
            "cost_1y": rankings_mod.COST_1Y_SQL, "cost_3y": rankings_mod.COST_3Y_SQL,
            "cost_5y": rankings_mod.COST_5Y_SQL,
            "redemption_1y": "i.redemption_1y_pct",
            "ret_1w": "w1.total_return_pct", "ret_1m": "w2.total_return_pct",
            "ret_3m": "w3.total_return_pct", "ret_6m": "w4.total_return_pct",
            "ret_1y": "m.total_return_pct",
            "annual_1w": "w1.annual_dec", "annual_1m": "w2.annual_dec",
            "annual_3m": "w3.annual_dec", "annual_6m": "w4.annual_dec",
            "annual_3y": "m3.annual_dec", "mdd_3y_metric": "m3.mdd_dec",
            "vol_3y": "m3.vol_dec", "sharpe_3y": "m3.sharpe",
            "annual_5y": "m5.annual_dec", "mdd_5y_metric": "m5.mdd_dec",
            "vol_5y": "m5.vol_dec", "sharpe_5y": "m5.sharpe",
            "share_scale": "i.share_scale_billion",
            "day_pct": "n.growth_pct", "nav_date": "n.nav_date",
            "lockup_days": "i.effective_days",
            "code": "p.fcode", "name": "f.name", "style": "d.style_code",
        }
        # 多列排序：?sort=annual_1y,sharpe&order=desc,desc；键只在白名单里查表，不拼进 SQL
        spec = sorting.parse((qs.get("sort") or [""])[0], (qs.get("order") or [""])[0],
                             sort_map)
        sort_key = spec[0][0]
        order = spec[0][1]
        # 只服务已提交的 publication，而不是“最新一次 screen_run”。
        # 否则 gate 阻断或盘中重跑时，页面会提前展示尚未发布的榜单；
        # 失败保旧（commit.py 的原子切换）必须在 API 层也成立。
        run = conn.execute(
            "SELECT r.run_id, r.business_date,"
            " COALESCE(p.nav_as_of, r.nav_as_of) AS nav_as_of,"
            " COALESCE(p.metric_as_of, r.metric_as_of) AS metric_as_of,"
            " r.freshness_json, p.generation, p.publication_id, p.created_at AS published_at"
            " FROM publication p JOIN screen_run r ON r.run_id=p.run_id"
            " WHERE p.status='committed' ORDER BY p.generation DESC LIMIT 1").fetchone()
        if not run:
            self._json(404, False, error={"code": "no_publication"})
            return
        types = fundtypes.resolve(cfg=self.cfg)
        # F-59：已发布 run 的时效必须分两套。旧实现拿"今天的业务日"评估一条
        # 上周发布的 run，于是 nav_behind_business_date / metric_not_current
        # 挂在已发布产物上——发布当时是及时的，现在当然会旧。这里 at_publication
        # 钉住该 publication 的 nav_as_of，current 才用当前业务日，两者分开报。
        views = freshness.publication_view(
            conn, run["business_date"], run["nav_as_of"], run["metric_as_of"],
            types=types, formula_contract=self._contract())
        fresh = views["at_publication"]
        nav_as_of = run["nav_as_of"] or fresh.get("as_of")
        metric_as_of = run["metric_as_of"] or (fresh.get("metric") or {}).get("metric_as_of")
        where = ["p.run_id=?", "p.board=?"]
        args: list = [run["run_id"], board]
        dedupe = (qs.get("dedupe") or [""])[0].strip()
        clause = rankings_mod.dedupe_clause(dedupe)
        if clause:
            where.append(clause)
        if keyword:
            where.append("(p.fcode LIKE ? OR f.name LIKE ?)")
            args += [f"%{keyword}%", f"%{keyword}%"]
        if style:
            where.append("d.style_code=?")
            args.append(style)
        total = conn.execute(
            "SELECT COUNT(*) AS c FROM screen_pick p JOIN fund f ON f.fcode=p.fcode"
            " LEFT JOIN screen_run_input i ON i.run_id=p.run_id AND i.fcode=p.fcode"
            " LEFT JOIN screen_decision d ON d.run_id=p.run_id AND d.fcode=p.fcode"
            " WHERE " + " AND ".join(where), args).fetchone()["c"]
        # 行 SQL 在 rankings.ROW_SQL（五个周期的 JOIN 与契约锁都在那里）：
        # 7 天的年化会被放大成三位数（一周 +0.5% ≈ 年化 26%），收益与年化两列都给。
        contract = self._contract()
        # 尾部指标有独立契约版本，不能用风险契约去锁（否则 t.* 全为 NULL）。
        tail_contract = self._tail_contract()
        # 发布日与指标日必须钉住：run 之后的净值/指标不能被榜单读到。
        nav_cut = nav_as_of or "9999-12-31"
        metric_cut = metric_as_of or "9999-12-31"
        row_params: list = [nav_cut]
        for _ in range(7):
            row_params += [contract, metric_cut]
        row_params += [TAIL_WINDOW_DAYS, tail_contract, metric_cut]
        # 2026.12.5：不在 SQL 里排序/分页 —— 榜单行随后会被发布快照值替换
        # （apply_ranking_rows）。若 SQL 按实时 fund_metric 排序，页面展示值与排序
        # 不一致（观察榜按一年收益降序时，展示 8.81% 的 000465 实际排在第 19 行，
        # CSV 同样错序）。先取该榜全量（单榜最多百余只），快照回放后再用
        # sorting.sort_rows 按同一白名单排序并分页，保证展示值、顺序、导出三处一致。
        rows = conn.execute(
            rankings_mod.ROW_SQL + " WHERE " + " AND ".join(where)
            + " ORDER BY p.rank ASC",
            row_params + args).fetchall()
        fam_counts = rankings_mod.family_member_count(conn, run["run_id"], board)
        out = []
        for r in rows:
            item = dict(r)
            item["style_label"] = labels_mod.label_style(item.get("style_code"))
            item["lockup_label"] = labels_mod.label_lockup(item.get("lockup_type"))
            item["family_members"] = fam_counts.get(item.get("family_id"), 1)
            # P0-2：不可比净值曲线旗标。缺失记录视为可比（旧库兼容），但不会伪装成
            # “无风险”；前端/CSV 用 flags 明确展示为什么这条曲线不能按同一把尺子排序。
            raw_flags = item.pop("metric_flags_json", None)
            try:
                flags = json.loads(raw_flags) if raw_flags else []
            except (TypeError, ValueError, json.JSONDecodeError):
                flags = []
            item["metric_flags"] = [str(x) for x in flags] if isinstance(flags, list) else []
            item["metric_comparable"] = (True if item.get("metric_comparable") is None
                                          else bool(item.get("metric_comparable")))
            metric_end = item.get("metric_end_date")
            item["metric_stale"] = bool(metric_end and metric_as_of
                                        and str(metric_end) < str(metric_as_of))
            item["nav_stale"] = bool(item.get("nav_date") and nav_as_of
                                     and str(item["nav_date"]) < str(nav_as_of))
            # D-124：比率的三态（原始/截断/不可估计）+ 分母可靠性随行下发。
            # 前端不得再从"值等于 cap"反推截断，也不能把截断值当真实值展示。
            item["ratio"] = reliability_mod.view(
                item, mar=float(self.cfg.get("risk", "mar", default=0.0)))
            # CSV 与列表共用同一份判定：导出表也必须能区分原始值与截断值，
            # 否则"屏幕上 ≥10、导出里 10.00"就是两套口径。
            for _rk in ("sharpe", "sortino", "calmar"):
                _rv = item["ratio"].get(_rk) or {}
                item["ratio_%s_text" % _rk] = _rv.get("text")
                item["ratio_%s_reliability" % _rk] = _rv.get("reliability")
            # P0-3：独立风险门结果。risk 是完整明细，risk_status/risk_flags 是列表页
            # 与 CSV 用的摘要；旧库没有该列时保持 None，不伪造“无风险”。
            raw_risk = item.pop("risk_json", None)
            try:
                risk = json.loads(raw_risk) if raw_risk else None
            except (TypeError, ValueError, json.JSONDecodeError):
                risk = None
            item["risk"] = risk if isinstance(risk, dict) else None
            risk_summary = (item["risk"] or {}).get("summary") or {}
            item["risk_status"] = risk_summary.get("status")
            item["risk_blocked"] = bool(risk_summary.get("blocked"))
            # F-110：风险结论的证据强度随结论一起下发。"risk_status=ok" 不等于
            # 完整披露已确认安全；holdings_scope/top5_partial + lower_bound 时，
            # 类别权重只是下界，未出现的类别不等于 0。
            item["risk_scope"] = risk_summary.get("holdings_scope")
            item["risk_basis"] = risk_summary.get("holdings_basis")
            item["risk_certified_absence"] = risk_summary.get("certified_absence")
            item["risk_flags"] = [str(f.get("code")) for f in
                                  ((item["risk"] or {}).get("flags") or [])
                                  if f.get("status") in ("block", "watch")]
            hel = ((item["risk"] or {}).get("holdings_eligibility") or {})
            item["holdings_state"] = hel.get("state")
            item["holdings_label"] = hel.get("label")
            item["holdings_qualified"] = hel.get("qualified")
            item["unknown_constraints"] = hel.get("unknown_constraints") or []
            item["violated_constraints"] = hel.get("violated_constraints") or []
            item["limited_constraints"] = hel.get("limited_constraints") or []
            # 3/5 年证据：有效年数缺失时用 n_obs/252 兜底；覆盖率只表示窗口覆盖，
            # 不表示数据质量；<90% 不冒充完整窗口，前端/客户看到 is_full=False。
            for prefix, target in (("3y", 3.0), ("5y", 5.0)):
                years = item.get("effective_years_" + prefix)
                n_obs = item.get("n_obs_" + prefix)
                if years is None and n_obs:
                    years = float(n_obs) / 252.0
                ratio = None if years is None else max(0.0, min(1.0, float(years) / target))
                item["coverage_ratio_" + prefix] = None if ratio is None else round(ratio, 4)
                item["is_full_" + prefix] = bool(ratio is not None and ratio >= 0.90)
            out.append(item)
        # 可申购状态：fund_buyable_daily 的最新交易日按代码一次补齐。
        # 榜单页把「可申购」作为核心列，之前这一列永远是「未提供」——数据在库里，
        # 只是没有 join 进来，等于让用户以为系统不知道能不能买。
        self._attach_buyable(conn, out)
        # Stage 6.18 §5.3：指标值必须回放到发布快照。fund_metric 原地覆盖，
        # 发布后任何一次 repair 都会让"当前指标"与"当时分数"错配；这里把
        # 展示值换成快照值，并逐行标 metric_state（行里已带，CSV 同步可见）。
        metric_snapshot_meta = metric_snapshot.apply_ranking_rows(
            conn, run["run_id"], out, formula_contract=contract,
            metric_as_of=metric_as_of)
        # 快照回放之后排序：排序键取页面真正展示的值（与 SQL 同一白名单/NULLS LAST）。
        out = sorting.sort_rows(out, spec)
        holdings_summary = {"violation": 0, "unknown": 0, "limited": 0,
                            "qualified": 0, "no_conclusion": 0}
        for _r in out:
            _hs = _r.get("holdings_state")
            if _hs == "holdings_violation":
                holdings_summary["violation"] += 1
            elif _hs == "holdings_unknown":
                holdings_summary["unknown"] += 1
            elif _hs == "holdings_limited":
                holdings_summary["limited"] += 1
            elif _hs in ("holdings_qualified", "holdings_ok"):
                holdings_summary["qualified"] += 1
            else:
                holdings_summary["no_conclusion"] += 1
        if fmt == "csv":
            out = out[:limit]
            view = (qs.get("view") or ["core"])[0].strip().lower()
            if view == "full":
                body = csv_export.build(csv_export.RANKING_COLUMNS, out)
                fname = csv_export.filename("bond_rankings_full", board)
            else:
                for r in out:
                    r["publication_generation"] = run["generation"]
                    r["publication_id"] = run["publication_id"]
                    r["nav_as_of"] = nav_as_of
                    r["metric_as_of"] = metric_as_of
                body = csv_export.build(csv_export.RANKING_CORE_COLUMNS, out)
                fname = csv_export.filename("bond_rankings_core", board)
            self._send(200, body, "text/csv; charset=utf-8",
                       {"Content-Disposition": 'attachment; filename="%s"'
                        % fname})
            return
        out = out[offset:offset + limit]
        from .. import board_catalog as board_catalog_mod
        self._json(200, True, out,
                   meta={"run_id": run["run_id"], "board": board,
                         "board_label": labels_mod.label_board(board), "total": total,
                         "limit": limit, "offset": offset, "dedupe": dedupe or None,
                         "nav_as_of": nav_as_of, "metric_as_of": metric_as_of,
                         "generation": run["generation"],
                         "published_at": run["published_at"],
                         "holdings_summary": holdings_summary,
                         "board_view": board_catalog_mod.view_meta(board),
                         # freshness_status 仍指"发布时点是否及时"，保留旧键名兼容；
                         # 当前时效另给 freshness_current，不再混为一谈。
                         "freshness_status": fresh.get("status"),
                         "freshness_warnings": fresh.get("warnings"),
                         "freshness_scope": "at_publication",
                         "freshness_current": {
                             "status": (views["current"] or {}).get("status"),
                             "warnings": (views["current"] or {}).get("warnings"),
                             "business_date": (views["current"] or {}).get("business_date"),
                             "nav_as_of": (views["current"] or {}).get("as_of"),
                             "metric_as_of": ((views["current"] or {}).get("metric") or {}
                                              ).get("metric_as_of"),
                         },
                         "freshness_derived": views["derived"],
                         # F-64（D-66）：`confidence` 列是 0–100 的数据质量分（饱和值
                         # 80.954），不是置信概率，也不是批次/风格级统计。语义写进 meta，
                         # 前端徽章据此标注，旧字段名保留兼容。
                         "confidence_scope": "data_quality_score",
                         "confidence_note": "数据质量分（0-100，越高表示净值/缺口/新鲜度/"
                                            "指标/画像越完整），不参与排序，不代表收益概率",
                         "sort": sort_key, "order": order,
                         "sort_spec": [{"key": k, "order": o} for k, o in spec],
                         "metric_snapshot": metric_snapshot_meta,
                         "strategy": strategy_evidence.snapshot(
                             conn, formula_contract=contract)})


    def _performance_ranking(self, qs) -> None:
        """Stage 6.40：唯一公开名单（历史表现规则，不展示候选分层）。"""
        import csv as _csv
        import io as _io
        from ..screen import performance as perf
        conn = db.connect(self.cfg)
        try:
            pub = conn.execute(
                "SELECT p.generation, p.publication_id, p.run_id, p.nav_as_of, p.metric_as_of,"
                " p.created_at AS published_at, r.business_date, r.screen_contract,"
                " r.universe_count, r.base_pass_count, r.formal_count,"
                " r.formula_contract, r.context_id"
                " FROM publication p JOIN screen_run r ON r.run_id=p.run_id"
                " WHERE p.status='committed' ORDER BY p.generation DESC LIMIT 1").fetchone()
            if not pub:
                self._json(404, False, error={"code": "no_publication"})
                return
            run = dict(pub)
            if str(run.get("screen_contract") or "") != perf.SCREEN_CONTRACT:
                self._json(404, False, error={
                    "code": "performance_not_published",
                    "message": "当前正式发布仍为历史规则版本，表现名单尚未发布"})
                return
            run_id = run["run_id"]
            rows = []
            for r in conn.execute(
                "SELECT p.rank, p.fcode, f.name, d.style_code, d.scores_json,"
                " d.reason_codes_json, i.family_id, i.purchase_status, i.buyable_state,"
                " i.as_of AS input_as_of"
                " FROM screen_pick p JOIN fund f ON f.fcode=p.fcode"
                " JOIN screen_decision d ON d.run_id=p.run_id AND d.fcode=p.fcode"
                " LEFT JOIN screen_run_input i ON i.run_id=p.run_id AND i.fcode=p.fcode"
                " WHERE p.run_id=? AND p.board=? ORDER BY p.rank",
                (run_id, perf.FORMAL_BOARD)).fetchall():
                sc = json.loads(r["scores_json"] or "{}")
                ps = str(r["purchase_status"] or "")
                state = r["buyable_state"]
                buy = ("限大额" if "限" in ps else
                       ("暂停申购" if ("暂停" in ps or state == "confirmed_no") else
                        ("可申购" if state == "confirmed_yes" else "待确认")))
                item = {
                    "rank": r["rank"], "fcode": r["fcode"], "name": r["name"],
                    "style_code": r["style_code"],
                    "style_label": labels_mod.label_style(r["style_code"]),
                    "category_rank": sc.get("category_rank"),
                    "category_n": sc.get("category_n"),
                    "category_median_annual_3y_pct": sc.get("category_median_annual_3y_pct"),
                    "category_mdd_cap_pct": sc.get("category_mdd_cap_pct"),
                    "mdd_calibration_asof": sc.get("mdd_calibration_asof"),
                    "annual_3y_pct": sc.get("annual_3y_pct"),
                    "mdd_3y_pct": sc.get("mdd_3y_pct"),
                    "annual_1y_pct": sc.get("annual_1y_pct"),
                    "total_return_3y_pct": sc.get("total_return_3y_pct"),
                    "metric_end_date": (sc.get("coverage") or {}).get("metric_end_date"),
                    "effective_years_3y": (sc.get("coverage") or {}).get("effective_years_3y"),
                    "family_id": r["family_id"], "purchase_status": ps,
                    "buyable_state": state, "buyable_label": buy,
                    "input_as_of": r["input_as_of"],
                }
                q = ((qs.get("q") or [""])[0] or "").strip().lower()
                style = ((qs.get("style") or [""])[0] or "").strip()
                if q and q not in item["fcode"].lower() and q not in str(item["name"]).lower():
                    continue
                if style and style != item["style_code"]:
                    continue
                rows.append(item)
            fmt = ((qs.get("fmt") or [""])[0] or "").lower()
            if fmt == "csv":
                buf = _io.StringIO()
                buf.write("\ufeff")
                cols = ["rank", "fcode", "name", "style_label", "category_rank", "annual_3y_pct",
                        "mdd_3y_pct", "annual_1y_pct", "total_return_3y_pct",
                        "category_median_annual_3y_pct", "category_mdd_cap_pct",
                        "metric_end_date", "buyable_label", "family_id"]
                w = _csv.DictWriter(buf, fieldnames=cols, extrasaction="ignore")
                w.writeheader()
                for it in rows:
                    w.writerow(it)
                self._send(200, buf.getvalue().encode("utf-8"), "text/csv; charset=utf-8",
                           {"Content-Disposition": 'attachment; filename="bond_performance_%s.csv"'
                                                   % run["nav_as_of"]})
                return
            # 分类分布与规则来自冻结分数，不重新计算
            cats: dict[str, dict[str, Any]] = {}
            for r in conn.execute(
                "SELECT d.style_code, d.scores_json FROM screen_decision d"
                " JOIN screen_pick p ON p.run_id=d.run_id AND p.fcode=d.fcode"
                " WHERE d.run_id=? AND p.board=?", (run_id, perf.FORMAL_BOARD)):
                sc = json.loads(r["scores_json"] or "{}")
                style = r["style_code"]
                ent = cats.setdefault(style, {
                    "style_code": style, "style_label": labels_mod.label_style(style),
                    "selected": 0, "n": sc.get("category_n"),
                    "median_annual_3y_pct": sc.get("category_median_annual_3y_pct"),
                    "mdd_cap_pct": sc.get("category_mdd_cap_pct")})
                ent["selected"] += 1
            total_row = conn.execute(
                "SELECT COUNT(*) AS n FROM screen_pick WHERE run_id=? AND board=?",
                (run_id, perf.FORMAL_BOARD)).fetchone()
            data = {
                "strategy": perf.STRATEGY, "screen_contract": perf.SCREEN_CONTRACT,
                "evidence_level": "LEVEL_1_RESEARCH",
                "basis": "historical_performance_only",
                "predictive_validation": False,
                "rule": {
                    "window": "同一截止日的三年复权总收益与同窗最大回撤",
                    "select": "三年年化为正、达到同类中位数、三年最大回撤不超过本类冻结上限",
                    "mdd_caps_pct": {k: round(v * 100, 3) for k, v in perf.MDD_CAP_DEC.items()},
                    "calibration_asof": perf.CALIBRATION_ASOF,
                    "category_min_n": perf.MIN_CATEGORY_N,
                    "company_cap": None, "tiered_candidates": False,
                },
                "generation": run["generation"], "publication_id": run["publication_id"],
                "run_id": run_id, "business_date": run["business_date"],
                "nav_as_of": run["nav_as_of"], "metric_as_of": run["metric_as_of"],
                "published_at": run["published_at"],
                "counts": {"universe": run["universe_count"],
                           "eligible_representatives": run["base_pass_count"],
                           "selected": total_row["n"] if total_row else 0,
                           "categories": len(cats)},
                "categories": sorted(cats.values(), key=lambda x: x["style_code"]),
                "rows": rows,
            }
            self._json(200, True, data, meta={
                "total": len(rows), "board": "performance", "source": "committed_publication",
                "read_only": True})
        finally:
            conn.close()

    def _performance_fund(self, qs) -> None:
        """单只基金在表现规则下的冻结证据；只读。"""
        from ..screen import performance as perf
        code = ((qs.get("code") or [""])[0] or "").strip()
        if not code:
            self._json(400, False, error={"code": "bad_request", "message": "缺少 code"})
            return
        conn = db.connect(self.cfg)
        try:
            run_id = ((qs.get("run_id") or [""])[0] or "").strip() or None
            if not run_id:
                row = conn.execute(
                    "SELECT run_id FROM publication WHERE status='committed'"
                    " ORDER BY generation DESC LIMIT 1").fetchone()
                run_id = row["run_id"] if row else None
            if not run_id:
                self._json(404, False, error={"code": "no_publication"})
                return
            run = conn.execute(
                "SELECT run_id, screen_contract, nav_as_of, metric_as_of, generation"
                " FROM (SELECT r.*, p.generation AS generation FROM screen_run r"
                "       JOIN publication p ON p.run_id=r.run_id AND p.status='committed'"
                "       WHERE r.run_id=? ORDER BY p.generation DESC LIMIT 1)",
                (run_id,)).fetchone()
            if not run or run["screen_contract"] != perf.SCREEN_CONTRACT:
                self._json(404, False, error={"code": "performance_not_published",
                                               "message": "不是表现规则发布"})
                return
            row = conn.execute(
                "SELECT d.fcode, f.name, d.style_code, d.layer_reached, d.passed,"
                " d.reason_codes_json, d.scores_json, d.thresholds_json,"
                " i.purchase_status, i.buyable_state, i.family_id,"
                " i.as_of AS input_as_of, p.rank"
                " FROM screen_decision d JOIN fund f ON f.fcode=d.fcode"
                " LEFT JOIN screen_run_input i ON i.run_id=d.run_id AND i.fcode=d.fcode"
                " LEFT JOIN screen_pick p ON p.run_id=d.run_id AND p.fcode=d.fcode"
                "   AND p.board=?"
                " WHERE d.run_id=? AND d.fcode=?", (perf.FORMAL_BOARD, run_id, code)).fetchone()
            if not row:
                self._json(404, False, error={"code": "no_decision",
                                               "message": "本轮没有该基金的筛选记录"})
                return
            sc = json.loads(row["scores_json"] or "{}")
            try:
                reasons = json.loads(row["reason_codes_json"] or "[]")
            except (TypeError, ValueError):
                reasons = []
            th = json.loads(row["thresholds_json"] or "{}").get("performance") or {}
            ps = str(row["purchase_status"] or "")
            state = row["buyable_state"]
            buy = ("限大额" if "限" in ps else
                   ("暂停申购" if ("暂停" in ps or state == "confirmed_no") else
                    ("可申购" if state == "confirmed_yes" else "待确认")))
            self._json(200, True, {
                "fcode": row["fcode"], "name": row["name"], "run_id": run_id,
                "generation": run["generation"], "nav_as_of": run["nav_as_of"],
                "metric_as_of": run["metric_as_of"], "strategy": perf.STRATEGY,
                "selected": bool(row["passed"]), "rank": row["rank"],
                "style_code": row["style_code"], "style_label": labels_mod.label_style(row["style_code"]),
                "scores": sc,
                "reasons": [{"code": c, "label": labels_mod.label_reason(c)}
                            for c in ([] if row["passed"] else reasons)],
                "checks": {k: v for k, v in th.items() if k != "_meta"},
                "rule_meta": th.get("_meta") or {},
                "purchase_status": ps, "buyable_state": state, "buyable_label": buy,
                "family_id": row["family_id"], "input_as_of": row["input_as_of"],
                "link": "#/fund/%s?run_id=%s" % (row["fcode"], run_id),
            })
        finally:
            conn.close()

    @staticmethod
    def _attach_buyable(conn, rows) -> None:
        """给榜单行补当前申赎状态，同时保留筛选快照里的冻结状态。

        冻结状态（screen_run_input.buyable_state/purchase_status）代表当时决策依据；
        当前状态另放 current_buyable_*，供用户看最新可投性，不得反向覆盖历史字段。
        旧行没有冻结状态时才沿用旧行为回退到最新快照并标 buyable_source。
        """
        import sqlite3                      # 本模块只在运行时读库，模块级不引 sqlite3
        if not rows:
            return
        try:
            latest = conn.execute(
                "SELECT MAX(business_date) FROM fund_buyable_daily").fetchone()[0]
        except sqlite3.Error:
            latest = None
        if not latest:
            return
        codes = [r.get("fcode") for r in rows if r.get("fcode")]
        if not codes:
            return
        marks = ",".join("?" for _ in codes)
        try:
            state = {r["fcode"]: dict(r) for r in conn.execute(
                "SELECT fcode, buyable_state, purchase_status FROM fund_buyable_daily"
                " WHERE business_date=? AND fcode IN (%s)" % marks, [latest] + codes)}
        except sqlite3.Error:
            return
        for r in rows:
            live = state.get(r.get("fcode")) or {}
            st = live.get("buyable_state")
            r["current_buyable_state"] = st
            r["current_buyable_label"] = labels_mod.label_buyable(st) if st else "未提供"
            r["current_buyable_as_of"] = latest if st else None
            if r.get("buyable_state"):
                # 冻结状态优先；限大额来自 purchase_status，不能只按 confirmed_yes 显示可申购。
                ps = str(r.get("purchase_status") or "")
                if "限" in ps:
                    r["buyable_label"] = "限大额"
                elif "暂停" in ps or r.get("buyable_state") == "confirmed_no":
                    r["buyable_label"] = "暂停申购"
                else:
                    r["buyable_label"] = labels_mod.label_buyable(r.get("buyable_state"))
                r["buyable_source"] = "frozen_input"
                r["buyable_as_of"] = r.get("input_as_of")
            else:
                r["buyable_state"] = st
                r["buyable_label"] = labels_mod.label_buyable(st) if st else "未提供"
                r["buyable_as_of"] = latest if st else None
                r["buyable_source"] = "current_fallback" if st else "unavailable"

    # ── 长期跟踪榜 ─────────────────────────────────────────
    def _tracker(self, qs) -> None:
        from .. import tracker as tracker_mod
        conn = db.connect(self.cfg)
        board = (qs.get("board") or [""])[0].strip() or None
        limit = max(1, min(int((qs.get("limit") or ["50"])[0]),
                           int(self.cfg.get("api", "page_size_max", default=200))))
        offset = max(0, int((qs.get("offset") or ["0"])[0]))
        active_only = (qs.get("include_exited") or [""])[0] not in ("1", "true")
        data = tracker_mod.current(conn, board=board, limit=limit, offset=offset,
                                   active_only=active_only,
                                   formula_contract=self._contract() or None)
        for r in data["rows"]:
            r["style_label"] = labels_mod.label_style(r.get("style_code"))
            r["board_label"] = labels_mod.label_board(r.get("last_board"))
            r["status_label"] = "在榜" if r.get("status") == "active" else "已退出"
        data["summary"] = tracker_mod.summary(conn)
        data["limit"], data["offset"] = limit, offset
        self._json(200, True, data)

    def _tracker_fund(self, fcode: str) -> None:
        from .. import tracker as tracker_mod
        conn = db.connect(self.cfg)
        data = tracker_mod.history(conn, fcode)
        if not data["tracker"] and not data["events"]:
            self._json(404, False, error={"code": "not_found", "message": fcode})
            return
        for e in data["events"]:
            e["board_label"] = labels_mod.label_board(e.get("board"))
        self._json(200, True, data)

    # ── 收藏（唯一可写业务表） ─────────────────────────────
    def _watch_item(self, item: dict) -> dict:
        item = dict(item or {})
        item["style_label"] = labels_mod.label_style(item.get("style_code"))
        item["buyable_label"] = labels_mod.label_buyable(item.get("buyable_state"))
        return item

    def _watchlist(self, qs=None) -> None:
        """自选清单。group= 过滤（空串=未分组），fmt=csv 直接下载。"""
        conn = db.connect(self.cfg)
        qs = qs or {}
        # 三态必须分清：不传 group = 全部；group= 空串 = 只看未分组；group=名字 = 该组。
        raw_group = qs.get("group")
        group = None if raw_group is None else raw_group[0]
        fmt = (qs.get("fmt") or [""])[0].strip().lower()
        q = ((qs.get("q") or [""])[0] or "").strip().lower()
        # 2026.12.5：快捷筛选（quick）与页面同义，CSV 导出必须与页面显示同一批行：
        # changed=本期榜单有变化（非 held）；formal=仍在正式榜（非 exited）；
        # unavailable=不可申购/待确认。
        quick = ((qs.get("quick") or [""])[0] or "").strip().lower()
        rows = watchlist_mod.list_filtered(conn, self._contract(), group)
        if q:   # 池内搜索：代码或名称包含；页面过滤与 CSV 下载共用同一规则
            rows = [r for r in rows
                    if q in str(r.get("fcode") or "").lower()
                    or q in str(r.get("name") or "").lower()]
        items = [self._watch_item(r) for r in rows]
        # 给自选行附带本期正式榜变化（持有/重新入榜/新入榜/退出），用于前端筛选与提示。
        try:
            pub = conn.execute("SELECT publication_id FROM publication WHERE status='committed'"
                               " ORDER BY generation DESC LIMIT 1").fetchone()
            if pub and items:
                evs = {r["fcode"]: dict(r) for r in conn.execute(
                    "SELECT fcode,change,board,rank FROM screening_tracker_event"
                    " WHERE publication_id=?", (pub["publication_id"],))}
                for it in items:
                    ev = evs.get(it["fcode"])
                    it["ranking_change"] = ev["change"] if ev else None
                    it["ranking_board_label"] = (labels_mod.label_board(ev["board"])
                                                  if ev and ev.get("board") else None)
                    it["ranking_rank"] = ev.get("rank") if ev else None
        except Exception:                                 # noqa: BLE001
            pass
        if quick == "changed":
            items = [it for it in items
                     if it.get("ranking_change") and it.get("ranking_change") != "held"]
        elif quick == "formal":
            items = [it for it in items
                     if it.get("ranking_change") and it.get("ranking_change") != "exited"]
        elif quick == "unavailable":
            items = [it for it in items if it.get("buyable_state") != "confirmed_yes"]
        label = group or ""
        if fmt == "csv":
            body = csv_export.build(csv_export.WATCHLIST_COLUMNS, items)
            suffix = "all" if raw_group is None else (group or "ungrouped")
            self._send(200, body, "text/csv; charset=utf-8",
                       {"Content-Disposition": 'attachment; filename="%s"'
                        % csv_export.filename("watchlist", suffix)})
            return
        groups = watchlist_mod.groups(conn)
        self._json(200, True, {"items": items, "count": len(items),
                               "group": label or None,
                               "groups": groups,
                               "total": sum(g["count"] for g in groups) or len(items)},
                   meta={"groups": groups})

    def _watchlist_update(self, fcode: str, body) -> None:
        """改备注/分组。只接受 note / group_name，未知字段忽略而不是报错。"""
        conn = db.connect(self.cfg)
        if not conn.execute("SELECT 1 FROM fund_watchlist WHERE fcode=?", (fcode,)).fetchone():
            self._json(404, False, error={"code": "not_found", "message": fcode})
            return
        note = body.get("note") if "note" in body else None
        group = body.get("group_name") if "group_name" in body else None
        if isinstance(note, str) and len(note) > 200:
            self._json(400, False, error={"code": "bad_request",
                                          "message": "备注最多 200 字"})
            return
        if isinstance(group, str) and len(group) > 40:
            self._json(400, False, error={"code": "bad_request",
                                          "message": "分组名最多 40 字"})
            return
        item = watchlist_mod.update_item(conn, fcode, self._contract(),
                                         note=note, group_name=group)
        if not item:
            self._json(404, False, error={"code": "not_found", "message": fcode})
            return
        self._json(200, True, self._watch_item(item))

    def _watchlist_add(self, body) -> None:
        conn = db.connect(self.cfg)
        try:
            item = watchlist_mod.add(conn, body.get("fcode") or "", self._contract(),
                                     body.get("source") or "manual", body.get("note"),
                                     body.get("group_name"))
        except watchlist_mod.WatchlistError as exc:
            self._json(400, False, error={"code": "watchlist_rejected", "message": str(exc)})
            return
        self._json(201, True, self._watch_item(item))

    def _watchlist_remove(self, fcode: str) -> None:
        conn = db.connect(self.cfg)
        if not watchlist_mod.remove(conn, fcode):
            self._json(404, False, error={"code": "not_found", "message": fcode})
            return
        self._json(200, True, {"removed": fcode})

    def _watchlist_group_update(self, name: str, body) -> None:
        """整组改名/移动：只改 group_name，不删基金；空串 = 移到未分组。"""
        conn = db.connect(self.cfg)
        nn = body.get("name")
        if not isinstance(nn, str):
            self._json(400, False, error={"code": "bad_request", "message": "name 必须为字符串"})
            return
        if len(nn.strip()) > 40:
            self._json(400, False, error={"code": "bad_request", "message": "分组名最多 40 字"})
            return
        try:
            moved = watchlist_mod.rename_group(conn, name, nn)
        except watchlist_mod.WatchlistError as exc:
            self._json(400, False, error={"code": "watchlist_rejected", "message": str(exc)})
            return
        if not moved:
            self._json(404, False, error={"code": "not_found", "message": name})
            return
        self._json(200, True, {"renamed": name, "to": nn.strip() or None, "moved": moved})

    def _watchlist_group_delete(self, name: str) -> None:
        """删除分组 = 组内基金移到未分组，不删基金。"""
        conn = db.connect(self.cfg)
        try:
            moved = watchlist_mod.delete_group(conn, name)
        except watchlist_mod.WatchlistError as exc:
            self._json(400, False, error={"code": "watchlist_rejected", "message": str(exc)})
            return
        if not moved:
            self._json(404, False, error={"code": "not_found", "message": name})
            return
        self._json(200, True, {"deleted_group": name, "kept": moved})

    def _nav_rows(self, fcode: str, qs) -> None:
        """逐日净值明细：默认全历史，可用 start/end 收窄，分页返回。"""
        conn = db.connect(self.cfg)
        if not conn.execute("SELECT 1 FROM fund WHERE fcode=?", (fcode,)).fetchone():
            self._json(404, False, error={"code": "not_found", "message": fcode})
            return
        def _int(name, default):
            raw = (qs.get(name) or [""])[0]
            return int(raw) if raw.isdigit() else default
        try:
            data = series_mod.nav_rows(
                conn, fcode,
                start=(qs.get("start") or [""])[0] or None,
                end=(qs.get("end") or [""])[0] or None,
                page=_int("page", 1), page_size=_int("page_size", series_mod.DEFAULT_PAGE_SIZE))
        except series_mod.RangeError as exc:
            self._json(400, False, error={"code": "bad_request", "message": str(exc)})
            return
        self._json(200, True, data)

    def _periods(self, fcode: str, qs) -> None:
        """周/月/年净值涨跌聚合（复投口径 + 单位净值对照 + 期内最大回撤）。"""
        conn = db.connect(self.cfg)
        if not conn.execute("SELECT 1 FROM fund WHERE fcode=?", (fcode,)).fetchone():
            self._json(404, False, error={"code": "not_found", "message": fcode})
            return
        granularity = (qs.get("granularity") or ["month"])[0]
        raw_limit = (qs.get("limit") or ["120"])[0]
        limit = int(raw_limit) if raw_limit.isdigit() else 120
        try:
            data = periods_mod.period_rows(conn, fcode, granularity, limit)
        except periods_mod.PeriodError as exc:
            self._json(400, False, error={"code": "bad_request", "message": str(exc)})
            return
        self._json(200, True, data)

    def _nav_series(self, fcode: str, qs) -> None:
        conn = db.connect(self.cfg)
        if not conn.execute("SELECT 1 FROM fund WHERE fcode=?", (fcode,)).fetchone():
            self._json(404, False, error={"code": "not_found", "message": fcode})
            return
        try:
            days = int((qs.get("days") or ["1095"])[0])
        except ValueError:
            self._json(400, False, error={"code": "bad_request", "message": "days 必须是整数"})
            return
        if days < 30 or days > 3650:
            self._json(400, False, error={"code": "bad_request", "message": "days 需在 [30,3650]"})
            return
        data = series_mod.nav_series(conn, fcode, days)
        self._json(200, True, data, meta={"days": days, "downsampled": data["downsampled"]})

    def _cost(self, fcode: str, qs) -> None:
        conn = db.connect(self.cfg)
        try:
            amount = float((qs.get("amount") or ["10000"])[0])
            days = int((qs.get("holding_days") or ["30"])[0])
            max_dd_raw = (qs.get("max_drawdown") or [""])[0]
            max_dd = float(max_dd_raw) if max_dd_raw else None
        except ValueError:
            self._json(400, False, error={"code": "bad_request",
                                          "message": "amount/holding_days/max_drawdown 必须是数字"})
            return
        if not (0 < amount <= 1e9) or days < 0 or days > 36500:
            self._json(400, False, error={"code": "bad_request",
                                          "message": "amount 需在 (0,1e9]，holding_days 需在 [0,36500]"})
            return
        if not conn.execute("SELECT 1 FROM fund WHERE fcode=?", (fcode,)).fetchone():
            self._json(404, False, error={"code": "not_found", "message": fcode})
            return
        q = fee_model.quote(conn, fcode, amount, days, user_max_drawdown=max_dd,
                            formula_contract=self._contract(),
                            max_gap_days=int(self.cfg.get("risk", "max_gap_days", default=14) or 0) or None,
                            coverage_grace_days=int(self.cfg.get("risk", "coverage_grace_days", default=7)))
        schedule = {
            "meta": dict(conn.execute("SELECT * FROM fund_fee_meta WHERE fcode=?", (fcode,)).fetchone())
            if conn.execute("SELECT 1 FROM fund_fee_meta WHERE fcode=?", (fcode,)).fetchone() else None,
            "purchase": [dict(x) for x in conn.execute(
                "SELECT tier_no, amount_lo_cny, amount_hi_cny, rate_pct, discount_pct, fixed_cny"
                " FROM fund_fee_tier WHERE fcode=? AND kind='purchase' ORDER BY tier_no", (fcode,))],
            "redemption": [dict(x) for x in conn.execute(
                "SELECT tier_no, days_lo, days_hi, rate_pct FROM fund_fee_tier"
                " WHERE fcode=? AND kind='redemption' ORDER BY tier_no", (fcode,))],
        }
        payload = fee_model.as_dict(q)
        payload["reason_labels"] = [{"code": r, "label": labels_mod.label_reason(r)}
                                    for r in payload.get("reasons") or []]
        self._json(200, True, {**payload, "schedule": schedule},
                   meta={"mode": "scenario", "standard_metric_claim": False})

    # ── 洞察：搜索 / 市场 / 同类分位 / 回撤 / 对比 ─────────
    def _search(self, qs) -> None:
        q = (qs.get("q") or [""])[0].strip()
        try:
            limit = max(1, min(int((qs.get("limit") or ["8"])[0]), 30))
        except ValueError:
            limit = 8
        conn = db.connect(self.cfg)
        self._json(200, True, insights_mod.search(conn, q, limit), meta={"q": q})

    def _market(self) -> None:
        conn = db.connect(self.cfg)
        data = insights_mod.market_summary(conn, self._contract(), self.cfg)
        data["nav_last_date"] = conn.execute(
            "SELECT MAX(nav_date) AS d FROM fund_nav_daily").fetchone()["d"]
        self._json(200, True, data)

    def _peer(self, fcode: str) -> None:
        conn = db.connect(self.cfg)
        if not conn.execute("SELECT 1 FROM fund WHERE fcode=?", (fcode,)).fetchone():
            self._json(404, False, error={"code": "not_found", "message": fcode})
            return
        data = insights_mod.peer_rank(conn, fcode, self._contract())
        data["style_label"] = labels_mod.label_style(data.get("style_code"))
        self._json(200, True, data, meta={"min_peers": insights_mod.MIN_PEERS})

    def _drawdown(self, fcode: str, qs) -> None:
        conn = db.connect(self.cfg)
        if not conn.execute("SELECT 1 FROM fund WHERE fcode=?", (fcode,)).fetchone():
            self._json(404, False, error={"code": "not_found", "message": fcode})
            return
        try:
            days = int((qs.get("days") or ["1095"])[0])
        except ValueError:
            days = 1095
        if days < 30 or days > 3650:
            self._json(400, False, error={"code": "bad_request", "message": "days 需在 [30,3650]"})
            return
        self._json(200, True, insights_mod.drawdown_series(
            conn, fcode, days, cfg=self.cfg, contract=self._contract()))

    def _compare(self, qs) -> None:
        raw = (qs.get("codes") or [""])[0]
        codes = [c.strip() for c in raw.split(",") if c.strip()][:insights_mod.MAX_COMPARE]
        if not codes:
            self._json(400, False, error={"code": "bad_request", "message": "codes 不能为空"})
            return
        conn = db.connect(self.cfg)
        raw_days = (qs.get("days") or [""])[0].strip()
        try:
            days = int(raw_days) if raw_days else 365
        except ValueError:
            days = 365
        data = insights_mod.compare(conn, codes, self._contract(), days=days, cfg=self.cfg)
        # §5.3：对比页拿到的是**当前**指标（研究口径），必须逐只标注它与最近一次
        # 发布快照的关系，否则"新数配旧分"在对比页上完全没有痕迹。
        states = metric_snapshot.codes_state(
            conn, [str(i.get("fcode")) for i in data.get("items") or []
                   if i.get("fcode")], formula_contract=self._contract())
        mar = float(self.cfg.get("risk", "mar", default=0.0))
        for item in data.get("items") or []:
            item["metric_state"] = (states.get("states") or {}).get(str(item.get("fcode")))
            item["ratio"] = reliability_mod.view(item.get("metrics") or {},
                                                 mar=mar, period_days=365)
        data["metric_snapshot"] = states
        self._json(200, True, data, meta={"max": insights_mod.MAX_COMPARE})

    def _validation(self) -> None:
        """跨源核对汇总（§16.1）：当前口径的不一致率 + 最近几日的核对历史。"""
        from ..validate import cross as cross_mod
        conn = db.connect(self.cfg)
        data = cross_mod.summarize(conn)
        data["period"] = cross_mod.period_summary(conn)
        data["recent"] = [dict(r) for r in conn.execute(
            "SELECT business_date, COUNT(*) AS n,"
            " SUM(CASE WHEN status='mismatch' THEN 1 ELSE 0 END) AS mismatch,"
            " SUM(CASE WHEN status='date_lag' THEN 1 ELSE 0 END) AS date_lag,"
            " SUM(CASE WHEN status LIKE 'missing%' THEN 1 ELSE 0 END) AS missing,"
            " MAX(checked_at) AS checked_at FROM nav_cross_check"
            " GROUP BY business_date ORDER BY business_date DESC LIMIT 7")]
        self._json(200, True, data)

    def _forward(self, qs) -> None:
        """前瞻验证汇总（§15）：cohort 数、成熟观测、证据等级。"""
        from .. import forward as forward_mod
        conn = db.connect(self.cfg)
        cohort = (qs.get("cohort") or [None])[0]
        data = forward_mod.summary(conn, cohort)
        data["cohort_list"] = forward_mod.cohort_list(conn)
        self._json(200, True, data)

    def _shadow_forward(self, qs) -> None:
        """v9/v10 同池影子的前瞻观察（research_only，不混入正式证据）。"""
        from .. import shadow_forward as shadow_fwd
        conn = db.connect(self.cfg)
        cohort = (qs.get("cohort") or [None])[0]
        data = shadow_fwd.summary(conn, cohort)
        data["cohort_list"] = shadow_fwd.cohort_list(conn)
        self._json(200, True, data)

    def _survivorship(self, qs) -> None:
        """幸存者偏差诊断：公开目录快照的消失候选（不等于清盘）。"""
        from .. import survivorship as sv_mod
        conn = db.connect(self.cfg)
        try:
            lookback = int((qs.get("lookback_days") or ["30"])[0])
        except ValueError:
            lookback = 30
        try:
            limit = int((qs.get("limit") or ["50"])[0])
        except ValueError:
            limit = 50
        lookback = max(2, min(lookback, 365))
        limit = max(1, min(limit, 200))
        self._json(200, True, sv_mod.summary(conn, lookback_days=lookback, limit=limit))

    def _oos(self, qs) -> None:
        """季度 OOS 研究模型（P2-15，research_only）；结果缓存 10 分钟。"""
        from ..screen import oos as oos_mod
        contract = (qs.get("contract") or [self._contract()])[0]
        try:
            test_quarters = int((qs.get("test_quarters") or ["3"])[0])
        except ValueError:
            test_quarters = 3
        test_quarters = max(1, min(test_quarters, 6))
        key = self._cache_key("research_oos", "%s|%s" % (contract, test_quarters))
        cached = cache_get(key, ttl=600.0)
        if cached is not None:
            self._json(200, True, cached)
            return
        conn = db.connect(self.cfg)
        out = oos_mod.run(conn, self.cfg, contract=contract,
                          test_quarters=test_quarters)
        cache_put(key, out)
        self._json(200, True, out)

    def _capacity(self, qs) -> None:
        """规模容量曲线（P2-11，研究）：按风格×规模桶给 1/3 年业绩中位数。"""
        from .. import capacity as cap_mod
        conn = db.connect(self.cfg)
        as_of = (qs.get("as_of") or [None])[0]
        self._json(200, True, cap_mod.summary(conn, self.cfg, as_of=as_of,
                                              contract=self._contract()))

    def _quality(self, qs) -> None:
        """质量看板（A5）：源成功率 / 字段 NULL 率 / 跨源不一致 / 门禁历史。"""
        from . import quality as quality_mod
        try:
            days = int((qs.get("days") or ["7"])[0])
        except ValueError:
            days = 7
        days = max(1, min(days, 90))
        cached = cache_get(self._cache_key("quality", str(days)), ttl=300.0)
        if cached is not None:
            self._json(200, True, cached)
            return
        conn = db.connect(self.cfg)
        data = quality_mod.build(conn, self.cfg, days=days)
        cache_put(self._cache_key("quality", str(days)), data)
        self._json(200, True, data)

    def _api_health(self, qs) -> None:
        """API 健康页：注册表全量接口 + fetch_log 成功率/延迟/新鲜度。"""
        conn = db.connect(self.cfg)
        try:
            days = int((qs.get("days") or ["7"])[0])
        except ValueError:
            days = 7
        self._json(200, True, api_health_mod.build(conn, self.cfg, days=days))

    def _alerts(self, qs) -> None:
        """产品告警：当前发布的净值/经理/规模/回撤/风格漂移扫描。"""
        from .. import alerts as alerts_mod
        conn = db.connect(self.cfg)
        board = (qs.get("board") or [""])[0]
        boards = [board] if board else alerts_mod.DEFAULT_BOARDS
        as_of = (qs.get("as_of") or [""])[0] or None
        self._json(200, True, alerts_mod.scan(conn, as_of=as_of, boards=boards))

    def _holdings_block(self, conn, fcode: str):
        """Stage 6.15 §6 P0：单报告期持仓 + 口径元信息。

        返回 (holdings, summary, meta)。三条硬规则：
        1. **只取一个报告期**：优先取"按法定披露期限已到期"的最新季（与
           risk_gate.latest_disclosed_period 同一判据），没有则退回库内最新季并标
           disclosed=false，绝不跨期相加；
        2. **超净值不隐藏**：pct_nav 合计 >100 是杠杆/回购或口径差异，如实给出
           weight_sum_pct 与 over_nav，由前端显示"按类别占比、合计不等于 100%"，
           不做截断、不放大到 100%；
        3. **与已发布指标对齐**：额外报告发布冻结的 nav_as_of 对应报告期，若当前
           展示季晚于发布季，标 in_published_metrics=false，避免用户把新季当成
           已进榜单指标。
        """
        from .. import risk_gate as risk_gate_mod

        today = db.today_cn()
        rows_all = [r["report_period"] for r in conn.execute(
            "SELECT DISTINCT report_period FROM fund_holding_bond WHERE fcode=?", (fcode,))]
        periods = sorted([p for p in rows_all if p])
        disclosed = risk_gate_mod.latest_disclosed_period(conn, fcode, today) if periods else None
        period = disclosed or (periods[-1] if periods else None)
        meta = {"report_period": period,
                "period_end": risk_gate_mod.period_end(period).isoformat()
                if period and risk_gate_mod.period_end(period) else None,
                "disclosure_lag_days": risk_gate_mod.disclosure_lag_days(period) if period else None,
                "disclosed": bool(disclosed),
                "periods_available": len(periods),
                "in_published_metrics": None,
                "rows_in_period": 0, "weight_sum_pct": None, "over_nav": None,
                "weight_basis": "pct_nav 为季报披露的占基金净值比；合计>100 表示杠杆/回购放大或口径差异"}
        if not period:
            return [], [], meta
        if meta["period_end"] and meta["disclosure_lag_days"] is not None:
            from datetime import date as _date, timedelta as _td
            meta["disclosure_deadline"] = (
                _date.fromisoformat(meta["period_end"])
                + _td(days=int(meta["disclosure_lag_days"]))).isoformat()
        meta["rows_in_period"] = conn.execute(
            "SELECT COUNT(*) FROM fund_holding_bond WHERE fcode=? AND report_period=?",
            (fcode, period)).fetchone()[0]
        holdings = [dict(r) for r in conn.execute(
            "SELECT bond_code, bond_name, pct_nav, market_value_wan, report_period, bond_class"
            " FROM fund_holding_bond WHERE fcode=? AND report_period=?"
            " ORDER BY pct_nav DESC LIMIT 15", (fcode, period))]
        summary = [{"bond_class": r["bond_class"],
                    "label": labels_mod.label_bond_class(r["bond_class"]),
                    "count": r["c"], "pct_nav": round(r["pct"] or 0.0, 4)}
                   for r in conn.execute(
            "SELECT bond_class, COUNT(*) AS c, SUM(pct_nav) AS pct FROM fund_holding_bond"
            " WHERE fcode=? AND report_period=? GROUP BY 1 ORDER BY pct DESC",
            (fcode, period))]
        total = conn.execute(
            "SELECT SUM(pct_nav) FROM fund_holding_bond WHERE fcode=? AND report_period=?",
            (fcode, period)).fetchone()[0]
        if total is not None:
            meta["weight_sum_pct"] = round(float(total), 4)
            meta["over_nav"] = bool(float(total) > 100.0)
        pub = conn.execute(
            "SELECT nav_as_of FROM publication WHERE status='committed'"
            " ORDER BY created_at DESC LIMIT 1").fetchone()
        if pub and pub["nav_as_of"]:
            pub_period = risk_gate_mod.latest_disclosed_period(conn, fcode, str(pub["nav_as_of"]))
            meta["published_nav_as_of"] = str(pub["nav_as_of"])
            meta["published_report_period"] = pub_period
            meta["in_published_metrics"] = bool(pub_period and pub_period == period)
        return holdings, summary, meta

    def _fund(self, fcode: str) -> None:
        conn = db.connect(self.cfg)
        row = conn.execute("SELECT * FROM fund WHERE fcode=?", (fcode,)).fetchone()
        if not row:
            self._json(404, False, error={"code": "not_found", "message": fcode})
            return
        profile = conn.execute("SELECT * FROM fund_profile WHERE fcode=?", (fcode,)).fetchone()
        style = conn.execute("SELECT * FROM fund_style WHERE fcode=?", (fcode,)).fetchone()
        mcols = {r[1] for r in conn.execute("PRAGMA table_info(fund_metric)")}
        ev_cols = [c for c in ("return_basis", "basis_quality", "return_evidence",
                               "unconfirmed_steps", "dropped_obs", "event_rows",
                               "events_applied", "return_span_days") if c in mcols]
        metrics = [dict(r) for r in conn.execute(
            "SELECT period_days, annual_dec, vol_dec, mdd_dec, sharpe, sortino, calmar_dec,"
            " positive_ratio_pct, flat_ratio_pct, non_negative_ratio_pct,"
            " total_return_pct, n_obs, median_gap_days, p75_gap_days,"
            " min_points_used,"
            " raw_sharpe, raw_sortino, raw_calmar,"
            " sharpe_cap_hit, sortino_cap_hit, calmar_cap_hit,"
            " risk_estimable, risk_estimable_reason, max_gap_days, obs_freq_days,"
            " start_date, end_date, computed_at,"
            " undefined_reasons_json"
            + ("," + ",".join(ev_cols) if ev_cols else "")
            + " FROM fund_metric WHERE fcode=? AND formula_contract=?"
            " ORDER BY period_days", (fcode, self._contract()))]
        # 每个周期自带 ratio：详情页按周期分别显示"原始值 / 截断 / 不可估计"，
        # 不能拿 1 年的状态去描述 3 年那一行。
        mar_value = float(self.cfg.get("risk", "mar", default=0.0))
        # 循环变量不能叫 row：row 是上面查出来的 fund 身份行，被指标行覆盖后
        # 响应里的 data.fund 会变成「最后一个周期的指标行」（Stage 6.20 修复）。
        for metric_row in metrics:
            metric_row["ratio"] = reliability_mod.view(metric_row, mar=mar_value)
        # FIX-RANK-01：正式榜位/决策必须绑定当前 committed publication 的 run，
        # 不能按 run_id 字符串取“该基金最后一次入榜”（那会把旧 Gen 的 #1 当成当前榜位）。
        cur_pub = conn.execute(
            "SELECT run_id, generation, publication_id FROM publication"
            " WHERE status='committed' ORDER BY generation DESC LIMIT 1").fetchone()
        pub_run = cur_pub["run_id"] if cur_pub else None
        # FIX-FORMAL-01（Stage 6.26）：只有当前 committed publication 的 run 里的
        # screen_pick 才能标成"正式榜"。没有 publication 时，研究 run 的 pick/decision
        # 不是正式结论，不能落到 labels.board/"正式榜 #N"；研究决策单独放 research_decision。
        # 同一 run 内一只基金可能同时出现在多榜（核心/长期/观察），固定榜序取全部榜位，
        # 不再用 LIMIT 1 按行序随便取一个。
        from ..screen import thresholds as _screen_thr
        _board_order = {b: i for i, b in enumerate(_screen_thr.ALL_BOARDS)}
        picks_rows = []
        perf_mode = False
        if pub_run:
            _rc = conn.execute("SELECT screen_contract FROM screen_run WHERE run_id=?",
                               (pub_run,)).fetchone()
            perf_mode = bool(_rc and str(_rc[0] or "").startswith("screen-bond-v13-performance"))
            picks_rows = [dict(r) for r in conn.execute(
                "SELECT board, rank, formal_score, confidence FROM screen_pick"
                " WHERE fcode=? AND run_id=?", (fcode, pub_run)).fetchall()]
            if perf_mode and picks_rows:
                _sr = conn.execute(
                    "SELECT scores_json FROM screen_decision WHERE fcode=? AND run_id=?",
                    (fcode, pub_run)).fetchone()
                try:
                    _cat_rank = json.loads(_sr[0] or "{}").get("category_rank") if _sr else None
                except (TypeError, ValueError):
                    _cat_rank = None
                for _p in picks_rows:
                    if _cat_rank is not None and _p.get("board") == "bond_stable":
                        _p["rank"] = _cat_rank
            picks_rows.sort(key=lambda r: (_board_order.get(r.get("board"), 99),
                                           r.get("rank") if r.get("rank") is not None else 10 ** 9,
                                           str(r.get("board") or "")))
        # 只有 FORMAL_BOARDS 是正式入选；观察/受限/新锐/核心等研究榜位保留在
        # published_boards，但不能被详情或对比当成正式成员。
        def _board_label(board):
            if perf_mode and board == "bond_stable":
                return "债券基金表现榜"
            return labels_mod.label_board(board)

        published_boards = [{"board": ("bond_performance" if perf_mode and p["board"] == "bond_stable" else p["board"]),
                             "board_label": _board_label(p["board"]),
                             "rank": p["rank"], "formal_score": p["formal_score"]}
                            for p in picks_rows]
        formal_rows = [p for p in picks_rows if p.get("board") in set(_screen_thr.FORMAL_BOARDS)]
        pick = formal_rows[0] if formal_rows else None
        if perf_mode and pick is not None:
            pick = dict(pick)
            pick["board"] = "bond_performance"
            pick["board_label"] = "债券基金表现榜"
        formal_boards = [{"board": ("bond_performance" if perf_mode and p["board"] == "bond_stable" else p["board"]),
                          "board_label": _board_label(p["board"]),
                          "rank": p["rank"], "formal_score": p["formal_score"]}
                         for p in formal_rows]
        if pub_run:
            decision = conn.execute(
                "SELECT * FROM screen_decision WHERE fcode=? AND run_id=? LIMIT 1",
                (fcode, pub_run)).fetchone()
            pick_history = conn.execute(
                "SELECT sp.board, sp.rank, sp.formal_score, sp.run_id FROM screen_pick sp"
                " JOIN publication pb ON pb.run_id=sp.run_id AND pb.status='committed'"
                " WHERE sp.fcode=? AND sp.run_id<>? ORDER BY pb.generation DESC LIMIT 1",
                (fcode, pub_run)).fetchone()
        else:
            decision = None
            pick_history = None
        research_decision = conn.execute(
            "SELECT run_id, layer_reached FROM screen_decision WHERE fcode=?"
            " ORDER BY run_id DESC LIMIT 1", (fcode,)).fetchone()
        if research_decision and pub_run and research_decision["run_id"] == pub_run:
            research_decision = None
        # Stage 6.15 §6 P0：持仓必须绑定**单一报告期**。
        # 旧实现按 fcode 把 43 个季度的 pct_nav 加在一起 → 472007 详情环图中心显示
        # 2021.95%（rate 1391.46 + other 380.71 + convertible 249.78）。同期必须
        # 与风险门/质量分共用同一条"已到法定披露日"判据，不拿未披露季报当现值。
        holdings, holding_summary, holding_meta = self._holdings_block(conn, fcode)
        managers = [dict(m) for m in conn.execute(
            "SELECT mgr_id, mgr_name, is_lead, career_days, tenure_return_pct, power_avr, star,"
            " fund_size_text, observed_at FROM fund_manager_evidence WHERE fcode=?"
            " ORDER BY is_lead DESC, career_days DESC", (fcode,))]
        manager_tenure = [dict(m) for m in conn.execute(
            "SELECT mgr_id, mgr_name, start_date, end_date, days, is_current"
            " FROM fund_manager_tenure WHERE fcode=? ORDER BY start_date DESC", (fcode,))]
        tail = conn.execute(
            "SELECT window_days, start_date, end_date, n_obs, mdd_dec, worst_rolling90d_pct,"
            " worst_rolling90d_start, worst_rolling90d_end, worst_rolling180d_pct, cvar5_dec,"
            " worst_day_pct, worst_day_date, worst_week_pct, positive_month_ratio_pct,"
            " months_total, months_positive, max_underwater_obs, ongoing_drawdown, completeness,"
            " undefined_reasons_json FROM fund_tail_metric WHERE fcode=?"
            " AND formula_contract=? ORDER BY computed_at DESC LIMIT 1",
            (fcode, self._tail_contract())).fetchone()
        latest_nav = conn.execute(
            "SELECT nav_date, unit_nav, acc_nav, growth_pct FROM fund_nav_daily"
            " WHERE fcode=? ORDER BY nav_date DESC LIMIT 1", (fcode,)).fetchone()
        # 最新指标日期（按日截面），不是最新净值日；两者可能不同，页面必须分开写。
        metric_as_of_row = conn.execute(
            "SELECT MAX(as_of) FROM fund_metric_daily WHERE fcode=? AND period_days=365"
            " AND formula_contract=?", (fcode, self._contract())).fetchone()
        metric_as_of = metric_as_of_row[0] if metric_as_of_row else None
        buyable = conn.execute(
            "SELECT business_date, purchase_status, redemption_status, buyable_state,"
            " next_open_date, min_purchase, fee_pct FROM fund_buyable_daily"
            " WHERE fcode=? ORDER BY business_date DESC LIMIT 1", (fcode,)).fetchone()
        nav_bounds = conn.execute(
            "SELECT MIN(nav_date) AS first_date, MAX(nav_date) AS last_date, COUNT(*) AS n_obs"
            " FROM fund_nav_daily WHERE fcode=?", (fcode,)).fetchone()
        reasons = []
        if decision:
            try:
                reasons = json.loads(decision["reason_codes_json"] or "[]")
            except ValueError:
                reasons = []
        holdings_evidence_block = None
        if decision and decision["risk_json"]:
            try:
                _risk_obj = json.loads(decision["risk_json"])
                if isinstance(_risk_obj, dict):
                    holdings_evidence_block = _risk_obj.get("holdings_eligibility")
            except (TypeError, ValueError):
                holdings_evidence_block = None
        labels = {
            "style": labels_mod.label_style(style["style_code"] if style else None),
            "confidence": labels_mod.label_confidence(style["confidence"] if style else None),
            "scale_source": labels_mod.label_scale_source(
                profile["asset_scale_src"] if profile else None),
            "board": ("债券基金表现榜" if perf_mode and pick else
                      labels_mod.label_board(pick["board"] if pick else None)),
            "layer": labels_mod.label_layer(decision["layer_reached"] if decision else None),
            "buyable": labels_mod.label_buyable(buyable["buyable_state"] if buyable else None),
            "reasons": [{"code": r, "label": labels_mod.label_reason(r)} for r in reasons],
        }
        fee_meta = conn.execute("SELECT * FROM fund_fee_meta WHERE fcode=?", (fcode,)).fetchone()
        fee_tiers = {"purchase": [dict(x) for x in conn.execute(
            "SELECT tier_no, amount_lo_cny, amount_hi_cny, rate_pct, discount_pct, fixed_cny"
            " FROM fund_fee_tier WHERE fcode=? AND kind='purchase' ORDER BY tier_no", (fcode,))],
            "redemption": [dict(x) for x in conn.execute(
                "SELECT tier_no, days_lo, days_hi, rate_pct FROM fund_fee_tier"
                " WHERE fcode=? AND kind='redemption' ORDER BY tier_no", (fcode,))]}
        comparability_row = conn.execute(
            "SELECT as_of, flags_json, is_comparable FROM fund_metric_comparability"
            " WHERE fcode=? AND period_days=365 ORDER BY as_of DESC LIMIT 1", (fcode,)).fetchone()
        comparability = None
        if comparability_row:
            try:
                flags = json.loads(comparability_row["flags_json"] or "[]")
            except (TypeError, ValueError, json.JSONDecodeError):
                flags = []
            comparability = {"as_of": comparability_row["as_of"],
                             "flags": flags,
                             "is_comparable": bool(comparability_row["is_comparable"])}
        forward = [dict(r) for r in conn.execute(
            "SELECT o.cohort_id, o.horizon_days, o.status, o.start_date, o.end_date, o.n_obs,"
            " o.total_return_pct, o.annual_dec, o.reason_code, c.business_date"
            " FROM forward_observation o JOIN forward_cohort c ON c.cohort_id = o.cohort_id"
            " WHERE o.fcode=? ORDER BY c.created_at DESC, o.horizon_days LIMIT 8", (fcode,))]
        self._json(200, True, {"fund": dict(row),
                               "forward": forward,
                               "managers": managers,
                               "manager_tenure": manager_tenure,
                               "profile": dict(profile) if profile else None,
                               "style": dict(style) if style else None,
                               "metrics": metrics,
                               # §5.3：这里的 metrics 是**当前**指标（研究口径）；
                               # publication_metric_compare 给出发布快照与当前值的差异，
                               # 让读者能分辨"发布时看见的数"和"后来重算的数"。
                               "publication_metric_compare": metric_snapshot.compare_fund(
                                   conn, fcode, formula_contract=self._contract()),
                               # 2026.12.5：收益依据与数据可信度卡片（逐周期口径/证据/缺口/公司行为）
                               "return_basis_card": insights_mod.return_basis_card(
                                   conn, fcode, self.cfg, self._contract()),
                               "metric_comparability": comparability,
                               "factors": factors_mod.latest(conn, fcode),
                               "quality_profile": quality_mod.profile(conn, self.cfg, fcode),
                               "decision": dict(decision) if decision else None,
                               "holdings_evidence": holdings_evidence_block,
                               "research_decision": (dict(research_decision)
                                                     if research_decision else None),
                               "pick": dict(pick) if pick else None,
                               "formal_member": bool(formal_rows),
                               "formal_boards": formal_boards,
                               "published_boards": published_boards,
                               "published_boards": published_boards,
                               "pick_history": dict(pick_history) if pick_history else None,
                               "publication_binding": ({"run_id": pub_run,
                                                        "generation": cur_pub["generation"],
                                                        "publication_id": cur_pub["publication_id"]}
                                                       if cur_pub else None),
                               "holdings": holdings,
                               "holding_summary": holding_summary,
                               "holding_meta": holding_meta,
                               "holding_history": exposure_mod.fund_history(conn, fcode),
                               "buyable": dict(buyable) if buyable else None,
                               "latest_nav": dict(latest_nav) if latest_nav else None,
                               "metric_as_of": metric_as_of,
                               "nav_bounds": dict(nav_bounds) if nav_bounds else None,
                               "labels": labels,
                               "tail": dict(tail) if tail else None,
                               "fee_schedule": {"meta": dict(fee_meta) if fee_meta else None,
                                                **fee_tiers}})

    def _runs(self, qs) -> None:
        conn = db.connect(self.cfg)
        limit = min(int((qs.get("limit") or ["30"])[0]), 200)
        rows = []
        for r in conn.execute("SELECT run_id, mode, status, started_at, finished_at, notes"
                              " FROM run ORDER BY started_at DESC LIMIT ?", (limit,)):
            item = dict(r)
            item["mode_label"] = labels_mod.label_run_mode(item["mode"])
            item["status_label"] = labels_mod.label_run_status(item["status"])
            rows.append(item)
        self._json(200, True, rows)

    def _provenance_summary(self, conn) -> dict:
        """从最近一次发布门禁读溯源证据；附全表总行数，用于前端数据真实性卡片。"""
        from .. import data_health
        row = conn.execute(
            "SELECT checks_json FROM publication_gate ORDER BY created_at DESC LIMIT 1"
        ).fetchone()
        evidence = None
        if row and row["checks_json"]:
            try:
                checks = json.loads(row["checks_json"])
            except (TypeError, ValueError):
                checks = []
            for chk in checks:
                if chk.get("code") == "provenance_integrity":
                    evidence = chk.get("evidence")
                    break
        total = 0
        for table, _date_col, _source_col in data_health.PROVENANCE_TABLES:
            try:
                total += int(conn.execute("SELECT COUNT(*) FROM %s" % table).fetchone()[0] or 0)
            except Exception:                                # noqa: BLE001
                pass
        return {
            "status": (evidence or {}).get("status", "unavailable"),
            "tables": len((evidence or {}).get("tables") or []),
            "total_rows": total,
            "checked_rows": sum(int(t.get("rows") or 0)
                                for t in ((evidence or {}).get("tables") or [])),
            "nav_since": (evidence or {}).get("nav_since"),
            "missing_raw": (evidence or {}).get("missing_total", 0),
            "bad_format": (evidence or {}).get("bad_format_total", 0),
            "unregistered": len((evidence or {}).get("unregistered_sources") or []),
        }

    def _operations(self) -> None:
        conn = db.connect(self.cfg)
        runs = []
        for r in conn.execute("SELECT run_id, mode, status, started_at, finished_at"
                              " FROM run ORDER BY started_at DESC LIMIT 10"):
            item = dict(r)
            item["mode_label"] = labels_mod.label_run_mode(item["mode"])
            item["status_label"] = labels_mod.label_run_status(item["status"])
            runs.append(item)
        fetch = {r["status"]: r["c"] for r in conn.execute(
            "SELECT status, COUNT(*) AS c FROM fetch_log GROUP BY status")}
        by_source = []
        for r in conn.execute("SELECT source_id, status, COUNT(*) AS c FROM fetch_log"
                              " GROUP BY 1,2 ORDER BY source_id"):
            item = dict(r)
            item["source_label"] = labels_mod.label_source(item["source_id"])
            item["status_label"] = labels_mod.label_fetch_status(item["status"])
            by_source.append(item)
        fetch_labels = [{"code": k, "label": labels_mod.label_fetch_status(k), "count": v}
                        for k, v in fetch.items()]
        self._json(200, True, {"runs": runs, "fetch_status": fetch,
                               "fetch_status_labels": fetch_labels,
                               "by_source": by_source,
                               "provenance": self._provenance_summary(conn)})


def _in_container() -> bool:
    """容器里 getaddrinfo 只会拿到网桥地址（如 172.18.0.2），对局域网不可达。"""
    return Path("/.dockerenv").exists()


def lan_urls(port: int) -> list[str]:
    """列出本机所有可用的 IPv4 访问地址（跳过回环）。"""
    import socket

    urls: list[str] = []
    try:
        for info in socket.getaddrinfo(socket.gethostname(), None, socket.AF_INET):
            ip = info[4][0]
            if ip not in urls and not ip.startswith("127."):
                urls.append(ip)
    except OSError:
        pass
    # 兜底：UDP connect 不会真的发包，只用来取默认路由网卡的地址
    try:
        s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        s.connect(("8.8.8.8", 80))
        ip = s.getsockname()[0]
        s.close()
        if ip not in urls and not ip.startswith("127."):
            urls.append(ip)
    except OSError:
        pass
    return [f"http://{ip}:{port}/" for ip in urls]


def _prewarm(port: int, token: str = "") -> None:
    """启动后预热首页/质量页/组合体检，避免第一个用户吃到 2–4 秒冷查询。"""
    import time
    import urllib.request
    time.sleep(0.5)
    headers = {"Authorization": "Bearer " + token} if token else {}
    for path in ("overview", "quality", "portfolio/diagnostics"):
        try:
            req = urllib.request.Request("http://127.0.0.1:%d/api/v1/%s" % (port, path),
                                         headers=headers)
            with urllib.request.urlopen(req, timeout=60) as resp:
                resp.read()
        except Exception:                     # noqa: BLE001 - 预热失败不影响服务
            pass


def prepare_schema(cfg) -> list[str]:
    """服务启动前的 schema 处理：默认拒绝隐式迁移（Stage 6.9）。

    2026-12-10 16:19 的事故链：一次性容器漏了 --entrypoint → 入口起 serve →
    serve 无条件 ensure_schema → 0056–0058 在没有事前备份、维护窗外的生产库上
    被应用。入口已改成显式命令透传，但"serve 自己会迁移"这条仍然危险：任何
    误起服务的路径都会改 schema。

    现在的规则（Stage 6.12 / F-80 收紧）：
      - 没有待应用迁移 → 什么都不做；
      - 有待应用迁移 → 打印清单、给出风险级与所需恢复点，然后 exit 3；
      - FUNDANA_AUTO_MIGRATE 一律拒绝：那正是 16:19 事故里被打开的阀门。
    迁移只能走 `fundana migrate --apply`（显式、需要恢复点、带风险分级）。
    """
    from .. import guards
    try:
        guards.assert_no_auto_migrate()
    except guards.GuardBlocked as exc:
        print("服务拒绝启动：%s: %s" % (exc.code, exc.detail), flush=True)
        raise SystemExit(3) from None
    try:
        pending = db.pending_migrations(cfg)
    except db.MigrationStateError as exc:
        print("启动拒绝：迁移台账不可判定（%s）：%s" % (exc.state, exc.detail), flush=True)
        raise SystemExit(3) from None
    if not pending:
        return []
    risk = guards.classify_pending(pending)
    print("数据库有待应用的迁移，服务拒绝启动：", flush=True)
    for item in risk["items"]:
        print("  - %s  [risk=%s]" % (item["migration"], item["risk"]), flush=True)
    print("  维护流程：停写 → 建立并验证恢复点（backup --include-raw）→ "
          "python -m fundana migrate --apply → 启动 API → 启动 scheduler", flush=True)
    print("  注意：FUNDANA_AUTO_MIGRATE 已废弃，设置它只会让服务拒绝得更明确。", flush=True)
    raise SystemExit(3)


def serve(cfg, host: str | None = None, port: int | None = None) -> None:
    Handler.cfg = cfg
    # 新代码 + 旧数据卷是常态，但迁移必须显式（见 prepare_schema 的事故注释）。
    prepare_schema(cfg)
    host = host or cfg.get("api", "host", default="127.0.0.1")
    port = int(port or cfg.get("api", "port", default=8091))
    web_root = (Path(cfg.root) / cfg.get("api", "web_dir", default="web")).resolve()
    # 启动失败必须说清楚"为什么打不开"，而不是甩一段 traceback 让用户猜：
    # 端口被占用、前端目录缺失、数据库路径不存在，都是"页面打不开"的常见原因。
    if not (web_root / "index.html").is_file():
        print(f"警告：前端目录缺少 index.html（{web_root}），页面会 404。", flush=True)
    if not Path(cfg.db_path).is_file():
        print(f"警告：数据库文件不存在（{cfg.db_path}），先跑 python3 -m fundana bootstrap --migrate。",
              flush=True)
    try:
        httpd = ThreadingHTTPServer((host, port), Handler)
    except OSError as exc:
        print(f"无法监听 {host}:{port} —— {exc}", flush=True)
        print(f"  端口被占用时先看占用者：ss -ltnp | grep :{port}", flush=True)
        print(f"  或换个端口：python3 -m fundana serve --port {port + 1}", flush=True)
        print("  或直接用常驻启动器：scripts/serve.sh restart", flush=True)
        raise SystemExit(1) from exc
    print(f"fundana web on http://{host}:{port}/  (API: /api/v1/healthz)", flush=True)
    print(f"  pid {os.getpid()} · web {web_root} · db {cfg.db_path}", flush=True)
    token = str(cfg.get("api", "auth_token", default="") or "")
    _threading.Thread(target=_prewarm, args=(port, token), daemon=True).start()
    if host in ("0.0.0.0", "::"):
        if _in_container():
            print(f"容器内网地址（宿主/局域网请用「宿主 IP:{port}」访问，端口映射由 compose 决定）：",
                  flush=True)
        else:
            print("局域网访问地址（同一网段的设备可用）：", flush=True)
        for url in lan_urls(port) or ["<本机 IP>"]:
            print(f"  {url}", flush=True)
        token_on = bool(str(cfg.get("api", "auth_token", default="") or ""))
        print("提示：只读" + ("、已启用 Bearer Token 鉴权" if token_on else "、无鉴权")
              + "，仅供内网使用；不要做端口映射暴露到公网。", flush=True)
    try:
        httpd.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        httpd.server_close()
