# Atlas 任务看板与分工技能

在实时首页点「打开项目管理看板」，或在原有实时地址末尾加 `#board`。手机保持 Tailscale 已连接并使用已配对的设备。使用原来的私网地址即可。升级后曾打开过的页面需先刷新一次。

看板按项目、负责人、任务状态筛选。点助手卡片可查看其任务，再点一次取消筛选。展开一行查看版本、验收记录、阻塞原因和下一步。卡片中「未验收」包含待办、进行中、受阻和待验收。项目进度显示已验收数和任务总数，筛选某个人时保留整个项目的分母。不同任务所需工作量可能相差很大。

## 在三端启用技能

在本目录使用 Python 3.12。按 [部署手册](RUNBOOK.md) 先设置 $py、$app。先审查源码并预览，确认后执行第二行。

```powershell
& $py -I -B -X utf8 stage.py skills atlas
& $py -I -B -X utf8 stage.py skills atlas --apply
```

预览如有冲突，脚本会拒绝整批写入。先将本机配置和程序副本备份到仓库外，再按差异合并。升级时以 stage.py 中 atlas 和 skills 的文件清单为准，注意更新 history.py、monitor.py、start.py 和新增的 autotrack.py 及测试文件。保留本机 projects、tracking.json、暂停标志、配对文件和 Tailscale 节点。若原来正在运行，在备份后用 Stop Atlas.cmd 停止，升级并验证后用 Start Atlas.cmd 恢复。原先已暂停的机器保持暂停。手动安装也可将两项技能各自的文件夹放入以下目录，每个技能文件夹内直接放 SKILL.md。

