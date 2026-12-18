# -*- coding: utf-8 -*-
r"""AmviBackUp: end-to-end check of the INSTALLED program (file amvibackup_installed_e2e.py).

It is loaded by the program itself:  AmviBackUp.exe --self-test  (variable AMVIBACKUP_TEST_MODULE points here).
So it checks exactly the files that were installed, with the real background copy thread and the real windows.
Everything happens in temporary folders; the real data folder of the program is not touched.
No test framework is needed: a small runner is built in, because the installed program does not ship "unittest".

Normally it is started by run_installed_checks.py. Direct start from source (to debug the tests themselves):
    py amvibackup_1_0.py --self-test         (with AMVIBACKUP_TEST_MODULE=<path to this file>)
or  py amvibackup_installed_e2e.py [--quick] [-k word] [--report file]
Environment: AMVI_E2E_QUICK=1 (skip slow tests), AMVI_E2E_FILTER=word, AMVI_E2E_REPORT=file, AMVI_EXPECT_VERSION=1.0
"""
from __future__ import annotations

import contextlib
import hashlib
import importlib.util
import os
import shutil
import sys
import tempfile
import time
import traceback
from pathlib import Path
from types import SimpleNamespace
from typing import Any

APP = globals().get("AMVI_APP_MODULE")
if APP is None:
    _path = Path(os.environ.get("AMVIBACKUP_APP_MODULE", "") or Path(__file__).with_name("amvibackup_1_0.py"))
    _spec = importlib.util.spec_from_file_location("amvibackup_app_under_test", _path)
    if _spec is None or _spec.loader is None:
        raise ImportError(f"Could not load the application {_path}")
    APP = importlib.util.module_from_spec(_spec)
    sys.modules[_spec.name] = APP
    _spec.loader.exec_module(APP)
for _name, _value in vars(APP).items():
    if not _name.startswith("_"):
        globals()[_name] = _value

# ============================== small built-in test framework ==============================
_MISSING = object()


class Skip(Exception):
    pass


class _Spy:
    def __init__(self, wraps: Any = None, return_value: Any = None) -> None:
        self.called = False
        self.call_count = 0
        self._wraps = wraps
        self._return_value = return_value

    def __call__(self, *args: Any, **kwargs: Any) -> Any:
        self.called = True
        self.call_count += 1
        return self._wraps(*args, **kwargs) if self._wraps is not None else self._return_value


class _Patch:
    def __init__(self, target: Any, name: str, new: Any, wraps: Any) -> None:
        self.target, self.name, self.new, self.wraps = target, name, new, wraps
        self._original: Any = _MISSING
        self._local = False

    def start(self) -> Any:
        local = getattr(self.target, "__dict__", {})
        self._local = self.name in local
        self._original = local[self.name] if self._local else getattr(self.target, self.name, _MISSING)
        if self.new is not _MISSING:
            value = self.new
        elif self.wraps is not None:
            value = _Spy(wraps=self.wraps)
        else:
            value = _Spy()
        setattr(self.target, self.name, value)
        return value

    def stop(self) -> None:
        if self._local:
            setattr(self.target, self.name, self._original)
        else:
            try:
                delattr(self.target, self.name)
            except (AttributeError, TypeError):
                if self._original is not _MISSING:
                    setattr(self.target, self.name, self._original)

    def __enter__(self) -> Any:
        return self.start()

    def __exit__(self, *exc: Any) -> None:
        self.stop()


def patch_object(target: Any, name: str, new: Any = _MISSING, wraps: Any = None) -> _Patch:
    return _Patch(target, name, new, wraps)


class Case:
    """Mini TestCase: only what the tests use."""

    def setUp(self) -> None:
        pass

    def tearDown(self) -> None:
        pass

    def fail(self, message: str = "") -> None:
        raise AssertionError(message)

    def skipTest(self, reason: str = "") -> None:
        raise Skip(reason)

    def warn(self, message: str) -> None:
        self.__dict__.setdefault("_warnings", []).append(message)

    @contextlib.contextmanager
    def subTest(self, **labels: Any):
        try:
            yield
        except Skip:
            raise
        except AssertionError as exc:
            raise AssertionError(f"[{labels}] {exc}") from exc

    def assertEqual(self, a: Any, b: Any, msg: Any = None) -> None:
        if not a == b:
            raise AssertionError(f"{a!r} != {b!r}" + (f" : {msg}" if msg else ""))

    def assertNotEqual(self, a: Any, b: Any, msg: Any = None) -> None:
        if a == b:
            raise AssertionError(f"{a!r} == {b!r}" + (f" : {msg}" if msg else ""))

    def assertTrue(self, value: Any, msg: Any = None) -> None:
        if not value:
            raise AssertionError(f"{value!r} is not true" + (f" : {msg}" if msg else ""))

    def assertFalse(self, value: Any, msg: Any = None) -> None:
        if value:
            raise AssertionError(f"{value!r} is not false" + (f" : {msg}" if msg else ""))

    def assertIn(self, item: Any, container: Any, msg: Any = None) -> None:
        if item not in container:
            raise AssertionError(f"{item!r} not found in {str(container)[:300]!r}" + (f" : {msg}" if msg else ""))

    def assertNotIn(self, item: Any, container: Any, msg: Any = None) -> None:
        if item in container:
            raise AssertionError(f"{item!r} unexpectedly found in {str(container)[:300]!r}" + (f" : {msg}" if msg else ""))

    def assertIsNone(self, value: Any, msg: Any = None) -> None:
        if value is not None:
            raise AssertionError(f"{value!r} is not None" + (f" : {msg}" if msg else ""))

    def assertGreater(self, a: Any, b: Any, msg: Any = None) -> None:
        if not a > b:
            raise AssertionError(f"{a!r} is not greater than {b!r}" + (f" : {msg}" if msg else ""))

    def assertGreaterEqual(self, a: Any, b: Any, msg: Any = None) -> None:
        if not a >= b:
            raise AssertionError(f"{a!r} is not >= {b!r}" + (f" : {msg}" if msg else ""))



def file_sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with open(path, "rb") as stream:
        for block in iter(lambda: stream.read(1 << 20), b""):
            digest.update(block)
    return digest.hexdigest()


def tree_hashes(root: Path) -> dict[str, str]:
    """Relative path -> SHA-256 for all files of the tree."""
    return {
        path.relative_to(root).as_posix(): file_sha256(path)
        for path in sorted(root.rglob("*"))
        if path.is_file()
    }


