# 选择更新与验收回执

用两台虚构电脑演练一次合并提醒。工具离线运行，仅读取明确提供的事件，不发送消息，不连接设备，不改安装或日程。

~~~text
python -I -B -X utf8 tools/coordination.py --demo
python -I -B -X utf8 -m unittest discover -s tests -p test_coordination.py
~~~

第一条的 `published` 是公开版本。两台设备发现同一个规则更新，`devices` 中均为 `discovered`，`pending` 中只有一条，列出两个设备别名。若只确认其中一台收到提醒，另一台仍待提醒。提醒、实际应用、验收是三件不同的事。

如需按已验收的公开章节判断适用差异，另见[最小设备状态](device-status.md)。

## 一次完整的离线演练

在仓库根用 Python 3.10+ 运行下例。它只在内存中模拟一台已验收、一台尚未接收的情况。

~~~python
from tools import coordination as c

events = c.demo()
_, key, _, commit, content = events[1]
for device in ("d1", "d2"):
    events.append(["notified", device, key, commit, content, "discovered"])
report = {"target": commit, "items": [{"id": key, "base": None, "status": "same"}]}
events.extend([
    ["scan", "d1", report, [key]],
    ["applied", "d1", key, commit, content, content],
    ["accepted", "d1", key, commit, content, "checks-passed"],
])
result = c.replay(events)
assert result["devices"] == {"d1": {"rules": "accepted"}, "d2": {"rules": "discovered"}}
assert not result["pending"]
~~~

## 如何整理输入

仅处理经过负责人核实的本地记录。在仓库外逐条追加到 UTF-8 JSON 数组，用独立保存的整份文件 SHA-256 核对这次读取的快照。文件上限 1 MiB。下面的 FILE 和 HASH 分别换成记录文件和对应的 64 位小写摘要。

~~~text
python -I -B -X utf8 tools/coordination.py --journal FILE --expect HASH
~~~

事件按发生顺序排列。只用 d1、d2 这类短别名，勿写真实设备名、绝对路径、私有正文或凭据。每个别名固定对应一个设备，别名不充当身份验证。一个清单只对应一个经审核的公开来源，不能混入其他同名仓库。变更记录与校验依据分开保管。

| 事件数组 | 何时记录 |
| --- | --- |
| `["publish", 组件, 序号, 提交, 内容摘要]` | 核实公开来源及组件文件后登记。每个组件独立递增的正整数，完整提交为 40 位小写十六进制，内容摘要为已审目标字节的 SHA-256。允许相同事件重放。拒绝序号倒退、同号不同内容或重新编号的同一提交。 |
| `["profile", 别名, 档案]` | 用[设备档案](devices.md)限定订阅、暂停和已审能力。别名绑定档案类别。更改档案后先重扫。未变组件保留验收依据与提醒历史。 |
| `["scan", 别名, 报告, 组件列表]` | 提交[版本检查](versions.md)的同一固定目标报告。只选所需组件，列表与报告条目须一一对应。每次扫描限定该设备本次处理范围，其他组件留待重扫。 |
| `["offline", 别名]`、`["online", 别名]` | 离线时不推进该设备。重连后先重扫，不能沿用旧计划。 |
| `[操作, 别名, 组件, 提交, 内容摘要, 依据]` | 逐台登记下表的实际结果，提交和摘要必须与该组件当前发布及扫描相符。 |

| 操作 | 依据及边界 |
| --- | --- |
| `notified` | 确认提醒已送达后，记对应的 `reason`，例如 `discovered`。只看预览不算送达。 |
| `applied` | 另经用户确认完成应用或确认已有同版，重新比对为 `same` 后，填实际核实的目标内容摘要。 |
| `accepted` | 独立检验通过后填 `checks-passed`。已验收的同内容换提交，重扫仍一致则静默。 |
| `failed` | 失败时填 `checks-failed`。确认重试前必须重新比对，实际重试后再次失败会重新提示。 |
| `rollback` | 先按[规则回退指南](rules.md)核对备份、防止覆盖后改内容，获准后实际恢复并回读。最后一项填本设备、同组件曾验收的另一内容的提交。仅记录恢复结果，不降低公开序号。 |

## 判断结果与限制

- `verify` 表示内容一致但缺验收依据。`applied` 仍待实测。`conflict`、`drift`、`permission`、`blocked` 等情况先查明双改、漂移、能力或依赖问题。`manual` 需专项评估。订阅不授权写入。
- 对同组件、同内容和同原因合并待报设备。回执独立，连续相同提醒去重。恢复正常后再次漂移可重新提醒。失败和回退后旧回读失效。只处理现有版本工具支持的组件。若只采用部分规则，必须按已审范围独立比较，不得把整份规则直接记成已验收。
- 记录提供方负责核对来源、版本历史、报告和实际操作凭据。本工具不签发凭据、不验证实际运行环境。重启后重放同一份完整记录可恢复判断，未写入的回执无法恢复。缺失记录、整份日志连同摘要被替换或回退、跨进程并发编辑，均需要外部核验。无效输入整批拒绝，保留最后可信记录。
- 此演练不修改现有监测和通知。接入前应另审授权、存储、单一写入方和失败恢复。任何设备不得替其他设备确认更新。
