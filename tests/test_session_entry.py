"""Synthetic desktop handoffs. No service, real directory or navigation."""
import importlib.util
import json
from pathlib import Path
import tempfile
import time
import unittest
from unittest.mock import Mock, patch


ROOT = Path(__file__).resolve().parents[1]


def load(name, path):
    spec = importlib.util.spec_from_file_location(name, ROOT / path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


directory = load("desktop", "adapters/windows/atlas/atlas_directory.py")
verify = load("handoff", "examples/session-directory/verify.py").verify_entry
FIRST = "12345678-1234-4234-9234-123456789abc"
OTHER = FIRST[:-1] + "d"


class TestSessionEntry(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        root = Path(tmp.name).resolve()
        self.enterContext(patch.multiple(directory, SOURCE=root / "fiction.json",
                                         LINKS=root / "binding.json", LOCAL_DEVICE="工作端",
                                         reader=directory.Reader()))
        self.now = int(time.time()) - 5
        self.row = dict(device="工作端", project="书单", title="【K2】校对", alias="K2",
                        role="校对", offline=False, topics=[])
        self.expected = ("K2", "校对", FIRST)
        self.confirmed = Mock(return_value=self.expected)
        self.register(self.row)
        self.bind()

    def register(self, *rows):
        data = dict(schema=1, verified_at=self.now, checked_at=self.now, status="ok", rows=rows)
        directory.SOURCE.write_text(json.dumps(data), encoding="utf8")

    def bind(self, uid=FIRST, age=0):
        stamp = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(self.now - age))
        data = dict(schema=1, verified_at=stamp, device="工作端", status="ok",
                    rows=[dict(alias="K2", id=uid)])
        directory.LINKS.write_text(json.dumps(data), encoding="utf8")

    def check(self, **changes):
        args = dict(alias="K2", role="校对", expected_id=FIRST, confirmed=self.confirmed,
                    authorized=True)
        return verify(directory, **{**args, **changes})

    def test_authority_before_lookup(self):
        with patch.object(directory, "response") as read:
            self.assertEqual(self.check(authorized=False), "pending")
            self.confirmed.assert_not_called()
            self.confirmed.return_value = None
            self.assertEqual(self.check(), "pending")
            read.assert_not_called()

    def test_registration_alone_and_recovery(self):
        directory.LINKS.unlink()
        self.assertEqual(self.check(), "pending")
        self.bind()
        self.assertEqual(self.check(), "resolved")
        self.bind(age=directory.MAX_AGE)
        self.assertEqual(self.check(), "pending")
        self.bind()
        directory.SOURCE.write_text("{", encoding="utf8")
        self.assertEqual(self.check(), "pending")
        self.register(self.row)
        self.assertEqual(self.check(), "resolved")

    def test_return_from_archive(self):
        self.confirmed.return_value = None
        self.assertEqual(self.check(), "pending")
        self.confirmed.return_value = ("K2", "校对", OTHER)
        self.assertEqual(self.check(), "pending")
        self.confirmed.return_value = self.expected
        self.register(self.row, dict(self.row, device="个人端", title="【ｋ ２】索引",
                                     alias="ｋ ２", role="索引"))
        self.assertEqual(self.check(), "pending")
        self.register(self.row)
        self.assertEqual(self.check(), "resolved")

    def test_inconsistent_or_missing_source(self):
        for change in (dict(device="个人端"), dict(offline=True),
                       dict(title="【K2】排版", role="排版")):
            self.register(dict(self.row, **change))
            self.assertEqual(self.check(), "pending")
        self.register(self.row)
        self.confirmed.side_effect = PermissionError("private")
        self.assertEqual(self.check(), "pending")

    def test_misdirected_and_changed_binding(self):
        self.bind(OTHER)
        self.assertTrue(directory.response([])["actions"])
        self.assertEqual(self.check(), "pending")
        self.bind()
        real = directory.response

        def changed(requests):
            if requests:
                self.bind(OTHER)
            return real(requests)

        with patch.object(directory, "response", side_effect=changed):
            self.assertEqual(self.check(), "pending")
        self.bind()
        self.confirmed.side_effect = [self.expected, None]
        self.assertEqual(self.check(), "pending")


if __name__ == "__main__":
    unittest.main()
