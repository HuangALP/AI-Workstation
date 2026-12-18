# 升级前，先分清哪些改动来自本机

[versions.py](../tools/versions.py) 离线比较指定组件的**目标版本、本机文件和已核实的旧版**。它只读，不扫描默认安装目录，不写基线，也不安装或回退。[升级入口](../UPGRADE.md) 仍只涵盖 Codex 全局通用规则和已有客户端的两项技能。这里用看板文件演示比较，未扩大升级范围。

## 离线试跑

准备 Python 3.10+ 和支持 `git init -b main` 的 Git。先审查 [versions.py](../tools/versions.py)、[version_git.py](../tools/version_git.py)、[rules.py](../tools/rules.py) 和[测试](../tests/test_versions.py)。从工具包根目录运行 `python -I -B -X utf8`，将下段粘入交互窗口，最后再按一次回车。示例只在临时目录创建虚构仓库和本机文件，退出代码块时自动清理。

```python
from pathlib import Path
import subprocess, sys, tempfile

tool = Path("tools/versions.py").resolve(strict=True)
with tempfile.TemporaryDirectory() as tmp:
    root = Path(tmp).resolve()
    repo, local = root / "source", root / "board.py"
    repo.mkdir()
    def git(*args):
        cmd = ["git", "-c", "user.name=Demo", "-c", "user.email=demo@example.invalid",
               "-c", "commit.gpgSign=false", "-c", "core.autocrlf=false", *args]
        return subprocess.check_output(cmd, cwd=repo, text=True).strip()
    git("init", "-q", "-b", "main", "--template=")
    src = repo / "adapters/windows/atlas/board.py"
    src.parent.mkdir(parents=True)
    def commit(version):
        src.write_bytes(f"VERSION = {version}\n".encode())
        git("add", "adapters/windows/atlas/board.py")
        git("commit", "-qm", f"v{version}")
        return git("rev-parse", "HEAD")
    old = commit(1)
    local.write_bytes(src.read_bytes())
    target = commit(2)
    cmd = [sys.executable, "-I", "-B", "-X", "utf8", str(tool),
           "--repo", str(repo), "--target", target, "--item", f"atlas.board.py={local}",
           "--base", f"atlas.board.py={old}", "--json"]
    subprocess.run(cmd, check=True)
    local.write_bytes(b"VERSION = 3\n")
    subprocess.run(cmd, check=True)
```

第一次应见 `upgrade`。本机仍是第一版，目标已到第二版。第二次应见 `conflict`。本机和目标各自改了同一文件，需人工核对。示例不运行 `board.py`。

## 比较自己的文件

仅在获准范围内使用已审查、独立、完整且含 `.git` 目录的本地仓库。用 40 位小写完整提交号指定目标，须与本机 `HEAD`、`main` 及存在时的 `origin/main` 一致。离线检查无法确认远端最新状态或仓库身份。核实来源和工具代码后再执行，不用它审查不可信仓库。

检查覆盖索引与全部已跟踪文件，要求原始字节匹配，自动换行转换也可能触发拒绝。**未跟踪和忽略文件不在核对范围内**。遇到漂移、链接重定向或不可信路径就停下，另取干净副本，保留原改动。

```sh
python -I -B -X utf8 tools/versions.py --repo REPO --target TARGET_SHA --item rules=LOCAL/AGENTS.md --item codex.project-management=LOCAL/project-management/SKILL.md --base rules=OLD_SHA
```

替换路径和提交号，带空格的参数整体加引号。逐次添加 `--item 组件=文件`。技能用 `codex`、`antigravity` 或 `dsh` 加点和技能名 `project-management` 或 `harness-dispatch`，文件位于同名技能目录下。另可单独比较 `atlas.board.py` 和 `atlas.monitor.py`。规则只比较托管区块，仍须人工核对生效位置、区块外原文和语义冲突。

| 状态 | 判断与下一步 |
| --- | --- |
| `same` | 本机与目标内容相同。跳过写入，实际加载和行为仍须另验。 |
| `upgrade` | 本机等于旧版，目标已变。预览差异。 |
| `custom` | 目标等于旧版，本机有改动。保留本机内容，查明用途。 |
| `conflict` | 两边都改过且结果不同。以旧版为参照逐处合并。 |
| `unknown` | 缺少可靠旧版且内容不同，或规则无有效区块、有覆盖文件等。先补证据。 |
| `missing` | 已核实目录内缺少文件，或已核实的技能根下缺少指定技能子目录。继续比较其他项，单列拟新增项。 |

只向工具提供已确认生效的根目录。技能根本身缺失、技能名错位、父目录有链接或重定向时，整批停止，不创建目录。默认输出中文，`--json` 提供逐项状态、原因和下一步。退出码 0 只表示比较完成，可能仍有冲突。退出码 2 表示输入或检查失败，先排除原因。

## 留下可复查的基线

旧版须在目标的第一父链上。按组件查上次本机验收记录，用 `--base 组件=旧提交号` 逐项指定。不同组件可以来自不同提交。没有证据就省略，不能凭日期、当前仓库版本或一次比较结果推定已安装。

多次使用时，可手工在仓库外的本机私有目录保存 UTF-8 JSON，例如 `{"rules":"旧版完整提交号"}`，将值换成实际核实的 40 位提交号。验收时对文件原始字节计算 SHA-256，把摘要与本机文件指纹、保留的定制、验证结果及备份位置分开记在独立的私有验收记录中。以后用 `--baseline FILE --expect SHA256` 代替所有 `--base`，从该记录取摘要。摘要不符先查原因，不用现场重算的值放行。

## 从预览到回退

1. 逐项列明来源、原文件和拟写内容的指纹、差异、备份和回退方案。保留更严格的限制。合并成一份清单，确认后才写。写前有变化就重新预览。
2. 规则按[规则指南](rules.md)预览，用该次 `PLAN` 执行 `--apply --expect PLAN_HASH`。技能另行备份、逐文件合并，不能用 `stage.py` 或规则工具代替。回读文件，复查定制与行为，验收后再手工更新对应基线。
3. 获准撤销时按逆序处理。先核对备份和写后指纹，有后续改动就停。规则另取回退预览指纹，技能逐件恢复，仅移除本次新增且未再变化的文件。回退后复核并同步私有记录。
