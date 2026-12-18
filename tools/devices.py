"""Offline device subscription previews. No discovery, installation or writes."""
import graphlib
import hashlib
import json
from pathlib import Path
import re
import sys

sys.dont_write_bytecode = True
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))
import health
import versions

KINDS = {"work": "工作", "personal": "个人", "home": "家庭", "colleague": "同事"}
SCOPES = {"common": "通用", "optional": "可选", "reference": "参考",
          "specific": "专用", "private": "私有"}
POLICY = {"preview": "仅预览", "manual": "单独评估", "read": "只读参考", "never": "禁止分发"}
DECISIONS = {"skip": "未订阅", "hold": "暂停", "private": "仅留本机",
             "reference": "仅作参考", "permission": "复核能力变化", "blocked": "先核依赖",
             "manual": "专项评估", "same": "无需替换", "upgrade": "比较更新并等待确认",
             "custom": "保留定制", "conflict": "停止覆盖，逐项合并",
             "unknown": "补齐依据", "missing": "核对位置，另审新增"}
CATALOG = {}


def component(key, name, scope, policy, capability="", requires=(), source=None):
    CATALOG[key] = dict(name=name, scope=scope, policy=policy,
                        publication="local" if scope == "private" else "public",
                        source=source or versions.FILES.get(key),
                        capabilities=capability.split(), requires=list(requires))


component("rules", "通用分工规则", "common", "preview", "global-rules")
for client in ("codex", "antigravity", "dsh"):
    for skill in ("project-management", "harness-dispatch"):
        component(f"{client}.{skill}", f"{client} · {skill}", "optional", "preview",
                  f"{client}-skills")
component("atlas.board.py", "Atlas 任务解析", "optional", "preview", "read-tasks")
component("atlas.monitor.py", "Atlas 后台", "specific", "manual",
          "read-history local-monitor", ("atlas.board.py",))
component("versions", "版本检查", "common", "manual", "read-files", source="tools/versions.py")
component("health", "离线健康页", "optional", "manual", "read-report",
          ("versions",), "tools/health.py")
component("workflow", "项目交接示例", "reference", "read", source="templates/HANDOFF.md")
component("tools", "共享工具", "optional", "manual", "read-files", source="adapters/windows/tools")
component("desktop", "桌面交互", "specific", "manual", "desktop-control",
          ("tools",), "adapters/windows/tools/ok-use")
component("peer", "跨助手通信", "specific", "manual", "external-call",
          source="adapters/windows/peer")
component("mobile", "手机看板", "specific", "manual", "private-network pairing",
          ("atlas.monitor.py",), "adapters/windows/atlas/mobile")
component("private", "私有资料与凭据", "private", "never")


def require(ok):
    if not ok:
        raise ValueError


def order():
    require(versions.FILES.keys() <= CATALOG.keys())
    graph = {}
    for key, spec in CATALOG.items():
        deps = spec["requires"]
        require(set(deps) <= CATALOG.keys() and len(set(deps)) == len(deps))
        require(spec["scope"] in SCOPES and spec["policy"] in POLICY)
        require((spec["publication"], spec["policy"]) in {
            "common": {("public", "preview"), ("public", "manual")},
            "optional": {("public", "preview"), ("public", "manual")},
            "specific": {("public", "manual")}, "reference": {("public", "read")},
            "private": {("local", "never")}}[spec["scope"]])
        graph[key] = deps
    return list(graphlib.TopologicalSorter(graph).static_order())


def unique_ids(values, allowed):
    require(isinstance(values, list) and all(isinstance(v, str) and v in allowed for v in values))
    require(len(set(values)) == len(values))
    return set(values)


def profile(data):
    require(isinstance(data, dict) and set(data) == {"schema", "kind", "subscribe", "hold", "reviewed"})
    require(type(data["schema"]) is int and data["schema"] == 1 and data["kind"] in KINDS)
    selected = unique_ids(data["subscribe"], CATALOG)
    unique_ids(data["hold"], selected)
    reviewed = data["reviewed"]
    require(isinstance(reviewed, dict) and reviewed.keys() <= selected)
    caps = {cap for item in CATALOG.values() for cap in item["capabilities"]}
    for values in reviewed.values():
        unique_ids(values, caps)
    return data


def load(path, expected=None):
    raw = health._read(path)
    if expected is not None:
        require(hashlib.sha256(raw).hexdigest() == expected)
    return json.loads(raw.decode("utf-8-sig"), object_pairs_hook=health._unique,
                      parse_constant=lambda _: require(False))


def report(data, target):
    require(isinstance(data, dict) and set(data) == {"target", "items"})
    require(health._sha(data["target"]) == health._sha(target))
    rows = health._items(data["items"], {})
    for item in data["items"]:
        require(item.keys() <= {"id", "base", "status", "reason", "next"})
        require(all(isinstance(item.get(k, ""), str) for k in ("reason", "next")))
        if item["base"] == target:
            require(item["status"] not in ("upgrade", "conflict"))
    return {r["id"]: r for r in rows}


