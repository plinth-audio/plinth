#!/usr/bin/env python3
"""Build a release package:  python3 release/build.py [--version 1.2.0] [--repo owner/name] [--out dist]

Creates in --out:
  plinth-<version>.tar.gz   plinth-<version>/{app/, web/, system/, launcher.py, setup.sh, VERSION, REPO}
  SHA256SUMS

The web interface is built for it (pnpm generate), except with --skip-web (uses the existing build).
Called by .github/workflows/release.yml for every tag "v*"; works locally too.
REPO decides where the stand gets updates from later (forks automatically get their own).
"""
from __future__ import annotations

import argparse
import hashlib
import io
import os
import re
import subprocess
import sys
import tarfile
import time

PI = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SKIP = {"__pycache__", ".DS_Store", ".pytest_cache"}


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--version", default=open(os.path.join(PI, "VERSION")).read().strip())
    p.add_argument("--repo", default=os.environ.get("GITHUB_REPOSITORY", ""))
    p.add_argument("--catalog-repo", default="", help="catalog repo (default: <owner of --repo>/plinth-plugins)")
    p.add_argument("--out", default=os.path.join(PI, "release", "dist"))
    p.add_argument("--skip-web", action="store_true")
    a = p.parse_args()

    ver = a.version.lstrip("v")
    if not re.fullmatch(r"\d+\.\d+\.\d+(-[0-9A-Za-z.-]+)?", ver):
        sys.exit(f"Invalid version: {ver} (expected e.g. 1.2.0 or 1.3.0-beta.1)")
    if not a.repo:
        print("Note: no --repo given – this package will not be able to find updates.")

    web = os.path.join(PI, "web")
    if not a.skip_web:
        subprocess.run(["pnpm", "install", "--frozen-lockfile"], cwd=web, check=True)
        subprocess.run(["pnpm", "generate"], cwd=web, check=True)
    public = os.path.join(web, ".output", "public")
    if not os.path.isfile(os.path.join(public, "index.html")):
        sys.exit("Web interface not built (web/.output/public missing)")

    top = f"plinth-{ver}"
    os.makedirs(a.out, exist_ok=True)
    pkg = os.path.join(a.out, f"{top}.tar.gz")

    def add_tree(tar, src, dest):
        for base, dirs, files in os.walk(src, followlinks=True):
            dirs[:] = sorted(d for d in dirs if d not in SKIP)
            for name in sorted(files):
                if name in SKIP or name.endswith(".pyc"):
                    continue
                path = os.path.join(base, name)
                tar.add(path, f"{top}/{dest}/{os.path.relpath(path, src)}", recursive=False, filter=clean)

    def add_text(tar, name, text):
        data = text.encode()
        info = tarfile.TarInfo(f"{top}/{name}")
        info.size, info.mode, info.mtime = len(data), 0o644, int(time.time())
        tar.addfile(info, io.BytesIO(data))

    def clean(info):
        info.uid = info.gid = 0
        info.uname = info.gname = ""
        return info

    with tarfile.open(pkg, "w:gz") as tar:
        add_tree(tar, os.path.join(PI, "app", "plinth"), "app/plinth")
        add_tree(tar, os.path.join(PI, "app", "examples"), "app/examples")
        for f in ("requirements.txt",):
            tar.add(os.path.join(PI, "app", f), f"{top}/app/{f}", filter=clean)
        tar.add(os.path.join(PI, "launcher.py"), f"{top}/launcher.py", filter=clean)
        add_tree(tar, os.path.join(PI, "system"), "system")
        tar.add(os.path.join(PI, "setup.sh"), f"{top}/setup.sh", filter=clean)
        add_tree(tar, public, "web")
        add_text(tar, "VERSION", ver + "\n")
        add_text(tar, "REPO", a.repo + "\n")
        catalog = a.catalog_repo or (a.repo.split("/")[0] + "/plinth-plugins" if a.repo else "")
        if catalog:
            add_text(tar, "CATALOG", catalog + "\n")

    digest = hashlib.sha256(open(pkg, "rb").read()).hexdigest()
    with open(os.path.join(a.out, "SHA256SUMS"), "w") as f:
        f.write(f"{digest}  {os.path.basename(pkg)}\n")
    print(f"{pkg} ({os.path.getsize(pkg) / 1e6:.1f} MB)\nsha256 {digest}")


if __name__ == "__main__":
    main()
