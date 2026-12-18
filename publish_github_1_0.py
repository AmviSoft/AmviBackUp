# -*- coding: utf-8 -*-
r"""AmviBackUp 1.0: publishes everything to GitHub automatically (publish_github_1_0.py).

    py .\publish_github_1_0.py            shows exactly what will be published, asks you to confirm, then does it
    py .\publish_github_1_0.py --dry-run  only prepares and shows the plan, publishes nothing

What it does (repository https://github.com/AmviSoft/AmviBackUp):
  1. checks Git and GitHub CLI (gh), signs you in to GitHub once through the browser if needed;
  2. builds release_package (make_release_package_1_0.py): installer, archive, README, release text;
  3. clones the repository, replaces its files with the current project files (old files disappear from the new
     version of the repository, the history stays), commits and pushes;
  4. creates the release v1.0 with the installer, its .sha256 and the archive (or updates it if it exists),
     marks the older releases as pre-releases;
  5. downloads the files back from GitHub and compares their SHA-256 with the originals.
Nothing is deleted on your computer except its own working folder publish_work.
"""
from __future__ import annotations

import argparse
import fnmatch
import hashlib
import json
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
REPO = "AmviSoft/AmviBackUp"
TAG = "v1.0"
WORK = HERE / "publish_work"
PACKAGE = HERE / "release_package"

SKIP_DIRS = {".git", ".github", "__pycache__", "build", "dist", "release_package", "test_reports", "publish_work",
             "workspace", ".venv", "venv", "node_modules", ".idea", ".vscode"}
SKIP_PATHS = {"installer/output", "installer/build", "installer/dist", "installer/generated"}
SKIP_FILES = ["*.pyc", "*.bak", "*.bak-*", "*.bak_*", "*.toc", "*.pyz", "*.pkg", "*.sqlite3", "*.log", "*.exe", "*.sha256", "*.zip", "*.msi",
              "patch_*.py", "amvibackup_2[0-9]_*", "amvibackup_2[0-9].py", "*_report.txt", "checks_report.txt",
              "RELEASE_NOTES_*.md", "README.md", "README.ru.md", ".gitignore", "Thumbs.db", ".DS_Store"]
MAX_FILE_MB = 50


def say(text: str = "") -> None:
    print(text, flush=True)


def stop(text: str) -> None:
    say(f"\n[STOP] {text}")
    sys.exit(1)


def run(command: list[str], cwd: Path | None = None, check: bool = True, timeout: int = 600) -> subprocess.CompletedProcess:
    result = subprocess.run(command, cwd=str(cwd) if cwd else None, capture_output=True, text=True,
                            encoding="utf-8", errors="replace", timeout=timeout)
    if check and result.returncode != 0:
        stop(f"command failed: {' '.join(command[:4])} ...\n{(result.stdout + result.stderr).strip()[-1500:]}")
    return result


def force_rmtree(path: Path) -> None:
    """Deletes a folder even if it holds read-only files (Git objects are read-only on Windows)."""
    import stat

    def unlock(function, target, _error):
        try:
            os.chmod(target, stat.S_IWRITE)
            function(target)
        except OSError:
            pass

    if not path.exists():
        return
    if sys.version_info >= (3, 12):
        shutil.rmtree(path, onexc=unlock)
    else:
        shutil.rmtree(path, onerror=unlock)
    if path.exists() and os.name == "nt":
        subprocess.run(["cmd", "/c", "rmdir", "/s", "/q", str(path)], capture_output=True)


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for block in iter(lambda: stream.read(1 << 20), b""):
            digest.update(block)
    return digest.hexdigest()


def step_tools() -> None:
    say("1. Tools")
    if shutil.which("git") is None:
        stop("Git is not installed. Open PowerShell and run:  winget install --id Git.Git -e\n"
             "Then close PowerShell, open it again and run this script again.")
    if shutil.which("gh") is None:
        stop("GitHub CLI (gh) is not installed. Open PowerShell and run:  winget install --id GitHub.cli -e\n"
             "Then close PowerShell, open it again and run this script again.")
    say("  [ OK ] git and gh are installed")
    if run(["gh", "auth", "status"], check=False).returncode != 0:
        say("  You are not signed in to GitHub yet. A browser window will open: sign in as the owner of the repository "
            "and enter the one-time code shown below.\n")
        code = subprocess.run(["gh", "auth", "login", "--hostname", "github.com", "--git-protocol", "https", "--web"]).returncode
        if code != 0:
            stop("sign-in to GitHub did not finish")
    run(["gh", "auth", "setup-git"], check=False)
    say("  [ OK ] signed in to GitHub")