| 客户端 | 用户级目录 |
| --- | --- |
| Codex | `~/.codex/skills` |
| [Antigravity](https://antigravity.google/docs/skills/) | `~/.gemini/config/skills` |
| [DeepSeek Harness](https://github.com/deepseek-ai/deepseek-harness/blob/master/docs/subsystems/skills.md) | `~/.dsh/skills` |

开新会话，要求每个客户端只列出 [harness-dispatch](skills/harness-dispatch/SKILL.md) 和 [project-management](skills/project-management/SKILL.md) 的职责，不调用同伴。若未显示，检查同名项目级覆盖、版本和实际用户目录，再重载客户端。技能只提供工作方法，通信走既有授权的工具。

## 自动登记与登录恢复

在已获授权的电脑上，按 [部署手册](RUNBOOK.md) 放置程序和技能。保持在仓库的 adapters/windows 目录，使用 PowerShell 7。先运行预览，再按授权应用。只需跟踪而不希望登录时启动，可在两行中均省略 `-StartAtLogin`。

```powershell
./configure-tracking.ps1 -Python $py -StartAtLogin
./configure-tracking.ps1 -Python $py -StartAtLogin -Apply
```

脚本核对运行时，首次配置将 [空白模板](tracking.example.json) 复制到 `%LOCALAPPDATA%\AgentAtlas\tracking.json`。已有配置会保留，遇到格式错误或同名快捷方式指向别处时停止。它不会启动监控。运行中的 Atlas 即使没有配置文件也默认跟踪近 30 天活动。若需关闭自动登记，启动前设置 `enabled` 为 false。仅关闭自动登记不会关闭原有历史页或手机访问。

登录恢复只使用当前用户的启动文件夹。快捷方式 `Atlas project monitor.lnk` 运行 pythonw.exe 和 `start.py --login`，无需管理员权限。手动 Stop Atlas 后，下次登录仍暂停。手动 Start Atlas 或 `--start` 会解除暂停。仅取消登录启动时，在 Windows 的 `shell:startup` 中核对目标后移除本次创建的快捷方式。不要删除项目或手机配对资料。

### 识别和纠错

选「自动跟踪」查看三端已有实质请求的会话，点击动态追溯来源。专用目录按规范化路径归并，共用目录和未分配工作区按会话区分。过滤已归档、已关联的受托会话、常见测试与内部提醒。默认窗口外仍可保留明确关联、未解决或没有对应回复的记录。对需要长期跟踪的任务，使用下方里程碑记录。只存在云端或未落盘的会话可能缺失。一段对话涉及多个项目时需要拆分或校对映射。

所有文件均在本机 AgentAtlas 数据目录。不要把实际配置、项目摘要、索引、配对状态或日志提交到 GitHub。看板的历史页可能含有消息摘录，自动脱敏有局限。

| tracking.json 字段 | 如何使用 |
| --- | --- |
| enabled、days | 开关和回看天数。关闭后只保留手工任务展示，已有本地索引不会自动删除 |
| threads | 会话散列对应稳定项目 ID，优先于工作区映射。空字符串表示忽略该会话 |
| workspaces | 工作区散列对应已有项目 ID，空字符串表示排除。专用目录自动 ID 中 work- 后的部分就是该散列 |
| names | 项目 ID 对应自动卡片名称。以 t- 加会话散列为键可指定会话别名 |
| closedThrough | 会话散列对应已处理的最后请求时间，采用 Unix 毫秒。后续新请求可让它重新出现 |

本机后台服务维护 auto-index.json，按项目 ID 列出会话散列 thread、请求时间 issued、助手和活动状态等。它不保存聊天正文或原始路径。只将它用于核对，直接编辑会被后续扫描替换。合并前核实归属，修改 tracking.json 后等待下一轮扫描。状态不明确时保留「结果待核对」。不要凭最后一次发言认定验收。

## 如何让三位助手更新进度

部署提示词中已包含一次性授权。若只升级技能，可单独采用下方说明。

> 请在本机现有和后续项目中默认用 project-management 维护 Atlas 里程碑，复用看板的项目 ID。用 harness-dispatch 处理我已授权的跨助手复核，由发起端在分工、阻塞、提交、复核和验收时同步对应行。遵守项目保密和只读要求，只写适合已配对手机查看的摘要。

里程碑来自本机 `%LOCALAPPDATA%\AgentAtlas\projects\项目ID\` 中的指定文件。项目 ID 只用 1 到 48 个英文字母、数字、短横线或下划线。按 ID 区分同名项目。现有文档继续保留在项目目录中，另由一位汇总人维护授权摘要。监控自动更新会话动态，只有助手或负责人实际维护任务行后才会改变验收统计。不会自动创建外部工单。

以虚构的 reading-demo 为例。PROJECT.md 的一级标题用作名称。

```markdown
# 阅读清单
```

STATE.md 中每个二级标题代表一个里程碑。表头六列保持原样，表格行首尾保留竖线，每行一个任务。同一里程碑的任务名不可重复。表头和行之间不要插入空行。

```markdown
## 春季核对

| 任务 | 负责人 | 状态 | 版本及依据位置 | 验收结果或阻塞原因 | 下一步及解除条件 |
| --- | --- | --- | --- | --- | --- |
| A1 摘录 | Codex | 已验收 | v1 春季第二节 | 已逐字核对 | — |
| A2 交叉复核 | Antigravity | 进行中 | v1 摘录 | — | 查找反例 |
| A3 核对缺口 | DeepSeek | 阻塞 | v1 附录 | 缺少夏季笔记 | 收到后复核 |
```

- 负责人也可用「用户」「待分配」。状态用「待办」「进行中」「阻塞」「待验收」「已验收」。依据或结果缺失时，已验收项会按待验收展示。填写了依据仍需人工或测试核实内容。
- 只登记可分享的文字，不写入密码、绝对路径、会话原文或私网授权信息。自动遮盖无法识别所有敏感数据。文件限 UTF-8、每个 128 KiB，全部项目合计最多 2000 项。不要使用文件链接。写入前核对版本，使用同目录临时文件原子替换。
- 监控约每 10 秒扫描一次，前台页面约每 10 秒轮询一次，正常情况下改动通常在两轮内可见。记录时间表示 STATE.md 修改时间。没有更新记录时不会自动改变任务状态。已有「项目」页面中的个人里程碑仍保存在浏览器。离线快照不含本看板的任务记录。
- 停止展示某项目时，将对应的摘要目录移到 projects 之外的本机私有位置，同时排除相关会话或工作区，再检查页面。不要删除原始项目资料。

## 验证

```powershell
& $py -I -B -X utf8 "$app\board.py"
& $py -I -B -X utf8 "$app\test_tracking.py"
& $py -I -B -X utf8 "$app\test_board.py"
node "$app\board_test.cjs"
```

最后一项需要 Edge 与 Codex 的 Playwright。使用合成数据覆盖三语、筛选、展开、刷新和多种屏宽。真机检查时把已授权的一条任务更新一次，确认手机在前台自动显示变化。遇到读取警告时检查目录 ID、表头、字段数量、状态和文件链接。
