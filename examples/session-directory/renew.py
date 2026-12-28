"""Local-only renewal policy for an existing scheduler. No discovery or I/O."""
from collections import Counter
from copy import deepcopy
from datetime import datetime, timezone
import time


def require(condition):
    if not condition:
        raise ValueError("Unverified local directory evidence")


def timestamp(value):
    require(type(value) is int and value > 0)
    return value


def names(directory, row):
    ident, alias, role = row["id"], row["alias"], row["role"]
    require(isinstance(ident, str) and directory.UUID.fullmatch(ident))
    require(isinstance(alias, str) and isinstance(role, str))
    return ident.lower(), directory.folded(alias)


def validate(directory, state, now):
    require(isinstance(state, dict) and set(state) == {"device", "checked", "bindings"})
    require(state["device"] == directory.LOCAL_DEVICE in ("工作端", "个人端", "家庭端"))
    require(timestamp(state["checked"]) <= timestamp(now))
    rows = state["bindings"]
    require(isinstance(rows, list) and 0 < len(rows) <= 300)
    for row in rows:
        require(isinstance(row, dict) and set(row) == {"id", "alias", "role", "verified", "blocked"})
        _, key = names(directory, row)
        require(key and row["role"].strip() and not any(c in row["alias"] for c in "【】"))
        title = "【" + row["alias"] + "】" + row["role"]
        require(len(title) <= 240 and not directory.UNSAFE.search(title))
        require(timestamp(row["verified"]) <= state["checked"] and type(row["blocked"]) is bool)
    return rows


def counts(directory, rows):
    ids, aliases = Counter(), Counter()
    for row in rows:
        ident, key = names(directory, row)
        ids[ident] += 1
        if key:
            aliases[key] += 1
    return ids, aliases


def check(directory, state, source, *, now):
    """Preview one independently acquired full local observation; never enroll."""
    approved = validate(directory, state, now)
    require(isinstance(source, dict) and set(source) == {"device", "observed", "complete", "rows"})
    require(source["complete"] is True and source["device"] == state["device"])
    stamp = timestamp(source["observed"])
    require(state["checked"] <= stamp <= now and now - stamp < 300)
    current = source["rows"]
    require(isinstance(current, list) and current)
    for row in current:
        require(isinstance(row, dict) and set(row) == {"id", "alias", "role", "status"})
        require(row["status"] in ("active", "review", "archived"))
        names(directory, row)
        if row["status"] == "active":
            require(directory.folded(row["alias"]) and row["role"].strip())

    old_ids, old_aliases = counts(directory, approved)
    ids, _ = counts(directory, current)
    _, aliases = counts(directory, [r for r in current if r["status"] != "archived"])
    index = {r["id"].lower(): r for r in current}
    result = deepcopy(state)
    result["checked"] = stamp
    for row in result["bindings"]:
        ident, key = names(directory, row)
        live = index.get(ident)
        if (row["blocked"] or now - row["verified"] >= directory.MAX_AGE
                or old_ids[ident] != 1 or old_aliases[key] != 1
                or ids[ident] != 1 or aliases[key] != 1
                or live["status"] != "active" or live["alias"] != row["alias"]
                or live["role"] != row["role"]):
            row["blocked"] = True
        else:
            row["verified"] = stamp
    return result


def daily(directory, read, commit, *, clock, monotonic=time.monotonic):
    """One turn. The local owner supplies a single-writer compare-and-swap."""
    state, source = deepcopy(read())
    started = monotonic()
    now = timestamp(clock())
    proposed = check(directory, state, source, now=now)
    # Revalidate immediately before commit. The writer must also guard both inputs.
    current, latest = read()
    require((current, latest) == (state, source))
    end = timestamp(clock())
    require(end >= now and abs((end - now) - (monotonic() - started)) <= 2)
    require(check(directory, current, latest, now=end) == proposed)
    if proposed != state:
        require(commit(state, source, proposed) is True)
    written, latest = read()
    require((written, latest) == (proposed, source))
    validate(directory, written, end)
    return proposed


def status(directory, state, *, now):
    """Return local desktop data only. Never merge with mobile/shared caches."""
    rows = validate(directory, state, now)
    ids, aliases = counts(directory, rows)
    visible, links, times = [], [], []
    for row in rows:
        ident, key = names(directory, row)
        allowed = (not row["blocked"] and now - row["verified"] < directory.MAX_AGE
                   and ids[ident] == aliases[key] == 1)
        alias, role = row["alias"], row["role"]
        visible.append(dict(device=state["device"], project=state["device"],
                            alias=alias, role=role, title="【" + alias + "】" + role,
                            topics=[], offline=not allowed))
        if allowed:
            links.append(dict(alias=alias, id=ident))
            times.append(row["verified"])
    verified = min(times) if times else min(r["verified"] for r in rows)
    stamp = datetime.fromtimestamp(verified, timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    status_code = "ok" if links else "review"
    return (dict(schema=1, verified_at=verified, checked_at=state["checked"],
                 status=status_code, rows=visible),
            dict(schema=1, verified_at=stamp, device=state["device"], status=status_code, rows=links))
