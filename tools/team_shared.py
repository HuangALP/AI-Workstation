"""Build the paired-phone view from two already approved minimal lists only."""
import argparse
from datetime import datetime, timedelta, timezone
import hashlib
import json
import os
from pathlib import Path
import re
import stat
import sys
import tempfile
import unicodedata

ROLES = frozenset("设备总控 项目主控 项目协调 工具维护 仓库维护 资料整理 日常记录 外部协作 内容校对 独立复核".split())
DEVICES = ("work", "personal")
NAME = "team-shared.json"
LIMIT = 32768
TTL = timedelta(days=30)


def require(ok):
    if not ok:
        raise ValueError("invalid or unverified directory")


def unique(pairs):
    obj = dict(pairs)
    require(len(obj) == len(pairs))
    return obj


def decode(raw):
    require(0 < len(raw) <= LIMIT)
    return json.loads(raw.decode("utf-8"), object_pairs_hook=unique)


def date(s):
    require(isinstance(s, str) and re.fullmatch(r"[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2}Z", s))
    return datetime.fromisoformat(s[:-1] + "+00:00")


def exact(obj, fields):
    require(isinstance(obj, dict) and set(obj) == set(fields.split()))


def common(obj):
    require(type(obj["schema"]) is int and obj["schema"] == 1)


def identity(row):
    a = row["alias"]
    require(row["role"] in ROLES and isinstance(a, str) and a == a.strip())
    normalized = unicodedata.normalize("NFKC", a)
    for s in (a, normalized):
        require(1 <= len(s) <= 32 and all(c.isalnum() or c in " _·-" for c in s))
    key = "".join(normalized.split()).casefold()
    require(any(c.isalpha() for c in key))
    require(not re.search(r"\d{8}|[0-9a-f]{16}|github_pat|gh[pousr]_|[a-f0-9]{8}-[a-f0-9]{4}-", key))
    return key


def validate(cache):
    exact(cache, "schema checked_at verified_at status rows")
    common(cache)
    require(cache["status"] in ("ok", "review", "offline"))
    require(date(cache["verified_at"]) <= date(cache["checked_at"]))
    require(isinstance(cache["rows"], list) and len(cache["rows"]) <= 128)
    seen = set()
    for row in cache["rows"]:
        exact(row, "device alias role offline")
        require(row["device"] in DEVICES and type(row["offline"]) is bool)
        require(cache["status"] != "ok" or not row["offline"])
        require(cache["status"] != "offline" or row["offline"])
        pair = row["device"], identity(row)
        require(pair not in seen)
        seen.add(pair)


def build(sources, checked, previous=None):
    now = date(checked)
    if previous is not None:
        validate(previous)
        require(date(previous["checked_at"]) <= now)
    exact(sources, "work personal")
    rows, names = [], set()
    review = False
    for device in DEVICES:
        src = sources[device]
        exact(src, "schema device verified_at members")
        common(src)
        require(src["device"] == device)
        age = now - date(src["verified_at"])
        require(age >= timedelta())
        stale = age > TTL
        review |= stale
        members = src["members"]
        require(isinstance(members, list) and len(members) <= 64)
        seen = set()
        trusted = {(r["alias"], r["role"]) for r in (previous or {}).get("rows", [])
                   if r["device"] == device}
        for m in members:
            exact(m, "alias role")
            key = identity(m)
            require(key not in seen)
            seen.add(key)
            # Never introduce a new stale entry or resurrect a removed one.
            if stale and (m["alias"], m["role"]) not in trusted:
                continue
            review |= key in names
            names.add(key)
            rows.append(dict(device=device, alias=m["alias"], role=m["role"], offline=stale))
    rows.sort(key=lambda r: (DEVICES.index(r["device"]), identity(r)))
    if not previous and any(now - date(sources[d]["verified_at"]) > TTL for d in DEVICES):
        raise ValueError("no trusted baseline")
    verified = previous["verified_at"] if previous and any(
        now - date(sources[d]["verified_at"]) > TTL for d in DEVICES) else checked
    return dict(schema=1, verified_at=verified, checked_at=checked,
                status="review" if review else "ok", rows=rows)


def unavailable(previous, checked, status):
    require(status in ("offline", "review") and previous is not None)
    validate(previous)
    require(date(checked) >= date(previous["checked_at"]))
    return dict(previous, checked_at=checked, status=status,
                rows=[dict(r, offline=True) for r in previous["rows"]])


def safe_dir(root):
    raw = str(root)
    require(raw and not raw.startswith(("\\", "//")) and ".." not in Path(raw).parts)
    p = Path(root).absolute()
    for part in (*reversed(p.parents), p):
        st = part.lstat()
        require(stat.S_ISDIR(st.st_mode) and not getattr(st, "st_file_attributes", 0) & 1024)
    return p


def read(path):
    try:
        st = path.lstat()
    except FileNotFoundError:
        return None
    require(stat.S_ISREG(st.st_mode) and st.st_nlink == 1 and st.st_size <= LIMIT)
    require(not getattr(st, "st_file_attributes", 0) & 1024)
    with path.open("rb") as f:
        require(os.path.samestat(st, os.fstat(f.fileno())))
        raw = f.read(LIMIT + 1)
    validate(decode(raw))
    return raw


def fingerprint(raw):
    return "absent" if raw is None else hashlib.sha256(raw).hexdigest()


def write(root, expected, checked, payload=None, failure=None):
    directory = safe_dir(root)
    path = directory / NAME
    lock = directory / (NAME + ".lock")
    lock.mkdir()
    try:
        original = read(path)
        require(fingerprint(original) == expected)
        old = decode(original) if original is not None else None
        if failure:
            require(payload is None)
            obj = unavailable(old, checked, failure)
        else:
            obj = build(decode(payload), checked, old)
        validate(obj)
        data = (json.dumps(obj, ensure_ascii=False, separators=(",", ":")) + "\n").encode()
        require(len(data) <= LIMIT)
        if data == original:
            return "same"
        fd, tmp = tempfile.mkstemp(dir=directory, prefix=".team-", suffix=".tmp")
        try:
            with os.fdopen(fd, "wb") as stream:
                stream.write(data)
                stream.flush()
                os.fsync(stream.fileno())
            require(read(Path(tmp)) == data and safe_dir(directory) == directory and read(path) == original)
            os.replace(tmp, path)
            require(read(path) == data)
        finally:
            Path(tmp).unlink(missing_ok=True)
        return obj["status"]
    finally:
        lock.rmdir()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--write", metavar="EXISTING_DIRECTORY")
    parser.add_argument("--expect", metavar="SHA256_OR_ABSENT")
    parser.add_argument("--mark", choices=("offline", "review"))
    args = parser.parse_args()
    checked = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    if args.write and args.expect:
        raw = None if args.mark else sys.stdin.buffer.read(LIMIT + 1)
        print(write(args.write, args.expect, checked, raw, args.mark))
    elif not any(vars(args).values()):
        sample = {d: dict(schema=1, device=d, verified_at=checked, members=[
            dict(alias=a, role="内容校对")]) for d, a in zip(DEVICES, ("书单 A", "书单Ａ"))}
        print(json.dumps(build(sample, checked), ensure_ascii=False))
    else:
        parser.error("supply --write and --expect together")


if __name__ == "__main__":
    try:
        main()
    except (ValueError, TypeError, OSError, RecursionError):
        sys.exit("Cache not confirmed. Check source, file and lock before retry.")
