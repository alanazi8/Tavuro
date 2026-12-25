"""tools\\mac_build.py: puts GitHub's Mac app in release\\Tavuro-Mac.zip.

Takes it only from a build (.github/workflows/mac.yml) that passed and was made from the same app files as the
last commit here. Needs gh, signed in.
"""
import hashlib
import io
import json
import plistlib
import subprocess
import sys
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(Path(__file__).resolve().parent))
from check_release import gh
from tavuro import APP_VERSION, REPOSITORY

NAME = "Tavuro-Mac.zip"
REPO = REPOSITORY.removeprefix("https://github.com/")
NOT_IN_IT = ("README.md", "README.ar.md", "docs", "tests", "installer/release-page.md", "installer/whats-new.md",
             "installer/mac-start-here.txt", "tools/mac_build.py", "tools/package.ps1", "tools/check_release.py")


def same_app(commit):
    """Whether the Mac app of that commit would be the same as one of HEAD. Changes to other files don't matter."""
    return subprocess.run(["git", "diff", "--quiet", commit, "HEAD", "--", ".", *(f":(exclude){path}" for path in NOT_IN_IT)],
                          capture_output=True, cwd=ROOT).returncode == 0


def find(runs, same_app=same_app):
    return next((run for run in runs if run["event"] in ("push", "workflow_dispatch") and run["conclusion"] == "success"
                 and same_app(run["head_sha"])), None)


def problem(data, digest, version):
    if f"sha256:{hashlib.sha256(data).hexdigest()}" != digest:
        return "The download is damaged"
    with zipfile.ZipFile(io.BytesIO(data)) as z:
        if "Tavuro/START HERE.txt" not in z.namelist():
            return "START HERE.txt is missing"
        info = plistlib.loads(z.read("Tavuro/Tavuro.app/Contents/Info.plist"))
    if info["CFBundleShortVersionString"] != version:
        return f"The Mac app is {info['CFBundleShortVersionString']}, not {version}"
    if int(info["LSMinimumSystemVersion"].split(".")[0]) > 15:
        return f"The Mac app needs macOS {info['LSMinimumSystemVersion']}, and the download page says 15"
    return ""


def fetch():
    api = lambda path: gh("api", f"repos/{REPO}/actions/{path}")
    run = find(json.loads(api("workflows/mac.yml/runs?per_page=50"))["workflow_runs"])
    if run is None:
        sys.exit("GitHub has no finished Mac build of this version: push them to dev/beta, and wait until it passes")
    artifact = next((a for a in json.loads(api(f"runs/{run['id']}/artifacts"))["artifacts"]
                     if a["name"] == NAME and not a["expired"]), None)
    if artifact is None:
        sys.exit(f"The Mac app of build {run['id']} is gone: start that build again")
    data = api(f"artifacts/{artifact['id']}/zip")
    if wrong := problem(data, artifact["digest"], APP_VERSION):
        sys.exit(wrong)
    return data, run["id"]


if __name__ == "__main__":
    data, run_id = fetch()
    (ROOT / "release").mkdir(exist_ok=True)
    (ROOT / "release" / NAME).write_bytes(data)
    print(f"{NAME}: {len(data) / 1e6:.1f} MB, from GitHub's build {run_id}")