class RealAppCase(Case):
    """The application with a real background thread; dialogs are replaced and recorded."""

    TIMEOUT = 45.0
    allow_warnings = False

    @classmethod
    def setUpClass(cls) -> None:
        cls.qapp = ensure_test_qapplication()

    def setUp(self) -> None:
        self._temp = tempfile.TemporaryDirectory()
        self.root = Path(self._temp.name)
        logs = self.root / "logs"
        logs.mkdir()
        self.paths = AppPaths(self.root, self.root / "release.sqlite3", logs, logs / "release.log")
        self.src_dir = self.root / "src"
        self.src_dir.mkdir()
        self.store_dir = self.root / "storage"
        self.dialogs: list[tuple[str, str, str]] = []
        self.results: list[Any] = []
        self.background: list[Any] = []
        self.hook_errors: list[str] = []
        self.next_directory = ""
        self.question_answer = QMessageBox.StandardButton.Yes
        self._old_hook = sys.excepthook
        sys.excepthook = lambda et, ev, tb: self.hook_errors.append("".join(traceback.format_exception(et, ev, tb)))

        self._patchers: list[Any] = []

        def record(kind: str, answer: Any = None):
            def _handler(parent=None, title="", text="", *args, **kwargs):
                self.dialogs.append((kind, str(title), str(text)))
                return answer
            return _handler

        def patch(target: Any, name: str, value: Any) -> None:
            patcher = patch_object(target, name, value)
            patcher.start()
            self._patchers.append(patcher)

        def closed_exec(dialog: Any, *args: Any, **kwargs: Any) -> int:
            """A window shown by the test closes immediately (as if the user pressed "Cancel")."""
            dialog.done(0)
            return 0

        patch(QMessageBox, "information", record("information", QMessageBox.StandardButton.Ok))
        patch(QMessageBox, "warning", record("warning", QMessageBox.StandardButton.Ok))
        patch(QMessageBox, "critical", record("critical", QMessageBox.StandardButton.Ok))
        patch(QMessageBox, "question",
              lambda parent=None, title="", text="", *a, **k: (
                  self.dialogs.append(("question", str(title), str(text))) or self.question_answer))
        patch(QMessageBox, "exec", lambda *a, **k: 0)
        patch(QFileDialog, "getExistingDirectory", lambda *a, **k: self.next_directory)
        patch(QFileDialog, "getOpenFileName", lambda *a, **k: ("", ""))
        patch(QDesktopServices, "openUrl", lambda *a, **k: True)
        patch(QMenu, "exec", lambda *a, **k: None)
        patch(QDialog, "exec", closed_exec)

        self.controller = AppController(self.paths, start_worker=True)
        self.controller.repo.set_setting(SETTING_REPLACED_FOLDER, str(self.root / "replaced-items"))
        self.controller.autostart_service = SimpleNamespace(
            is_supported=lambda: False, is_enabled=lambda: False,
            enable=lambda: None, disable=lambda: None,
        )
        self.controller.operation_finished.connect(self.results.append)
        self.controller.background_query_finished.connect(self.background.append)
        self.window = MainWindow(self.controller, self.paths)
        self.controller.main_window = self.window
        self.window.show()
        QApplication.processEvents()

    def tearDown(self) -> None:
        try:
            try:
                self.controller.shutdown()
            finally:
                try:
                    self.window.close()
                except Exception:
                    pass
                QApplication.processEvents()
                self._flush_widgets()
        finally:
            for patcher in reversed(self._patchers):
                patcher.stop()
            sys.excepthook = self._old_hook
            self._temp.cleanup()
        problems = list(self.hook_errors)
        bad_kinds = {"critical"} if self.allow_warnings else {"critical", "warning"}
        problems += [f"Unexpected {kind} window: {title} | {text}"
                     for kind, title, text in self.dialogs if kind in bad_kinds]
        if problems:
            self.fail("\n".join(problems))

    def _flush_widgets(self) -> None:
        # stops timers of windows left over from this test and really deletes them
        try:
            for widget in list(QApplication.allWidgets()):
                try:
                    for timer in widget.findChildren(QTimer):
                        timer.stop()
                    if isinstance(widget, QDialog):
                        widget.close()
                        widget.deleteLater()
                except RuntimeError:
                    pass
            QApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)
            QApplication.processEvents()
        except Exception:
            pass

    # ---- waiting -------------------------------------------------------------------------
    def wait(self, predicate, what: str, timeout: float | None = None) -> None:
        deadline = time.monotonic() + (timeout or self.TIMEOUT)
        while time.monotonic() < deadline:
            QApplication.processEvents()
            if predicate():
                return
            time.sleep(0.01)
        self.fail(f"Wait timed out: {what}. Windows: {self.dialogs}. Errors: {self.hook_errors}")

    def idle(self) -> None:
        self.wait(lambda: self.controller.active_operation_id is None and not self.window._ui_refresh_pending,
                  "the application became idle")

    def run_op(self, start) -> Any:
        """Starts an operation and waits for its result (OperationResult)."""
        self.idle()
        before = len(self.results)
        start()
        self.wait(lambda: len(self.results) > before, "the operation result")
        self.idle()
        return self.results[-1]

    # ---- data preparation -----------------------------------------------------------------
    def manual_policy(self) -> TriggerPolicy:
        return TriggerPolicy(
            on_change_enabled=False, change_debounce_seconds=DEFAULT_CHANGE_DEBOUNCE_SECONDS,
            min_auto_interval_minutes=DEFAULT_MIN_AUTO_INTERVAL_MINUTES, on_schedule_enabled=False,
            schedule_interval_minutes=DEFAULT_SCHEDULE_INTERVAL_MINUTES, quiet_hours_enabled=False,
            quiet_hours_start_local=None, quiet_hours_end_local=None, manual_allowed_quiet_hours=True)

    def create_plan(self, source: Path, name: str = "Release plan", mode: str = "direct",
                    retention: Any = None, keep: int = 30, rules_json: str | None = None) -> str:
        plan_id = self.controller.save_plan_with_policy(
            None, name, "", str(source), str(self.store_dir), keep, mode, self.manual_policy(), retention,
            None, rules_json)
        self.window.refresh()
        self.idle()
        return plan_id

    def backup(self, plan_id: str, force: bool = True) -> Any:
        result = self.run_op(lambda: self.controller.queue_backup(plan_id, force))
        self.assertTrue(result.success, f"{result.error_code}: {result.message}")
        return result

    def snapshots(self, plan_id: str) -> list[Any]:
        return self.controller.repo.available_snapshots(plan_id)

    def make_file_plan(self, versions: int = 1, name: str = "report.docx", **options: Any) -> tuple[str, Path, list[bytes]]:
        source = self.src_dir / name
        contents: list[bytes] = []
        plan_id = ""
        for number in range(1, versions + 1):
            data = (f"content of version {number} " * (20 + number)).encode("utf-8")
            source.write_bytes(data)
            contents.append(data)
            if not plan_id:
                plan_id = self.create_plan(source, **options)
            self.backup(plan_id)
        return plan_id, source, contents

    def make_folder_tree(self, name: str = "project") -> Path:
        folder = self.src_dir / name
        (folder / "docs" / "deep").mkdir(parents=True)
        (folder / "a.txt").write_text("alpha " * 50, encoding="utf-8")
        (folder / "docs" / "b.txt").write_text("beta " * 80, encoding="utf-8")
        (folder / "docs" / "deep" / "c.bin").write_bytes(bytes(range(256)) * 40)
        (folder / "unicode имя.txt").write_text("привет " * 30, encoding="utf-8")
        return folder

    def show_plan(self, plan_id: str) -> None:
        self.window.select_plan_by_id(plan_id)
        self.window.show_plan_detail(plan_id)
        QApplication.processEvents()
        self.idle()

    def table_numbers(self) -> list[int]:
        table = self.window.versions_table
        return [int(table.item(row, 1).text()) for row in range(table.rowCount())]

    def row_controls(self, row: int) -> list[Any]:
        holder = self.window.versions_table.cellWidget(row, 8)
        controls: list[Any] = []
        for button in holder.findChildren(QPushButton):
            controls.append(button)
            menu = button.menu()
            if menu is not None:
                controls.extend(action for action in menu.actions() if not action.isSeparator())
        return controls

    def click_row_control(self, row: int, key: str) -> None:
        wanted = self.controller.i18n.tr(key)
        for control in self.row_controls(row):
            if control.text() == wanted:
                if hasattr(control, "trigger"):
                    control.trigger()
                else:
                    control.click()
                return
        self.fail(f"Row {row} has no button '{wanted}' ({key}). Available: {[c.text() for c in self.row_controls(row)]}")

    def click_detail_button(self, key: str) -> None:
        wanted = self.controller.i18n.tr(key)
        for button in self.window.detail_view.findChildren(QPushButton):
            if button.text() == wanted and button.isEnabled():
                button.click()
                return
        self.fail(f"The plan page has no button '{wanted}' ({key})")

    def fill_and_save_editor(self, source: Path, first_backup: bool) -> Any:
        def fake_exec(editor: Any) -> Any:
            editor.source_edit.setText(str(source))
            editor.storage_edit.setText(str(self.store_dir))
            editor.save(first_backup)
            return QDialog.DialogCode.Accepted
        return patch_object(PlanEditor, "exec", fake_exec)


