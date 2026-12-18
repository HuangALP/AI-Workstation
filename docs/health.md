# 工作站健康与版本管理

## 通用离线页

需要 Python 3.10+ 和启用 JavaScript 的现代浏览器。在已审副本根目录运行。先在仓库外准备本机私有空目录，把 OUT 换成该目录的绝对路径。

```text
python -I -B -X utf8 tools/health.py --demo --output OUT/index.html
```

打开生成的 index.html，按所属端和结论筛选，点行展开建议。示例数据完全虚构。要看自己的结果，把[只读版本检查](versions.md)的 --json 输出用 UTF-8 保存到仓库外的 REPORT.json。仅导入已核实来源的报告。生成器检查结构，无法验证报告的真实性。

```text
python -I -B -X utf8 tools/health.py --report REPORT.json --output OUT/index.html --replace
```

导入仅保留组件编号、公开提交和版本结论。忽略自由文本、路径、报告自称的运行结果、验收指纹和时间。无旧版却声称可升级、定制或冲突的输入会被拒绝。没有采样时间时，页面提示无法判断时效。重新检查需要重跑版本检查、重新生成，再重载页面。

## Windows 专用适配

可选用 adapters/windows/health_snapshot.py 在本机直接调用版本检查。使用可信的本地 Git、已审完整普通 main 副本和已确认有效的文件位置。沿用版本检查的限制，核对已跟踪文件，不检查所有未跟踪文件。私有配置、输出和备份放在仓库外。下列 JSON 仅示意字段，路径和提交均须替换。配置保存为 UTF-8 无 BOM。

```json
{
  "repo": "C:/Example/reviewed",
  "target": "2222222222222222222222222222222222222222",
  "files": {"atlas.board.py": "C:/Example/app/board.py"},
  "bases": {"atlas.board.py": "1111111111111111111111111111111111111111"},
  "verified": {}
}
```

- target 固定已复核的 main 提交，页面不联网追踪最新版本。files 使用版本检查支持的组件编号和本机绝对路径。只用普通本地文件，拒绝共享、链接、重解析点和目录回跳。
- bases 逐项记录可信的历史公开对照提交。verified 可逐项填写独立验收留存的本机文件 SHA256 小写值。两者独立，无依据时留空对象。全局规则只比较托管区块，指纹比对覆盖整份文件。不要用刚读到的当前文件给自己背书。
- 人工核对配置和程序来源后，用 PowerShell 的 `(Get-FileHash -LiteralPath CONFIG.json -Algorithm SHA256).Hash.ToLowerInvariant()` 得到摘要。将其固定在本机检查命令中。不要每次自动重算并批准。

```text
python -I -B -X utf8 adapters/windows/health_snapshot.py --config CONFIG.json --expect SHA256 --output OUT/index.html --replace
```

仅在已授权且信任本机默认安装的 Atlas 程序和依赖时追加 `--atlas-health`。它尊重暂停标记，未暂停时最多等待 6 秒执行已有 start.py --health。只保留回环响应、无法连接、暂停或未确认。无此参数不探测。检查失败或超时不会启动、修复或重启服务。程序来源变化时先重新审查。

## 阅读、更新和撤回

采样时间从本机检查开始计算。超过 15 分钟、时钟异常或采样未知时先重检。生成时间只说明文件写出时间。页面离线运行，重载只重读已有文件。运行结果只说明采样时本机 Atlas 的响应情况。版本相同、指纹相符都不能证明正在加载该文件。定制和冲突先核对差异，按[原升级流程](../UPGRADE.md)预览、确认、备份、验证和回退。运行组件单独评估。

默认不覆盖。--replace 仅允许更新带完整校验标记的生成页。校验用于检测意外改动，无法防御恶意替换。请用受信任的私有目录，避免并发写入。退出 0 表示生成成功，2 表示检查输入或写入条件，运行状态未知也可能成功生成。需保留上一版时先单独备份。撤回时移除个人入口，恢复已备份的旧页或移除本次新增文件。检查不会升级工作站、添加服务或设置调度。

[Windows 个人接入示例](health-personal.md)说明资料管家如何打开固定文件。通用页不依赖该入口。配置、真实快照和本机命令均不随代码发布。
