# 部署手册

以下命令在 Windows PowerShell 7、Python 3.12、Node 24 环境中使用。路径是可替换的布局示例。先在干净的工作目录核对来源，保持普通用户权限。只在确认有权使用各模型及远程访问时启用相应部分。

## 1　查现状和预览

从仓库根目录开始。用 `Get-Command codex,agy,dsh,node,pwsh,go -ErrorAction SilentlyContinue` 与各客户端关于页面确认版本。桌面应用可能自带未加入 PATH 的 CLI。检查 [Codex](https://developers.openai.com/codex/mcp/)、[Antigravity](https://antigravity.google/docs/cli/overview)、[DeepSeek Harness](https://github.com/deepseek-ai/DeepSeek-Harness) 的当前官方说明，缺少的组件从官方渠道安装。分别做一次登录和只返回 OK 的无文件请求。不要导出凭据。

```powershell
Set-Location adapters/windows
$runtime = "$HOME\.cache\codex-runtimes\codex-primary-runtime\dependencies"
$py = "$runtime\python\python.exe"
$node = "$runtime\node\bin\node.exe"
$kit = "$env:LOCALAPPDATA\AgentToolkit"
$app = "$env:LOCALAPPDATA\AgentAtlas\app"
$ts = "$env:LOCALAPPDATA\AgentAtlas\Tailscale"
& $py -I -B -X utf8 test_stage.py
& $py -I -B -X utf8 stage.py peer tools desktop atlas mobile skills
```

如果实际路径不同，先在本地副本调整启动器、技能和脚本里的路径。将要改的配置按原目录结构备份到本机仓库外的私有目录。出现 CONFLICT 或 LINK 时本次不会写入。分别预览各组，手动审查差异。确认目标后执行下行，已有相同文件会跳过。

```powershell
& $py -I -B -X utf8 stage.py peer tools desktop atlas mobile skills --apply
```

## 2　三个发起端

| 发起端 | 接入点 | 目标 |
| --- | --- | --- |
| Codex | 用户技能 ask-antigravity、ask-deepseek | agy 的 -p 模式、Ask-Peer.ps1 的 DeepSeek 分支 |
| Antigravity | peerconsult，Node 执行 `$HOME\.gemini\antigravity-cli\peerconsult\server.cjs` | ask_codex、ask_deepseek |
| DeepSeek Harness | peerconsult，Node 执行 `$HOME\.dsh\peer-cli\peer-server.cjs` | ask_codex、ask_antigravity |

两份 Node 适配器用标准输入输出提供 MCP。源代码只接受一个 question 字段，限制长度和并发，调用固定的 PowerShell 文件。Ask-Peer 在独立临时目录中发出文本请求。Codex 使用临时只读执行，DeepSeek 使用 headless 配置，Antigravity 使用文本提示。提示词本身不能强制限制权限，保留各客户端的工具和文件访问控制。先核对 `Ask-Peer.ps1` 及 `Ask-Codex.ps1` 所用参数和路径。DeepSeek 的 harness-login.yml 只启用已有账号相关插件，先确认当前版本支持这些 ID。无独立 headless 登录时请用户登录。

把以下说明放入两个发起端各自支持的用户技能或项目规则，按工具名替换目标。检查已有规则，避免重复添加。

> 只有用户明确要求时才向指定助手发送最少必要文本。使用 peerconsult 中对应的 ask 工具，参数为 question。禁止传递凭据或无关资料。收到转交时直接回答，禁止再委派。未收到有效内容就说明失败。发起端负责复核与最终答复。

## 3　共享工具和桌面辅助

用两个独立的新虚拟环境。先检查对应路径不存在或确认可复用。依赖文件是直接依赖版本清单，安装前核对可用性和软件来源。不要为解决冲突更改全局 Python。

```powershell
& $py -m venv "$kit\venv"
& $py -m venv "$kit\ok-use\venv"
$wb = "$kit\venv\Scripts\python.exe"
$ok = "$kit\ok-use\venv\Scripts\python.exe"
& $wb -m pip install -r "$kit\requirements.txt"
& $ok -m pip install -r "$kit\ok-use\requirements.txt"
& $wb -m pip check
& $ok -m pip check
```

| MCP 服务 | command 取实际绝对路径 | args 按顺序传入 |
| --- | --- | --- |
| workbench | $wb | `-I`、`$kit\shared_tools.py` |
| okuse | $ok | `-I`、`$kit\ok-use\ok_desktop.py` |
| peerconsult | $node | 上表中对应发起端的单个脚本绝对路径 |

配置时展开变量，保留路径中的空格。逐个合并，不覆盖其他服务器或账号。以下是这套适配器支持的布局，实际以生效的配置文件为准。

- **Codex**　在 `~/.codex/config.toml` 的 `[mcp_servers.workbench]` 和 `[mcp_servers.okuse]` 中分别填入 command 和 args。咨询用前面的技能。仅在版本支持时给 `[mcp_servers.okuse.tools.integration_status]` 配置单工具审批。
- **Antigravity**　在 `~/.gemini/config/mcp_config.json` 的 mcpServers 对象合入三个服务，配置 command、args、disabled=false。核对 CLI 的 `~/.gemini/antigravity-cli/settings.json`。若支持 permissions.allow，按需要追加 `mcp(peerconsult/ask_codex)`、`mcp(peerconsult/ask_deepseek)` 与 `mcp(okuse/integration_status)`。workbench 逐个采用相同格式。公共查询会联网，应单独决定。
- **DeepSeek Harness**　检查 `~/.dsh/profiles/{desktop,headless}/cordis.patch.yml`。逐个合入下方结构，确保每个 id 只出现一次。不要改写整个插件树，也不要执行不受信任的 YAML 表达式。自带 MCP 客户端或其他版本可用等效的受支持设置。

```yaml
- insert:
    - id: mcp-peerconsult
      name: "@deepseek-ai/dsh-mcp-client"
      config:
        serverName: peerconsult
        transport: stdio
        command: '<Node 绝对路径>'
        args: ['<peer-server.cjs 绝对路径>']
        toolCallTimeoutMs: 170000
```

另外两项 id 分别为 mcp-workbench 和 mcp-okuse，serverName 和参数见表。工具启动慢时可设置 startupTimeoutMs 为 30000。用客户端支持的精确工具权限减少重复确认。禁止放行整个 PowerShell、Node、Python 或全部桌面操作。保护未保存工作，重新启动相关客户端并开新会话，核对工具清单和一次实际调用。

## 4　验收六条路和共享工具

每条测试都在真正的发起端开新会话。Codex 分别请求两个 CLI 原样返回目标名加下划线及新生成的 18 位十六进制随机串，逐字符核对。其他两端可明确要求用相应工具发送 `{"question":"PEER_CONNECTION_TEST"}`。适配器内部产生挑战，仅在返回完全匹配后写本机 checks.log。比对新记录和工具返回，避免把旧记录当成本次成功。失败时保留错误类别，别把原始输出上传。

| 发起 → 接收 | CLI | 桌面会话 | 锁屏后台 | 是否弹窗、耗时、证据 |
| --- | --- | --- | --- | --- |
| Codex → Antigravity | 待测 | 待测 | 待测 | |
| Codex → DeepSeek | 待测 | 待测 | 待测 | |
| Antigravity → Codex | 待测 | 待测 | 待测 | |
| Antigravity → DeepSeek | 待测 | 待测 | 待测 | |
| DeepSeek → Codex | 待测 | 待测 | 待测 | |
| DeepSeek → Antigravity | 待测 | 待测 | 待测 | |

每个客户端分别验证以下项目。先做本地测试，再测试联网功能。

1. 在 `$kit\AI-Inbox` 放入虚构的 sample.txt 和 CSV，表头为 Team,Value，两行数据分别为 A,4 和 A,8。extract_document 应返回样本文字。analyze_table 按 Team 分组，Value 合计 12、平均 6。目录外路径应被拒绝。
2. lint_python 检查 `print(missing_symbol)` 应报未定义。public_docs 先按公开库名查询，再用返回的库 ID 询问公开 API。限流或不可用单列。
3. okuse 的 integration_status 应显示版本、工具数量和就绪状态。锁屏或管理员会话中 desktop_ready 应为 false。不要在锁屏测试中调用鼠标、键盘或截图。

## 5　本机看板

参照[自动登记和两项协作技能](BOARD.md)检查三端能否找到技能。先运行文末的合成测试，再按需预览并应用 configure-tracking.ps1。正常启动后核对三端项目来源及自动生成的索引。看板入口为实时首页地址加 `#board`。以下命令适用于首次启动或明确要恢复监控的电脑，已有手动暂停时请保留。

```powershell
& $py -I -B -X utf8 "$app\start.py" --start
& $py -I -B -X utf8 "$app\start.py" --health
& $py -I -B -X utf8 "$app\start.py" --report --hours 24
```

双击 Start Atlas.cmd 查看实时看板。验证三端的合成测试事件、项目筛选、简体中文和双语。页面一般每 10 秒查询一次，查看详情、暂停或切到后台可能推迟刷新。若某端为空，先核对本机历史目录和版本，再检查扫描警告。Attempt 表示有尝试，Returned 表示已有返回，Verified 需要匹配证据，Blocked 标记阻断。检查实际内容后再判断任务成败。私聊里可请求 atlas-status，默认只报告汇总。

## 6　手机和平板配对

已有安装先按 [Atlas 单独升级流程](ATLAS-UPGRADE.md) 保留节点名和配对。新增平板与 Shadowrocket 的操作也在该页。

以下适用于尚未安装此组件的新电脑。先确认 `$ts` 没有既有节点或配对文件，确认默认节点名 atlas-work 在私网内唯一。如需指定其他名称，可在构建时使用 `-ldflags "-X main.nodeName=$nodeName"`，先核实名字，不修改上游源码。使用满足 go.mod 的官方 Go 版本，保留 Go 校验和验证。已有节点需单独规划升级，不能覆盖正在运行的程序。

```powershell
Push-Location "$app\mobile"
try {
    go mod download
    if ($LASTEXITCODE) { throw 'download' }
    go mod verify
    if ($LASTEXITCODE) { throw 'verify' }
    # 已装 Edge 和 Codex Playwright 时加跑浏览器回归
    $env:ATLAS_BROWSER_TEST = '1'
    $env:CHECK_ATLAS = '1'
    go test -count=1 -v .
    if ($LASTEXITCODE) { throw 'test' }
    if (Test-Path -LiteralPath $ts) { throw 'Review existing node first' }
    New-Item -ItemType Directory -Path $ts | Out-Null
    go build -o "$ts\atlas-private.exe" .
    if ($LASTEXITCODE) { throw 'build' }
} finally {
    Remove-Item Env:ATLAS_BROWSER_TEST,Env:CHECK_ATLAS -ErrorAction SilentlyContinue
    Pop-Location
}
& $py -I -B -X utf8 "$app\start.py" --start
& $py -I -B -X utf8 "$app\mobile_access.py"
```

浏览器测试还要求 node 在 PATH。若缺环境，先补齐或取消相应测试变量，并把跳过项列入报告。首次启动生成授权链接可能需要几秒，稍后重开 Mobile Atlas.cmd 查看状态。

1. 安装 [iOS](https://tailscale.com/docs/install/ios) 或 [Android](https://tailscale.com/docs/install/android) 版 Tailscale。允许 VPN，确认已连接。用同一账号打开本机生成的临时授权链接，核对新节点名后确认。过期时重新查看本机状态，必要时只重启本组件。
2. 电脑端显示 Running 后，在手机 Safari 或 Chrome 打开输出的私网地址。地址使用 HTTP，设备间由 [Tailscale 加密](https://tailscale.com/docs/concepts/tailscale-encryption)。仅限连接 Tailscale 时访问。不要把 URL 改成公网映射。输入本机新生成的 10 位码，成功后收藏首页。
3. 确认电脑显示 Phone paired。手机切到移动网络并保持 VPN，核对新事件可见。未绑定且未被邀请的设备应无权读取看板。移动端首页应有概览、协作、任务树和时间线。没有第二台设备时只记录模拟测试。出现 pair 下载时取消下载，刷新首页后再操作。请勿关闭来源检查。
4. 电脑可锁屏，但休眠、关机或断网会影响访问。若已配置当前用户登录恢复，注销或重启后登录即可。手动停止过的实例会保留暂停。未配置登录恢复时请手动启动。不会注册系统级计划任务。

## 7　暂停、更新和撤回

- 参照 [BOARD.md](BOARD.md) 暂停自动跟踪或移除本次创建的用户登录快捷方式。保留本机项目和排除项。回滚时程序和技能应一起恢复到兼容版本。

- 只停手机入口用 Disable Mobile.cmd。恢复用 Enable Mobile.cmd。Stop Atlas.cmd 同时停本机监控和手机入口。手机丢失时先禁用入口，在 Tailscale 管理界面撤销丢失设备，再在本机停机状态下安全归档旧配对文件并重新配对。
- 更新前记录正在使用的版本，备份自己的改动，先在独立副本跑测试。保留原节点目录和配对状态，禁止跨机复用。启动失败时切回上一版本。
- 全部撤回时先停用服务，撤销本机专用节点，仅移除本次新增的 MCP 条目、技能和权限，逐项比对备份并保留后续修改。应用重启后确认无残留调用。不要删除原始会话、用户文件或共享运行时。