# =============================================================================================
class PlanCreationTests(RealAppCase):
    def test_new_plan_from_window_makes_first_version_without_error_dialogs(self) -> None:
        """Creating a plan with the "Create and run" button: the first version appears, no error windows"""
        source = self.src_dir / "first.docx"
        source.write_bytes(b"first document " * 100)
        with self.fill_and_save_editor(source, True):
            self.window.new_plan()
        plan_id = self.controller.repo.plan_summaries()[0].id
        self.wait(lambda: len(self.snapshots(plan_id)) == 1, "the plan's first version")
        self.idle()
        self.show_plan(plan_id)
        self.assertEqual(self.table_numbers(), [1])

    def test_new_plan_without_first_backup_creates_no_version(self) -> None:
        """Creating a plan with the "Create" button without running: no versions"""
        source = self.src_dir / "later.txt"
        source.write_text("later", encoding="utf-8")
        with self.fill_and_save_editor(source, False):
            self.window.new_plan()
        self.idle()
        summaries = self.controller.repo.plan_summaries()
        self.assertEqual(len(summaries), 1)
        self.assertEqual(self.snapshots(summaries[0].id), [])

    def test_default_policy_of_a_new_plan_keeps_every_version(self) -> None:
        """A plan with default settings: five versions in a row on one day all stay"""
        source = self.src_dir / "diary.txt"
        source.write_text("day 0", encoding="utf-8")
        with self.fill_and_save_editor(source, False):
            self.window.new_plan()
        plan_id = self.controller.repo.plan_summaries()[0].id
        for number in range(1, 6):
            source.write_text("day entry " * number, encoding="utf-8")
            self.backup(plan_id)
        self.assertEqual(len(self.snapshots(plan_id)), 5)
        self.show_plan(plan_id)
        self.assertEqual(self.table_numbers(), [5, 4, 3, 2, 1])

    def test_folder_plan_and_zip_plan_can_be_created_from_controller(self) -> None:
        """Plans for a folder: "folder" mode and ZIP mode are created and make a first version"""
        for mode in ("direct", "zip"):
            folder = self.make_folder_tree(f"folder-{mode}")
            plan_id = self.create_plan(folder, name=f"folder-{mode}", mode=mode)
            self.backup(plan_id)
            self.assertEqual(len(self.snapshots(plan_id)), 1, mode)


class VersionListTests(RealAppCase):
    def test_every_version_is_listed_in_count_mode(self) -> None:
        """Versions table: "last N" mode, four versions give four rows in descending order of number"""
        plan_id, _, _ = self.make_file_plan(4)
        self.show_plan(plan_id)
        self.assertEqual(self.table_numbers(), [4, 3, 2, 1])

    def test_every_version_is_listed_in_time_mode(self) -> None:
        """Versions table: "by time" mode, four versions in a day are all visible"""
        plan_id, _, _ = self.make_file_plan(4, retention=RetentionPolicy("time", 30, 7, 4, 6))
        self.show_plan(plan_id)
        self.assertEqual(self.table_numbers(), [4, 3, 2, 1])

    def test_new_version_is_added_to_an_open_table(self) -> None:
        """An open table updates itself after a new version (the row is not replaced)"""
        plan_id, source, _ = self.make_file_plan(2)
        self.show_plan(plan_id)
        self.assertEqual(self.table_numbers(), [2, 1])
        source.write_bytes(b"third version " * 200)
        self.backup(plan_id)
        self.wait(lambda: self.window.versions_table.rowCount() == 3, "the third row in the table")
        self.assertEqual(self.table_numbers(), [3, 2, 1])


class BackupTests(RealAppCase):
    def test_unchanged_file_is_not_saved_again_without_force(self) -> None:
        """A repeat copy of an unchanged file without "forced" does not create a version"""
        plan_id, _, _ = self.make_file_plan(1)
        result = self.run_op(lambda: self.controller.queue_backup(plan_id, False))
        self.assertTrue(result.success)
        self.assertEqual(len(self.snapshots(plan_id)), 1)

    def test_force_creates_a_version_even_without_changes(self) -> None:
        """"Create version now" (forced) creates a version even when the file is unchanged"""
        plan_id, _, _ = self.make_file_plan(1)
        self.backup(plan_id, True)
        self.assertEqual(len(self.snapshots(plan_id)), 2)

    def test_word_style_atomic_save_is_accepted_without_confirmation(self) -> None:
        """A file saved "like Word" (temporary file + replace): the copy is made without confirmations"""
        plan_id, source, _ = self.make_file_plan(1)
        for number in range(3):
            temp = self.src_dir / f"~WRD{number:04d}.tmp"
            temp.write_bytes(f"edited {number} ".encode() * 300)
            os.replace(temp, source)
            self.backup(plan_id)
        self.assertEqual(len(self.snapshots(plan_id)), 4)

    def test_backup_flushes_files_to_disk_before_publishing(self) -> None:
        """A version is flushed to disk (fsync) before publication"""
        source = self.src_dir / "durable.txt"
        source.write_text("payload " * 100, encoding="utf-8")
        plan_id = self.create_plan(source)
        with patch_object(os, "fsync", wraps=os.fsync) as synced:
            self.backup(plan_id)
        self.assertGreaterEqual(synced.call_count, 3)

    def test_source_is_never_modified_by_backup(self) -> None:
        """Copying does not change the source files (same hashes and modification times)"""
        folder = self.make_folder_tree()
        before = tree_hashes(folder)
        mtimes = {p: p.stat().st_mtime_ns for p in folder.rglob("*") if p.is_file()}
        plan_id = self.create_plan(folder)
        self.backup(plan_id)
        self.assertEqual(tree_hashes(folder), before)
        self.assertEqual({p: p.stat().st_mtime_ns for p in folder.rglob("*") if p.is_file()}, mtimes)

    def test_backup_buttons_on_plan_page(self) -> None:
        """The "Create copy now" button always creates a version, even when nothing changed"""
        plan_id, _, _ = self.make_file_plan(1)
        self.show_plan(plan_id)
        before = len(self.results)
        self.click_detail_button("home.backup_now")
        self.wait(lambda: len(self.results) > before, "the result of the backup button")
        self.idle()
        self.assertEqual(len(self.snapshots(plan_id)), 2)
        self.assertTrue((self.results[-1].result_data or {}).get("unchanged"))


