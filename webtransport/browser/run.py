#!/usr/bin/env python3
"""Run WebTransport T5 and T10 on Boat with the installed Hirsel toolchain."""

import argparse
import json
from pathlib import Path
import shutil
import subprocess
import sys


HERE = Path(__file__).resolve().parent
CHECKOUT = HERE.parents[1]
DISPATCH = Path("/workspace/code/hirsel-briefs/tools/boat-dispatch")
T10 = "hirsel.ai/webtransport@1/laws/certificate_rotation_accepts_either"
ENTRY = "hirsel.ai/webtransport_browser_echo@1/main/main"
PLAYWRIGHT = "1.63.0"

sys.path.insert(0, str(CHECKOUT / "ci"))
from workspace import copy_workspace


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--compiler", required=True, type=Path,
                        help="hirsel executable inside the installed toolchain prefix")
    parser.add_argument("--law", choices=("t5", "t10"), help="select one law; default runs both")
    parser.add_argument("--work", required=True, type=Path)
    args = parser.parse_args()
    work = args.work.resolve()
    compiler = args.compiler.resolve()
    if not (compiler.parent / "hirsel-core-toolchain.json").is_file():
        parser.error("--compiler must name hirsel inside the installed toolchain prefix")
    bundle = work / "bundle"
    workspace = bundle / "realtime"
    workspace.mkdir(parents=True)
    shutil.copytree(compiler.parent, bundle / "toolchain", ignore=shutil.ignore_patterns(".git"))
    copy_workspace(compiler, CHECKOUT, workspace)
    hirsel = f'../toolchain/{compiler.name}'
    common = '''set -e
mkdir -p /dev/shm/hirsel-wt-laws
export TMPDIR=/dev/shm/hirsel-wt-laws HIRSEL_JOBS=2
trap 'rm -rf "$TMPDIR"' EXIT
cd realtime
'''
    rotation = common + f"""
{hirsel} fetch webtransport --locked
{hirsel} test webtransport --frozen --exact {T10} --test-timeout 300 --rerun -j 1
"""
    echo = common + f"""
{hirsel} fetch webtransport/browser --locked
{hirsel} build webtransport/browser --frozen --entry {ENTRY} \\
  --set build.root_limit=268435456 --grant Random --grant Clock --grant Stdout \\
  --grant 'Net=UdpBind 127.0.0.1/32 0-65535;UdpSend 127.0.0.1/32 1-65535' -o echo
command -v npm >/dev/null || (sudo -n apt-get update -qq && sudo -n apt-get install -y nodejs npm)
npm install --ignore-scripts --no-save --no-audit --no-fund playwright-core@{PLAYWRIGHT}
node_modules/.bin/playwright-core install --with-deps chromium firefox
node webtransport/browser/browser_echo.mjs "$PWD/echo"
"""
    jobs = [
        {"lane": "webtransport-t10", "bundle": "bundle", "command": rotation, "seconds": 180},
        {"lane": "webtransport-t5", "bundle": "bundle", "command": echo, "seconds": 600},
    ]
    if args.law:
        jobs = [job for job in jobs if job["lane"] == f"webtransport-{args.law}"]
    manifest = work / "jobs.json"
    manifest.write_text(json.dumps(jobs) + "\n")
    return subprocess.call([DISPATCH, "--manifest", manifest, "--batch-seconds", "900"], cwd=work)


if __name__ == "__main__":
    raise SystemExit(main())
