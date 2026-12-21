# AI Workstation · 给下一位助手的工作台

换一台电脑，或开一个没有聊天历史的新对话，助手还能接着上次的工作做吗？

这个小工具包用两份 Markdown 文件记录目标和进度，用一份可选的 JSON 清单追踪依据。你可以只用模板，也可以在本机检查同源转述、资料缺口和更正影响。无需模型账号或在线服务。

## 在不同电脑上选择组件

在仓库根目录运行 `python -I -B -X utf8 tools/devices.py --demo --only atlas.board.py`，用四份虚构档案比较同一更新。查看[组件目录与设备订阅](docs/devices.md)，了解依赖、能力变化和应保留的本机定制。工具只生成预览，不部署、不连接其他设备。

运行 `python -I -B -X utf8 tools/coordination.py --demo`，查看两台虚构设备如何合并同一条更新提醒。参见[选择更新与验收回执](docs/coordination.md)。需要由一处汇报时，按[跨设备合并提醒](docs/notices.md)区分生成、送达和设备验收。

## 用虚构设备演练签名与失败恢复

已有可选依赖 cryptography 时，运行 `python -I -B -X utf8 tools/offline_demo.py --demo`。[离线演练](docs/offline-demo.md)只用临时测试密钥和两台虚构设备，验证设备独立批准、拒绝重放、强制中断与恢复。用 `--case rollback` 检查两份旧快照，用 `--case persistence` 验证 SQLite 记录能否在控制进程退出后继续用于恢复。用 `--case witness` 检查设备和数据库同时回退、见证失联与复联。见证只在本轮本机模拟，没有实机更新入口。

## 升级通用规则和两项技能

想先知道本机哪些组件值得更新，可以按[只读版本检查](docs/versions.md)离线试跑。逐项比较已验旧版、本机内容和固定目标，列出可升级项、本地定制和双改冲突。没有可靠依据的差异保留为未知。

把这一句话发给目标电脑上的 Codex，每次都能从同一个入口读取[最新升级提示](UPGRADE.md)。

```text
请按 https://github.com/HuangALP/AI-Workstation/blob/main/UPGRADE.md 只升级本机通用分工规则和 harness-dispatch、project-management 两个技能，允许按本机分工交接，先预览差异，经我确认后再应用并验证。
```

只更新规则、不动技能时用[仅规则指南](docs/rules.md)。需要安装三助手、共享工具和看板时，另用 [Windows 完整部署提示](adapters/windows/PROMPT.md)。

已安装 Windows 工作站时，可用 [Atlas 单独升级提示词](adapters/windows/ATLAS-UPGRADE.md) 更新协作梗概、任务树、时间线与手机和平板入口。保留本机数据和原有设备配对。手机通讯录只使用[独立的最小共享名册](docs/team-shared.md)。

## 工作站健康与版本管理

用[通用离线页](docs/health.md)打开虚构示例或已有版本报告，按组件查看冲突、缺失和下一步。Windows 专用适配可在本机重新检查文件，并按需确认 Atlas 是否响应。资料管家的固定入口属于可选的个人接入，见 [Windows 入口说明](docs/health-personal.md)。这些操作不执行升级。

## 先用两本书试一下

没有 Python 也可以按[读书笔记示例](docs/guide.md)操作。把虚构笔记交给新助手，看它能否区分「读完了」和「周末准备读」，并指出支持结论的原句。

有 Python 3.10 或更高版本时，在仓库根目录执行以下命令。系统使用 python3 或 py 时，替换命令开头的 python 即可。

```sh
python -X utf8 tools/workstation.py check
python -X utf8 tools/workstation.py check --changed note
python -X utf8 tools/workstation.py init ../reading-demo
```

前两条只打印报告。第一条会列出缺少的夏季资料。第二条模拟原话更正，原始笔记、春季摘要、已读清单三个条目应标为受影响，另一条借阅记录保持原状。

最后一条在相邻位置新建 reading-demo，放入项目说明、进度模板、虚构笔记和清单。目标已存在时拒绝写入。按[接手指南](adapters/START.md)填好两份模板，再开一个空白对话复测。

## 按需要选入口

| 目标 | 从这里开始 |
| --- | --- |
| 让助手问对问题，明确停止条件 | [项目说明](templates/PROJECT.md) |
| 不用重读整段聊天 | [进度与依据](templates/STATE.md) |
| 决定在哪个对话里做、哪些结果交回主控 | [按需分工与交接示例](agents/roles.md) |
| 交给另一位助手，或记录本机实际能做什么 | [交接单](templates/HANDOFF.md) · [能力与经验](templates/CAPABILITIES.md) |
| 更新或撤回通用规则，检查新对话如何分工 | [安装与回退](docs/rules.md) · [分工演练](docs/routing-checks.md) |
| 记录一条更正会影响哪些结果 | [工作方法和清单格式](docs/workflow.md) |
| 换电脑或换运行框架 | [迁移演练](adapters/START.md) |
| 在 Windows 上配置三助手协作、共享工具和手机看板 | [可选适配器](adapters/windows/README.md) · [给 Codex 的部署提示词](adapters/windows/PROMPT.md) |

## 验证与边界

```sh
python -X utf8 -m unittest discover -s tests -v
```

原有工具只使用 Python 标准库。可选的签名演练及其专项测试另需 cryptography。测试包含同源引用、缺资料、依赖成环、错误编号和防覆盖。报告中的原始编号来自手工清单，不能证明结论正确。请在仓库外存放真实材料，分别处理个人备份和公开分享。

这里发布的是可复用的方法、模板和离线工具。它不包含某台电脑上的聊天、账户、业务材料、后台任务或整套桌面应用。换机器时重新确认材料范围和访问权限。
