# -*- coding: utf-8 -*-
"""AmviBackUp 22.9: release tests without windows (restore-in-place, command queue, change counts,
economy mode, licence and dictionary texts).

Put the file next to amvibackup_1_0.py and amvibackup_languages.py (patched with patch_languages_22_8.py and
patch_languages_22_9.py), then run:
    py .\amvibackup_1_0_release_tests.py -v
"""
from __future__ import annotations
import importlib.util, os, shutil, sys, tempfile, unittest, uuid
from pathlib import Path

_path = Path(__file__).with_name("amvibackup_1_0.py")
_spec = importlib.util.spec_from_file_location("amvibackup_app_under_test", _path)
M = importlib.util.module_from_spec(_spec)
sys.modules[_spec.name] = M
_spec.loader.exec_module(M)
globals().update({k: v for k, v in vars(M).items() if not k.startswith("__")})


class Base(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(); self.root = Path(self.temp.name)
        self.db = Database(self.root / "t.sqlite3", journal_mode="WAL"); self.db.migrate(); self.db.verify_contract()
        self.repo = Repository(self.db); self.storage = StorageService(); self.health = HealthService(self.repo)
        self.src = self.root / "source"; self.src.mkdir(); self.stor = self.root / "storage"
        self.snaps = SnapshotService(self.repo, self.storage, self.health, reserve_bytes=0, reserve_ratio=0.0)
        self.verifier = VerificationService(self.repo, self.storage, self.health)
        self.restore = RestoreService(self.repo, self.verifier, self.health)
        self.arch = self.root / "replaced"
        self.repo.set_setting(SETTING_REPLACED_FOLDER, str(self.arch))
        self.prog = lambda e: None; self.nc = lambda: False

    def tearDown(self):
        self.db.close_for_cleanup()
        for p in sorted(self.root.rglob("*"), key=lambda p: len(p.parts), reverse=True):
            try: set_writable_best_effort(p)
            except Exception: pass
        self.temp.cleanup()

    def plan(self, source, mode="direct", name="Plan"):
        d = PathPolicy.validate_source(str(source)); st = PathPolicy.validate_storage(str(self.stor))
        sid = self.repo.get_or_create_storage(st); self.storage.ensure_root(st, sid)
        return self.repo.create_plan(name, "", d, sid, 9, mode)

    def backup(self, plan, force=False):
        op = self.repo.create_operation(OperationType.BACKUP, plan, None, {"force": force})
        return self.snaps.create(op, plan, force, self.prog, self.nc)

    def replace(self, snap):
        op = self.repo.create_operation(OperationType.RESTORE_REPLACE_FILE, snap.plan_id, snap.id, {})
        return self.restore.replace_original_file(op, snap.id, self.prog, self.nc)


class RestoreInPlaceTests(Base):
    def test_version_and_schema(self):
        self.assertEqual(APP_VERSION, "1.0"); self.assertEqual(DB_SCHEMA_VERSION, 14)

    def test_file_replace_archives_old_content(self):
        for mode in ("direct", "zip"):
            with self.subTest(mode=mode):
                f = self.src / f"doc-{mode}.txt"; f.write_text("v1")
                p = self.plan(f, mode, f"P-{mode}"); self.assertTrue(self.backup(p).success)
                f.write_text("v2 changed"); snap = self.repo.available_snapshots(p)[0]
                r = self.replace(snap); self.assertTrue(r.success, r.message)
                self.assertEqual(f.read_text(), "v1")
                a = Path(r.result_data["archive_path"]); self.assertEqual(a.read_text(), "v2 changed")
                self.assertIn("(replaced ", a.name); self.assertEqual(a.parent.parent, self.arch)
                self.assertEqual(list(f.parent.glob(".amvibackup-*")), [])

    def test_missing_original_file_and_folder(self):
        f = self.src / "gone.txt"; f.write_text("keep"); p = self.plan(f); self.assertTrue(self.backup(p).success); f.unlink()
        r = self.replace(self.repo.available_snapshots(p)[0]); self.assertTrue(r.success, r.message)
        self.assertEqual(f.read_text(), "keep"); self.assertFalse(r.result_data["replaced"])
        d = self.src / "dd"; d.mkdir(); (d / "x.txt").write_text("X")
        p2 = self.plan(d, "direct", "D"); self.assertTrue(self.backup(p2).success); shutil.rmtree(d)
        r = self.replace(self.repo.available_snapshots(p2)[0]); self.assertTrue(r.success, r.message)
        self.assertEqual((d / "x.txt").read_text(), "X")

    def test_folder_replace(self):
        for mode in ("direct", "zip"):
            with self.subTest(mode=mode):
                d = self.src / f"dir-{mode}"; (d / "sub").mkdir(parents=True)
                (d / "a.txt").write_text("A1"); (d / "sub" / "b.txt").write_text("B1")
                p = self.plan(d, mode, f"F-{mode}"); self.assertTrue(self.backup(p).success)
                (d / "a.txt").write_text("A2"); (d / "new.txt").write_text("N"); (d / "sub" / "b.txt").unlink()
                r = self.replace(self.repo.available_snapshots(p)[0]); self.assertTrue(r.success, r.message)
                self.assertEqual((d / "a.txt").read_text(), "A1"); self.assertEqual((d / "sub" / "b.txt").read_text(), "B1")
                self.assertFalse((d / "new.txt").exists())
                a = Path(r.result_data["archive_path"]); self.assertEqual((a / "new.txt").read_text(), "N")
                self.assertEqual([x.name for x in d.parent.iterdir() if x.name.startswith(".amvibackup")], [])

    def test_archive_folder_inside_source_is_rejected(self):
        d = self.src / "dd"; d.mkdir(); (d / "x.txt").write_text("X")
        p = self.plan(d); self.assertTrue(self.backup(p).success)
        self.repo.set_setting(SETTING_REPLACED_FOLDER, str(d / "inside")); (d / "x.txt").write_text("changed")
        r = self.replace(self.repo.available_snapshots(p)[0])
        self.assertFalse(r.success); self.assertEqual(r.error_code, "RESTORE_REPLACED_FOLDER_INVALID")
        self.assertEqual((d / "x.txt").read_text(), "changed")

    def test_forced_backup_without_changes_reports_unchanged(self):
        f = self.src / "u.txt"; f.write_text("same"); p = self.plan(f); self.assertTrue(self.backup(p).success)
        self.assertEqual(self.backup(p).result_code, "BACKUP_NO_CHANGES")
        r = self.backup(p, force=True); self.assertEqual(r.result_code, "BACKUP_CREATED")
        self.assertTrue(r.result_data and r.result_data["unchanged"])


class QueueTests(Base):
    """The real AppController without a background thread: only the queue rules are checked."""

    @classmethod
    def setUpClass(cls):
        ensure_test_qapplication()

    def setUp(self):
        super().setUp()
        self.controllers = []

    def tearDown(self):
        for c in self.controllers:
            try:
                c.worker = None; c.active_operation_id = None; c._pending_commands.clear()
                c.shutdown()
            except Exception:
                pass
            try:
                c.db.close_for_cleanup()
            except Exception:
                pass
        super().tearDown()

    def make(self, source):
        logs = self.root / "queue-logs"; logs.mkdir(exist_ok=True)
        c = AppController(AppPaths(self.root, self.root / "queue.sqlite3", logs, logs / "queue.log"), start_worker=False)
        self.controllers.append(c)
        c.worker = object()  # "a worker exists": commands are accepted and recorded, nothing is executed
        d = PathPolicy.validate_source(str(source)); st = PathPolicy.validate_storage(str(self.stor))
        sid = c.repo.get_or_create_storage(st); c.storage.ensure_root(st, sid)
        return c, c.repo.create_plan("Queue plan", "", d, sid, 9, "direct")

    def test_queue_waits_and_runs_in_order(self):
        f = self.src / "q.txt"; f.write_text("1"); c, p = self.make(f)
        first = c.queue_backup(p, True); self.assertEqual(c.active_operation_id, first)
        second = c.queue_backup(p, False); self.assertEqual(second, c.queue_backup(p, False))
        self.assertEqual(c.pending_count(), 1)
        c.active_operation_id = None; c._start_next_pending()
        self.assertEqual(c.active_operation_id, second); self.assertEqual(c.pending_count(), 0)

    def test_automatic_runs_do_not_wait(self):
        f = self.src / "q.txt"; f.write_text("1"); c, p = self.make(f)
        c.queue_backup(p, True)
        with self.assertRaises(AppError) as cm: c.queue_backup(p, False, TriggerReason.EVENT)
        self.assertEqual(cm.exception.code, "OPERATION_ALREADY_RUNNING")

    def test_background_stats_never_wait(self):
        self.assertFalse(AppController._may_wait(OperationType.VERSION_STATS, TriggerReason.MANUAL))


class ChangeStatsTests(Base):
    def setUp(self):
        super().setUp(); self.svc = ChangeStatsService(self.repo, self.verifier)

    def test_counts_between_versions(self):
        for mode in ("direct", "zip"):
            with self.subTest(mode=mode):
                d = self.src / mode; d.mkdir(); (d / "a").write_text("1"); (d / "b").write_text("2")
                p = self.plan(d, mode, f"S-{mode}"); self.assertTrue(self.backup(p, True).success)
                (d / "a").write_text("11"); (d / "c").write_text("3"); self.assertTrue(self.backup(p, True).success)
                (d / "b").unlink(); self.assertTrue(self.backup(p, True).success)
                self.assertTrue(self.backup(p, True).success)
                rows = self.svc.plan_stats(p, self.nc)
                self.assertEqual([(r["added"], r["changed"], r["removed"]) for r in rows],
                                 [(2, 0, 0), (1, 1, 0), (0, 0, 1), (0, 0, 0)])
                self.assertEqual([r["files"] for r in rows], [2, 3, 2, 2])
                res = self.svc.compute("op", [p], self.prog, self.nc)
                self.assertEqual(res.result_code, "VERSION_STATS_READY"); self.assertEqual(len(res.result_data["plans"][p]), 4)

    def test_cache_is_reused_and_all_plans_are_default(self):
        f = self.src / "x.txt"; f.write_text("1"); p = self.plan(f); self.assertTrue(self.backup(p).success)
        res = self.svc.compute("op", None, self.prog, self.nc); self.assertIn(p, res.result_data["plans"])
        calls = []; original = self.verifier._read_manifest
        self.verifier._read_manifest = lambda *a, **k: (calls.append(1), original(*a, **k))[1]
        self.svc.plan_stats(p, self.nc); self.assertEqual(calls, [])


class LicenseAndTextsTests(unittest.TestCase):
    LANGUAGES = [item.value for item in Language]

    def test_license_name_is_mit(self):
        self.assertEqual(APP_LICENSE_NAME, "MIT License")

    def test_license_and_support_texts_say_mit_in_every_language(self):
        for code in self.LANGUAGES:
            texts = TRANSLATIONS[code]
            for key in ("license.summary", "support.intro"):
                with self.subTest(language=code, key=key):
                    self.assertIn("MIT", texts[key])
                    self.assertNotIn("PolyForm", texts[key])
                    self.assertNotIn("Noncommercial", texts[key])
            with self.subTest(language=code, key="support.business"):
                self.assertNotIn("PolyForm", texts["support.business"])

    def test_economy_texts_exist_and_are_translated(self):
        english = TRANSLATIONS["en"]
        for key in ("rules.economy", "rules.economy_tip"):
            for code in self.LANGUAGES:
                with self.subTest(language=code, key=key):
                    self.assertIn(key, TRANSLATIONS[code])
                    if code != "en":
                        self.assertNotEqual(TRANSLATIONS[code][key], english[key])

    def test_every_language_has_exactly_the_same_keys(self):
        english = set(TRANSLATIONS["en"])
        for code in self.LANGUAGES:
            with self.subTest(language=code):
                self.assertEqual(set(TRANSLATIONS[code]), english)

    def test_dictionary_passes_its_own_check(self):
        self.assertEqual(list(LANGUAGE_DATA.validate()), [])


class EconomyEquivalenceTests(Base):
    """Economy mode must never change what a version contains: same changes, same restored files."""

    @staticmethod
    def bump(path, text, seconds):
        path.write_text(text, encoding="utf-8")
        info = path.stat()
        os.utime(path, ns=(info.st_atime_ns, info.st_mtime_ns + seconds * 1_000_000_000))

    def restore_tree(self, plan, number, name):
        snapshot = next(item for item in self.repo.available_snapshots(plan) if item.sequence_no == number)
        target = self.root / f"out-{name}-{number}"
        target.mkdir()
        op = self.repo.create_operation(OperationType.RESTORE_TO_DIRECTORY, plan, snapshot.id, {})
        result = self.restore.restore_to_directory(op, snapshot.id, str(target), self.prog, self.nc)
        self.assertTrue(result.success, result.message)
        found = list(target.rglob("a.txt"))
        self.assertEqual(len(found), 1, [str(p) for p in target.rglob("*")])
        return {p.relative_to(found[0].parent).as_posix(): p.read_bytes() for p in found[0].parent.rglob("*") if p.is_file()}

    def test_economy_and_plain_plans_restore_identical_versions(self):
        d = self.src / "eq"; (d / "sub").mkdir(parents=True)
        (d / "a.txt").write_text("a0"); (d / "big.bin").write_bytes(os.urandom(200_000))
        (d / "sub" / "c.txt").write_text("c0"); (d / "sub" / "d.txt").write_text("d0")
        plain = self.plan(d, "direct", "plain")
        eco = self.plan(d, "direct", "eco")
        self.repo.set_plan_rules(eco, SourceRules(economy=True).to_json())
        steps = [lambda: self.bump(d / "a.txt", "a1 changed", 5), lambda: self.bump(d / "sub" / "c.txt", "c1!", 10),
                 lambda: (d / "sub" / "d.txt").unlink(), lambda: (d / "new.txt").write_text("brand new")]
        self.assertTrue(self.backup(plain, True).success); self.assertTrue(self.backup(eco, True).success)
        for step in steps:
            step()
            self.assertTrue(self.backup(plain, True).success)
            self.assertTrue(self.backup(eco, True).success)
        for number in range(1, 6):
            with self.subTest(version=number):
                self.assertEqual(self.restore_tree(eco, number, "eco"), self.restore_tree(plain, number, "plain"))
        eco_size = sum(item.stored_size_bytes for item in self.repo.available_snapshots(eco))
        plain_size = sum(item.stored_size_bytes for item in self.repo.available_snapshots(plain))
        self.assertLess(eco_size, plain_size)

    def test_economy_versions_survive_retention_and_stay_verifiable(self):
        d = self.src / "ret"; d.mkdir()
        (d / "keep.bin").write_bytes(os.urandom(100_000)); (d / "t.txt").write_text("t0")
        plan = self.plan(d, "direct", "eco-ret")
        self.repo.set_plan_rules(plan, SourceRules(economy=True).to_json())
        with self.repo.db.transaction() as conn:
            conn.execute("UPDATE BackupPlans SET keep_last_n=2 WHERE id=?", (plan,))
        for number in range(1, 6):
            self.bump(d / "t.txt", f"t{number}", number * 3)
            self.assertTrue(self.backup(plan, True).success)
        self.assertEqual(sorted(s.sequence_no for s in self.repo.available_snapshots(plan)), [4, 5])
        for snapshot in self.repo.available_snapshots(plan):
            op = self.repo.create_operation(OperationType.VERIFY, plan, snapshot.id, {})
            self.assertTrue(self.verifier.verify(op, snapshot.id, self.prog, self.nc).success)


if __name__ == "__main__":
    unittest.main()
