"""Read-only, explicit per-component comparison. No installer or network access."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import re
import sys

# -I excludes the script directory. Import only the reviewed sibling tools.
sys.dont_write_bytecode = True
sys.path.insert(0, str(Path(__file__).resolve().parent))
import rules
from version_git import Source


# Same source layout as adapters/windows/stage.py, no guessed user directories.
FILES = {"rules": "agents/common.md"}
for client in ("codex", "antigravity", "dsh"):
    for skill in ("harness-dispatch", "project-management"):
        FILES[f"{client}.{skill}"] = f"adapters/windows/skills/{skill}/SKILL.md"
for filename in ("board.py", "monitor.py"):
    FILES[f"atlas.{filename}"] = f"adapters/windows/atlas/{filename}"

ADVICE = {
    "same": ("同版", "受检内容与目标一致，未证明加载或验收", "跳过写入，按需核实实际加载"),
    "upgrade": ("可升级", "本机仍与旧版一致，目标有变化", "先审查上游差异和收益，值得更新才列入确认清单"),
    "custom": ("本地定制", "目标与旧版一致，本机有差异", "保留本机内容，查明差异用途"),
    "conflict": ("双改冲突", "本机和目标相对旧版都已改变，结果不同", "停止覆盖，对照旧版逐处合并并复核限制"),
    "unknown": ("未知", "内容不同，缺少可核实的旧版", "先补验收依据，保留原件"),
    "missing": ("缺失", "指定位置没有文件", "先核实路径和安装需求，新增需单列确认"),
}


class Parser(argparse.ArgumentParser):
    def error(self, message):
        # argparse normally echoes the argument, which may contain a private path.
        self.exit(2, "参数无效，使用 --help 查看用法。\n")


def parse():
    parser = Parser(description=__doc__, allow_abbrev=False)
    for name in ("repo", "target", "item", "base", "baseline", "expect"):
        parser.add_argument("--" + name, action="append", required=name in ("repo", "target", "item"))
    parser.add_argument("--json", action="store_true")
    args = parser.parse_args()
    for key in ("repo", "target", "baseline", "expect"):
        values = getattr(args, key) or []
        if len(values) > 1 or (values and not values[0]):
            parser.error("")
        setattr(args, key, values[0] if values else None)
    if bool(args.baseline) != bool(args.expect) or (args.baseline and args.base):
        parser.error("")
    return args


def unique(pairs):
    result = {}
    for key, value in pairs:
        if key not in FILES or key in result or not isinstance(value, str) or not value:
            raise ValueError
        result[key] = value
    return result


def pairs(entries):
    return unique(s.split("=", 1) for s in entries or [])


def local(path, repo, *, skill=False):
    # Reject traversal before normalization, and Windows device or stream paths.
    if ".." in path.parts or str(path).startswith(("//", "\\\\")) or any(
            ":" in p or p.endswith((" ", ".")) for p in path.parts if p != path.anchor):
        raise ValueError
    try:
        path = rules.local_path(path)
    except FileNotFoundError as exc:
        # Only the exact, validated skill directory may be absent. The caller
        # has supplied its skills root, which must exist and pass all checks.
        if not skill or Path(exc.filename) != path.absolute().parent:
            raise
        parent = rules.local_path(path.parent)
        if not parent.parent.is_dir():
            raise ValueError
        path = parent / path.name
    if path.is_relative_to(repo) or path.resolve().is_relative_to(repo):
        raise ValueError
    return path


def read(path):
    try:
        if path.stat().st_size > 4 * 1024 * 1024:
            raise ValueError
    except FileNotFoundError:
        return None
    return rules.read(path)


def inputs(args, repo):
    items, bases = pairs(args.item), pairs(args.base)
    if args.baseline:
        raw = read(local(Path(args.baseline), repo))
        if not raw or hashlib.sha256(raw).hexdigest() != args.expect:
            raise ValueError
        bases = json.loads(raw.decode("utf-8"), object_pairs_hook=unique)
        if not isinstance(bases, dict) or not bases:
            raise ValueError
    if not bases.keys() <= items.keys() or not all(
            re.fullmatch("[0-9a-f]{40}", sha) for sha in bases.values()):
        raise ValueError
    files = {}
    seen = set()
    for key, value in items.items():
        path = Path(value)
        source = Path(FILES[key])
        if path in seen or path.name != ("AGENTS.md" if key == "rules" else source.name):
            raise ValueError
        if source.name == "SKILL.md" and path.parent.name != source.parent.name:
            raise ValueError
        path = local(path, repo, skill=source.name == "SKILL.md")
        if path in seen:
            raise ValueError
        seen.add(path)
        override = False
        if key == "rules":
            overlay = local(path.with_name("AGENTS.override.md"), repo)
            try:
                overlay.stat()
                override = True
            except FileNotFoundError:
                pass
        files[key] = (path, None if override else read(path), override)
    return files, bases


def body(data):
    # Reuse the installer’s newline handling and validation for the source.
    block = rules.section(rules.merge(None, data).decode("utf-8"))
    return block[3]


def compare(key, data, override, old, target):
    if override:
        return "unknown", "存在覆盖文件，需先确认生效入口"
    if data is None:
        return "missing", None
    if key == "rules":
        target = body(target)
        old = body(old) if old is not None else None
        try:
            block = rules.section(data.decode("utf-8-sig"))
        except ValueError:
            return "unknown", "托管区块重复、损坏或摘要不符"
        if not block:
            return "unknown", "没有托管区块，需先核对散装规则"
        data = block[3].replace("\r\n", "\n")
    if data == target:
        return "same", None
    if old is None:
        return "unknown", None
    if data == old:
        return "upgrade", None
    return ("custom" if old == target else "conflict"), None


def inspect(args):
    repo = Path(args.repo).absolute()
    source = Source(repo, args.target)
    files, bases = inputs(args, repo)
    rows = []
    for key, (_, data, overlay) in files.items():
        base = bases.get(key)
        target = source.read(args.target, FILES[key])
        old = source.read(base, FILES[key]) if base else None
        status, detail = compare(key, data, overlay, old, target)
        _, reason, action = ADVICE[status]
        if status in ("upgrade", "conflict"):
            if key == "rules":
                action += "，用 rules.py 预览托管区块"
            elif key.startswith("atlas."):
                action += "，运行组件另行评估，不含在规则升级内"
            else:
                action += "，技能逐端备份合并"
        rows.append({"id": key, "base": base, "status": status,
                     "reason": detail or reason, "next": action})
    source.check()
    if inputs(args, repo) != (files, bases):
        raise ValueError
    return {"target": args.target, "items": rows}


def main():
    args = parse()
    try:
        report = inspect(args)
    except (OSError, ValueError, RecursionError, RuntimeError):
        print("比较已停止。请核对仓库、固定提交、旧版依据、文件路径及是否有并发修改。", file=sys.stderr)
        return 2
    if args.json:
        print(json.dumps(report, ensure_ascii=False))
    else:
        print("只读比较 · 目标", report["target"])
        for row in report["items"]:
            print(row["id"], ADVICE[row["status"]][0], "旧版", row["base"] or "未提供")
            print(" ", row["reason"], "。", row["next"], "。", sep="")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
