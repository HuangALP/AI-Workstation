"""Offline only. Optional Ed25519 tests skip when the library is absent."""
import json
import os
import stat
from pathlib import Path
import subprocess
import sys
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))
import offline_demo as demo


def cli(*args, standard_only=False, error=False):
    with tempfile.TemporaryDirectory(prefix="exercise-tests-") as folder:
        root = Path(folder)
        env = {**os.environ, "TMP": folder, "TEMP": folder, "TMPDIR": folder,
               "HOME": folder, "USERPROFILE": folder, "LOCALAPPDATA": folder, "APPDATA": folder}
        cmd = [sys.executable, "-I", "-B", "-X", "utf8"]
        if standard_only:
            cmd.append("-S")
        result = subprocess.run([*cmd, ROOT / "tools/offline_demo.py", *args],
                                stdin=subprocess.DEVNULL, capture_output=True, timeout=150,
                                env=env, cwd=root, encoding="utf8")
        if result.returncode != (2 if error else 0):
            raise AssertionError("unexpected exit")
        if any(word in result.stdout + result.stderr for word in
               (folder, "PRIVATE_KEY", "Private-canary", "Local footer", "Traceback")):
            raise AssertionError("private output")
        if list(root.glob("rules-demo-*")):
            raise AssertionError("exercise left a temporary directory")
        if error and result.stdout:
            raise AssertionError("unexpected output")
        return result


class Interface(unittest.TestCase):
    def test_without_library(self):
        result = cli("--demo", standard_only=True, error=True)
        self.assertIn("cryptography", result.stderr)

    def test_no_target_or_execution_switch(self):
        for args in (("--demo", "--apply"), ("--case", "Private-canary"),
                     ("--demo", "--path", "Private-canary"), ("--demo", "--demo"),
                     ("--case", "devices", "--case", "devices"), ("--demo", "--json", "--json")):
            cli(*args, error=True)


@unittest.skipUnless(demo.Ed25519PrivateKey is not None and
                     hasattr(demo.Ed25519PublicKey, "public_bytes_raw"),
                     "optional Ed25519 public_bytes_raw unavailable")
