"""Exercise the public CLI against a disposable checkout and synthetic rules."""
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile
import unittest


ROOT = Path(__file__).resolve().parents[1]
FIRST = "第一版通用规则".encode()
SECOND = "第二版通用规则".encode()
LOCAL = "\ufeff# 本机保留\r\n末行无换行".encode()


class RulesTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name).resolve()
        self.tool = self.root / "tools" / "rules.py"
        self.source = self.root / "agents" / "common.md"
        self.target = self.root / "本地 规则" / "AGENTS.md"
        for path in self.tool, self.source, self.target:
            path.parent.mkdir()
        shutil.copyfile(ROOT / "tools" / "rules.py", self.tool)
        self.source.write_bytes(FIRST + b"\n")

    def cli(self, *args, target=None, reject=False):
        result = subprocess.run(
            [sys.executable, "-I", "-B", "-X", "utf8", self.tool,
             "--target", target or self.target, *args],
            cwd=self.root, capture_output=True, encoding="utf-8", timeout=15,
        )
        detail = result.stdout + result.stderr
        self.assertNotIn("Traceback", detail)
        if reject:
            self.assertIn(result.returncode, (1, 2), detail)
        else:
            self.assertEqual(result.returncode, 0, detail)
        return detail

    def snapshot(self):
        return {p: p.read_bytes() if p.is_file() else None
                for p in self.root.rglob("*")}

    def unchanged(self, *args, **kwargs):
        before = self.snapshot()
        output = self.cli(*args, **kwargs)
        self.assertEqual(self.snapshot(), before)
        return output

    def plan(self, *args):
        preview = self.unchanged(*args)
        ids = re.findall(r"^PLAN: ([a-f0-9]{64})$", preview, re.M)
        self.assertEqual(len(ids), 1, preview)
        return ids[0]

    def apply(self, *args):
        return self.cli(*args, "--apply", "--expect", self.plan(*args))

    def refuse(self, *args, **kwargs):
        # Check the preview itself so a missing plan cannot mask a missed conflict.
        self.unchanged(*args, reject=True, **kwargs)

    def install(self):
        lines = self.apply().splitlines()
        backups = [Path(line.removeprefix("BACKUP: ")) for line in lines
                   if line.startswith("BACKUP: ")]
        self.assertEqual(len(backups), 1, lines)
        backup = backups[0]
        self.assertEqual(backup.parent, self.target.parent)
        self.assertTrue(backup.is_file())
        return backup

    def test_preview_create_and_undo(self):
        self.assertIn(FIRST.decode(), self.unchanged())
        backup = self.install()
        self.assertIn(FIRST, self.target.read_bytes())
        self.unchanged("--apply")
        self.assertIn(FIRST.decode(), self.unchanged("--rollback", backup))
        self.refuse("--rollback", backup, "--rollback", backup)
        self.assertIn("--expect", self.unchanged("--rollback", backup, "--apply", reject=True))
        self.apply("--rollback", backup)
        self.assertFalse(self.target.exists())

    def test_bind_plan_to_target_contents_existence_path_and_source(self):
        plan = self.plan()
        self.assertIn("--expect", self.unchanged("--apply", reject=True))
        stale = ("--apply", "--expect", plan)
        self.assertIn("--expect", self.unchanged(*stale, target=self.root / "AGENTS.md", reject=True))
        self.source.write_bytes(SECOND + b"\n")
        self.assertIn("--expect", self.unchanged(*stale, reject=True))
        self.source.write_bytes(FIRST + b"\n")
        self.target.write_bytes(b"")
        self.assertIn("--expect", self.unchanged(*stale, reject=True))
        empty = self.plan()
        self.target.write_bytes(LOCAL)
        self.assertIn("--expect", self.unchanged("--apply", "--expect", empty, reject=True))

    def test_upgrade_preserves_user_bytes_on_both_sides(self):
        self.target.write_bytes(LOCAL)
        self.assertNotRegex(self.unchanged(), "本机保留|末行无换行")
        self.install()
        first = self.target.read_bytes()
        self.assertTrue(first.startswith(LOCAL))
        tail = b"\r\n# extra\r\nkeep this too"
        self.target.write_bytes(first + tail)
        self.source.write_bytes(SECOND + b"\n")
        preview = self.unchanged()
        self.assertIn(FIRST.decode(), preview)
        self.assertIn(SECOND.decode(), preview)
        self.assertNotRegex(preview, "本机保留|末行无换行|keep this too")
        backup = self.install()
        current = self.target.read_bytes()
        self.assertTrue(current.startswith(LOCAL) and current.endswith(tail))
        self.assertNotIn(FIRST, current)
        self.assertEqual(current.count(SECOND), 1)
        self.unchanged("--apply")
        self.assertNotRegex(self.unchanged("--rollback", backup), "本机保留|末行无换行|keep this too")
        self.apply("--rollback", backup)
        self.assertEqual(self.target.read_bytes(), first + tail)

    def test_restore_existing_empty_and_nonempty_files(self):
        for original in (b"", LOCAL, b"# keep\n"):
            with self.subTest(original=original):
                self.target.write_bytes(original)
                backup = self.install()
                self.apply("--rollback", backup)
                self.assertEqual(self.target.read_bytes(), original)

    def test_reject_changed_duplicate_and_incomplete_blocks(self):
        self.install()
        block = self.target.read_bytes()
        for bad in (block.replace(FIRST, SECOND), block + b"\n" + block,
                    block.split(FIRST)[0], block.split(FIRST)[1]):
            with self.subTest(bad=bad):
                self.target.write_bytes(bad)
                self.refuse()

    def test_reject_corrupt_or_unrelated_backup_and_current_drift(self):
        self.target.write_bytes(LOCAL)
        backup = self.install()
        installed = self.target.read_bytes()
        other = self.root / "AGENTS.md"
        other.write_bytes(installed)
        copied = self.root / backup.name
        copied.write_bytes(backup.read_bytes())
        for wrong in (backup, copied):
            self.refuse("--rollback", wrong, target=other)
        self.target.write_bytes(installed + b"\nnew local rule")
        self.refuse("--rollback", backup)
        self.target.write_bytes(installed)
        backup.write_bytes(backup.read_bytes() + b" ")
        self.refuse("--rollback", backup)

    def test_reject_rehashed_backup_missing_original_or_changing_user_text(self):
        self.target.write_bytes(LOCAL)
        backup = self.install()
        record = json.loads(backup.read_bytes())
        del record["before"]
        for invalid in (record, dict(record, before="other text")):
            data = json.dumps(invalid, sort_keys=True, separators=(",", ":")).encode()
            name = f".AGENTS.md.{hashlib.sha256(data).hexdigest()}.bak"
            forged = backup.with_name(name)
            forged.write_bytes(data)
            self.refuse("--rollback", forged)

    def test_reject_duplicate_body_and_busy_target(self):
        self.target.write_bytes(LOCAL + b"\n" + FIRST)
        self.refuse()
        self.target.write_bytes(LOCAL)
        self.target.chmod(0o400)
        try:
            self.refuse()
        finally:
            self.target.chmod(0o600)
        plan = self.plan()
        (self.target.parent / ".AGENTS.md.rules.lock").mkdir()
        self.unchanged("--apply", "--expect", plan, reject=True)

    def test_reject_bad_paths_content_and_abbreviated_apply(self):
        plan = self.plan()
        self.refuse("--app", "--expect", plan)
        self.refuse("--apply", "--apply", "--expect", plan)
        self.refuse("--apply", "--expect", plan, "--expect", plan)
        self.refuse("--target", self.root / "AGENTS.md")
        for path in (self.root / "missing" / "AGENTS.md", self.root / "other.md"):
            self.refuse(target=path)
        for data in (b"\xff", b"A\x00B\x00"):
            self.target.write_bytes(data)
            self.refuse()
        self.target.write_bytes(LOCAL)
        for data in (b"", b"<!-- ai-workstation:end -->\n"):
            self.source.write_bytes(data)
            self.refuse()

    def test_reject_hard_link(self):
        self.target.write_bytes(LOCAL)
        try:
            os.link(self.target, self.root / "alias")
        except OSError as exc:
            self.skipTest(f"Hard links unavailable ({exc.strerror})")
        self.refuse()

    @unittest.skipUnless(sys.platform == "win32", "Windows junctions only")
    def test_reject_windows_directory_junction(self):
        # CPython can create a junction even when symlinks require a privilege.
        try:
            from _winapi import CreateJunction
        except ImportError:
            self.skipTest("Junction helper unavailable")
        alias = self.root / "alias"
        try:
            CreateJunction(str(self.target.parent), str(alias))
        except OSError as exc:
            self.skipTest(f"Junctions unavailable ({exc.strerror})")
        self.refuse(target=alias / "AGENTS.md")

    def test_reject_symbolic_link_and_linked_directory(self):
        self.target.write_bytes(LOCAL)
        linked = self.root / "AGENTS.md"
        directory = self.root / "alias"
        try:
            linked.symlink_to(self.target)
            directory.symlink_to(self.target.parent, target_is_directory=True)
        except OSError as exc:
            self.skipTest(f"Symbolic links unavailable ({exc.strerror})")
        for path in (linked, directory / "AGENTS.md"):
            self.refuse(target=path)


if __name__ == "__main__":
    unittest.main()
