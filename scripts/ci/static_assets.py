"""前端"真实构建"判定（D-CI-01 · STATIC_ASSET_VERIFIED）。

背景：本项目前端是原生 HTML/JS（web/index.html + web/app.js + web/styles.css），
没有打包器。CI 里不该假装跑一次 `npm run build`，也不该引入 React/Vite —— 那会
把"没有构建"伪装成"构建通过"。本脚本给出可复核的判定：

  1. 确认仓库里**确实没有**打包器配置（package.json / vite / rollup / webpack /
     esbuild / parcel / tsup）。一旦有人引入，这里立刻红，提醒把 CI 换成真实构建；
  2. 确认 index.html 引用的每个静态资源都真实存在（否则线上 404，而 node --check
     发现不了）；
  3. 确认 app.js 是经典脚本（无顶层 import/export），与 index.html 的
     `<script src>` 一致，不是"忘了加 type=module 的模块"；
  4. 确认没有把 node_modules / dist 这类构建产物提交进库。

全部通过时打印 `STATIC_ASSET_VERIFIED ...`，退出码 0；任何一条不满足退出码 1。

用法：
  python scripts/ci/static_assets.py [--json]
"""
from __future__ import annotations

import argparse
import fnmatch
import json
import re
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
WEB = REPO / "web"

# 只要出现任意一个，就说明前端已经需要真实构建流程，STATIC_ASSET_VERIFIED 不再成立。
BUNDLER_FILES = [
    "package.json",
    "package-lock.json",
    "pnpm-lock.yaml",
    "yarn.lock",
    "vite.config.js", "vite.config.ts", "vite.config.mjs",
    "rollup.config.js", "rollup.config.mjs", "rollup.config.ts",
    "webpack.config.js", "webpack.config.ts",
    "esbuild.config.js", "esbuild.config.mjs",
    "parcel.config.js", "tsup.config.ts",
    "web/index.ts", "web/main.ts", "web/app.tsx", "web/app.jsx",
]

ASSET_RE = re.compile(r"""(?:src|href)\s*=\s*["']([^"'#?]+)["']""", re.IGNORECASE)
MODULE_LINE_RE = re.compile(r"^\s*(?:import|export)\s+(?:[\w{*]|\()", re.MULTILINE)


def _bundlers(root: Path) -> list[str]:
    found = []
    for name in BUNDLER_FILES:
        if (root / name).exists():
            found.append(name)
    for pattern in ("vite.config.*", "rollup.config.*", "webpack.config.*"):
        for p in root.glob(pattern):
            rel = p.relative_to(root).as_posix()
            if rel not in found:
                found.append(rel)
    return sorted(found)


def _assets(index_html: Path) -> tuple[list[dict], list[str]]:
    """返回 (资源清单, 缺失列表)。只认站内绝对/相对路径，跳过外链与 data:。"""
    html = index_html.read_text(encoding="utf-8")
    assets, missing = [], []
    for raw in ASSET_RE.findall(html):
        ref = raw.strip()
        if ref.startswith(("http://", "https://", "//", "data:", "mailto:", "javascript:")):
            continue
        rel = ref.lstrip("/")
        target = WEB / rel
        ok = target.exists() and target.is_file()
        assets.append({"ref": ref, "path": target.relative_to(REPO).as_posix(), "exists": ok})
        if not ok:
            missing.append(ref)
    return assets, missing


def check(root: Path = REPO) -> dict:
    web = root / "web"
    index_html = web / "index.html"
    app_js = web / "app.js"
    problems: list[str] = []

    if not index_html.is_file():
        problems.append("缺少 web/index.html")
    if not app_js.is_file():
        problems.append("缺少 web/app.js")

    bundlers = _bundlers(root)
    if bundlers:
        problems.append(
            "检测到打包器配置 %s —— 前端已不是纯静态资产，STATIC_ASSET_VERIFIED 不成立，"
            "CI 需要改成真实构建" % ", ".join(bundlers))

    assets: list[dict] = []
    if index_html.is_file():
        assets, missing = _assets(index_html)
        if missing:
            problems.append("index.html 引用的资源不存在：%s" % ", ".join(missing))

    module_lines = 0
    if app_js.is_file():
        text = app_js.read_text(encoding="utf-8", errors="replace")
        module_lines = len(MODULE_LINE_RE.findall(text))
        if module_lines:
            problems.append(
                "web/app.js 含 %d 行顶层 import/export，但 index.html 用经典 <script src> 引入；"
                "两者不一致（要么改回经典脚本，要么显式声明 type=module）" % module_lines)

    for junk in ("web/node_modules", "web/dist", "node_modules", "dist"):
        if (root / junk).is_dir():
            problems.append("发现构建产物目录 %s（不应入库）" % junk)

    total_bytes = sum((root / a["path"]).stat().st_size for a in assets if a["exists"])
    return {
        "verdict": "STATIC_ASSET_VERIFIED" if not problems else "STATIC_ASSET_UNVERIFIED",
        "bundlers": bundlers,
        "assets": assets,
        "asset_bytes": total_bytes,
        "app_js_bytes": app_js.stat().st_size if app_js.is_file() else 0,
        "module_lines": module_lines,
        "problems": problems,
    }


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="前端静态资产判定（STATIC_ASSET_VERIFIED）")
    ap.add_argument("--root", default=str(REPO))
    ap.add_argument("--json", action="store_true")
    args = ap.parse_args(argv)

    result = check(Path(args.root).resolve())
    if args.json:
        print(json.dumps(result, ensure_ascii=False, indent=2))
    else:
        print("%s 无打包器；静态资源 %d 个（%d 字节）；app.js %d 字节、顶层模块语句 %d 行"
              % (result["verdict"], len(result["assets"]), result["asset_bytes"],
                 result["app_js_bytes"], result["module_lines"]))
        for a in result["assets"]:
            print("  asset %-24s -> %s (%s)" % (a["ref"], a["path"], "ok" if a["exists"] else "MISSING"))
        for p in result["problems"]:
            print("  PROBLEM %s" % p)
    return 0 if result["verdict"] == "STATIC_ASSET_VERIFIED" else 1


if __name__ == "__main__":
    sys.exit(main())
