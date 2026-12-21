"""Replay locally reviewed update receipts. No network, deployment or automatic acknowledgements."""
from copy import deepcopy
import hashlib
import json
from pathlib import Path
import re
import sys

sys.dont_write_bytecode = True
sys.path.insert(0, str(Path(__file__).resolve().parent))
import devices
from devices import require, versions


def hex_id(value, size):
    require(isinstance(value, str) and re.fullmatch("[a-f0-9]{%d}" % size, value))
    return value


def digest(data):
    return hashlib.sha256(data).hexdigest()


class Journal:
    """One dashboard per independent device alias. Receipts are evidence, never instructions."""

    def __init__(self):
        self.latest = {}
        self.releases = {}
        self.profiles = {}
        self.offline = set()
        self.rows = {}
        self.notified = set()
        self.history = {}
        self.scope = {}

    def publish(self, key, seq, commit, content):
        require(key in versions.FILES and type(seq) is int and seq > 0)
        release = (seq, hex_id(commit, 40), hex_id(content, 64))
        previous = self.latest.get(key)
        if previous == release:
            return
        require(not previous or seq > previous[0])
        require((key, commit) not in self.releases)
        self.releases[key, commit] = content
        self.latest[key] = release

    def configure(self, device, profile):
        require(isinstance(device, str) and re.fullmatch("d[1-9][0-9]{0,3}", device))
        devices.profile(profile)
        previous = self.profiles.get(device)
        if previous:
            require(previous["kind"] == profile["kind"])
        if previous != profile:
            # Preserve unrelated components. A scope change invalidates outstanding receipts.
            for key in versions.FILES:
                if (previous and key in previous["subscribe"] and key in profile["subscribe"]
                        and key not in previous["hold"] and key not in profile["hold"]
                        and previous["reviewed"].get(key) == profile["reviewed"].get(key)):
                    continue
                self.rows.pop((device, key), None)
                self.notified = {n for n in self.notified if n[:2] != (device, key)}
                self.history.pop((device, key), None)
            self.profiles[device] = deepcopy(profile)
            self.scope[device] = set()

    def observe(self, device, report, only):
        require(device not in self.offline)
        target = hex_id(report["target"], 40)
        evidence = devices.report(report, target)
        chosen = devices.unique_ids(only, versions.FILES)
        require(chosen and set(evidence) == chosen)
        plan = devices.plan(self.profiles[device], evidence, only)
        updates = {}
        for item in plan["items"]:
            key = item["id"]
            decision = item["decision"]
            if decision in ("skip", "hold", "private", "reference"):
                continue
            seq, commit, content = self.latest[key]
            require(commit == target)
            old = self.rows.get((device, key), {})
            accepted = old.get("accepted")
            if decision == "same":
                if accepted == content:
                    state = "accepted"
                elif old.get("content") == content and old.get("state") == "applied":
                    state = "applied"
                else:
                    state = "verify"
            elif decision == "upgrade":
                state = "drift" if accepted == content else "discovered"
            else:
                state = decision
            # A repeated scan cannot erase a failure or an intentional rollback.
            if (old.get("content") == content and old.get("state") in ("failed", "rolled_back")
                    and decision in ("upgrade", "same")):
                state = old["state"]
            updates[device, key] = dict(seq=seq, commit=commit, content=content,
                                        state=state, decision=decision, accepted=accepted)
        for pair, fresh in updates.items():
            if fresh["state"] == "accepted":
                # A later real regression starts a new incident, even on the same release.
                self.notified = {n for n in self.notified if n[:2] != pair}
        self.rows.update(updates)
        self.scope[device] = set(chosen)

    def receipt(self, action, device, key, commit, content, proof):
        require(device not in self.offline and key in self.scope[device])
        row = self.rows[device, key]
        require((row["seq"], commit, content) == self.latest[key])
        require((row["commit"], row["content"]) == (commit, content))
        state = row["state"]
        if action == "notified":
            require(state == proof and state != "accepted")
            self.notified.add((device, key, content, state))
        elif action == "applied":
            # Require fresh same-content readback. A mere upgrade plan cannot stand in for it.
            require(row["decision"] == "same" and state in ("verify", "failed", "rolled_back"))
            require(proof == content)
            if state in ("failed", "rolled_back"):
                self.notified.discard((device, key, content, state))
            row["state"] = "applied"
        elif action == "accepted":
            require(state == "applied" and proof == "checks-passed")
            row.update(state="accepted", accepted=content)
            self.history.setdefault((device, key), set()).add(commit)
            self.notified = {n for n in self.notified if n[:2] != (device, key)}
        elif action == "failed":
            require(state in ("discovered", "verify", "applied") and proof == "checks-failed")
            row.update(state="failed", decision="rescan")
        elif action == "rollback":
            require(state in ("applied", "accepted", "failed"))
            require(proof in self.history.get((device, key), set()))
            require(self.releases[key, proof] != content)
            row.update(state="rolled_back", accepted=None, decision="rescan")
        else:
            raise ValueError

    def consume(self, event):
        require(type(event) is list and event)
        action, *args = event
        if action == "publish":
            self.publish(*args)
        elif action == "profile":
            self.configure(*args)
        elif action == "scan":
            self.observe(*args)
        elif action in ("offline", "online"):
            device, = args
            require(device in self.profiles)
            if action == "offline":
                self.offline.add(device)
                self.scope[device] = set()
            else:
                self.offline.discard(device)
        else:
            self.receipt(action, *args)

    def summary(self):
        pending, states = {}, {}
        for (device, key), row in sorted(self.rows.items()):
            state = row["state"]
            seq, commit, content = self.latest[key]
            if device in self.offline:
                state = "offline"
            elif key not in self.scope[device] or row["seq"] != seq:
                state = "rescan"
            states.setdefault(device, {})[key] = state
            if state in ("accepted", "offline", "rescan"):
                continue
            if (device, key, content, state) not in self.notified:
                pending.setdefault((key, content, state), []).append(device)
        return {"preview_only": True, "offline": sorted(self.offline), "devices": states,
                "published": {k: list(v) for k, v in sorted(self.latest.items())},
                "pending": [dict(component=k, content=h, reason=s, devices=d)
                            for (k, h, s), d in sorted(pending.items())]}


