"""Stage a disposable copy of the locked realtime workspace."""
import json
from pathlib import Path
import shutil
import subprocess


def export(compiler, manifest):
    data = json.loads(subprocess.check_output([compiler, "config", "export", manifest.name, "--json"],
                                              cwd=manifest.parent))
    if data.get("v") == 2:
        data = data["result"]
    return data["value"]


def copy_workspace(compiler, checkout, destination):
    manifest = checkout / "hirsel.hdata"
    members = {Path(member).parts[0] for member in export(compiler, manifest)["members"]}
    shutil.copyfile(manifest, destination / manifest.name)
    for lock in ("hirsel.lock", "hirsel.test.lock"):
        shutil.copyfile(checkout / lock, destination / lock)
    for member in sorted(members):
        shutil.copytree(checkout / member, destination / member,
                        ignore=shutil.ignore_patterns(".hirsel-core", "__pycache__"))
