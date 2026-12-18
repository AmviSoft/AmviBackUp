# -*- coding: utf-8 -*-
r"""AmviBackUp: automatic check of the INSTALLED program (file run_installed_checks.py).

Put it in one folder with amvibackup_installed_e2e.py and start it (double click run_installed_checks.bat):

    py run_installed_checks.py                 full check (about 6-8 minutes)
    py run_installed_checks.py --quick         without the slow "by schedule" test (about 4-5 minutes)
    py run_installed_checks.py --visible       if the offscreen mode does not start (windows flash on the screen)
    py run_installed_checks.py -k restore      only tests whose name/description contains the word
    py run_installed_checks.py --real-first-start   also starts the real program on the REAL data folder
    py run_installed_checks.py --source        checks amvibackup_1_0.py from this folder instead of the installed program
    py run_installed_checks.py --exe "D:\Some\AmviBackUp.exe"   a program in a non-standard folder

What it does:
  1. finds the installed program (registry, standard folders) and checks version, files, uninstaller, hash;
  2. shows the state of the real data folder (read only) so that the two runs can be told apart;
  3. runs "AmviBackUp.exe --smoke-test";
  4. starts the real program on an EMPTY temporary data folder (first start), then a second copy (single instance);
  5. runs "AmviBackUp.exe --self-test" with amvibackup_installed_e2e.py: the plans of both kinds, manual and
     automatic versions (by size, on change, by schedule), restore, verification, retention, languages, buttons...
The real data of the program are not changed (steps 3-5 use temporary folders); only --real-first-start touches them.
The report is saved to the folder test_reports.
"""
from __future__ import annotations

import argparse
import datetime
import hashlib
import os
import shutil
import subprocess
import sys
import tempfile
import time
from pathlib import Path

try:
    import winreg
except ImportError:  # not Windows
    winreg = None  # type: ignore[assignment]

HERE = Path(__file__).resolve().parent
E2E = HERE / "amvibackup_installed_e2e.py"
APP_NAME = "AmviBackUp"
LINES: list[str] = []
COUNTS = {"ok": 0, "warn": 0, "fail": 0}


def say(text: str = "") -> None:
    LINES.append(text)
    try:
        print(text, flush=True)
    except UnicodeEncodeError:
        print(text.encode("ascii", "replace").decode(), flush=True)


def ok(text: str) -> None:
    COUNTS["ok"] += 1
    say(f"  [ OK ] {text}")


def warn(text: str) -> None:
    COUNTS["warn"] += 1
    say(f"  [WARN] {text}")


def fail(text: str) -> None:
    COUNTS["fail"] += 1
    say(f"  [FAIL] {text}")


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for block in iter(lambda: stream.read(1 << 20), b""):
            digest.update(block)
    return digest.hexdigest()


def find_installation() -> dict[str, str]:
    found: dict[str, str] = {}
    if winreg is not None:
        base = r"SOFTWARE\Microsoft\Windows\CurrentVersion\Uninstall"
        for root, view in ((winreg.HKEY_CURRENT_USER, 0), (winreg.HKEY_LOCAL_MACHINE, winreg.KEY_WOW64_64KEY),
                           (winreg.HKEY_LOCAL_MACHINE, winreg.KEY_WOW64_32KEY)):
            try:
                with winreg.OpenKey(root, base, 0, winreg.KEY_READ | view) as key:
                    count = winreg.QueryInfoKey(key)[0]
                    for index in range(count):
                        name = winreg.EnumKey(key, index)
                        try:
                            with winreg.OpenKey(key, name) as sub:
                                values = {}
                                for field in ("DisplayName", "DisplayVersion", "InstallLocation",
                                              "UninstallString", "DisplayIcon", "Publisher"):
                                    try:
                                        values[field] = str(winreg.QueryValueEx(sub, field)[0])
                                    except OSError:
                                        values[field] = ""
                        except OSError:
                            continue
                        if values["DisplayName"].strip().lower().startswith(APP_NAME.lower()):
                            values["key"] = ("HKCU" if root == winreg.HKEY_CURRENT_USER else "HKLM") + "\\" + name
                            found = values
                            break
            except OSError:
                continue
            if found:
                break
    return found