class RestoreTests(RealAppCase):
    def test_restore_button_replaces_the_file_and_keeps_the_previous_one(self) -> None:
        """The "Restore" button: the version becomes the current file, the previous content is kept, labelled"""
        plan_id, source, contents = self.make_file_plan(3)
        self.show_plan(plan_id)
        current = source.read_bytes()
        result = self.run_op(lambda: self.click_row_control(2, "snapshot.restore"))
        self.assertTrue(result.success, f"{result.error_code}: {result.message}")
        self.assertEqual(source.read_bytes(), contents[0])
        kept = [p for p in (self.root / "replaced-items").rglob("*") if p.is_file()]
        self.assertEqual(len(kept), 1, kept)
        self.assertEqual(kept[0].read_bytes(), current)
        self.assertIn("(replaced ", kept[0].name)
        self.assertEqual([p for p in self.src_dir.iterdir() if "restored" in p.name], [])

    def test_restore_as_copy_restores_exact_content_next_to_source(self) -> None:
        """"Restore as a copy": the old version returns next to the file, the original file is intact"""
        plan_id, source, contents = self.make_file_plan(3)
        self.show_plan(plan_id)
        before = file_sha256(source)
        result = self.run_op(lambda: self.click_row_control(2, "snapshot.restore_copy"))
        self.assertTrue(result.success, f"{result.error_code}: {result.message}")
        restored = [p for p in self.src_dir.iterdir() if "restored" in p.name]
        self.assertEqual(len(restored), 1, [p.name for p in self.src_dir.iterdir()])
        self.assertEqual(restored[0].read_bytes(), contents[0])
        self.assertEqual(file_sha256(source), before)

    def test_restore_to_chosen_directory(self) -> None:
        """"Restore to...": the chosen folder gets an exact copy of the version"""
        plan_id, _, contents = self.make_file_plan(2)
        self.show_plan(plan_id)
        target = self.root / "chosen"
        target.mkdir()
        self.next_directory = str(target)
        result = self.run_op(lambda: self.click_row_control(1, "snapshot.restore_to"))
        self.assertTrue(result.success, f"{result.error_code}: {result.message}")
        found = [p for p in target.rglob("*") if p.is_file() and p.read_bytes() == contents[0]]
        self.assertEqual(len(found), 1, [str(p) for p in target.rglob("*")])

    def test_restore_to_directory_for_folder_plan_is_byte_identical(self) -> None:
        """A whole folder (normal mode and ZIP): the restored tree matches by hashes"""
        for mode in ("direct", "zip"):
            with self.subTest(mode=mode):
                folder = self.make_folder_tree(f"tree-{mode}")
                expected = tree_hashes(folder)
                plan_id = self.create_plan(folder, name=f"tree-{mode}", mode=mode)
                self.backup(plan_id)
                target = self.root / f"out-{mode}"
                target.mkdir()
                snapshot = self.snapshots(plan_id)[0]
                result = self.run_op(lambda: self.controller.queue_restore_to_directory(snapshot.id, str(target)))
                self.assertTrue(result.success, f"{result.error_code}: {result.message}")
                roots = list(target.rglob("a.txt"))
                self.assertEqual(len(roots), 1, [str(p) for p in target.rglob("*")])
                self.assertEqual(tree_hashes(roots[0].parent), expected)

    def test_restore_selected_files_only(self) -> None:
        """Restoring selected files: only they appear"""
        folder = self.make_folder_tree()
        plan_id = self.create_plan(folder)
        self.backup(plan_id)
        snapshot = self.snapshots(plan_id)[0]
        target = self.root / "picked"
        target.mkdir()
        result = self.run_op(lambda: self.controller.queue_restore_selected_files(
            snapshot.id, ["docs/b.txt"], str(target)))
        self.assertTrue(result.success, f"{result.error_code}: {result.message}")
        names = sorted(p.name for p in target.rglob("*") if p.is_file())
        self.assertEqual(names, ["b.txt"])

    def test_restore_selected_files_through_the_dialog(self) -> None:
        """The "Select files" window: shows all files of the version, the selected file is restored"""
        folder = self.make_folder_tree()
        plan_id = self.create_plan(folder)
        self.backup(plan_id)
        snapshot = self.snapshots(plan_id)[0]
        target = self.root / "picked-ui"
        target.mkdir()
        seen: dict[str, int] = {}

        def fake_exec(dialog: Any) -> Any:
            seen["rows"] = dialog.files_list.rowCount()
            dialog.selected_relative_paths = ["docs/b.txt"]
            return QDialog.DialogCode.Accepted

        self.idle()
        before = len(self.results)
        with patch_object(RestoreSelectedFilesDialog, "exec", fake_exec):
            self.window.restore_selected_files(snapshot.id, destination=str(target))
            self.wait(lambda: len(self.results) > before, "the result of restoring selected files")
        self.idle()
        self.assertEqual(seen.get("rows"), 4)
        self.assertTrue(self.results[-1].success, f"{self.results[-1].error_code}: {self.results[-1].message}")
        self.assertEqual(sorted(p.name for p in target.rglob("*") if p.is_file()), ["b.txt"])

    def test_replace_original_file_keeps_previous_copy_and_later_backups_work(self) -> None:
        """"Replace the original file": the file is returned to the version, the previous one is kept, copying works afterwards"""
        plan_id, source, contents = self.make_file_plan(3)
        oldest = self.snapshots(plan_id)[-1]
        current = source.read_bytes()
        result = self.run_op(lambda: self.controller.queue_replace_original_file(oldest.id))
        self.assertTrue(result.success, f"{result.error_code}: {result.message}")
        self.assertEqual(source.read_bytes(), contents[0])
        kept = [p for p in (self.root / "replaced-items").rglob("*") if p.is_file()]
        self.assertEqual(len(kept), 1, "the previous version of the file was not saved before the replacement")
        self.assertEqual(kept[0].read_bytes(), current)
        self.backup(plan_id)
        self.assertEqual(len(self.snapshots(plan_id)), 4)


class VersionActionTests(RealAppCase):
    def test_verify_marks_the_version_as_passed(self) -> None:
        """The "Verify" item: the version gets the "verified" mark"""
        plan_id, _, _ = self.make_file_plan(2)
        self.show_plan(plan_id)
        snapshot = self.snapshots(plan_id)[0]
        result = self.run_op(lambda: self.click_row_control(0, "snapshot.verify"))
        self.assertTrue(result.success, f"{result.error_code}: {result.message}")
        self.assertEqual(self.controller.repo.snapshot(snapshot.id).verification_state, "passed")

    def test_verify_all_button(self) -> None:
        """The "Verify all versions" button"""
        plan_id, _, _ = self.make_file_plan(1)
        self.show_plan(plan_id)
        snapshot = self.snapshots(plan_id)[0]
        before = len(self.results)
        self.click_detail_button("action.verify_all")
        self.wait(lambda: len(self.results) > before, "the verification result")
        self.idle()
        self.assertTrue(self.results[-1].success)
        self.assertEqual(self.controller.repo.snapshot(snapshot.id).verification_state, "passed")

    def test_corrupted_artifact_is_detected_by_verify(self) -> None:
        """Tampering with a file in the storage is detected by the version check"""
        self.allow_warnings = True
        plan_id, _, _ = self.make_file_plan(1)
        snapshot = self.snapshots(plan_id)[0]
        stored = [p for p in self.store_dir.rglob("report.docx") if p.is_file()]
        self.assertEqual(len(stored), 1, [str(p) for p in self.store_dir.rglob("*")])
        os.chmod(stored[0], 0o666)
        stored[0].write_bytes(b"tampered")
        result = self.run_op(lambda: self.controller.queue_verify(snapshot.id))
        self.assertFalse(result.success)
        self.assertNotEqual(self.controller.repo.snapshot(snapshot.id).verification_state, "passed")

    def test_pin_and_unpin_from_the_menu(self) -> None:
        """The "Pin / Unpin" items change the version mark"""
        plan_id, _, _ = self.make_file_plan(2)
        self.show_plan(plan_id)
        target = self.snapshots(plan_id)[1]
        self.click_row_control(1, "snapshot.pin")
        self.idle()
        self.assertTrue(self.controller.repo.snapshot(target.id).pinned)
        self.show_plan(plan_id)
        self.click_row_control(1, "snapshot.unpin")
        self.idle()
        self.assertFalse(self.controller.repo.snapshot(target.id).pinned)

    def test_delete_selected_old_versions_keeps_the_latest(self) -> None:
        """Selecting versions with check boxes and "Delete": old ones are deleted, the latest stays"""
        plan_id, _, _ = self.make_file_plan(3)
        self.show_plan(plan_id)
        table = self.window.versions_table
        for row in (1, 2):
            table.cellWidget(row, 0).findChild(QCheckBox).setChecked(True)
        before = len(self.results)
        self.window.delete_selected()
        self.wait(lambda: len(self.results) > before, "the deletion result")
        self.idle()
        self.assertEqual([s.sequence_no for s in self.snapshots(plan_id)], [3])

    def test_last_version_cannot_be_deleted(self) -> None:
        """The only (latest) version cannot be deleted"""
        self.allow_warnings = True
        plan_id, _, _ = self.make_file_plan(1)
        snapshot = self.snapshots(plan_id)[0]
        try:
            result = self.run_op(lambda: self.controller.queue_delete([snapshot.id]))
            self.assertFalse(result.success)
        except AppError:
            pass
        self.assertEqual(len(self.snapshots(plan_id)), 1)

    def test_pinned_version_is_not_deleted(self) -> None:
        """A pinned version cannot be deleted"""
        self.allow_warnings = True
        plan_id, _, _ = self.make_file_plan(2)
        old = self.snapshots(plan_id)[1]
        self.controller.set_pin(old.id, True)
        try:
            result = self.run_op(lambda: self.controller.queue_delete([old.id]))
            self.assertFalse(result.success)
        except AppError:
            pass
        self.assertEqual(len(self.snapshots(plan_id)), 2)

    def test_test_restore_from_the_menu(self) -> None:
        """The "Test restore" item finishes successfully"""
        plan_id, _, _ = self.make_file_plan(1)
        self.show_plan(plan_id)
        result = self.run_op(lambda: self.click_row_control(0, "recovery.test_button"))
        self.assertTrue(result.success, f"{result.error_code}: {result.message}")


