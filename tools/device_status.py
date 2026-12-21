"""Build and compare scoped receipts in memory. No discovery, credentials, remote access or writes."""
from datetime import datetime, timedelta, timezone
import hashlib
import json
import re
import sys

IDS = ("rules.periodic", "rules.peer")
TITLES = ("周期任务", "同级会话协作")
ALIASES = ("work", "personal")
ERRORS = ("none", "conflict", "partial", "failed", "unknown")
STAMP = "%Y-%m-%dT%H:%M:%SZ"


def check(condition):
    if not condition:
        raise ValueError("invalid or conflicting evidence")


def timestamp(value):
    check(isinstance(value, str) and re.fullmatch(r"[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2}Z", value))
    return datetime.strptime(value, STAMP).replace(tzinfo=timezone.utc)


def revision(value):
    check(isinstance(value, str) and re.fullmatch("[a-f0-9]{40}", value))


def public_index(markdown):
    """Use only the reviewed public Markdown, never a device file or its digest."""
    check(isinstance(markdown, str) and "\0" not in markdown)
    text = markdown.replace("\r\n", "\n")
    check("\r" not in text and not re.search(r"(?m)^ *(?:~~~|" + chr(96) * 3 + ")", text))
    headings = list(re.finditer(r"(?m)^## ([^\n]+)$", text))
    check(len(headings) == len(re.findall(r"(?m)^[ \t]*##(?!#)(?=[ \t]|$)", text)))
    result, last = {}, -1
    for key, title in zip(IDS, TITLES):
        matches = [i for i, m in enumerate(headings) if m[1].strip(" \t#") == title]
        check(len(matches) == 1 and matches[0] > last)
        last = matches[0]
        heading = headings[last]
        check(heading[1] == title and last + 1 < len(headings))
        end = headings[last + 1].start()
        check(text[heading.end():end].strip())
        data = text[heading.start():end].rstrip() + "\n"
        result[key] = hashlib.sha256(data.encode()).hexdigest()
    return result


def unique(pairs):
    check(len(dict(pairs)) == len(pairs))
    return dict(pairs)


def parse(raw):
    check(type(raw) is bytes and len(raw) <= 4096)
    return json.loads(raw.decode("utf-8"), object_pairs_hook=unique)


def validate(record, alias, sources, now):
    check(alias in ALIASES and type(record) is dict)
    check(set(record) == {"schema", "device", "updated_at", "components"})
    check(type(record["schema"]) is int and record["schema"] == 1 and record["device"] == alias)
    check(timestamp(record["updated_at"]) <= timestamp(now))
    rows = record["components"]
    check(type(rows) is list and len(rows) == len(IDS))
    for key, item in zip(IDS, rows):
        check(type(item) is dict and set(item) == {
            "id", "version", "sha256", "subscribed", "installed", "accepted", "error"})
        check(item["id"] == key and item["error"] in ERRORS)
        revision(item["version"])
        check(item["version"] in sources)
        expected = public_index(sources[item["version"]])[key]
        check(item["sha256"] == expected)
        check(all(type(item[k]) is bool for k in ("subscribed", "installed", "accepted")))
        check(not item["accepted"] or (item["installed"] and item["error"] == "none"))
    return record


def build(alias, observations, sources, now):
    """Observations map each known component to (revision, subscribed, installed, accepted, error)."""
    check(type(observations) is dict and set(observations) == set(IDS))
    rows = []
    for key in IDS:
        evidence = observations[key]
        check(type(evidence) in (list, tuple) and len(evidence) == 5)
        commit, subscribed, installed, accepted, error = evidence
        revision(commit)
        check(commit in sources)
        content = public_index(sources[commit])[key]
        rows.append(dict(id=key, version=commit, sha256=content, subscribed=subscribed,
                         installed=installed, accepted=accepted, error=error))
    return validate(dict(schema=1, device=alias, updated_at=now, components=rows),
                    alias, sources, now)


def change(alias, candidate, sources, now, *, expected, current):
    """Return proposed bytes or None. Require a file-level precondition again on the real write."""
    check(expected == current)
    validate(candidate, alias, sources, now)
    data = dict(candidate, components=[dict(r) for r in candidate["components"]])
    if current is not None:
        previous = validate(parse(current), alias, sources, now)
        for old, new in zip(previous["components"], data["components"]):
            if old["sha256"] == new["sha256"]:
                new["version"] = old["version"]
        if previous["components"] == data["components"]:
            return None
        check(timestamp(data["updated_at"]) > timestamp(previous["updated_at"]))
    return (json.dumps(data, ensure_ascii=False, indent=2) + "\n").encode()


def assess(alias, raw, sources, target, now, *, online=True):
    """Keep missing evidence distinct from a verified empty action list."""
    revision(target)
    check(alias in ALIASES and target in sources and type(online) is bool)
    latest = public_index(sources[target])
    timestamp(now)
    if not online:
        return {"status": "offline", "items": {}}
    if raw is None:
        return {"status": "missing", "items": {}}
    record = validate(parse(raw), alias, sources, now)
    if timestamp(now) - timestamp(record["updated_at"]) >= timedelta(days=30):
        return {"status": "stale", "items": {}}
    items = {}
    for row in record["components"]:
        if not row["subscribed"]:
            continue
        key = row["id"]
        if row["error"] != "none":
            status = row["error"]
        elif not row["installed"]:
            status = "not_installed"
        elif not row["accepted"]:
            status = "verify"
        elif row["sha256"] != latest[key]:
            status = "review"
        else:
            status = "same"
        items[key] = status
    return {"status": "checked", "items": items}


def demo():
    old, new = "1" * 40, "2" * 40
    now = "2030-01-01T00:00:00Z"
    first = "## 周期任务\n每周检查书架。\n\n## 同级会话协作\n核对书目。\n\n## 附录\n"
    sources = {old: first, new: first.replace("核对书目", "核对版次")}
    result = {}
    for alias in ALIASES:
        evidence = {key: [old, True, True, True, "none"] for key in IDS}
        if alias == "personal":
            evidence[IDS[1]][1] = False
        record = build(alias, evidence, sources, now)
        raw = change(alias, record, sources, now, expected=None, current=None)
        check(change(alias, record, sources, now, expected=raw, current=raw) is None)
        result[alias] = assess(alias, raw, sources, new, now)
    return result


if __name__ == "__main__":
    if sys.argv[1:] != ["--demo"]:
        sys.exit("Only --demo is supported.")
    print(json.dumps(demo(), sort_keys=True))
