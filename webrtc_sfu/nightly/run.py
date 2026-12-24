#!/usr/bin/env python3
"""Build RTC-10 N3 with FFmpeg's 720p VP8 fixture and run it on Boat."""
import argparse
import json
from pathlib import Path
import re
import shutil
import struct
import subprocess
import sys
import tempfile

HERE = Path(__file__).resolve().parent
CHECKOUT = HERE.parents[1]
PERF_UNIT = "hirsel-perf-tick.service"

sys.path.insert(0, str(CHECKOUT / "ci"))
from workspace import copy_workspace, export


def video_source(path):
    """Compile one 30-frame GOP into the test program. The VM needs only the executable."""
    video = subprocess.check_output([
        "ffmpeg", "-v", "error", "-f", "lavfi", "-i", "testsrc2=size=1280x720:rate=30",
        "-frames:v", "30", "-c:v", "libvpx", "-threads", "2", "-b:v", "300k",
        "-g", "30", "-auto-alt-ref", "0", "-f", "ivf", "pipe:1",
    ])
    if video[:4] != b"DKIF" or struct.unpack_from("<4sHH", video, 8) != (b"VP80", 1280, 720):
        raise ValueError("FFmpeg did not write 720p VP8")
    offset = 32
    arms = []
    while offset < len(video):
        size = struct.unpack_from("<I", video, offset)[0]
        frame = video[offset + 12:offset + 12 + size]
        if not frame or len(frame) != size:
            raise ValueError("truncated IVF frame")
        arms.append(f'        {len(arms)} => b"' + "".join(f"\\x{byte:02x}" for byte in frame) + '",')
        offset += 12 + size
    if len(arms) != 30:
        raise ValueError(f"expected 30 VP8 frames, got {len(arms)}")
    path.write_text('fn n3_video(i: u64) -> Bytes {\n    match i {\n' +
                    "\n".join(arms) + '\n        _ => fail("unknown video frame"),\n    }\n}\n')


def build(args):
    bundle = args.scratch / "bundle"
    bundle.mkdir(parents=True, exist_ok=True)
    fixture = args.scratch / "frames.hirsel"
    video_source(fixture)
    with tempfile.TemporaryDirectory(prefix="rtc10-n3-workspace-") as directory:
        workspace = Path(directory)
        copy_workspace(args.compiler, CHECKOUT, workspace)
        member = workspace / "webrtc_sfu"
        manifest = member / "hirsel.hdata"
        package = export(args.compiler, manifest)
        sources = package["tests"]["fields"][0]["sources"] + [["pool.hirsel", "laws"], ["frames.hirsel", "laws"]]
        shutil.copyfile(HERE / "pool.hirsel", member / "pool.hirsel")
        shutil.copyfile(fixture, member / "frames.hirsel")
        original = manifest.read_text()
        start = original.index("    sources: [") + len("    sources: [")
        tests = original.index("    tests: Some(Tests(")
        included = "".join(f"\n        ({json.dumps(file)}, {json.dumps(module)})," for file, module in sources)
        manifest.write_text(original[:start] + included + original[start:tests] + ")\n")
        subprocess.run([args.compiler, "fetch", "webrtc_sfu", "--locked"], check=True, cwd=workspace)
        subprocess.run([
            args.compiler, "build", "webrtc_sfu", "--frozen",
            "--entry", "hirsel.ai/webrtc_sfu@2/laws/main",
            "--release", "--set", f"build.root_limit={1 << 30}",
            "--grant", "Clock", "--grant", "Tasks", "--grant", "Stdout", "-o", bundle / "n3",
        ], check=True, cwd=workspace)
    (bundle / "n3.dwarf").unlink(missing_ok=True)
    (bundle / "n3.dwp").unlink(missing_ok=True)
    print(bundle)


def installed_perf():
    """The installed hirsel-perf's data root, and the Exec approval its own unit starts it with.

    It refuses to start unless the approval names exactly the profiles it was built with."""
    start = subprocess.check_output(
        ["systemctl", "--user", "show", PERF_UNIT, "--property=ExecStart", "--value"], text=True)
    found = re.search(r"argv\[\]=(\S+)/bin/hirsel-perf (--hirsel-exec=\S+ \S+) ", start)
    if not found:
        raise SystemExit(f"{PERF_UNIT} does not start an installed hirsel-perf")
    return Path(found[1]), found[2]


def run(args):
    results = args.scratch / "results"
    results.mkdir(parents=True, exist_ok=True)
    data, approval = installed_perf()
    # hirsel-perf fetches nothing from a failed job, so the job records its status instead.
    job = {
        "lane": "rtc10-n3", "bundle": "bundle", "seconds": 900,
        "command": "systemd-run --user --scope --quiet -p MemoryMax=2G -p MemorySwapMax=0 "
                   "/usr/bin/time -v -o n3.time ./n3 >n3.out 2>n3.err; echo $? >n3.status",
        "fetch": [f"{name}:{results}" for name in ("n3.status", "n3.out", "n3.err", "n3.time")],
    }
    # It reads the manifest and bundle only below its data root.
    with tempfile.TemporaryDirectory(prefix="rtc10-n3-", dir=data) as directory:
        stage = Path(directory)
        shutil.copytree(args.scratch / "bundle", stage / "bundle")
        manifest = stage / "manifest.json"
        manifest.write_text(json.dumps([job]))
        subprocess.run([data / "bin/hirsel-perf", approval, "boat", "dispatch",
                        manifest.relative_to(data), "--ttl", "3600"], check=True, cwd=data)
    print((results / "n3.out").read_text(), end="", flush=True)
    status = (results / "n3.status").read_text().strip()
    if status != "0":
        raise SystemExit(f"n3 exited {status}: {(results / 'n3.err').read_text()}")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(required=True)
    for name, command in (("build", build), ("run", run)):
        sub = commands.add_parser(name)
        sub.set_defaults(command=command)
        sub.add_argument("--scratch", type=Path, required=True)
        if name == "build":
            sub.add_argument("--compiler", type=Path, required=True)
    args = parser.parse_args()
    args.scratch = args.scratch.resolve()
    if args.command is build:
        args.compiler = args.compiler.resolve()
    args.command(args)


if __name__ == "__main__":
    main()
