"""Synthetic inputs only."""
from copy import deepcopy
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
import device_status as ds

A, B, C = "a" * 40, "b" * 40, "c" * 40
NOW = "2030-01-01T00:00:00Z"
LATER = "2030-01-02T00:00:00Z"
TEXT = "## 周期任务\n查花盆。\n\n## 同级会话协作\n查书单。\n\n## 其他\n附注。\n"
SOURCES = {A: TEXT, B: TEXT.replace("附注", "注释"), C: TEXT.replace("书单", "书架")}
R, P = ds.IDS


class TestStatus(unittest.TestCase):
    def setUp(self):
        self.inputs = {k: [A, True, True, True, "none"] for k in ds.IDS}
        self.row = ds.build("work", self.inputs, SOURCES, NOW)
        self.raw = ds.change("work", self.row, SOURCES, NOW, expected=None, current=None)

    def write(self, evidence):
        row = ds.build("work", evidence, SOURCES, LATER)
        return ds.change("work", row, SOURCES, LATER, expected=self.raw, current=self.raw)

    def test_round_trip_and_public_normalization(self):
        self.assertEqual(ds.parse(self.raw), self.row)
        self.assertEqual(ds.public_index(TEXT), ds.public_index(TEXT.replace("\n", "\r\n")))
        self.assertEqual(ds.public_index(TEXT), ds.public_index(SOURCES[B]))
        self.assertEqual(ds.demo()["work"]["items"], {R: "same", P: "review"})
        self.assertEqual(ds.demo()["personal"]["items"], {R: "same"})

    def test_no_clock_or_unrelated_commits(self):
        self.assertIsNone(self.write(self.inputs))
        self.inputs[P][0] = B
        self.assertIsNone(self.write(self.inputs))
        self.inputs[R][1] = False
        raw = self.write(self.inputs)
        self.assertEqual(ds.parse(raw)["components"][1]["version"], A)
        self.assertEqual(ds.assess("work", raw, SOURCES, C, LATER)["items"], {P: "review"})

    def test_missing_stale_offline_and_reconnect(self):
        for raw, online, now, expected in [
            (None, True, NOW, "missing"), (self.raw, False, NOW, "offline"),
            (self.raw, True, "2030-01-31T00:00:00Z", "stale")]:
            self.assertEqual(ds.assess("work", raw, SOURCES, C, now, online=online),
                             dict(status=expected, items={}))
        self.assertEqual(ds.assess("work", self.raw, SOURCES, C, LATER)["items"][P], "review")

    def test_unaccepted_partial_failure_and_recovery(self):
        for installed, error, result in [(False, "none", "not_installed"),
                                          (True, "none", "verify"),
                                          (True, "partial", "partial"),
                                          (True, "failed", "failed"),
                                          (False, "unknown", "unknown"),
                                          (True, "conflict", "conflict")]:
            self.inputs[P] = [C, True, installed, False, error]
            raw = self.write(self.inputs)
            self.assertEqual(ds.assess("work", raw, SOURCES, C, LATER)["items"],
                             {P: result, R: "same"})
        self.inputs[P] = [C, True, True, True, "none"]
        self.assertEqual(ds.assess("work", self.write(self.inputs), SOURCES, C, LATER)["items"][P],
                         "same")

    def test_changed_target_prevents_create_or_update(self):
        for before, current in [(None, self.raw), (self.raw, None), (self.raw, self.raw + b" ")]:
            with self.assertRaises(ValueError):
                ds.change("work", self.row, SOURCES, NOW, expected=before, current=current)
        with self.assertRaises(ValueError):
            ds.change("personal", self.row, SOURCES, NOW, expected=self.raw, current=self.raw)

    def test_reject_unknowns_conflicts_and_free_text(self):
        for field, value in [("notes", "garden"), ("sha256", "1" * 64), ("version", "e" * 40),
                             ("installed", False), ("subscribed", 1), ("error", "custom"),
                             ("error", "failed"), ("id", P)]:
            obj = deepcopy(self.row)
            obj["components"][0][field] = value
            with self.assertRaises(ValueError):
                ds.validate(obj, "work", SOURCES, NOW)
        for field, value in [("host", "garden"), ("schema", True), ("device", "d1"),
                             ("updated_at", LATER), ("components", [])]:
            with self.assertRaises(ValueError):
                ds.validate(dict(self.row, **{field: value}), "work", SOURCES, NOW)

    def test_duplicate_fields_and_untrusted_history(self):
        with self.assertRaises(ValueError):
            ds.parse(b'{"schema": 1, "schema": 1}')
        with self.assertRaises(ValueError):
            ds.change("work", self.row, SOURCES, NOW, expected=b"{}", current=b"{}")
        with self.assertRaises(ValueError):
            ds.assess("work", self.raw, {C: TEXT}, C, NOW)

    def test_reject_ambiguous_source(self):
        for source in [TEXT + TEXT, TEXT.replace("查书单。", ""), TEXT.replace("## 其他", "其他"),
                       TEXT.replace("## 周期任务", "## 任务"), "~~~\n" + TEXT + "~~~\n"]:
            with self.assertRaises(ValueError):
                ds.public_index(source)


if __name__ == "__main__":
    unittest.main()
