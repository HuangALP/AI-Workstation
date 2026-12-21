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
        self.assertEqual(results["rollback"], dict(pair="blocked", interrupted_commit="blocked",
                                                   other_device_unchanged=True, target_preserved=True))
        self.assertEqual(results["persistence"], {
            "clean_exit": "accepted", "before": "unchanged", "after": "restored",
            "accepted_commit": "restored", "accepted_saved": "blocked", "settled": "idle"})
        self.assertEqual(results["witness"], {
            "joint_rollback": "blocked", "offline": "blocked", "reconnected": "restored",
            "repeat": "idle", "interrupted_reservation": "blocked", "other_device_unchanged": True})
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

    def test_unavailable_parent_evidence_does_not_reseed(self):
        for field in ("current", "accepted"):
            with self.subTest(field=field), patch.object(self.a.ledger, field, None):
                for operation in (self.apply, lambda: demo.preview(self.a, self.packet),
                                  lambda: demo.recover(self.a)):
                    with self.assertRaisesRegex(demo.Rejected, "anchor"):
                        operation()
                    self.assertIsNone(getattr(self.a.ledger, field))
                    self.assertIsNone(self.a.read("before.bak"))
                    self.assertEqual(demo.fingerprint(self.a), self.before)

    def test_disagreement_immediately_before_target_write(self):
        def remove_evidence(point):
            if point == "before":
                self.a.ledger.current = None

        with self.assertRaisesRegex(demo.Rejected, "anchor"):
            self.apply(remove_evidence)
        self.assertEqual(demo.fingerprint(self.a), self.before)
        with self.assertRaisesRegex(demo.Rejected, "anchor"):
            demo.recover(self.a)
        self.assertIsNone(self.a.ledger.current)

    def test_other_valid_release_at_same_serial(self):
        # Keep both signatures valid while substituting another release at the same floor.
        self.apply()
        accepted = demo.fingerprint(self.a)
        data, prior = self.a.state()
        body = dict(self.packet["body"], expires=self.packet["body"]["expires"] + 1)
        release = demo.signed(self.signer, body)
        claim = dict(self.auth["body"], release=demo.rules.digest(demo.pack(body)))
        data["bundle"] = dict(release=release, approval=demo.signed(self.keys["A"], claim))
        changed = demo.pack(data)
        self.a.put("state.json", changed, prior)
        self.a.put("witness.json", self.a.witness(changed), self.a.witness(prior))
        with self.assertRaisesRegex(demo.Rejected, "anchor"):
            demo.recover(self.a)
        self.assertEqual(demo.fingerprint(self.a), accepted)

    def test_parent_commit_gap_never_undoes_target(self):
        self.assertEqual(demo.restart(self.a, (self.packet, self.auth), "anchor"), "anchor")
        written = demo.fingerprint(self.a)
        self.assertEqual(written[0], demo.fixture(demo.NEW))
        self.assertEqual(self.a.ledger.accepted.phase, "accepted")
        self.assertEqual(json.loads(self.a.read("state.json"))["phase"], "prepared")
        for operation in (lambda: demo.recover(self.a), self.apply):
            with self.assertRaisesRegex(demo.Rejected, "anchor"):
                operation()
            self.assertEqual(demo.fingerprint(self.a), written)


@unittest.skipUnless(demo.Ed25519PrivateKey is not None and
                     hasattr(demo.Ed25519PublicKey, "public_bytes_raw"),
                     "optional Ed25519 public_bytes_raw unavailable")