def exercise(kind):
    # Synthetic bytes on both sides. The existing comparator supplies the verdicts.
    rows = []
    for key in versions.FILES:
        old = b"revision one\n"
        target = b"revision two\n" if key in ("rules", "atlas.board.py") else old
        local = target
        if key == "rules":
            local = versions.rules.merge(None, old if kind == "work" else target)
        elif key == "atlas.board.py":
            local = b"device edit\n" if kind == "personal" else old
        elif key == "atlas.monitor.py":
            local = b"local tuning\n"
        elif key == "codex.project-management" and kind == "home":
            local = None
        elif key == "codex.harness-dispatch" and kind == "personal":
            old, local = None, b"unverified\n"
        status, _ = versions.compare(key, local, False, old, target)
        rows.append(dict(id=key, status=status, base="1" * 40 if old else None))
    return report(dict(target="2" * 40, items=rows), "2" * 40)


def plan(device, evidence, only=None):
    profile(device)
    selected = set(device["subscribe"])
    scope = set(CATALOG) if only is None else unique_ids(only, CATALOG)
    active = selected & scope
    results = {}
    for key in order():
        if key not in scope or (only is None and key not in selected):
            continue
        spec = CATALOG[key]
        observed = evidence.get(key) if key in active and spec["publication"] == "public" else None
        status = observed["status"] if observed else "unknown"
        reasons = []
        prior = device["reviewed"].get(key)
        changed = prior is None or set(prior) != set(spec["capabilities"])
        for dep in spec["requires"]:
            if dep not in active:
                reasons.append("outside:" + dep)
            elif results[dep]["decision"] != "same":
                reasons.append("pending:" + dep)
        if key not in selected:
            decision = "skip"
            reasons = []
        elif spec["publication"] == "local":
            decision = "private"
        elif key in device["hold"]:
            decision = "hold"
        elif spec["policy"] == "read":
            decision = "reference"
        elif reasons:
            decision = "blocked"
        elif status in ("custom", "conflict"):
            decision = status
        elif changed:
            decision = "permission"
        elif spec["policy"] == "manual":
            decision = "manual"
        else:
            decision = status
        if key in active and spec["policy"] in ("manual", "preview") and changed:
            reasons.append("permissions")
        results[key] = dict(id=key, status=status, decision=decision,
                            base=observed["base"] if observed else None, reasons=reasons,
                            required=spec["capabilities"])
    return dict(kind=device["kind"], items=list(results.values()))


def display(result):
    if "catalog" in result:
        for key, spec in result["catalog"].items():
            print(key, spec["name"], SCOPES[spec["scope"]], POLICY[spec["policy"]],
                  "仅本机" if spec["publication"] == "local" else "公开源码",
                  "依赖", ",".join(spec["requires"]) or "—",
                  "能力", ",".join(spec["capabilities"]) or "—", spec["source"] or "")
        return
    print("虚构演练" if result["demo"] else "离线报告", "· 仅预览，未执行部署 · 目标", result["target"])
    for device in result["devices"]:
        print("\n【" + KINDS[device["kind"]] + "】")
        for row in device["items"]:
            notes = []
            for reason in row["reasons"]:
                kind, _, key = reason.partition(":")
                notes.append({"permissions": "核对能力 " + ",".join(row["required"]),
                              "outside": "未选依赖 " + key, "pending": "依赖待核 " + key}[kind])
            print(row["id"], row["base"][:8] if row["base"] else "—",
                  versions.ADVICE[row["status"]][0], "·", DECISIONS[row["decision"]],
                  " · ".join(notes))


def main():
    parser = versions.Parser(description=__doc__, allow_abbrev=False)
    modes = parser.add_mutually_exclusive_group(required=True)
    modes.add_argument("--catalog", action="count", default=0)
    modes.add_argument("--demo", action="count", default=0)
    modes.add_argument("--report", action="append", type=Path)
    parser.add_argument("--profile", action="append", type=Path)
    parser.add_argument("--target", action="append")
    parser.add_argument("--expect", action="append")
    parser.add_argument("--only", action="append")
    parser.add_argument("--json", action="count", default=0)
    args = parser.parse_args()
    try:
        require(max(args.catalog, args.demo, args.json, *(len(s or []) for s in
                    (args.report, args.profile, args.target, args.expect))) <= 1)
        order()
        if args.catalog:
            require(not (args.profile or args.target or args.expect or args.only))
            result = dict(preview_only=True, catalog=CATALOG)
        else:
            if args.demo:
                require(not (args.target or args.expect))
                target = "2" * 40
            else:
                require(args.profile and args.target and args.expect)
                target = health._sha(args.target[0])
                require(re.fullmatch("[a-f0-9]{64}", args.expect[0]))
                evidence = report(load(args.report[0], args.expect[0]), target)
            profiles = args.profile or [ROOT / "examples" / "devices" / (k + ".json") for k in KINDS]
            devices = []
            for path in profiles:
                device = profile(load(path))
                if not args.profile:
                    require(path.stem == device["kind"])
                rows = exercise(device["kind"]) if args.demo else evidence
                devices.append(plan(device, rows, args.only))
            result = dict(preview_only=True, demo=bool(args.demo), target=target, devices=devices)
        if args.json:
            print(json.dumps(result, ensure_ascii=False))
        else:
            display(result)
    except (OSError, ValueError, TypeError, RuntimeError, OverflowError):
        print("未生成预览。请核对档案、目录、报告、目标和摘要。", file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
