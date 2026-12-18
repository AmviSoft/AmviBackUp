# -*- coding: utf-8 -*-
r"""AmviBackUp 1.0: everything for the GitHub page and the release in one run (make_release_package_1_0.py).

    py .\make_release_package_1_0.py                       -> folder release_package\
    py .\make_release_package_1_0.py --repo USER/REPO      -> the same, with absolute links to your repository
    py .\make_release_package_1_0.py --apply-readme        -> also replaces README.md in this folder (old one: README.md.bak-github)

It takes the finished installer (installer\output), checks its SHA-256 and builds in release_package\ :
  AmviBackUp-Setup-1.0.exe, AmviBackUp-Setup-1.0.exe.sha256   - the main files of the release
  AmviBackUp-1.0-Windows.zip                                  - a flat archive: installer, README, hash check, help text, legal\
  README.md, README.ru.md                                     - the front page of the repository (help for the author is on top)
  RELEASE_TEXT_1_0.md                                         - text for the release description
  .gitignore                                                  - so that builds and test reports do not get into the repository
The folder release_package is rebuilt from scratch on every run: old files are replaced, nothing has to be deleted by hand.
Addresses and contacts are read from amvibackup_support.py, so they can not differ from the program.
"""
from __future__ import annotations

import argparse
import ast
import hashlib
import re
import shutil
import sys
import tempfile
import zipfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
OUT = HERE / "release_package"
LINES: list[str] = []


def say(text: str = "") -> None:
    print(text)


def die(text: str) -> None:
    print(f"\n[STOP] {text}")
    sys.exit(1)


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for block in iter(lambda: stream.read(1 << 20), b""):
            digest.update(block)
    return digest.hexdigest()


def read_support() -> dict:
    path = HERE / "amvibackup_support.py"
    if not path.is_file():
        die("amvibackup_support.py was not found next to this script")
    values: dict = {}
    for node in ast.parse(path.read_text(encoding="utf-8")).body:
        if isinstance(node, ast.Assign) and len(node.targets) == 1 and isinstance(node.targets[0], ast.Name):
            if node.targets[0].id in ("SUPPORT_EMAIL", "SUPPORT_TELEGRAM", "SUPPORT_TELEGRAM_URL", "SUPPORT_ASSETS"):
                values[node.targets[0].id] = ast.literal_eval(node.value)
    for key in ("SUPPORT_EMAIL", "SUPPORT_TELEGRAM", "SUPPORT_TELEGRAM_URL", "SUPPORT_ASSETS"):
        if not values.get(key):
            die(f"{key} was not found in amvibackup_support.py")
    return values


def read_version() -> str:
    text = (HERE / "amvibackup_1_0.py").read_text(encoding="utf-8", errors="replace") if (HERE / "amvibackup_1_0.py").is_file() else ""
    match = re.search(r'^APP_VERSION\s*=\s*"([^"]+)"', text, re.M)
    return match.group(1) if match else "1.0"


ASSET_PREFIX = {"usdt": "USDT", "btc": "BTC", "trx": "TRX", "eth": "ETH"}


def address_table(assets: list[dict], ru: bool) -> str:
    head = "| Актив | Сеть | Адрес |\n|---|---|---|" if ru else "| Asset | Network | Address |\n|---|---|---|"
    rows = [f"| {item['asset']} | {item['network']} | `{item['address']}` |" for item in assets]
    return head + "\n" + "\n".join(rows)


def tron_rule(assets: list[dict], ru: bool) -> str:
    if not any("trc-20" in item["network"].lower() for item in assets):
        return ""
    if ru:
        return ("USDT отправляйте **только по сети TRON (TRC-20)**, не ERC-20 и не BEP-20. "
                "Один адрес TRON принимает и TRX, и USDT.\n")
    return ("Send USDT **only through the TRON network (TRC-20)**, not ERC-20 or BEP-20. "
            "One TRON address receives both TRX and USDT.\n")


def build_readme(lang: str, ctx: dict) -> str:
    ru = lang == "ru"
    releases = ctx["releases"]
    latest = ctx["latest"]
    table = address_table(ctx["assets"], ru)
    rule = tron_rule(ctx["assets"], ru)
    if ru:
        text = RU_README
    else:
        text = EN_README
    values = {
        "VERSION": ctx["version"], "RELEASES": releases, "LATEST": latest, "TABLE": table, "TRON_RULE": rule,
        "EMAIL": ctx["email"], "TELEGRAM": ctx["telegram"], "TELEGRAM_URL": ctx["telegram_url"],
        "INSTALLER": ctx["installer_name"], "ZIP": ctx["zip_name"],
    }
    for key, value in values.items():
        text = text.replace(f"@@{key}@@", value)
    return text


