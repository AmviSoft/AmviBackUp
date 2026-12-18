# -*- coding: utf-8 -*-
"""AmviBackUp support window. Public contacts and receiving addresses only; no private keys.
Copyright (c) 2026 Maxim Dubkov (AmviSoft). MIT License.
"""
from __future__ import annotations
import hashlib
import sys
from pathlib import Path
from typing import Callable
from PySide6.QtCore import Qt, QUrl, QTimer, QObject, QEvent
from PySide6.QtGui import QDesktopServices, QPixmap
from PySide6.QtWidgets import (
    QApplication, QDialog, QVBoxLayout, QHBoxLayout, QGridLayout,
    QLabel, QPushButton, QComboBox, QLineEdit, QScrollArea, QWidget, QFrame,
)

SUPPORT_EMAIL = "amvimaxsoft@gmail.com"
SUPPORT_TELEGRAM = "AmviMax"
SUPPORT_TELEGRAM_URL = "https://t.me/AmviMax"
SUPPORT_ASSETS = [
    {'id': 'usdt', 'asset': 'Tether (USDT)', 'network': 'TRON (TRC-20)', 'address': 'TV28nSwhfjQvj64YoyVoDJvArguYaJJGbM', 'qr': 'trx_qr.png', 'qr_payload': 'TV28nSwhfjQvj64YoyVoDJvArguYaJJGbM', 'qr_sha256': '64be5bd617d43dda7d84329ccfcb8aa2837f260f7777842d5f198d98f43d58ab'},
    {'id': 'trx', 'asset': 'TRON (TRX)', 'network': 'TRON', 'address': 'TV28nSwhfjQvj64YoyVoDJvArguYaJJGbM', 'qr': 'trx_qr.png', 'qr_payload': 'TV28nSwhfjQvj64YoyVoDJvArguYaJJGbM', 'qr_sha256': '64be5bd617d43dda7d84329ccfcb8aa2837f260f7777842d5f198d98f43d58ab'},
    {'id': 'btc', 'asset': 'Bitcoin (BTC)', 'network': 'Bitcoin', 'address': 'bc1qyjulp8v79l3axhvfvr6ns4z7t26t73m5csm6au', 'qr': 'btc_qr.png', 'qr_payload': 'bitcoin:bc1qyjulp8v79l3axhvfvr6ns4z7t26t73m5csm6au', 'qr_sha256': '14f2edf34194aaffabd4b3a1635917d3d7d13cb4fab43b8726ea94e9eb773bcb'},
    {'id': 'eth', 'asset': 'Ethereum (ETH)', 'network': 'Ethereum', 'address': '0x2E3491CeD3B1409E0d0Bf8c54Fd61Cd067172AAb', 'qr': 'eth_qr.png', 'qr_payload': '0x2E3491CeD3B1409E0d0Bf8c54Fd61Cd067172AAb', 'qr_sha256': '3eaff10e8c3434a927e126828c1ad3d4b21622e5fff5236028b39285256e702a'},
]
SUPPORT_PHOTOS = ['dog_01.jpg', 'dog_02.jpg', 'dog_03.jpg', 'dog_04.jpg']
SUPPORT_RESOURCE_HASHES = {'btc_qr.png': '14f2edf34194aaffabd4b3a1635917d3d7d13cb4fab43b8726ea94e9eb773bcb', 'trx_qr.png': '64be5bd617d43dda7d84329ccfcb8aa2837f260f7777842d5f198d98f43d58ab', 'eth_qr.png': '3eaff10e8c3434a927e126828c1ad3d4b21622e5fff5236028b39285256e702a', 'dog_01.jpg': '75e159318f837525af00c95be8ddee62a993b0f9eaf37c2b1cea97a058609991', 'dog_02.jpg': 'c358fca54c45dddeac8767df5611ffca8df390547285423fd7a9ab03beb38334', 'dog_03.jpg': 'e3c6e00c133ae4d55e9e957b0ca2d2a67c8128fd6b270f3973b87bb5c166081c', 'dog_04.jpg': 'cd7b0c936b9dad5a14ea501d4ffe0b90fae6accf03ebe6f38c77714e99793223'}


