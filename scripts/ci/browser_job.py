"""browser job 编排器（D-CI-01 · job browser）。

把"起隔离 fixture 服务 → 跑 Playwright 断言 → 收尾"这三步收进一个进程，
好处是**服务一定跟着脚本一起死**：CI 里最贵的失败不是断言红，而是后台进程
没被清理、job 卡到 timeout。

流程：
  1. 构建合成 fixture 库（scripts/ci/fixture_db.py，默认 build/ci-fixture/fundana.db）；
  2. 用 scripts/ci/serve_fixture.py 在 127.0.0.1:<port> 起 fundana.api.server
     （真实后端 + 临时库 + 同源托管 web/），等它打印 FIXTURE_READY / 写 ready 文件；
  3. 跑 node 脚本（默认 audit/ui/ci/browser_checks.mjs），env 里带
     FIXTURE_BASE_URL / CI_ARTIFACT_DIR；
  4. 无论成败都 terminate → kill 服务进程，退出码透传 node 的退出码。

不依赖宿主的 127.0.0.1:8091 生产实例，也不读生产库；端口默认 18091（非生产）。

用法：
  python scripts/ci/browser_job.py [--port 18091] [--rebuild]
"""
from __future__ import annotations

import argparse
import json
import os
import shutil
import subprocess
import sys
import tempfile
import time
import urllib.error
import urllib.request
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
DEFAULT_DB = REPO / "build" / "ci-fixture" / "fundana.db"
DEFAULT_ART = REPO / "audit-artifacts" / "browser"
DEFAULT_SCRIPT = REPO / "audit" / "ui" / "ci" / "browser_checks.mjs"
READY_TIMEOUT_S = 90


def log(msg: str) -> None:
    print("[browser_job] %s" % msg, flush=True)


def build_fixture(db: Path, rebuild: bool) -> None:
    if db.is_file() and not rebuild:
        log("复用已有 fixture 库 %s" % db)
        return
    db.parent.mkdir(parents=True, exist_ok=True)
    for suffix in ("", "-wal", "-shm"):
        p = Path(str(db) + suffix)
        if p.exists():
            p.unlink()
    log("构建 fixture 库 %s" % db)
    subprocess.run([sys.executable, str(REPO / "scripts" / "ci" / "fixture_db.py"), "--out", str(db)],
                   cwd=str(REPO), check=True)


def wait_ready(base: str, ready_file: Path, proc: subprocess.Popen, timeout: float) -> None:
    deadline = time.time() + timeout
    while time.time() < deadline:
        if proc.poll() is not None:
            raise SystemExit("fixture 服务提前退出，退出码 %s（见上面的日志）" % proc.returncode)
        if ready_file.is_file():
            try:
                json.loads(ready_file.read_text(encoding="utf-8"))
            except Exception:
                pass
            else:
                return
        try:
            with urllib.request.urlopen(base + "/api/v1/healthz", timeout=2) as res:
                if res.status == 200:
                    return
        except (urllib.error.URLError, OSError, ValueError):
            pass
        time.sleep(0.5)
    raise SystemExit("fixture 服务 %.0f 秒内未就绪：%s" % (timeout, base))


def run(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="起隔离 fixture 服务并跑浏览器断言")
    ap.add_argument("--port", type=int, default=18091)
    ap.add_argument("--host", default="127.0.0.1")
    ap.add_argument("--db", default=str(DEFAULT_DB))
    ap.add_argument("--artifacts", default=str(DEFAULT_ART))
    ap.add_argument("--script", default=str(DEFAULT_SCRIPT))
    ap.add_argument("--node", default=shutil.which("node") or "node")
    ap.add_argument("--rebuild", action="store_true")
    ap.add_argument("--keep-db", action="store_true", help="保留 fixture 库（默认保留；给调试用）")
    args = ap.parse_args(argv)

    db = Path(args.db).resolve()
    art = Path(args.artifacts).resolve()
    script = Path(args.script).resolve()
    if not script.is_file():
        raise SystemExit("找不到浏览器脚本：%s" % script)
    art.mkdir(parents=True, exist_ok=True)

    build_fixture(db, args.rebuild)

    base = "http://%s:%d" % (args.host, args.port)
    ready_file = Path(tempfile.mkdtemp(prefix="fundana-ci-ready-")) / "ready.json"
    cmd = [sys.executable, str(REPO / "scripts" / "ci" / "serve_fixture.py"),
           "--db", str(db), "--host", args.host, "--port", str(args.port),
           "--ready-file", str(ready_file)]
    log("启动隔离服务 %s（db=%s）" % (base, db))
    server = subprocess.Popen(cmd, cwd=str(REPO), stdout=sys.stdout, stderr=sys.stderr)
    try:
        wait_ready(base, ready_file, server, READY_TIMEOUT_S)
        log("服务就绪，运行 %s" % script.name)
        env = dict(os.environ)
        env["FIXTURE_BASE_URL"] = base
        env["CI_ARTIFACT_DIR"] = str(art)
        proc = subprocess.run([args.node, str(script)], cwd=str(REPO), env=env)
        log("浏览器脚本退出码 %d，产物目录 %s" % (proc.returncode, art))
        return proc.returncode
    finally:
        if server.poll() is None:
            log("停止隔离服务 pid=%s" % server.pid)
            server.terminate()
            try:
                server.wait(timeout=10)
            except subprocess.TimeoutExpired:
                server.kill()
                server.wait(timeout=10)
        shutil.rmtree(ready_file.parent, ignore_errors=True)


if __name__ == "__main__":
    sys.exit(run())
