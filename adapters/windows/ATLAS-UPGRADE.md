# 在已有 Windows 电脑上升级 Atlas

把下面这段发给目标电脑上的 Codex。首次搭建整套协作环境请用 [完整部署提示](PROMPT.md)。每台电脑各有一个看板，项目、设备授权与节点互不复制。

```text
请只升级这台 Windows 电脑上已有的 Atlas 桌面看板和私网移动入口。按 HuangALP/AI-Workstation 的 main 操作，在独立干净目录固定最新完整提交。如果我指定了提交，请验证它属于 main 后使用指定版本。先阅读同一提交的 AGENTS.md、README.md、adapters/windows/ATLAS-UPGRADE.md、BOARD.md、RUNBOOK.md 和 stage.py。复用已有负责人和部署记录。

我授权你在本机核对安装、运行虚构测试、备份、按差异更新 Atlas、必要时短暂重启原本运行的服务并验证。按下方流程实际执行。不得改动助手、规则、帐号、工具权限或其他设备。保留现有节点名、地址、设备配对、项目、历史、自动跟踪配置、排除项、登录方式与暂停状态。不要提交本机内容。遇到未知定制、来源不明或缺少授权时保留原件，先完成其他安全步骤。需要我登录或确认设备时直接说明。

交付中文的概览、协作、任务树和时间线，保留桌面任务校验、移动端压缩和增量刷新。只显示适合手机的最小工作摘要。用虚构数据检查三方交接、任务状态与负责人变化、断线恢复和未配对拒绝。保留已授权设备，不为测试重置配对。需要新增配对时先核对目标，按我确认的设备逐台处理。

最后给我本机私网首页链接、实际提交、备份位置、运行状态、测试结果和回退办法。区分浏览器模拟和真机确认，不要把手机或平板未实测的项目标记为已验收。
```

## 执行流程

### 1. 核对版本和运行位置

