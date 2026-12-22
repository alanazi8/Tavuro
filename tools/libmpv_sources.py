"""tools\\libmpv_sources.py <mpv-winbuild-cmake release tag> <libmpv-2.dll> <out folder>

Writes libmpv-sources.txt, the exact source of each part of that libmpv, and libmpv-licenses.txt, their license texts.

The GPL asks for the exact source of what ships. The builds use the newest commit of every library, and their release
page goes after a month or so, so update_libmpv.ps1 runs this right away. Needs gh, signed in.
"""
import base64
import json
import re
import subprocess
import sys
import urllib.parse
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta
from pathlib import Path

RECIPE = "shinchiro/mpv-winbuild-cmake"
# The recipe adds these to FFmpeg through variables.
LICENSE_FILE = re.compile(r"(licen[cs]e|copying|copyright|notice|patents)([-._].*)?$|ftl\.txt$", re.I)
# Released as an archive; the project's page has the same license.
ARCHIVES = {"libopenmpt": "https://raw.githubusercontent.com/OpenMPT/openmpt/master/LICENSE",
            "libiconv": "https://www.gnu.org/licenses/old-licenses/lgpl-2.1.txt",
            "lzo": "https://www.gnu.org/licenses/old-licenses/gpl-2.0.txt",
            "opus-dnn": "https://raw.githubusercontent.com/xiph/opus/main/COPYING"}
EXTRA = {"ffmpeg": ["x265", "uavs3d", "davs2"]}


def run(*command):
    done = subprocess.run(command, capture_output=True, text=True, encoding="utf-8", errors="replace")
    if done.returncode:
        raise OSError(done.stderr.strip()[:200])
    return done.stdout


def gh(path):
    return json.loads(run("gh", "api", path))


def fetch(url):
    return run("curl", "-sSfL", "-m", "40", url)


def when(text):
    return datetime.fromisoformat(text.replace("Z", "+00:00"))


def newest(repo, branch, until):
    """The newest commits of a branch at that time, and how to link one."""
    url = urllib.parse.urlsplit(re.sub(r"\.git$", "", repo))
    host, path, stamp = url.netloc, url.path.strip("/"), until.strftime("%Y-%m-%dT%H:%M:%SZ")
    if host == "github.com":
        found = gh(f"repos/{path}/commits?until={stamp}&per_page=20" + (f"&sha={branch}" if branch else ""))
        return [c["sha"] for c in found], f"https://github.com/{path}/tree/%s"
    if host.endswith("googlesource.com"):
        log = json.loads(fetch(f"{repo}/+log/{branch or 'HEAD'}?format=JSON&n=3000").split("\n", 1)[1])["log"]
        dated = [(datetime.strptime(" ".join(c["committer"]["time"].split()[:5]), "%a %b %d %H:%M:%S %Y"), c["commit"])
                 for c in log]
        return [c for t, c in dated if t <= until.replace(tzinfo=None)], f"{repo}/+/%s"
    if host == "codeberg.org":
        page = f"https://codeberg.org/api/v1/repos/{path}/commits?limit=50" + (f"&sha={branch}" if branch else "")
        return [c["sha"] for c in json.loads(fetch(page)) if when(c["commit"]["committer"]["date"]) <= until], \
            f"https://codeberg.org/{path}/src/commit/%s"
    project = f"https://{host}/api/v4/projects/{urllib.parse.quote(path, safe='')}/repository/commits"
    found = json.loads(fetch(f"{project}?until={stamp}&per_page=20" + (f"&ref_name={branch}" if branch else "")))
    return [c["id"] for c in found], f"https://{host}/{path}/-/tree/%s"


def license_texts(name, link):
    """[(file name, text)] from the top folder of that commit (FreeType keeps its own in docs/)."""
    if name in ARCHIVES:
        return [("license", fetch(ARCHIVES[name]))]
    host, path = re.match(r"https://([^/]+)/(.+)", link).groups()
    folders = ["", "docs"] if name == "freetype2" else [""]
    texts = []
    for folder in folders:
        if host == "github.com":
            repo, commit = path.split("/tree/")
            files = [f["path"] for f in gh(f"repos/{repo}/contents/{folder}?ref={commit}") if f["type"] == "file"]
            raw = f"https://raw.githubusercontent.com/{repo}/{commit}/%s"
        elif host.endswith("googlesource.com"):
            files = [f["name"] for f in json.loads(fetch(f"{link}/?format=JSON").split("\n", 1)[1])["entries"]]
            raw = f"{link}/%s?format=TEXT"
        elif host == "codeberg.org":
            repo, commit = path.split("/src/commit/")
            files = [f["path"] for f in json.loads(fetch(
                f"https://codeberg.org/api/v1/repos/{repo}/contents?ref={commit}"))]
            raw = f"https://codeberg.org/{repo}/raw/commit/{commit}/%s"
        else:
            repo, commit = path.split("/-/tree/")
            files = [f["path"] for f in json.loads(fetch(
                f"https://{host}/api/v4/projects/{urllib.parse.quote(repo, safe='')}/repository/tree"
                f"?ref={commit}&per_page=100")) if f["type"] == "blob"]
            raw = f"https://{host}/{repo}/-/raw/{commit}/%s"
        for file in files:
            if LICENSE_FILE.search(file.rsplit("/", 1)[-1]):
                text = fetch(raw % file)
                texts.append((file, base64.b64decode(text).decode("utf-8", "replace") if raw.endswith("TEXT") else text))
    return texts