class Exercise(unittest.TestCase):
    def test_complete_exercise(self):
        data = json.loads(cli("--demo", "--json").stdout)
        self.assertEqual(data["algorithm"], "Ed25519")
        results = data["cases"]
        self.assertEqual(results["devices"]["A"], "accepted")
        self.assertEqual(results["devices"]["B_status"], "conflict")
        self.assertEqual(results["devices"]["repeat"], "same")
        self.assertEqual(results["rejection"]["rejected"]["collision"], "collision")
        self.assertEqual(results["rejection"]["rejected"]["different_device"], "approval")
        self.assertEqual(results["rejection"]["rejected"]["edited_since_preview"], "approval")
        self.assertEqual(results["rejection"]["rejected"]["replay"], "replay")
        self.assertGreaterEqual(len(results["rejection"]["rejected"]), 20)
        expected = {"before": "unchanged", "after": "restored", "edited": "preserved",
                    "backup": "bad_backup", "no_undo": "not_authorized"}
        self.assertEqual(set(results["recovery"]), set(expected))
        for name, row in results["recovery"].items():
            self.assertEqual(row["recovery"], expected[name])
            self.assertEqual((row["second"], row["floor"], row["retry"]), ("idle", 2, "paused"))

    def setUp(self):
        lab = demo.laboratory()
        machines, self.signer, self.keys = lab.__enter__()
        self.addCleanup(lab.__exit__, None, None, None)
        self.a = machines["A"]
        self.before = demo.fingerprint(self.a)
        self.packet, self.auth = demo.proposal(self.a, self.signer, self.keys)

    def apply(self, hook=None):
        return demo.install(self.a, self.packet, self.auth, checkpoint=hook)

    def test_external_notes_and_line_endings(self):
        self.apply()
        self.assertTrue(self.a.read().startswith(demo.PREFIX))
        self.assertTrue(self.a.read().endswith(demo.SUFFIX))
        self.assertNotIn(b"\n", self.a.read().replace(b"\r\n", b""))
        self.assertEqual(self.a.read("before.bak"), self.before[0])
        self.assertEqual(demo.recover(self.a), "idle")

    def test_reject_signatures_on_modified_fields(self):
        for body in (dict(self.packet["body"], expires=2**60),
                     dict(self.packet["body"], commit=demo.BASE),
                     dict(self.packet["body"], domain="approval")):
            with self.assertRaises(demo.Rejected):
                demo.install(self.a, dict(self.packet, body=body), self.auth)
        self.assertEqual(demo.fingerprint(self.a), self.before)
        self.assertIsNone(self.a.read("before.bak"))

    def test_prepared_then_intervening_edit(self):
        edit = self.before[0] + b"later notes\n"

        def change(point):
            if point == "before":
                self.a.put("AGENTS.md", edit, self.before[0])

        with self.assertRaises(ValueError):
            self.apply(change)
        self.assertEqual(demo.recover(self.a), "preserved")
        self.assertEqual(self.a.read(), edit)
        self.assertEqual(self.a.state()[0]["floor"], 2)

    def test_expired_before_replace(self):
        expiry = self.packet["body"]["expires"]
        with patch.object(demo.time, "time", return_value=expiry - 1) as now:
            def expire(point):
                now.return_value = expiry
            with self.assertRaisesRegex(demo.Rejected, "time"):
                self.apply(expire)
        self.assertEqual(demo.fingerprint(self.a), self.before)
        self.assertEqual(demo.recover(self.a), "unchanged")

    def test_tampered_journal_cannot_enable_undo(self):
        self.packet, self.auth = demo.proposal(self.a, self.signer, self.keys, undo=False)

        def interrupt(point):
            if point == "after":
                raise InterruptedError

        with self.assertRaises(InterruptedError):
            self.apply(interrupt)
        state, prior = self.a.state()
        state["bundle"]["approval"]["body"]["undo"] = True
        self.a.put("state.json", demo.pack(state), prior)
        before = demo.fingerprint(self.a)
        with self.assertRaises(demo.Rejected):
            demo.recover(self.a)
        self.assertEqual(before, demo.fingerprint(self.a))

    def test_one_stale_state_file_never_undoes_acceptance(self):
        snapshots = {}
        def remember(point):
            if point == "before":
                snapshots["prepared"] = self.a.read("state.json")
                snapshots["witness"] = self.a.read("witness.json")

        self.apply(remember)
        accepted = demo.fingerprint(self.a)
        for name, older in (("state.json", snapshots["prepared"]),
                            ("witness.json", snapshots["witness"])):
            current = self.a.read(name)
            self.a.put(name, older, current)
            for operation in (lambda: demo.recover(self.a), self.apply):
                with self.assertRaisesRegex(demo.Rejected, "state"):
                    operation()
                self.assertEqual(self.a.read(name), older)
                self.assertEqual(demo.fingerprint(self.a), accepted)
            self.a.put(name, current, older)
        self.assertEqual(demo.recover(self.a), "idle")

    def test_restore_interrupted_before_pause(self):
        def stop(point):
            if point == "after":
                raise InterruptedError

        with self.assertRaises(InterruptedError):
            self.apply(stop)
        with patch.object(demo.Device, "record", side_effect=InterruptedError):
            with self.assertRaises(InterruptedError):
                demo.recover(self.a)
        restored = demo.fingerprint(self.a)
        self.assertEqual(restored[0], self.before[0])
        self.assertEqual(demo.recover(self.a), "unchanged")
        self.assertEqual(demo.recover(self.a), "idle")
        self.assertEqual(demo.fingerprint(self.a), restored)
        with self.assertRaisesRegex(demo.Rejected, "paused"):
            self.apply()

    def test_missing_managed_file(self):
        self.a.path("AGENTS.md").unlink()
        self.assertEqual(demo.preview(self.a, self.packet), ("missing", None))
        with self.assertRaises(demo.Rejected):
            self.apply()
        self.assertIsNone(self.a.read())

    def test_linked_file_is_never_replaced(self):
        target = self.a.path("AGENTS.md")
        alias = self.a.root / "alias"
        os.link(target, alias)
        with self.assertRaises(ValueError):
            self.apply()
        self.assertEqual(target.read_bytes(), self.before[0])
        self.assertEqual(alias.read_bytes(), self.before[0])

    def test_directory_redirect_stops_before_descent(self):
        parent = self.a.root / "A"
        original = Path.lstat

        def redirected(path):
            if path == parent:
                return SimpleNamespace(st_mode=stat.S_IFDIR,
                                       st_file_attributes=stat.FILE_ATTRIBUTE_REPARSE_POINT)
            if parent in path.parents:
                raise AssertionError("descended into redirect")
            return original(path)

        with patch.object(Path, "lstat", redirected), self.assertRaises(ValueError):
            self.apply()
        self.assertEqual(demo.fingerprint(self.a), self.before)

    def test_known_customization_and_unknown_baseline(self):
        self.assertEqual(demo.preview(self.a, self.packet, base=None), ("unknown", None))
        self.a.put("AGENTS.md", demo.fixture(demo.CUSTOM), self.before[0])
        self.assertEqual(demo.preview(self.a, self.packet), ("conflict", None))
        with self.assertRaises(demo.Rejected):
            self.apply()
        self.assertEqual(self.a.read(), demo.fixture(demo.CUSTOM))


if __name__ == "__main__":
    unittest.main()
