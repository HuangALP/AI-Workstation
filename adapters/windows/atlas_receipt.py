"""Local Atlas liveness receipt. No uploads, service management or logging."""
import argparse
from datetime import datetime, timedelta, timezone
import http.client
import json
import os
from pathlib import Path
import re
import stat
import time

DEVICES = {"work": "工作端", "home": "家庭端", "personal": "个人端"}
ZONE = timezone(timedelta(hours=8))
LIMIT = 32 * 1024 * 1024


def unique(pairs):
    obj = dict(pairs)
    if len(obj) != len(pairs):
        raise ValueError
    return obj


def directory(root):
    if not root.is_absolute() or root.drive.startswith("\\") or ".." in root.parts:
        raise ValueError
    for path in [*reversed(root.parents), root]:
        info = path.lstat()
        if not stat.S_ISDIR(info.st_mode) or getattr(info, "st_file_attributes", 0) & 1024:
            raise ValueError


def identity(root):
    directory(root)
    for flag in ("paused", "stop"):
        try:
            (root / flag).lstat()
        except FileNotFoundError:
            continue
        raise ValueError
    path = root / "monitor.json"
    meta = path.lstat()
    if (not stat.S_ISREG(meta.st_mode) or meta.st_nlink != 1 or
            getattr(meta, "st_file_attributes", 0) & 1024 or meta.st_size > 4096):
        raise ValueError
    with path.open("rb") as f:
        data = f.read(4097)
    if len(data) > 4096:
        raise ValueError
    info = json.loads(data.decode("utf8"), object_pairs_hook=unique)
    port, key, pid = info["port"], info["key"], info["pid"]
    if not (type(port) is int and 1024 <= port <= 65535 and
            re.fullmatch(r"[a-zA-Z0-9_-]{32}", key) and type(pid) is int and pid > 0):
        raise ValueError
    return port, key, pid


def fetch(endpoint, resource, limit):
    port, key, _ = endpoint
    conn = http.client.HTTPConnection("127.0.0.1", port, timeout=10)
    try:
        conn.request("GET", "/" + key + "/" + resource)
        with conn.getresponse() as response:
            if response.status != 200:
                raise ValueError
            body = response.read(limit + 1)
            if len(body) > limit:
                raise ValueError
            return body
    finally:
        conn.close()


def sample(endpoint, homepage=False):
    if fetch(endpoint, "health", 80) != b"Atlas local monitor":
        raise ValueError
    if homepage:
        html = fetch(endpoint, "", LIMIT)
        head, marker, rest = html.partition(b'<script id="payload" type="application/json">')
        raw, end, tail = rest.partition(b"</script>")
        if not (marker and end and head.startswith(b"<!doctype html>") and
                b"<title>Atlas" in head and tail.rstrip().endswith(b"</html>") and
                b"__BOARD__" not in tail and b"__INSIGHTS__" not in tail):
            raise ValueError
    else:
        raw = fetch(endpoint, "history", LIMIT)
    view = json.loads(raw.decode("utf8"), object_pairs_hook=unique)
    board = view["board"]
    stamp = board["scanned"]
    if type(stamp) is not int or not 0 <= time.time() * 1000 - stamp <= 35000:
        raise ValueError
    projects = board["projects"]
    if not isinstance(projects, list) or not projects:
        raise ValueError
    for p in projects:
        if not isinstance(p["id"], str) or not p["id"].strip() or not isinstance(p["tasks"], list):
            raise ValueError
        # Only auto-tracked projects can omit the task parser's issues field.
        if "issues" not in p and (p["tasks"] or p.get("updated") != 0 or
                                  not isinstance(p.get("activity"), list)):
            raise ValueError
    flags = [view["warnings"], board["errors"], *(p.get("issues", []) for p in projects)]
    if not all(isinstance(f, list) for f in flags) or type(board.get("partial", False)) is not bool:
        raise ValueError
    return stamp, bool(board.get("partial") or any(flags))


def attempt(endpoint, homepage):
    try:
        return sample(endpoint, homepage)
    except ConnectionRefusedError:
        return None


def probe(root):
    try:
        start, clock = time.monotonic(), time.time()
        endpoint = identity(root)
        before = attempt(endpoint, True)
        time.sleep(12)
        if identity(root) != endpoint:
            return "UNKNOWN"
        after = attempt(endpoint, False)
        elapsed = time.monotonic() - start
        if (identity(root) != endpoint or not 12 <= elapsed <= 32 or
                abs(time.time() - clock - elapsed) > 2):
            return "UNKNOWN"
        if before is None or after is None:
            return "FAILED" if before is after else "UNKNOWN"
        first, bad = before
        last, bad_last = after
        if last <= first:
            return "UNKNOWN"
        if bad or bad_last:
            return "FAILED" if bad and bad_last else "UNKNOWN"
        return "HEALTHY"
    except Exception:
        # Never print local exceptions, identifiers, payloads or request URLs.
        return "UNKNOWN"


def main():
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("--device", choices=DEVICES, help="explicitly check this local Windows device")
    args = parser.parse_args()
    if not args.device:
        print("DEMO 工作端 2000-01-01T00:00:00+08:00 UNKNOWN")
        return
    result = "UNVERIFIED"
    if os.name == "nt":
        try:
            root = Path.home() / "AppData" / "Local" / "AgentAtlas"
            result = probe(root)
        except Exception:
            result = "UNKNOWN"
    print("TRI-M1", DEVICES[args.device], datetime.now(ZONE).isoformat(timespec="seconds"), result)


if __name__ == "__main__":
    main()
