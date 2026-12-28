# 来源、许可与公开前检查

源码发行版包含工作台、项目原创的示例与应用代码、自行绘制的图纸、测试截图、示例网格及装配视图。未打包解释器、Python 依赖、外部 CLI、板卡工具包与驱动、模型、原厂手册、用户照片或芯片备份。

项目原创软件按 [MIT 许可](LICENSE) 发布。第三方商标、手册、外部服务、硬件和专利权不随软件许可授予。下表供分发审查，二次打包时请另查具体版本、原生依赖和组合方式。

## 按功能核对

| 用途 | 本次组件 | 注意事项 |
| --- | --- | --- |
| 桌面 | PySide6 Essentials、shiboken6 6.12.1 | 本地发行元数据标示 LGPLv3 或 GPLv2/v3。另有商业安排。须核对 Qt 的具体模块、插件、字体和打包方式。[Qt for Python 许可](https://doc.qt.io/qtforpython-6/licenses.html) |
| 绘图与数据 | Markdown 3.7、NumPy 2.4.4、Shapely 2.1.2 | Markdown 和 Shapely 标示 BSD 三条款。NumPy 包含多种许可。轮子可能包含 GEOS 等原生组件，另核对随包声明。[Shapely](https://github.com/shapely/shapely/blob/main/LICENSE.txt) |
| PDF | pypdf 7.4.2、Qt | 桌面日常读取和导出路径使用 pypdf 与 Qt。[pypdf 许可](https://github.com/py-pdf/pypdf/blob/main/LICENSE) 为 BSD 三条款 |
| 验收专用 | pytest 8.3.4、PyMuPDF 1.28.2 | pytest 为 MIT。PyMuPDF 用于独立渲染比对，属于 AGPL 或另购商业许可。只在开发环境安装。[PyMuPDF 说明](https://pymupdf.readthedocs.io/en/latest/about.html) |
| ARM 与 RISC-V 指令回放 | Unicorn 2.1.4 | Python 绑定的包元数据列 BSD，不能据此认定原生引擎也用 BSD。需单独检查 [Unicorn 引擎许可](https://github.com/unicorn-engine/unicorn/blob/master/COPYING) 及其 GPLv2 相关义务。未在源码包分发该引擎 |
| 三维与采集 | ModernGL 5.12.0、glcontext 3.3.0、sounddevice 0.5.6、pygrabber 0.2、comtypes 1.5.1、pySerial 3.5、OpenCV 4.13.0.92 | 主要为 MIT、BSD 与 Apache。尤其注意音频库、编解码和 [OpenCV 包内第三方组件](https://pypi.org/project/opencv-python/) |
| 外部助手 | [MCP Python SDK](https://github.com/modelcontextprotocol/python-sdk) 1.30.0 | SDK 元数据为 MIT。其传递依赖还包括 BSD、MPL、PSF 和 Apache 等许可。参见下方完整清单 |
| 资产生成工具 | art 下的 Blender Python 脚本 | 桌面运行无需 Blender。脚本与图像分开审核，相关脚本如随 Blender 分发须遵守 [Blender Python API 许可说明](https://www.blender.org/about/license/)。本轮未重新生成 Blender 场景 |

清单按实际安装分组。版本与依赖名称以 [基础](requirements-core.txt)、[实验](requirements-lab.txt)、[验收](requirements.txt)、[外部接口](requirements-mcp.txt) 和[环境元数据快照](docs/dependencies.tsv)为准。元数据只能用于排查，原生库与字体须检查对应包的 LICENSE、NOTICE、COPYING 和发行说明。完整源码版没有独立二进制分发或再授权第三方依赖。

ST 的编译工具、调试器、嘉立创 EDA 专业版、Codex 和驱动由使用者从[官方来源](docs/INSTALL.md)独立取得，按各厂商条件使用。图标和样例的产品名只用于识别接口，未声明有关厂商提供背书。

## 板卡与交付文件

`firmware/ports` 下为本项目编写的适配代码。工具链、框架以及运行时由使用者独立取得，下载来源及所测版本见[工具清单](docs/BOARDS.md)。AVR 回放通过独立的 Node 进程调用 [AVR8js](https://github.com/wokwi/avr8js)。网页仅含试验数据、插画与展示代码，不包含模拟器、编译器或目标板镜像。

再分发自行生成的 HEX、UF2、BIN 等镜像前需复核所链接的程序和库，包括 [Arduino AVR Core](https://github.com/arduino/ArduinoCore-avr)、[Pico SDK](https://github.com/raspberrypi/pico-sdk)、[PlatformIO Espressif32](https://github.com/platformio/platform-espressif32/releases/tag/v9.0.0) 所选框架、启动代码、预构建固件和工具链运行库。保留适用的版权与许可文本，并履行相应源码或重新链接等要求。源码发行版不含这些生成的镜像。

[实验灵感](docs/MULTI_BOARD_TESTS.md) 只用于构思任务，未引入外部项目的代码、图纸或照片。

## 原厂资料、开放硬件与测试夹具

- 工作台源代码与原创的 `firmware/forge` 端口实现随仓库许可发布。生成固件可能包含核心库、运行时、[Arduino SD](https://github.com/arduino-libraries/SD) 及其它上游对象。分发用户工程、固件或包含运行时的安装包前，逐项核对所选版本的许可、归属、源代码和重新链接等义务。
- 联网适配器调用用户本地的 [Arduino CLI](https://github.com/arduino/arduino-cli) 和[官方包索引](https://downloads.arduino.cc/packages/package_index.tar.bz2)。[Lupa 2.9](https://pypi.org/project/lupa/2.9/) 的包元数据为 MIT，运行环境使用 [Lua 5.4](https://www.lua.org/license.html)。另见 [Node.js](https://github.com/nodejs/node/blob/main/LICENSE) 与 [AVR8js](https://github.com/wokwi/avr8js) 的发行许可。源码包不打入上述第三方安装件、编译器或虚拟环境。
- 公开交互样本来自 `tools/forge_showcase.py` 的虚拟端点与软件执行记录，源码可复现。第三方项目仅作为公开需求参考。厂商手册、用户工程、真实对话和运行缓存不进入公开仓库。资料页的引用应保持必要且简短，实际使用者按厂商条款取得原件。

## 协作工坊与采样器件

工位、角色与城市背景由项目中的 Qt 绘制程序生成。网页回放使用项目绘制的图层及系统字体，不分发字体文件。功能截图来自本地的软件演练，未嵌入登录信息或聊天正文。

桥式输入接口参考 [AVIA Semiconductor HX711 数据手册](https://cdn.sparkfun.com/datasheets/Sensors/ForceFlex/hx711_english.pdf) 的串行时序与量程定义。源包不分发手册、厂商库或外部商品图。购买的模块仍须按其实际电路核对供电、电平、增益和采样率。

## 发布检查表

- 复核源码来源、每个设计和外部素材的许可、授权人及署名。确认 MIT 的适用范围。若分发原生库或合并发布，重新确认组合许可、相应源码、通知、替换或重新链接的要求。
- 从干净版本导出。核对暂存清单、文档链接、测试结果、二进制元数据和截图。对所有外发文件再人工检查一次。不得从个人目录直接打包。
- 验证目标仓库、可见性、账号和本次发布授权。硬件设计另行获得明确公开授权。未完成核查前仅作本地候选，禁止将示例写作已验证实物。