class PlanLifecycleTests(RealAppCase):
    def test_archive_button_stops_new_versions(self) -> None:
        """The "Archive" button: the plan is archived, no new versions are created"""
        self.allow_warnings = True
        plan_id, _, _ = self.make_file_plan(1)
        self.show_plan(plan_id)
        self.click_detail_button("action.archive")
        self.idle()
        self.assertEqual(self.controller.repo.plan_details(plan_id).state, PlanState.ARCHIVED.value)
        refused = False
        try:
            result = self.run_op(lambda: self.controller.queue_backup(plan_id, True))
            refused = not result.success
        except AppError:
            refused = True
        self.assertTrue(refused, "an archived plan created a version")
        self.assertEqual(len(self.snapshots(plan_id)), 1)

    def test_delete_plan_data_removes_storage_but_never_the_source(self) -> None:
        """Deleting a plan and its data: the storage is cleaned, the source file stays in place"""
        plan_id, source, contents = self.make_file_plan(2)
        preview = self.controller.plan_deletion_preview(plan_id)
        result = self.run_op(lambda: self.controller.queue_delete_plan_data(plan_id, preview.token, False))
        self.assertTrue(result.success, f"{result.error_code}: {result.message}")
        self.assertEqual(source.read_bytes(), contents[-1])
        self.assertEqual([s.id for s in self.controller.repo.plan_summaries()], [])
        leftovers = [p for p in self.store_dir.rglob("report.docx") if p.is_file()]
        self.assertEqual(leftovers, [])

    def test_retention_count_mode_removes_only_the_oldest(self) -> None:
        """Keep 2 versions: after four copies the last two remain"""
        plan_id, _, _ = self.make_file_plan(4, keep=2)
        self.assertEqual(sorted(s.sequence_no for s in self.snapshots(plan_id)), [3, 4])

    def test_retention_time_mode_keeps_the_newest_versions(self) -> None:
        """By time, keep 3: after five copies in a day the last three remain"""
        plan_id, _, _ = self.make_file_plan(5, retention=RetentionPolicy("time", 3, 7, 4, 6), keep=3)
        self.assertEqual(sorted(s.sequence_no for s in self.snapshots(plan_id)), [3, 4, 5])

    def test_database_check_operation(self) -> None:
        """The database check finishes successfully"""
        self.idle()
        before = len(self.background)
        self.controller.queue_database_check()
        self.wait(lambda: len(self.background) > before, "the database check result")
        self.assertTrue(self.background[-1].success, self.background[-1].message)


class SettingsAndLanguageTests(RealAppCase):
    def test_settings_dialog_saves_every_switch(self) -> None:
        """The settings window: switches are saved to the database and take effect"""
        dialog = SettingsDialog(self.controller, self.paths, self.window)
        try:
            dialog.close_to_tray_check.setChecked(False)
            dialog.start_minimized_check.setChecked(False)
            dialog.notifications_enabled_check.setChecked(False)
            dialog.save()
            QApplication.processEvents()
            self.assertFalse(self.window.close_to_tray_enabled())
            self.assertFalse(self.controller.repo.get_bool_setting(SETTING_CLOSE_TO_TRAY, True))
        finally:
            dialog.deleteLater()

    def test_every_interface_language_applies_without_errors(self) -> None:
        """Switching to each of the 7 languages: the window rebuilds without errors"""
        original = self.controller.i18n.language
        try:
            for code in [item.value for item in Language]:
                dialog = SettingsDialog(self.controller, self.paths, self.window)
                try:
                    dialog.language_combo.setCurrentIndex(max(0, dialog.language_combo.findData(code)))
                    dialog.save()
                    QApplication.processEvents()
                    self.assertEqual(self.controller.i18n.language, code)
                    self.assertTrue(self.window.windowTitle())
                finally:
                    dialog.deleteLater()
        finally:
            self.controller.i18n.set_language(original)
            self.window.apply_language()
            QApplication.setLayoutDirection(Qt.LayoutDirection.LeftToRight)

    def test_support_resources_are_intact(self) -> None:
        """The support window files (QR codes, photos) are in place and unchanged"""
        try:
            from amvibackup_support import check_support_resources
        except ImportError:
            check_support_resources = globals().get("check_support_resources")
        if check_support_resources is None:
            self.skipTest("the support module is not importable here")
        self.assertEqual(check_support_resources(), [])


class TrayAndExitTests(RealAppCase):
    def test_closing_to_tray_hides_the_window_and_explicit_exit_ends_the_program(self) -> None:
        """Exit from a hidden window after startup queries finish requests application quit."""
        self.idle()
        self.assertIsNone(self.controller.active_operation_id)
        hidden: list[bool] = []
        self.window.tray_runtime = SimpleNamespace(
            tray=object(), hide_window=lambda: (hidden.append(True), self.window.hide()),
            stop=lambda: None, exit_action=None)
        self.controller.repo.set_setting(SETTING_CLOSE_TO_TRAY, True)
        self.window.close()
        QApplication.processEvents()
        self.assertTrue(hidden)
        self.assertFalse(self.window.isVisible())
        self.assertFalse(self.controller._shutdown_requested)
        self.idle()
        self.assertIsNone(self.controller.active_operation_id)
        with patch_object(self.window, "_schedule_application_quit") as quit_call:
            self.window.request_explicit_exit()
            self.wait(lambda: self.controller._shutdown_completed, "shutdown completion")
            self.wait(lambda: quit_call.called, "quit request for the hidden window")
            self.assertFalse(self.window.isVisible())
        self.window.show()

    def test_second_launch_of_another_version_is_reported(self) -> None:
        """Second launch of another version: a clear warning with the version numbers"""
        text = other_version_message("20.0.0.0-beta")
        self.assertIn("20.0.0.0-beta", text)
        self.assertIn(APP_VERSION, text)


class ButtonSweepTests(RealAppCase):
    """Clicks EVERY available button and checks that there are no unhandled exceptions."""

    allow_warnings = True
    SKIP_KEYS = ("tray.exit", "settings.uninstall_button")

    def idle_quietly(self) -> None:
        deadline = time.monotonic() + 20.0
        while time.monotonic() < deadline:
            QApplication.processEvents()
            if self.controller.active_operation_id is None and not self.window._ui_refresh_pending:
                return
            time.sleep(0.01)

    def sweep(self, root: Any, label: str) -> int:
        skip_texts = {self.controller.i18n.tr(key) for key in self.SKIP_KEYS if self.controller.i18n.has_key(key)}
        clicked = 0
        self.question_answer = QMessageBox.StandardButton.No
        for button in list(root.findChildren(QPushButton)):
            try:
                if not button.isEnabled() or not button.isVisibleTo(root) or button.menu() is not None:
                    continue
                if button.text() in skip_texts:
                    continue
                title = button.text()
                before = len(self.hook_errors)
                button.click()
            except RuntimeError:
                continue
            QApplication.processEvents()
            self.idle_quietly()
            self.assertEqual(self.hook_errors[before:], [], f"{label}: exception after clicking the button '{title}'")
            clicked += 1
        return clicked

    def test_main_window_without_plans(self) -> None:
        """All buttons of the main window without plans"""
        self.assertGreater(self.sweep(self.window, "empty window"), 0)

    def test_main_window_with_plan_and_versions(self) -> None:
        """All buttons of the plan page with versions (dangerous confirmations are declined)"""
        plan_id, source, contents = self.make_file_plan(3)
        self.show_plan(plan_id)
        self.assertGreater(self.sweep(self.window.detail_view, "plan page"), 0)
        self.assertGreaterEqual(len(self.snapshots(plan_id)), 3)
        self.assertEqual(source.read_bytes(), contents[-1])

    def test_all_dialogs(self) -> None:
        """All buttons of the windows: settings, health center, help, plan editor"""
        plan_id, _, _ = self.make_file_plan(1)
        details = self.controller.repo.plan_details(plan_id)
        dialogs = [
            SettingsDialog(self.controller, self.paths, self.window),
            HealthCenterDialog(self.controller, self.window),
            HelpDialog(self.controller, self.window),
            PlanEditor(self.controller, None, self.window),
            PlanEditor(self.controller, details, self.window),
        ]
        total = 0
        for dialog in dialogs:
            try:
                dialog.show()
                QApplication.processEvents()
                total += self.sweep(dialog, type(dialog).__name__)
            finally:
                dialog.close()
                dialog.deleteLater()
        self.assertGreater(total, 5)