EN_README = """# AmviBackUp

Local backups. File versions. Flexible restore. [Русская версия](README.ru.md)

AmviBackUp is a free Windows desktop application for backing up files and folders with version history. Create versions manually, when files change or on a schedule. Save copies as regular folders or ZIP archives, verify saved versions using SHA-256, and restore whole versions or selected files.

## Download

**[Download AmviBackUp @@VERSION@@ for Windows](@@LATEST@@)** - open the page and take **@@INSTALLER@@** from the *Assets* list.

- Simplest: download **@@INSTALLER@@**, double-click it and follow the wizard.
- Prefer an archive? **@@ZIP@@** has the installer in its root, plus a hash check and short instructions.
- Do **not** download "Source code (zip / tar.gz)" if you only want to use the program.
- Windows 10 / 11, x64. Installation for the current user; no administrator rights. Python is not needed.
- Interface: English, Russian, Chinese, Hindi, Spanish, French, Arabic.

## The author needs your help

AmviBackUp is free and open source (MIT) and works exactly the same without any donation. I am Maxim Dubkov (AmviMax), the author, and I am in a difficult financial situation right now. Caring for my ill dog is a personal expense, and voluntary support helps with his treatment and day-to-day needs. If the program is useful to you, please consider helping with any amount. Donations are optional and do not unlock features. This is personal support for the author, not a charity or a paid service.

<details>
<summary><b>How to help: addresses, rules, contacts</b></summary>

@@TABLE@@

@@TRON_RULE@@Send only the listed asset through the listed network, compare the beginning and the end of the address in your wallet, and remember that transfers are irreversible - a small test transfer is a good idea. The same addresses are in the program (Support window) and in the file `00_PLEASE_READ_author_needs_help.txt`.

Contacts: [@@EMAIL@@](mailto:@@EMAIL@@) - Telegram [@@@TELEGRAM@@](@@TELEGRAM_URL@@).

Even if you cannot donate, a star on this repository and a word to friends who lose files help a lot.
</details>

## Quick start

1. Run **@@INSTALLER@@**. Windows SmartScreen may warn that the installer is not signed: click *More info*, then *Run anyway* (see the security notice below).
2. Start AmviBackUp and press *Create plan*: choose a file or a folder, a storage folder, and how often to copy.
3. To get an old version back, open the plan, pick a version and press *Restore*. The current file is kept in a separate copy before it is replaced.

**Updating from an earlier beta (19.x - 22.x):** just run the new installer over it. Plans, settings and history are kept; a copy of the database is saved before the update. Your backup copies in storage folders are never touched. Version numbers restarted from 1.0 with this release, so older betas look "newer" by number - the installer knows about it.

## Features

- Manual, change-triggered (with a size threshold) and scheduled backups
- File and folder version history
- Latest-N retention or calendar-based retention with a protected set of recent versions
- Pinned versions protected from automatic cleanup
- Regular-folder and ZIP storage modes; economy mode with hard links
- SHA-256 verification of saved versions
- Whole-version and selected-file restore
- Restore to another folder or replace an original file while keeping its current content in a separate copy
- Test restore and plan health information
- Notification-area operation and optional startup with Windows

## Known limitations

Symbolic links and junctions inside source folders are skipped. UNC network paths are not supported. Some Hindi installer system messages may appear in English. Keep an additional independent backup of important data.

## Security notice

The installer is not digitally signed, so Windows SmartScreen may show a warning. Download only from this repository's Releases page and compare the SHA-256 of the file with the value in the release description (or run `Check-Hash.bat` from the archive). A matching checksum confirms integrity relative to that release; it is not an independent security certification.

## Feedback

Use the Issues tab. Include the application version, the Windows version and the steps to reproduce. Review logs before posting them: they may contain personal file paths. Developer contacts are also in the Support window of the program.

## For developers

Run from source (Python 3.13):

    py -m pip install -r requirements.txt
    py amvibackup_1_0.py

Tests and the check of an installed program:

    py amvibackup_1_0.py --self-test
    py run_installed_checks.py

Build the Windows installer (PyInstaller and Inno Setup 6.3+):

    py prepare_github_release_1_0.py --clean

## License

Copyright (c) 2026 Maxim Dubkov (AmviSoft). Source code: MIT License, see [LICENSE](LICENSE). Separate terms apply to bundled project assets, see [ASSETS_LICENSE.md](ASSETS_LICENSE.md). Third-party notices: [legal/THIRD_PARTY_NOTICES.txt](legal/THIRD_PARTY_NOTICES.txt).
"""

