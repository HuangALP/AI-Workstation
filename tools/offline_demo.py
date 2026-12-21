"""Closed, offline update exercise. No external paths, keys, payloads or commands."""
import argparse
from contextlib import contextmanager
from dataclasses import dataclass, replace
import json
import multiprocessing
import secrets
from pathlib import Path
import sys
import tempfile
import time

sys.dont_write_bytecode = True
sys.path.insert(0, str(Path(__file__).resolve().parent))
import devices
import health
import offline_store
import rules
import versions

try:
    from cryptography.exceptions import InvalidSignature
    from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey, Ed25519PublicKey
except ImportError:
    Ed25519PrivateKey = None

OLD = b"Review the task.\n"
NEW = b"Review the task and its evidence.\n"
CUSTOM = b"Keep the device-specific review checklist.\n"
BASE = "a" * 40
TARGET = "b" * 40
PREFIX = b"\xef\xbb\xbf# Local notes\r\n"
SUFFIX = b"Local footer\r\n"
SOURCE = versions.FILES["rules"]
CASES = ("devices", "rejection", "recovery", "rollback", "persistence", "witness")


class Rejected(Exception):
    pass


def check(ok, code="invariant"):
    if not ok:
        raise Rejected(code)


def pack(value):
    return json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=True,
                      allow_nan=False).encode("ascii")


def signed(key, body):
    return {"body": body, "signature": key.sign(pack(body)).hex()}


def verify(public, envelope, domain):
    check(isinstance(envelope, dict) and set(envelope) == {"body", "signature"}, domain)
    body = envelope["body"]
    check(isinstance(body, dict) and body.get("domain") == domain, domain)
    try:
        signature = bytes.fromhex(envelope["signature"])
        Ed25519PublicKey.from_public_bytes(public).verify(signature, pack(body))
    except (InvalidSignature, ValueError, TypeError):
        raise Rejected(domain) from None
    return body


def manifest(now):
    return dict(domain="release", branch="main", component="rules", source=SOURCE,
                commit=TARGET, serial=2, sha256=rules.digest(NEW),
                not_before=now - 60, expires=now + 3600)


def release(public, envelope, payload, *, recovery=False):
    body = verify(public, envelope, "release")
    check(set(body) == set(manifest(0)), "metadata")
    check(body["branch"] == "main" and body["commit"] == TARGET and
          body["component"] == "rules" and body["source"] == SOURCE, "binding")
    check(body["sha256"] == rules.digest(payload) and payload == NEW, "digest")
    for field in ("not_before", "expires", "serial"):
        check(type(body[field]) is int and 0 < body[field] < 2**63, "metadata")
    check(0 < body["expires"] - body["not_before"] <= 86400, "metadata")
    # Expiry stops a new write. A separately approved local undo remains valid.
    if not recovery:
        check(body["not_before"] <= time.time() < body["expires"], "time")
    return body


@dataclass(frozen=True)
class Mark:
    device: str
    component: str
    floor: int
    phase: str
    release: str
    state: str

    @classmethod
    def of(cls, name, raw):
        data = json.loads(raw, object_pairs_hook=health._unique)
        bundle = data["bundle"]
        release_id = rules.digest(pack(bundle["release"]["body"])) if bundle else ""
        return cls(name, "rules", data["floor"], data["phase"], release_id, rules.digest(raw))


class Ledger:
    """One parent-owned slot per device and component, never seeded from disk."""
    def __init__(self, initial):
        self.initial = initial
        self.current = initial
        self.accepted = initial

    def confirm(self, prior, proposed=None):
        last = self.accepted
        check(self.current == prior and isinstance(last, Mark), "anchor")
        slot = (self.initial.device, self.initial.component)
        check((prior.device, prior.component) == (last.device, last.component) == slot, "anchor")
        check(last == self.initial or (last.phase == "accepted" and last.floor > self.initial.floor
                                       and last.release and last.state), "anchor")
        if prior.phase in ("accepted", "initial"):
            check(last == prior, "anchor")
        else:
            check(prior.phase in ("prepared", "paused") and last.floor < prior.floor, "anchor")
        if proposed is None:
            return
        check((proposed.device, proposed.component) == (prior.device, prior.component), "anchor")
        if proposed.phase == "prepared":
            check(prior.phase in ("initial", "accepted", "paused")
                  and proposed.floor > prior.floor, "anchor")
        else:
            check(prior.phase == "prepared" and proposed.phase in ("accepted", "paused")
                  and proposed.floor == prior.floor and proposed.release == prior.release, "anchor")
        self.current = proposed
        if proposed.phase == "accepted":
            self.accepted = proposed