class DeviceRollback(unittest.TestCase):
    @staticmethod
    def pair(device):
        return {name: device.read(name) for name in ("state.json", "witness.json")}

    @staticmethod
    def replace_pair(device, snapshot):
        for name, data in snapshot.items():
            device.put(name, data, device.read(name))

    def evidence(self, device):
        return demo.fingerprint(device), self.pair(device), device.read("before.bak")

    def exercise(self, phase, stale):
        with demo.laboratory() as (machines, signer, keys):
            a, b = machines["A"], machines["B"]
            other = self.evidence(b)
            packet, auth = demo.proposal(a, signer, keys)
            snapshots = {"initial": self.pair(a)}

            def checkpoint(point):
                if point == "before":
                    snapshots["prepared"] = self.pair(a)
                if phase == "paused" and point == "after":
                    raise InterruptedError

            if phase == "accepted":
                self.assertEqual(demo.install(a, packet, auth, checkpoint=checkpoint), "accepted")
                self.assertEqual(a.read(), demo.fixture(demo.NEW))
            else:
                with self.assertRaises(InterruptedError):
                    demo.install(a, packet, auth, checkpoint=checkpoint)
                self.assertEqual(demo.recover(a), "restored")
                self.assertEqual(a.read(), demo.fixture(demo.OLD))
            self.assertEqual(a.state()[0]["phase"], phase)
            final = self.evidence(a)
            self.replace_pair(a, snapshots[stale])
            for operation, args in ((demo.preview, (a, packet)), (demo.install, (a, packet, auth)),
                                    (demo.recover, (a,)), (demo.recover, (a,))):
                with self.assertRaises(demo.Rejected):
                    operation(*args)
                self.assertEqual(self.evidence(a), (final[0], snapshots[stale], final[2]))
                self.assertEqual(demo.preview(b, packet), ("conflict", None))
                self.assertEqual(demo.recover(b), "idle")
                self.assertEqual(self.evidence(b), other)

            # Restoring only the current device pair must still match the parent's evidence.
            self.replace_pair(a, final[1])
            self.assertEqual(a.state()[0]["phase"], phase)
            self.assertEqual(demo.recover(a), "idle")
            if phase == "accepted":
                self.assertEqual(demo.preview(a, packet), ("same", None))
            else:
                with self.assertRaises(demo.Rejected):
                    demo.install(a, packet, auth)
            self.assertEqual(self.evidence(a), final)

    def test_parent_approval_cannot_cross_devices_or_phases(self):
        from dataclasses import replace
        with demo.laboratory() as (machines, signer, keys):
            a, b = machines.values()
            demo.restart(a, demo.proposal(a, signer, keys), "after")
            written = self.evidence(a)
            initial = a.ledger.accepted
            for wrong in (b.ledger.accepted, replace(initial, component="other"),
                          replace(initial, phase="paused"), replace(initial, state="0" * 64),
                          replace(initial, phase="accepted", release="1" * 64)):
                with self.subTest(mark=wrong.phase), patch.object(a.ledger, "accepted", wrong):
                    with self.assertRaisesRegex(demo.Rejected, "anchor"):
                        demo.recover(a)
                    self.assertEqual(self.evidence(a), written)
            self.assertEqual(demo.recover(a), "restored")
            self.assertEqual(demo.recover(a), "idle")

    def test_pair_rollback_after_acceptance(self):
        for stale in ("prepared", "initial"):
            with self.subTest(stale=stale):
                self.exercise("accepted", stale)

    def test_pair_rollback_after_pause(self):
        for stale in ("prepared", "initial"):
            with self.subTest(stale=stale):
                self.exercise("paused", stale)


@unittest.skipUnless(demo.Ed25519PrivateKey is not None and
                     hasattr(demo.Ed25519PublicKey, "public_bytes_raw"),
                     "optional Ed25519 public_bytes_raw unavailable")
