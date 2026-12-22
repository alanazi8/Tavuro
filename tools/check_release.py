"""tools\\check_release.py <version>: is the published release complete, and would installed copies accept it?

Compares GitHub's files with the ones in release\\, and reads update.json as the app does. Needs gh, signed in.
"""
import hashlib
import json
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from tavuro import updates

FILES = (updates.SETUP_NAME, "Tavuro-Portable.zip", "Tavuro-Mac.zip", "update.json")


def gh(*args):
    run = subprocess.run(["gh", *args], capture_output=True)
    if run.returncode:
        sys.exit(run.stderr.decode("utf-8", "replace").strip())
    return run.stdout


def main(version):
    repo = updates.RELEASES.removeprefix("https://github.com/").removesuffix("/releases")
    release = json.loads(gh("api", f"repos/{repo}/releases/tags/v{version}"))
    latest = json.loads(gh("api", f"repos/{repo}/releases/latest"))["tag_name"]
    there = {asset["name"]: asset for asset in release["assets"]}
    wrong = [f"{name} shouldn't be there" for name in there if name not in FILES]
    for name in FILES:
        local = ROOT / "release" / name
        if name not in there:
            wrong.append(f"{name} is missing")
        elif not local.exists() or there[name]["digest"] != "sha256:" + hashlib.sha256(local.read_bytes()).hexdigest():
            wrong.append(f"{name} isn't the file in release\\")
    if latest != f"v{version}":
        wrong.append(f"the latest release is {latest}: installed copies look only there")
    if "update.json" in there:
        info = updates.read_info(gh("api", there["update.json"]["url"], "-H", "Accept: application/octet-stream"))
        if info["version"] != version:
            wrong.append(f"update.json says {info['version']}")
        if there.get(updates.SETUP_NAME, {}).get("digest") != f"sha256:{info['sha256']}":
            wrong.append("update.json is about another installer")
    print("\n".join(wrong) or f"{version} is complete, and installed copies accept it")
    if json.loads(gh("api", f"repos/{repo}"))["private"]:
        print("The repo is private, so nobody's app can see it yet")
    elif not wrong:
        print("The app sees version", updates.fetch_info()["version"])
    return 1 if wrong else 0


if __name__ == "__main__":
    if len(sys.argv) != 2:
        sys.exit(__doc__)
    sys.exit(main(sys.argv[1]))