REPLY_LIMIT = 5.0


def receipt(binding, nonce, prior, proposed):
    return dict(domain="witness-v1", binding=binding, nonce=nonce, prior=vars(prior),
                advance=vars(proposed) if proposed else None)


class Witness:
    """Simulated trusted peer in the supervisor, outside BOTH restored snapshots."""
    def __init__(self, binding, initial):
        self.binding = binding
        self.key = Ed25519PrivateKey.generate()
        self.ledger = Ledger(initial)
        self.online = True

    def respond(self, nonce, prior, proposed):
        if not self.online:
            return None
        # Only the trusted exercise controller may submit transitions on this
        # private channel. A receipt is not a release or an installation grant.
        self.ledger.confirm(prior, proposed)
        return signed(self.key, receipt(self.binding, nonce, prior, proposed))


class WitnessChannel:
    def __init__(self, pipe):
        self.pipe = pipe

    def respond(self, nonce, prior, proposed):
        self.pipe.send((nonce, prior, proposed))
        check(self.pipe.poll(REPLY_LIMIT), "offline")
        return self.pipe.recv()


@dataclass(frozen=True)
class Peer:
    server: Witness | WitnessChannel
    public: bytes
    binding: str

    def confirm(self, prior, proposed=None):
        nonce = secrets.token_hex(32)
        expected = pack(receipt(self.binding, nonce, prior, proposed))
        started = time.monotonic()
        try:
            reply = self.server.respond(nonce, prior, proposed)
        except (OSError, EOFError):
            raise Rejected("offline") from None
        check(reply is not None, "offline")
        body = verify(self.public, reply, "witness-v1")
        check(pack(body) == expected, "witness")
        check(0 <= time.monotonic() - started <= REPLY_LIMIT, "offline")


def initial_bytes():
    return pack(dict(phase="initial", floor=1, bundle=None))


@dataclass(frozen=True)
class DurableLedger:
    store: offline_store.Store
    initial: Mark
    checkpoint: object = None
    peer: Peer | None = None

    @property
    def path(self):
        return self.store.path

    def confirm(self, prior, proposed=None):
        # No cached high-water mark. Rebuild from the trusted log under the
        # same transaction that compares the prior and advances the phase.
        if self.peer is not None:
            # A disconnected controller must not even open a possibly hot DB.
            self.peer.confirm(prior)

        def validate(records):
            check(records and records[0] == pack(vars(self.initial)), "anchor")
            memory = Ledger(self.initial)
            for raw in records[1:]:
                mark = Mark(**json.loads(raw, object_pairs_hook=health._unique))
                check(type(mark.floor) is int and pack(vars(mark)) == raw, "anchor")
                memory.confirm(memory.current, mark)
            memory.confirm(prior, proposed)

        def checkpoint(suffix):
            if self.checkpoint and proposed:
                self.checkpoint(proposed.phase + suffix)

        def reserve():
            checkpoint("_commit")
            if self.peer is not None:
                # Reserve before COMMIT. If the receipt is lost, the peer can
                # be ahead. Further writes must wait for explicit reconciliation.
                self.peer.confirm(prior, proposed)
                checkpoint("_witnessed")

        try:
            data = pack(vars(proposed)) if proposed else None
            self.store.transact(validate, data, reserve)
            checkpoint("_saved")
            if self.peer is not None:
                self.peer.confirm(proposed or prior)
        except (offline_store.sqlite3.Error, OSError, ValueError, TypeError, RecursionError):
            raise Rejected("anchor") from None


