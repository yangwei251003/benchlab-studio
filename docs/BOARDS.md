# 从项目需求选主控和工具

本文介绍五种内置主控的快速工作流。需要其它板卡或自编新协议时，使用[发现主控和联网适配](OPEN_HARDWARE.md)。板卡发现、工具链自检、工程验收与实物测试分开记录。

在「新对话」中说目标、已有器材、预算和难度。没有偏好的芯片可以直接说“主控和开发工具由你挑”。例如，要求十五路独立无源输入、3.3 V、显示和不少于 24 KiB 的应用缓冲，当前工作台能给出原版 Pico。把逻辑电平改成 5 V 时没有满足全部条件的板卡，先核对硬约束再讨论方案。

![按 5 V 和 14 路输入比较五块板](images/boards.png)

## 从比较到运行

1. 首页点「主控与工具」可先离线比较。改变电平、输入、灯、屏、舵机、旋钮、全桥或读回要求。点卡片看原因、保留脚、引脚和依赖。这里的筛选不会切换现有项目。
2. 需要 Codex 时连接本机服务。用「使用 Codex」讨论方案，再选「团队开发」。如果需求已经完整，可在发送前勾选「按首推方案自动开发」。团队只对本次回复中新产生、通过条件并具有选型依据的首选开放式主控方案启动。缺工具、需求变化、超支提示等会保留方案让你处理。不会替你授权下载、购买、接通电源或写入板卡。
3. 缺工具时点卡片的「联网补齐并自检」。安装由当前用户显式发起，状态可跨页面查看。完成后回到方案继续。已有工具用「编译与回放自检」在一次性工程检查，观察实际执行帧数。文件存在只能说明已发现。
4. 方案锁定目标板和电平。团队并行交付应用、独立功能用例、压力用例和指南。台架用最终交付镜像回放，主理人按阶段放行或退回。打开「用料预算」分别看面包板、PCB 两套方案。改变库存或实付单价可重算补购，超过上限时提示差额和大项。目录为教学估价，不能保证采购价。
5. 项目页「独立复测」可离线补测。重做前先读场景、断言和报告。临时修改输入不会替换正式用例。新板卡在「构建与导出」获取最小固件包。源码、图纸和场景通过项目页的交接包交付。

## 已实现的板卡配置

下表是工作台已布线并具备驱动与回放支持的组合。芯片还有其他资源，工作台不会自动启用。每块可选一块 SSD1306 和一路位置舵机。输入按 10 ms 实际采样帧消抖。任意组合还要满足载板列数、预留电流、RAM、供电与引脚约束。

