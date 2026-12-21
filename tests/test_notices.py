"""Synthetic notification evidence. No services, credentials or installed files."""
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))
import notices as n


class NoticeTest(unittest.TestCase):
    def setUp(self):
        self.bundle = dict(source="s1", events=n.c.demo(), receipts=[])
        self.events = self.bundle["events"]
        self.key = n.preview(self.bundle)["digest"][0]["key"]
        self.run = n.c.digest(b"fictional result")

    def add(self, state, run=None):
        self.bundle["receipts"].append([self.key, run or self.run, state])

    def test_duplicates_grouped_unconfirmed_and_confirmed(self):
        self.events.extend([self.events[3], self.events[5]])
        first = n.preview(self.bundle)
        self.assertEqual(len(first["digest"]), 1)
        self.assertEqual(first["digest"][0]["devices"], ["d1", "d2"])
        for status in ("generated", "unknown", "generated", "unknown"):
            self.add(status)
            result = n.preview(self.bundle)
            self.assertFalse(result["digest"] or result["covered"])
            self.assertEqual(len(result["check_delivery"]), 1)
        self.add("delivered")
        self.add("unknown")
        final = n.preview(self.bundle)
        self.assertEqual(len(final["covered"]), 1)
        self.assertFalse(final["check_delivery"] or final["digest"])
        self.assertEqual(final["device_states"], first["device_states"])

    def test_failure_never_means_resend(self):
        self.add("failed")
        self.add("generated")
        result = n.preview(self.bundle)
        self.assertFalse(result["digest"] or result["covered"])
        self.assertEqual(result["check_delivery"][0]["evidence"], "failed")
        self.add("delivered")
        self.assertRaises(ValueError, n.preview, self.bundle)

    def test_refuse_legacy_per_device_public_delivery(self):
        _, key, _, commit, content = self.events[1]
        self.events.append(["notified", "d1", key, commit, content, "discovered"])
        self.assertRaises(ValueError, n.preview, self.bundle)
        self.add("delivered")
        self.assertRaises(ValueError, n.preview, self.bundle)

    def test_inconsistent_evidence_stops(self):
        self.add("generated")
        self.add("unknown", "3" * 64)
        self.assertRaises(ValueError, n.preview, self.bundle)

    def test_commit_is_not_content(self):
        self.add("delivered")
        for seq, h, count in [(3, self.events[1][-1], 0), (4, "f" * 64, 1)]:
            target = str(seq) * 40
            self.events.append(["publish", "rules", seq, target, h])
            for index in (3, 5):
                scan = json.loads(json.dumps(self.events[index]))
                scan[2]["target"] = target
                self.events.append(scan)
            self.assertEqual(len(n.preview(self.bundle)["digest"]), count)

    def test_offline_recheck_and_local_conflict(self):
        self.events.append(["offline", "d1"])
        self.assertEqual(n.preview(self.bundle)["digest"][0]["devices"], ["d2"])
        self.add("delivered")
        self.events += [["online", "d1"], self.events[3]]
        result = n.preview(self.bundle)
        self.assertFalse(result["digest"])
        self.assertEqual(result["device_states"]["d1"]["rules"], "discovered")
        scan = json.loads(json.dumps(self.events[5]))
        scan[2]["items"][0]["status"] = "conflict"
        self.events.append(scan)
        self.assertEqual(n.preview(self.bundle)["local_review"][0]["devices"], ["d2"])

    def test_source_and_component_isolation(self):
        self.add("delivered")
        self.bundle["source"] = "s2"
        self.assertEqual(len(n.preview(self.bundle)["digest"]), 1)
        other = n.notice_id("s1", "atlas.board.py", self.events[1][-1])
        self.assertNotEqual(self.key, other)
        for source in ("s1/../../data", "private", "s1\n", None):
            self.bundle["source"] = source
            self.assertRaises(ValueError, n.preview, self.bundle)

    def test_fresh_process_and_input_integrity(self):
        self.add("unknown")
        with tempfile.TemporaryDirectory() as tmp:
            p = Path(tmp) / "garden.json"
            data = json.dumps(self.bundle).encode()
            p.write_bytes(data)
            cmd = [sys.executable, "-I", "-B", ROOT / "tools/notices.py",
                   "--bundle", p, "--expect", n.c.digest(data)]
            for _ in range(2):
                result = json.loads(subprocess.check_output(cmd, cwd=tmp, timeout=15))
                self.assertFalse(result["digest"] or result["covered"])
                self.assertEqual(len(result["check_delivery"]), 1)
                self.assertEqual(p.read_bytes(), data)
            p.write_bytes(data + b" ")
            bad = subprocess.run(cmd, cwd=tmp, capture_output=True, timeout=15)
            self.assertEqual(bad.returncode, 2)
            self.assertFalse(bad.stdout)


if __name__ == "__main__":
    unittest.main()