def reopen(device, checkpoint=None):
    # Public keys are pinned by the exercise harness, never learned from the database.
    check(device.name in ("A", "B"), "anchor")
    initial = Mark.of(device.name, initial_bytes())
    binding = rules.digest(pack(["offline-v1", device.name, "rules",
                                 device.publisher.hex(), device.approver.hex()]))
    if device.peer is not None:
        check(device.peer.binding == binding, "witness")
        # A witnessed database cannot be reopened as an ordinary D4 database.
        binding = rules.digest(pack(["witness-v1", binding, device.peer.public.hex()]))
    store = offline_store.Store(device.root / "authority" / (device.name + ".sqlite"), binding)
    return replace(device, ledger=DurableLedger(store, initial, checkpoint, device.peer))


class ParentChannel:
    """A spawned worker cannot treat a stale copy of the parent's ledger as current."""
    def __init__(self, pipe):
        self.pipe = pipe

    def confirm(self, prior, proposed=None):
        self.pipe.send((prior, proposed))
        check(self.pipe.recv() is True, "anchor")


@dataclass(frozen=True)
class Device:
    root: Path
    name: str
    publisher: bytes
    approver: bytes
    ledger: Ledger | ParentChannel | DurableLedger | None
    peer: Peer | None = None

    def path(self, name):
        check(self.name in ("A", "B") and name in ("AGENTS.md", "state.json", "before.bak", "witness.json"))
        return health._path(self.root / self.name / name)

    def read(self, name="AGENTS.md"):
        return rules.read(self.path(name))

    def put(self, name, value, previous):
        rules.write(self.path(name), value, previous)
        check(self.read(name) == value, "readback")

    def witness(self, raw):
        return pack(dict(device=self.name, component="rules", state=rules.digest(raw)))

    def record(self, raw, prior):
        # Two separate atomic replacements, with no automatic repair of disagreement.
        # An interruption between them must halt the demo rather than authorize undo.
        previous = self.witness(prior) if prior is not None else None
        check(self.read("state.json") == prior and self.read("witness.json") == previous, "state")
        # Reserve the next phase before touching either local record. Any gap
        # leaves a mismatch, never a license to reconstruct the ledger.
        mark = Mark.of(self.name, raw)
        if prior is None:
            check(mark.phase == "initial", "state")
            self.ledger.confirm(mark)
        else:
            self.ledger.confirm(Mark.of(self.name, prior), mark)
        self.put("witness.json", self.witness(raw), previous)
        self.put("state.json", raw, prior)
        check(self.read("witness.json") == self.witness(raw), "state")

    def state(self):
        raw = self.read("state.json")
        check(raw is not None and self.read("witness.json") == self.witness(raw), "state")
        state = json.loads(raw, object_pairs_hook=health._unique)
        check(pack(state) == raw and isinstance(state, dict), "state")
        check(set(state) == {"phase", "floor", "bundle"} and type(state["floor"]) is int, "state")
        if state["phase"] == "initial":
            check(state["floor"] == 1 and state["bundle"] is None, "state")
        else:
            check(state["phase"] in ("prepared", "accepted", "paused"), "state")
            validate_record(self, state)
        self.ledger.confirm(Mark.of(self.name, raw))
        return state, raw


def fixture(body):
    return rules.merge(PREFIX, body) + SUFFIX


@contextmanager
def laboratory(*, persistent=False, witnessed=False):
    persistent = persistent or witnessed
    # Keys are generated for this exercise only. Children receive public keys only.
    publisher = Ed25519PrivateKey.generate()
    approvals = {k: Ed25519PrivateKey.generate() for k in ("A", "B")}
    with tempfile.TemporaryDirectory(prefix="rules-demo-") as directory:
        root = Path(directory)
        health._path(root / "check")
        if persistent:
            (root / "authority").mkdir()
        machines = {}
        for name, source in (("A", OLD), ("B", CUSTOM)):
            (root / name).mkdir()
            initial = initial_bytes()
            device = Device(root, name, publisher.public_key().public_bytes_raw(),
                            approvals[name].public_key().public_bytes_raw(), Ledger(Mark.of(name, initial)))
            if persistent:
                device = reopen(device)
                if witnessed:
                    server = Witness(device.ledger.store.binding, device.ledger.initial)
                    peer = Peer(server, server.key.public_key().public_bytes_raw(), server.binding)
                    device = reopen(replace(device, peer=peer))
                device.ledger.store.create(pack(vars(device.ledger.initial)))
            device.put("AGENTS.md", fixture(source), None)
            device.record(initial, None)
            machines[name] = device
        yield machines, publisher, approvals


