"""Synthetic receipts and real offline CLI exercises, no device reads."""
from copy import deepcopy
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))
import coordination as c

A, B, C = "1" * 40, "2" * 40, "3" * 40
X, Y = c.digest(b"Garden A\n"), c.digest(b"Garden B\n")
D, E = "d1", "d2"
R = "rules"
S = "codex.project-management"


def scan(status, commit=B, d=D, key=R):
    item = dict(id=key, base=A if commit != A else None, status=status)
    return ["scan", d, dict(target=commit, items=[item]), [key]]


def receipt(action, proof, commit=B, content=Y, d=D):
    return [action, d, R, commit, content, proof]


def accept(commit=B, content=Y):
    return [scan("same", commit), receipt("applied", content, commit, content),
            receipt("accepted", "checks-passed", commit, content)]


class CoordinationTest(unittest.TestCase):
    def setUp(self):
        self.events = c.demo()

    def check(self, extra, state, d=D):
        result = c.replay(self.events + extra)
        self.assertEqual(result["devices"][d][R], state)
        return result

    def reject(self, extra):
        with self.assertRaises((ValueError, KeyError, TypeError)):
            c.replay(self.events + extra)

    def test_one_notice_for_two_devices_and_partial_delivery(self):
        self.assertEqual(c.replay(self.events)["pending"][0]["devices"], [D, E])
        ack = receipt("notified", "discovered")
        result = self.check([ack, scan("upgrade")], "discovered")
        self.assertEqual(result["pending"][0]["devices"], [E])
        self.reject([receipt("notified", "conflict")])

    def test_same_content_new_commit_and_local_drift(self):
        new = ["publish", R, 3, C, Y]
        case = accept() + [new, scan("same", C)]
        self.assertEqual(self.check(case, "accepted")["pending"], [])
        self.check(case + [scan("upgrade", C)], "drift")
        self.check(case + [scan("conflict", C)], "conflict")
        self.reject([new, scan("upgrade")])
        self.assertEqual(self.check([receipt("notified", "discovered"), new,
                                     scan("upgrade", C)], "discovered")["pending"], [])

    def test_applied_needs_same_and_acceptance_needs_checks(self):
        self.reject([receipt("applied", Y)])
        self.reject([receipt("accepted", "checks-passed")])
        self.reject([scan("same"), receipt("applied", X)])
        self.reject(accept()[:2] + [receipt("accepted", "pending")])
        for events, state in [(accept()[:1], "verify"), (accept()[:2], "applied"),
                              (accept(), "accepted")]:
            self.check(events, state)

    def test_failure_is_local_and_retry_requires_readback(self):
        failed = [receipt("failed", "checks-failed")]
        self.check(failed, "failed")
        self.check(failed, "discovered", E)
        self.reject(failed + [receipt("applied", Y)])
        self.check(failed + accept(), "accepted")

    def test_offline_reconnect_and_revocation(self):
        off = [["offline", D]]
        self.check(off, "offline")
        self.check(off, "discovered", E)
        self.reject(off + [scan("same")])
        self.reject(off + [["online", D], receipt("notified", "discovered")])
        self.check(off + [["online", D], scan("upgrade")], "discovered")
        profile = deepcopy(self.events[2])
        profile[2]["hold"] = [R]
        result = c.replay(self.events + off + [profile, ["online", D], scan("same")])
        self.assertNotIn(D, result["devices"])
        self.reject([profile, receipt("notified", "discovered")])

    def test_selection_permissions_sources_and_dependencies(self):
        rows = self.events + [["publish", S, 1, B, Y], scan("upgrade", key=S)]
        self.assertNotIn(S, c.replay(rows)["devices"][D])
        profile = deepcopy(self.events[2])
        profile[2]["subscribe"] += [S]
        rows += [profile, scan("upgrade", key=S)]
        self.assertEqual(c.replay(rows)["devices"][D][S], "permission")
        key = "atlas.monitor.py"
        profile[2]["subscribe"].append(key)
        rows += [["publish", key, 1, B, Y], scan("upgrade", key=key)]
        self.assertEqual(c.replay(rows)["devices"][D][key], "blocked")
        self.reject([["publish", "private", 1, C, Y]])
        self.reject([["publish", "../rules", 1, C, Y]])

    def test_replay_and_sequence(self):
        self.check([self.events[1]], "discovered")
        self.reject([["publish", R, 2, B, X]])
        self.reject([["publish", R, 2, C, Y]])
        self.reject([["publish", R, 3, B, X]])
        self.reject([self.events[0]])
        self.reject([["publish", R, True, C, X]])
        self.reject([["profile", "real-name", self.events[2][2]]])

    def test_rollback_does_not_downgrade_public_sequence(self):
        history = [self.events[0], self.events[2]] + accept(A, X)
        history += [self.events[1]] + accept() + [receipt("rollback", A)]
        result = c.replay(json.loads(json.dumps(history)))
        self.assertEqual(result["devices"][D][R], "rolled_back")
        self.assertEqual(result["published"][R][0], 2)
        self.assertRaises(ValueError, c.replay, history + [self.events[0]])
        self.reject(accept() + [receipt("rollback", A)])

    def test_failed_readback_expires(self):
        failed = accept()[:2] + [receipt("failed", "checks-failed")]
        self.reject(failed + accept()[1:])
        self.check(failed + accept(), "accepted")

    def test_unrelated_subscription_preserves_history_but_rollback_expires_readback(self):
        extra = deepcopy(self.events[2])
        extra[2]["subscribe"].append("atlas.board.py")
        history = [self.events[0], self.events[2]] + accept(A, X)
        history += [self.events[1]] + accept() + [extra, scan("same")]
        self.assertEqual(c.replay(history)["pending"], [])
        history.append(receipt("rollback", A))
        self.assertRaises(ValueError, c.replay, history + accept()[1:])
        self.assertEqual(c.replay(history + accept())["devices"][D][R], "accepted")

    def test_renew_drift_notice_after_recovery_only(self):
        case = accept() + [scan("upgrade"), receipt("notified", "drift"), scan("upgrade")]
        result = self.check(case, "drift")
        self.assertFalse(any(D in x["devices"] for x in result["pending"]))
        later = self.check(case + [scan("same"), scan("upgrade")], "drift")
        self.assertTrue(any(x["devices"] == [D] and x["reason"] == "drift"
                            for x in later["pending"]))

    def test_new_attempt_new_failure_notice(self):
        failure = receipt("failed", "checks-failed")
        case = accept()[:2] + [failure, receipt("notified", "failed"), scan("same")]
        before = self.check(case, "failed")
        self.assertFalse(any(D in x["devices"] for x in before["pending"]))
        after = self.check(case + [receipt("applied", Y), failure], "failed")
        self.assertTrue(any(x["reason"] == "failed" for x in after["pending"]))

    def test_restart_digest_and_no_file_writes(self):
        events = self.events + [receipt("notified", "discovered"),
                                receipt("notified", "discovered", d=E)]
        with tempfile.TemporaryDirectory() as tmp:
            p = Path(tmp) / "garden.json"
            data = json.dumps(events).encode()
            p.write_bytes(data)
            args = [sys.executable, "-I", "-B", ROOT / "tools/coordination.py",
                    "--journal", p, "--expect", c.digest(data)]
            for _ in range(2):
                output = subprocess.check_output(args, cwd=tmp, timeout=15)
                self.assertEqual(json.loads(output)["pending"], [])
                self.assertEqual(p.read_bytes(), data)
                self.assertEqual(list(p.parent.iterdir()), [p])
            p.write_bytes(data + b" ")
            result = subprocess.run(args, cwd=tmp, capture_output=True, timeout=15)
            self.assertEqual(result.returncode, 2)
            self.assertFalse(result.stdout)


if __name__ == "__main__":
    unittest.main()