class ReopenedLedger(unittest.TestCase):
    def setUp(self):
        lab = demo.laboratory(persistent=True)
        machines, signer, keys = lab.__enter__()
        self.addCleanup(lab.__exit__, None, None, None)
        self.a, self.b = machines["A"], machines["B"]
        self.packet, self.auth = demo.proposal(self.a, signer, keys)
        self.db = self.a.ledger.path
        self.assertNotEqual(self.db, self.b.ledger.path)
        self.other = self.evidence(self.b)

    @staticmethod
    def evidence(device):
        db = device.ledger.path
        return (demo.fingerprint(device), DeviceRollback.pair(device), device.read("before.bak"),
                db.read_bytes() if db.exists() else None)

    def assert_blocked(self):
        expected = self.evidence(self.a)
        for op, args in ((demo.recover, ()), (demo.preview, (self.packet,)),
                         (demo.install, (self.packet, self.auth)), (demo.recover, ())):
            with self.subTest(operation=op.__name__):
                with self.assertRaises(demo.Rejected):
                    op(demo.reopen(self.a), *args)
                self.assertEqual(self.evidence(self.a), expected)
                self.assertEqual(self.evidence(self.b), self.other)
        other = demo.reopen(self.b)
        self.assertEqual(demo.preview(other, self.packet), ("conflict", None))
        self.assertEqual(demo.recover(other), "idle")
        self.assertEqual(self.evidence(other), self.other)

    def test_initial_state_cannot_reseed_missing_or_empty_ledger(self):
        self.db.unlink()
        self.assert_blocked()
        self.assertFalse(self.db.exists())
        self.db.touch()
        self.assert_blocked()
        self.assertEqual(self.db.read_bytes(), b"")

    def test_missing_or_damaged_ledger_during_recovery(self):
        def stop(point):
            if point == "after":
                raise InterruptedError

        with self.assertRaises(InterruptedError):
            demo.install(self.a, self.packet, self.auth, checkpoint=stop)
        self.assertEqual(self.a.read("before.bak"), demo.fixture(demo.OLD))
        self.assertEqual(self.a.read(), demo.fixture(demo.NEW))
        saved = self.db.read_bytes()
        self.db.unlink()
        self.assert_blocked()
        self.assertFalse(self.db.exists())
        self.db.write_bytes(b"damaged")
        self.assert_blocked()
        self.db.write_bytes(saved)
        reopened = demo.reopen(self.a)
        self.assertIsNot(reopened.ledger, self.a.ledger)
        self.assertEqual(demo.recover(reopened), "restored")
        self.assertEqual(demo.recover(demo.reopen(reopened)), "idle")
        self.assertEqual(reopened.read(), demo.fixture(demo.OLD))

    def test_other_device_or_other_lab_at_same_initial_state(self):
        saved = self.db.read_bytes()
        self.db.write_bytes(self.b.ledger.path.read_bytes())
        self.assert_blocked()
        with demo.laboratory(persistent=True) as (machines, _, _):
            foreign = machines["A"]
            self.assertEqual(DeviceRollback.pair(self.a), DeviceRollback.pair(foreign))
            self.db.write_bytes(foreign.ledger.path.read_bytes())
            self.assert_blocked()
        self.db.write_bytes(saved)
        self.assertEqual(demo.preview(demo.reopen(self.a), self.packet)[0], "upgrade")

    def test_stale_pair_after_acceptance_and_later_edit(self):
        prepared = {}

        def capture(point):
            if point == "before":
                prepared.update(DeviceRollback.pair(self.a))

        self.assertEqual(demo.install(self.a, self.packet, self.auth, checkpoint=capture), "accepted")
        current = DeviceRollback.pair(self.a)
        written = self.a.read()
        DeviceRollback.replace_pair(self.a, prepared)
        self.assert_blocked()
        edited = written + b"later notes\r\n"
        self.a.put("AGENTS.md", edited, written)
        self.assert_blocked()
        DeviceRollback.replace_pair(self.a, current)
        self.assertEqual(demo.recover(demo.reopen(self.a)), "idle")
        self.assertEqual(self.a.read(), edited)
        self.assertEqual(self.a.read("before.bak"), demo.fixture(demo.OLD))

    def test_stale_database_cannot_replace_current_evidence(self):
        initial = self.db.read_bytes()
        self.assertEqual(demo.controller(self.a, (self.packet, self.auth)), "accepted")
        current = self.db.read_bytes()
        self.db.write_bytes(initial)
        self.assert_blocked()
        self.db.write_bytes(current)
        self.assertEqual(demo.controller(self.a), "idle")
        self.assertEqual(demo.preview(demo.reopen(self.a), self.packet), ("same", None))

    def test_recovery_interrupted_before_pause_commit(self):
        demo.controller(self.a, (self.packet, self.auth), "after")
        demo.controller(self.a, stop="paused_commit")
        restored = demo.fingerprint(self.a)
        self.assertEqual(restored[0], demo.fixture(demo.OLD))
        self.assertEqual(demo.controller(self.a), "unchanged")
        self.assertEqual(demo.controller(self.a), "idle")
        self.assertEqual(demo.fingerprint(self.a), restored)
        with self.assertRaisesRegex(demo.Rejected, "paused"):
            demo.install(demo.reopen(self.a), self.packet, self.auth)

    def test_logical_damage_and_writer_contention(self):
        import sqlite3
        from contextlib import closing
        with closing(sqlite3.connect(self.db)) as db:
            db.execute("BEGIN EXCLUSIVE")
            self.assert_blocked()
            db.rollback()
            self.assertEqual(demo.recover(demo.reopen(self.a)), "idle")
            db.execute("UPDATE marks SET checksum=?", ("0" * 64,))
            db.commit()
        self.assert_blocked()

    def test_linked_database_or_journal(self):
        for file in (self.db, self.db.with_name(self.db.name + "-journal")):
            with self.subTest(kind=file.suffix):
                if file == self.db:
                    alias = self.a.root / "linked"
                    os.link(file, alias)
                else:
                    alias = file
                    os.link(self.b.ledger.path, alias)
                try:
                    if file == self.db:
                        self.assert_blocked()
                    else:
                        with self.assertRaises(demo.Rejected):
                            demo.recover(demo.reopen(self.a))
                        self.assertEqual(self.evidence(self.b), self.other)
                finally:
                    alias.unlink()

    def test_denied_undo_survives_controller_restart(self):
        with demo.laboratory(persistent=True) as (machines, signer, keys):
            a = machines["A"]
            demo.controller(a, demo.proposal(a, signer, keys, undo=False), "after")
            written = demo.fingerprint(a)
            self.assertEqual(demo.controller(a), "not_authorized")
            self.assertEqual(demo.controller(a), "idle")
            self.assertEqual(demo.fingerprint(a), written)