def selection(device, payload, base=OLD):
    current = device.read()
    status, _ = versions.compare("rules", current, False, base, payload)
    profile = dict(schema=1, kind="work" if device.name == "A" else "personal",
                   subscribe=["rules"], hold=[], reviewed={"rules": ["global-rules"]})
    evidence = {"rules": dict(status=status, base=BASE if base else None)}
    decision = devices.plan(profile, evidence)["items"][0]["decision"]
    return decision, current


def claim(device, body, before, after, undo):
    return dict(domain="approval", device=device.name, component="rules", commit=TARGET,
                release=rules.digest(pack(body)), before=rules.digest(before),
                after=rules.digest(after), undo=undo)


def preview(device, envelope, payload=NEW, *, undo=True, base=OLD):
    body = release(device.publisher, envelope, payload)
    state, _ = device.state()
    check(body["serial"] >= state["floor"], "replay")
    if body["serial"] == state["floor"]:
        check(state["bundle"] is not None and
              body == state["bundle"]["release"]["body"], "collision")
        check(state["phase"] == "accepted", "paused")
        check(rules.digest(device.read() or b"") ==
              state["bundle"]["approval"]["body"]["after"], "drift")
        return "same", None
    check(state["phase"] != "prepared", "pending")
    decision, current = selection(device, payload, base)
    if decision != "upgrade":
        return decision, None
    return decision, claim(device, body, current, rules.merge(current, payload), undo)


def validate_record(device, state):
    bundle = state["bundle"]
    check(isinstance(bundle, dict) and set(bundle) == {"release", "approval"}, "state")
    body = release(device.publisher, bundle["release"], NEW, recovery=True)
    permit = verify(device.approver, bundle["approval"], "approval")
    check(body["serial"] == state["floor"] and state["floor"] > 1, "state")
    check(permit.get("device") == device.name and permit.get("component") == "rules" and
          permit.get("commit") == TARGET and permit.get("release") == rules.digest(pack(body))
          and type(permit.get("undo")) is bool, "approval")
    return permit


def install(device, envelope, authorization, payload=NEW, checkpoint=None):
    approved = verify(device.approver, authorization, "approval")
    check(type(approved.get("undo")) is bool, "approval")
    state, prior = device.state()
    decision, expected = preview(device, envelope, payload, undo=approved["undo"])
    check(decision == "upgrade" and approved == expected, "approval")
    before = device.read()
    check(before is not None and rules.digest(before) == approved["before"], "drift")
    after = rules.merge(before, payload)
    check(rules.digest(after) == approved["after"], "drift")
    check(device.state()[1] == prior, "drift")
    device.put("before.bak", before, device.read("before.bak"))
    body = release(device.publisher, envelope, payload)
    check(body["serial"] > state["floor"], "replay")
    record = dict(phase="prepared", floor=body["serial"],
                  bundle=dict(release=envelope, approval=authorization))
    pending = pack(record)
    device.record(pending, prior)
    if checkpoint:
        checkpoint("before")
    # Recheck after the durable plan and immediately before the only forward write.
    check(device.state()[1] == pending and device.read("before.bak") == before, "drift")
    release(device.publisher, envelope, payload)
    rules.write(device.path("AGENTS.md"), after, before)
    if checkpoint:
        checkpoint("after")
    check(device.read() == after and selection(device, payload)[0] == "same", "readback")
    device.record(pack(dict(record, phase="accepted")), pending)
    return "accepted"