def locate_exe(explicit: str, registry: dict[str, str]) -> Path | None:
    candidates: list[Path] = []
    if explicit:
        candidates.append(Path(explicit))
    if registry.get("InstallLocation"):
        candidates.append(Path(registry["InstallLocation"].strip('"')) / f"{APP_NAME}.exe")
    if registry.get("DisplayIcon"):
        candidates.append(Path(registry["DisplayIcon"].split(",")[0].strip('"')))
    local = os.environ.get("LOCALAPPDATA", "")
    for folder in (Path(local) / "Programs" / APP_NAME if local else None,
                   Path(os.environ.get("ProgramFiles", "C:\\Program Files")) / APP_NAME,
                   Path(os.environ.get("ProgramFiles(x86)", "C:\\Program Files (x86)")) / APP_NAME):
        if folder is not None:
            candidates.append(folder / f"{APP_NAME}.exe")
    for item in candidates:
        if item.is_file():
            return item
    return None


def file_version(path: Path) -> str:
    try:
        result = subprocess.run(
            ["powershell", "-NoProfile", "-Command",
             f"(Get-Item -LiteralPath '{path}').VersionInfo | ForEach-Object {{ $_.FileVersion + ' / ' + $_.ProductVersion }}"],
            capture_output=True, text=True, timeout=30)
        return result.stdout.strip()
    except Exception:
        return ""


def running_copies() -> list[str]:
    try:
        result = subprocess.run(["tasklist", "/FI", f"IMAGENAME eq {APP_NAME}.exe", "/FO", "CSV", "/NH"],
                                capture_output=True, text=True, timeout=20)
        return [line for line in result.stdout.splitlines() if APP_NAME.lower() in line.lower()]
    except Exception:
        return []


def kill_tree(process: subprocess.Popen) -> None:
    if process.poll() is None:
        try:
            subprocess.run(["taskkill", "/PID", str(process.pid), "/T", "/F"], capture_output=True, timeout=20)
        except Exception:
            process.kill()


def step_installation(args: argparse.Namespace) -> Path | None:
    say("1. Installed program")
    registry = find_installation()
    if registry:
        ok(f"registry entry {registry.get('key', '')}: {registry.get('DisplayName')} {registry.get('DisplayVersion')}"
           f" ({registry.get('Publisher')})")
        if registry.get("DisplayVersion", "") != args.expect:
            fail(f"installed version in the registry is {registry.get('DisplayVersion')!r}, expected {args.expect!r}")
    else:
        warn("no uninstall entry of the program was found in the registry")
    exe = locate_exe(args.exe, registry)
    if exe is None:
        fail("AmviBackUp.exe was not found; install the program or give --exe")
        return None
    ok(f"program: {exe}")
    say(f"         file/product version: {file_version(exe) or 'unknown'}")
    say(f"         SHA-256: {sha256(exe)}")
    folder = exe.parent
    unins = sorted(folder.glob("unins*.exe"))
    (ok if unins else fail)(f"uninstaller: {unins[0].name}" if unins else "no unins000.exe next to the program")
    names = {p.name.lower() for p in folder.rglob("*") if p.is_file()}
    for label, test in (("license", lambda n: n.startswith("license")),
                        ("third-party notices", lambda n: "third_party" in n),
                        ("author's text file", lambda n: n.startswith("00_please_read"))):
        (ok if any(test(n) for n in names) else warn)(f"{label} in the installed folder" if any(test(n) for n in names)
                                                      else f"{label} not found in the installed folder")
    size_mb = sum(p.stat().st_size for p in folder.rglob("*") if p.is_file()) / 1024 / 1024
    say(f"         installed size: {size_mb:.0f} MB, files: {len(names)}")
    copies = running_copies()
    if copies:
        warn("AmviBackUp is running now (tray). Close it (tray icon - Exit) for a clean check; the tests use their own "
             "temporary data, but a running copy can slow things down")
    return exe


def step_real_data() -> None:
    say("\n2. Real data folder (read only)")
    local = os.environ.get("LOCALAPPDATA", "")
    folder = Path(local) / APP_NAME if local else None
    if folder is None or not folder.is_dir():
        say(f"  RUN TYPE: NO DATA (first start state): {folder}")
        return
    databases = list(folder.glob("*.sqlite3"))
    size = sum(p.stat().st_size for p in folder.rglob("*") if p.is_file())
    say(f"  RUN TYPE: DATA PRESENT: {folder}")
    say(f"         database files: {[p.name for p in databases]}, total {size / 1024:.0f} KB")
    for marker in ("installer-language.txt", "support-first-run.txt"):
        if (folder / marker).exists():
            say(f"         marker file present: {marker}")
    backups = sorted(folder.glob("*pre-update*")) + sorted((folder / "backups").glob("*")) if (folder / "backups").exists() else sorted(folder.glob("*pre-update*"))
    if backups:
        say(f"         pre-update copies: {[p.name for p in backups][:5]}")