RU_README = """# AmviBackUp

Локальные резервные копии. Версии файлов. Гибкое восстановление. [English version](README.md)

AmviBackUp - бесплатная программа для Windows: резервные копии файлов и папок с историей версий. Копии создаются вручную, при изменении файлов или по расписанию, хранятся в обычных папках или ZIP-архивах, проверяются по SHA-256. Можно восстановить версию целиком или только выбранные файлы.

## Скачать

**[Скачать AmviBackUp @@VERSION@@ для Windows](@@LATEST@@)** - откройте страницу и возьмите **@@INSTALLER@@** из списка *Assets*.

- Проще всего: скачайте **@@INSTALLER@@**, запустите двойным щелчком и следуйте мастеру.
- Нужен архив? В **@@ZIP@@** установщик лежит в корне, рядом проверка хэша и короткая инструкция.
- **Не** скачивайте "Source code (zip / tar.gz)", если вам нужна только программа.
- Windows 10 / 11, x64. Установка для текущего пользователя, права администратора не нужны. Python не требуется.
- Интерфейс: английский, русский, китайский, хинди, испанский, французский, арабский.

## Автору нужна помощь

AmviBackUp бесплатна, исходный код открыт (MIT), и программа работает одинаково без любых пожертвований. Меня зовут Максим Дубков (AmviMax), я автор программы, и сейчас я в трудной финансовой ситуации. Уход за больной собакой - мои личные расходы, добровольная поддержка помогает с её лечением и повседневными нуждами. Если программа вам полезна, помогите, пожалуйста, любой суммой. Пожертвования добровольны и не открывают никаких функций. Это личная поддержка автора, а не благотворительность и не платная услуга.

<details>
<summary><b>Как помочь: адреса, правила, контакты</b></summary>

@@TABLE@@

@@TRON_RULE@@Отправляйте только указанный актив и только по указанной сети, сравните начало и конец адреса в своём кошельке; переводы необратимы, поэтому полезен небольшой тестовый перевод. Те же адреса есть в программе (окно «Поддержка») и в файле `00_PLEASE_READ_author_needs_help.txt`.

Контакты: [@@EMAIL@@](mailto:@@EMAIL@@) - Telegram [@@@TELEGRAM@@](@@TELEGRAM_URL@@).

Если не можете помочь деньгами - звезда этому репозиторию и рассказ друзьям, которые теряют файлы, тоже очень помогают.
</details>

## Быстрый старт

1. Запустите **@@INSTALLER@@**. Windows SmartScreen может предупредить, что установщик не подписан: нажмите *Подробнее*, затем *Выполнить в любом случае* (см. раздел о безопасности ниже).
2. Откройте AmviBackUp и нажмите *Создать план*: выберите файл или папку, папку хранения и как часто копировать.
3. Чтобы вернуть старую версию, откройте план, выберите версию и нажмите *Восстановить*. Текущий файл перед заменой сохраняется в отдельной копии.

**Обновление с беты (19.x - 22.x):** запустите новый установщик поверх. Планы, настройки и история сохранятся, копия базы данных делается перед обновлением. Ваши резервные копии в папках хранения не затрагиваются. С этого релиза нумерация началась заново с 1.0, поэтому старые беты по номеру выглядят «новее» - установщик это учитывает.

## Возможности

- Копии вручную, при изменениях (с порогом по размеру) и по расписанию
- История версий файлов и папок
- Хранение последних N версий или по календарю с защитой свежих версий
- Закреплённые версии не удаляются автоочисткой
- Режимы хранения: обычная папка и ZIP; экономный режим с жёсткими ссылками
- Проверка версий по SHA-256
- Восстановление версии целиком или выбранных файлов
- Восстановление в другую папку или замена оригинала с сохранением текущего содержимого в отдельной копии
- Пробное восстановление и сведения о состоянии плана
- Работа в области уведомлений и автозапуск с Windows (по желанию)

## Известные ограничения

Символические ссылки и junction внутри исходных папок пропускаются. Сетевые пути UNC не поддерживаются. Часть системных сообщений установщика на хинди может быть на английском. Важные данные держите ещё и в независимой копии.

## Безопасность

Установщик не имеет цифровой подписи, поэтому Windows SmartScreen может показать предупреждение. Скачивайте только со страницы Releases этого репозитория и сравнивайте SHA-256 файла со значением в описании релиза (или запустите `Check-Hash.bat` из архива). Совпадение хэша подтверждает целостность файла этого релиза, но не является независимой сертификацией безопасности.

## Обратная связь

Вкладка Issues. Укажите версию программы, версию Windows и шаги воспроизведения. Просмотрите журналы перед публикацией: в них могут быть личные пути к файлам. Контакты разработчика есть и в окне «Поддержка» программы.

## Для разработчиков

Запуск из исходников (Python 3.13): `py -m pip install -r requirements.txt`, затем `py amvibackup_1_0.py`. Самотест: `py amvibackup_1_0.py --self-test`. Проверка установленной программы: `py run_installed_checks.py`. Сборка установщика: `py prepare_github_release_1_0.py --clean`.

## Лицензия

Copyright (c) 2026 Maxim Dubkov (AmviSoft). Исходный код: лицензия MIT, см. [LICENSE](LICENSE). На материалы проекта действуют отдельные условия, см. [ASSETS_LICENSE.md](ASSETS_LICENSE.md). Уведомления о сторонних компонентах: [legal/THIRD_PARTY_NOTICES.txt](legal/THIRD_PARTY_NOTICES.txt).
"""

