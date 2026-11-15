import hashlib
import json
import sqlite3
import tempfile
import unittest
from pathlib import Path
from contextlib import closing
from unittest.mock import patch, Mock

import python_distribution as runtime


class PythonDistributionTest(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.home = self.root / "installed"
        self.bundle = self.root / "bundle"
        probe = patch.object(runtime, "health", return_value=None)
        probe.start()
        self.addCleanup(probe.stop)

    def package(self, version="test1"):
        payload = self.bundle / "payload"
        payload.mkdir(parents=True, exist_ok=True)
        (payload / "python_distribution.py").write_text("# fictional test entry\n", encoding="utf-8")
        manifest = dict(format=1, version=version, files={
            p.relative_to(payload).as_posix(): hashlib.sha256(p.read_bytes()).hexdigest()
            for p in payload.rglob("*") if p.is_file()
        })
        (self.bundle / "package.json").write_text(json.dumps(manifest), encoding="utf-8")
        return manifest

    def seed(self):
        path = self.home / "data/staff.sqlite3"
        path.parent.mkdir(parents=True, exist_ok=True)
        with closing(sqlite3.connect(path)) as db, db:
            db.execute("CREATE TABLE sample(value TEXT)")
            db.execute("INSERT INTO sample VALUES ('fictional staff')")
        return path

    def values(self, path):
        with closing(sqlite3.connect(path)) as db, db:
            return db.execute("SELECT value FROM sample").fetchall()

    def test_validates_package(self):
        self.package()
        self.assertEqual(runtime.validate_bundle(self.bundle)["version"], "test1")

    def test_rejects_changed_source(self):
        self.package()
        (self.bundle / "payload/python_distribution.py").write_text("# changed")
        with self.assertRaises(ValueError):
            runtime.validate_bundle(self.bundle)

    def test_rejects_unlisted_files(self):
        self.package()
        (self.bundle / "payload/extra.py").write_text("# unexpected")
        with self.assertRaises(ValueError):
            runtime.validate_bundle(self.bundle)

    def test_rejects_native_code_and_personal_data(self):
        for extension in (".exe", ".pyd", ".dll", ".sqlite3", ".xlsx"):
            with self.subTest(extension=extension):
                payload = self.bundle / "payload"
                payload.mkdir(parents=True, exist_ok=True)
                path = payload / ("unexpected" + extension)
                path.write_bytes(b"test")
                self.package()
                with self.assertRaises(ValueError):
                    runtime.validate_bundle(self.bundle)
                path.unlink()

    def test_rejects_invalid_versions(self):
        for value in ("../outside", "trailing.", "", "a/b", "a:b", ".."):
            with self.subTest(value=value), self.assertRaises(ValueError):
                runtime.valid_version(value)

    def test_rejects_unknown_package_format(self):
        manifest = self.package()
        manifest["format"] = 999
        (self.bundle / "package.json").write_text(json.dumps(manifest))
        with self.assertRaises(ValueError):
            runtime.validate_bundle(self.bundle)

    def test_install_and_update_keep_database_and_backup(self):
        self.package()
        database = self.seed()
        with patch.object(runtime.subprocess, "run", return_value=Mock(returncode=0)), patch.object(runtime, "launch"):
            runtime.install(self.bundle, self.home, port=5555, shortcuts=False)
            self.package("test2")
            runtime.install(self.bundle, self.home, port=6666, shortcuts=False)
        self.assertEqual(runtime.state(self.home), dict(current="test2", previous="test1", port=5555))
        self.assertEqual(self.values(database), [("fictional staff",)])
        self.assertEqual(len(list((self.home / "data/backups").glob("before_update_*.sqlite3"))), 2)

    def test_self_check_failure_does_not_activate(self):
        self.package()
        with patch.object(runtime.subprocess, "run", return_value=Mock(returncode=1, stdout=b"", stderr=b"test error")):
            with self.assertRaises(RuntimeError):
                runtime.install(self.bundle, self.home, shortcuts=False)
        self.assertIsNone(runtime.state(self.home))
        self.assertFalse((self.home / "versions/test1").exists())

    def test_failed_start_returns_to_previous_version(self):
        self.package()
        database = self.seed()
        with patch.object(runtime.subprocess, "run", return_value=Mock(returncode=0)), patch.object(runtime, "launch"):
            runtime.install(self.bundle, self.home, shortcuts=False)
        self.package("test2")
        with patch.object(runtime.subprocess, "run", return_value=Mock(returncode=0)), patch.object(runtime, "launch", side_effect=[RuntimeError("test failure"), None]):
            with self.assertRaises(RuntimeError):
                runtime.install(self.bundle, self.home, shortcuts=False)
        self.assertEqual(runtime.state(self.home)["current"], "test1")
        self.assertEqual(self.values(database), [("fictional staff",)])

    def test_rollback_preserves_latest_data(self):
        self.package()
        database = self.seed()
        with patch.object(runtime.subprocess, "run", return_value=Mock(returncode=0)), patch.object(runtime, "launch"), patch.object(runtime, "create_shortcuts"):
            runtime.install(self.bundle, self.home, shortcuts=False)
            self.package("test2")
            runtime.install(self.bundle, self.home, shortcuts=False)
            with closing(sqlite3.connect(database)) as db, db:
                db.execute("INSERT INTO sample VALUES ('after update')")
            runtime.rollback(self.home)
        self.assertEqual(runtime.state(self.home)["current"], "test1")
        self.assertEqual(self.values(database), [("fictional staff",), ("after update",)])

    def test_does_not_stop_another_app(self):
        self.home.mkdir()
        with patch.object(runtime, "health", return_value=dict(app="other")), patch.object(runtime.os, "kill") as kill:
            with self.assertRaises(RuntimeError):
                runtime.stop(self.home, 5555)
            kill.assert_not_called()

    def test_rejects_same_version_with_different_content(self):
        self.package()
        with patch.object(runtime.subprocess, "run", return_value=Mock(returncode=0)), patch.object(runtime, "launch"):
            runtime.install(self.bundle, self.home, shortcuts=False)
            (self.bundle / "payload/new.py").write_text("# new")
            self.package()
            with self.assertRaises(ValueError):
                runtime.install(self.bundle, self.home, shortcuts=False)

    def test_nested_lock_does_not_allow_update(self):
        with runtime.lock(self.home):
            with self.assertRaises(RuntimeError):
                with runtime.lock(self.home):
                    pass

    def test_windows_shortcuts_without_scripts(self):
        self.home.mkdir()
        runtime.write_json(self.home / "installation.json", dict(current="test1", previous=None, port=5555))
        desktop = self.root / "desktop"
        desktop.mkdir()
        runtime.create_shortcuts(self.home, desktop=desktop)
        self.assertEqual(len(list(desktop.glob("*.lnk"))), 2)
        self.assertTrue(all(path.stat().st_size > 100 for path in desktop.glob("*.lnk")))

    def legacy_sample(self):
        from staff_schema import SCHEMA
        source = self.root / "legacy/staff.sqlite3"
        source.parent.mkdir(exist_ok=True)
        with closing(sqlite3.connect(source)) as db, db:
            db.execute("CREATE TABLE staff " + SCHEMA)
            db.execute("INSERT INTO staff(id,name,role,employment,veteran) VALUES (1,'fictional legacy nurse','nurse','full',1)")
            db.execute("CREATE TABLE manual_schedules(month TEXT PRIMARY KEY, data TEXT NOT NULL)")
            db.execute("INSERT INTO manual_schedules VALUES ('2026-11',?)", (json.dumps({"saved": "fictional roster"}),))
        self.home.mkdir(exist_ok=True)
        runtime.write_json(self.home / "installation.json", dict(current="test1", previous=None, port=5555))
        return source

    def test_migration_copies_roster_and_staff_without_changing_source(self):
        source = self.legacy_sample()
        before = source.read_bytes()
        runtime.migrate_legacy(self.home, source, restart=False)
        self.assertEqual(source.read_bytes(), before)
        with closing(sqlite3.connect(self.home / "data/staff.sqlite3")) as db:
            self.assertEqual(db.execute("SELECT name FROM staff").fetchone()[0], "fictional legacy nurse")
            self.assertEqual(json.loads(db.execute("SELECT data FROM manual_schedules").fetchone()[0])["saved"], "fictional roster")
        self.assertEqual(len(list((self.home / "data/backups").glob("legacy_import_*.sqlite3"))), 1)

    def test_migration_refuses_to_overwrite_existing_input(self):
        source = self.legacy_sample()
        target = self.seed()
        before, modified = target.read_bytes(), target.stat().st_mtime_ns
        with self.assertRaises(ValueError):
            runtime.migrate_legacy(self.home, source, restart=False)
        self.assertEqual(target.read_bytes(), before)
        self.assertEqual(target.stat().st_mtime_ns, modified)

    def test_migration_rejects_unknown_database(self):
        source = self.legacy_sample()
        with closing(sqlite3.connect(source)) as db, db:
            db.execute("CREATE TABLE unknown(value TEXT)")
        with self.assertRaises(ValueError):
            runtime.migrate_legacy(self.home, source, restart=False)
        self.assertFalse((self.home / "data/staff.sqlite3").exists())

    def test_migration_restores_empty_destination_if_new_app_cannot_start(self):
        source = self.legacy_sample()
        target = self.home / "data/staff.sqlite3"
        target.parent.mkdir()
        with closing(sqlite3.connect(target)) as db:
            db.execute("CREATE TABLE unused(value TEXT)")
        before = target.read_bytes()
        with patch.object(runtime, "launch", side_effect=RuntimeError("cannot start")):
            with self.assertRaises(RuntimeError):
                runtime.migrate_legacy(self.home, source)
        self.assertEqual(target.read_bytes(), before)

    def test_migration_missing_source_does_not_create_data(self):
        with self.assertRaises(ValueError):
            runtime.migrate_legacy(self.home, self.root / "missing.sqlite3", restart=False)
        self.assertFalse(self.home.exists())

    def test_fallback_entry_points_do_not_call_shell_or_pip(self):
        import ast
        self.home.mkdir()
        runtime.write_entry_points(self.home)
        scripts = list(self.home.glob("*.pyw"))
        self.assertEqual(len(scripts), 2)
        for script in scripts:
            code = script.read_text(encoding="utf-8")
            ast.parse(code)
            self.assertIn('"-I","-S","-B"', code)
            for banned in ("powershell", "cmd.exe", "pip", "ExecutionPolicy"):
                self.assertNotIn(banned, code)

    def test_official_installer_rejects_hash_mismatch(self):
        from tools.build_python_distribution import verify_official_installer
        path = self.root / "installer.exe"
        path.write_bytes(b"not an official installer")
        with self.assertRaises(ValueError):
            verify_official_installer(path)

    def test_official_installer_rejects_untrusted_signature(self):
        import tools.build_python_distribution as builder
        path = self.root / "installer.exe"
        path.write_bytes(b"fixture")
        with patch.object(builder, "OFFICIAL_SHA256", hashlib.sha256(b"fixture").hexdigest()), patch.object(builder.subprocess, "run", return_value=Mock(stdout=b'{"status":"NotSigned","signer":""}')):
            with self.assertRaises(ValueError):
                builder.verify_official_installer(path)

    def test_official_installer_options_preserve_protection_and_file_associations(self):
        import tools.build_python_distribution as builder
        from xml.etree import ElementTree as ET
        self.bundle.mkdir()
        path = self.root / "installer.exe"
        path.write_bytes(b"fixture")
        with patch.object(builder, "verify_official_installer", return_value=dict(status="Valid")):
            builder.add_official_installer(self.bundle, path)
        options = {item.get("Name"): item.get("Value") for item in ET.parse(self.bundle / "公式Python/unattend.xml").getroot() if item.get("Value")}
        self.assertEqual(options["Include_launcher"], "1")
        self.assertEqual(options["AssociateFiles"], "1")
        self.assertEqual(options["Include_pip"], "0")
        self.assertEqual(options["Include_tcltk"], "0")
        self.assertEqual(options["InstallAllUsers"], "0")


if __name__ == "__main__":
    unittest.main()