def recover(device):
    state, prior = device.state()
    if state["phase"] != "prepared":
        return "idle"
    permit = validate_record(device, state)
    now = device.read()
    backup = device.read("before.bak")
    if now is not None and rules.digest(now) == permit["before"]:
        result = "unchanged"
    elif now is None or rules.digest(now) != permit["after"]:
        result = "preserved"
    elif not permit["undo"]:
        result = "not_authorized"
    elif backup is None or rules.digest(backup) != permit["before"]:
        result = "bad_backup"
    else:
        check(device.state()[1] == prior and device.read("before.bak") == backup, "drift")
        device.put("AGENTS.md", backup, now)
        result = "restored"
    # Keep the high-water mark even when the original bytes are back.
    device.record(pack(dict(state, phase="paused")), prior)
    return result


def worker(pipe, device, bundle, stop):
    def checkpoint(position):
        if position == stop:
            pipe.send(position)
            pipe.recv()  # Parent terminates this process at a precise boundary.
    try:
        if device.ledger is None:
            device = reopen(device, checkpoint)
        if bundle is not None:
            result = install(device, *bundle, checkpoint=checkpoint)
        else:
            result = recover(device)
        checkpoint("settled")
        pipe.send(result)
    except Exception:
        pipe.send("failed")
    finally:
        pipe.close()


def restart(device, bundle=None, stop=None, *, fresh=False):
    ctx = multiprocessing.get_context("spawn")
    parent, child = ctx.Pipe()
    peer = replace(device.peer, server=WitnessChannel(child)) if device.peer is not None else None
    child_device = replace(device, ledger=None if fresh else ParentChannel(child), peer=peer)
    proc = ctx.Process(target=worker, args=(child, child_device, bundle, stop))
    proc.start()
    child.close()
    try:
        while True:
            check(parent.poll(30), "timeout")
            result = parent.recv()
            if not isinstance(result, tuple):
                break
            if len(result) == 3 and device.peer is not None:
                try:
                    answer = device.peer.server.respond(*result)
                except (Rejected, OSError, EOFError):
                    answer = None
                parent.send(answer)
                continue
            check(not fresh, "unexpected ledger request")
            prior, proposed = result
            try:
                device.ledger.confirm(prior, proposed)
            except Rejected:
                parent.send(False)
                continue
            if stop == "anchor" and proposed and proposed.phase == "accepted":
                # Kill before acknowledging the reservation. The child is
                # blocked on the pipe and has not written either local file.
                result = stop
                break
            parent.send(True)
        if stop:
            check(result == stop and proc.is_alive(), "checkpoint")
            proc.kill()
        proc.join(15)
        check(not proc.is_alive() and proc.exitcode is not None and
              (proc.exitcode != 0 if stop else proc.exitcode == 0), "child")
        return result
    finally:
        if proc.is_alive():
            proc.kill()
            proc.join()
        parent.close()
        proc.close()


def fingerprint(device):
    info = device.path("AGENTS.md").stat()
    return device.read(), info.st_ino, info.st_mtime_ns


def denied(operation, code):
    try:
        operation()
    except Rejected as exc:
        check(exc.args == (code,), "unexpected rejection")
        return code
    raise Rejected("unexpected acceptance")


def proposal(device, signer, keys, undo=True):
    envelope = signed(signer, manifest(int(time.time())))
    decision, request = preview(device, envelope, undo=undo)
    check(decision == "upgrade")
    return envelope, signed(keys[device.name], request)


def device_demo():
    with laboratory() as (machines, signer, keys):
        a, b = machines.values()
        packet, approval = proposal(a, signer, keys)
        original = fingerprint(b)
        decision, request = preview(b, packet)
        check(decision == "conflict" and request is None)
        denied(lambda: install(b, packet, approval), "approval")
        check(install(a, packet, approval) == "accepted")
        check(a.read() == fixture(NEW) and a.read("before.bak") == fixture(OLD))
        updated = fingerprint(a)
        check(preview(a, packet) == ("same", None) and recover(a) == "idle")
        check(fingerprint(a) == updated and fingerprint(b) == original)
        return dict(A="accepted", B="preserved", B_status=decision, repeat="same",
                    outside_unchanged=True, serial=a.state()[0]["floor"])


