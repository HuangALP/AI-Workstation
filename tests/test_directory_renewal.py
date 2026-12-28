"""Exercise the renewal policy and the real resolver using only fictional inputs."""
from copy import deepcopy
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


atlas = load("atlas_local", "adapters/windows/atlas/atlas_directory.py")
renew = load("renew", "examples/session-directory/renew.py")
verify = load("verify", "examples/session-directory/verify.py").verify_entry


def uid(n):
    return "12345678-1234-4234-9234-" + str(n).zfill(12)


class RenewalTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        folder = Path(tmp.name).resolve()
        self.enterContext(patch.multiple(atlas, SOURCE=folder / "roster.json",
                                         LINKS=folder / "links.json", LOCAL_DEVICE="家庭端",
                                         reader=atlas.Reader()))
        self.now = int(time.time()) - 2
        self.old = self.now - 3600
        pair = [dict(alias="K2", role="整理", id=uid(1)),
                dict(alias="索引", role="校对", id=uid(2))]
        self.state = dict(device="家庭端", checked=self.old,
                          bindings=[dict(r, verified=self.old, blocked=False) for r in pair])
        self.source = dict(device="家庭端", observed=self.now, complete=True,
                           rows=[dict(r, status="active") for r in pair])

    def preview(self, **changes):
        return renew.check(atlas, self.state, {**self.source, **changes}, now=self.now)

    def publish_fixture(self, plan):
        view, links = renew.status(atlas, plan, now=self.now)
        atlas.SOURCE.write_text(json.dumps(view), encoding="utf8")
        atlas.LINKS.write_text(json.dumps(links), encoding="utf8")
        return atlas.response([])

    def test_only_existing_bindings_and_real_resolver(self):
        self.source["rows"].extend([dict(id=uid(3), alias="报告", role="排版", status="active"),
                                    dict(id=uid(4), alias="", role="", status="review")])
        plan = self.preview()
        view = self.publish_fixture(plan)
        self.assertEqual(list(view["actions"]), [0, 1])
        self.assertEqual(len(view["rows"]), 2)
        self.assertNotIn(uid(1), json.dumps(view))
        self.assertEqual(verify(atlas, alias="K2", role="整理", expected_id=uid(1),
                                confirmed=lambda: ("K2", "整理", uid(1)),
                                authorized=True), "resolved")
        self.assertEqual(self.state["bindings"][0]["verified"], self.old)

    def test_isolate_and_lock_bad_row(self):
        for change in (dict(id=uid(9)), dict(status="archived"), dict(status="review"),
                       dict(role="排版"), dict(alias="Ｋ２")):
            rows = deepcopy(self.source["rows"])
            rows[0].update(change)
            plan = self.preview(rows=rows)
            self.assertEqual([r["verified"] for r in plan["bindings"]], [self.old, self.now])
            self.assertEqual(list(self.publish_fixture(plan)["actions"]), [1])
            newer = dict(self.source, observed=self.now+1)
            again = renew.check(atlas, plan, newer, now=self.now+1)
            self.assertTrue(again["bindings"][0]["blocked"])
            self.assertEqual(again["bindings"][0]["verified"], self.old)

    def test_ambiguous_and_missing(self):
        a, b = self.source["rows"]
        for rows in ([b], [a, b, a], [a, b, dict(a, id=uid(3), alias="ｋ ２", status="review")]):
            self.assertEqual(list(self.publish_fixture(self.preview(rows=rows))["actions"]), [1])
        plan = self.preview(rows=[dict(a, id=uid(3), alias="新条目")])
        self.assertEqual(self.publish_fixture(plan)["actions"], {})
        self.assertEqual(renew.status(atlas, plan, now=self.now)[0]["verified_at"], self.old)

    def test_no_refresh_on_partial_or_stale_input(self):
        for change in (dict(complete=False), dict(complete=1), dict(rows=[]),
                       dict(device="工作端"), dict(observed=self.now+1),
                       dict(observed=self.old-1), dict(observed=self.now-300),
                       dict(rows=[{}]), dict(rows=[dict(self.source["rows"][0], id="wrong")])):
            with self.assertRaises(ValueError):
                self.preview(**change)

    def test_expiry_and_no_renewal_by_replay(self):
        self.state["bindings"][0]["verified"] = self.now - atlas.MAX_AGE
        plan = self.preview()
        self.assertEqual(list(self.publish_fixture(plan)["actions"]), [1])
        self.assertEqual(renew.check(atlas, plan, self.source, now=self.now+1), plan)
        self.assertFalse(renew.status(atlas, plan, now=self.now+atlas.MAX_AGE)[1]["rows"])

    def test_device_scope_and_redeem_again(self):
        ticket = self.publish_fixture(self.preview())["actions"][0]
        self.source["rows"][0]["role"] = "变更"
        self.publish_fixture(self.preview())
        self.assertEqual(atlas.response([ticket]), {})
        for device in ("个人端", "工作端"):
            atlas.LOCAL_DEVICE = device
            atlas.reader = atlas.Reader()
            self.assertEqual(atlas.response([])["actions"], {})
            self.state["device"] = self.source["device"] = device
            self.assertEqual(list(self.publish_fixture(self.preview())["actions"]), [1])
        atlas.LOCAL_DEVICE = "家庭端"
        atlas.reader = atlas.Reader()
        self.assertEqual(atlas.response([])["actions"], {})

    def test_elapsed_expiry_on_issue_and_use(self):
        for lag in (1, 60):
            atlas.reader = atlas.Reader()
            with patch.object(time, "time", return_value=self.now) as wall, \
                    patch.object(time, "monotonic_ns", return_value=0) as tick:
                ticket = self.publish_fixture(self.preview())["actions"][0]
                wall.return_value += atlas.MAX_AGE - lag
                tick.return_value = atlas.MAX_AGE * 10**9 - 1
                self.assertTrue(atlas.response([ticket]))
                tick.return_value += 1
                self.assertEqual(atlas.response([])["actions"], {})
                self.assertEqual(atlas.response([ticket]), {})
                wall.return_value = self.now
                self.assertEqual(atlas.response([ticket]), {})
                wall.return_value += atlas.MAX_AGE
                self.source["observed"] = self.now = wall.return_value
                for row in self.state["bindings"]:
                    row["verified"] = self.state["checked"] = self.now
                self.assertEqual(list(self.publish_fixture(self.preview())["actions"]), [0, 1])
                self.assertEqual(atlas.response([ticket]), {})

    def test_repeat_and_concurrent_update(self):
        def commit(old, source, new):
            self.state = new
            return True
        writer = Mock(side_effect=commit)
        read = lambda: (self.state, self.source)
        for _ in range(2):
            renew.daily(atlas, read, writer, clock=lambda: self.now)
        self.assertEqual(writer.call_count, 1)
        changed = Mock(side_effect=[read(), (self.state, dict(self.source, complete=False))])
        with self.assertRaises(ValueError):
            renew.daily(atlas, changed, writer, clock=lambda: self.now)
        self.assertEqual(writer.call_count, 1)
        self.source["observed"] += 1
        with self.assertRaises(ValueError):
            renew.daily(atlas, read, lambda *_: False, clock=lambda: self.now+1)
        with self.assertRaises(ValueError):
            renew.daily(atlas, read, lambda *_: True, clock=lambda: self.now+1)

    def test_clock_drift_during_read(self):
        read = lambda: (self.state, self.source)
        for offset in (4, -1):
            writer = Mock()
            with self.assertRaises(ValueError):
                renew.daily(atlas, read, writer, clock=Mock(side_effect=[self.now, self.now+offset]),
                            monotonic=Mock(side_effect=[4.99, 5.01]))
            writer.assert_not_called()
        def commit(old, source, new):
            self.state = new
            return True
        writer = Mock(side_effect=commit)
        renew.daily(atlas, read, writer, clock=Mock(side_effect=[self.now, self.now+1]),
                    monotonic=Mock(side_effect=[4.99, 5.01]))
        writer.assert_called_once()


if __name__ == "__main__":
    unittest.main()