def evidence(dll, run_id):
    """Commits the build itself names: version stamps in the DLL, and what git fetched according to the public log."""
    with open(dll, "rb") as f:
        found = {m.decode() for m in re.findall(rb"\d-g([0-9a-f]{7,40})", f.read())}
    try:
        jobs = gh(f"repos/{RECIPE}/actions/runs/{run_id}/jobs?per_page=50")["jobs"]
        job = next(j["id"] for j in jobs if j["name"].endswith("(x86_64)"))
        log = run("gh", "api", "--allow-escape-sequences", f"repos/{RECIPE}/actions/jobs/{job}/logs")
        found |= set(re.findall(r"[0-9a-f]{7,}\.\.([0-9a-f]{7,})", log))
    except (OSError, StopIteration, ValueError):
        print("The build log is gone: going by commit dates and the version stamps in the DLL")
    return found


def packages(recipe):
    """name: (repository or archive, branch), for everything mpv depends on."""
    files = {f["path"].split("/")[1][:-6] for f in gh(f"repos/{RECIPE}/git/trees/{recipe}?recursive=1")["tree"]
             if re.fullmatch(r"packages/[^/]+\.cmake", f["path"])}
    found, todo = {}, ["mpv"]
    while todo:
        with ThreadPoolExecutor(12) as pool:
            texts = dict(zip(todo, pool.map(lambda n: fetch(
                f"https://raw.githubusercontent.com/{RECIPE}/{recipe}/packages/{n}.cmake"), todo)))
        todo = []
        for name, text in texts.items():
            source = re.search(r"GIT_REPOSITORY\s+(\S+)", text) or re.search(r"\bURL\s+(\S+)", text)
            tag = re.search(r"GIT_TAG\s+(\S+)", text)
            found[name] = (source[1].strip('"') if source else "", tag[1].strip('"') if tag else "")
            needs = re.search(r"DEPENDS\s(.*?)\n\s+[A-Z_]{4,}\s", text, re.S)
            todo += [n for n in (needs[1].split() if needs else []) + EXTRA.get(name, []) if n in files]
        todo = [n for n in dict.fromkeys(todo) if n not in found]
    return found


def main():
    tag, dll, folder = sys.argv[1:4]
    release = gh(f"repos/{RECIPE}/releases/tags/{tag}")
    recipe = gh(f"repos/{RECIPE}/git/ref/tags/{tag}")["object"]["sha"]
    run_id = re.search(r"actions/runs/(\d+)", release["body"] or "")[1]
    started = when(gh(f"repos/{RECIPE}/actions/runs/{run_id}")["run_started_at"])
    named = evidence(dll, run_id)
    until = started + timedelta(minutes=2)
    # mpv and FFmpeg name their commit in the release's own files.
    exact = {n: re.search(rf"{n}-(?:dev-)?x86_64-(?:\d+-)?git-([0-9a-f]+)", " ".join(a["name"] for a in release["assets"]))
             for n in ("mpv", "ffmpeg")}

    def line(item):
        name, (source, branch) = item
        try:
            if not source:
                return f"{name}: part of the recipe itself"
            if exact.get(name):
                found = gh(f"repos/{'mpv-player/mpv' if name == 'mpv' else 'FFmpeg/FFmpeg'}/commits/{exact[name][1]}")
                return f"{name}: {found['html_url'].replace('/commit/', '/tree/')}"
            if re.search(r"\.(tar|zip|7z|tgz)", source):
                return f"{name}: {source}"
            commits, link = newest(source, branch, until)
            # A commit's date is when it was made, not when it was published: the newest may have come too late.
            used = next((c for c in commits[:20] if any(c.startswith(n) for n in named)), commits[0])
            return f"{name}: {link % used}"
        except (OSError, ValueError, KeyError, IndexError) as e:
            return f"{name}: {source} {branch} as of {until:%Y-%m-%d %H:%M} UTC  (not looked up: {type(e).__name__})"
    parts = packages(recipe)
    with ThreadPoolExecutor(12) as pool:
        lines = list(pool.map(line, sorted(parts.items(), key=lambda p: (p[0] not in ("mpv", "ffmpeg"), p[0].lower()))))
    text = "\n".join([
        f"Sources of libmpv-2.dll, from the {tag} build of https://github.com/{RECIPE}",
        "",
        "Each part is linked at the commit the build used. Download it from the page, or git clone the project and check "
        "that commit out.",
        f"The build scripts and patches: https://github.com/{RECIPE}/tree/{recipe}",
        f"The build started {started:%Y-%m-%d %H:%M} UTC and took the newest commit of each part at that moment.",
        "", *lines, ""])
    (Path(folder) / "libmpv-sources.txt").write_text(text, encoding="utf-8", newline="\n")

    def licenses(line):
        name, link = line.split(": ", 1)
        try:
            return name, link, license_texts(name, link)
        except (OSError, ValueError, KeyError, AttributeError):
            return name, link, []
    with ThreadPoolExecutor(12) as pool:
        found = list(pool.map(licenses, lines))
    seen, blocks = {}, []
    for name, link, texts in found:
        block = [f"{'=' * 100}\n{name}\n{link}\n{'=' * 100}"]
        for file, body in texts:
            key = " ".join(body.split())
            block.append(f"--- {file}: the same text as {seen[key]}" if key in seen else f"--- {file}\n\n{body.strip()}")
            seen.setdefault(key, f"{name}'s {file}")
        blocks.append("\n\n".join(block if texts else [*block, "The license is stated in the project's source files."]))
    (Path(folder) / "libmpv-licenses.txt").write_text(
        f"The licenses of the parts of libmpv-2.dll ({tag} build). libmpv-sources.txt links each part's source.\n\n"
        + "\n\n".join(blocks) + "\n", encoding="utf-8", newline="\n")
    print(f"{len(lines)} parts; source not found: {[x.split(':')[0] for x in lines if 'not looked up' in x]}; "
          f"no license file: {[n for n, _l, t in found if not t]}")


if __name__ == "__main__":
    main()