def step_smoke(exe: Path) -> None:
    say("\n3. Smoke test of the program")
    try:
        result = subprocess.run([str(exe), "--smoke-test"], capture_output=True, text=True, timeout=120)
    except Exception as exc:
        fail(f"--smoke-test did not run: {exc}")
        return
    (ok if result.returncode == 0 else fail)(f"AmviBackUp.exe --smoke-test exit code {result.returncode}")


def step_gui(exe: Path) -> None:
    say("\n4. Real start of the program on an empty data folder")
    temp = Path(tempfile.mkdtemp(prefix="amvi_first_start_"))
    env = {k: v for k, v in os.environ.items() if k != "QT_QPA_PLATFORM"}
    env["LOCALAPPDATA"] = str(temp)
    first = subprocess.Popen([str(exe)], env=env, cwd=str(exe.parent))
    second = None
    try:
        time.sleep(12)
        if first.poll() is not None:
            fail(f"the program closed itself during the first start (exit code {first.returncode})")
            return
        ok("the program started and keeps running (12 s)")
        data = temp / APP_NAME
        databases = list(data.glob("*.sqlite3"))
        (ok if databases else fail)(f"first start created the data folder and the database: {[p.name for p in databases]}"
                                    if databases else f"first start did not create a database in {data}")
        logs = list((data / "logs").glob("*.log")) if (data / "logs").is_dir() else []
        (ok if logs else warn)("log file created" if logs else "no log file after the first start")
        second = subprocess.Popen([str(exe)], env=env, cwd=str(exe.parent))
        try:
            code = second.wait(timeout=25)
            ok(f"a second copy hands over to the first one and exits by itself (exit code {code})")
        except subprocess.TimeoutExpired:
            fail("a second copy kept running: the single-instance protection did not stop it")
        (ok if first.poll() is None else fail)("the first copy still runs after the second launch")
    finally:
        if second is not None:
            kill_tree(second)
        kill_tree(first)
        time.sleep(1)
        shutil.rmtree(temp, ignore_errors=True)


def step_real_first_start(exe: Path) -> None:
    say("\n4b. Start on the REAL data folder")
    local = Path(os.environ.get("LOCALAPPDATA", ""))
    folder = local / APP_NAME
    existed = folder.is_dir()
    process = subprocess.Popen([str(exe)], cwd=str(exe.parent))
    try:
        time.sleep(15)
        (ok if process.poll() is None else fail)("the program runs on the real data folder")
        databases = list(folder.glob("*.sqlite3"))
        (ok if databases else fail)(f"data folder {'exists' if existed else 'was created'}: {[p.name for p in databases]}")
    finally:
        say("         closing the program (it was started for the check)")
        kill_tree(process)


def tail(report: Path, offset: int) -> int:
    if not report.exists():
        return offset
    with report.open("r", encoding="utf-8", errors="replace") as stream:
        stream.seek(offset)
        chunk = stream.read()
        offset = stream.tell()
    for line in chunk.splitlines():
        say("  " + line)
    return offset