def lock_exclusively(path: Path):
    """Windows only: opens the file with share mode 0, so every other program (and the copy) is refused."""
    from ctypes import wintypes
    import ctypes
    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel32.CreateFileW.argtypes = [wintypes.LPCWSTR, wintypes.DWORD, wintypes.DWORD, wintypes.LPVOID,
                                     wintypes.DWORD, wintypes.DWORD, wintypes.HANDLE]
    kernel32.CreateFileW.restype = wintypes.HANDLE
    kernel32.CloseHandle.argtypes = [wintypes.HANDLE]
    handle = kernel32.CreateFileW(str(path), 0x80000000, 0, None, 3, 0x80, None)
    if handle in (None, ctypes.c_void_p(-1).value):
        raise OSError(ctypes.get_last_error(), "could not lock the test file")
    return lambda: kernel32.CloseHandle(handle)


class RulesAndEconomyTests(RealAppCase):
    """22.8 / 22.9: selection rules, locked files and economy mode with the real background thread."""

    allow_warnings = True

    def data_roots(self) -> list[Path]:
        return sorted(p for p in self.store_dir.rglob("data") if p.is_dir() and p.parent.name.startswith("v"))

    @staticmethod
    def stored_files(root: Path) -> set[str]:
        return {p.relative_to(root).as_posix() for p in root.rglob("*") if p.is_file()}

    def test_selection_rules_leave_out_files_in_the_real_worker(self) -> None:
        """Selection rules: temporary files, folders and *.iso stay out of the copy"""
        folder = self.src_dir / "rules-project"
        (folder / "docs").mkdir(parents=True)
        (folder / "node_modules" / "pkg").mkdir(parents=True)
        (folder / "docs" / "readme.txt").write_text("docs", encoding="utf-8")
        (folder / "main.py").write_text("print(1)", encoding="utf-8")
        (folder / "keep.tmp").write_text("keep", encoding="utf-8")
        (folder / "a.tmp").write_text("temp", encoding="utf-8")
        (folder / "build.iso").write_bytes(b"iso" * 1000)
        (folder / "node_modules" / "pkg" / "index.js").write_text("js", encoding="utf-8")
        rules = SourceRules.from_text("node_modules/\n*.iso\n!keep.tmp", True, False, True).to_json()
        plan_id = self.create_plan(folder, name="rules", rules_json=rules)
        self.backup(plan_id)
        roots = self.data_roots()
        self.assertEqual(len(roots), 1, [str(p) for p in self.store_dir.rglob("*")])
        self.assertEqual(self.stored_files(roots[0]), {"docs/readme.txt", "main.py", "keep.tmp"})

    def test_economy_mode_links_unchanged_files_and_versions_verify(self) -> None:
        """Economy mode: the second version links unchanged files, both versions pass verification"""
        folder = self.src_dir / "eco-project"
        (folder / "sub").mkdir(parents=True)
        (folder / "big.bin").write_bytes(os.urandom(300_000))
        (folder / "small.txt").write_text("one", encoding="utf-8")
        (folder / "sub" / "deep.txt").write_text("deep", encoding="utf-8")
        plan_id = self.create_plan(folder, name="eco", rules_json=SourceRules(economy=True).to_json())
        self.backup(plan_id)
        small = folder / "small.txt"
        small.write_text("two, longer", encoding="utf-8")
        info = small.stat()
        os.utime(small, ns=(info.st_atime_ns, info.st_mtime_ns + 5_000_000_000))
        result = self.backup(plan_id, False)
        roots = self.data_roots()
        self.assertEqual(len(roots), 2, [str(p) for p in self.store_dir.rglob("*")])
        if not os.path.samefile(roots[0] / "big.bin", roots[1] / "big.bin"):
            self.skipTest("hard links are not available on the test disk")
        self.assertEqual((result.result_data or {}).get("economy_linked_files"), 2)
        self.assertEqual(roots[1].joinpath("small.txt").read_text(encoding="utf-8"), "two, longer")
        self.assertEqual(roots[0].joinpath("small.txt").read_text(encoding="utf-8"), "one")
        for snapshot in list(self.snapshots(plan_id)):
            verified = self.run_op(lambda item=snapshot: self.controller.queue_verify(item.id))
            self.assertTrue(verified.success, f"{verified.error_code}: {verified.message}")
        self.show_plan(plan_id)
        self.assertEqual(self.table_numbers(), [2, 1])

    def test_plan_editor_shows_economy_mode_of_a_saved_plan(self) -> None:
        """The plan editor: the economy check box is on for an economy plan and off after switching to ZIP"""
        folder = self.make_folder_tree("eco-editor")
        plan_id = self.create_plan(folder, name="eco editor", rules_json=SourceRules(economy=True).to_json())
        details = self.controller.repo.plan_details(plan_id)
        editor = PlanEditor(self.controller, details, self.window)
        try:
            self.assertTrue(editor.rules_economy_check.isChecked())
            self.assertTrue(editor.rules_economy_check.isEnabled())
            self.assertTrue(SourceRules.from_json(editor._rules_json_for_save()).economy)
        finally:
            editor.close()
            editor.deleteLater()

    def test_locked_file_is_skipped_and_the_warning_clears(self) -> None:
        """A locked file (Windows only): the version is incomplete with a warning, the next copy is complete"""
        if os.name != "nt":
            self.skipTest("file locks with share mode 0 exist only on Windows")
        folder = self.src_dir / "busy-project"
        folder.mkdir()
        locked = folder / "locked.txt"
        locked.write_text("locked", encoding="utf-8")
        (folder / "normal.txt").write_text("normal", encoding="utf-8")
        plan_id = self.create_plan(folder, name="busy", rules_json=SourceRules(skip_locked=True).to_json())
        unlock = lock_exclusively(locked)
        try:
            result = self.backup(plan_id, True)
        finally:
            unlock()
        self.assertEqual((result.result_data or {}).get("skipped_files"), 1)
        issues = self.controller.repo.list_active_issues(plan_id)
        self.assertTrue(any(item.code == "BACKUP_FILES_SKIPPED" for item in issues), [item.code for item in issues])
        roots = self.data_roots()
        self.assertEqual(self.stored_files(roots[0]), {"normal.txt"})
        self.show_plan(plan_id)
        self.backup(plan_id, True)
        issues = self.controller.repo.list_active_issues(plan_id)
        self.assertFalse(any(item.code == "BACKUP_FILES_SKIPPED" for item in issues))
        self.assertEqual(self.stored_files(self.data_roots()[-1]), {"locked.txt", "normal.txt"})

    def test_license_and_economy_texts_are_visible_in_every_language(self) -> None:
        """Every interface language: the licence text says MIT and the economy check box has its own text"""
        english = TRANSLATIONS["en"]
        for code in [item.value for item in Language]:
            with self.subTest(language=code):
                self.assertIn("MIT", TRANSLATIONS[code]["license.summary"])
                self.assertNotIn("PolyForm", TRANSLATIONS[code]["license.summary"])
                if code != "en":
                    self.assertNotEqual(TRANSLATIONS[code]["rules.economy"], english["rules.economy"])




