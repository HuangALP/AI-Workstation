"""Portable, offline handoff checks. Python 3.10+, standard library only."""
import argparse
import json
import re
from graphlib import TopologicalSorter, CycleError
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DEMO = ROOT / "examples" / "books.json"


def require(condition, message):
    if not condition:
        raise ValueError(message)


def label(row, key):
    value = row.get(key)
    require(isinstance(value, str) and value.strip() and value.isprintable(),
            f"字段 {key} 需要单行文字")
    return value


def index(rows):
    result = {}
    for row in rows:
        require(isinstance(row, dict), "每项必须是对象")
        key = label(row, "id")
        label(row, "label")
        require(re.fullmatch(r"[a-zA-Z0-9_-]+", key), "编号只用字母、数字、下划线或短横线")
        require(key not in result, f"编号重复 {key}")
        result[key] = row
    return result


def links(ids, items):
    require(isinstance(ids, list) and ids, "至少给出一个依赖编号")
    require(all(isinstance(x, str) and x in items for x in ids), "存在未知条目")
    return ids


def audit(data, changed=()):
    require(isinstance(data, dict), "清单必须是对象")
    for name in ("sources", "items", "followups"):
        require(isinstance(data.get(name), list), f"缺少列表 {name}")
    sources, items = index(data["sources"]), index(data["items"])
    require(sources and items, "来源和条目不能为空")
    states = {"checked": "已核对", "missing": "缺材料", "stale": "待更新", "paused": "暂停"}
    report = ["## 来源范围"]
    for source in sources.values():
        status = label(source, "status")
        require(status in states, "未知来源状态")
        report.append(f"- {source['label']} · {states[status]}")
    graph = {}
    for key, item in items.items():
        require(("source" in item) != ("from" in item), f"{key} 只能选择原始条目或派生条目")
        if "source" in item:
            require(label(item, "source") in sources, f"{key} 来源不存在")
            graph[key] = []
        else:
            graph[key] = links(item["from"], items)
    flagged = set(changed)
    require(flagged <= items.keys(), "更正编号不存在")
    roots = {}
    report += ["", "## 原始依据与更正影响"]
    try:
        order = list(TopologicalSorter(graph).static_order())
    except CycleError as error:
        raise ValueError("依赖成环，请检查转述关系") from error
    for key in order:
        parents = graph[key]
        if any(x in flagged for x in parents):
            flagged.add(key)
        roots[key] = set().union(*(roots[x] for x in parents)) if parents else {key}
        suffix = " · 受更正影响" if key in flagged else ""
        report.append(f"- {items[key]['label']} [{key}] ← {', '.join(sorted(roots[key]))}{suffix}")
    report += ["", "## 待跟进"]
    for task in data["followups"]:
        require(isinstance(task, dict), "跟进项必须是对象")
        question = label(task, "question")
        needs = links(task.get("needs"), items)
        leaves = set().union(*(roots[x] for x in needs))
        gaps = sorted({items[x]["source"] for x in leaves
                       if sources[items[x]["source"]]["status"] != "checked"})
        notes = ["待核来源 " + ", ".join(gaps)] if gaps else []
        if flagged.intersection(needs):
            notes.append("更正后复查")
        report.append(f"- {question} · {' / '.join(notes) or '材料可查，待判断'}")
    return "\n".join(report)


def init(dest):
    dest = Path(dest)
    files = [("templates/PROJECT.md", "PROJECT.md"), ("templates/STATE.md", "STATE.md"),
             ("examples/books.json", "books.json"), ("examples/笔记.md", "笔记.md")]
    content = [(name, (ROOT / src).read_bytes()) for src, name in files]
    dest.mkdir(exist_ok=False)
    for name, raw in content:
        path = dest / name
        path.parent.mkdir(exist_ok=True)
        with path.open("xb") as f:
            f.write(raw)


def main():
    parser = argparse.ArgumentParser(description="在本机生成项目模板或核对证据关系")
    sub = parser.add_subparsers(dest="command", required=True)
    sub.add_parser("init", help="只向全新目录写入模板和示例").add_argument("dest")
    check = sub.add_parser("check", help="读取一个清单并打印报告")
    check.add_argument("file", type=Path, nargs="?", default=DEMO)
    check.add_argument("--changed", action="append", default=[], help="已更正的条目编号，可重复")
    args = parser.parse_args()
    try:
        if args.command == "init":
            init(args.dest)
            print("已创建项目。请先填写 PROJECT.md 和 STATE.md。")
        else:
            print(audit(json.loads(args.file.read_text("utf-8-sig")), args.changed))
    except FileExistsError:
        parser.error("目标已存在，请换一个新目录")
    except (OSError, ValueError) as error:
        parser.error(str(error))


if __name__ == "__main__":
    main()
