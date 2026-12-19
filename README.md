# AmviBackUp

![Release](https://img.shields.io/github/v/release/AmviSoft/AmviBackUp?label=release) ![License](https://img.shields.io/github/license/AmviSoft/AmviBackUp) ![Platform](https://img.shields.io/badge/platform-Windows%2010%20%7C%2011-blue) ![Downloads](https://img.shields.io/github/downloads/AmviSoft/AmviBackUp/total)

Local backups. File versions. Flexible restore. [Русская версия](README.ru.md)

AmviBackUp is a free Windows desktop application for backing up files and folders with version history. Create versions manually, when files change or on a schedule. Save copies as regular folders or ZIP archives, verify saved versions using SHA-256, and restore whole versions or selected files.

## Download

**[Download AmviBackUp 1.0 for Windows](https://github.com/AmviSoft/AmviBackUp/releases/latest)** - open the page and take **AmviBackUp-Setup-1.0.exe** from the *Assets* list.

- Simplest: download **AmviBackUp-Setup-1.0.exe**, double-click it and follow the wizard.
- Prefer an archive? **AmviBackUp-1.0-Windows.zip** has the installer in its root, plus a hash check and short instructions.
- Do **not** download "Source code (zip / tar.gz)" if you only want to use the program.
- Windows 10 / 11, x64. Installation for the current user; no administrator rights. Python is not needed.
- Interface: English, Russian, Chinese, Hindi, Spanish, French, Arabic.

## Screenshots

![Home: all plans and their protection state](docs/screenshots/en_01_overview.png)

*Home: all plans and their protection state*

![Versions of a plan: restore, verify, pin](docs/screenshots/en_02_plan_versions.png)

*Versions of a plan: restore, verify, pin*

![Restore center](docs/screenshots/en_04_restore.png)

*Restore center*

![Guided setup of a new plan](docs/screenshots/en_05_new_plan.png)

*Guided setup of a new plan*

## The author needs your help

AmviBackUp is free and open source (MIT) and works exactly the same without any donation. I am Maxim Dubkov (AmviMax), the author, and I am in a difficult financial situation right now. Caring for my ill dog is a personal expense, and voluntary support helps with his treatment and day-to-day needs. If the program is useful to you, please consider helping with any amount. Donations are optional and do not unlock features. This is personal support for the author, not a charity or a paid service.

<details>
<summary><b>How to help: addresses, rules, contacts</b></summary>

| Asset | Network | Address |
|---|---|---|
| Tether (USDT) | TRON (TRC-20) | `TV28nSwhfjQvj64YoyVoDJvArguYaJJGbM` |
| TRON (TRX) | TRON | `TV28nSwhfjQvj64YoyVoDJvArguYaJJGbM` |
| Bitcoin (BTC) | Bitcoin | `bc1qyjulp8v79l3axhvfvr6ns4z7t26t73m5csm6au` |
| Ethereum (ETH) | Ethereum | `0x2E3491CeD3B1409E0d0Bf8c54Fd61Cd067172AAb` |

Send USDT **only through the TRON network (TRC-20)**, not ERC-20 or BEP-20. One TRON address receives both TRX and USDT.
Send only the listed asset through the listed network, compare the beginning and the end of the address in your wallet, and remember that transfers are irreversible - a small test transfer is a good idea. The same addresses are in the program (Support window) and in the file `00_PLEASE_READ_author_needs_help.txt`.

Contacts: [amvimaxsoft@gmail.com](mailto:amvimaxsoft@gmail.com) - Telegram [@AmviMax](https://t.me/AmviMax).

Even if you cannot donate, a star on this repository and a word to friends who lose files help a lot.
</details>

## Quick start

1. Run **AmviBackUp-Setup-1.0.exe**. Windows SmartScreen may warn that the installer is not signed: click *More info*, then *Run anyway* (see the security notice below).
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