def rejection_demo():
    with laboratory() as (machines, signer, keys):
        a, b = machines.values()
        packet, approval = proposal(a, signer, keys)
        body = packet["body"]
        permit = approval["body"]
        original = fingerprint(a)
        outcomes = {}

        def attempt(name, error, env=packet, auth=approval, payload=NEW):
            before = fingerprint(a)
            outcomes[name] = denied(lambda: install(a, env, auth, payload), error)
            check(before == fingerprint(a))

        attempt("unsigned_change", "release", dict(packet, body=dict(body, serial=5)))
        attempt("wrong_signer", "release", signed(keys["B"], body))
        attempt("payload", "digest", payload=b"other")
        for field, value in (("commit", BASE), ("component", "other"),
                             ("branch", "other"), ("source", "other")):
            attempt(field, "binding", signed(signer, dict(body, **{field: value})))
        now = int(time.time())
        attempt("expired", "time", signed(signer, dict(body, not_before=now-200, expires=now-1)))
        attempt("future", "time", signed(signer, dict(body, not_before=now+600)))
        attempt("serial", "metadata", signed(signer, dict(body, serial=True)))
        attempt("no_approval", "approval", auth=None)
        attempt("different_device", "approval", auth=signed(keys["B"], permit))
        attempt("wrong_scope", "approval", auth=signed(keys["A"], dict(permit, device="B")))
        attempt("wrong_output", "approval", auth=signed(keys["A"], dict(permit, after="0"*64)))
        attempt("undo_tamper", "approval", auth=dict(approval, body=dict(permit, undo=False)))
        attempt("release_changed", "approval", signed(signer, dict(body, serial=3)))
        check(preview(a, packet, base=None)[0] == "unknown")
        check(selection(b, OLD)[0] == "custom" and preview(b, packet)[0] == "conflict")
        check(fingerprint(a) == original and a.read("before.bak") is None)
        edited = original[0] + b"additional local notes\n"
        a.put("AGENTS.md", edited, original[0])
        attempt("edited_since_preview", "approval")
        check(a.read() == edited and a.read("before.bak") is None)
        a.put("AGENTS.md", original[0], edited)
        checkpoints = {}

        def remember(position):
            if position == "before":
                checkpoints["prepared"] = a.read("state.json")

        install(a, packet, approval, checkpoint=remember)
        attempt("replay", "replay", signed(signer, dict(body, serial=1)))
        attempt("collision", "collision", signed(signer, dict(body, expires=body["expires"]+1)))
        attempt("duplicate", "approval")
        accepted = fingerprint(a)
        a.put("state.json", checkpoints["prepared"], a.read("state.json"))
        outcomes["stale_prepared"] = denied(lambda: recover(a), "state")
        check(fingerprint(a) == accepted)
        attempt("stale_install", "state")
        return dict(rejected=outcomes, custom="preserved", unknown="blocked",
                    target_unchanged_on_rejection=True)


def interruption(kind):
    expected = {"before": "unchanged", "after": "restored", "edited": "preserved",
                "backup": "bad_backup", "no_undo": "not_authorized"}[kind]
    with laboratory() as (machines, signer, keys):
        a, b = machines.values()
        other = fingerprint(b)
        original = fingerprint(a)
        packet, approval = proposal(a, signer, keys, undo=kind != "no_undo")
        stop = "before" if kind == "before" else "after"
        restart(a, (packet, approval), stop)
        check(a.state()[0]["phase"] == "prepared" and a.read("before.bak") == original[0])
        check(a.read() == (original[0] if stop == "before" else fixture(NEW)))
        if kind == "edited":
            a.put("AGENTS.md", a.read() + b"later edit\n", a.read())
        if kind == "backup":
            a.put("before.bak", b"corrupt\n", original[0])
        interrupted = fingerprint(a)
        result = restart(a)
        check(result == expected)
        fixed = fingerprint(a)
        if kind == "after":
            check(fixed[0] == original[0])
        else:
            check(fixed == interrupted)
        if kind == "before":
            check(fixed == original)
        again = restart(a)
        check(again == "idle" and fingerprint(a) == fixed and fingerprint(b) == other)
        check(a.state()[0]["floor"] == 2 and a.state()[0]["phase"] == "paused")
        denied(lambda: install(a, packet, approval), "paused")
        replay = signed(signer, dict(packet["body"], serial=1))
        denied(lambda: install(a, replay, approval), "replay")
        check(fingerprint(a) == fixed)
        return dict(interrupted=stop, recovery=result, second=again, floor=2, retry="paused")


