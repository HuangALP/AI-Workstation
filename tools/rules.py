"""Preview, merge or undo one checksummed section in an explicit AGENTS.md."""

import argparse
import difflib
import hashlib
import json
import os
from pathlib import Path
import re
import stat
import sys
import tempfile


SOURCE = Path(__file__).absolute().parent.parent / "agents" / "common.md"
PREFIX = "<!-- ai-workstation:begin v1 sha256="
END = "<!-- ai-workstation:end -->"
RESERVED = re.compile(r"ai[-_ ]?workstation\s*(?::|(?:[-_ ]+(?:begin|end)\b))", re.I)
BLOCK = re.compile(
    r"^" + re.escape(PREFIX) + r"([0-9a-f]{64}) -->(\r?\n)"
    r"(.+?\n)" + re.escape(END) + r"(?=\r?\n|\Z)", re.M | re.S
)


def digest(data):
    return hashlib.sha256(data).hexdigest()


def local_path(path):
    """Check all components before collapsing '..', including Windows junctions."""
    path = Path.cwd() / path
    if not path.is_absolute() or path.drive.startswith("\\\\"):
        raise ValueError("Use an explicit local path")
    for entry in [*reversed(path.parents), path]:
        try:
            info = entry.lstat()
        except FileNotFoundError:
            if entry == path:
                break
            raise
        attrs = getattr(info, "st_file_attributes", 0)
        if stat.S_ISLNK(info.st_mode) or attrs & stat.FILE_ATTRIBUTE_REPARSE_POINT:
            raise ValueError(f"Refusing a link or reparse point: {entry}")
        if entry == path and (not stat.S_ISREG(info.st_mode) or info.st_nlink != 1):
            raise ValueError(f"Expected one regular, unlinked file: {entry}")
    return Path(os.path.abspath(path))


def read(path):
    path = local_path(path)
    try:
        data = path.read_bytes()
    except FileNotFoundError:
        return None
    if b"\0" in data:
        raise ValueError("NUL byte: expected UTF-8 Markdown")
    data.decode("utf-8")
    return data


def check_writable(path):
    # A writable directory alone can permit replacing a read-only file on POSIX.
    if not path.stat().st_mode & stat.S_IWUSR or not os.access(path, os.W_OK):
        raise ValueError(f"Read-only target: {path}")


def section(text):
    marks = RESERVED.findall(text)
    if not marks:
        return None
    block = BLOCK.search(text)
    if len(marks) != 2 or not block or digest(block[3].encode()) != block[1]:
        raise ValueError("Conflicting, damaged or edited ai-workstation markers/body")
    return block


def merge(old, source):
    text = (old or b"").decode("utf-8-sig")
    bom = b"\xef\xbb\xbf" if old and old.startswith(b"\xef\xbb\xbf") else b""
    block = section(text)
    if not source:
        raise ValueError("Missing or empty agents/common.md")
    body = source.decode("utf-8-sig").replace("\r\n", "\n").rstrip("\n")
    if not body.strip() or "\r" in body or RESERVED.search(body):
        raise ValueError("Invalid common rules or reserved markers in source")
    external = text if not block else text[:block.start()] + text[block.end():]
    if body in external.replace("\r\n", "\n"):
        raise ValueError("Common rules already present outside a managed section")
    first = re.search(r"\r?\n", text)
    newline = block[2] if block else (first[0] if first else "\n")
    body = (body + "\n").replace("\n", newline)
    managed = PREFIX + digest(body.encode()) + " -->" + newline + body + END
    if block:
        result = text[:block.start()] + managed + text[block.end():]
    else:
        separator = newline if text and not text.endswith("\n") else ""
        result = text + separator + managed + newline
    section(result)
    return bom + result.encode()


def backup_record(target, old, new):
    record = {"target": str(target), "after": digest(new),
              "before": None if old is None else old.decode()}
    data = json.dumps(record, sort_keys=True, separators=(",", ":")).encode()
    return target.with_name(f".AGENTS.md.{digest(data)}.bak"), data


