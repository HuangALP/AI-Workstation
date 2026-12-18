# 设备订阅与更新预览

订阅是一份可编辑的本地选择清单。运行一次，得到一次建议。没有常驻进程、远端连接、自动发现、安装或写回。以下演练不需要 Git 仓库、账号或任何实装资料。用 Python 3.10+ 从仓库根目录运行。

## 用同一份更新看四台电脑

~~~text
python -I -B -X utf8 tools/devices.py --demo --only atlas.board.py
python -I -B -X utf8 tools/devices.py --demo
python -I -B -X utf8 tools/devices.py --catalog
~~~

第一条比较同一版 Atlas 任务解析文件。第二条查看规则、技能及其他组件。第三条列出适用范围、公开边界、策略、所需能力、依赖和源码入口。追加 `--json` 可供其他离线工具读取。

| 虚构档案 | 同一更新的结果 | 建议 |
| --- | --- | --- |
| [工作](../examples/devices/work.json) | 已选，本机仍是旧版 | 预览上游变动，核实配套文件和回退后再确认 |
| [个人](../examples/devices/personal.json) | 本地和上游都修改过 | 保留定制，以旧版为参照逐处核对 |
| [家庭](../examples/devices/home.json) | 未订阅 | 跳过，不自动加入 |
| [同事](../examples/devices/colleague.json) | 已选，缺少读取任务的能力确认 | 先由该设备使用者评估，不能沿用他人的授权 |

示例用虚构的新旧内容调用 versions.compare，规则样例通过 rules.merge 构造托管区块。重复的 1 和 2 仅作虚构提交编号。选择其他档案不会访问另一台电脑。

## 编辑选择

将示例另存到仓库外的本机私有目录。下例从家庭档案出发，只试规则和交接模板。将内容另存为 UTF-8 JSON，把 FILE 换成该副本的路径。

~~~json
{
  "schema": 1,
  "kind": "home",
  "subscribe": ["rules", "workflow"],
  "hold": ["rules"],
  "reviewed": {"rules": ["global-rules"]}
}
~~~

~~~text
python -I -B -X utf8 tools/devices.py --demo --profile FILE --json
~~~

- kind 取 work、personal、home 或 colleague。它标识示例场景，不代表实际用户身份。演练模式按该字段选择虚构内容。
- subscribe 只列明确需要的组件。hold 只暂停已选项目，取消订阅不会卸载。删掉一个订阅时也要清理该项 hold 和 reviewed。未指定 --only 时按档案列出已选项。可重复 --only 收窄预览，范围外的依赖也不加入。
- reviewed 记录上次独立核对过的组件能力。缺失或与当前声明不同需复核。不能把新清单直接复制到 reviewed 当作授权。工具不会分析任意程序是否实际扩大了访问权限。发布者需要审查能力声明，设备使用者仍需逐次确认变更。
- 例如家庭档案订阅 health，未选择 versions，预览会阻止继续。工作档案的 monitor 需要 board，若后者需要更新，先核对 board。依赖必须在本次范围内、明确订阅且判为同版。没有版本证据的关联项需人工核实，本工具不会自行放行。

## 范围与边界

| 适用范围 | 现有组件举例 | 公开与更新策略 |
| --- | --- | --- |
| 通用 | 托管规则、版本检查 | 可公开通用源码。规则按托管区块比较，检查工具另审 |
| 可选 | 各端技能、看板解析、离线健康页、共享工具 | 可公开代码。只比较受支持文件，其他仅列清单 |
| 参考 | 交接模板 | 公开示例，只供阅读 |
| 专用 | 监控、桌面交互、手机访问、跨助手通信 | 只公开通用程序，部署和能力需单独评估 |
| 私有 | 本机资料、凭据 | 仅保留分类占位，无来源路径，禁止分发 |

可用目录以 `--catalog` 输出为准，源码路径只作定位。目录中的依赖表示本轮预览的先后约束，不是完整的包依赖图。九个可比较编号沿用 [versions.py](../tools/versions.py)。看板只比较 board.py 与 monitor.py 两个文件，不能据此判定整套程序、前端或服务已更新。无版本依据的项目显示未知，需另审，不推断已安装。私有档案、真实报告、授权、设备名称、路径与备份均留在本机。目录里的 public 只表示源码可公开。

## 使用已有的离线报告

按[版本检查说明](versions.md)从已审的完整 main 副本生成 `versions.py --json` 报告，保留完整输出为 UTF-8 文件。仍然只用虚构资料时，可将该说明的临时演练中第一次 `subprocess.run(cmd, check=True)` 换成 `Path("REPORT.json").write_bytes(subprocess.check_output(cmd))`，在仓库外的临时副本运行。先审核报告来源与目标提交，再记录摘要。例如可用 PowerShell 执行 `(Get-FileHash -LiteralPath REPORT.json -Algorithm SHA256).Hash.ToLowerInvariant()`。将以下占位符替换为文件路径、已核实的完整小写提交号及报告摘要。

~~~text
python -I -B -X utf8 tools/devices.py --profile FILE --report REPORT.json --target TARGET --expect SHA256 --json
~~~

这里比较每项的旧版、文件状态和固定目标，给出选择建议，不打印文件内容。报告须与当前档案对应，摘要只能识别字节变化，不能认证设备身份、生成时间或发布者。过期或来源不明时重新核对。报告缺项标未知，非法状态、未知字段、重复键、目标漂移或摘要不符拒绝整次预览。退出 0 表示已生成预览，即使需要复核。退出 2 表示输入或参数不合要求。

- 关注 decision 及 reasons。outside 是依赖不在选择中，pending 是依赖尚未满足，permissions 是能力缺失或变化。status 单独记录版本证据。即使版本可升级，也可能暂停或需要专项评估。
- 缺失先确认安装位置。有定制或冲突时保留本地文件。经核实确实需要更新时，另按[已有升级流程](../UPGRADE.md)预览、备份、确认和验证。该入口只涵盖规则及两项技能。应用程序或服务需另行评估，本工具没有应用开关。

## 第三阶段选型与离线原型

沿用 Python 标准库、Git 和现有版本工具。将来若要跨设备分发，优先试验 [TUF 规范](https://theupdateframework.github.io/specification/latest/) 与 [python-tuf](https://theupdateframework.readthedocs.io/en/latest/api/tuf.ngclient.updater.html) 的签名验证。代价是信任根管理、密钥轮换、续签、时钟和可信状态存储。参考 [chezmoi 的多机模板](https://www.chezmoi.io/user-guide/manage-machine-to-machine-differences/) 分开通用内容和设备差异，暂不让整文件同步工具接管用户的全局配置。测试继续用 unittest 和临时目录，复杂故障注入时再评估 [pytest](https://docs.pytest.org/en/stable/how-to/monkeypatch.html)。本次未引入这些依赖。

[独立离线演练](offline-demo.md)在两台虚构设备上只试一个规则区块。一台允许变更，另一台保留定制。用测试密钥把提交、组件、递增序号和文件摘要绑定到发布清单。签名验证与本机批准分开，审批绑定原文及拟写指纹。签名无效、过期、重放、同号异物、未授权或预览后原文变化均停止。先校验备份并保存恢复计划，再试同卷替换。分别在替换前、替换后验收前中断，验证重启只还原确属本次改动且获准恢复的内容。保留后续编辑，备份异常则停止，防重放记录不倒退。连续恢复两次不得重复覆盖。独立演练使用可选的 cryptography，真实部署与完整 TUF 仍待评估。订阅工具本身始终只做预览。
