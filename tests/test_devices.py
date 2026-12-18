"""Offline subscription tests. All files, commits and device records are fictional."""
import copy
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))
import devices as planner

BOARD = "atlas.board.py"
MONITOR = "atlas.monitor.py"
TARGET = "b" * 40
SECRET = "private-marker-for-test"


def example(kind):
    return planner.load(ROOT / "examples" / "devices" / (kind + ".json"))


def results(profile, keys=None, evidence=None):
    rows = planner.plan(profile, evidence or planner.exercise(profile["kind"]), keys)["items"]
    return {item["id"]: item for item in rows}


class Devices(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name).resolve()
        self.profile = self.root / "device.json"
        self.report = self.root / "report.json"
        self.data = {"target": TARGET, "items": [dict(id=BOARD, base="a" * 40, status="upgrade",
                                                     reason=SECRET, next=SECRET)]}
        self.profile.write_text(json.dumps(example("work")), encoding="utf8")
        self.report.write_text(json.dumps(self.data), encoding="utf8")

    def snapshot(self):
        return {str(p): p.read_bytes() for p in self.root.rglob("*") if p.is_file()}

    def cli(self, *args, bad=False):
        before = self.snapshot()
        cmd = [sys.executable, "-I", "-B", "-X", "utf8", ROOT / "tools/devices.py", *args, "--json"]
        run = subprocess.run(cmd, cwd=self.root, capture_output=True, encoding="utf8", timeout=20)
        self.assertEqual(before, self.snapshot())
        self.assertEqual(run.returncode, 2 if bad else 0, run.stderr)
        for value in (SECRET, str(self.root), "Traceback"):
            self.assertNotIn(value, run.stdout + run.stderr)
        if bad:
            self.assertFalse(run.stdout)
        else:
            data = json.loads(run.stdout)
            self.assertTrue(data["preview_only"])
            return data

    def flags(self):
        return ["--profile", self.profile, "--report", self.report, "--target", TARGET,
                "--expect", hashlib.sha256(self.report.read_bytes()).hexdigest()]

    def test_catalog_sources_and_scope(self):
        catalog = self.cli("--catalog")["catalog"]
        self.assertEqual(set(planner.SCOPES), {c["scope"] for c in catalog.values()})
        self.assertEqual(set(planner.versions.FILES), {k for k, c in catalog.items()
                                                     if c["source"] in planner.versions.FILES.values()})
        for item in catalog.values():
            if item["scope"] == "private":
                self.assertIsNone(item["source"])
                self.assertEqual(item["publication"], "local")
            else:
                self.assertTrue((ROOT / item["source"]).exists())

    def test_one_release_four_decisions(self):
        result = self.cli("--demo", "--only", BOARD)
        self.assertTrue(result["demo"])
        self.assertEqual([d["kind"] for d in result["devices"]], list(planner.KINDS))
        self.assertEqual([d["items"][0]["decision"] for d in result["devices"]],
                         ["upgrade", "conflict", "skip", "permission"])
        for device in result["devices"]:
            self.assertEqual([r["id"] for r in device["items"]], [BOARD])

    def test_reuse_three_way_comparator(self):
        rows = [item for kind in planner.KINDS for item in planner.exercise(kind).values()]
        self.assertEqual(set(planner.versions.ADVICE), {x["status"] for x in rows})

    def test_report_pin_and_scope(self):
        flags = self.flags()
        result = self.cli(*flags)
        self.assertFalse(result["demo"])
        rows = {r["id"]: r for r in result["devices"][0]["items"]}
        self.assertEqual(rows[BOARD]["decision"], "upgrade")
        self.assertEqual(rows["rules"]["decision"], "unknown")
        self.report.write_bytes(self.report.read_bytes() + b" ")
        self.cli(*flags, bad=True)
        flags = self.flags()
        flags[5] = "c" * 40
        self.cli(*flags, bad=True)

    def test_missing_and_custom_never_assume_upgrade(self):
        profile = example("work")
        for status in ("custom", "conflict", "unknown", "missing", "same"):
            self.data["items"][0]["status"] = status
            evidence = planner.report(self.data, TARGET)
            self.assertEqual(results(profile, [BOARD], evidence)[BOARD]["decision"], status)

    def test_no_implicit_dependency_and_hold(self):
        p = example("work")
        row = results(p, [MONITOR])[MONITOR]
        self.assertEqual(row["decision"], "blocked")
        self.assertIn("outside:" + BOARD, row["reasons"])
        self.assertEqual(results(p)["mobile"]["decision"], "hold")
        p["hold"].append(BOARD)
        q = results(p)
        self.assertEqual(q[BOARD]["decision"], "hold")
        self.assertIn("pending:" + BOARD, q[MONITOR]["reasons"])
        self.assertEqual(results(example("home"))["health"]["decision"], "blocked")

    def test_reference_private_and_restricted(self):
        p = example("personal")
        self.assertEqual(results(p)["private"]["decision"], "private")
        self.assertEqual(results(p)["workflow"]["decision"], "reference")
        self.assertEqual(results(example("work"))["peer"]["decision"], "manual")
        self.assertEqual(results(example("work"), ["private"])["private"]["decision"], "skip")

    def test_permissions_are_per_item(self):
        p = example("work")
        for caps in ([], ["read-files"], ["read-tasks", "desktop-control"]):
            p["reviewed"][BOARD] = caps
            self.assertEqual(results(p)[BOARD]["decision"], "permission")
        del p["reviewed"][BOARD]
        self.assertEqual(results(p)[BOARD]["decision"], "permission")

    def test_catalog_dependency_errors(self):
        with patch.dict(planner.CATALOG, copy.deepcopy(planner.CATALOG)):
            for dep in (MONITOR, "no-such-component"):
                planner.CATALOG[BOARD]["requires"] = [dep]
                with self.assertRaises(ValueError):
                    planner.order()

    def test_profile_boundaries(self):
        for update in ({"schema": True}, {"subscribe": [SECRET]}, {"kind": SECRET},
                       {"extra": SECRET}, {"hold": ["private"]}, {"subscribe": [BOARD, BOARD]},
                       {"reviewed": {BOARD: [SECRET]}}):
            with self.assertRaises(ValueError):
                planner.profile({**example("work"), **update})
        self.profile.write_text('{"kind":"work","kind":"home"}', encoding="utf8")
        self.cli(*self.flags(), bad=True)

    def test_inconsistent_and_untrusted_evidence(self):
        for update in ({"base": None}, {"base": TARGET}, {"status": "installed"},
                       {"id": "private"}, {"permissions": ["read-tasks"]}, {"path": SECRET}):
            bad = {**self.data, "items": [{**self.data["items"][0], **update}]}
            with self.assertRaises(ValueError):
                planner.report(bad, TARGET)
        self.data["items"] *= 2
        with self.assertRaises(ValueError):
            planner.report(self.data, TARGET)

    def test_no_write_switch_or_ambiguous_mode(self):
        for flags in (["--demo", "--apply"], ["--demo", "--only", SECRET],
                      ["--demo", "--only", BOARD, "--only", BOARD], ["--demo", "--report", self.report],
                      ["--catalog", "--profile", self.profile]):
            self.cli(*flags, bad=True)

    def test_unsafe_files(self):
        shadow = self.root / "linked.json"
        os.link(self.profile, shadow)
        self.cli("--demo", "--profile", shadow, bad=True)
        with patch.object(planner.health, "_local", side_effect=AssertionError):
            with self.assertRaises(ValueError):
                planner.health._lexical(Path(r"\\invalid.test\share\device.json"))


if __name__ == "__main__":
    unittest.main()