@unittest.skipUnless(demo.Ed25519PrivateKey is not None and
                     hasattr(demo.Ed25519PublicKey, "public_bytes_raw"),
                     "optional Ed25519 public_bytes_raw unavailable")
class WitnessedRecovery(unittest.TestCase):
    def setUp(self):
        lab = demo.laboratory(witnessed=True)
        machines, signer, keys = lab.__enter__()
        self.addCleanup(lab.__exit__, None, None, None)
        self.a, self.b = machines["A"], machines["B"]
        self.packet, self.auth = demo.proposal(self.a, signer, keys)
        self.other = self.image(self.b)

    @staticmethod
    def image(device):
        files = [device.path(name) for name in
                 ("AGENTS.md", "before.bak", "state.json", "witness.json")]
        result = {}
        for path in files + [device.ledger.path]:
            if path.exists():
                info = path.stat()
                result[path] = (path.read_bytes(), info.st_ino, info.st_mtime_ns)
            else:
                result[path] = None
        return result

    @staticmethod
    def replay(image):
        # Restore only the five local files. The independent witness stays current.
        for path, saved in image.items():
            if saved is None:
                path.unlink(missing_ok=True)
            else:
                path.write_bytes(saved[0])

    def assert_stopped(self):
        expected = self.image(self.a)
        for op, args in ((demo.preview, (self.packet,)), (demo.install, (self.packet, self.auth)),
                         (demo.recover, ())):
            with self.subTest(operation=op.__name__):
                with self.assertRaises(demo.Rejected):
                    op(demo.reopen(self.a), *args)
                self.assertEqual(self.image(self.a), expected)
        self.assertEqual(demo.controller(self.a), "failed")
        self.assertEqual(self.image(self.a), expected)
        self.assertEqual(demo.preview(demo.reopen(self.b), self.packet), ("conflict", None))
        self.assertEqual(demo.recover(demo.reopen(self.b)), "idle")
        self.assertEqual(self.image(self.b), self.other)

    def check_rollback(self, phase):
        snapshots = {"initial": self.image(self.a)}

        def capture(point):
            if point in ("before", "after"):
                snapshots[point] = self.image(self.a)
            if phase == "paused" and point == "after":
                raise InterruptedError

        if phase == "accepted":
            self.assertEqual(demo.install(self.a, self.packet, self.auth, checkpoint=capture), "accepted")
        else:
            with self.assertRaises(InterruptedError):
                demo.install(self.a, self.packet, self.auth, checkpoint=capture)
            self.assertEqual(demo.recover(self.a), "restored")
        self.assertEqual(self.a.state()[0]["phase"], phase)
        current = self.image(self.a)
        for point in ("initial", "before", "after"):
            with self.subTest(snapshot=point):
                self.replay(snapshots[point])
                self.assert_stopped()

        self.replay(current)
        self.assertEqual(demo.controller(self.a), "idle")
        if phase == "accepted":
            self.assertEqual(demo.preview(demo.reopen(self.a), self.packet), ("same", None))
        else:
            with self.assertRaisesRegex(demo.Rejected, "paused"):
                demo.install(demo.reopen(self.a), self.packet, self.auth)

    def test_full_local_rollback_after_acceptance(self):
        self.check_rollback("accepted")

    def test_full_local_rollback_after_pause(self):
        self.check_rollback("paused")

    def check_reconnect(self, edit):
        self.a.peer.server.online = False
        self.assert_stopped()
        self.a.peer.server.online = True

        def interrupt(point):
            if point == "after":
                raise InterruptedError

        with self.assertRaises(InterruptedError):
            demo.install(self.a, self.packet, self.auth, checkpoint=interrupt)
        self.assertEqual(self.a.read(), demo.fixture(demo.NEW))
        self.a.peer.server.online = False
        if edit:
            self.a.put("AGENTS.md", self.a.read() + b"later notes\r\n", self.a.read())
        written = demo.fingerprint(self.a)
        self.assert_stopped()
        self.a.peer.server.online = True
        self.assertEqual(demo.controller(self.a), "preserved" if edit else "restored")
        self.assertEqual(demo.controller(self.a), "idle")
        if edit:
            self.assertEqual(demo.fingerprint(self.a), written)
        else:
            self.assertEqual(self.a.read(), demo.fixture(demo.OLD))
        self.assertEqual(self.a.state()[0]["phase"], "paused")
        self.assertEqual(self.image(self.b), self.other)

    def test_reconnect_allows_authorized_recovery(self):
        self.check_reconnect(edit=False)

    def test_reconnect_preserves_intervening_edit(self):
        self.check_reconnect(edit=True)

    def test_stale_forged_wrong_scope_and_late_receipts(self):
        peer = self.a.peer
        server = peer.server
        old = server.respond("old", server.ledger.current, None)
        original = self.image(self.a)

        def wrong_scope(nonce, prior, proposed):
            return demo.signed(server.key, demo.receipt(self.b.peer.binding, nonce, prior, proposed))

        def wrong_key(nonce, prior, proposed):
            return demo.signed(self.b.peer.server.key, demo.receipt(peer.binding, nonce, prior, proposed))

        for respond in (lambda *args: old, wrong_scope, wrong_key, lambda *args: {"body": {}}):
            with patch.object(server, "respond", side_effect=respond):
                with self.assertRaises(demo.Rejected):
                    demo.install(self.a, self.packet, self.auth)
                self.assertEqual(self.image(self.a), original)
        with patch.object(demo.time, "monotonic", side_effect=[0, demo.REPLY_LIMIT + 1]):
            with self.assertRaisesRegex(demo.Rejected, "offline"):
                demo.recover(self.a)
        self.assertEqual(self.image(self.a), original)

    def test_offline_never_opens_sqlite_or_uses_cached_result(self):
        self.assertEqual(demo.preview(self.a, self.packet)[0], "upgrade")
        self.a.peer.server.online = False
        with patch.object(demo.offline_store.Store, "_connect", side_effect=AssertionError):
            for op in (lambda: demo.install(self.a, self.packet, self.auth),
                       lambda: demo.recover(self.a), lambda: demo.preview(self.a, self.packet)):
                with self.assertRaisesRegex(demo.Rejected, "offline"):
                    op()
        self.assertIsNone(self.a.read("before.bak"))

    def test_lost_acceptance_receipt_keeps_target_and_blocks_retry(self):
        server = self.a.peer.server
        send = server.respond

        def drop(nonce, prior, proposed):
            reply = send(nonce, prior, proposed)
            if proposed and proposed.phase == "accepted":
                raise TimeoutError
            return reply

        with patch.object(server, "respond", side_effect=drop):
            with self.assertRaisesRegex(demo.Rejected, "offline"):
                demo.install(self.a, self.packet, self.auth)
        self.assertEqual(self.a.read(), demo.fixture(demo.NEW))
        self.assertEqual(server.ledger.current.phase, "accepted")
        self.assertEqual(json.loads(self.a.read("state.json"))["phase"], "prepared")
        self.assert_stopped()

    def test_disconnect_after_prepare_requires_fresh_check(self):
        original = demo.fingerprint(self.a)

        def offline(position):
            if position == "before":
                self.a.peer.server.online = False

        with self.assertRaisesRegex(demo.Rejected, "offline"):
            demo.install(self.a, self.packet, self.auth, checkpoint=offline)
        self.assertEqual(demo.fingerprint(self.a), original)
        self.assert_stopped()
        self.a.peer.server.online = True
        self.assertEqual(demo.controller(self.a), "unchanged")
        self.assertEqual(demo.fingerprint(self.a), original)

    def test_reopen_cannot_drop_witness_or_change_pin(self):
        original = self.image(self.a)
        wrong = demo.replace(self.a.peer, public=self.b.peer.public)
        for peer in (None, wrong, self.b.peer):
            with self.assertRaises(demo.Rejected):
                demo.recover(demo.reopen(demo.replace(self.a, peer=peer)))
            self.assertEqual(self.image(self.a), original)


if __name__ == "__main__":
    unittest.main()
