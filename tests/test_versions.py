"""Offline black-box tests. Only synthetic repositories and local files are used."""
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest


TOOL = Path(__file__).resolve().parents[1] / "tools" / "versions.py"
BOARD = "atlas.board.py"
MONITOR = "atlas.monitor.py"
PM = "codex.project-management"
HD = "dsh.harness-dispatch"
ALT = "antigravity.project-management"
PRIVATE = b"LOCAL_ONLY_73"
BOARD_SRC = "adapters/windows/atlas/board.py"
PM_SRC = "adapters/windows/skills/project-management/SKILL.md"


def sha(data):
    return hashlib.sha256(data).hexdigest()


def block(body):
    start = f"<!-- ai-workstation:begin v1 sha256={sha(body)} -->\n".encode()
    return PRIVATE + b"\n" + start + body + b"<!-- ai-workstation:end -->\n" + PRIVATE


def put(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(data)
    return path


class VersionsTest(unittest.TestCase):
    @staticmethod
    def git(repo, *args):
        return subprocess.check_output(
            ["git", *args], cwd=repo, env=VersionsTest.env,
            encoding="utf-8", timeout=20, stderr=subprocess.PIPE,
        ).strip()

    @classmethod
    def setUpClass(cls):
        tmp = tempfile.TemporaryDirectory()
        cls.addClassCleanup(tmp.cleanup)
        cls.seed = Path(tmp.name).resolve()
        cls.env = {k: v for k, v in os.environ.items() if not k.upper().startswith("GIT_")}
        cls.env.update(GIT_CONFIG_NOSYSTEM="1", GIT_CONFIG_GLOBAL=os.devnull,
                       GIT_ALLOW_PROTOCOL="", GIT_TERMINAL_PROMPT="0",
                       GIT_AUTHOR_NAME="Demo", GIT_COMMITTER_NAME="Demo",
                       GIT_AUTHOR_EMAIL="demo@example.invalid",
                       GIT_COMMITTER_EMAIL="demo@example.invalid")
        cls.git(cls.seed, "init", "-q", "-b", "main", "--template=")

        def commit(name, changes):
            for path, data in changes.items():
                put(cls.seed / path, data)
            cls.git(cls.seed, "add", ".")
            cls.git(cls.seed, "commit", "-qm", name)
            return cls.git(cls.seed, "rev-parse", "HEAD")

        cls.old = commit("first", {
            BOARD_SRC: b"# board one\n",
            "adapters/windows/atlas/monitor.py": b"# monitor\n",
            "adapters/windows/skills/harness-dispatch/SKILL.md": b"# harness\n",
            PM_SRC: b"# first\n", "agents/common.md": b"rule one\n",
        })
        cls.middle = commit("second", {PM_SRC: b"# second\n"})
        cls.latest = commit("third", {
            BOARD_SRC: b"# board three\n", PM_SRC: b"# third\n",
            "agents/common.md": b"rule three\n",
        })

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name).resolve()
        self.repo = self.root / "SYNTHETIC_SOURCE"
        shutil.copytree(self.seed, self.repo)
        self.local = self.root / "PRIVATE_DEVICE 甲"
        self.board = put(self.local / "board.py", b"# board one\n")
        self.rules = put(self.local / "AGENTS.md", block(b"rule one\n"))
        self.pm = put(self.local / "project-management/SKILL.md", b"# second\n")

    def snapshot(self):
        return {p: p.read_bytes() if p.is_file() else None for p in self.local.rglob("*")}

    def check_cli(self, *args, items=None, target=None, reject=False, plain=False):
        before = self.snapshot()
        selected = items or {BOARD: self.board}
        cmd = [sys.executable, "-I", "-B", "-X", "utf8", TOOL,
               "--repo", self.repo, "--target", target or self.latest]
        for key, path in selected.items():
            cmd.extend(["--item", f"{key}={path}"])
        if not plain:
            cmd.append("--json")
        result = subprocess.run([*cmd, *args], cwd=self.root, env=self.env,
                                capture_output=True, encoding="utf-8", timeout=30)
        self.assertEqual(before, self.snapshot())
        output = result.stdout + result.stderr
        self.assertEqual(result.returncode, 2 if reject else 0, output)
        for secret in ("Traceback", self.local.name, self.repo.name, PRIVATE.decode(),
                       "board one", "rule one", sha(PRIVATE), sha(self.rules.read_bytes())):
            self.assertNotIn(secret, output)
        if reject:
            self.assertNotIn('"items"', output)
            return
        if plain:
            self.assertRegex(result.stdout, r"[\u4e00-\u9fff]")
            return
        report = json.loads(result.stdout)
        self.assertEqual(report["target"], target or self.latest)
        rows = {row["id"]: row for row in report["items"]}
        self.assertEqual(set(rows), set(selected))
        self.assertEqual(len(rows), len(report["items"]))
        for row in rows.values():
            self.assertTrue(row["reason"])
            self.assertTrue(row["next"])
        return {key: (row["base"], row["status"]) for key, row in rows.items()}

    def test_six_states_with_per_component_bases(self):
        hd = put(self.local / "harness-dispatch/SKILL.md", PRIVATE)
        other = put(self.local / "other/project-management/SKILL.md", b"# third\n")
        self.board.write_bytes(PRIVATE)
        items = {PM: self.pm, ALT: other, HD: hd, BOARD: self.board,
                 MONITOR: self.local / "monitor.py", "rules": self.rules}
        result = self.check_cli("--base", f"{PM}={self.middle}", "--base", f"{HD}={self.old}",
                                "--base", f"{BOARD}={self.old}", items=items)
        self.assertEqual(result, {
            PM: (self.middle, "upgrade"), ALT: (None, "same"), HD: (self.old, "custom"),
            BOARD: (self.old, "conflict"), MONITOR: (None, "missing"), "rules": (None, "unknown"),
        })

    def test_missing_skill_directory_only_below_existing_root(self):
        skill = self.local / "harness-dispatch" / "SKILL.md"
        result = self.check_cli("--base", f"{BOARD}={self.old}",
                                items={HD: skill, BOARD: self.board})
        self.assertEqual(result, {HD: (None, "missing"), BOARD: (self.old, "upgrade")})
        self.assertFalse(skill.parent.exists())
        skill.parent.mkdir()
        self.assertEqual(self.check_cli(items={HD: skill}), {HD: (None, "missing")})
        for bad in (self.local / "absent" / "harness-dispatch" / "SKILL.md",
                    self.local / "wrong" / "SKILL.md", self.local / "absent" / "board.py"):
            key = BOARD if bad.name == "board.py" else HD
            self.check_cli(items={PM: self.pm, key: bad}, reject=True)

    def test_no_inferred_baseline_and_no_implicit_scope(self):
        self.rules.write_bytes(b"\xff")
        self.assertEqual(self.check_cli(), {BOARD: (None, "unknown")})
        self.check_cli(plain=True)
        self.board.write_bytes(b"# board three\n")
        self.assertEqual(self.check_cli("--base", f"{BOARD}={self.old}"), {BOARD: (self.old, "same")})

    def test_verified_manifest_and_drift(self):
        manifest = put(self.local / "baseline.json", json.dumps({BOARD: self.old, PM: self.middle}).encode())
        pinned = sha(manifest.read_bytes())
        args = ("--baseline", manifest, "--expect", pinned)
        items = {BOARD: self.board, PM: self.pm}
        self.assertEqual(self.check_cli(*args, items=items),
                         {BOARD: (self.old, "upgrade"), PM: (self.middle, "upgrade")})
        self.check_cli("--baseline", manifest, items=items, reject=True)
        self.check_cli(*args, "--base", f"{PM}={self.middle}", items=items, reject=True)
        manifest.write_bytes(manifest.read_bytes() + b"\n")
        self.check_cli(*args, items=items, reject=True)

    def test_only_managed_rules_count(self):
        args = ("--base", f"rules={self.old}")
        for data, expected in ((block(b"rule one\n"), "upgrade"),
                               (block(b"rule three\n"), "same"),
                               (b"rule three\n", "unknown"),
                               (block(b"rule one\n").replace(b"one", b"two"), "unknown"),
                               (block(b"rule one\n") * 2, "unknown")):
            with self.subTest(expected=expected):
                self.rules.write_bytes(data)
                self.assertEqual(self.check_cli(*args, items={"rules": self.rules}),
                                 {"rules": (self.old, expected)})
        self.rules.write_bytes(block(b"rule three\n"))
        put(self.local / "AGENTS.override.md", PRIVATE)
        self.assertEqual(self.check_cli(items={"rules": self.rules}), {"rules": (None, "unknown")})

    def test_reject_write_flags_bad_ids_duplicate_items_and_wrong_names(self):
        wrong = put(self.local / "other/SKILL.md", PRIVATE)
        for extra in (("--apply",), ("--item", f"{BOARD}={self.board}"),
                      ("--item", f"{PM}={wrong}"), ("--item", f"rules={self.board}"),
                      ("--item", f"other={self.board}"), ("--base", f"{BOARD}=main")):
            with self.subTest(option=extra[0]):
                self.check_cli(*extra, reject=True)

    def test_pinned_clean_main_and_remote_tracking_ref(self):
        for bad in (self.old, self.latest[:8], "main"):
            self.check_cli(target=bad, reject=True)
        self.git(self.repo, "update-ref", "refs/remotes/origin/main", self.old)
        self.check_cli(reject=True)
        self.git(self.repo, "update-ref", "refs/remotes/origin/main", self.latest)
        self.check_cli()
        put(self.repo / BOARD_SRC, PRIVATE)
        self.check_cli(reject=True)

    def test_side_parent_is_not_a_first_parent_baseline(self):
        tree = self.git(self.repo, "rev-parse", "HEAD^{tree}")
        side = self.git(self.repo, "commit-tree", tree, "-p", self.old, "-m", "side")
        merge = self.git(self.repo, "commit-tree", tree, "-p", self.latest, "-p", side, "-m", "merge")
        self.git(self.repo, "update-ref", "refs/heads/main", merge)
        self.check_cli("--base", f"{BOARD}={self.old}", target=merge)
        self.check_cli("--base", f"{BOARD}={side}", target=merge, reject=True)

    def test_reject_linked_target_without_partial_results(self):
        try:
            os.link(self.board, self.local / "alias")
        except OSError as exc:
            self.skipTest(f"Hard links unavailable ({exc.strerror})")
        self.check_cli(items={PM: self.pm, BOARD: self.board}, reject=True)

    def test_reject_linked_parent(self):
        alias = self.root / "alias"
        try:
            if sys.platform == "win32":
                from _winapi import CreateJunction
                CreateJunction(str(self.local), str(alias))
            else:
                alias.symlink_to(self.local, target_is_directory=True)
        except (ImportError, OSError):
            self.skipTest("Directory links unavailable")
        self.check_cli(items={BOARD: alias / "board.py"}, reject=True)
        self.check_cli(items={PM: self.pm, HD: alias / "harness-dispatch" / "SKILL.md"},
                       reject=True)


if __name__ == "__main__":
    unittest.main()
