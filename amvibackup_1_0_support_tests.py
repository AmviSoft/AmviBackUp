# -*- coding: utf-8 -*-
r"""AmviBackUp: tests of the Support section (addresses, USDT on TRON, texts, the text file, copy check).

Put the file next to amvibackup_1_0.py, amvibackup_support.py and amvibackup_languages.py, then run:

    py .\amvibackup_1_0_support_tests.py -v
"""
from __future__ import annotations

import importlib.util
import re
import sys
import tempfile
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent


def _load(name: str, filename: str):
    spec = importlib.util.spec_from_file_location(name, HERE / filename)
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


APP_FILE = next((n for n in ("amvibackup_1_0.py", "amvibackup_22_9.py") if (HERE / n).is_file()), "amvibackup_1_0.py")
APP = _load("amvibackup_app_support_tests", APP_FILE)
sys.modules["amvibackup_support"] = _load("amvibackup_support", "amvibackup_support.py")
SUP = sys.modules["amvibackup_support"]
TEXT_FILE = HERE / "00_PLEASE_READ_author_needs_help.txt"
LANGUAGES = [item.value for item in APP.Language]
NEW_KEYS = ("support.copied_address", "support.copy_changed", "support.fingerprint", "support.tron_note")


class AddressTests(unittest.TestCase):
    def test_all_receiving_addresses_pass_their_checksums(self):
        self.assertEqual(SUP.check_support_addresses(), [])
        self.assertEqual(SUP.SUPPORT_ADDRESS_PROBLEMS, [])

    def test_trx_and_usdt_use_the_same_tron_address(self):
        by_id = {item["id"]: item for item in SUP.SUPPORT_ASSETS}
        self.assertEqual(by_id["trx"]["address"], "TV28nSwhfjQvj64YoyVoDJvArguYaJJGbM")
        self.assertEqual(by_id["usdt"]["address"], by_id["trx"]["address"])
        self.assertEqual(by_id["usdt"]["network"], "TRON (TRC-20)")
        self.assertEqual(by_id["usdt"]["qr"], by_id["trx"]["qr"])
        self.assertEqual(SUP.SUPPORT_ASSETS[0]["id"], "usdt")

    def test_known_good_and_bad_addresses(self):
        self.assertTrue(SUP._valid_tron("TR7NHqjeKQxGTCi8q8ZY4pL8otSzgjLj6t"))
        self.assertTrue(SUP._valid_bitcoin("bc1qw508d6qejxtdg4y5r3zarvary0c5xw7kv8f3t4"))
        self.assertTrue(SUP._valid_ethereum("0x5aAeb6053F3E94C9b9A09f33669435E7Ef1BeAed"))
        self.assertFalse(SUP._valid_tron("TV28nSwhfjQvj64YoyVoDJvArguYaJJGbN"))
        self.assertFalse(SUP._valid_bitcoin("bc1qyjulp8v79l3axhvfvr6ns4z7t26t73m5csm6aq"))
        self.assertFalse(SUP._valid_ethereum("0x2E3491CeD3B1409E0d0Bf8c54Fd61Cd067172AAb".swapcase()))

    def test_every_single_character_error_is_detected(self):
        for key, check in (("btc", SUP._valid_bitcoin), ("trx", SUP._valid_tron), ("eth", SUP._valid_ethereum)):
            address = next(item["address"] for item in SUP.SUPPORT_ASSETS if item["id"] == key)
            start = {"btc": 3, "trx": 1, "eth": 2}[key]
            for index in range(start, len(address)):
                changed = address[:index] + ("1" if address[index] != "1" else "2") + address[index + 1:]
                if changed != address:
                    self.assertFalse(check(changed), (key, index))

    def test_a_damaged_address_list_is_reported(self):
        broken = [dict(item) for item in SUP.SUPPORT_ASSETS]
        broken[1]["address"] = "TV28nSwhfjQvj64YoyVoDJvArguYaJJGbN"
        original = SUP.SUPPORT_ASSETS
        SUP.SUPPORT_ASSETS = broken
        try:
            self.assertTrue(SUP.check_support_addresses())
        finally:
            SUP.SUPPORT_ASSETS = original

    def test_qr_files_are_the_expected_ones(self):
        self.assertEqual(SUP.check_support_resources(), [])