def run_e2e(args: argparse.Namespace, exe: Path | None) -> Path | None:
    say("\n5. Scenarios inside the program (plans, copies, restore, automatic versions, ...)")
    if not E2E.is_file():
        fail(f"{E2E.name} was not found next to this script")
        return None
    temp = Path(tempfile.mkdtemp(prefix="amvi_e2e_"))
    report = temp / "e2e_report.txt"
    for attempt in (0, 1):
        visible = args.visible or attempt == 1
        env = dict(os.environ)
        env.update({
            "AMVIBACKUP_TEST_MODULE": str(E2E), "AMVI_E2E_REPORT": str(report), "AMVI_EXPECT_VERSION": args.expect,
            "AMVI_E2E_QUICK": "1" if args.quick else "", "AMVI_E2E_FILTER": args.keyword,
            "LOCALAPPDATA": str(temp / "localappdata"), "TEMP": str(temp), "TMP": str(temp),
        })
        (temp / "localappdata").mkdir(exist_ok=True)
        if visible:
            env.pop("QT_QPA_PLATFORM", None)
        else:
            env["QT_QPA_PLATFORM"] = "offscreen"
        if report.exists():
            report.unlink()
        command = [sys.executable, str(HERE / "amvibackup_1_0.py"), "--self-test"] if args.source \
            else [str(exe), "--self-test"]
        say(f"  mode: {'windows visible' if visible else 'offscreen'}; limit {args.timeout} min")
        process = subprocess.Popen(command, env=env, cwd=str(exe.parent if exe and not args.source else HERE),
                                   stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        deadline = time.monotonic() + args.timeout * 60
        offset = 0
        while process.poll() is None:
            offset = tail(report, offset)
            if time.monotonic() > deadline:
                kill_tree(process)
                fail(f"the scenarios did not finish in {args.timeout} minutes and were stopped")
                break
            time.sleep(1)
        offset = tail(report, offset)
        if process.returncode in (0, 1) or offset > 0:
            say(f"  exit code of the scenarios: {process.returncode}")
            if process.returncode == 0:
                ok("all scenarios passed")
            else:
                fail("some scenarios failed - see [FAIL]/[ERROR] lines above")
            break
        if attempt == 0 and not args.visible:
            warn("the scenarios did not start in offscreen mode, trying again with visible windows")
            continue
        fail(f"the scenarios did not start (exit code {process.returncode}). Try: py run_installed_checks.py --source")
    final = HERE / "test_reports" / f"e2e_{datetime.datetime.now():%Y%m%d_%H%M%S}.txt"
    final.parent.mkdir(exist_ok=True)
    if report.exists():
        shutil.copy2(report, final)
    shutil.rmtree(temp, ignore_errors=True)
    return final if final.exists() else None


def main() -> int:
    parser = argparse.ArgumentParser(description="Automatic check of the installed AmviBackUp")
    parser.add_argument("--exe", default="", help="path to AmviBackUp.exe if it is not found automatically")
    parser.add_argument("--expect", default="1.0", help="expected version (default 1.0)")
    parser.add_argument("--quick", action="store_true", help="skip the slow scheduled-backup scenario")
    parser.add_argument("--visible", action="store_true", help="do not use the offscreen mode")
    parser.add_argument("--source", action="store_true", help="check amvibackup_1_0.py from this folder, not the installed exe")
    parser.add_argument("--skip-gui", action="store_true", help="skip the real start on an empty temporary data folder")
    parser.add_argument("--real-first-start", action="store_true", help="also start the program on the real data folder")
    parser.add_argument("-k", dest="keyword", default="", help="run only scenarios containing this word")
    parser.add_argument("--timeout", type=int, default=25, help="limit for the scenarios, minutes")
    args = parser.parse_args()
    started = time.monotonic()
    say(f"AmviBackUp installed-program check, {datetime.datetime.now():%Y-%m-%d %H:%M:%S}, Windows: {sys.platform}")
    say(f"Python {sys.version.split()[0]}; expected version {args.expect}\n")
    exe: Path | None = None
    if args.source:
        say("1. Source mode: amvibackup_1_0.py from this folder is checked instead of the installed program")
        if not (HERE / "amvibackup_1_0.py").is_file():
            fail("amvibackup_1_0.py was not found next to this script")
    else:
        exe = step_installation(args)
        step_real_data()
        if exe is not None:
            step_smoke(exe)
            if not args.skip_gui:
                step_gui(exe)
            if args.real_first_start:
                step_real_first_start(exe)
    report_file = None
    if args.source or exe is not None:
        report_file = run_e2e(args, exe)
    say(f"\nRESULT of the whole check: {COUNTS['ok']} ok, {COUNTS['warn']} warnings, {COUNTS['fail']} failures, "
        f"{time.monotonic() - started:.0f} s")
    say("READY: no failures." if COUNTS["fail"] == 0 else "NOT READY: there are failures above.")
    folder = HERE / "test_reports"
    folder.mkdir(exist_ok=True)
    path = folder / f"installed_check_{datetime.datetime.now():%Y%m%d_%H%M%S}.txt"
    path.write_text("\n".join(LINES) + "\n", encoding="utf-8")
    print(f"\nReport saved: {path}")
    if report_file:
        print(f"Scenario report: {report_file}")
    return 0 if COUNTS["fail"] == 0 else 1


if __name__ == "__main__":
    sys.exit(main())