- 获取 [main](https://github.com/HuangALP/AI-Workstation/tree/main) 的干净副本，记录完整 SHA。用同一提交准备、测试和部署，不从旧分支或其他设备拷贝。升级中不追随新提交。
- 核对当前用户启动快捷方式、运行进程映像、安装记录与源文件。默认应用目录为 `%LOCALAPPDATA%\AgentAtlas\app`，私网入口为同级 `Tailscale\atlas-private.exe`。若实际目录不同，使用已核实的位置，切勿并行启动第二套实例。未找到已安装的程序时先报告缺项。
- 记录旧版提交和每个目标文件指纹，分清未改、已改、冲突和缺失。没有旧版指纹时不猜测可覆盖。预览并保留本机修改，尤其是节点名与启动器。核对本机旧源码、部署记录和管理台显示名是否一致。已有节点严禁套用另一台电脑或示例的名字。
- 检查原服务、手机入口是否正在运行，以及 `paused`、`Tailscale\disabled`、`disable-task-events` 等标志。核对当前地址和已有授权状态，不输出密钥、配对内容、真实会话或项目名。

### 2. 先离线验证

从仓库的 `adapters/windows` 目录运行。复用现有 Python 3.12+、Node、Edge、Codex 的 Playwright 和符合 go.mod 的 Go。构建目录用仓库外的全新私有目录。下面的 `$py`、`$build` 和 `$nodeName` 需提前设置。节点名使用已核实的原主机短名，不带域名后缀。每步检查退出码，失败时保持现用程序。

```powershell
& $py -I -B -X utf8 stage.py atlas mobile
# 既有文件不同会返回 2。逐项审差异，不用 --apply 强行覆盖。
& $py -I -B -X utf8 test_stage.py
if ($LASTEXITCODE) { throw 'stage tests' }
& $py -B -X utf8 -m unittest discover -s atlas
if ($LASTEXITCODE) { throw 'Atlas tests' }
node atlas/board_test.cjs
if ($LASTEXITCODE) { throw 'desktop browser tests' }
if ($nodeName -cnotmatch '^[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?$') { throw 'Check node name' }
if (!$build -or (Test-Path -LiteralPath $build)) { throw 'Use a new private build directory' }
New-Item -ItemType Directory -Path $build -ErrorAction Stop | Out-Null
$beforeBrowser = $env:ATLAS_BROWSER_TEST
$beforeMonitor = $env:CHECK_ATLAS
Push-Location atlas/mobile
try {
    $env:CHECK_ATLAS = '0'
    $env:ATLAS_BROWSER_TEST = '1'
    go mod verify
    if ($LASTEXITCODE) { throw 'Verify modules' }
    go test -mod=readonly -count=1 -v .
    if ($LASTEXITCODE) { throw 'Gateway tests' }
    go build -mod=readonly -ldflags "-X main.nodeName=$nodeName" -o "$build\atlas-private.exe" .
    if ($LASTEXITCODE) { throw 'Gateway build' }
} finally {
    $env:ATLAS_BROWSER_TEST = $beforeBrowser
    $env:CHECK_ATLAS = $beforeMonitor
    Pop-Location
}
```

使用已缓存并校验过的依赖。缺依赖时先核对来源和授权，再按 [部署手册](RUNBOOK.md) 补齐。不要关闭模块校验。只在获准读取本机运行状态时启用 `CHECK_ATLAS=1`。它复测本机监控接口和摘要大小，默认跳过。若改用定制合并副本，必须在该副本重新运行上述测试与编译。

### 3. 最小范围切换和恢复

1. 根据 `stage.py` 的 `files()` 清单预览，范围仅限应用目录内的 Atlas 代码、测试、启动器、mobile 包以及单独构建的程序。跳过应用目录外的 atlas-status 技能和其他配置。既有冲突不会由 stage.py 自动合并。不要先删除旧目录来消除冲突。
2. 在仓库外受保护的本机目录保存旧源码、程序、变更清单、原状态和四份已有配对文件的私有备份，记录新增文件。检查实际目标、链接和写前指纹。保留 `projects`、`tracking.json`、`auto-index.json`、`task-events-v1.json`、`Tailscale/node` 和所有配对原件。不要搬移或重新注册节点。
3. 仅在准备完成后短暂停止需切换的实例，等待它正常退出。桌面和移动入口不一定同时运行，分别按原状态恢复。使用同目录临时文件逐件原子替换，校验写后摘要。禁止在旧服务运行时直接覆盖程序。注意 `start.py --stop` 会写入暂停标志，`--start` 会解除暂停并尝试启动手机入口。需独立控制时使用现有 monitor 和 mobile_access 的启停方法，避免改变原先的暂停设置。
4. 启动失败、地址或授权异常时先核实进程与文件实况。停下本次启动的实例，按清单恢复旧程序与源码，仅撤回指纹仍匹配的新增文件。保留并发改动、配对和真实项目，禁止整目录回滚。恢复原先运行组合，复查地址、配对和本地健康状态。原先暂停的机器只验证离线结果。
5. 已运行的监控应能响应 `start.py --health`。核对原私网节点和原地址、四种已有绑定文件指纹以及桌面任务表。**移动端收藏首页**，不附带桌面专用的 `#board`。刷新旧标签页。首次观察只建立基线，不伪造历史。无变化时应返回 204，修改一条虚构任务后可见增量，网关重启后可重取完整摘要。仅在隔离测试目录改虚构任务。

## 已有手机和平板怎样接入第二台电脑

同一台手机的 Tailscale App 和 Shadowrocket 通常是两个设备身份。已加入同一私网的客户端可沿用，不需要重新生成 Tailscale 密钥。每台电脑各自决定谁能读它的 Atlas，手机用两个书签区分。

- 保留主手机绑定。平板未配对时用 **Pair Tablet.cmd** 邀请同账号下的平板，配对码有效 24 小时。先核对原有名额，已配对时不替换。
- 主手机和原平板均已绑定后，用 **Pair Shadowrocket.cmd** 或 **Pair iPad Shadowrocket.cmd**。输入管理台核实的对应 iOS 设备短名。只选择同账号、未打标签、未绑定且名称唯一匹配的节点。邀请锁定设备 ID，30 分钟有效。原有主设备如果本来就是 Shadowrocket，无需重复绑定。
- 保持所选客户端连接，在目标电脑的私网首页核对机型再输入该电脑的一次性码。勿放进 URL、仓库或公开报告。核对配对码作废、原设备可用。需要撤销时用对应的 Unpair 入口，仅撤销指定名额。不可凭设备名自动授予访问权。
- 电脑暂停、离线或休眠时，手机无法获取新状态。禁止公网映射、Funnel、局域网监听和更改路由。
