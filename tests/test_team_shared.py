import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
import team_shared as api


class PhoneDirectory(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory(prefix="虚构 书单 ")
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.path = self.root / api.NAME
        self.now = "2030-03-01T00:00:00Z"
        self.next = "2030-03-02T00:00:00Z"
        self.src = {d: dict(schema=1, device=d, verified_at=self.now, members=[
            dict(alias=a, role="内容校对")]) for d, a in zip(api.DEVICES, ("校对 A", "校对 B"))}

    def save(self, expected="absent", timestamp=None):
        raw = json.dumps(self.src, ensure_ascii=False).encode()
        return api.write(self.root, expected, timestamp or self.now, raw)

    def test_projection_and_replay(self):
        self.assertEqual(self.save(), "ok")
        data = self.path.read_bytes()
        self.assertEqual(self.save(api.fingerprint(data)), "same")
        self.assertEqual(data, self.path.read_bytes())
        self.assertEqual(set(api.decode(data)["rows"][0]), {"alias", "device", "role", "offline"})

    def test_collision(self):
        self.src["personal"]["members"][0]["alias"] = "校对ａ"
        self.assertEqual(self.save(), "review")
        self.assertEqual(len(api.decode(self.path.read_bytes())["rows"]), 2)

    def test_same_device_duplicate(self):
        self.src["work"]["members"].append(dict(alias="校对ａ", role="内容校对"))
        with self.assertRaises(ValueError):
            self.save()

    def test_never_consume_desktop_rows(self):
        for k in ("id", "project", "title", "topics", "offline", "link"):
            row = self.src["work"]["members"][0]
            row[k] = "example"
            with self.assertRaises(ValueError):
                self.save()
            del row[k]
        with self.assertRaises(ValueError):
            api.write(self.root, "absent", self.now, b'{"rows":[]}')
        self.assertFalse(self.path.exists())

    def test_invalid(self):
        for k, v in (("alias", "a/b"), ("alias", "a：b"), ("alias", "a\nb"),
                     ("role", "unknown"), ("alias", "【甲】"), ("alias", "a12345678")):
            with self.subTest(k=k), self.assertRaises(ValueError):
                api.identity(dict(dict(alias="校对", role="内容校对"), **{k: v}))
        for b in (b'{"x":1,"x":2}', b'\xff', b' ' * 32769):
            with self.assertRaises(ValueError):
                api.decode(b)

    def test_source_boundary(self):
        for k, v in (("schema", True), ("device", "personal"), ("verified_at", self.next)):
            with self.subTest(k=k), self.assertRaises(ValueError):
                api.build(dict(self.src, work=dict(self.src["work"], **{k:v})), self.now)
        self.src.pop("work")
        with self.assertRaises(ValueError):
            self.save()

    def test_expiry_and_withdrawal(self):
        self.save()
        self.src["work"]["verified_at"] = "2030-01-31T00:00:00Z"
        old = api.decode(self.path.read_bytes())
        self.assertEqual(api.build(self.src, self.next, old)["status"], "ok")
        later = "2030-03-02T00:00:01Z"
        expired = api.build(self.src, later, old)
        self.assertEqual(expired["verified_at"], self.now)
        self.assertEqual([r["offline"] for r in expired["rows"]], [True, False])
        self.src["work"]["members"][0]["alias"] = "新简称"
        self.assertEqual(len(api.build(self.src, later, old)["rows"]), 1)
        with self.assertRaises(ValueError):
            api.build(self.src, later)

    def test_no_source_and_offline(self):
        with self.assertRaises(ValueError):
            api.write(self.root, "absent", self.now, failure="offline")
        self.save()
        before = self.path.read_bytes()
        api.write(self.root, api.fingerprint(before), self.next, failure="offline")
        now = api.decode(self.path.read_bytes())
        self.assertEqual(now["verified_at"], self.now)
        self.assertTrue(all(x["offline"] for x in now["rows"]))
        self.assertEqual(self.save(api.fingerprint(self.path.read_bytes()), self.next), "ok")

    def test_drift_and_interruption(self):
        self.save()
        before = self.path.read_bytes()
        with self.assertRaises(ValueError):
            self.save()
        with patch.object(api.os, "replace", side_effect=OSError), self.assertRaises(OSError):
            self.save(api.fingerprint(before), self.next)
        self.assertEqual(self.path.read_bytes(), before)
        self.assertEqual(list(self.root.iterdir()), [self.path])

    def test_lock_and_invalid_target(self):
        lock = self.root / (api.NAME + ".lock")
        lock.mkdir()
        with self.assertRaises(FileExistsError):
            self.save()
        lock.rmdir()
        self.path.write_bytes(b"{}")
        with self.assertRaises(ValueError):
            self.save(api.fingerprint(b"{}"))
        self.assertEqual(self.path.read_bytes(), b"{}")


if __name__ == "__main__":
    unittest.main()