# =============================================================================================
#                      Additional scenarios for the installed program (e2e)
# =============================================================================================
class InstalledProgramTests(Case):
    """The installed files themselves (the temporary data folders are not needed here)."""

    def test_program_version_is_the_expected_one(self) -> None:
        """The program reports the expected version"""
        self.assertEqual(APP_VERSION, os.environ.get("AMVI_EXPECT_VERSION", "1.0"))

    def test_dictionary_is_complete_in_every_language(self) -> None:
        """The interface dictionary: every language has every text with the same placeholders"""
        self.assertEqual(LANGUAGE_DATA.validate(), [])
        self.assertEqual(len([item.value for item in Language]), 7)

    def test_installed_layout_and_uninstaller(self) -> None:
        """Installed folder: program, uninstaller, license and the author's text file are in place"""
        folder = installed_app_dir()
        if folder is None:
            self.skipTest("started from source, not from an installed program")
        self.assertTrue(Path(sys.executable).is_file(), str(sys.executable))
        uninstaller = find_uninstaller(folder)
        self.assertTrue(uninstaller is not None and Path(uninstaller).is_file(), f"no unins000.exe in {folder}")
        names = {p.name.lower() for p in folder.rglob("*") if p.is_file()}
        if not any(name.startswith("license") for name in names):
            self.warn("no LICENSE file was found in the installed folder")
        if not any(name.startswith("00_please_read") for name in names):
            self.warn("00_PLEASE_READ_author_needs_help.txt was not found in the installed folder")
        if not any("third_party" in name for name in names):
            self.warn("THIRD_PARTY_NOTICES was not found in the installed folder")

    def test_language_dictionary_is_loaded_from_the_installed_folder(self) -> None:
        """The dictionary file amvibackup_languages.py is reachable from the installed program"""
        finder = getattr(APP, "_language_file_candidates", None)
        if finder is not None:
            candidates = finder()
            self.assertTrue(any(Path(item).is_file() for item in candidates), [str(item) for item in candidates])
        self.assertGreater(len(TRANSLATIONS), 6)


class FirstStartAndTwoKindsOfPlansTests(RealAppCase):
    def test_first_start_with_empty_data_shows_the_empty_screen(self) -> None:
        """First start on an empty data folder: no plans, the "create the first plan" screen, a healthy database"""
        self.assertEqual(self.controller.repo.plan_summaries(), [])
        current = self.window.stack.currentWidget()
        self.assertTrue(current is self.window.empty_view or current is getattr(self.window, "overview_view", None),
                        "the main window did not show the start screen")
        self.assertTrue(Path(self.paths.db_path).is_file())
        self.assertTrue(Path(self.paths.log_path).parent.is_dir())

    def test_file_plan_and_folder_plan_work_side_by_side(self) -> None:
        """Two kinds of plans: a file plan (through the window) and a folder plan; both make versions and show them"""
        source = self.src_dir / "contract.docx"
        source.write_bytes(b"contract text " * 200)
        with self.fill_and_save_editor(source, True):
            self.window.new_plan()
        file_plan = self.controller.repo.plan_summaries()[0].id
        self.wait(lambda: len(self.snapshots(file_plan)) == 1, "the first version of the file plan")
        folder = self.make_folder_tree("side-by-side")
        folder_plan = self.create_plan(folder, name="folder plan")
        self.backup(folder_plan)
        summaries = self.controller.repo.plan_summaries()
        self.assertEqual(len(summaries), 2)
        kinds = sorted(self.controller.repo.plan_details(item.id).source_kind for item in summaries)
        self.assertEqual(kinds, ["file", "folder"])
        for plan_id in (file_plan, folder_plan):
            self.show_plan(plan_id)
            self.assertEqual(self.table_numbers(), [1])

    def test_file_plan_in_zip_mode_restores_the_exact_file(self) -> None:
        """A file plan in ZIP mode: the saved version restores byte for byte"""
        plan_id, source, contents = self.make_file_plan(2, name="zipped.bin", mode="zip")
        snapshot = self.snapshots(plan_id)[-1]
        target = self.root / "zip-out"
        target.mkdir()
        result = self.run_op(lambda: self.controller.queue_restore_to_directory(snapshot.id, str(target)))
        self.assertTrue(result.success, f"{result.error_code}: {result.message}")
        found = [p for p in target.rglob("*") if p.is_file()]
        self.assertEqual([p.read_bytes() for p in found], [contents[0]])

    def test_restore_when_the_original_file_was_deleted(self) -> None:
        """The original file is deleted: a new copy fails politely, the old version can still be restored"""
        self.allow_warnings = True
        plan_id, source, contents = self.make_file_plan(2, name="vanishing.txt")
        source.unlink()
        refused = False
        try:
            result = self.run_op(lambda: self.controller.queue_backup(plan_id, True))
            refused = not result.success
        except AppError:
            refused = True
        self.assertTrue(refused, "a version was created from a file that does not exist")
        snapshot = self.snapshots(plan_id)[0]
        result = self.run_op(lambda: self.controller.queue_restore(snapshot.id))
        self.assertTrue(result.success, f"{result.error_code}: {result.message}")
        restored = [p for p in self.src_dir.iterdir() if "restored" in p.name]
        self.assertEqual(len(restored), 1, [p.name for p in self.src_dir.iterdir()])
        self.assertEqual(restored[0].read_bytes(), contents[-1])

    def test_many_versions_and_a_large_file(self) -> None:
        """A 12 MB file and ten versions: versions are created, verified and restored exactly"""
        source = self.src_dir / "large.bin"
        source.write_bytes(os.urandom(12 * 1024 * 1024))
        plan_id = self.create_plan(source, name="large file", keep=50)
        digests: list[str] = []
        for number in range(10):
            with source.open("r+b") as stream:
                stream.seek(number * 1000)
                stream.write(bytes([number]) * 4096)
            digests.append(file_sha256(source))
            self.backup(plan_id)
        self.assertEqual(len(self.snapshots(plan_id)), 10)
        oldest = self.snapshots(plan_id)[-1]
        result = self.run_op(lambda: self.controller.queue_verify(oldest.id))
        self.assertTrue(result.success, f"{result.error_code}: {result.message}")
        target = self.root / "large-out"
        target.mkdir()
        result = self.run_op(lambda: self.controller.queue_restore_to_directory(oldest.id, str(target)))
        self.assertTrue(result.success, f"{result.error_code}: {result.message}")
        restored = [p for p in target.rglob("*") if p.is_file()]
        self.assertEqual(len(restored), 1)
        self.assertEqual(file_sha256(restored[0]), digests[0])


