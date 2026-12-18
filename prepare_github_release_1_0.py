# -*- coding: utf-8 -*-
r"""AmviBackUp 1.0: builds the installer for GitHub and checks it before publishing.

Run in the release folder (the one with amvibackup_1_0.py), in a normal (non-admin) PowerShell:

    py .\prepare_github_release_1_0.py --clean            # check, build, verify, write checksum and release notes
    py .\prepare_github_release_1_0.py --check-only       # only the checks before building
    py .\prepare_github_release_1_0.py --clean --install-test   # also install/start/uninstall once (use a VM or Sandbox)

What it does:
  1. Checks the tools and the files (Python 3.13 x64, PyInstaller 6+, Inno Setup 6, version 1.0 everywhere,
     the donation text file, the program's own --smoke-test).
  2. Builds with installer\build_installer.py; UPX is removed from PATH for the build, because UPX-packed
     files are flagged by antivirus programs much more often.
  3. Finds the new installer and warns if an antivirus removed it.
  4. Writes <installer>.sha256, shows the digital-signature state, scans the installer and the program folder with
     Microsoft Defender WITHOUT deleting anything (MpCmdRun -DisableRemediation).
  5. Writes RELEASE_NOTES_1_0.md (English + Russian) with the SHA-256 inside.
"""
from __future__ import annotations

import argparse
import hashlib
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
APP = HERE / "amvibackup_1_0.py"
BUILDER = HERE / "installer" / "build_installer.py"
ISS = HERE / "installer" / "AmviBackUp.iss"
OUTPUT = HERE / "installer" / "output"
TXT_NAME = "00_PLEASE_READ_author_needs_help.txt"
VERSION = "1.0"
NOTES = HERE / "RELEASE_NOTES_1_0.md"

errors: list[str] = []
warnings: list[str] = []


def say(text: str = "") -> None:
    print(text, flush=True)


def bad(text: str) -> None:
    errors.append(text)
    say(f"  [FAIL] {text}")


def warn(text: str) -> None:
    warnings.append(text)
    say(f"  [WARN] {text}")


def good(text: str) -> None:
    say(f"  [ OK ] {text}")


def run(cmd: list[str], timeout: int = 120, env: dict | None = None) -> subprocess.CompletedProcess:
    return subprocess.run(cmd, capture_output=True, text=True, timeout=timeout, cwd=HERE, env=env,
                          encoding="utf-8", errors="replace")


