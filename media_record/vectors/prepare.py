"""Compose and run the recorder vectors in a disposable copy of the workspace."""
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile

CHECKOUT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(CHECKOUT / "ci"))
from workspace import copy_workspace


def main():
    work = Path(sys.argv[1]).resolve()
    compiler = os.environ.get("HIRSEL", "hirsel")
    vectors = Path(__file__).resolve().parent
    out = work / "out"
    if out.is_dir():
        shutil.rmtree(out)
    out.mkdir(parents=True)

    with tempfile.TemporaryDirectory(prefix="recorder-workspace-") as directory:
        staged = Path(directory)
        copy_workspace(compiler, CHECKOUT, staged)
        recorder = staged / "media_record"
        manifest = recorder / "hirsel.hdata"
        shutil.copyfile(vectors / "dump.hirsel", recorder / "dump.hirsel")
        shutil.copyfile(vectors / "test.hdata", recorder / "vectors.hdata")
        manifest.write_bytes(subprocess.check_output([
            compiler, "config", "vector-package", manifest.name, "vectors.hdata", out,
        ], cwd=recorder))
        subprocess.run([compiler, "fetch", recorder.name, "--locked"], check=True, cwd=staged)
        subprocess.run([
            compiler, "test", recorder.name, "--all", "--frozen", "--grant", "Fs",
            "--exact", "hirsel.ai/media_record@1/vectors/dump", *sys.argv[2:],
        ], check=True, cwd=staged)


if __name__ == "__main__":
    main()