def step_repo() -> tuple[str, str, str, str]:
    say("\n2. Repository " + REPO)
    result = run(["gh", "repo", "view", REPO, "--json", "viewerPermission,defaultBranchRef,url"], check=False)
    if result.returncode != 0:
        stop(f"cannot open {REPO}: {result.stderr.strip()[-400:]}\nCheck that you are signed in as the owner (gh auth status).")
    data = json.loads(result.stdout)
    if data.get("viewerPermission") not in ("ADMIN", "MAINTAIN", "WRITE"):
        stop(f"your GitHub account has no write access to {REPO} (permission: {data.get('viewerPermission')})")
    branch = (data.get("defaultBranchRef") or {}).get("name") or "main"
    user = json.loads(run(["gh", "api", "user"]).stdout)
    login, uid = user["login"], user["id"]
    email = f"{uid}+{login}@users.noreply.github.com"
    say(f"  [ OK ] write access as {login}; main branch: {branch}")
    return branch, login, email, data["url"]


def step_package() -> None:
    say("\n3. Release package")
    script = HERE / "make_release_package_1_0.py"
    if not script.is_file():
        stop("make_release_package_1_0.py was not found next to this script")
    result = subprocess.run([sys.executable, str(script), "--repo", REPO], cwd=str(HERE))
    if result.returncode != 0:
        stop("the release package was not built (see the message above)")
    for name in ("README.md", "README.ru.md", "RELEASE_TEXT_1_0.md", ".gitignore"):
        if not (PACKAGE / name).is_file():
            stop(f"release_package\\{name} is missing")


def project_files() -> list[Path]:
    result: list[Path] = []
    for path in sorted(HERE.rglob("*")):
        if not path.is_file():
            continue
        relative = path.relative_to(HERE)
        parts = relative.parts
        posix = relative.as_posix()
        if any(part in SKIP_DIRS for part in parts[:-1]) or any(posix.startswith(item + "/") for item in SKIP_PATHS):
            continue
        if any(fnmatch.fnmatch(path.name, pattern) for pattern in SKIP_FILES):
            continue
        if path.stat().st_size > MAX_FILE_MB * 1024 * 1024:
            say(f"  [WARN] skipped (larger than {MAX_FILE_MB} MB): {posix}")
            continue
        result.append(relative)
    return result


def step_stage(branch: str, login: str, email: str) -> tuple[Path, list[str]]:
    say("\n4. Preparing the repository files")
    force_rmtree(WORK)
    WORK.mkdir(exist_ok=True)
    clone = WORK / "repo"
    run(["gh", "repo", "clone", REPO, str(clone)], timeout=900)
    git = ["git", "-c", "core.autocrlf=false", "-c", "core.safecrlf=false"]
    head = run(git + ["rev-parse", "--verify", "HEAD"], cwd=clone, check=False)
    if head.returncode != 0:
        run(git + ["checkout", "-b", branch], cwd=clone, check=False)
    for item in clone.iterdir():
        if item.name in (".git", ".github"):
            continue
        force_rmtree(item) if item.is_dir() else item.unlink()
    files = project_files()
    for relative in files:
        target = clone / relative
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(HERE / relative, target)
    for name in ("README.md", "README.ru.md", ".gitignore"):
        shutil.copy2(PACKAGE / name, clone / name)
    (WORK / "files_to_publish.txt").write_text("\n".join(p.as_posix() for p in files), encoding="utf-8")
    run(git + ["add", "-A"], cwd=clone)
    status = run(git + ["status", "--porcelain"], cwd=clone).stdout.splitlines()
    added = [l[3:] for l in status if l.startswith("A")]
    modified = [l[3:] for l in status if l.startswith("M")]
    deleted = [l[3:] for l in status if l.startswith("D")]
    say(f"  Files of the project to publish: {len(files)} (list: publish_work\\files_to_publish.txt)")
    say(f"  Changes in the repository: {len(added)} added, {len(modified)} changed, {len(deleted)} removed")
    for title, items in (("Removed from the repository (old files):", deleted), ("Added:", added)):
        if items:
            say("  " + title)
            for name in items[:40]:
                say(f"    {name}")
            if len(items) > 40:
                say(f"    ... and {len(items) - 40} more")
    return clone, status


