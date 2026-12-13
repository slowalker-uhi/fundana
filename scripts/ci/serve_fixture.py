"""CI 隔离 fixture 服务（D-CI-01 browser job 用）。

做三件事：
1) 需要时构建合成 fixture 库（scripts/ci/fixture_db.py）；
2) 用**真实**的 fundana.api.server 起服务，但 db 指向临时 fixture 文件、端口固定
   在非生产端口（默认 18091），web_dir 仍是仓库的 web/ —— 同源托管，前端不需要
   任何改动；
3) 健康检查通过后打印 "FIXTURE_READY <base_url>" 并写 ready 文件，供 Playwright
   脚本等待。

绝不连生产库、绝不用 8091、绝不改任何生产数据（库是临时文件，退出即弃）。

用法：
  python scripts/ci/serve_fixture.py --port 18091 --db build/ci-fixture/fundana.db
  python scripts/ci/serve_fixture.py --port 18091 --ready-file build/ci-fixture/ready.json
"""
from __future__ import annotations

import argparse
import json
import signal
import sys
import threading
import time
import urllib.error
import urllib.request
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
if str(REPO) not in sys.path:
    sys.path.insert(0, str(REPO))

from fundana import config as config_mod     # noqa: E402
from fundana.api import server as api_server  # noqa: E402

sys.path.insert(0, str(Path(__file__).resolve().parent))
import fixture_db                             # noqa: E402


def _wait_ready(base: str, ready_file: Path | None, timeout: float = 60.0) -> None:
    deadline = time.time() + timeout
    url = base + "/api/v1/healthz"
    while time.time() < deadline:
        try:
            with urllib.request.urlopen(url, timeout=2.0) as resp:
                if resp.status == 200:
                    payload = {"base_url": base, "healthz": url, "ready": True}
                    if ready_file is not None:
                        ready_file.parent.mkdir(parents=True, exist_ok=True)
                        ready_file.write_text(json.dumps(payload), encoding="utf-8")
                    print("FIXTURE_READY %s" % base, flush=True)
                    return
        except (urllib.error.URLError, OSError):
            time.sleep(0.3)
    print("FIXTURE_NOT_READY %s" % base, flush=True)


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="启动 CI 隔离 fixture 服务")
    ap.add_argument("--db", default=str(REPO / "build" / "ci-fixture" / "fundana.db"))
    ap.add_argument("--host", default="127.0.0.1")
    ap.add_argument("--port", type=int, default=18091)
    ap.add_argument("--ready-file", default="")
    ap.add_argument("--rebuild", action="store_true", help="强制重建 fixture 库")
    args = ap.parse_args(argv)

    db_path = Path(args.db).resolve()
    if args.rebuild or not db_path.is_file():
        info = fixture_db.build(db_path)
        print("fixture built: %s (%s)" % (info["db"], info["counts"]), flush=True)

    cfg = config_mod.load_config(REPO)
    # 绝对路径覆盖 root —— 这是把 API 指向临时库的唯一开关（fundana/config.py db_path）
    cfg.app["db"]["path"] = str(db_path)
    cfg.app["api"]["host"] = args.host
    cfg.app["api"]["port"] = args.port
    cfg.app["api"]["auth_token"] = ""      # 隔离服务无鉴权，仅监听 127.0.0.1

    base = "http://%s:%d" % (args.host, args.port)
    ready_file = Path(args.ready_file).resolve() if args.ready_file else None

    def _bye(signum, _frame):              # CI 里 kill 时干净退出
        print("fixture stopping on signal %s" % signum, flush=True)
        raise SystemExit(0)

    for sig in (signal.SIGTERM, signal.SIGINT):
        try:
            signal.signal(sig, _bye)
        except (ValueError, OSError):
            pass

    threading.Thread(target=_wait_ready, args=(base, ready_file), daemon=True).start()
    api_server.serve(cfg, host=args.host, port=args.port)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
