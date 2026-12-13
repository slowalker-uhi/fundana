"""镜像校验（D-CI-01 · job image-verify）。

image job 用 `docker save | gzip` 产出 artifact；本脚本在**另一个 job** 里
下载 artifact、`docker load` 之后核对，回答的是"传出去的东西还是不是我们构建的那一个"：

  - **image ID**：与构建 step 写进 meta.json 的 Id 完全一致（sha256 全串）；
  - **架构**：Os/Architecture 与预期一致（默认 linux/amd64）；
  - **labels**：`fundana.build.git_sha` / `fundana.build.version` /
    `org.opencontainers.image.revision` 与本次 commit 一致 —— 这是"镜像确实来自
    这个 commit"的唯一硬证据，也是回滚时认镜像的依据（AGENTS.md §8/§9）。

只用只读命令（docker image inspect），不构建、不 push、不启动容器。

用法：
  python scripts/ci/verify_image.py --image fundana:ci --expected-sha 4e277cd \
      --expected-version 1.0.29 [--expected-id sha256:...] [--expected-arch linux/amd64]
退出码：0 = 全部匹配；1 = 有不匹配项。
"""
from __future__ import annotations

import argparse
import json
import subprocess
import sys

LABEL_SHA = "fundana.build.git_sha"
LABEL_VERSION = "fundana.build.version"
LABEL_REVISION = "org.opencontainers.image.revision"


def inspect(image: str) -> dict:
    out = subprocess.run(["docker", "image", "inspect", image],
                         capture_output=True, text=True, encoding="utf-8", errors="replace")
    if out.returncode != 0:
        raise SystemExit("docker image inspect 失败：%s\n%s" % (image, (out.stderr or out.stdout).strip()))
    try:
        data = json.loads(out.stdout)
    except ValueError as exc:
        raise SystemExit("无法解析 docker image inspect 输出：%s" % exc)
    if not data:
        raise SystemExit("docker image inspect 返回空：%s" % image)
    return data[0]


def sha_matches(expected: str, actual: str | None) -> bool:
    """commit 允许短写：github.sha 是全 40 位，镜像 label 里可能是 7 位。"""
    if not actual:
        return False
    e, a = expected.strip().lower(), actual.strip().lower()
    if not e or not a:
        return False
    return e == a or (len(a) >= 7 and e.startswith(a)) or (len(e) >= 7 and a.startswith(e))


def verify(image: str, expected_sha: str, expected_version: str,
           expected_id: str | None, expected_arch: str) -> list[str]:
    info = inspect(image)
    labels = (info.get("Config") or {}).get("Labels") or {}
    problems: list[str] = []

    if expected_id and info.get("Id") != expected_id:
        problems.append("image ID 不一致：期望 %s，实际 %s" % (expected_id, info.get("Id")))

    arch = "%s/%s" % (info.get("Os"), info.get("Architecture"))
    if arch != expected_arch:
        problems.append("架构不一致：期望 %s，实际 %s" % (expected_arch, arch))

    for label, expected in ((LABEL_SHA, expected_sha), (LABEL_REVISION, expected_sha)):
        if not sha_matches(expected, labels.get(label)):
            problems.append("label %s 不匹配：期望 %s，实际 %r" % (label, expected_sha, labels.get(label)))
    if labels.get(LABEL_VERSION) != expected_version:
        problems.append("label %s 不匹配：期望 %s，实际 %r"
                        % (LABEL_VERSION, expected_version, labels.get(LABEL_VERSION)))

    print("IMAGE %s" % image)
    print("  Id           %s" % info.get("Id"))
    print("  Arch         %s" % arch)
    print("  Size         %s" % info.get("Size"))
    for label in (LABEL_SHA, LABEL_VERSION, LABEL_REVISION):
        print("  %-12s %r" % (label.split(".")[-1][:12], labels.get(label)))
    return problems


def load_meta(path: str) -> dict:
    with open(path, encoding="utf-8") as fh:
        return json.load(fh)


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="核对 docker load 后的镜像 ID / labels / 架构")
    ap.add_argument("--image", default=None, help="镜像 tag；给了 --meta 可省略")
    ap.add_argument("--meta", default=None, help="构建 step 写出的 meta.json（提供 tag/Id/version 期望值）")
    ap.add_argument("--expected-sha", required=True)
    ap.add_argument("--expected-version", default=None)
    ap.add_argument("--expected-id", default=None)
    ap.add_argument("--expected-arch", default="linux/amd64")
    args = ap.parse_args(argv)

    meta = load_meta(args.meta) if args.meta else {}
    image = args.image or meta.get("tag")
    if not image:
        raise SystemExit("既没有 --image 也没有 --meta 里的 tag，无法校验")
    version = args.expected_version or meta.get("build_version")
    if not version:
        raise SystemExit("缺少期望版本：--expected-version 或 meta.json 的 build_version")
    expected_id = args.expected_id or meta.get("image_id")

    problems = verify(image, args.expected_sha, version, expected_id, args.expected_arch)
    if problems:
        print("IMAGE_VERIFY_FAILED %d 项不匹配" % len(problems))
        for p in problems:
            print("  - %s" % p)
        return 1
    print("IMAGE_VERIFY_OK Id / 架构 / labels(%s,%s,%s) 全部匹配"
          % (LABEL_SHA, LABEL_VERSION, LABEL_REVISION))
    return 0


if __name__ == "__main__":
    sys.exit(main())
