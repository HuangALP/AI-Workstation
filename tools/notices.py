"""Project an audited local event journal into one public update digest. No I/O to devices."""
import json
from pathlib import Path
import re
import sys

sys.dont_write_bytecode = True
sys.path.insert(0, str(Path(__file__).resolve().parent))
import coordination as c
from coordination import devices, hex_id, require


def notice_id(source, component, content):
    # A stable public source alias, never a device, path, account or commit number.
    require(isinstance(source, str) and re.fullmatch(r"s[1-9][0-9]{0,3}", source))
    require(component in c.versions.FILES)
    fields = ["public-update-v1", source, component, hex_id(content, 64)]
    return c.digest(json.dumps(fields, separators=(",", ":")).encode())


def receipts(rows):
    """Fold repeated evidence monotonically. An ambiguous result never permits another send."""
    require(type(rows) is list)
    by_key = {}
    for row in rows:
        require(type(row) is list and len(row) == 3)
        key, run, state = row
        hex_id(key, 64)
        hex_id(run, 64)
        require(state in ("generated", "unknown", "failed", "delivered"))
        previous = by_key.get(key)
        if previous:
            require(previous[0] == run)
            if previous[1] == "delivered":
                require(state != "failed")
                continue
            if previous[1] == "failed":
                require(state != "delivered")
                continue
            if previous[1] == "unknown" and state == "generated":
                continue
        by_key[key] = (run, state)
    return by_key


def preview(bundle):
    require(type(bundle) is dict and set(bundle) == {"source", "events", "receipts"})
    source = bundle["source"]
    require(isinstance(source, str) and re.fullmatch(r"s[1-9][0-9]{0,3}", source))
    report = c.replay(bundle["events"])
    # Legacy per-device delivery can hide one half of a shared update.
    require(not any(event[0] == "notified" and event[-1] == "discovered"
                    for event in bundle["events"]))
    seen = receipts(bundle["receipts"])
    result = dict(preview_only=True, digest=[], check_delivery=[], covered=[],
                  local_review=[], offline=report["offline"])
    for row in report["pending"]:
        if row["reason"] != "discovered":
            # Conflicts, local drift, failed checks and permissions belong to each device.
            result["local_review"].append(row)
            continue
        key = notice_id(source, row["component"], row["content"])
        item = dict(key=key, component=row["component"], devices=sorted(set(row["devices"])))
        if key not in seen:
            result["digest"].append(item)
        elif seen[key][1] == "delivered":
            result["covered"].append(item)
        else:
            result["check_delivery"].append(dict(item, evidence=seen[key][1]))
    # Even a delivered notice does not change local deployment or acceptance.
    result["device_states"] = report["devices"]
    return result


def example():
    bundle = dict(source="s1", events=c.demo(), receipts=[])
    first = preview(bundle)
    key = first["digest"][0]["key"]
    run = c.digest(b"fictional garden run")
    bundle["receipts"].append([key, run, "unknown"])
    pending = preview(bundle)
    bundle["receipts"].append([key, run, "delivered"])
    return {"first": first, "unknown": pending, "confirmed": preview(bundle)}


def main():
    parser = c.versions.Parser(description=__doc__, allow_abbrev=False)
    parser.add_argument("--demo", action="store_true")
    parser.add_argument("--bundle", type=Path, action="append")
    parser.add_argument("--expect", action="append")
    args = parser.parse_args()
    try:
        if args.demo:
            require(not args.bundle and not args.expect)
            result = example()
        else:
            require(len(args.bundle or []) == len(args.expect or []) == 1)
            result = preview(devices.load(args.bundle[0], hex_id(args.expect[0], 64)))
        print(json.dumps(result, ensure_ascii=False, sort_keys=True))
    except (KeyError, ValueError, TypeError, OSError, RuntimeError, OverflowError):
        print("未生成汇总，请核查事件、来源和送达证据。", file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
