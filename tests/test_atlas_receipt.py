import contextlib
import importlib.util
import io
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

SPEC = importlib.util.spec_from_file_location(
    "receipt", Path(__file__).resolve().parents[1] / "adapters/windows/atlas_receipt.py")
r = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(r)


class TestReceipt(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name).resolve()
        self.endpoint = {"port": 12345, "key": "x" * 32, "pid": 7}
        self.meta = self.root / "monitor.json"
        self.meta.write_text(json.dumps(self.endpoint), encoding="utf8")

    def check(self, first=None, second=None, change=None, jump=0, refused=False):
        now = [1000]
        def advance(seconds):
            now[0] += seconds
            if change:
                change()
        def body(stamp, fields):
            data = dict(scanned=stamp, errors=[], projects=[
                {"id": "private-data", "tasks": [], "issues": []},
                {"id": "auto", "tasks": [], "updated": 0, "activity": []}])
            data.update(fields or {})
            return json.dumps(dict(board=data, warnings=data.pop("warnings", []))).encode()
        good = b"Atlas local monitor"
        page = (b'<!doctype html><html><title>Atlas</title><script id="payload" '
                b'type="application/json">' + body(999000, first) + b'</script></html>')
        with patch.object(r, "fetch", side_effect=[
                good, page, ConnectionRefusedError() if refused else good, body(1011000, second)]), \
                patch.object(r.time, "sleep", advance), \
                patch.object(r.time, "time", lambda: now[0]), \
                patch.object(r.time, "monotonic", side_effect=[0, 12 + jump]):
            return r.probe(self.root)

    def test_progress(self):
        self.assertEqual(self.check(), "HEALTHY")
        for stamp in (999000, 998000, 1013000, 900000, True, "1011000"):
            self.assertEqual(self.check(second={"scanned": stamp}), "UNKNOWN")
        self.assertEqual(self.check(first={"scanned": 950000}), "UNKNOWN")
        self.assertEqual(self.check(jump=5), "UNKNOWN")

    def test_warnings_and_recovery(self):
        for issue in [{"errors": ["private-data"]}, {"warnings": ["private-data"]},
                      {"projects": [{"id": "test", "tasks": [], "issues": [1]}]}, {"partial": True}]:
            self.assertEqual(self.check(issue, issue), "FAILED")
            self.assertEqual(self.check(issue), "UNKNOWN")
            self.assertEqual(self.check(second=issue), "UNKNOWN")
            self.assertEqual(self.check(), "HEALTHY")

    def test_metadata_and_pause(self):
        for name in ("paused", "stop"):
            path = self.root / name
            self.assertEqual(self.check(change=path.touch), "UNKNOWN")
            with patch.object(r, "fetch") as get:
                self.assertEqual(r.probe(self.root), "UNKNOWN")
                get.assert_not_called()
            path.unlink()
        self.assertEqual(self.check(change=lambda: self.meta.write_text(
            json.dumps(dict(self.endpoint, pid=8)), encoding="utf8")), "UNKNOWN")
        self.meta.unlink()
        self.assertEqual(self.check(), "UNKNOWN")

    def test_invalid(self):
        for field in [{"errors": {}}, {"partial": 1}, {"projects": []}, {"projects": [None]},
                      {"projects": [{}]}, {"projects": [{"id": "x", "tasks": []}]},
                      {"projects": [{"id": "x", "issues": []}]}]:
            self.assertEqual(self.check(field), "UNKNOWN")
        for override in [{"port": True}, {"pid": 0}, {"port": 65536}, {"key": "/" * 32}]:
            self.meta.write_text(json.dumps(dict(self.endpoint, **override)), encoding="utf8")
            with patch.object(r, "fetch") as get:
                self.assertEqual(r.probe(self.root), "UNKNOWN")
                get.assert_not_called()
        with self.assertRaises(ValueError):
            r.unique([("key", 1), ("key", 2)])

    def test_no_leak(self):
        with patch.object(r, "fetch", side_effect=TimeoutError("private-data")), \
                patch("sys.argv", ["receipt", "--device", "work"]), \
                patch.object(r.Path, "home", return_value=self.root), \
                patch.object(r, "identity", return_value=(12345, "x"*32, 1)), \
                patch.object(r, "os") as platform, \
                contextlib.redirect_stdout(io.StringIO()) as out, \
                contextlib.redirect_stderr(io.StringIO()) as err:
            platform.name = "nt"
            r.main()
            self.assertRegex(out.getvalue(), r"\ATRI-M1 工作端 [0-9T:-]+\+08:00 UNKNOWN\n\Z")
            self.assertEqual(err.getvalue(), "")

    def test_connection(self):
        with patch.object(r, "fetch", side_effect=[b"Atlas local monitor", b"<html></html>"]):
            self.assertEqual(r.probe(self.root), "UNKNOWN")
        self.assertEqual(self.check(refused=True), "UNKNOWN")
        self.assertEqual(self.check(refused=True, jump=6), "UNKNOWN")
        with patch.object(r, "fetch", side_effect=ConnectionRefusedError), \
                patch.object(r.time, "sleep"), patch.object(r.time, "monotonic", side_effect=[0, 12]), \
                patch.object(r.time, "time", side_effect=[1000, 1012]):
            self.assertEqual(r.probe(self.root), "FAILED")
        with patch.object(r.http.client, "HTTPConnection") as conn:
            res = conn.return_value.getresponse.return_value.__enter__.return_value
            for status in (302, 200):
                res.status, res.read.return_value = status, b"oversize"
                with self.assertRaises(ValueError):
                    r.fetch((12345, "x"*32, 1), "health", 2)
                conn.assert_called_with("127.0.0.1", 12345, timeout=10)
                conn.return_value.close.assert_called()
            self.assertEqual(conn.return_value.request.call_count, 2)

    def test_demo(self):
        with patch("sys.argv", ["receipt"]), patch.object(r, "probe") as probe, \
                contextlib.redirect_stdout(io.StringIO()) as stream:
            r.main()
            self.assertTrue(stream.getvalue().startswith("DEMO "))
            probe.assert_not_called()


if __name__ == "__main__":
    unittest.main()