def resource_path(filename: str) -> Path:
    """Assets are next to this module in source and inside _MEIPASS in a frozen build."""
    if Path(filename).name != filename:
        raise ValueError("Not a resource filename")
    folders = [Path(__file__).resolve().parent]
    bundle = getattr(sys, "_MEIPASS", None)
    if bundle:
        folders.append(Path(bundle))
    for folder in folders:
        candidate = folder / "assets" / "support" / filename
        if candidate.is_file():
            return candidate
    return folders[0] / "assets" / "support" / filename


def check_support_resources() -> list[str]:
    problems = []
    for filename, digest in SUPPORT_RESOURCE_HASHES.items():
        try:
            actual = hashlib.sha256(resource_path(filename).read_bytes()).hexdigest()
        except OSError:
            actual = None
        if actual != digest:
            problems.append(filename)
    return problems


_B58 = "123456789ABCDEFGHJKLMNPQRSTUVWXYZabcdefghijkmnopqrstuvwxyz"
_BECH = "qpzry9x8gf2tvdw0s3jn54khce6mua7l"


def _valid_tron(address: str) -> bool:
    """TRON mainnet address: Base58Check, 25 bytes, version byte 0x41 (so it starts with T)."""
    try:
        number = 0
        for char in address:
            number = number * 58 + _B58.index(char)
        raw = number.to_bytes(25, "big")
    except (ValueError, OverflowError):
        return False
    if len(address) != 34 or raw[0] != 0x41:
        return False
    return hashlib.sha256(hashlib.sha256(raw[:21]).digest()).digest()[:4] == raw[21:]


def _bech32_polymod(values: list[int]) -> int:
    generator = (0x3B6A57B2, 0x26508E6D, 0x1EA119FA, 0x3D4233DD, 0x2A1462B3)
    check = 1
    for value in values:
        top = check >> 25
        check = (check & 0x1FFFFFF) << 5 ^ value
        for index in range(5):
            if (top >> index) & 1:
                check ^= generator[index]
    return check


def _valid_bitcoin(address: str) -> bool:
    """Bitcoin mainnet SegWit address (bech32 / bech32m, bc1...)."""
    if address != address.lower() or not address.startswith("bc1") or not 14 <= len(address) <= 74:
        return False
    try:
        data = [_BECH.index(char) for char in address[3:]]
    except ValueError:
        return False
    expanded = [ord(char) >> 5 for char in "bc"] + [0] + [ord(char) & 31 for char in "bc"]
    values = expanded + [_BECH.index(char) for char in address[3:]]
    result = _bech32_polymod(values)
    version = data[0]
    if version == 0:
        return result == 1 and len(data) - 7 in (32, 52)
    return version <= 16 and result == 0x2BC830A3


