"""Docker 构建上下文检查（D-CI-01 · job image 前置门禁）。

在 `docker build` 之前回答三个问题，任何一个为否都不该继续构建：

  1. **上下文里不会混进不该进镜像的东西**：.dockerignore 必须覆盖 .git / .env /
     var / backups / reports / personal / 密钥 / SQLite 库（含 -wal/-shm）；
  2. **上下文里确实包含运行所需的东西**：fundana / web / config / deploy /
     requirements*.txt 不能被 .dockerignore 误伤；
  3. **没有 Windows 保留名文件**（CON / PRN / AUX / NUL / COM1-9 / LPT1-9）：
     这类文件在 Windows 上建不出来，但可以从别的机器带进来，一旦存在，
     `docker build` 在传输上下文阶段就会失败，且报错信息很难懂（F-17 同类问题）。

.dockerignore 的匹配规则按 Docker 的实际语义简化实现：pattern 命中路径本身、
命中任一祖先目录、或不含 `/` 时命中任意层级的 basename，都算被忽略。

用法：
  python scripts/ci/docker_context_check.py [--root .] [--json]
退出码：0 = 可以构建；1 = 有阻断问题。
"""
from __future__ import annotations

import argparse
import fnmatch
import json
import re
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]

# 必须被 .dockerignore 挡在上下文之外（路径样本 → 为什么）
MUST_IGNORE = {
    ".git/config": "版本库元数据",
    ".env": "真实配置值（AGENTS.md §6）",
    ".env.local": ".env.* 变体",
    "var/db/fundana.db": "SQLite 生产库",
    "var/db/fundana.db-wal": "SQLite WAL",
    "var/db/fundana.db-shm": "SQLite SHM",
    "var/raw/dump.json": "原始 API 响应转储",
    "backups/2026-12-13.tar.gz": "生产备份",
    "backup/state.zip": "状态包",
    "reports/site/index.html": "发布产物",
    "data/fundana.db": "库副本",
    "personal/notes.md": "个人数据",
    ".venv/Scripts/python.exe": "本地虚拟环境",
    "certs/server.pem": "证书/私钥",
    "certs/server.key": "私钥",
}

# 必须留在上下文里（否则镜像缺文件）
MUST_KEEP = [
    "fundana/__init__.py",
    "fundana/api/server.py",
    "fundana/migrations/0001_init.sql",
    "web/index.html",
    "web/app.js",
    "config/app.yaml",
    "deploy/docker/Dockerfile",
    "deploy/docker/entrypoint.sh",
    "deploy/docker/healthcheck.py",
    "requirements.txt",
    "requirements-ci.txt",
    "scripts/ci/fixture_db.py",
]

RESERVED_RE = re.compile(r"^(CON|PRN|AUX|NUL|COM[1-9]|LPT[1-9])(\..*)?$", re.IGNORECASE)
SKIP_DIRS = {".git", "node_modules", ".venv", "build", "__pycache__", "var", "reports",
             "backups", "backup", "dist", ".ci"}


def load_dockerignore(path: Path) -> list[str]:
    if not path.is_file():
        return []
    out = []
    for line in path.read_text(encoding="utf-8", errors="replace").splitlines():
        line = line.strip()
        if not line or line.startswith("#"):
            continue
        if line.startswith("!"):
            continue  # 白名单条目单独看，不参与"是否忽略"的判定
        out.append(line)
    return out


def is_ignored(rel: str, patterns: list[str]) -> bool:
    rel = rel.replace("\\", "/").lstrip("./")
    parts = rel.split("/")
    for raw in patterns:
        p = raw.replace("\\", "/").lstrip("./").rstrip("/")
        if not p:
            continue
        if fnmatch.fnmatch(rel, p) or fnmatch.fnmatch(rel, p + "/"):
            return True
        if "/" not in p and fnmatch.fnmatch(parts[-1], p):
            return True
        for i in range(1, len(parts)):
            ancestor = "/".join(parts[:i])
            if fnmatch.fnmatch(ancestor, p):
                return True
    return False


def scan_reserved(root: Path) -> list[str]:
    hits = []
    for p in root.rglob("*"):
        if any(part in SKIP_DIRS for part in p.relative_to(root).parts):
            continue
        if p.is_file() and RESERVED_RE.match(p.name):
            hits.append(p.relative_to(root).as_posix())
        if len(hits) >= 50:
            break
    return hits


def check(root: Path = REPO) -> dict:
    problems: list[str] = []
    patterns = load_dockerignore(root / ".dockerignore")
    if not patterns:
        problems.append("缺少 .dockerignore 或为空：构建上下文会包含 .git/var/密钥")

    leaked = [rel for rel in MUST_IGNORE if not is_ignored(rel, patterns)]
    for rel in leaked:
        problems.append("上下文未被忽略：%s（%s）" % (rel, MUST_IGNORE[rel]))

    missing = [rel for rel in MUST_KEEP if not (root / rel).exists()]
    for rel in missing:
        problems.append("构建上下文缺少必需文件：%s" % rel)
    dropped = [rel for rel in MUST_KEEP if (root / rel).exists() and is_ignored(rel, patterns)]
    for rel in dropped:
        problems.append(".dockerignore 误伤必需文件：%s" % rel)

    reserved = scan_reserved(root)
    for rel in reserved:
        problems.append("Windows 保留名文件（docker build 会失败）：%s" % rel)

    return {
        "ok": not problems,
        "dockerignore_patterns": len(patterns),
        "leaked": leaked,
        "missing": missing,
        "dropped": dropped,
        "reserved": reserved,
        "problems": problems,
    }


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="Docker 构建上下文检查")
    ap.add_argument("--root", default=str(REPO))
    ap.add_argument("--json", action="store_true")
    args = ap.parse_args(argv)

    result = check(Path(args.root).resolve())
    if args.json:
        print(json.dumps(result, ensure_ascii=False, indent=2))
    elif result["ok"]:
        print("CONTEXT_CHECK_OK .dockerignore %d 条规则；忽略 %d 类敏感路径；无保留名文件"
              % (result["dockerignore_patterns"], len(MUST_IGNORE)))
    else:
        print("CONTEXT_CHECK_FAILED %d 个问题" % len(result["problems"]))
        for p in result["problems"]:
            print("  - %s" % p)
    return 0 if result["ok"] else 1


if __name__ == "__main__":
    sys.exit(main())
