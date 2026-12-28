# 交给本地 AI Agent 的安装配置提示词

将下面整段复制给已打开源码文件夹的本地 AI Agent。工作台的「使用指南 → 复制安装提示词」也可以直接复制。默认目标是能打开桌面并通过软件实验，用户另有指定时以其目标为准。

```text
请在本机安装并实际验证 BenchLab Studio。优先自动完成常规、可回退的本地操作。不要停在列步骤。请用中文报告结果。

工作范围
- 将我打开的仓库或解压目录作为候选根。先确认存在 main.py、bench.py、tools/bootstrap.py、requirements-core.txt 和 docs/INSTALL.md。若有多个副本，按当前工作区、版本和文件校验确定目标，确实无法确定再问我。保留已有工作台、个人工作区、源码改动和配置。
- 先读 README.md、docs/INSTALL.md、docs/INTEGRATIONS.md、SECURITY.md，核实源文件来源、安装脚本和清单。若我提供了独立的 SHA-256，请先核对压缩包。不要运行未知仓库的安装脚本。
- 不输出或转移任何密码、密钥、登录状态文件、个人日志或原始设备标识。不向外部服务上传项目。不要替我登录、付费、同意特殊许可、改全局安全策略、提权或安装设备驱动。凡涉及这些动作，说明目的、来源和缺口，让我本人处理。同时继续不依赖该动作的步骤。
- 全程做软件安装验证。不要开摄像头或麦克风、连接真实调试器、写芯片、改设备配置、下单、发送消息或发布仓库。不得把软件自检标成实物通过。

先检查
1. 确认平台、架构、工作目录可写、磁盘空间、网络和实际可用的 Python、pip、venv、py 启动器、PowerShell。验证范围为 Windows 11 x64 和 CPython 3.12 x64。用 py -3.12 -V 与实际解释器验证架构。不要把 Microsoft Store 占位入口识别成可用解释器。
2. 检查程序目录已有的 .venv 是否满足 3.12、64 位、独立环境、未启用系统包且不为目录链接。若损坏，不删除。保留原件改用同级全新源码目录，或在确认属于本项目且无进程使用后将旧环境改名备份。不要复用其他项目的 venv。
3. 读 docs/BOARDS.md，检查原生 Codex、所需的主控和工具链、可选的 STM32_Programmer_CLI 和嘉立创 EDA 专业版 CLI。仅发现目录不算验证成功。工作区默认位于个人 LocalAppData 下的 BenchLab Studio。安装测试用临时 BENCHLAB_HOME，记下原值并在 finally 中恢复，保护实际项目。

安装与配置
4. 缺 Python 时从 https://www.python.org/downloads/windows/ 核对可用的官方 CPython 3.12 x64 安装方式和签名，优先仅当前用户安装，保留 venv、pip 和启动器。遇管理员许可、无兼容版本或无法核对来源时，不改变安全策略，明确报告。非验证平台先说明限制，不伪报原生支持。
5. 在程序根目录用 PowerShell 执行 .\install.cmd full。若我只需离线作业或模拟电路，改为 .\install.cmd core。复测整个发行版用 .\install.cmd dev。脚本只在本目录 .venv 安装固定版本，默认使用已配置的可信 Python 包源。可用 py -3.12 -X utf8 tools/bootstrap.py full 等价执行。安装网络失败先核对包名、架构、索引与证书。不要关 TLS 检查、混用系统包或盲目升级。先保住可工作的基础版。
6. 用 $py = ".\.venv\Scripts\python.exe" 后依次执行 & $py -I -m pip check、& $py -X utf8 bench.py doctor --check 和 & $py -X utf8 bench.py boards。区分必需组件、板卡按需依赖和可选设备。按电平、通道数、屏幕、供电、内存、预算和已有器材选择。优先复用可信工具，不预设 STM32。只用于作业或无源实验时跳过工具链。
6a. 仅在使用内置五种板卡的快速流程时将 $targets 设为选用板卡的键数组，键取 f103、uno、mega、pico、c3。只有要求全平台准备时才设为 @("f103","uno","mega","pico","c3")。先 & $py -I -X utf8 tools/setup_boards.py @targets。需要下载且在本次授权范围内时执行 & $py -I -X utf8 tools/setup_boards.py --install --test @targets。核对各板 ready、ticks、checks、sha256、physical=false。已有完整环境可省去 --install。也可从「主控与工具」按板自检。
6b. 上述快速流程的默认工具目录为当前用户的 .benchlab-tools。AVR 需要 Arduino CLI、AVR Boards、Node 和 AVR8js，Pico 需要 Arm GCC、Pico SDK、CMake 和 Ninja，C3 需要独立 PlatformIO Core 和 Espressif32，F103 需要对应 Arm 工具。安装器从文档列出的官方来源取得，直取归档会校验摘要。核对代理、可用空间和证书，不禁用校验。下载不完整时保留旧目录、另用可信绝对路径 BENCHLAB_TOOLS 重试。失败时报告具体板卡和缺项，继续其他项。已有清单与可用版本先做调用测试，不能在缺少硬性能力时静默换板。
6c. 若要联网适配新硬件，使用 full 或 dev。读 docs/OPEN_HARDWARE.md、docs/FORGE_SDK.md 和 docs/FORGE_SOURCES.md。运行 & $py -I -X utf8 -c "import unicorn; from lupa.lua54 import LuaRuntime; print(LuaRuntime().lua_implementation)" 以及 & $py -X utf8 bench.py hardware --library。材料和原厂手册保留在本机。
6d. 先用 & $py -X utf8 bench.py hardware --discover $query 查本机，允许联网时加 --online，$query 用公开的板名、芯片名或架构名。只取得平台索引时再用选中平台的 core 展开。核对实际候选的完整 fqbn、版本、默认 CPU 和板名，不能凭相近型号拼接。只需验证安装时可以选一项受支持的代表板型。用户指定的目标不能擅自替换。
6e. 缺工具并获准联网时执行 & $py -X utf8 bench.py hardware --test $fqbn --online，再去掉 --online 重测。用工作台的受信适配器取得 Arduino CLI、核心、编译器及所需组件，经典 AVR 还需受管 Node 和 AVR8js。确认两次目标和固件摘要一致，passed 为 true、physical 和 published 为 false。没有可用硬件接口、工具链或回放器时，列出失败阶段并保留证据，不直接执行陌生网页提供的脚本。手册查看和编译自检不消耗模型额度。正式项目由工作台里的 Codex 工位分别完成查证、驱动开发、引脚核对、测试和审查，通过后才会自动入库。安装验证不主动启动会消耗账号额度的工程。
6f. 需要 ST-Link 时核对 STM32CubeProgrammer 与驱动来源，由我处理设备和敏感授权。嘉立创专业版仅用于 .epcb2 可选格式检查。缺少时继续本地几何校验并报告范围。
7. 默认使用发现的工具。必要时只为当前进程设置 BENCHLAB_ARM_BIN 为包含 gcc、objcopy、nm 的 bin 目录。BENCHLAB_PROGRAMMER、BENCHLAB_EDA、BENCHLAB_CODEX 均为可信原生 exe 的绝对路径。先实际验证路径和版本。若需要持久化，优先使用用户明确允许的本地启动配置，备份原文件，不把绝对路径放进仓库，不覆盖已有用户环境。
8. 内置助手通过本机 Codex App Server 使用 ChatGPT 登录，不需要 API 密钥。核对官方来源 https://openai.com/codex/ 和本机 exe 的 --version、app-server --help。由我在官方客户端完成登录。只在我要求接入且登录已就绪时检查工作台的连接与模型列表。任何消耗模型额度的调用都需已有明确授权。获授权后可用 & $py -X utf8 tools/live_check.py --use-account，注意它会用合成输入发起三轮真实模型调用，并需要完整 ARM 环境。不要改用 API Key 或其他账号绕过限制。
9. 桌面内置助手无需外部 MCP 和 Skill。如果我要求外部 Agent 集成，执行 .\install.cmd mcp 和 & $py -I -X utf8 tools/mcp_check.py。确认列出 calculate、catalog、compare、boards、inspect_io、inspect_circuit 六个只读工具。实测计算、方案、主控约束、引脚布局和拒绝无效请求。仅在我明确同意接入指定宿主时按宿主实际 CLI 帮助备份并增量添加 stdio 配置。启动程序是本仓库 .venv 内 python.exe，参数为 -I -B -X utf8 和 integrations/bench_mcp.py 的绝对路径。不要开网络端口或改动其他 MCP。
10. 可选 Skill 位于 integrations/benchlab/SKILL.md。先检查本机宿主是否支持项目内 Skill，按集成指南添加项目内副本。不要覆盖同名用户 Skill 或修改全局目录。使用新的本地会话核查识别结果，并用不需要登录的 CLI 计算验证技能引用的路径。没有获得宿主安装授权时保留内置示例并标记未注册。已安装目标 Codex 和 mcp 依赖时，可用 & $py -X utf8 tools/host_check.py 在临时配置验证 Skill 与 MCP 的识别。

验收与恢复
11. 在临时 BENCHLAB_HOME 下实际执行 & $py -X utf8 bench.py calc "RC 低通 10 kΩ 100 nF" 和 & $py -X utf8 bench.py validate examples/four-stage.json。预期分别约 159.15 Hz 与 24 个焊盘。再执行 & $py -X utf8 tools/desk_check.py，检查首次启动、直接提问、方案比较、建工程、图纸、失败恢复和重启。没有 ARM 组件时，控制工程应保留明确的待处理原因，RC 工程仍应成功。
12. 用 & $py -X utf8 bench.py new --recipe loaded --title "安装演练" --goal "带载分压" --equipment "无现成器材" --budget 80 --level 入门 --verify，记录返回编号。检查 101 个工作点和 1.875 V 输出。用 bench.py status 编号、export 编号复核并确认没有实物验收。编译器和仿真器齐全时参考集成指南跑四阶段控制器，检查 300 帧。缺依赖就修复后在原编号运行 verify，不重复创建。开发版完整验收使用 .\tools\accept.ps1。尊重 PowerShell 执行策略，受限时按测试报告直接逐条调用 Python。
13. 针对所选开放式控制器逐一运行 & $py -X utf8 bench.py io-schema --target $key。若配置了五种板卡，执行 & $py -X utf8 tools/boards_check.py --full。复跑整个版本时设置本进程 BENCHLAB_TEST_TARGETS=all 后执行 tools/accept.ps1，结束恢复原值。完整验收需 dev、全部工具与图形桌面。已有交接包按可信来源导入，先读源码再验证。
同时用 & $py -X utf8 tools/crew_check.py 验证新对话、并行投递、提前预览、错误固件返工、两种载板、离线观察回放和过期快照识别，记录 CREW PASS 或具体失败。这是离线替身检查，不证明账号调用。真实团队沿用本机 Codex，五个职责共用一个 App Server，不需要额外安装模型、MCP 或 Skill。只有在我明确要求真实开发并授权使用本人额度时才点「团队开发」。不要用安装验收冒充用户选方案、消耗额度或提交个人工程。已有中断任务回到协作工坊继续，不重复启动。
14. 如有失败，先读退出码和脱敏后的错误。缺包补当前 venv，版本冲突用新隔离环境，工具路径错误在当前进程修正。恢复临时变量、关闭自己开的验证进程，保留用户资料。确认源码目录和个人目录分离后，用 start.cmd 验证正式入口，避免重复开窗。需要时可用 tools/shortcut.ps1 建立独立快捷方式。
15. 最后交给我一份简短报告，包含启动入口、环境和版本、配置过的路径种类、实际调用结果、失败与恢复、回退办法、尚未验证项。分开标明软件、仿真、账号、外部 MCP 和 Skill、物理设备。只报告真实执行过的结果，不要把可用命令写成已完成验证。
```
