"""Offline checks. All network-like paths are intercepted before filesystem I/O."""
import hashlib
import json
import os
from pathlib import Path
import stat
import subprocess
import sys
import tempfile
import types
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "adapters" / "windows"))
import health_snapshot as adapter


class SnapshotTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name).resolve()
        self.config = self.root / "private.json"
        self.out = self.root / "index.html"
        self.repo = self.root / "repo"
        self.file = self.root / "board.py"
        self.data = dict(repo=str(self.repo), target="a" * 40,
                         files={"atlas.board.py": str(self.file)}, bases={}, verified={})

    def save(self):
        raw = json.dumps(self.data).encode()
        self.config.write_bytes(raw)
        return hashlib.sha256(raw).hexdigest()

    def test_no_baseline(self):
        for status in ("upgrade", "custom", "conflict"):
            with self.assertRaises(ValueError):
                adapter.health.render({"target": "a" * 40, "items": [
                    dict(id="rules", status=status, base=None)]})

    def test_reject_before_lookup(self):
        for name in (r"\\invalid.test\share\file", r"\\?\C:\test", r"\\.\pipe\dummy"):
            unsafe = Path(name)
            for key in ("config", "output", "repo", "file"):
                self.data["repo"] = name if key == "repo" else str(self.repo)
                self.data["files"]["atlas.board.py"] = name if key == "file" else str(self.file)
                pin = self.save()
                with patch.object(Path, "resolve", side_effect=AssertionError), \
                     patch.object(Path, "stat", side_effect=AssertionError), \
                     patch.object(Path, "lstat", side_effect=AssertionError), \
                     patch.object(adapter.health, "_path", side_effect=lambda p: p) as safe, \
                     patch.object(adapter.health, "_read", return_value=json.dumps(self.data).encode()), \
                     self.assertRaises(ValueError):
                    adapter.snapshot(unsafe if key == "config" else self.config, pin,
                                     unsafe if key == "output" else self.out)
                self.assertNotIn(unsafe, [c.args[0] for c in safe.call_args_list])

    def test_junction_before_resolve(self):
        pin = self.save()
        original = Path.lstat

        def fake(path):
            if path == self.repo:
                return types.SimpleNamespace(st_mode=stat.S_IFDIR,
                                             st_file_attributes=stat.FILE_ATTRIBUTE_REPARSE_POINT)
            if self.repo in path.parents:
                raise AssertionError("Traversed reparse point")
            return original(path)

        with patch.object(Path, "lstat", fake), patch.object(Path, "resolve", side_effect=AssertionError), \
             self.assertRaises(ValueError):
            adapter.snapshot(self.config, pin, self.out)

    @unittest.skipUnless(os.name == "nt", "Windows adapter")
    def test_optional_probe(self):
        atlas = self.root / "AgentAtlas"
        (atlas / "app").mkdir(parents=True)
        (atlas / "app" / "start.py").touch()
        with patch.dict(os.environ, LOCALAPPDATA=str(self.root)), patch.object(subprocess, "run") as run:
            run.return_value.returncode = 0
            for value, state in [(b"Running", "running"), (b"Stopped", "unreachable"), (b"x", "unknown")]:
                run.return_value.stdout = value
                self.assertEqual(adapter.atlas_health(), state)
            run.side_effect = subprocess.TimeoutExpired("test", 6)
            self.assertEqual(adapter.atlas_health(), "unknown")
            (atlas / "paused").touch()
            run.reset_mock()
            self.assertEqual(adapter.atlas_health(), "paused")
            run.assert_not_called()

    def test_local_git_and_pin(self):
        self.repo.mkdir()

        def git(*args):
            env = {k: v for k, v in os.environ.items() if not k.upper().startswith("GIT_")}
            env.update(GIT_CONFIG_GLOBAL=os.devnull, GIT_CONFIG_NOSYSTEM="1", GIT_ALLOW_PROTOCOL="")
            return subprocess.check_output(["git", "-c", "user.name=Example", "-c",
                                            "user.email=test@example.invalid", "-c",
                                            "core.autocrlf=false", *args], cwd=self.repo, env=env).decode().strip()

        git("init", "-q", "-b", "main", "--template=")
        key = "atlas.board.py"
        file = self.repo / adapter.versions.FILES[key]
        file.parent.mkdir(parents=True)
        self.file.write_bytes(b"private-canary")
        file.write_bytes(self.file.read_bytes())
        git("add", ".")
        git("commit", "-qm", "test")
        self.data["target"] = self.data["bases"][key] = git("rev-parse", "HEAD")
        self.data["verified"][key] = hashlib.sha256(self.file.read_bytes()).hexdigest()
        pin = self.save()
        adapter.snapshot(self.config, pin, self.out)
        page = self.out.read_text("utf8")
        self.assertIn('"evidence":"match"', page)
        self.assertNotIn("private-canary", page)
        self.assertNotIn(str(self.root), page)
        self.file.write_bytes(b"edited")
        adapter.snapshot(self.config, pin, self.out, replace=True)
        page = self.out.read_text("utf8")
        self.assertIn('"evidence":"changed"', page)
        self.assertIn('"status":"custom"', page)
        with self.assertRaises(ValueError):
            adapter.snapshot(self.config, "0" * 64, self.out, replace=True)
        file.write_bytes(b"drift")
        with self.assertRaises(ValueError):
            adapter.snapshot(self.config, pin, self.out, replace=True)
        self.assertEqual(self.out.read_text("utf8"), page)
