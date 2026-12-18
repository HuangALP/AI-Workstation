"""Build one offline health page from a versions.py JSON report or a fictional demo."""

import argparse
import base64
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import re
import sys


sys.dont_write_bytecode = True
sys.path.insert(0, str(Path(__file__).resolve().parent))
import rules
import versions


TEMPLATE = Path(__file__).absolute().with_name("health.html")
MARK = b"<!-- ai-workstation-health:v1 sha256="
HEALTH = ("running", "paused", "unreachable", "unknown")
EVIDENCE = ("match", "changed", "none")


def _lexical(path):
    # Python 3.13+ moved the Windows device-name check to os.path.
    reserved = getattr(os.path, "isreserved", lambda p: Path(p).is_reserved())
    if (".." in path.parts or str(path).startswith(("//", "\\\\")) or
            (path.anchor and not path.is_absolute()) or any(
                ":" in p or p.endswith((" ", ".")) or (os.name == "nt" and reserved(p))
                for p in path.parts if p != path.anchor)):
        raise ValueError
    if os.name == "nt" and path.is_absolute() and not re.fullmatch("[A-Za-z]:", path.drive):
        raise ValueError


def _local(path):
    _lexical(path)
    path = path if path.is_absolute() else Path.cwd() / path
    _lexical(path)
    if os.name == "nt":
        import ctypes
        # Never traverse mapped shares or drives of unknown type.
        if ctypes.windll.kernel32.GetDriveTypeW(path.anchor) not in (2, 3, 6):
            raise ValueError
    return path


def _path(path):
    return rules.local_path(_local(path))


def _read(path):
    path = _path(path)
    if path.stat().st_size > 1024 * 1024:
        raise ValueError
    return path.read_bytes()


def _sha(value):
    if not isinstance(value, str) or not re.fullmatch("[0-9a-f]{40}", value):
        raise ValueError
    return value


def _utc(value):
    if not isinstance(value, datetime) or value.utcoffset() is None:
        raise ValueError
    return value.astimezone(timezone.utc).isoformat().replace("+00:00", "Z")


def _items(rows, evidence):
    if not isinstance(rows, list) or not 1 <= len(rows) <= len(versions.FILES):
        raise ValueError
    if not isinstance(evidence, dict) or any(v not in EVIDENCE for v in evidence.values()):
        raise ValueError
    items = {}
    for row in rows:
        if not isinstance(row, dict):
            raise ValueError
        key, status, base = row.get("id"), row.get("status"), row.get("base")
        if (not isinstance(key, str) or key not in versions.FILES or key in items
                or not isinstance(status, str) or status not in versions.ADVICE or "base" not in row
                or (base is None and status in ("upgrade", "custom", "conflict"))):
            raise ValueError
        items[key] = {"id": key, "base": None if base is None else _sha(base),
                      "status": status, "evidence": evidence.get(key, "none")}
    if not evidence.keys() <= items.keys():
        raise ValueError
    return list(items.values())


def _seal(page):
    # Detect edits before replacement. This checksum is not an authentication key.
    return page + MARK + hashlib.sha256(page).hexdigest().encode() + b" -->\n"


def _owned(data):
    body, marker, _ = data.rpartition(MARK)
    return bool(body and marker and _seal(body) == data)


def render(report, *, health="unknown", evidence=None, checked_at=None, demo=False) -> str:
    """Only explicit API arguments can supply runtime observations and evidence."""
    if not isinstance(report, dict) or not isinstance(demo, bool) or health not in HEALTH:
        raise ValueError
    data = {"demo": demo, "target": _sha(report.get("target")),
            "checkedAt": None if checked_at is None else _utc(checked_at),
            "generatedAt": _utc(datetime.now(timezone.utc)), "health": health,
            "items": _items(report.get("items"), {} if evidence is None else evidence)}
    payload = json.dumps(data, separators=(",", ":")).replace("<", "\\u003c")
    # Hash the same normalized text that the HTML parser will see.
    template = _read(TEMPLATE).decode("utf-8-sig").replace("\r\n", "\n").replace("\r", "\n")
    if template.count("__HEALTH_DATA__") != 1 or template.count("<!--HEALTH_CSP-->") != 1:
        raise ValueError
    page = template.replace("__HEALTH_DATA__", payload)
    policy = ["default-src 'none'", "base-uri 'none'", "form-action 'none'",
              "connect-src 'none'", "object-src 'none'"]
    for tag in ("style", "script"):
        blocks = re.findall(f"<{tag}>(.*?)</{tag}>", page, re.S)
        if len(blocks) != 1 or (tag == "script" and payload not in blocks[0]):
            raise ValueError
        token = base64.b64encode(hashlib.sha256(blocks[0].encode()).digest()).decode()
        policy.append(f"{tag}-src 'sha256-{token}'")
    meta = '<meta http-equiv="Content-Security-Policy" content="' + "; ".join(policy) + '">'
    return _seal(page.replace("<!--HEALTH_CSP-->", meta).encode()).decode()


def publish(path: Path, html: str, replace=False):
    """Atomically publish in an existing private directory; preserve other files."""
    data = html.encode()
    if path.name != "index.html" or not _owned(data) or not isinstance(replace, bool):
        raise ValueError
    path = _path(path)
    try:
        old = _read(path)
    except FileNotFoundError:
        old = None
    if old is not None and (not replace or not _owned(old)):
        raise ValueError
    # The installer already uses exclusive creation and checks the original again
    # before atomic replacement. Serialize writers sharing this output directory.
    lock = path.with_name(".health.lock")
    lock.mkdir(mode=0o700)
    try:
        rules.write(path, data, old)
    finally:
        lock.rmdir()


def _demo():
    statuses = ("same", "upgrade", "custom", "conflict", "unknown",
                "missing", "same", "same", "upgrade")
    rows, evidence = [], {}
    for key, status in zip(versions.FILES, statuses, strict=True):
        base = {"same": "2" * 40, "unknown": None, "missing": None}.get(status, "1" * 40)
        rows.append({"id": key, "base": base, "status": status})
        if status in ("same", "upgrade"):
            evidence[key] = "match"
        elif status in ("custom", "conflict"):
            evidence[key] = "changed"
    return render({"target": "2" * 40, "items": rows}, health="running", evidence=evidence,
                  checked_at=datetime.now(timezone.utc), demo=True)


def _unique(pairs):
    result = dict(pairs)
    if len(result) != len(pairs):
        raise ValueError
    return result


def main():
    parser = versions.Parser(description=__doc__, allow_abbrev=False)
    source = parser.add_mutually_exclusive_group(required=True)
    source.add_argument("--report", action="append", type=Path, metavar="FILE")
    source.add_argument("--demo", action="count", default=0)
    parser.add_argument("--output", action="append", required=True, type=Path, metavar="DIR/index.html")
    parser.add_argument("--replace", action="count", default=0)
    args = parser.parse_args()
    if max(args.demo, len(args.report or []), len(args.output), args.replace) > 1:
        parser.error("")
    try:
        if args.demo:
            html = _demo()
        else:
            report = json.loads(_read(args.report[0]).decode("utf-8-sig"), object_pairs_hook=_unique)
            html = render(report)
        publish(args.output[0], html, replace=bool(args.replace))
    except (OSError, ValueError, RuntimeError, OverflowError):
        print("生成已停止，请检查输入、目标目录和已有页面。", file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
