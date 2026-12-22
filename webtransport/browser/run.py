#!/usr/bin/env python3
"""Run WebTransport T5 (browser echo) and T10 (certificate rotation) with the installed
Hirsel toolchain.

    python3 webtransport/browser/run.py --compiler <prefix>/hirsel \
        --package-store <store> --work <dir>

It needs node and npm, and the system libraries Playwright's Chromium and Firefox
load (`playwright-core install-deps chromium firefox`).
"""

import argparse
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


def scripts(hirsel):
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
node_modules/.bin/playwright-core install chromium firefox
node webtransport/browser/browser_echo.mjs "$PWD/echo"
"""
    return {"t10": rotation, "t5": echo}


def run(compiler, store, work, laws):
    workspace = work / "realtime"
    workspace.mkdir(parents=True)
    copy_workspace(compiler, CHECKOUT, workspace)
    shutil.copytree(store, workspace / "packages")
    bodies = scripts(shlex.quote(str(compiler)))
    status = 0
    for law in laws:
        print(f"=== webtransport-{law}", flush=True)
        code = subprocess.call(["bash", "-c", bodies[law]], cwd=workspace)
        print(f"{'PASS' if code == 0 else 'FAIL'} webtransport-{law} (exit {code})", flush=True)
        status = status or code
    return status


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--compiler", required=True, type=Path,
                        help="hirsel executable inside the installed toolchain prefix")
    parser.add_argument("--package-store", required=True, type=Path,
                        help="package store holding every library hirsel.lock names")
    parser.add_argument("--law", choices=("t5", "t10"), help="select one law; default runs both")
    parser.add_argument("--work", required=True, type=Path, help="a new directory for the staged workspace")
    args = parser.parse_args()
    work = args.work.resolve()
    compiler = args.compiler.resolve()
    store = args.package_store.resolve()
    if not (compiler.parent / "core-packages").is_dir():
        parser.error("--compiler must name hirsel inside the installed toolchain prefix")
    laws = [args.law] if args.law else ["t10", "t5"]
    return run(compiler, store, work, laws)


if __name__ == "__main__":
    raise SystemExit(main())
