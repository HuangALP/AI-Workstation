import json
import runpy
import tempfile
import unittest
from pathlib import Path

api = runpy.run_path(str(Path(__file__).resolve().parents[1] / "tools/workstation.py"))
audit = api["audit"]


class HandoffTest(unittest.TestCase):
    def setUp(self):
        self.data = json.loads(api["DEMO"].read_text("utf-8"))

    def test_same_origin(self):
        result = audit(self.data)
        self.assertIn("已读清单 [list] ← note\n", result)
        self.assertIn("待核来源 summer", result)

    def test_correct_only_descendants(self):
        result = audit(self.data, ["note"])
        self.assertEqual(result.count("受更正影响"), 3)
        self.assertEqual(result.count("更正后复查"), 1)
        self.assertIn("[plan] ← plan\n", result)
        self.assertNotIn("更正后复查", audit(self.data))

    def test_returned_material_is_not_approval(self):
        for status in ("stale", "paused", "missing", "checked"):
            self.data["sources"][1]["status"] = status
            result = audit(self.data, ["result"])
            self.assertEqual("待核来源 summer" in result, status != "checked")
            self.assertIn("更正后复查", result)

    def test_cycle(self):
        self.data["items"][1]["from"] = ["list"]
        with self.assertRaisesRegex(ValueError, "成环"):
            audit(self.data)

    def test_unknown(self):
        with self.assertRaises(ValueError):
            audit(self.data, ["wrong"])
        self.data["items"][1]["from"] = ["wrong"]
        with self.assertRaises(ValueError):
            audit(self.data)

    def test_duplicate(self):
        self.data["items"].append(self.data["items"][0])
        with self.assertRaises(ValueError):
            audit(self.data)

    def test_new_directory_only(self):
        with tempfile.TemporaryDirectory() as tmp:
            dest = Path(tmp) / "新项目"
            api["init"](dest)
            self.assertEqual({p.name for p in dest.iterdir()},
                             {"PROJECT.md", "STATE.md", "笔记.md", "books.json"})
            note = dest / "笔记.md"
            note.write_text("keep", encoding="utf-8")
            with self.assertRaises(FileExistsError):
                api["init"](dest)
            self.assertEqual(note.read_text("utf-8"), "keep")


if __name__ == "__main__":
    unittest.main()
