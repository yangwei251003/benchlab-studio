# 新硬件的官方资料与证据

假设你只有一块板和一个传感器，想把采样结果记录下来。新建对话时给出板卡完整名称、版本、模块厂牌和接口，写清最终要测什么、记录多久、怎样导出以及可接受的误差。允许联网时，工作台可以查找公开原厂资料。没有确定的型号时，保留备选方案，先核对器材。

## 一份能复查的依据

| 阶段 | 实际工作 | 可以据此判断的事 |
|---|---|---|
| 查找 | 在本地匹配厂商目录、已缓存资料和[Arduino 库注册表](https://github.com/arduino/library-registry)。可直接提供官方文档 HTTPS 地址 | 候选链接可能失效。只靠命名规律生成的地址需要逐一取回核实 |
| 取回 | 只从允许的公开站点读取正文，保留首次请求的规范化地址、最终地址、UTC 时间、原文件和提取文字的 SHA-256 | 可以确定读到的文件版本及其后是否变化 |
| 核对 | 按页码、关键词和上下文检查引脚、电平、协议、初始化和异常条件。审查者可在已读片段定位原文 | 文字锚点能证明资料出现过该片段。解释、单位和适用的器件版本仍须核对 |
| 复用 | 项目验证和主审通过后，驱动及其适用条件另存入硬件库。后续使用时重新核对证据摘要 | 查阅过的资料会进入文档缓存。只有通过对应验收的硬件记录才可作为复用依据 |

例如用 [Arduino 官方板卡页](https://docs.arduino.cc/hardware/nano-33-iot/) 的引脚图核对接线，用[传感器厂商产品页](https://sensirion.com/products/catalog/SHT40) 的手册核对命令、数据编码和校验。要区分开发板端子、转接板丝印和原始芯片引脚。产品页中的下级链接仍要单独获取和复核。

### 资料边界

- 搜索按公开型号、型号族和类别检索。内置目录请求使用固定的官方地址，关键词匹配在本地完成。直接取回会将选定地址发给相应站点。不要向工作台提供带私有路径、会话、账户或签名参数的链接。
- 官方站点和代码仓库组织采用明确名单。GitHub 只接收允许组织的公开文档与源码文本，仓库源文本供阅读，不会加入编译或运行。不能从页面文字添加站点、执行程序或改变权限。
- 连网前先检查目标域和解析地址。直连和 HTTP CONNECT 代理都使用已检查的公开 IP，并按原域名验证 TLS 证书。重定向逐次核对，最多允许四次。不向站点附带登录态或代理凭据。网络阻止 IP 形式的 CONNECT 时可用其他受信来源，保留证书与域名检查。
- 单份文件最多 22 MiB，最多 620 页，提取文字最多 12 MiB。PDF 在受限子进程中用 [pypdf](https://pypdf.readthedocs.io/en/latest/user/extract-text.html) 提取，设定 80 秒和 640 MiB 上限。PDF 从第 1 页起计，封面和目录也占页。单页网页和源文本的偏移从 0 开始，行号对应提取文字。扫描件、旋转标签、引脚图和复杂表格可能缺字或错列，需要对照原文。
- 摘要用于检测内容变化，不提供厂商身份签名。原厂域名、组织名和项目关系应当匹配。板级驱动、引用资料、协议测试都无法代替实物、电气条件和时序测量。

## 资料接入复验

2026-12-27 在 Windows 11 上使用新目录联网检索。从产品页进入下级文档或从候选中选择原始文档，下载并定位关键词后，在禁止联网的实例中重新校验同一编号、原始摘要及原文片段。下表记录的是提取文字的首次命中页，含有目录或概述时还需继续核对后面章节。源代码文本按单页计。该检查不代表各模块的驱动或硬件都已验证。

| 核对对象 | 文档页数 | 定位示例 |
|---|---:|---|
| [Arduino Nano 33 IoT 引脚图](https://docs.arduino.cc/resources/pinouts/ABX00027-full-pinout.pdf) | 3 | `SDA`，第 1 页 |
| [Sensirion SHT4x 手册](https://sensirion.com/media/documents/33FD6951/6A7C10A0/HT_DS_Datasheet_SHT4x_V7.3.pdf) | 25 | `CRC`，第 1 页 |
| [TI INA226 手册](https://www.ti.com/lit/ds/symlink/ina226.pdf) | 41 | `calibration`，第 1 页 |
| [ST LSM6DSOX 寄存器定义](https://raw.githubusercontent.com/STMicroelectronics/lsm6dsox-pid/HEAD/lsm6dsox_reg.h) | 1 | `WHO_AM_I` |
| [Bosch BME280 寄存器定义](https://raw.githubusercontent.com/boschsensortec/BME280_SensorAPI/HEAD/bme280_defs.h) | 1 | `CHIP_ID` |
| [Analog Devices DS3231 手册](https://www.analog.com/media/en/technical-documentation/data-sheets/DS3231.pdf) | 20 | `Oscillator Stop Flag`，第 4 页 |
| [u-blox ZED-F9P 手册](https://content.u-blox.com/sites/default/files/documents/ZED-F9P-05B_DataSheet_UBXDOC-963802114-12824.pdf) | 27 | `UART`，第 3 页 |
| [OmniPreSense OPS243 产品说明](https://omnipresense.com/wp-content/uploads/2024/01/OPS243-Product-Brief_004-F.pdf) | 2 | `Doppler`，第 2 页 |

试验中 ST 的部分 PDF 链接未能正常返回，Bosch 的部分 PDF 限制文字提取。两家均另取了厂商公开寄存器定义。Analog Devices 的一次请求超时后，补充了对临时网络故障的有限重试，再从新目录运行，8 项均通过。官方链接会随版本变化，尤其是仓库默认分支。再次核对时请比对原文摘要。

## 遇到问题

| 现象 | 恢复办法 |
|---|---|
| 没有检索到相同型号 | 先确认型号后缀与硬件版本。使用官网产品页或引用的 PDF 直链，查询官方仓库的文档、数据格式说明或寄存器头文件 |
| 厂商页面返回拦截页、超时或链接失效 | 保留当前工作，改查同一厂商其他公开来源。官方仓库目录受限时，使用允许组织的公开原始文档地址 |
| 文档需要登录、加密、禁止提取文字或只有图片 | 换用可以合法阅读和定位的原厂 HTML、PDF 或公开开发者文档。缺少依据时保留未验证状态 |
| 工具报告摘要不一致 | 暂停复用，核对网址与证据编号。联网从官网刷新，保留旧引用。文档内容变化时会分配新编号，已签核的旧工程不会静默改用新文件 |
| 设备厂商站点不在名单 | 用户核对厂商身份、完整域名与所需访问范围后，可以只为本次启动设置下方环境变量。模型没有修改该名单的工具 |

## 本地维护

在 Windows PowerShell 的工作台目录执行。使用 `BENCHLAB_VENDOR_HOSTS` 时只填经过本人核实的完整域名，多个域用半角逗号分隔，不含协议、通配符、路径或端口。占位域名需要换成真实的厂商域名。环境变量只影响当前终端及其子进程，需在新工作台进程启动时生效。控制器目标和编译工具的信任范围单独管理。

```powershell
$env:BENCHLAB_VENDOR_HOSTS = 'docs.vendor.example'
.\start.cmd
```

下面的 Python 示例可以离线复核已有证据，也可在用户允许联网时从相同原厂地址取新版本。示例中的联网调用默认注释。请在已安装的工作台虚拟环境中运行。

```python
from lab.config import HOME
from lab.forge_store import source_index

docs = source_index(HOME, online=False)
for hit in docs.search("填写公开型号"):
    if hit["state"] == "cached":
        info = docs.verify(hit["id"])
        print(info["url"], info["sha256"])
        page = docs.read(info["id"], page=1, query="Register")
        print(page["page"], page["matched_pages"], page["text"][:120])
        # fresh = source_index(HOME, online=True).fetch(info["original_url"], refresh=True)
        # print(fresh["id"], fresh["sha256"])
```

原文和摘录留在个人工作区的 `manuals/factory-v1`，目录线索缓存一天。资料权利归对应权利人，发布项目时不要将本机缓存或厂商文档打进公开发行包。离线回归测试见 [test_forge_sources.py](../tests/test_forge_sources.py)。

### 对上实际安装的板包

从白名单内的原厂代码库读取板级定义时，优先采用与已装板包版本相符的发布标签。支持三段数字版本和带小写 `v` 前缀的同类标签。实际复核中，ArduinoCore-samd 的 [1.8.14 版 variant.h](https://raw.githubusercontent.com/arduino/ArduinoCore-samd/1.8.14/variants/mkrzero/variant.h) 与签名索引指向的已装板包内同路径文件逐字节一致。标签可以移动，仍应保存实际得到的内容和摘要。主分支可能领先于已安装的版本。