class AutomaticBackupTests(RealAppCase):
    """Automatic versions with the real background runtime (polling is sped up to one second)."""

    def auto_policy(self, threshold: int = 0, schedule_minutes: int = 0) -> TriggerPolicy:
        return TriggerPolicy(
            on_change_enabled=schedule_minutes == 0, change_debounce_seconds=1, min_auto_interval_minutes=0,
            on_schedule_enabled=schedule_minutes > 0,
            schedule_interval_minutes=schedule_minutes or DEFAULT_SCHEDULE_INTERVAL_MINUTES,
            quiet_hours_enabled=False, quiet_hours_start_local=None, quiet_hours_end_local=None,
            manual_allowed_quiet_hours=True, change_threshold_bytes=threshold)

    def pump(self, seconds: float) -> None:
        deadline = time.monotonic() + seconds
        while time.monotonic() < deadline:
            QApplication.processEvents()
            time.sleep(0.02)

    def test_automatic_version_appears_only_when_changes_reach_the_size_threshold(self) -> None:
        """Automatic copy by size: a 2 KB change waits, a 64 KB change creates a version by itself"""
        folder = self.make_folder_tree("auto-size")
        plan_id = self.controller.save_plan_with_policy(
            None, "auto by size", "", str(folder), str(self.store_dir), 30, "direct",
            self.auto_policy(threshold=10 * 1024), None, None, None)
        self.window.refresh()
        self.idle()
        self.backup(plan_id)
        self.assertEqual(len(self.snapshots(plan_id)), 1)
        with patch_object(APP, "DEFAULT_WATCHER_POLL_SECONDS", 1), patch_object(APP, "DEFAULT_SCHEDULE_TICK_SECONDS", 1):
            self.controller.start_automation_runtime(1)
            try:
                self.pump(3)
                with (folder / "a.txt").open("a", encoding="utf-8") as stream:
                    stream.write("x" * 2048)
                self.pump(12)
                self.assertEqual(len(self.snapshots(plan_id)), 1, "a change below the threshold created a version")
                (folder / "big.bin").write_bytes(os.urandom(64 * 1024))
                self.wait(lambda: len(self.snapshots(plan_id)) >= 2,
                          "an automatic version after a 64 KB change", timeout=70)
            finally:
                self.controller.stop_automation_runtime()
        self.idle()
        latest = self.snapshots(plan_id)[0]
        self.assertGreater(latest.sequence_no, 1)

    def test_automatic_version_after_any_change_when_the_threshold_is_zero(self) -> None:
        """Automatic copy on every change (no size threshold): editing a file creates a version"""
        source = self.src_dir / "notes.txt"
        source.write_text("first " * 100, encoding="utf-8")
        plan_id = self.controller.save_plan_with_policy(
            None, "auto on change", "", str(source), str(self.store_dir), 30, "direct",
            self.auto_policy(threshold=0), None, None, None)
        self.window.refresh()
        self.idle()
        self.backup(plan_id)
        with patch_object(APP, "DEFAULT_WATCHER_POLL_SECONDS", 1), patch_object(APP, "DEFAULT_SCHEDULE_TICK_SECONDS", 1):
            self.controller.start_automation_runtime(1)
            try:
                self.pump(3)
                source.write_text("second " * 150, encoding="utf-8")
                self.wait(lambda: len(self.snapshots(plan_id)) >= 2, "an automatic version after editing", timeout=70)
            finally:
                self.controller.stop_automation_runtime()
        self.idle()

    def test_scheduled_version_is_created_by_the_timer(self) -> None:
        """Automatic copy by schedule (every minute): a changed file gets a new version without clicks [slow]"""
        source = self.src_dir / "scheduled.txt"
        source.write_text("start " * 100, encoding="utf-8")
        plan_id = self.controller.save_plan_with_policy(
            None, "by schedule", "", str(source), str(self.store_dir), 30, "direct",
            self.auto_policy(schedule_minutes=1), None, None, None)
        self.window.refresh()
        self.idle()
        self.backup(plan_id)
        with patch_object(APP, "DEFAULT_WATCHER_POLL_SECONDS", 1), patch_object(APP, "DEFAULT_SCHEDULE_TICK_SECONDS", 1):
            self.controller.start_automation_runtime(1)
            try:
                source.write_text("changed " * 200, encoding="utf-8")
                self.wait(lambda: len(self.snapshots(plan_id)) >= 2, "a scheduled version", timeout=150)
            finally:
                self.controller.stop_automation_runtime()
        self.idle()

    test_scheduled_version_is_created_by_the_timer.slow = True  # type: ignore[attr-defined]


# =============================================================================================
#                                          runner
# =============================================================================================
CASES = [InstalledProgramTests, FirstStartAndTwoKindsOfPlansTests, PlanCreationTests, VersionListTests, BackupTests,
         RestoreTests, VersionActionTests, PlanLifecycleTests, SettingsAndLanguageTests, TrayAndExitTests,
         RulesAndEconomyTests, AutomaticBackupTests, ButtonSweepTests]


def _title(method: Any, name: str) -> str:
    doc = (getattr(method, "__doc__", "") or "").strip().splitlines()
    return doc[0].strip() if doc else name


def _say(text: str) -> None:
    try:
        if sys.stdout is not None:
            print(text, flush=True)
    except Exception:
        pass


def run_tests(keyword: str = "", quick: bool = False, report: str = "", fail_fast: bool = False) -> int:
    report_path = Path(report) if report else Path(tempfile.gettempdir()) / "amvibackup_e2e_report.txt"
    started = time.monotonic()
    counts = {"OK": 0, "FAIL": 0, "ERROR": 0, "SKIP": 0}
    warnings: list[str] = []
    lines: list[str] = [f"AmviBackUp {APP_VERSION}: end-to-end check of the program "
                        f"({'installed' if getattr(sys, 'frozen', False) else 'source'}), "
                        f"started {time.strftime('%Y-%m-%d %H:%M:%S')}"]
    report_path.write_text(lines[0] + "\n", encoding="utf-8")

    def record(text: str) -> None:
        lines.append(text)
        _say(text)
        with report_path.open("a", encoding="utf-8") as stream:
            stream.write(text + "\n")

    stop = False
    for case in CASES:
        names = [name for name in vars(case) if name.startswith("test_")]
        selected = []
        for name in names:
            method = getattr(case, name)
            haystack = f"{case.__name__} {name} {_title(method, name)}".lower()
            if keyword and keyword.lower() not in haystack:
                continue
            if quick and getattr(method, "slow", False):
                record(f"[SKIP] {_title(method, name)} (slow test, quick mode)")
                counts["SKIP"] += 1
                continue
            selected.append(name)
        if not selected or stop:
            continue
        setup_class = getattr(case, "setUpClass", None)
        if setup_class is not None:
            try:
                setup_class()
            except Exception:
                record(f"[ERROR] {case.__name__}: could not prepare\n      " + traceback.format_exc()[-900:].replace("\n", "\n      "))
                counts["ERROR"] += 1
                continue
        for name in selected:
            instance = case()
            title = _title(getattr(case, name), name)
            began = time.monotonic()
            status, detail = "OK", ""
            try:
                instance.setUp()
                getattr(instance, name)()
            except Skip as exc:
                status, detail = "SKIP", str(exc)
            except AssertionError as exc:
                status, detail = "FAIL", str(exc).strip()[:900]
            except Exception:
                status, detail = "ERROR", traceback.format_exc()[-1200:]
            try:
                instance.tearDown()
            except AssertionError as exc:
                if status == "OK":
                    status, detail = "FAIL", str(exc).strip()[:900]
            except Exception:
                if status == "OK":
                    status, detail = "ERROR", traceback.format_exc()[-1200:]
            counts[status] += 1
            seconds = time.monotonic() - began
            text = f"[{status}] {title} ({seconds:.1f} s)"
            if detail and status == "SKIP":
                text += f" - {detail}"
            elif detail:
                text += "\n      " + detail.replace("\n", "\n      ")
            record(text)
            for message in getattr(instance, "_warnings", []):
                warnings.append(f"{title}: {message}")
                record(f"[WARN] {title}: {message}")
            if fail_fast and status in ("FAIL", "ERROR"):
                stop = True
                break
        try:
            QApplication.processEvents()
        except Exception:
            pass
    total = sum(counts.values())
    summary = (f"\nRESULT: {counts['OK']} passed, {counts['FAIL']} failed, {counts['ERROR']} errors, "
               f"{counts['SKIP']} skipped, {len(warnings)} warnings, {total} total, "
               f"{time.monotonic() - started:.0f} s. "
               + ("ALL GOOD" if counts["FAIL"] + counts["ERROR"] == 0 else "THERE ARE PROBLEMS"))
    record(summary)
    return 0 if counts["FAIL"] + counts["ERROR"] == 0 else 1


def run_self_tests(verbose: bool = False) -> int:
    """Entry point used by AmviBackUp.exe --self-test."""
    return run_tests(
        keyword=os.environ.get("AMVI_E2E_FILTER", ""),
        quick=os.environ.get("AMVI_E2E_QUICK", "") == "1",
        report=os.environ.get("AMVI_E2E_REPORT", ""),
        fail_fast=os.environ.get("AMVI_E2E_FAILFAST", "") == "1")


def main() -> int:
    import argparse
    parser = argparse.ArgumentParser()
    parser.add_argument("-k", dest="keyword", default="")
    parser.add_argument("--quick", action="store_true")
    parser.add_argument("--failfast", action="store_true")
    parser.add_argument("--report", default="")
    args = parser.parse_args()
    return run_tests(args.keyword, args.quick, args.report, args.failfast)


if __name__ == "__main__":
    raise SystemExit(main())