| 板卡和原厂资料 | 键 / 逻辑 | 数字输入 | 指示灯 | PWM · SCL / SDA | 专用输入 | 工具和交付 |
|---|---|---|---|---|---|---|
| [STM32F103C8/CB](https://www.st.com/en/microcontrollers-microprocessors/stm32f103c8.html) | `f103` · 3.3 V | 最多 12，PA1–7、PB0/1/5/8–11 按功能分配 | PB12–15 | PA0 · PB6 / PB7 | 可选 HX711 四线全桥 | Arm GCC，原 SWD 流程 |
| [Arduino UNO R3](https://docs.arduino.cc/hardware/uno-rev3/) | `uno` · 5 V | D2–7、A0–3，接旋钮后最多 9 | D8/10/11/12 | D9 · A5 / A4 | A3，0–1023 | Arduino CLI，HEX |
| [Arduino Mega 2560 R3](https://docs.arduino.cc/hardware/mega-2560/) | `mega` · 5 V | D22–37 | D40–43 | D11 · D21 / D20 | A0，0–1023 | Arduino CLI，HEX |
| [Raspberry Pi Pico](https://www.raspberrypi.com/documentation/microcontrollers/pico-series.html) | `pico` · 3.3 V | GP0–11、GP14/15/18/19 | GP20/21/22/26 | GP16 · GP13 / GP12 | GP27，0–4095 | Pico SDK，CMake，Ninja，UF2 |
| [ESP32-C3-DevKitM-1](https://docs.espressif.com/projects/esp-dev-kits/en/latest/esp32c3/esp32-c3-devkitm-1/user_guide.html) | `c3` · 3.3 V | GPIO0/1/3/4，接舵机后最多 3 | GPIO5/6 | GPIO4 · GPIO10 / GPIO7 | 暂无模拟通道 | PlatformIO，四份分区镜像与清单 |

- 仅支持表中准确板型。UNO R4、Pico 2、其他 ESP32 变体和同名兼容板需重新核对。ESP32-C3 使用 4 MB DevKitM-1 配置，当前不启用无线、云端或音频。高速逻辑分析、运动闭环、自定义总线和没有驱动的模块需要扩展验证能力。
- 旋钮模型仅限同逻辑电源的线性 B10K，滑臂串联限流，程序从 `io_adc()` 读取原码。允许只接旋钮而没有数字输入。未验证真实 ADC 误差、电气噪声、端点校准和采样抖动。不能借旋钮模型认定其他模拟传感器已适配。
- 安装前对照原厂图和手头器件。5 V 方案的显示屏须自带稳压、双向逻辑转换和自动复位。只接模块标称的电源并不足以证明总线兼容。位置舵机另用经核对的独立电源并按图共地。灯需限流。具体接线、保护和预算以生成的两版材料与端子表为准。这里的 PCB 是实验转接载板，制板前仍需核对实际封装、间距与制造规则。

## 安装与自检

实测 Windows 11 x64 和 CPython 3.12 x64。先读[安装指南](INSTALL.md)。安装器在本地虚拟环境和默认 `%USERPROFILE%\.benchlab-tools` 内工作，不修改全局 PATH。先发现已有工具，只在指定板卡且明确传入 `--install` 时联网补齐缺项。

```powershell
.\install.cmd full
$py = ".\.venv\Scripts\python.exe"
& $py -X utf8 bench.py boards
& $py -I -X utf8 tools/setup_boards.py pico
& $py -I -X utf8 tools/setup_boards.py --install --test pico
& $py -X utf8 bench.py boards --test pico
```

最后一条会重做自检。若需一次配置所有支持平台，将安装命令末尾改为 `uno mega pico f103 c3`。首次下载需要网络、磁盘和时间，ESP32-C3 的框架首次构建尤其慢。仅做公式或无源实验时不用安装主控工具。

| 目标 | 受管路径已验证的组合 | 用途和官方来源 |
|---|---|---|
| 两款 AVR | Arduino CLI 1.2.0，Arduino AVR Boards 1.8.6，Node.js 24.15.0，AVR8js 0.21.2 | [CLI](https://github.com/arduino/arduino-cli/releases/tag/v1.2.0) 与 [AVR core](https://github.com/arduino/ArduinoCore-avr) 编译链接，[Node.js](https://nodejs.org/dist/v24.15.0/) 执行 [AVR8js](https://github.com/wokwi/avr8js) 指令回放。可复用已安装的 Arduino IDE 所带 CLI 和兼容核心 |
| Pico | Pico SDK 2.3.1、Arm GNU 14.3.Rel1、CMake 4.3.1、Ninja 1.13.1 | [SDK](https://github.com/raspberrypi/pico-sdk)、[Arm GNU Toolchain](https://developer.arm.com/downloads/-/arm-gnu-toolchain-downloads)、[CMake](https://github.com/Kitware/CMake/releases/tag/v4.3.1)、[Ninja](https://github.com/ninja-build/ninja/releases/tag/v1.13.1)。本配置不使用 TinyUSB |
| F103 | Arm GNU 14.3.Rel1 或原有兼容 Arm GCC | 与 Pico 共用编译程序。实机 SWD 另需 [STM32CubeProgrammer](https://www.st.com/en/development-tools/stm32cubeprog.html) 和驱动，安装包不含 |
| ESP32-C3 | PlatformIO Core 6.2.0、Espressif32 9.0.0、Arduino ESP32 4.0.0 | [PlatformIO Core](https://pypi.org/project/platformio/6.2.0/)、[Espressif32 平台](https://github.com/platformio/platform-espressif32/releases/tag/v9.0.0)、[板卡定义](https://docs.platformio.org/en/latest/boards/espressif32/esp32-c3-devkitm-1.html)。使用单独 Python 环境和核心目录，保留工具缓存 |
| Arm 与 RISC-V | Unicorn 2.1.4 | [Unicorn](https://www.unicorn-engine.org/) 执行指令。随 `full` 环境安装。AVR 另走 AVR8js |

直取的工具压缩包由安装器按固定 SHA-256 或 SHA-512 校验。Arduino 核心和 PlatformIO 依赖通过各自管理器安装，使用其上游包索引，未将所有间接包逐项锁定哈希。公司网络下先查代理、系统证书、磁盘。不要跳过校验。校验失败会保留已有工具，修复网络或只读缓存后重试。不完整目录先移到备份位置。安装进程退出后在环境页重新检测，工程和对话可继续使用。

### 自定义工具目录

全部用可信的绝对路径。变量仅对启动工作台的进程设置即可。不要指向下载的未知工程。

| 变量 | 期望值 |
|---|---|
| `BENCHLAB_TOOLS`、`BENCHLAB_MANAGED_ONLY=1` | 独立工具根目录，后者关闭常规系统路径发现。干净验收时也清除已有路径覆盖 |
| `BENCHLAB_ARCHIVES` | 可选只读缓存目录，文件名为完整小写摘要加 `.archive`。缓存仍需比对摘要 |
| `BENCHLAB_ARM_BIN`、`BENCHLAB_CMAKE`、`BENCHLAB_NINJA` | GNU 工具链 bin 目录，后两者为程序文件 |
| `BENCHLAB_PICO_SDK` 或 `PICO_SDK_PATH` | 包含 `pico_sdk_init.cmake` 的 SDK 根目录 |
| `BENCHLAB_ARDUINO_CLI`、`ARDUINO_DIRECTORIES_DATA` | 程序、含 `packages/arduino` 的板卡数据目录 |
| `BENCHLAB_NODE`、`BENCHLAB_AVR8JS` | Node 程序和含 `package.json` 的 AVR8js 目录 |
| `BENCHLAB_PIO`、`BENCHLAB_PIO_CORE` | PlatformIO 程序、含 platforms 和 packages 的核心目录 |

## 以需求为输入

保存 UTF-8 的 `needs.json`。整数为资源下限。优先复用 `prefer` 指定的板卡仍须满足硬约束。`unsupported` 列出缺少模型的必需能力，有值时保留研究路线，不强行输出声称合格的固件。选型先比硬约束，再看复用意愿、缺项、板卡和主要配件估价下限、可用内存。最终取舍由模型解释，完整材料估价在规划后计算。

```json
{"voltage":"3V3","inputs":15,"leds":2,"oled":true,"ram":24576}
```

```powershell
& $py -X utf8 bench.py boards --needs .\needs.json
& $py -X utf8 bench.py io-schema --target pico
& $py -X utf8 bench.py new --target pico --title "触点观察" --goal "记录触点变化" --equipment "3.3 V 屏" --budget 380 --level 挑战
```

`voltage` 仅取 `3V3` 或 `5V`。可选布尔项有 `servo`、`oled`、`pot`、`hx711` 和 `swd`。实际可用量还会扣除复用引脚和板宽、电流限制。返回的 `max_leds_for_inputs` 和 `max_inputs_for_leds` 只在保持其他条件时成立，不能把两项上限直接相加。需求对象限 8 KiB。新建工程后按[接口约定](OPEN_IO.md)填写 I/O 定义、应用和场景。

## 回放能证明什么

F103 从复位向量运行，模拟指定的 GPIO、定时器与显示接口。AVR、Pico 和 ESP32-C3 从交付固件中调用同一个控制周期函数，交叉检查 ELF、数据段和镜像，注入电平、模拟码及屏幕应答，观察滤波、状态、输出命令与显示数据。这里不执行新板卡的完整引导、板级寄存器初始化、真实外设和总线时序。屏幕逻辑缓冲与已传输像素分开显示，屏幕需要多拍才刷新完。

临时试跑可填 `100-500 800-900` 模拟两段断屏。新板卡可填 `100+30`，使第 100 ms 样本起的固件时钟额外推进 30 ms，不凭空补采样。场景 JSON 对应 `"outages":[[100,500],[800,900]]`、`"skips":[[100,30]]`。时刻都是名义采样轴的毫秒，10 ms 对齐，区间含首不含尾。单个额外延时取 10 的正整数倍，时钟按 32 位无符号毫秒回绕。每类最多 32 项。全程断屏 `offline:true` 不与局部区间合用。

## 文件和复核

- 交接包默认排除可执行镜像、模型对话和设备备份。收件人检查来源与内容后，在相同工作台版本重新构建。
- 对另外四种板卡，`bench.py firmware 003` 在项目 `exports` 生成最小 ZIP。`bench.py firmware 003 --check 包文件路径` 逐字节对照当前已验工程，不解压外来文件。编号换成真实项目编号。清单是内容核对依据，不提供身份签名。
- UNO 与 Mega 提供应用 HEX，Pico 提供 UF2。ESP32-C3 必须按 `flash.json` 区分引导、分区、OTA 初值与应用，不可将应用直接写入 0 地址。新平台没有开放设备写入。实机写入、读回和现场测量单独验收。
- `tools/preview.py` 用一次性工程构建公共教学演示。例如 `& $py -X utf8 tools/preview.py .\sample.html --board pico`。可改为 `uno` 或 `mega`。无需模型、摄像头或实体板，输出路径须为新文件。

实测方法与失败修复见[跨主控测试记录](MULTI_BOARD_TESTS.md)。
