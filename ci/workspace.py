"""Stage a disposable copy of the locked realtime workspace."""
import json
from pathlib import Path
import shutil
import subprocess


def export(compiler, manifest):
    return json.loads(subprocess.check_output([compiler, "config", "export", manifest, "--json"]))["value"]


def copy_workspace(compiler, checkout, destination):
    manifest = checkout / "hirsel.hcfg"
    members = {Path(member).parts[0] for member in export(compiler, manifest)["members"]}
    shutil.copyfile(manifest, destination / manifest.name)
    shutil.copyfile(checkout / "hirsel.lock", destination / "hirsel.lock")
    for member in sorted(members):
        shutil.copytree(checkout / member, destination / member,
                        ignore=shutil.ignore_patterns(".hirsel-core", "__pycache__"))