def recovery_demo():
    return {k: interruption(k) for k in ("before", "after", "edited", "backup", "no_undo")}


def rollback_demo():
    with laboratory() as (machines, signer, keys):
        a, b = machines.values()
        packet, approval = proposal(a, signer, keys)
        other = fingerprint(b)
        pair = {}

        def capture(position):
            if position == "before":
                for name in ("state.json", "witness.json"):
                    pair[name] = a.read(name)

        check(install(a, packet, approval, checkpoint=capture) == "accepted")
        accepted = fingerprint(a)
        for name, value in pair.items():
            a.put(name, value, a.read(name))
        denied(lambda: preview(a, packet), "anchor")
        denied(lambda: install(a, packet, approval), "anchor")
        denied(lambda: recover(a), "anchor")
        check(restart(a) == "failed" and fingerprint(a) == accepted)
        check(all(a.read(name) == value for name, value in pair.items()))
        check(recover(b) == "idle" and fingerprint(b) == other)

    with laboratory() as (machines, signer, keys):
        a = machines["A"]
        restart(a, proposal(a, signer, keys), "anchor")
        written = fingerprint(a)
        check(written[0] == fixture(NEW))
        denied(lambda: recover(a), "anchor")
        check(restart(a) == "failed" and fingerprint(a) == written)
    return dict(pair="blocked", interrupted_commit="blocked", target_preserved=True,
                other_device_unchanged=True)


def controller(device, bundle=None, stop=None):
    """Launch a fresh ledger owner with no in-memory marks or signing keys."""
    check(isinstance(device.ledger, DurableLedger), "anchor")
    return restart(device, bundle, stop, fresh=True)


def persistence_demo():
    results = {}
    with laboratory(persistent=True) as (machines, signer, keys):
        a, b = machines.values()
        packet = proposal(a, signer, keys)
        other = fingerprint(b)
        check(controller(a, packet) == "accepted")
        final = fingerprint(a)
        check(final[0] == fixture(NEW) and controller(a) == "idle")
        check(preview(reopen(a), packet[0]) == ("same", None))
        check(controller(b) == "idle" and fingerprint(b) == other)
        results["clean_exit"] = "accepted"

    for stop, expected in (("before", "unchanged"), ("after", "restored"),
                           ("accepted_commit", "restored"), ("accepted_saved", "blocked"),
                           ("settled", "idle")):
        with laboratory(persistent=True) as (machines, signer, keys):
            a = machines["A"]
            original = fingerprint(a)
            controller(a, proposal(a, signer, keys), stop)
            interrupted = fingerprint(a)
            if stop == "before":
                check(interrupted == original)
            else:
                check(interrupted[0] == fixture(NEW))
            if expected == "blocked":
                denied(lambda: recover(reopen(a)), "anchor")
                check(controller(a) == "failed" and fingerprint(a) == interrupted)
            else:
                check(controller(a) == expected)
                fixed = fingerprint(a)
                check(fixed[0] == (fixture(NEW) if stop == "settled" else original[0]))
                check(controller(a) == "idle" and fingerprint(a) == fixed)
            results[stop] = expected
    return results