class TextTests(unittest.TestCase):
    def test_new_texts_exist_in_every_language_with_the_same_placeholders(self):
        english = APP.TRANSLATIONS["en"]
        for code in LANGUAGES:
            for key in NEW_KEYS:
                with self.subTest(language=code, key=key):
                    self.assertIn(key, APP.TRANSLATIONS[code])
                    self.assertEqual(sorted(re.findall(r"\{(\w+)\}", APP.TRANSLATIONS[code][key])),
                                     sorted(re.findall(r"\{(\w+)\}", english[key])))
        self.assertEqual(list(APP.LANGUAGE_DATA.validate()), [])

    def test_text_file_matches_the_program(self):
        if not TEXT_FILE.is_file():
            self.skipTest("the text file is not next to the tests")
        text = TEXT_FILE.read_text(encoding="utf-8-sig")
        for item in SUP.SUPPORT_ASSETS:
            self.assertIn(item["address"], text, item["id"])
            self.assertIn(item["network"], text, item["id"])
        self.assertIn(SUP.SUPPORT_EMAIL, text)
        self.assertIn(SUP.SUPPORT_TELEGRAM_URL, text)
        self.assertIn("TRC-20", text)

    def test_readme_lists_the_same_addresses(self):
        readme = HERE / "README.md"
        if not readme.is_file():
            self.skipTest("README.md is not next to the tests")
        text = readme.read_text(encoding="utf-8")
        for item in SUP.SUPPORT_ASSETS:
            self.assertIn(item["address"], text, item["id"])


class DialogTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        APP.ensure_test_qapplication()

    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        root = Path(self.temp.name)
        logs = root / "logs"
        logs.mkdir()
        self.controller = APP.AppController(APP.AppPaths(root, root / "s.sqlite3", logs, logs / "s.log"), start_worker=False)
        self.dialogs = []

    def tearDown(self):
        for dialog in self.dialogs:
            dialog.hide()
            dialog.deleteLater()
        try:
            self.controller.shutdown()
            self.controller.db.close_for_cleanup()
        finally:
            self.temp.cleanup()

    def dialog(self):
        dialog = SUP.SupportDialog(self.controller.i18n)
        self.dialogs.append(dialog)
        return dialog

    def test_usdt_is_offered_first_and_uses_the_tron_address(self):
        dialog = self.dialog()
        self.assertEqual(dialog.asset_combo.count(), len(SUP.SUPPORT_ASSETS))
        self.assertIn("USDT", dialog.asset_combo.itemText(0))
        self.assertEqual(dialog.address_edit.text(), "TV28nSwhfjQvj64YoyVoDJvArguYaJJGbM")
        self.assertIn("TRC-20", dialog.warning_label.text())
        self.assertIn("TV28nS", dialog.fingerprint_label.text())
        self.assertIn("JGbM", dialog.fingerprint_label.text())
        self.assertFalse(dialog.note_label.isHidden())

    def test_copy_shows_the_start_and_the_end_of_the_address(self):
        dialog = self.dialog()
        dialog.copy_address_button.click()
        self.assertEqual(APP.QApplication.clipboard().text(), "TV28nSwhfjQvj64YoyVoDJvArguYaJJGbM")
        self.assertIn("TV28nS", dialog.status_label.text())
        self.assertIn("JGbM", dialog.status_label.text())

    def test_a_replaced_clipboard_is_reported(self):
        dialog = self.dialog()
        dialog.copy_address_button.click()
        APP.QApplication.clipboard().setText("TXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXX")
        dialog._recheck_clipboard("TV28nSwhfjQvj64YoyVoDJvArguYaJJGbM")
        self.assertEqual(dialog.status_label.text(), self.controller.i18n.tr("support.copy_changed"))

    def test_copying_a_contact_is_not_a_false_alarm(self):
        dialog = self.dialog()
        dialog.copy_address_button.click()
        dialog.contact_rows["email"][2].click()
        dialog._recheck_clipboard("TV28nSwhfjQvj64YoyVoDJvArguYaJJGbM")
        self.assertEqual(dialog.status_label.text(), self.controller.i18n.tr("support.copied"))

    def test_every_language_builds_the_dialog_with_all_assets(self):
        for code in LANGUAGES:
            self.controller.i18n.set_language(code)
            dialog = self.dialog()
            self.assertEqual(dialog.asset_combo.count(), len(SUP.SUPPORT_ASSETS))
            self.assertFalse(dialog.qr_label.pixmap().isNull(), code)
            self.assertTrue(dialog.copy_address_button.isEnabled(), code)


if __name__ == "__main__":
    unittest.main(verbosity=1)