def find_files() -> list[Path]:
    names = [p for p in PACKAGE.iterdir() if p.suffix in (".exe", ".sha256", ".zip")]
    exe = [p for p in names if p.suffix == ".exe"]
    if len(exe) != 1:
        stop("release_package must contain exactly one installer .exe")
    return sorted(names, key=lambda p: (p.suffix != ".exe", p.suffix != ".sha256", p.name))


def step_publish(clone: Path, branch: str, login: str, email: str, status: list[str], assets: list[Path]) -> None:
    git = ["git", "-c", "core.autocrlf=false", "-c", "core.safecrlf=false"]
    say("\n5. Publishing")
    if status:
        run(git + ["-c", f"user.name=Maxim Dubkov", "-c", f"user.email={email}", "commit", "-m",
                   "AmviBackUp 1.0: stable release, new README, installer and release scripts"], cwd=clone)
        run(git + ["push", "origin", f"HEAD:{branch}"], cwd=clone, timeout=900)
        say("  [ OK ] files pushed to the repository")
    else:
        say("  the repository already has these files, nothing to push")
    notes = PACKAGE / "RELEASE_TEXT_1_0.md"
    exists = run(["gh", "release", "view", TAG, "-R", REPO], check=False).returncode == 0
    if exists:
        run(["gh", "release", "upload", TAG, *map(str, assets), "--clobber", "-R", REPO], timeout=1800)
        run(["gh", "release", "edit", TAG, "--title", "AmviBackUp 1.0", "--notes-file", str(notes), "--latest",
             "--prerelease=false", "-R", REPO])
        say(f"  [ OK ] release {TAG} existed: files replaced, text updated")
    else:
        run(["gh", "release", "create", TAG, *map(str, assets), "--title", "AmviBackUp 1.0", "--notes-file", str(notes),
             "--latest", "--target", branch, "-R", REPO], timeout=1800)
        say(f"  [ OK ] release {TAG} created")
    listing = run(["gh", "release", "list", "-R", REPO, "--json", "tagName,isPrerelease", "--limit", "50"], check=False)
    if listing.returncode == 0:
        for item in json.loads(listing.stdout or "[]"):
            if item["tagName"] != TAG and not item["isPrerelease"]:
                run(["gh", "release", "edit", item["tagName"], "--prerelease", "--latest=false", "-R", REPO], check=False)
                say(f"  older release {item['tagName']} marked as pre-release")


def step_verify(assets: list[Path]) -> None:
    say("\n6. Checking what is on GitHub")
    info = json.loads(run(["gh", "release", "view", TAG, "-R", REPO, "--json", "url,isPrerelease,isDraft,assets"]).stdout)
    names = {a["name"] for a in info["assets"]}
    for path in assets:
        say(f"  [{' OK ' if path.name in names else 'FAIL'}] on the release page: {path.name}")
    (say("  [FAIL] the release is a draft") if info["isDraft"] else say("  [ OK ] the release is published"))
    temp = Path(tempfile.mkdtemp(prefix="amvi_dl_"))
    try:
        run(["gh", "release", "download", TAG, "-R", REPO, "-D", str(temp), "--clobber"], timeout=1800)
        good = True
        for path in assets:
            downloaded = temp / path.name
            same = downloaded.is_file() and sha256(downloaded) == sha256(path)
            good &= same
            say(f"  [{' OK ' if same else 'FAIL'}] downloaded back and compared (SHA-256): {path.name}")
    finally:
        shutil.rmtree(temp, ignore_errors=True)
    say(f"\nRelease page:    {info['url']}")
    say(f"Repository page: https://github.com/{REPO}")
    say("DONE: everything is published and verified." if good else "ATTENTION: a downloaded file differs from the original.")


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--dry-run", action="store_true", help="prepare and show the plan, publish nothing")
    parser.add_argument("--yes", action="store_true", help="do not ask for confirmation")
    args = parser.parse_args()
    step_tools()
    branch, login, email, _ = step_repo()
    step_package()
    clone, status = step_stage(branch, login, email)
    assets = find_files()
    say("\nRelease files: " + ", ".join(p.name for p in assets))
    say(f"Release {TAG} will become the latest; other releases will be marked as pre-releases.")
    if args.dry_run:
        say("\nDry run: nothing was published.")
        return 0
    if not args.yes:
        answer = input("\nType PUBLISH and press Enter to publish (anything else cancels): ").strip()
        if answer != "PUBLISH":
            say("Cancelled. Nothing was published.")
            return 0
    step_publish(clone, branch, login, email, status, assets)
    step_verify(assets)
    force_rmtree(WORK)
    return 0


if __name__ == "__main__":
    sys.exit(main())
