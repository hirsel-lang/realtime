#!/usr/bin/env python3
"""Build and run the SFU deployment (webrtc.md N1): the room place, signal.serve and the
TURN relay in one Hirsel process on 127.0.0.1, serving the call page at http://<listen>/.

    python3 webrtc_sfu/service/run.py --hirsel <hirsel> --package-store <store> \\
        --work /tmp/sfu -- \\
        --rooms 1 --participants 17 --unit-bytes 268435456 --down-tracks 12
"""
import argparse
import os
import shutil
import socket
import subprocess
import sys
import time
from pathlib import Path

PROGRAM = Path(__file__).resolve().parent
N_PLACE = "1048576"


def run_hirsel(compiler, words, *paths):
    """Run `words`, naming each `{n}` path from the nearest directory that holds them all."""
    root = os.path.commonpath(paths)
    names = [os.path.relpath(path, root) for path in paths]
    subprocess.run([compiler, *(word.format(*names) for word in words)], check=True, cwd=root)


def build(compiler, store, work, web, net_grant):
    work.mkdir(parents=True, exist_ok=True)
    executable = work / "sfu"
    run_hirsel(compiler, [
        "build", "{0}", "--frozen", "--package-store", "{1}", "--grant", f"ReadOnlyDir={web}",
        "--grant", "Tasks", "--grant", "Clock", "--grant", "Random", "--grant", "Telemetry", "--grant", "Stdout",
        "--grant", "Stderr",
        "--grant", f"Net={net_grant}",
        "--set", f"build.root_limit={4 << 30}", "-o", "{2}",
    ], PROGRAM, store, executable)
    return executable


def same_executable(left, right):
    try:
        return os.path.samefile(left, right)
    except OSError:
        return False


def mise_executable(name, mise):
    result = subprocess.run([mise, "which", name], capture_output=True, text=True)
    if result.returncode != 0:
        return None
    candidate = Path(result.stdout.strip())
    if candidate.is_file() and os.access(candidate, os.X_OK):
        return str(candidate)
    return None


def host_executable(name):
    found = shutil.which(name)
    mise = shutil.which("mise")
    if mise and (found is None or same_executable(found, mise)):
        resolved = mise_executable(name, mise)
        if resolved:
            return resolved
    return found or name


def prepare_web(compiler, executable, web):
    """The SDK bindings `hirsel sdk ts` writes for this place, the page, and its bundle."""
    generated = web / "generated"
    generated.mkdir(parents=True, exist_ok=True)
    run_hirsel(compiler, [
        "sdk", "ts", "{0}", "--output", "{1}", "--set", f"place.n_place={N_PLACE}",
    ], executable, generated / "place")
    shutil.copyfile(PROGRAM / "index.html", web / "index.html")
    npm = host_executable("npm")
    subprocess.run([
        npm, "exec", "--yes", "--package=esbuild@0.25.12", "--", "esbuild", PROGRAM / "page.ts", "--bundle",
        "--format=esm", f"--alias:generated={generated}", f"--outfile={web / 'client.js'}",
    ], check=True, cwd=PROGRAM)


def command(executable, listen, args):
    return [executable, "--listen", listen, "--origin", f"http://{listen}",
            "--relay-allocations", "16", *args]


def wait_for_listener(server, listen, seconds=60):
    host, port = listen.rsplit(":", 1)
    end = time.monotonic() + seconds
    while True:
        if server.poll() is not None:
            raise RuntimeError(f"service exited before listening (status {server.returncode})")
        if time.monotonic() > end:
            raise RuntimeError("service did not listen")
        try:
            with socket.create_connection((host, int(port))):
                return
        except OSError:
            time.sleep(0.05)


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--hirsel", type=Path, required=True)
    parser.add_argument("--package-store", type=Path, required=True)
    parser.add_argument("--work", type=Path, required=True)
    parser.add_argument("--listen", default="127.0.0.1:7800")
    parser.add_argument("--net-grant", default=(
        "Listen 127.0.0.1/32 0-65535;UdpBind 127.0.0.1/32 0-65535;"
        "UdpSend 127.0.0.1/32 1-65535;Connect 127.0.0.1/32 1-65535"),
        help="Net rules to grant the built service")
    parser.add_argument("--build-only", action="store_true")
    parser.add_argument("service_args", nargs=argparse.REMAINDER,
                        help="after --: --rooms N --participants N --unit-bytes N --down-tracks N, then optional service flags (local TURN allocation default: 16)")
    args = parser.parse_args()
    compiler, work = args.hirsel.resolve(), args.work.resolve()
    web = work / "web"
    web.mkdir(parents=True, exist_ok=True)
    executable = build(compiler, args.package_store.resolve(), work, web, args.net_grant)
    prepare_web(compiler, executable, web / "dist")
    if args.build_only:
        print(executable)
        return 0
    rest = args.service_args[1:] if args.service_args[:1] == ["--"] else args.service_args
    with subprocess.Popen(command(executable, args.listen, rest), cwd=PROGRAM) as server:
        wait_for_listener(server, args.listen)
        print(f"http://{args.listen}/", flush=True)
        try:
            return server.wait()
        except KeyboardInterrupt:
            return server.wait()


if __name__ == "__main__":
    sys.exit(main())
