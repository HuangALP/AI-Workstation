# ClashGuard for Windows

适用于 Windows 当前用户、Clash Verge Rev 2.6 风格的专属订阅脚本、Mihomo 命名管道、Rule 模式和名为 Proxy 的手选组。使用 Node.js 22 或更新版本，无 npm 依赖。默认仅管理安装时选中的远程订阅。节点名需包含“流量倍率:1”这类数字标签。其他格式请先适配。无需开放控制端口。

## 静默启动与旧版升级

新安装直接按下文运行 Install.ps1。安装器使用 Windows 自带的 .NET Framework 4.x C# 编译器在本地将 SilentLaunch.cs 编译成无控制台程序，定时任务直接调用它。Node 以 CreateNoWindow 运行，任务返回 Node 退出码。仓库不分发 exe。

已安装旧版时先核对任务名称和工作目录，在此目录用当前用户 PowerShell 执行下列命令，无需重新安装或绑定订阅。

~~~powershell
.\Upgrade-Silent.ps1
Get-ScheduledTaskInfo -TaskName ClashGuard-Windows-5min
Get-Content "$env:LOCALAPPDATA\ClashGuard\ClashGuard.log" -Tail 6
~~~

默认升级 ClashGuard-Windows-5min。若名称不同，确认任务确属该安装后加 -TaskName 指定。任务应处于 Ready 状态。升级会保存 before-silent-task.xml，保留触发器和设置，替换启动动作并立即试跑。等任务结束后检查退出码 0、最新日志和下次运行时间。重复执行会跳过已静默的任务。若需要恢复原 PowerShell 动作，运行 .\Upgrade-Silent.ps1 -Rollback，使用与升级相同的任务名。回退仅适用于从旧版升级的机器。

## 迁移

1. 在目标电脑安装并启动 Clash Verge Rev，使用自己的主订阅，确认规则模式、TUN 和登录启动适合当前网络。独立验证 Codex 和 Antigravity。避免系统代理、TUN、其他 VPN 多重接管。不要把订阅、控制密钥、缓存、日志或账号凭据放入 Git。
2. 在当前用户 PowerShell 中进入此目录，执行下列预检。确认目标订阅后再安装。如 Node 不在 PATH，给两条命令加上 -NodePath 和可信 node.exe 的绝对路径。

~~~powershell
.\Install.ps1
.\Install.ps1 -Apply
~~~

3. 在任务计划程序检查 ClashGuard-Windows-5min 的结果和下一次运行时间。查看本地日志，检查 rules OK、当前节点和 keep 或 switch。若看到 warning 或 skip，请先核实绑定、组名及版本。必要时在 Verge 重载当前订阅。任务成功退出本身不保证分流正确。

~~~powershell
Get-Content "$env:LOCALAPPDATA\ClashGuard\ClashGuard.log" -Tail 12
Get-ScheduledTaskInfo -TaskName ClashGuard-Windows-5min
& "$env:LOCALAPPDATA\ClashGuard\node.exe" "$env:LOCALAPPDATA\ClashGuard\ClashGuard.cjs" --verify
~~~

## 行为与边界

- 登录一分钟后及每五分钟检查。错过补跑，失败每分钟重试两次。使用本地独立 Node 副本，升级 Node 后需自行更新副本。
- 优先局域网直连和 AI 域名代理，保持其他订阅规则。通过本机管道读取实时状态。专属增强脚本丢失或恢复空模板时尝试修复。只有运行规则与磁盘简单规则一致才尝试热加载。保留自定义修改。切换订阅、重建订阅、更换组名或管道协议变化需复核。
- 探测 Google 204 与 ChatGPT robots.txt 的网络延迟，无法证明账号授权、模型或实际业务正常。单次超出 180 ms 或探测失败则复测，总计三次取中位数。持续两轮异常才考虑更换。两个目标连续三次均失败时当轮寻找替代。优先可达目标更多的节点。仅因速度更换需改善至少 25%，冷却一小时。120 ms 和 1.2 倍是偏好，优选范围内倍率优先。全部不可用时下轮再试。共享 Proxy 组会影响组内其他应用。
- 本机安装目录为 %LOCALAPPDATA%\ClashGuard。卸载时运行 .\Uninstall.ps1 后在 Verge 重载订阅。仅在增强文件仍与安装副本一致时恢复原件。保留本地目录作为备份，重新安装前请检查后移至别处。安装中断时先检查任务、binding.json 和 original.bak，勿直接覆盖。

目标机助手可使用 [迁移提示词](PROMPT.md)。