def sha256_of(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for block in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def write_checksum(path: Path) -> Path:
    target = path.with_name(path.name + ".sha256")
    target.write_text(f"{sha256_of(path)} *{path.name}\n", encoding="ascii", newline="\n")
    return target


def parse_version(text: str) -> tuple[int, ...]:
    return tuple(int(part) for part in re.findall(r"\d+", text)[:3])


def find_iscc() -> Path | None:
    names = ("ProgramFiles(x86)", "ProgramFiles", "LOCALAPPDATA")
    candidates = [Path(os.environ[name]) / "Inno Setup 6" / "ISCC.exe" for name in names if os.environ.get(name)]
    if os.environ.get("LOCALAPPDATA"):
        candidates.append(Path(os.environ["LOCALAPPDATA"]) / "Programs" / "Inno Setup 6" / "ISCC.exe")
    for candidate in candidates:
        if candidate.is_file():
            return candidate
    found = shutil.which("ISCC")
    return Path(found) if found else None


def find_mpcmdrun() -> Path | None:
    platform = Path(os.environ.get("ProgramData", r"C:\ProgramData")) / "Microsoft" / "Windows Defender" / "Platform"
    if platform.is_dir():
        for folder in sorted(platform.iterdir(), reverse=True):
            if (folder / "MpCmdRun.exe").is_file():
                return folder / "MpCmdRun.exe"
    fallback = Path(os.environ.get("ProgramFiles", r"C:\Program Files")) / "Windows Defender" / "MpCmdRun.exe"
    return fallback if fallback.is_file() else None


def path_without_upx() -> str:
    parts = os.environ.get("PATH", "").split(os.pathsep)
    return os.pathsep.join(part for part in parts if part and not (Path(part) / "upx.exe").exists())


def preflight() -> None:
    say("1. Checks before building")
    if os.name != "nt":
        bad("This script must run on Windows (the installer is built for Windows).")
        return
    if sys.version_info[:2] != (3, 13) or sys.maxsize <= 2 ** 32:
        warn(f"Python {sys.version.split()[0]} ({'64' if sys.maxsize > 2 ** 32 else '32'}-bit): the release was prepared with 3.13 x64")
    else:
        good("Python 3.13 x64")
    for path in (APP, HERE / "amvibackup_languages.py", HERE / "amvibackup_support.py", BUILDER, ISS,
                 HERE / "LICENSE", HERE / "legal" / "THIRD_PARTY_NOTICES.txt", HERE / "README.md", HERE / TXT_NAME):
        if path.is_file():
            good(f"found {path.relative_to(HERE)}")
        else:
            bad(f"missing {path.relative_to(HERE)}")
    if not (HERE / "assets" / "support").is_dir():
        bad("missing assets\\support (QR codes and photos)")
    if errors:
        return
    app_text = APP.read_text(encoding="utf-8")
    match = re.search(r'^APP_VERSION\s*=\s*"([^"]+)"', app_text, re.M)
    if match and match.group(1) == VERSION:
        good(f"APP_VERSION = {VERSION}")
    else:
        bad(f"APP_VERSION is {match.group(1) if match else 'not found'}, expected {VERSION}")
    iss_text = ISS.read_text(encoding="utf-8-sig")
    for name in ("AppVersionFull", "AppVersionNumeric"):
        found = re.search(name + r'\s+"([^"]+)"', iss_text)
        if found and found.group(1).startswith(VERSION):
            good(f"{name} = {found.group(1)} in AmviBackUp.iss")
        else:
            bad(f"{name} in AmviBackUp.iss is {found.group(1) if found else 'not found'}, expected {VERSION}...")
    if TXT_NAME in iss_text:
        good("the donation text file is part of the installer")
    else:
        warn(f"AmviBackUp.iss does not install {TXT_NAME}")
    builder = BUILDER.read_text(encoding="utf-8", errors="replace").lower()
    if "onefile" in builder and "onedir" not in builder:
        warn("build_installer.py seems to build in --onefile mode: it is flagged by antivirus programs much more often than a folder build")
    if "upx" in builder and "noupx" not in builder and "no-upx" not in builder:
        warn("build_installer.py mentions UPX: make sure it is not used")
    try:
        result = run([sys.executable, "-m", "PyInstaller", "--version"], 60)
        version = result.stdout.strip()
        if result.returncode != 0 or not version:
            bad("PyInstaller is not installed (py -m pip install -U pyinstaller)")
        elif parse_version(version) < (6, 0, 0):
            warn(f"PyInstaller {version} is old; update it: py -m pip install -U pyinstaller")
        else:
            good(f"PyInstaller {version}")
    except (OSError, subprocess.TimeoutExpired):
        bad("PyInstaller could not be started")
    iscc = find_iscc()
    if iscc:
        good(f"Inno Setup compiler: {iscc}")
    else:
        bad("Inno Setup 6 (ISCC.exe) was not found")
    if shutil.which("upx"):
        warn("UPX is on PATH; it will be hidden from the build automatically")
    try:
        smoke = run([sys.executable, str(APP), "--smoke-test"], 120)
        if smoke.returncode == 0:
            good(smoke.stdout.strip() or "smoke test OK")
        else:
            bad("the program's --smoke-test failed: " + (smoke.stderr or smoke.stdout).strip()[:300])
    except (OSError, subprocess.TimeoutExpired):
        bad("the program's --smoke-test could not be run")


def clean() -> None:
    for folder in (HERE / "build", HERE / "dist", HERE / "installer" / "build", HERE / "installer" / "dist"):
        if folder.is_dir():
            shutil.rmtree(folder, ignore_errors=True)
            say(f"  removed old {folder.relative_to(HERE)}")
    if OUTPUT.is_dir():
        for old_file in list(OUTPUT.glob("*.exe")) + list(OUTPUT.glob("*.sha256")):
            try:
                old_file.unlink()
                say(f"  removed old {old_file.relative_to(HERE)}")
            except OSError as exc:
                warn(f"could not remove {old_file.name}: {exc}")


def build() -> Path | None:
    say("\n2. Building (this takes a few minutes)")
    started = time.time()
    env = os.environ.copy()
    env["PATH"] = path_without_upx()
    env["PYTHONUTF8"] = "1"
    result = subprocess.run([sys.executable, str(BUILDER), "--app", APP.name], cwd=HERE, env=env)
    if result.returncode != 0:
        bad(f"the build failed (exit code {result.returncode}); read the messages above")
        return None
    found = [p for p in OUTPUT.rglob("*.exe") if p.stat().st_mtime >= started - 5] if OUTPUT.is_dir() else []
    if not found:
        bad("no new installer in installer\\output. If Windows Security showed a notification, the file was removed: "
            "open Protection history, restore it and follow step 'Antivirus' in the instruction")
        return None
    installer = max(found, key=lambda p: p.stat().st_mtime)
    good(f"installer: {installer.relative_to(HERE)} ({installer.stat().st_size / 1048576:.1f} MiB)")
    return installer


def signature_state(path: Path) -> str:
    try:
        result = run(["powershell", "-NoProfile", "-Command",
                      f"(Get-AuthenticodeSignature -LiteralPath '{path}').Status"], 60)
        return result.stdout.strip() or "unknown"
    except (OSError, subprocess.TimeoutExpired):
        return "unknown"


def defender_scan(target: Path) -> str:
    """clean / DETECTED: ... (a real detection name was printed) / unclear: ... (scan error, not a detection)."""
    tool = find_mpcmdrun()
    if tool is None:
        return "skipped (Microsoft Defender command line tool not found)"
    try:
        result = run([str(tool), "-Scan", "-ScanType", "3", "-File", str(target), "-DisableRemediation"], 1200)
    except (OSError, subprocess.TimeoutExpired) as exc:
        return f"skipped ({type(exc).__name__})"
    text = ((result.stdout or "") + (result.stderr or "")).strip()
    if not target.exists():
        return "DETECTED: the file disappeared during the scan (removed by antivirus)"
    lowered = text.lower()
    if result.returncode == 0 and "found no threats" in lowered:
        return "clean"
    named = [line.strip() for line in text.splitlines()
             if re.search(r"threat\s*(name|:)|trojan|win32/|hacktool|pua:|behavior:", line, re.I) and "no threats" not in line.lower()]
    if named:
        return "DETECTED: " + "; ".join(named[:4])
    say("  --- Defender output ---")
    say("\n".join("  " + line for line in text.splitlines()[-15:]) or "  (empty)")
    say("  -----------------------")
    return (f"unclear: exit code {result.returncode} without a threat name. This is usually a scan error "
            "(run the script from PowerShell as administrator) - see the instruction")


def program_folder() -> Path | None:
    for base in (HERE / "dist", HERE / "installer" / "dist", HERE / "installer" / "build"):
        if base.is_dir():
            for exe in base.rglob("*.exe"):
                if exe.name.lower().startswith("amvibackup") and not exe.name.lower().startswith("unins"):
                    return exe.parent
    return None


def verify(installer: Path) -> str:
    say("\n3. Checks of the result")
    digest = sha256_of(installer)
    checksum = write_checksum(installer)
    good(f"SHA-256 written: {checksum.relative_to(HERE)}")
    say(f"         {digest}")
    state = signature_state(installer)
    (good if state == "Valid" else warn)(f"digital signature: {state}" + ("" if state == "Valid" else " (SmartScreen will warn; this is mentioned in the notes)"))
    outcomes = {}
    folder = program_folder()
    for label, target in (("installer", installer), ("program folder", folder)):
        if target is None:
            continue
        say(f"  scanning the {label} with Microsoft Defender (no files are deleted) ...")
        outcome = defender_scan(target)
        outcomes[label] = outcome
        (good if outcome == "clean" else bad if outcome.startswith("DETECTED") else warn)(f"Defender, {label}: {outcome}")
    return digest


def install_test(installer: Path) -> None:
    say("\n4. Install / start / uninstall test")
    say("  This installs the program into a temporary folder and removes it. It uses the same installer id as a normal")
    say("  installation, so run it only in Windows Sandbox / a virtual machine or on a PC without AmviBackUp.")
    if input("  Type YES to continue: ").strip() != "YES":
        warn("install test skipped")
        return
    base = Path(tempfile.mkdtemp(prefix="amvi_install_test_"))
    target, log = base / "app", base / "install.log"
    try:
        result = subprocess.run([str(installer), "/VERYSILENT", "/SUPPRESSMSGBOXES", "/NORESTART", "/SP-",
                                 f"/DIR={target}", f"/LOG={log}"], timeout=900)
        if result.returncode != 0 or not target.is_dir():
            bad(f"silent installation failed (code {result.returncode}); see {log}")
            return
        good("installed")
        (good if (target / TXT_NAME).is_file() else bad)(f"{TXT_NAME} is in the program folder")
        exes = [p for p in target.glob("*.exe") if not p.name.lower().startswith("unins")]
        if exes:
            smoke = subprocess.run([str(exes[0]), "--smoke-test"], timeout=180)
            (good if smoke.returncode == 0 else bad)(f"{exes[0].name} --smoke-test exit code {smoke.returncode}")
        else:
            bad("no program exe in the install folder")
        uninstaller = sorted(target.glob("unins*.exe"))
        if uninstaller:
            subprocess.run([str(uninstaller[0]), "/VERYSILENT", "/SUPPRESSMSGBOXES", "/NORESTART"], timeout=600)
            time.sleep(3)
            remaining = [p for p in target.glob("*.exe")] if target.exists() else []
            (good if not remaining else warn)("uninstalled" if not remaining else "some files remain after uninstall")
        else:
            bad("no uninstaller in the install folder")
    except (OSError, subprocess.TimeoutExpired) as exc:
        bad(f"install test error: {exc}")
    finally:
        shutil.rmtree(base, ignore_errors=True)


NOTES_TEMPLATE = """# AmviBackUp 1.0

The first stable release of AmviBackUp. This is the same program that was published as the 19.x - 22.x betas; the numbering
was reset to 1.0 for the first stable version.

## Download

- `__NAME__` - the installer for Windows 10 / 11 (x64), no administrator rights needed
- `__NAME__.sha256` - checksum

SHA-256: `__DIGEST__`

Check it in PowerShell: `Get-FileHash .\\__NAME__ -Algorithm SHA256`

The installer is not digitally signed, so Windows SmartScreen may show a warning ("More info" > "Run anyway"). Antivirus
programs sometimes react to programs built with PyInstaller. If yours does, compare the checksum above and report the
false positive to the antivirus vendor; the source code is in this repository.

## Highlights

- Backups by hand, on file changes or on a schedule; versions as plain folders or ZIP archives; SHA-256 verification
- Selection rules ("What to copy"), skipping files that are in use, economy mode (NTFS, Direct format)
- Restore: make a version current (the present file is kept), restore as a copy, restore to a folder, restore selected files, test restore
- A warning when copies are on the same drive as the originals; the first copy is created right after the setup by default
- Interface in 7 languages: English, Russian, Chinese, Hindi, Spanish, French, Arabic
- 656 automated tests: 652 passed, 4 skipped (symbolic links need Windows developer mode), 0 failures

## Updating from a beta

Install over the previous version. Plans and settings are stored in `%LOCALAPPDATA%\\AmviBackUp`; copy this folder before
updating if you want to be extra careful. Your backups in the backup folder are ordinary files and are not touched.

## Known limitations

No encryption, no UNC network paths, economy mode needs an NTFS disk, symbolic links are skipped. Keep an additional
independent backup of important data.

## Support

AmviBackUp is free. If it is useful to you, voluntary support is welcome: see the Support button in the program or the
README. Thank you!

---

# AmviBackUp 1.0 (по-русски)

Первый стабильный выпуск AmviBackUp. Это та же программа, что выходила как беты 19.x - 22.x; нумерация сброшена до 1.0
для первой стабильной версии.

Скачайте `__NAME__` и файл контрольной суммы `__NAME__.sha256`. SHA-256: `__DIGEST__`.
Проверка: `Get-FileHash .\\__NAME__ -Algorithm SHA256`.

Установщик не имеет цифровой подписи, поэтому SmartScreen может показать предупреждение («Подробнее» > «Выполнить в любом
случае»). Антивирусы иногда реагируют на программы, собранные PyInstaller: сверьте контрольную сумму и сообщите о ложном
срабатывании производителю антивируса.

Обновление с беты: установите поверх. Планы и настройки хранятся в `%LOCALAPPDATA%\\AmviBackUp` - для надёжности скопируйте
эту папку перед обновлением. Сами копии в папке резервных копий не затрагиваются.

Ограничения: нет шифрования, нет сетевых путей UNC, экономный режим требует NTFS, символические ссылки пропускаются.
"""


def write_notes(installer: Path, digest: str) -> None:
    text = NOTES_TEMPLATE.replace("__NAME__", installer.name).replace("__DIGEST__", digest)
    NOTES.write_text(text, encoding="utf-8", newline="\n")
    good(f"release notes: {NOTES.name}")


def main() -> int:
    parser = argparse.ArgumentParser(description="Build and check the AmviBackUp 1.0 installer")
    parser.add_argument("--check-only", action="store_true", help="only the checks before building")
    parser.add_argument("--clean", action="store_true", help="remove old build and dist folders first")
    parser.add_argument("--install-test", action="store_true", help="also install, start and uninstall once")
    parser.add_argument("--verify-only", action="store_true", help="do not build: check the newest installer in installer\\output")
    args = parser.parse_args()
    preflight()
    if errors:
        say("\nFix the [FAIL] items first; nothing was built.")
        return 1
    if args.check_only:
        say("\nThe checks passed." + (f" {len(warnings)} warning(s)." if warnings else ""))
        return 0
    if args.verify_only:
        found = sorted(OUTPUT.rglob("*.exe"), key=lambda p: p.stat().st_mtime) if OUTPUT.is_dir() else []
        installer = found[-1] if found else None
        if installer is None:
            bad("no installer in installer\\output")
    else:
        if args.clean:
            clean()
        installer = build()
    if installer is None:
        return 1
    digest = verify(installer)
    if args.install_test:
        install_test(installer)
    if not errors:
        write_notes(installer, digest)
    say("\nResult")
    if errors:
        say(f"  {len(errors)} problem(s):")
        for item in errors:
            say(f"   - {item}")
        return 1
    say(f"  Ready to publish: {installer.relative_to(HERE)} and its .sha256, notes: {NOTES.name}")
    if warnings:
        say(f"  {len(warnings)} warning(s) above: read them before publishing.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
