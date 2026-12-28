# 安装与恢复

先确定需要的功能。做课程题、看装配图、生成 PDF 图册或做低通和分压时，基础版就够。打算运行示例车、连接仪器或编译 ARM 程序时，选择完整版并按下表准备对应软件。

3.4 新增联网适配与硬件资料库。请用 `full` 或 `dev` 安装 Python 组件，再按所选平台准备工具。想只读离线 HTML 可直接使用浏览器。升级前保留项目目录，旧的验证记录可能因验证程序版本变化失效。检查源码后，在原编号重跑验证。

## 最短安装路径

本次实测 Windows 11 x64，NT 10.0.26300，CPython 3.12.6 x64。安装器检查 Python 3.12 和 64 位进程。没有在 Windows 10、Windows ARM、macOS、Linux 或其他 Python 小版本上完成整体验收。解压路径建议简短、可写。测试覆盖了中文和空格。请先完整解压，勿直接在压缩包内运行。

1. 从 [Python 官方 Windows 发行页](https://www.python.org/downloads/windows/) 获取受信任的 3.12 x64 安装包。本次使用 [3.12.6](https://www.python.org/downloads/release/python-3126/) 验证。使用安全维护过的兼容版本，并保留 pip、venv 与 Python 启动器。检查 `py -3.12 -V` 以及 `py -3.12 -c "import struct; print(struct.calcsize('P')*8)"`，预期 3.12.x 与 64。
2. 在含 `main.py` 的目录双击 `install.cmd`，默认装 full。也可以在 PowerShell 里运行下面任一配置。命令只操作程序目录的 `.venv`。安装会从当前配置的 Python 包索引下载预编译包，请先核对索引来源，官方为 [PyPI](https://pypi.org/)。
3. 双击 `start.cmd`。首次启动会复制两个示例到个人目录。点击「环境检查」，缺少的外部工具只影响相关功能。桌面快捷方式可在安装后用 `.\tools\shortcut.ps1` 创建，它不会替换指向别处的同名快捷方式。

| 安装命令 | 适用场景 | 安装内容 |
| --- | --- | --- |
| `.\install.cmd core` | 入门、作业、图纸、RC 和直流仿真 | [基础清单](../requirements-core.txt)，包括 PySide6 Essentials 6.12.1、shiboken6 6.12.1、Markdown 3.7、NumPy 2.4.4、Shapely 2.1.2，以及读写手册和图册的 pypdf 7.4.2 |
| `.\install.cmd full` | 桌面实验版 | core 加 [实验清单](../requirements-lab.txt)。Unicorn 2.1.4 做 ARM 指令仿真，ModernGL 5.12.0 和 glcontext 3.3.0 用于三维，OpenCV 4.13.0.92、pygrabber 0.2、comtypes 1.5.1 用于镜头，pySerial 3.5 与 sounddevice 0.5.6 用于串口和音频 |
| `.\install.cmd dev` | 复跑源码验收 | full 加 [验收清单](../requirements.txt)，包括 pytest 8.3.4、PyMuPDF 1.28.2。额外的 PDF 渲染器供独立核对页数、文字、尺寸和跳转使用 |
| `.\install.cmd mcp` | 给外部 Agent 增加只读工具 | core 加 [MCP 锁定版本](../requirements-mcp.txt)，使用官方 Python SDK 1.30.0，安装后直接跑 stdio 客户端测试 |

这些配置可以叠加。运行 core 不会移除已有的 full 组件。要从干净环境复测，请用全新源码目录。安装器不改全局 PATH、驱动、MCP 注册表、全局 Skill 或云账号。无 `py` 时批处理尝试已在 PATH 中的 `python`。也可明确指定可信的 3.12 解释器执行 `python -X utf8 tools/bootstrap.py full`。

## 使用陌生板卡和总线模块

打开「硬件资料库 → 发现主控」。联网查询只查板卡来源或下载板型定义。点击「联网补齐并自检」，或在新对话勾选「联网适配新硬件」再发送，才进行对应工具安装。默认独立目录为 `%USERPROFILE%\.benchlab-tools\forge`。官方核心使用 [Arduino CLI 1.2.0](https://github.com/arduino/arduino-cli/releases/tag/v1.2.0) 和[签名包索引](https://downloads.arduino.cc/packages/package_index.tar.bz2)，按实际板型选择编译器和核心。需要存储时用 [Arduino SD 1.3.0](https://github.com/arduino-libraries/SD)。程序执行端使用 [Unicorn](https://www.unicorn-engine.org/) 或经典 AVR 的 [Node.js 24.15.0 x64](https://nodejs.org/en/blog/release/v24.15.0) 与 [AVR8js 0.21.2](https://github.com/wokwi/avr8js)。AVR 回放组件位于同一工具根下的 `node` 和 `node_modules/avr8js`。无需全局 npm 安装。独立场景使用 [Lupa 2.9](https://pypi.org/project/lupa/2.9/) 内的 Lua 5.4，由 `full` 或 `dev` 安装。

首次联网前请先阅读[安装来源与工具边界](FORGE_SDK.md)。若只做一条路径，只装对应组件。运行一次 `bench.py hardware --test` 自检后，再根据[操作指南](OPEN_HARDWARE.md)发起真实工程。

## 主控工具按需安装

打开「主控与工具」，查看要用的板卡。缺项时点「联网补齐并自检」，已有环境点「编译与回放自检」。依赖装到用户的独立工具目录和工作台虚拟环境。无需给每个项目都安装一遍。可用以下命令在指定主控上验证。

```powershell
.\.venv\Scripts\python.exe -I -X utf8 tools/setup_boards.py --install --test pico
```

板卡键为 `f103`、`uno`、`mega`、`pico` 和 `c3`。只想检查发现结果时去掉两个开关。型号边界、版本、配置变量、官方来源和失败恢复见[主控与工具](BOARDS.md)。Pico 与 C3 使用 Unicorn 执行芯片指令，AVR 使用 AVR8js。

## 协作工坊

使用 `full` 或 `dev`，配好所选板卡对应的工具。真实团队需要能用隔离工具的本机 Codex 和可用模型额度，沿用当前账户。无需为每个工位配置额外 CLI、MCP、Skill 或密钥。遇到登录、模型或协议问题，工程会保留。启动真实任务前请读[分工、权限和额度范围](TEAM.md)。

离线演练可在项目根目录用 `.\.venv\Scripts\python.exe -X utf8 tools/crew_check.py`。仅替换模型回应，其余使用实际编译器、仿真器、桌面与图像导出。不会登录、连接硬件或提交模型请求。

## 可选教学工作区

普通安装后会得到两个只读来源的可编辑副本。在尚未运行过桌面、个人目录为空的情况下，也可在安装 full 和 ARM 工具链后执行以下命令，加入 6 个额外的教学项目并逐个做软件验证。

```powershell
.\.venv\Scripts\python.exe -X utf8 tools/demo.py --create --verify
```

它会准备 001–008 与一个可联动的系统。已有项目时创建命令会停止，不应为此清空个人目录。已有用户可以在新目录用临时 BENCHLAB_HOME 演练，或直接在已有工作台通过新对话选择对应方向。没有工具链时可省略 `--verify`，先查看图纸和用料。

## 需要时再安装

下列版本是实际验证或识别到的组合。特别是 Codex 的隔离工具协议和嘉立创的 CLI 可能随版本变化，安装后要运行对应检测。

| 功能 | 获取来源和本次环境 | 如何确认 |
| --- | --- | --- |
| 本机 Codex | [OpenAI Codex](https://openai.com/codex/) 和 [App Server 说明](https://developers.openai.com/codex/app-server/)。实测 Windows 原生 codex-cli 0.180.0-alpha.5.1 | 由本人登录 ChatGPT，点击「连接 Codex」，看到可用模型。原生程序须提供 `app-server`、强制 ChatGPT 登录与隔离动态工具。`.cmd` 代理不能替代原生 exe |
| ARM 编译 | [ST STM32CubeCLT](https://www.st.com/en/development-tools/stm32cubeclt.html) 1.22.0。GNU Tools for STM32 GCC 14.3.1，objcopy 和 nm 2.44 | 环境页三个版本均可读。选择交通灯会实际编译、检查向量表并在已安装 full 时仿真，仓储车还需要 nm |
| 真实 ST-Link | [STM32CubeProgrammer](https://www.st.com/en/development-tools/stm32cubeprog.html)、[ST 官方驱动](https://www.st.com/en/development-tools/stsw-link009.html)。CLT 中也含 Programmer | 本机已定位 CLI，未进行真实目标读写。安装驱动、管理员授权和第一个实机连接由操作者处理。仅仿真可跳过 |
| PCB 文件格式检查 | [嘉立创 EDA 专业版](https://pro.lceda.cn/) Windows 4.1.126。需含有 `format validate --file` 的 CLI | 验证后检查 `design/format-check.json`。未安装时仍可生成图纸、执行本地几何及格式内容读回。没有调用云端下单或全板 DRC |
| 镜头、串口与三维 | Windows 设备驱动，兼容 OpenGL 的图形驱动、可用的 USB 镜头或串口，按需启用 | 镜头、麦克风等权限由本人决定。无物理设备时可先用导入照片和虚拟试车。无可用三维上下文时继续用二维图 |
| 外部 AI 接口 | [官方 MCP Python SDK](https://github.com/modelcontextprotocol/python-sdk) 与可选的项目内 Skill | 见 [集成指南](INTEGRATIONS.md)。使用桌面内置 Codex 不需要这两项 |
| 重制旧示例三维资源 | [Blender 官方下载](https://www.blender.org/download/)，`art/` 内为作者脚本 | 客户端直接读取随包网格和渲染图。此次未在独立环境重建 Blender 资产，未指定可保证的 Blender 版本 |

## 检测与隔离

```powershell
$python = ".\.venv\Scripts\python.exe"
& $python -I -m pip check
& $python -X utf8 bench.py doctor --check
& $python -X utf8 bench.py calc "RC 低通 10 kΩ 100 nF"
& $python -X utf8 tools/desk_check.py
```

`doctor --check` 会导入组件并询问部分本地 CLI 版本。`found` 表示发现可执行文件，`ready` 不代表硬件或账号已连接。`desk_check.py` 使用临时工作区和不显示在前台的真实 Qt 窗口，跑完后清理临时项目。完整开发验收见 [测试报告](TESTS.md)。

| 可选设置 | 值与边界 |
| --- | --- |
| `BENCHLAB_HOME` | 个人可写根目录。默认 `%LOCALAPPDATA%\BenchLab Studio`，内有 projects、data、manuals、sessions、systems 和 exports。请放在源码目录之外。另建目录可用于干净演练 |
| `BENCHLAB_CODEX` | 官方原生 `codex.exe` 的绝对文件路径。默认检查 Windows 安装位置与 PATH |
| `BENCHLAB_ARM_BIN` | 包含 arm-none-eabi-gcc.exe、objcopy 和 nm 的工具链 bin 目录。默认检查 PATH 和系统盘的 ST 标准安装目录 |
| `BENCHLAB_PROGRAMMER` | `STM32_Programmer_CLI.exe` 完整路径 |
| `BENCHLAB_EDA` | 官方 CLI 可执行文件的绝对路径。`off` 表示跳过外部格式工具，只执行本地检查，交付时仍需复核 |
| `BENCHLAB_SEARCH_SCRIPT` | 自备可信 Python 检索脚本的绝对路径，可留空。仅在工程对话明确勾选后才可提交公开器件词。脚本按当前用户权限运行，可能消耗外部额度 |

可用 `$env:BENCHLAB_HOME = Join-Path $env:LOCALAPPDATA 'BenchLab-Sandbox'` 在当前 PowerShell 中切换数据根，再从同一窗口启动。环境变量变更后退出旧进程再启动。不要把账号令牌写进项目目录。

## 失败后继续

| 现象 | 处理及恢复位置 |
| --- | --- |
| 双击后没窗口 | 确认完整解压，在 PowerShell 运行 `.\.venv\Scripts\python.exe -X utf8 main.py`。查看本机 `data/error.log`。同一工作区的第二次启动会唤起已有窗口 |
| pip 找不到包、连接失败 | 核对 64 位 3.12、网络和索引，按出错包检查官方轮子。不要关闭证书校验。网络恢复后重跑同一命令，先装 core 可继续做题 |
| `.venv` 搬过位置或不隔离 | 先关工作台，保留并改名原环境，重新安装。复制源码不要搬虚拟环境。个人项目另存，无需从头做 |
| Codex 未登录、无模型、配额暂不可用 | 由本人在官方客户端核实。工作台保持本地功能，可在「对话记录」继续。工具隔离能力不满足时停止联网请求 |
| GCC 或 Unicorn 缺少 | 安装 CLT 或运行 `.\install.cmd full`，重启后点原项目「重跑验证」。切勿因缺测而直接烧录 |
| EDA 失败 | 先核对 CLI 版本、文件、焊盘和铜线。外部工具问题可临时设 `BENCHLAB_EDA=off`，在结果中注明未做官方格式复核 |
| 修改后验证失效 | 在「文件与版本」对照历史，或「修改电路」建立修订版。重跑当前版本并检查波形。不要手改 receipt 文件 |
| 设备未发现 | 保留软件成果。核对对应驱动、线材、供电与端口占用。未识别板型前保持断电并禁用写入 |

升级前关闭程序并备份个人目录，尤其是 `projects/编号/backups`。新版本使用独立源码目录安装，首次打开时不会重置个人项目。需要回退时恢复原程序与相应备份。卸载只处理自己的应用目录和快捷方式，个人实验记录由用户单独保留。