ZIP_README = """AmviBackUp @@VERSION@@ for Windows
================================

START HERE / НАЧНИТЕ ОТСЮДА
  1. Double-click  @@INSTALLER@@  and follow the wizard.
     Дважды щёлкните  @@INSTALLER@@  и следуйте мастеру установки.
  2. Windows may say "Windows protected your PC" because the installer is not signed.
     Click "More info" -> "Run anyway".
     Windows может написать «Система Windows защитила ваш компьютер» - установщик не подписан.
     Нажмите «Подробнее» -> «Выполнить в любом случае».
  3. Start AmviBackUp from the Start menu.  Запустите AmviBackUp из меню «Пуск».

CHECK THE FILE (optional) / ПРОВЕРКА ФАЙЛА (по желанию)
  Double-click Check-Hash.bat: it compares the SHA-256 of the installer with @@INSTALLER@@.sha256 and with the value on the release page.
  Дважды щёлкните Check-Hash.bat: он сравнит SHA-256 установщика с файлом @@INSTALLER@@.sha256 и значением на странице релиза.

UPDATE / ОБНОВЛЕНИЕ
  Run the installer over an older version (also over betas 19.x-22.x). Plans, settings and history are kept; a database copy is saved first.
  Запустите установщик поверх старой версии (в том числе беты 19.x-22.x). Планы, настройки и история сохраняются, копия базы делается заранее.

WHERE ARE MY DATA / ГДЕ ДАННЫЕ
  Settings and plan list:  %LOCALAPPDATA%\\AmviBackUp      Your backup copies: in the storage folders you chose.
  Настройки и список планов:  %LOCALAPPDATA%\\AmviBackUp   Ваши копии: в папках хранения, которые вы выбрали.

REMOVE / УДАЛЕНИЕ
  Windows Settings -> Apps -> AmviBackUp -> Uninstall. The program asks whether to delete its own data; backup copies are never deleted.
  Параметры -> Приложения -> AmviBackUp -> Удалить. Программа спросит про свои данные; резервные копии никогда не удаляются.

THE AUTHOR NEEDS HELP / АВТОРУ НУЖНА ПОМОЩЬ
  The program is free. Voluntary support is described in 00_PLEASE_READ_author_needs_help.txt and in the program (Support window).
  Программа бесплатна. О добровольной поддержке - в файле 00_PLEASE_READ_author_needs_help.txt и в окне «Поддержка» программы.
  @@EMAIL@@   Telegram @@TELEGRAM_URL@@

FILES / ФАЙЛЫ
  @@INSTALLER@@  installer / установщик
  @@INSTALLER@@.sha256  checksum / контрольная сумма
  Check-Hash.bat  hash check / проверка хэша
  00_PLEASE_READ_author_needs_help.txt  about the author / об авторе
  legal\\  licenses and third-party notices / лицензии и уведомления о сторонних компонентах
"""