def replay(events):
    require(isinstance(events, list) and events)
    journal = Journal()
    for event in events:
        journal.consume(event)
    return journal.summary()


def demo():
    first, second = "1" * 40, "2" * 40
    before, after = b"Garden A\n", b"Garden B\n"
    h = digest(after)
    rows = [["publish", "rules", 1, first, digest(before)],
            ["publish", "rules", 2, second, h]]
    for device, kind in (("d1", "work"), ("d2", "personal")):
        profile = dict(schema=1, kind=kind, subscribe=["rules"], hold=[],
                       reviewed={"rules": ["global-rules"]})
        rows.append(["profile", device, profile])
        local = versions.rules.merge(None, before)
        status, _ = versions.compare("rules", local, False, before, after)
        report = dict(target=second, items=[dict(id="rules", base=first, status=status)])
        rows.append(["scan", device, report, ["rules"]])
    return rows


def main():
    parser = versions.Parser(description=__doc__, allow_abbrev=False)
    parser.add_argument("--demo", action="store_true")
    parser.add_argument("--journal", type=Path, action="append")
    parser.add_argument("--expect", action="append")
    args = parser.parse_args()
    try:
        if args.demo:
            require(not args.journal and not args.expect)
            events = demo()
        else:
            require(len(args.journal or []) == len(args.expect or []) == 1)
            events = devices.load(args.journal[0], hex_id(args.expect[0], 64))
        result = replay(events)
        print(json.dumps(result, sort_keys=True, ensure_ascii=False))
    except (KeyError, ValueError, TypeError, OSError, RuntimeError, OverflowError):
        print("核对未完成，检查清单、回执顺序、授权范围和内容摘要。", file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
