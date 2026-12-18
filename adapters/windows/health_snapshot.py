"""Generate an offline component snapshot. Explicit local inputs only."""
import argparse
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import re
import subprocess
import sys

sys.dont_write_bytecode = True
sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "tools"))
import health
import versions


def atlas_health():
    """Use only a previously reviewed Atlas installation, never an input-supplied executable."""
    if os.name != "nt" or not os.environ.get("LOCALAPPDATA"):
        return "unknown"
    root = Path(os.environ["LOCALAPPDATA"]) / "AgentAtlas"
    try:
        if not root.is_absolute():
            return "unknown"
        if health._path(root / "paused").exists():
            return "paused"
        script = health._path(root / "app" / "start.py")
        if not script.is_file():
            return "unknown"
        result = subprocess.run([sys.executable, "-I", "-B", "-X", "utf8", script, "--health"],
                                cwd=script.parent, timeout=6, stdin=subprocess.DEVNULL,
                                stdout=subprocess.PIPE, stderr=subprocess.DEVNULL)
        if not result.returncode:
            return {b"Running": "running", b"Stopped": "unreachable"}.get(
                result.stdout.strip(), "unknown")
    except (ValueError, OSError, subprocess.SubprocessError):
        pass
    return "unknown"


def config(path, expected):
    raw = health._read(path)
    if hashlib.sha256(raw).hexdigest() != expected:
        raise ValueError
    data = json.loads(raw.decode("utf-8"), object_pairs_hook=health._unique)
    if not isinstance(data, dict) or set(data) != {"repo", "target", "files", "bases", "verified"}:
        raise ValueError
    files, bases, verified = (data[k] for k in ("files", "bases", "verified"))
    if not all(isinstance(m, dict) for m in (files, bases, verified)):
        raise ValueError
    if not files or not verified.keys() <= files.keys() or not bases.keys() <= files.keys():
        raise ValueError
    for location in (data["repo"], *files.values()):
        if not isinstance(location, str) or not Path(location).is_absolute() or ".." in Path(location).parts:
            raise ValueError
        health._lexical(Path(location))
    for digest in verified.values():
        if not isinstance(digest, str) or not re.fullmatch("[0-9a-f]{64}", digest):
            raise ValueError
    for rev in bases.values():
        health._sha(rev)
    return argparse.Namespace(repo=data["repo"], target=health._sha(data["target"]),
                              item=[f"{k}={p}" for k, p in files.items()],
                              base=[f"{k}={v}" for k, v in bases.items()],
                              baseline=None, expect=None), verified


def snapshot(path, expected, output, *, probe=False, replace=False):
    health._lexical(path)
    health._lexical(output)
    path, output = health._path(path), health._path(output)
    args, verified = config(path, expected)
    repo = health._local(Path(args.repo))
    # Validate each ancestor, including the checkout itself, before resolving
    # any name. Never follow a junction just to test directory containment.
    health._path(repo / ".git" / "HEAD")
    for item in args.item:
        health._local(Path(item.split("=", 1)[1]))
    for location in (path, output):
        if location.resolve().is_relative_to(repo.resolve()):
            raise ValueError
    start = datetime.now(timezone.utc)
    before = versions.inputs(args, repo)
    report = versions.inspect(args)
    state = atlas_health() if probe else "unknown"
    if before != versions.inputs(args, repo) or (args, verified) != config(path, expected):
        raise ValueError
    evidence = {}
    for key, digest in verified.items():
        _, data, override = before[0][key]
        if data is not None and not override:
            evidence[key] = "match" if hashlib.sha256(data).hexdigest() == digest else "changed"
    page = health.render(report, health=state, evidence=evidence, checked_at=start)
    health.publish(output, page, replace=replace)


def main():
    parser = versions.Parser(description=__doc__, allow_abbrev=False)
    for name in ("config", "expect", "output"):
        parser.add_argument("--" + name, required=True, action="append")
    parser.add_argument("--atlas-health", action="count", default=0)
    parser.add_argument("--replace", action="count", default=0)
    args = parser.parse_args()
    if max(len(args.config), len(args.expect), len(args.output), args.atlas_health, args.replace) > 1:
        parser.error("")
    try:
        snapshot(Path(args.config[0]), args.expect[0], Path(args.output[0]),
                 probe=bool(args.atlas_health), replace=bool(args.replace))
    except (OSError, ValueError, TypeError, RuntimeError, OverflowError):
        print("快照未更新。请核对输入指纹、仓库版本、文件和已有页面。", file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