CHECK_BAT = r"""@echo off
setlocal
cd /d "%~dp0"
set "FILE=@@INSTALLER@@"
if not exist "%FILE%" (echo File not found: %FILE% & pause & exit /b 1)
if not exist "%FILE%.sha256" (echo File not found: %FILE%.sha256 & pause & exit /b 1)
for /f "usebackq tokens=1" %%H in ("%FILE%.sha256") do set "EXPECTED=%%H"
for /f %%H in ('powershell -NoProfile -Command "(Get-FileHash -Algorithm SHA256 -LiteralPath '%FILE%').Hash.ToLower()"') do set "ACTUAL=%%H"
echo File:     %FILE%
echo Expected: %EXPECTED%
echo Actual:   %ACTUAL%
echo.
if /i "%EXPECTED%"=="%ACTUAL%" (
  echo RESULT: OK - the file matches the checksum.
) else (
  echo RESULT: MISMATCH - do not run this file. Download it again from the Releases page.
)
echo.
pause
"""

RELEASE_TEXT = """## AmviBackUp @@VERSION@@ for Windows

**Download:** take **@@INSTALLER@@** from the *Assets* list below, double-click it and follow the wizard. Do not download "Source code (zip / tar.gz)" - those two items are added by GitHub automatically.

Prefer an archive? **@@ZIP@@** contains the installer in its root, a hash check (`Check-Hash.bat`) and short instructions in English and Russian.

### The author needs your help
AmviBackUp is free and works exactly the same without donations. I am in a difficult financial situation, and part of my costs is the care of my ill dog. Voluntary support (optional, no features are unlocked) is described in the [README](@@README_URL@@) and in the program's Support window. Contacts: @@EMAIL@@, Telegram @@TELEGRAM_URL@@.

### Updating from earlier betas
Run the installer over betas 19.x - 22.x: plans, settings and history are kept, a database copy is saved first, backup copies in your storage folders are never touched. Numbering restarted from 1.0 with this release.

### Files and checksums (SHA-256)
| File | SHA-256 |
|---|---|
| @@INSTALLER@@ | `@@INSTALLER_HASH@@` |
| @@ZIP@@ | `@@ZIP_HASH@@` |

### Security notice
The installer is not digitally signed, so Windows SmartScreen may warn ("More info" -> "Run anyway"). Compare the checksum above with your download (PowerShell: `Get-FileHash .\\@@INSTALLER@@`). A matching checksum confirms integrity relative to this release; it is not an independent security certification.

Windows 10 / 11, x64. Interface: English, Russian, Chinese, Hindi, Spanish, French, Arabic. Report problems in Issues with the program version, Windows version and steps to reproduce.
"""

