# 新板卡的官方工具链

当工程需要新板子时，接入流程先查官方发布的板卡定义。工作台只让模型选择已取得的板卡标识、版本和接口。包地址、编译命令、编译选项和依赖目录由本地适配器决定。编译完成后还需检查实际加载的程序和设备行为。

## 工具能做什么

这个适配器目前运行在 Windows x64，使用 [Arduino CLI 1.2.0](https://github.com/arduino/arduino-cli/releases/tag/v1.2.0) 和 [Arduino 官方索引](https://downloads.arduino.cc/packages/package_index.tar.bz2)。它识别由 Arduino 发布、未弃用、可取得对应 Windows 工具的 Arm GNU 核心和经典 AVR 核心（`arduino:avr`）。`arduino:megaavr` 暂不在本适配器范围内。使用其它厂商索引或其它编译器的目标需要单独开发可信适配器。原先的固定板型流程见[主控与工具](BOARDS.md)。

| 阶段 | 成果 | 仍待检查 |
|---|---|---|
| 发现平台 | 索引中的平台、版本和板卡名 | 还没有完整板卡 ID 时不能开工 |
| 发现板卡 | 从官方核心归档的 `boards.txt` 读取完整 FQBN、变体和可用资源 | 不能据此推断外设电平、布线或驱动已可用 |
| 安装 | 在独立目录取得编译器、核心、所需库及各自版本与摘要 | 需要用当前工程实际构建 |
| 编译 | 生成 `firmware.elf`、`firmware.bin`，核对实际板型、核心、镜像大小与摘要 | 另行核对 ELF 的实际装载段、指令回放、协议与用例 |
| 软件验收 | 只对通过检查的板型、驱动、接口和版本记录结果 | 真板启动、电气行为、读写时序和长期稳定性仍待测量 |

发现一个新平台不代表能够自动接入该平台下的每种板。需要已支持的固件接口、准确的资源上限、可核验的映像格式和可执行的 CPU 模型。无法确认时会保留失败原因。不会将未知器件换成按钮或对目标设备执行写入。

## 环境与可信来源

先按[安装文档](INSTALL.md)准备好完整桌面环境。首次获取工具需要联网，后续已安装的版本可离线重编。默认写入 `%USERPROFILE%\.benchlab-tools\forge`。可在启动前用 `BENCHLAB_TOOLS` 设置独立、可写、可靠的本地绝对目录。请留出数 GiB 空间，工具压缩包解压后体积会增大。需要 Windows 自带的 curl 和可用的系统证书。安装不修改全局 PATH、个人 Arduino 配置、开发板选项和草图目录。

1. 使用经过固定 SHA-256 校验的 CLI。首次联网取得官方索引，联网使用时每天最多例行刷新一次。只在 CLI 验证对应索引签名成功、内容保持一致后读取平台元数据。索引缓存被更改时不会放行。
2. 只接受 [Arduino 包索引](https://docs.arduino.cc/arduino-cli/package_index_json-specification/)中的官方发布者和指定分发域名。依赖按操作系统与版本解析，通过 HTTPS 下载并逐包比对 SHA-256。中断或校验失败的下载不会替换可用归档。安装使用 [core install](https://arduino.github.io/arduino-cli/1.2/commands/arduino-cli_core_install/)，跳过可选安装脚本与设备驱动。已安装的其它版本默认保留。
3. 通过板级核心使用编译所需的总线库。可选 [Arduino SD 1.3.0](https://github.com/arduino-libraries/SD) 和 [RTCZero 1.6.0](https://github.com/arduino-libraries/RTCZero) 由适配器按固定版本与摘要提取。RTCZero 只适用于兼容的 SAMD 板。可选库需要上层固件接口显式启用，下载成功也不能推断所有板均可使用。
4. 模型只提交应用和驱动正文。经接口审查后，由工作台生成固定文件集合。每次在新目录[编译](https://arduino.github.io/arduino-cli/1.2/commands/arduino-cli_compile/)，校验目标身份和产物。进程内可缓存已编译的官方核心，最多三份、共 40 MiB。板型、工具目录或依赖摘要变化时不复用。项目代码、驱动和外设库每次重新编译。Arm 板卡配置缺少容量时，会尝试读取受信任链接脚本的明确容量。扣除已知引导区后再次约束应用大小。保留用于回放的 ELF 符号，移除调试路径。按核心实际的 BIN 转换选项记录节选择，避免混淆带引导程序的其它输出。
5. 外部工具、第三方核心与库各自适用上游许可，未随仓库打包。工具目录与操作系统属于信任边界。请勿从他人的工程直接复制预安装工具或编译器。校验包和板级定义不能证明本地机器的所有文件未遭篡改。

## 已跑过的交叉编译

### Arm Cortex-M

在 Windows 11 x64 上，使用三个独立的 Cortex-M 目标做过工具适配层的实编。测试输入使用工作台生成的固定接口、简单的 GPIO 驱动与应用，并开启八组接口的构建选项。三个目标的 ELF 入口与对应 BIN 装载字节均核验成功。这是构建和加载检查，不能推断八组接口的外设协议都已经验证。

| 官方开发板 | 完整 FQBN | 核心 | 验收时核对的差异 |
|---|---|---|---|
| [Nano 33 IoT](https://docs.arduino.cc/hardware/nano-33-iot/) | `arduino:samd:nano_33_iot` | SAMD 1.8.14 | 核心声明 256 KiB Flash，链接脚本另保留 8 KiB 引导区 |
| [Due](https://docs.arduino.cc/hardware/due/) | `arduino:sam:arduino_due_x_dbg` | SAM 1.6.12 | 从链接脚本取得 96 KiB RAM，未重复相加别名地址 |
| [UNO R4 Minima](https://docs.arduino.cc/hardware/uno-r4-minima/) | `arduino:renesas_uno:minima` | Renesas UNO 1.6.0 | BIN 仅选择 `.text` 与 `.data`，不能按完整 ELF 逐文件比较 |

### 经典 AVR

输入 `avr` 可列出经典 Arduino AVR 板，也可直接查芯片名或完整 FQBN。默认处理器、时钟和变体来自 [Arduino 板卡定义](https://raw.githubusercontent.com/arduino/ArduinoCore-avr/1.8.8/boards.txt)。有[处理器菜单](https://docs.arduino.cc/arduino-cli/platform-specification/#custom-board-options)时，适配器读取第一项，以不带选项的 FQBN 调用编译器，再核对实际 MCU、时钟、容量、C/C++ 及链接参数。当前不接受额外选项。旧引导程序版 Nano、其它处理器或晶振配置需要单独核实。

`flash` 表示官方板卡允许应用使用的字节数。`physical_flash` 是芯片总容量。安装后，适配器从当前 AVR GCC 的芯片头文件编译出存储区常量，补齐缺失的 SRAM 容量并核对芯片物理范围，整个过程不运行目标程序。记录中的 `ram_start` 为 AVR 数据空间内 SRAM 的起始地址，`clock_hz` 为 CPU 频率。

[官方构建规则](https://raw.githubusercontent.com/arduino/ArduinoCore-avr/1.8.8/platform.txt)会生成不同用途的文件。工作台只取应用 `Main.ino.hex`，按 [Intel HEX 记录格式](https://onlinedocs.microchip.com/oxy/GUID-4DC87671-9D8E-428A-ADFE-98D694F9F089-en-US-5/GUID-DF9E479D-6BA8-49E3-A2A5-997BBA49D34D.html)核验长度、校验和、扩展地址和结束标记，拒绝空洞、重叠和越界。再独立解析 AVR ELF 的程序头，按 Flash 装载地址逐字节比对。交付的 `firmware.bin` 从地址 0 开始，不含引导程序或 EEPROM。用于软件检查的 `firmware.elf` 也移除了 EEPROM 节。`hex_sha256` 指原始应用 HEX 的摘要，重新排版的 HEX 内容相同时文件摘要仍可能不同。

在全新工具根安装 Arduino AVR Boards 1.8.8、AVR GCC 7.3.0-atmel3.6.1-arduino7，索引对应的归档返回 27 个板卡标识。以下四个目标使用同一份含 Wire、Serial 和 EEPROM 初值的草图交叉编译，核验了 EEPROM 排除与 ELF 装载地址。表中各项容量以字节计。没有向实物写入数据。

| FQBN | 实际 MCU | 应用上限 | SRAM | 本次应用镜像 | 静态 SRAM |
|---|---|---:|---:|---:|---:|
| `arduino:avr:leonardo` | ATmega32U4 | 28,672 | 2,560 | 5,872 | 381 |
| `arduino:avr:nano` | ATmega328P | 30,720 | 2,048 | 3,802 | 416 |
| `arduino:avr:mega` | ATmega2560 | 253,952 | 8,192 | 4,548 | 416 |
| `arduino:avr:uno` | ATmega328P | 32,256 | 2,048 | 3,802 | 416 |

另在 Mega 2560 上实编 141,614 字节的程序映像，跨过 64 KiB 和 128 KiB 边界。由 HEX 解出的结果与 AVR GNU objcopy 从 ELF 提取的 `.text` 和 `.data` 相同。能发现开发板或生成镜像不保证已支持完整指令回放、外设行为或实物运行。

## 诊断和恢复

| 现象 | 继续方式 |
|---|---|
| 只显示平台 | 输入准确的板名或核心架构，例如 `Nano 33 IoT`、`samd`。首次会取得对应核心归档以读取完整 FQBN |
| 第一次安装较慢 | 大型编译器需要下载及解压。可以取消，已通过检查的包会保留。并发工程使用同一工具根时依次安装和编译 |
| Windows 暂时占用了核心库 | 碰到 `core.a` 占用时会自动换一个干净的短路径降低并发重试一次。仍不通过时检查目录写权限和其它程序的占用，稍后重试，无须关闭安全软件 |
| 下载或签名校验失败 | 检查网络、代理、系统证书、磁盘与可信只读缓存。保留原工具目录，必要时换一个干净的 `BENCHLAB_TOOLS` 后重试。不要跳过校验 |
| Windows 报标准头文件不存在 | 适配器会尝试短路径及当前 GCC 对应指令集的头文件。仍然失败时，将工具目录设为更短的本地路径，重启工作台后继续原工程 |
| 已装其它核心版本 | 复用原版本，或在新的独立工具根安装指定版本，避免破坏已有工程 |
| 声明板型不符、镜像缺失、回放失败 | 先核实完整 FQBN、开发板修订版、核心版本和支持接口。已有源码和通过记录可用于排错，不能凭编译成功将设备标为通过 |

## 维护者复查

在工程根目录运行以下离线测试。它使用临时目录校验模拟的未来平台、版本筛选、归档损坏、签名回执、输入限制、链接脚本容量、代码节选择、处理器菜单、HEX 扩展地址、ELF 装载字节与失败回滚。

```powershell
.\.venv\Scripts\python.exe -X utf8 -m pytest tests/test_forge_sdk.py -q
```

若已取得本机联网安装许可，可从临时的全新工具根开始。下列示例会实际下载板级工具，不触碰设备。只设置当前 PowerShell 进程的工具目录，关闭此终端即可恢复原先的环境。

```powershell
$env:BENCHLAB_TOOLS = Join-Path $env:TEMP ("bl-sdk-" + [guid]::NewGuid().ToString("N").Substring(0,8))
$py = ".\.venv\Scripts\python.exe"
& $py -X utf8 -c "from lab.forge_sdk import discover; print(discover('Nano 33 IoT'))"
& $py -X utf8 -c "from lab.forge_sdk import ensure; print(ensure('arduino:samd:nano_33_iot', libs=('SD',)))"
& $py -X utf8 -c "from lab.forge_sdk import discover; print(discover('samd',online=False))"
```

在已有工具的目录运行可选的离线实编测试。它生成新的临时程序，检查核心、资源、ELF、BIN 一致性和错误固件拦截。环境变量支持逗号分隔的多个完整板卡标识。指定了缺少的工具时，测试会明确失败。

```powershell
$env:BENCHLAB_TEST_FORGE_SDK = "arduino:samd:nano_33_iot"
& $py -X utf8 -m pytest tests/test_forge_sdk.py -q
```

若要单独复查 AVR，可在上面设置了 `$py` 和工具根的终端运行下列命令。首条命令需要联网安装官方核心，测试阶段使用本机缓存。

```powershell
& $py -X utf8 -c "from lab.forge_sdk import ensure; print(ensure('arduino:avr:leonardo'))"
$env:BENCHLAB_TEST_FORGE_SDK = "arduino:avr:leonardo,arduino:avr:nano,arduino:avr:mega,arduino:avr:uno"
& $py -X utf8 -m pytest tests/test_forge_sdk.py -q
```

安装和发现仅作环境检查。回到同一终端启动工作台，实际编译、回放并查验工程记录。