def witness_demo():
    with laboratory(witnessed=True) as (machines, signer, keys):
        a, b = machines.values()
        packet = proposal(a, signer, keys)
        paths = [a.path(name) for name in ("AGENTS.md", "before.bak", "state.json", "witness.json")]
        paths.append(a.ledger.path)
        snapshot = {}

        def remember(position):
            if position == "after":
                snapshot.update((p, p.read_bytes()) for p in paths)

        check(install(a, *packet, checkpoint=remember) == "accepted")
        check(controller(a) == "idle")
        # Test fixture only: rewind the entire device and its D4 database.
        for path, data in snapshot.items():
            path.write_bytes(data)
        target = fingerprint(a)
        denied(lambda: recover(reopen(a)), "anchor")
        denied(lambda: install(reopen(a), *packet), "anchor")
        check(controller(a) == "failed" and fingerprint(a) == target)
        check(all(p.read_bytes() == saved for p, saved in snapshot.items()))
        check(controller(b) == "idle" and b.read() == fixture(CUSTOM))

    with laboratory(witnessed=True) as (machines, signer, keys):
        a = machines["A"]
        packet = proposal(a, signer, keys)
        controller(a, packet, "after")
        written = fingerprint(a)
        a.peer.server.online = False
        for op in (lambda: preview(a, packet[0]), lambda: install(a, *packet), lambda: recover(a)):
            denied(op, "offline")
        check(controller(a) == "failed" and fingerprint(a) == written)
        a.peer.server.online = True
        check(controller(a) == "restored" and a.read() == fixture(OLD))
        fixed = fingerprint(a)
        check(controller(a) == "idle" and fingerprint(a) == fixed)

    with laboratory(witnessed=True) as (machines, signer, keys):
        a = machines["A"]
        controller(a, proposal(a, signer, keys), "accepted_witnessed")
        written = fingerprint(a)
        check(written[0] == fixture(NEW))
        check(controller(a) == "failed" and fingerprint(a) == written)
    return dict(joint_rollback="blocked", offline="blocked", reconnected="restored",
                repeat="idle", interrupted_reservation="blocked", other_device_unchanged=True)


def main():
    parser = versions.Parser(description=__doc__, allow_abbrev=False)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--demo", action="count", default=0)
    mode.add_argument("--case", action="append", choices=CASES)
    parser.add_argument("--json", action="count", default=0)
    args = parser.parse_args()
    if max(args.demo, len(args.case or []), args.json) > 1:
        parser.error("")
    if Ed25519PrivateKey is None or not hasattr(Ed25519PublicKey, "public_bytes_raw"):
        print("演练需要可选依赖 cryptography（Ed25519 和 public_bytes_raw）。未执行更新。", file=sys.stderr)
        return 2
    try:
        output = {}
        for name in args.case or CASES:
            output[name] = {"devices": device_demo, "rejection": rejection_demo,
                            "recovery": recovery_demo, "rollback": rollback_demo,
                            "persistence": persistence_demo,
                            "witness": witness_demo}[name]()
        if args.json:
            print(json.dumps(dict(demo=True, algorithm="Ed25519", cases=output), sort_keys=True))
        else:
            print("离线演练通过 · 临时 Ed25519 测试密钥 · 未连接真实设备")
            if "devices" in output:
                print("甲更新一段规则，重复预览无变化。乙保留本地定制。")
            if "rejection" in output:
                print("拒绝检查通过", len(output["rejection"]["rejected"]), "项，拒绝时目标未变。")
            if "recovery" in output:
                print("替换前中断保留原件，替换后中断按授权还原。后续编辑、损坏备份或无许可时不覆盖。")
                print("五次强制终止均已验证二次恢复无写入、失败版本暂停和旧版本拒绝。")
            if "rollback" in output:
                print("双份旧快照和父进程登记后中断均已拦截，保留目标与现场。")
            if "persistence" in output:
                print("独立记录已跨控制进程重启复核，事务提交前可按授权恢复，登记与本地状态不符时停写。")
            if "witness" in output:
                print("设备和数据库同步回退、失联和见证登记中断均停写。复联后按最新核验结果恢复。")
    except Exception:
        print("演练未通过，请检查隔离环境及可选依赖。", file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