GITIGNORE = """__pycache__/
*.pyc
build/
dist/
installer/build/
installer/dist/
installer/output/
release_package/
test_reports/
workspace/
*.bak
*.bak-*
*.sqlite3
patch_*.py
amvibackup_2[0-9]_*.py
"""


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--repo", default="", help="OWNER/REPO for absolute links (otherwise relative links are used)")
    parser.add_argument("--apply-readme", action="store_true", help="also replace README.md in this folder")
    args = parser.parse_args()

    version = read_version()
    installer = HERE / "installer" / "output" / f"AmviBackUp-Setup-{version}.exe"
    checksum = installer.with_name(installer.name + ".sha256")
    if not installer.is_file() or not checksum.is_file():
        die(f"{installer} and its .sha256 were not found: build the installer first (py .\\prepare_github_release_1_0.py --clean)")
    installer_hash = sha256(installer)
    recorded = re.search(r"\b[0-9a-fA-F]{64}\b", checksum.read_text(encoding="utf-8", errors="replace"))
    if not recorded or recorded.group(0).lower() != installer_hash:
        die(f"the .sha256 file does not match the installer (file: {installer_hash}). Rebuild with --clean")
    say(f"Installer {installer.name}  {installer.stat().st_size / 1048576:.1f} MB\n  SHA-256 {installer_hash} (matches the .sha256 file)")

    support = read_support()
    assets = support["SUPPORT_ASSETS"]
    needed = {
        "LICENSE": HERE / "LICENSE",
        "THIRD_PARTY_NOTICES.txt": HERE / "legal" / "THIRD_PARTY_NOTICES.txt",
        "00_PLEASE_READ_author_needs_help.txt": HERE / "00_PLEASE_READ_author_needs_help.txt",
    }
    for label, path in needed.items():
        if not path.is_file():
            die(f"{label} was not found: {path}")
    help_text = needed["00_PLEASE_READ_author_needs_help.txt"].read_text(encoding="utf-8-sig")
    for item in assets:
        if item["address"] not in help_text:
            print(f"[WARN] the address of {item['id']} is missing in 00_PLEASE_READ_author_needs_help.txt - run patch_support_1_0.py again")

    if args.repo:
        base = f"https://github.com/{args.repo.strip('/')}"
        releases, latest, readme_url = f"{base}/releases", f"{base}/releases/latest", f"{base}#readme"
    else:
        releases, latest, readme_url = "../../releases", "../../releases/latest", "README.md"
    zip_name = f"AmviBackUp-{version}-Windows.zip"
    ctx = {"version": version, "releases": releases, "latest": latest, "assets": assets, "email": support["SUPPORT_EMAIL"],
           "telegram": support["SUPPORT_TELEGRAM"], "telegram_url": support["SUPPORT_TELEGRAM_URL"],
           "installer_name": installer.name, "zip_name": zip_name}

    if OUT.exists():
        shutil.rmtree(OUT)
    OUT.mkdir()
    shutil.copy2(installer, OUT / installer.name)
    shutil.copy2(checksum, OUT / checksum.name)

    def fill(text: str, extra: dict | None = None) -> str:
        values = {"VERSION": version, "INSTALLER": installer.name, "EMAIL": ctx["email"], "TELEGRAM_URL": ctx["telegram_url"],
                  "README_URL": readme_url, "INSTALLER_HASH": installer_hash, "ZIP": zip_name}
        values.update(extra or {})
        for key, value in values.items():
            text = text.replace(f"@@{key}@@", value)
        return text

    zip_path = OUT / zip_name
    legal_assets = HERE / "ASSETS_LICENSE.md"
    with zipfile.ZipFile(zip_path, "w", zipfile.ZIP_DEFLATED, compresslevel=9) as archive:
        archive.write(installer, installer.name)
        archive.write(checksum, checksum.name)
        archive.writestr("README.txt", "\ufeff" + fill(ZIP_README).replace("\n", "\r\n"))
        archive.writestr("Check-Hash.bat", fill(CHECK_BAT).replace("\n", "\r\n"))
        archive.write(needed["00_PLEASE_READ_author_needs_help.txt"], "00_PLEASE_READ_author_needs_help.txt")
        archive.write(needed["LICENSE"], "legal/LICENSE.txt")
        archive.write(needed["THIRD_PARTY_NOTICES.txt"], "legal/THIRD_PARTY_NOTICES.txt")
        if legal_assets.is_file():
            archive.write(legal_assets, "legal/ASSETS_LICENSE.md")
    with zipfile.ZipFile(zip_path) as archive:
        if archive.testzip() is not None:
            die("the archive is damaged")
        names = archive.namelist()
        with tempfile.TemporaryDirectory() as temp:
            archive.extract(installer.name, temp)
            if sha256(Path(temp) / installer.name) != installer_hash:
                die("the installer inside the archive differs from the original")
    zip_hash = sha256(zip_path)

    for lang, name in (("en", "README.md"), ("ru", "README.ru.md")):
        (OUT / name).write_text(build_readme(lang, ctx), encoding="utf-8", newline="\n")
    (OUT / "RELEASE_TEXT_1_0.md").write_text(fill(RELEASE_TEXT, {"ZIP_HASH": zip_hash}), encoding="utf-8", newline="\n")
    (OUT / ".gitignore").write_text(GITIGNORE, encoding="utf-8", newline="\n")

    if args.apply_readme:
        for name in ("README.md", "README.ru.md"):
            target = HERE / name
            if target.exists() and not target.with_name(name + ".bak-github").exists():
                shutil.copy2(target, target.with_name(name + ".bak-github"))
            shutil.copy2(OUT / name, target)
        say("README.md and README.ru.md in this folder were replaced (old README.md: README.md.bak-github)")

    say(f"\nFolder {OUT.name}\\ is ready:")
    for path in sorted(OUT.iterdir()):
        say(f"  {path.name:<42}{path.stat().st_size / 1024:>10.0f} KB")
    say(f"\nArchive {zip_name}  SHA-256 {zip_hash}\nContents of the archive (the installer is in the root):")
    for name in names:
        say(f"  {name}")
    say("\nUpload to the release: " + ", ".join([installer.name, checksum.name, zip_name]))
    say("Text of the release: release_package\\RELEASE_TEXT_1_0.md; front page: README.md / README.ru.md")
    return 0


if __name__ == "__main__":
    sys.exit(main())
