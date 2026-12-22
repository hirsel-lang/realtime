#!/usr/bin/env python3
"""Run WebTransport T5 (browser echo) and T10 (certificate rotation) with the installed
Hirsel toolchain, either on this machine (--local) or on Boat VMs (--boat-dispatch).

    python3 webtransport/browser/run.py --compiler <prefix>/hirsel \
        --package-store <store> --work <dir> --local

--local needs node and npm, and the system libraries Playwright's Chromium and Firefox
load (`playwright-core install-deps chromium firefox`).
"""

import argparse
import json
import os
from pathlib import Path
import shlex
import shutil
import subprocess
import sys


HERE = Path(__file__).resolve().parent
CHECKOUT = HERE.parents[1]
T10 = "hirsel.ai/webtransport@1/laws/certificate_rotation_accepts_either"
ENTRY = "hirsel.ai/webtransport_browser_echo@1/main/main"
PLAYWRIGHT = "1.63.0"

sys.path.insert(0, str(CHECKOUT / "ci"))
from workspace import copy_workspace


def scripts(hirsel, install):
    """The T10 and T5 shell bodies, run from the staged workspace root beside its package store."""
    locked = "--frozen --package-store packages"
    rotation = f"""set -e
{hirsel} test webtransport {locked} --all --exact {T10} --test-timeout 300 --rerun -j 1
"""
    echo = f"""set -e
{hirsel} build webtransport/browser {locked} --entry {ENTRY} \\
  --set build.root_limit=268435456 --grant Random --grant Clock --grant Stdout \\
  --grant 'Net=UdpBind 127.0.0.1/32 0-65535;UdpSend 127.0.0.1/32 1-65535' -o echo
npm install --ignore-scripts --no-save --no-audit --no-fund playwright-core@{PLAYWRIGHT}
node_modules/.bin/playwright-core {install} chromium firefox
node webtransport/browser/browser_echo.mjs "$PWD/echo"
"""
    return {"t10": rotation, "t5": echo}


def run_local(compiler, store, work, laws):
    workspace = work / "realtime"
    workspace.mkdir(parents=True)
    copy_workspace(compiler, CHECKOUT, workspace)
    shutil.copytree(store, workspace / "packages")
    bodies = scripts(shlex.quote(str(compiler)), "install")
    status = 0
    for law in laws:
        print(f"=== webtransport-{law}", flush=True)
        code = subprocess.call(["bash", "-c", bodies[law]], cwd=workspace)
        print(f"{'PASS' if code == 0 else 'FAIL'} webtransport-{law} (exit {code})", flush=True)
        status = status or code
    return status


def run_boat(dispatch, compiler, store, work, laws):
    bundle = work / "bundle"
    workspace = bundle / "realtime"
    workspace.mkdir(parents=True)
    shutil.copytree(compiler.parent, bundle / "toolchain", ignore=shutil.ignore_patterns(".git"))
    copy_workspace(compiler, CHECKOUT, workspace)
    shutil.copytree(store, workspace / "packages")
    prelude = """set -e
mkdir -p /dev/shm/hirsel-wt-laws
export TMPDIR=/dev/shm/hirsel-wt-laws HIRSEL_JOBS=2
trap 'rm -rf "$TMPDIR"' EXIT
cd realtime
"""
    prelude += "command -v npm >/dev/null || (sudo -n apt-get update -qq && sudo -n apt-get install -y nodejs npm)\n"
    bodies = scripts(f"../toolchain/{compiler.name}", "install --with-deps")
    seconds = {"t10": 180, "t5": 600}
    jobs = [{"lane": f"webtransport-{law}", "bundle": "bundle", "command": prelude + bodies[law],
             "seconds": seconds[law]} for law in laws]
    manifest = work / "jobs.json"
    manifest.write_text(json.dumps(jobs) + "\n")
    return subprocess.call([dispatch, "--manifest", manifest, "--batch-seconds", "900"], cwd=work)


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--compiler", required=True, type=Path,
                        help="hirsel executable inside the installed toolchain prefix")
    parser.add_argument("--package-store", required=True, type=Path,
                        help="package store holding every library hirsel.lock names")
    parser.add_argument("--law", choices=("t5", "t10"), help="select one law; default runs both")
    parser.add_argument("--work", required=True, type=Path, help="a new directory for the staged workspace")
    where = parser.add_mutually_exclusive_group(required=True)
    where.add_argument("--local", action="store_true", help="run on this machine")
    where.add_argument("--boat-dispatch", type=Path, metavar="PATH", help="run on Boat through this boat-dispatch")
    args = parser.parse_args()
    work = args.work.resolve()
    compiler = args.compiler.resolve()
    store = args.package_store.resolve()
    if not (compiler.parent / "core-packages").is_dir():
        parser.error("--compiler must name hirsel inside the installed toolchain prefix")
    laws = [args.law] if args.law else ["t10", "t5"]
    if args.local:
        return run_local(compiler, store, work, laws)
    if not os.access(args.boat_dispatch, os.X_OK):
        parser.error(f"--boat-dispatch {args.boat_dispatch} is not executable")
    return run_boat(args.boat_dispatch, compiler, store, work, laws)


if __name__ == "__main__":
    raise SystemExit(main())
