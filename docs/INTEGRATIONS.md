# 命令行与本地 Agent

开放式主控支持 `boards`、`io-schema`、`io-plan`、`report` 和 `firmware`。候选比较、I/O 试算与实际写入分开。导出回放和固件包要求对应工程已验证。详见[板卡和工具](BOARDS.md)及[完整示例](OPEN_IO.md)。

桌面工作台自带两条接入路径。没有模型时可以本地计算和生成支持的电路。需要自然语言协作时，使用已登录的本机 Codex。外部 Agent 也可以独立使用下面的 CLI、MCP 或 Skill。

## 内置对话

工作台使用原生 Codex 的 [App Server](https://developers.openai.com/codex/app-server/)，通过 stdio 通信。要求 ChatGPT 登录、OpenAI 模型提供方和隔离动态工具能力。服务返回的模型、可用额度和具体计费以当前账号为准。工作台不持有 API 密钥。模型调用会经过网络。对话、工程、摄像头照片和备份各自保存在个人目录。

- 首轮讨论可以查器件、计算、读取支持范围、提出可比较方案。只有用户选择后才创建工程。
- 在工程里，可以要求模型核对器件、查看网络、编辑项目文档和应用层 C 代码、生成图纸、编译及运行已有夹具。开放问题应交代所需文件和实际证据。硬件操作仍有单独的检查。
- 运行 `tools/live_check.py --use-account` 会使用当前登录账号发出三轮真实模型请求。只在已获同意、安装 full 和 ARM 工具链后使用。测试数据为合成题目与临时工程。日常验收不发消息。

## 无图形界面的 CLI

在工作台源码根目录启动 PowerShell。下面使用一个新的个人目录，演练不会改原来的项目。编号以本次输出为准。结束时关闭这个 PowerShell 会话，环境变量随会话释放。

```powershell
$py = ".\.venv\Scripts\python.exe"
$env:BENCHLAB_HOME = Join-Path $env:TEMP ("benchlab-" + [guid]::NewGuid().ToString("N"))
& $py -X utf8 bench.py doctor --check
& $py -X utf8 bench.py calc "RC 低通，R = 10kΩ，C = 100nF"
& $py -X utf8 bench.py catalog
& $py -X utf8 bench.py schema
& $py -X utf8 bench.py validate examples/four-stage.json
& $py -X utf8 bench.py compare --goal "带载分压实验" --equipment "已有万用表" --budget 80 --level 入门
& $py -X utf8 bench.py new --recipe loaded --title "带载复核" --goal "带载分压实验" --equipment "已有万用表" --budget 80 --level 入门 --verify
& $py -X utf8 bench.py projects
```

最后两条命令用于选定方向之后。新工作区执行 `examples` 可添加两份内置样例。内置样例保留 001 和 002，空工作区新建项目从 003 开始。使用纯数字字符串保留前导零。下面的前两条按上面实际编号修改。最后一条需要 full 和 ARM 工具链。

```powershell
& $py -X utf8 bench.py status 003
& $py -X utf8 bench.py verify 003
& $py -X utf8 bench.py export 003
& $py -X utf8 bench.py new --circuit examples/four-stage.json --title "分段指示" --goal "四路指示时序" --equipment "无现成器材" --budget 150 --level 进阶 --verify
```

- `new` 在 `--recipe`、`--circuit`、`--target study` 或 `--target` 加具体板卡键中选一。缺省只创建。已有完整验证输入的方向可加 `--verify`。失败会在标准错误流保留新编号。
- `export` 给出本地 ZIP 路径。对可信的本地包运行 `bench.py import 文件路径` 后会分配新编号，先审查文件，再做 verify。
- 标准输出为 UTF-8 JSON，错误或重试说明走标准错误流。0 表示命令执行成功。1 是运行错误，2 是参数错误，3 表示检查不完整或必需条件未满足。成功列出状态并不代表实物验收完成。检查 `valid`、`verified` 和每个阶段。CLI 没有烧录操作。

### 移交多项目系统

解压可信的整组交接目录，保持系统清单与各编号 ZIP 在同一层。先核对文件、来源和程序。下面的导入只恢复独立副本，不运行收到的固件。导出总图册使用 Windows 本机字体和后台 Qt 进程。

```powershell
& $py -X utf8 bench.py import-system ".\系统联动\系统清单.json"
& $py -X utf8 bench.py systems
```

用返回的系统编号执行 `bench.py atlas 系统编号`。在「系统集成」中点「逐项复测」，通过后再保存联动记录并导出。未复测也可以读到现有图纸，状态会显示待核对。

## 可选 MCP

为外部助手提供独立只读工具。使用 [Python SDK](https://github.com/modelcontextprotocol/python-sdk) 和 [stdio 传输](https://modelcontextprotocol.io/specification/2025-06-18/basic/transports)，不开 HTTP 端口。没有对外提供文件写入、命令执行、历史对话、硬件控制或账号功能。

```powershell
.\install.cmd mcp
$py = (Resolve-Path .\.venv\Scripts\python.exe).Path
$server = (Resolve-Path .\integrations\bench_mcp.py).Path
& $py -I -X utf8 tools/mcp_check.py
```

| 工具 | 输入 | 结果 |
| --- | --- | --- |
| calculate | question 题目文本及单位 | 数值、推导、边界或真值表 |
| catalog | 空对象 | 方案键与支持的定义 |
| compare | goal、equipment、budget、level 字符串 | 候选与预算，不作选择 |
| boards | needs 为选型约束对象 | 按板卡返回适配性、工具缺项和资源限制，不安装依赖 |
| inspect_io | definition 为带 target 的 JSON 文本 | 预检开放式接口、网络、引脚和用料，不生成文件 |
| inspect_circuit | definition 为 JSON 文本 | 引脚、网络、焊盘与估价，拒绝冲突 |

从外部宿主启动的命令为 `$py`，参数数组为 `-I`、`-B`、`-X`、`utf8`、`$server`，其中两个路径均须用主机上的实际绝对路径。通用客户端按自身接口注册。注册前先查有无重名，保留原配置，得到对指定宿主的授权。

本机原生 Codex 支持以下写法。请先核对当前版本 `codex mcp add --help`，参考[官方 MCP 说明](https://developers.openai.com/codex/mcp/)。以下注册命令会改变当前用户的宿主配置。仅测试时无需执行。

```powershell
codex mcp add benchlab -- $py -I -B -X utf8 $server
codex mcp get benchlab
```

新会话确认工具清单，并调用 calculate 复核 159.15 Hz。要撤销时，只对本次新建且内容相符的条目使用 `codex mcp remove benchlab`。移动目录后重新确认路径。不要分享包含其他服务凭证的配置。

## 可选项目 Skill

先阅读[项目技能文件](../integrations/benchlab/SKILL.md)与[官方技能说明](https://developers.openai.com/codex/skills/)。在当前仓库的根目录，经同意后可复制一份供该仓库使用。无需覆盖全局技能。

```powershell
$dst = ".\.agents\skills\benchlab"
if (Test-Path -LiteralPath $dst) { throw "已有同名技能，请先核对" }
New-Item -ItemType Directory -Path $dst -Force | Out-Null
Copy-Item -LiteralPath .\integrations\benchlab\SKILL.md -Destination $dst
```

重新打开可信项目，确认宿主能识别 benchlab。示例指令为「使用 benchlab 复核 10 kΩ 和 100 nF 的低通题，只做本地计算」。若项目不再需要技能，将本次副本移出该仓库的技能目录即可，保留原有文件。

已安装原生 Codex 与 mcp 配置依赖时，`& $py -X utf8 tools/host_check.py` 会建立一次性工作区和配置，实际检查 `skills/list` 与 `mcpServerStatus/list`。这个检查不发起模型轮次，不会更改个人的 MCP 与 Skill。工具实际调用由 `tools/mcp_check.py` 通过官方客户端另行验证。
