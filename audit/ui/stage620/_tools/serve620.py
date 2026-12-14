#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Stage 6.20 本地验证服务：静态前端（仓库 web/）+ /api/ 只读代理（生产 127.0.0.1:8091）。

为什么需要它：容器里的 /app/web 是生产镜像内的副本，改仓库 web/ 不会影响它；
直接改生产容器又是禁止的。所以本地起一个「仓库 web/ + 生产只读 API」的组合服务，
用真实生产数据渲染新 UI，再截图取证。

用法：  .venv/Scripts/python.exe audit/ui/stage620/_tools/serve620.py [--port 8099]
只支持 GET；写操作不需要，也不转发。
"""
import argparse
import os
import sys
import urllib.error
import urllib.request
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer

UPSTREAM = os.environ.get("FUNDANA_API", "http://127.0.0.1:8091").rstrip("/")
WEB_ROOT = os.path.abspath(os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", "..", "..", "web"))


class Handler(SimpleHTTPRequestHandler):
    server_version = "stage620/1.0"
    protocol_version = "HTTP/1.1"

    def __init__(self, *a, **kw):
        super().__init__(*a, directory=WEB_ROOT, **kw)

    # ── 日志：只记错误与非 200，避免刷屏 ──
    def log_message(self, fmt, *args):
        try:
            msg = fmt % args
        except Exception:
            msg = str(fmt)
        if not msg.startswith('"GET') or " 200 " not in msg:
            sys.stderr.write("[serve620] %s\n" % msg)

    def _send(self, status, body, ctype, extra=None):
        self.send_response(status)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store, must-revalidate")
        for k, v in (extra or {}).items():
            self.send_header(k, v)
        self.end_headers()
        if self.command != "HEAD":
            self.wfile.write(body)

    def _proxy(self):
        url = UPSTREAM + self.path
        req = urllib.request.Request(url, headers={
            "Accept": self.headers.get("Accept", "*/*"),
            "User-Agent": "stage620-local-verify",
        })
        try:
            with urllib.request.urlopen(req, timeout=30) as r:
                body = r.read()
                ctype = r.headers.get("Content-Type", "application/json")
                self._send(r.status, body, ctype)
        except urllib.error.HTTPError as e:
            body = e.read()
            self._send(e.code, body, e.headers.get("Content-Type", "application/json"))
        except Exception as e:  # 上游不可达
            msg = ('{"ok":false,"error":{"code":"upstream_unreachable","message":%s}}'
                   % ('"' + str(e).replace('"', "'") + '"')).encode("utf-8")
            self._send(502, msg, "application/json")

    def do_GET(self):
        if self.path == "/api" or self.path.startswith("/api/"):
            return self._proxy()
        # 静态资源：确保带 no-store，改完 app.js 立刻生效
        path = self.translate_path(self.path)
        if os.path.isdir(path):
            index = os.path.join(path, "index.html")
            if os.path.exists(index):
                path = index
        if not os.path.exists(path):
            return self._send(404, b"not found", "text/plain; charset=utf-8")
        ctype = self.guess_type(path)
        if path.endswith((".js", ".css", ".html")):
            ctype += "; charset=utf-8"
        with open(path, "rb") as fh:
            body = fh.read()
        self._send(200, body, ctype)

    def do_HEAD(self):
        return self.do_GET()


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--port", type=int, default=8099)
    ap.add_argument("--host", default="127.0.0.1")
    args = ap.parse_args()
    if not os.path.isdir(WEB_ROOT):
        sys.exit("web root not found: %s" % WEB_ROOT)
    httpd = ThreadingHTTPServer((args.host, args.port), Handler)
    sys.stderr.write("[serve620] web=%s upstream=%s listen=http://%s:%d/\n"
                     % (WEB_ROOT, UPSTREAM, args.host, args.port))
    try:
        httpd.serve_forever()
    except KeyboardInterrupt:
        pass


if __name__ == "__main__":
    main()