def _keccak256(data: bytes) -> bytes:
    """Keccak-256 as used by Ethereum (not the standardised SHA3-256)."""
    round_constants = (
        0x0000000000000001, 0x0000000000008082, 0x800000000000808A, 0x8000000080008000, 0x000000000000808B,
        0x0000000080000001, 0x8000000080008081, 0x8000000000008009, 0x000000000000008A, 0x0000000000000088,
        0x0000000080008009, 0x000000008000000A, 0x000000008000808B, 0x800000000000008B, 0x8000000000008089,
        0x8000000000008003, 0x8000000000008002, 0x8000000000000080, 0x000000000000800A, 0x800000008000000A,
        0x8000000080008081, 0x8000000000008080, 0x0000000080000001, 0x8000000080008008,
    )
    rotations = ((0, 36, 3, 41, 18), (1, 44, 10, 45, 2), (62, 6, 43, 15, 61), (28, 55, 25, 21, 56), (27, 20, 39, 8, 14))
    mask = (1 << 64) - 1

    def rotate(value: int, count: int) -> int:
        return ((value << count) | (value >> (64 - count))) & mask if count else value

    def permute(state: list[list[int]]) -> list[list[int]]:
        for constant in round_constants:
            columns = [state[x][0] ^ state[x][1] ^ state[x][2] ^ state[x][3] ^ state[x][4] for x in range(5)]
            mix = [columns[(x - 1) % 5] ^ rotate(columns[(x + 1) % 5], 1) for x in range(5)]
            state = [[state[x][y] ^ mix[x] for y in range(5)] for x in range(5)]
            moved = [[0] * 5 for _ in range(5)]
            for x in range(5):
                for y in range(5):
                    moved[y][(2 * x + 3 * y) % 5] = rotate(state[x][y], rotations[x][y])
            state = [[moved[x][y] ^ ((~moved[(x + 1) % 5][y]) & moved[(x + 2) % 5][y]) for y in range(5)] for x in range(5)]
            state[0][0] ^= constant
        return state

    rate = 136
    padded = bytearray(data) + b"\x01"
    while len(padded) % rate:
        padded.append(0)
    padded[-1] |= 0x80
    state = [[0] * 5 for _ in range(5)]
    for offset in range(0, len(padded), rate):
        block = padded[offset:offset + rate]
        for index in range(rate // 8):
            state[index % 5][index // 5] ^= int.from_bytes(block[8 * index:8 * index + 8], "little")
        state = permute(state)
    return b"".join(state[index % 5][index // 5].to_bytes(8, "little") for index in range(4))


def _valid_ethereum(address: str) -> bool:
    """Ethereum address with a correct EIP-55 mixed-case checksum."""
    if len(address) != 42 or not address.startswith("0x"):
        return False
    body = address[2:]
    try:
        int(body, 16)
    except ValueError:
        return False
    digest = _keccak256(body.lower().encode("ascii")).hex()
    expected = "".join(char.upper() if int(digest[index], 16) >= 8 else char.lower() for index, char in enumerate(body.lower()))
    return body == expected


def check_support_addresses() -> list[str]:
    """Checks every receiving address (checksum, QR payload, TRX and USDT on the same TRON address)."""
    checkers = {"btc": _valid_bitcoin, "trx": _valid_tron, "usdt": _valid_tron, "eth": _valid_ethereum}
    problems: list[str] = []
    seen: set[str] = set()
    by_id: dict[str, str] = {}
    for asset in SUPPORT_ASSETS:
        key, address = asset["id"], asset["address"]
        if key in seen:
            problems.append(f"{key}: listed twice")
        seen.add(key)
        by_id[key] = address
        checker = checkers.get(key)
        if checker is None or not checker(address):
            problems.append(f"{key}: the address is not valid")
        expected = ("bitcoin:" if key == "btc" else "") + address
        if asset.get("qr_payload") != expected:
            problems.append(f"{key}: the QR payload does not match the address")
    if "trx" in by_id and "usdt" in by_id and by_id["trx"] != by_id["usdt"]:
        problems.append("TRX and USDT (TRC-20) must use the same TRON address")
    return problems


SUPPORT_ADDRESS_PROBLEMS = check_support_addresses()


class SupportWheelGuard(QObject):
    """Wheel over a selector/read-only field scrolls the page, never changes the selected asset."""

    def __init__(self, scroll, parent):
        super().__init__(parent)
        self.scroll = scroll

    def eventFilter(self, watched, event):
        if event.type() != QEvent.Type.Wheel:
            return False
        bar = self.scroll.verticalScrollBar()
        pixels = event.pixelDelta().y()
        angle = event.angleDelta().y()
        delta = pixels if pixels else int(angle / 120 * bar.singleStep() * 3)
        if delta:
            bar.setValue(bar.value() - delta)
        event.accept()
        return True


class SupportDialog(QDialog):
    def __init__(self, i18n, parent=None):
        super().__init__(parent)
        self.i18n = i18n
        self.tr_support = i18n.tr
        self._last_copied_address = None
        tr = self.tr_support
        self.setWindowTitle(tr("support.title"))
        self.resize(840, 760)
        outer = QVBoxLayout(self)
        scroll = QScrollArea()
        self.scroll_area = scroll
        self._wheel_guard = SupportWheelGuard(scroll, self)
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.Shape.NoFrame)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        content = QWidget()
        body = QVBoxLayout(content)
        body.setSpacing(14)
        self.add_text(body, tr("support.intro"))
        self.heading(body, tr("support.contacts"))
        self.contact_rows = {}
        self.contact_rows["email"] = self.contact_row(
            body, tr("support.email"), SUPPORT_EMAIL, "mailto:" + SUPPORT_EMAIL)
        self.contact_rows["telegram"] = self.contact_row(
            body, tr("support.telegram"), "@" + SUPPORT_TELEGRAM, SUPPORT_TELEGRAM_URL)
        self.heading(body, tr("support.purpose_title"))
        self.add_text(body, tr("support.purpose"))
        self.add_text(body, tr("support.photos_hint"), muted=True)
        self.photo_buttons = []
        grid = QGridLayout()
        for index, filename in enumerate(SUPPORT_PHOTOS):
            button = QPushButton(tr("support.photo", n=index + 1, total=len(SUPPORT_PHOTOS)))
            button.setMinimumHeight(150)
            pixmap = QPixmap(str(resource_path(filename)))
            if not pixmap.isNull():
                from PySide6.QtGui import QIcon
                from PySide6.QtCore import QSize
                button.setIcon(QIcon(pixmap))
                button.setIconSize(QSize(135, 180))
            button.setToolTip(tr("support.photo", n=index + 1, total=len(SUPPORT_PHOTOS)))
            button.setCursor(Qt.CursorShape.PointingHandCursor)
            button.clicked.connect(lambda _checked=False, i=index: self.open_photo(i))
            grid.addWidget(button, index // 2, index % 2)
            self.photo_buttons.append(button)
        body.addLayout(grid)
        self.heading(body, tr("support.donate"))
        self.add_text(body, tr("support.asset"))
        self.asset_combo = QComboBox()
        self.asset_combo.installEventFilter(self._wheel_guard)
        self.asset_combo.view().viewport().installEventFilter(self._wheel_guard)
        for asset in SUPPORT_ASSETS:
            self.asset_combo.addItem(asset["asset"] + " — " + asset["network"], asset["id"])
        body.addWidget(self.asset_combo)
        self.network_label = QLabel()
        body.addWidget(self.network_label)
        self.add_text(body, tr("support.address"))
        row = QHBoxLayout()
        self.address_edit = QLineEdit()
        self.address_edit.setReadOnly(True)
        self.address_edit.installEventFilter(self._wheel_guard)
        self.address_edit.setLayoutDirection(Qt.LayoutDirection.LeftToRight)
        self.address_edit.setMinimumWidth(100)
        row.addWidget(self.address_edit, 1)
        self.copy_address_button = QPushButton(tr("support.copy"))
        self.copy_address_button.clicked.connect(self.copy_address)
        row.addWidget(self.copy_address_button)
        body.addLayout(row)
        self.qr_label = QLabel()
        self.qr_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.qr_label.setMinimumHeight(260)
        body.addWidget(self.qr_label)
        self.warning_label = QLabel()
        self.warning_label.setWordWrap(True)
        body.addWidget(self.warning_label)
        self.fingerprint_label = QLabel()
        self.fingerprint_label.setTextFormat(Qt.TextFormat.PlainText)
        self.fingerprint_label.setWordWrap(True)
        body.addWidget(self.fingerprint_label)
        self.note_label = QLabel()
        self.note_label.setTextFormat(Qt.TextFormat.PlainText)
        self.note_label.setWordWrap(True)
        self.note_label.setProperty("role", "muted")
        body.addWidget(self.note_label)
        self.add_text(body, tr("support.qr_hint"), muted=True)
        self.asset_combo.currentIndexChanged.connect(self.update_asset)
        self.update_asset()
        if check_support_resources():
            self.add_text(body, tr("support.assets_missing"))
        self.heading(body, tr("support.business_title"))
        self.add_text(body, tr("support.business"))
        body.addStretch()
        scroll.setWidget(content)
        outer.addWidget(scroll, 1)
        self.status_label = QLabel("")
        self.status_label.setWordWrap(True)
        outer.addWidget(self.status_label)
        footer = QHBoxLayout()
        footer.addStretch()
        close = QPushButton(tr("common.close"))
        close.clicked.connect(self.accept)
        footer.addWidget(close)
        outer.addLayout(footer)

    @staticmethod
    def heading(layout, text):
        label = QLabel(text)
        label.setProperty("role", "subtitle")
        label.setWordWrap(True)
        layout.addWidget(label)

    @staticmethod
    def add_text(layout, text, muted=False):
        label = QLabel(text)
        label.setTextFormat(Qt.TextFormat.PlainText)
        label.setWordWrap(True)
        if muted:
            label.setProperty("role", "muted")
        layout.addWidget(label)
        return label

    def contact_row(self, layout, title, value, url):
        tr = self.tr_support
        self.add_text(layout, title)
        row = QHBoxLayout()
        text = QLineEdit(value)
        text.setReadOnly(True)
        text.installEventFilter(self._wheel_guard)
        text.setLayoutDirection(Qt.LayoutDirection.LeftToRight)
        row.addWidget(text, 1)
        open_button = QPushButton(tr("support.open"))
        open_button.clicked.connect(lambda: self.open_contact(url))
        copy_button = QPushButton(tr("support.copy"))
        copy_button.clicked.connect(lambda: self.copy_text(value))
        row.addWidget(open_button)
        row.addWidget(copy_button)
        layout.addLayout(row)
        return text, open_button, copy_button

    def open_contact(self, url):
        # Only called after an explicit click; no network activity when opening the dialog.
        if not QDesktopServices.openUrl(QUrl(url)):
            self.status_label.setText(self.tr_support("support.open_failed"))

    def copy_text(self, text):
        self._last_copied_address = None
        QApplication.clipboard().setText(text)
        self.status_label.setText(self.tr_support("support.copied"))

    def copy_address(self):
        tr = self.tr_support
        address = SUPPORT_ASSETS[self.asset_combo.currentIndex()]["address"]
        QApplication.clipboard().setText(address)
        if QApplication.clipboard().text() != address:
            self._last_copied_address = None
            self.status_label.setText(tr("support.copy_changed"))
            return
        self._last_copied_address = address
        self.status_label.setText(tr("support.copied_address", head=address[:6], tail=address[-6:]))
        QTimer.singleShot(700, lambda expected=address: self._recheck_clipboard(expected))

    def _recheck_clipboard(self, expected):
        """Some programs replace crypto addresses in the clipboard; tell the user if that happened."""
        try:
            if self._last_copied_address != expected:
                return
            current = QApplication.clipboard().text()
            if current and current != expected:
                self.status_label.setText(self.tr_support("support.copy_changed"))
        except RuntimeError:
            pass  # the window was closed meanwhile

    def update_asset(self, _index=None):
        asset = SUPPORT_ASSETS[self.asset_combo.currentIndex()]
        tr = self.tr_support
        if SUPPORT_ADDRESS_PROBLEMS:
            self.address_edit.clear()
            self.copy_address_button.setEnabled(False)
            self.warning_label.setText(tr("support.assets_missing"))
            self.qr_label.setText(tr("support.assets_missing"))
            return
        self.address_edit.setText(asset["address"])
        self.network_label.setText(tr("support.network", network=asset["network"]))
        self.warning_label.setText(tr("support.warning", asset=asset["asset"], network=asset["network"]))
        self.fingerprint_label.setText(tr("support.fingerprint", head=asset["address"][:6], tail=asset["address"][-6:]))
        self.note_label.setText(tr("support.tron_note"))
        self.note_label.setVisible(asset["network"].startswith("TRON"))
        path = resource_path(asset["qr"])
        try:
            raw = path.read_bytes()
        except OSError:
            raw = b""
        if hashlib.sha256(raw).hexdigest() != asset["qr_sha256"]:
            self.qr_label.setText(tr("support.assets_missing"))
            return
        pixmap = QPixmap()
        if not pixmap.loadFromData(raw, "PNG"):
            self.qr_label.setText(tr("support.assets_missing"))
            return
        # Integer pixels per module, quiet zone preserved; do not resample the QR image.
        self.qr_label.setPixmap(pixmap)

    def open_photo(self, index):
        filename = SUPPORT_PHOTOS[index]
        viewer = QDialog(self)
        viewer.setWindowTitle(self.tr_support("support.photo", n=index + 1, total=len(SUPPORT_PHOTOS)))
        viewer.resize(720, 780)
        layout = QVBoxLayout(viewer)
        image = QLabel()
        image.setAlignment(Qt.AlignmentFlag.AlignCenter)
        pixmap = QPixmap(str(resource_path(filename)))
        image.setPixmap(pixmap.scaled(660, 680, Qt.AspectRatioMode.KeepAspectRatio,
                                     Qt.TransformationMode.SmoothTransformation))
        layout.addWidget(image)
        close = QPushButton(self.tr_support("common.close"))
        close.clicked.connect(viewer.accept)
        layout.addWidget(close)
        try:
            viewer.exec()
        finally:
            viewer.deleteLater()