def restore(target, current, backup):
    if current is None:
        raise ValueError("Missing rollback target")
    backup = local_path(backup)
    if backup.parent != target.parent or not re.fullmatch(r"\.AGENTS\.md\.[a-f0-9]{64}\.bak", backup.name):
        raise ValueError("Expected the original backup beside AGENTS.md")
    data = read(backup)
    if not data or digest(data) != backup.name.split(".")[-2]:
        raise ValueError("Missing or damaged backup")
    record = json.loads(data)
    if (not isinstance(record, dict) or set(record) != {"target", "after", "before"}
            or not isinstance(record["before"], (str, type(None)))):
        raise ValueError("Invalid backup")
    old = None if record["before"] is None else record["before"].encode()
    if backup_record(target, old, current) != (backup, data):
        raise ValueError("Target path or content differs from the backed-up operation")
    # Even a renamed/rebuilt backup must describe a merge with unchanged outside text.
    block = section(current.decode("utf-8-sig"))
    if not block or merge(old, block[3].encode()) != current:
        raise ValueError("Backup does not reverse this managed section")
    return old, data


def preview(target, rollback, old, source, new):
    # Use unambiguous fields. An absent AGENTS.md is distinct from an empty file.
    action = "rollback" if rollback else "merge"
    parts = [digest(value) if value is not None else None for value in (old, source, new)]
    plan = digest(json.dumps([action, str(target), *parts], separators=(",", ":")).encode())
    print("PREVIEW", target)
    # Do not let repeated lines in the user's own notes affect the displayed diff.
    lines = []
    for value in (old, new):
        block = section((value or b"").decode("utf-8-sig"))
        lines.append(block[0].splitlines() if block else [])
    print("\n".join(difflib.unified_diff(*lines, "before", "after", n=0, lineterm="")))
    if new is None:
        print("Would remove AGENTS.md (originally absent)")
    print("PLAN:", plan)
    return plan


def write(path, data, expected):
    """Publish a complete file. Never replace an unexpected file on creation."""
    fd, name = tempfile.mkstemp(prefix=".rules-", dir=path.parent)
    try:
        with os.fdopen(fd, "wb") as out:
            out.write(data)
            out.flush()
            os.fsync(out.fileno())
        if read(path) != expected:
            raise ValueError("File changed while preparing the write")
        if expected is None:
            os.link(name, path)
        else:
            check_writable(path)
            os.replace(name, path)
    finally:
        Path(name).unlink(missing_ok=True)


def run(args):
    if args.target.name != "AGENTS.md":
        raise ValueError("--target must name AGENTS.md")
    target = local_path(args.target)
    old = read(target)
    if args.rollback:
        new, source = restore(target, old, args.rollback)
    else:
        source = read(SOURCE)
        new = merge(old, source)
    if old == new:
        print("NO CHANGE")
        return
    if old is not None:
        check_writable(target)
    plan = preview(target, args.rollback, old, source, new)
    if not args.apply:
        return
    if args.expect != plan:
        raise ValueError("Missing or stale --expect PLAN. Review the preview again")
    lock = target.with_name(".AGENTS.md.rules.lock")
    lock.mkdir(mode=0o700)
    try:
        if read(target) != old:
            raise ValueError("Target changed; preview again")
        if args.rollback:
            if restore(target, old, args.rollback) != (new, source):
                raise ValueError("Backup changed")
        else:
            if read(SOURCE) != source:
                raise ValueError("Rules changed; preview again")
            backup, data = backup_record(target, old, new)
            if read(backup) is None:
                write(backup, data, None)
            if read(backup) != data:
                raise ValueError("Backup conflict")
            print("BACKUP:", backup, flush=True)
        if new is None:
            if read(target) != old:
                raise ValueError("Target changed before removal")
            check_writable(target)
            target.unlink()
        else:
            write(target, new, old)
        print("ROLLED BACK" if args.rollback else "APPLIED")
    finally:
        lock.rmdir()


def main():
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("--target", type=Path, action="append", required=True,
                        help="Local path ending in AGENTS.md")
    parser.add_argument("--rollback", type=Path, action="append", metavar="BACKUP",
                        help="Reverse one unchanged merge")
    parser.add_argument("--apply", action="count", default=0, help="Write the previewed change")
    parser.add_argument("--expect", action="append", metavar="PLAN",
                        help="Require the reviewed PLAN fingerprint when applying")
    args = parser.parse_args()
    if (len(args.target) != 1 or len(args.rollback or []) > 1 or args.apply > 1
            or len(args.expect or []) > args.apply):
        parser.error("Specify --target once and each option at most once")
    args.target = args.target[0]
    args.rollback = args.rollback[0] if args.rollback else None
    args.expect = args.expect[0] if args.expect else None
    try:
        run(args)
    except (OSError, ValueError, RecursionError) as error:
        print("ERROR:", error, file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
