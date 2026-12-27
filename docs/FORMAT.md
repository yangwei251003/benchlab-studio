# 电路定义、工程与验证记录

## 无需编程的入口

用「调整电路」表单修改受支持的设计。也可在「项目库 → 导入定义」选择自己的 UTF-8 JSON 文件。命令行运行 `bench.py schema` 查看约定，`bench.py validate examples/four-stage.json` 做静态预检。定义只描述数据，每种定义必须且只能出现规定字段。拒绝重复键、额外字段和把浮点数或布尔值当作整数。完整规则见 [spec.py](../lab/spec.py)。

## RC 低通

```json
{"version":1,"type":"rc","r":10000,"nf":100}
```

r 为 100–1000000 Ω，nf 为 1–10000 nF，使用非极性电容。验证以理想零初值单位阶跃为输入，步长 τ/100。四阶 Runge–Kutta 数值积分 501 点，与 1−exp(−t/τ) 比较，确认截止点和 63.2% 到达时间。未计入信号源内阻、元件容差和探头负载。

## 直流分压

```json
{"version":1,"type":"divider","mv":5000,"top":10000,"bottom":15000,"load":10000}
```

mv 为 100–5000 mV。top、bottom、load 单位 Ω，范围 1000–1000000。**load 为 0 表示不装负载、保持开路**。输入从 0 扫到额定值，101 点核对节点电流和戴维南等效。上例空载 3 V，有 10 kΩ 负载时是 1.875 V。分压点用于观察，不能把它当成稳压电源。

![带载与空载结果对照](images/loaded-result.png)

## STM32 控制实验

```json
{
  "version": 1,
  "type": "controller",
  "device": "STM32F103C8/CB",
  "input": {"kind":"button","pin":"PA0"},
  "outputs": [{"pin":"PB12","label":"指示","color":"red"}],
  "states": [
    {"label":"待机","on":[],"when":"pressed","value":30,"goto":1},
    {"label":"点亮","on":[0],"when":"released","value":30,"goto":0}
  ]
}
```

- 输入只选一个。`none` 搭配空字符串引脚，`button` 使用常开接地和内部上拉，`light` 使用光敏分压，`pot` 使用电位器。模拟输入限 PA0–PA7。按键与输出限 PA0–PA8、PB0、PB1、PB5–PB15，所有引脚互斥。实际开发板须再核对板载器件。
- 输出 1–5 路，颜色为 red、green 或 amber，选用低正向压降、适合低电流的 LED，每路独立串联 1 kΩ。高电平点亮。名字限 1–18 个字符。请按具体器件核对压降和限流。
- 状态 2–16 个。`on` 是点亮的输出下标，`goto` 为满足条件后的状态下标，两者从 0 开始。每个输出至少出现一次。从初态 0 出发须覆盖所有状态并回到 0。若有输入，至少一条条件必须使用它。
- `after` 等待 10–60000 ms。`pressed`、`released` 要求连续按下或松开 10–1000 ms。时间均为 10 ms 整数倍。`above`、`below` 分别为 ADC ≥ 或 ≤ 设定值，阈值 1–4094。含边界的测试向量最多 14000 帧。
- [四路五状态示例](../examples/four-stage.json) 采用 PA3 和 PB8、PA6、PB0、PB11，按 0 → 2 → 3 → 1 → 4 → 0 运行，输出掩码依次为 0、1、3、7、8、0。每位对应 outputs 的数组顺序。这个例子可用来检查跨端口映射与非顺序跳转。

软件夹具从编译镜像的复位向量执行，提供预期的 GPIO、时基、ADC 反馈，并用电路定义单独算出期望结果。逐帧检查状态、输入、输出、心跳和异常。时刻按模型步进，不代表真实 MCU 的执行周期、振荡器误差、电源波形或传感器特性。硬件范围参考 [STM32F103C8 数据手册](https://www.st.com/resource/en/datasheet/stm32f103c8.pdf) 与 [RM0008](https://www.st.com/resource/en/reference_manual/rm0008-stm32f101xx-stm32f102xx-stm32f103xx-stm32f105xx-and-stm32f107xx-advanced-armbased-32bit-mcus-stmicroelectronics.pdf)。

![四路状态与时序](images/four-stage-result.png)

## 开放式 I/O 工程

开放式主控目录中的 `project.json` 固定板型，`io.json` 定义通道与布置，`firmware/logic.c` 描述应用，`scenarios.json` 存放测试。旧 F103 工程兼容省略的板卡键，新平台要求选择和定义一致。其他平台不得套用原有 `circuit.json` 的 STM32 控制语法。生成驱动、接口、板图、材料规格或装配指南与定义不一致时阻止完整验证。参阅[协议与示例](OPEN_IO.md)和[目标板卡](BOARDS.md)。

## 文件与可信边界

| 位置 | 用途 | 修改方式 |
| --- | --- | --- |
| project.json、decision.json | 工程声明和选定方案 | 新建和选择时生成。后者仅本地保存 |
| circuit.json | 通用实验的定义 | 修改电路会生成新编号 |
| board.json、assembly.json、prices.json、bom.csv | 焊盘、走线、网络、模块、参考价格与规格 | 定义驱动的工程会逐项重算核对 |
| firmware/main.c、同级 .c 和 .h | 应用层源码 | 编辑器或工程对话。共享启动、链接脚本、生成的 pins.h 受保护 |
| design | 网络表、原理图 SVG、PCB 预览、焊盘表、嘉立创 epcb2 文件 | 由设计检查重建，必须另行做制造检查 |
| build | workflow.json、result.json、simulation.json、trace.csv 等 | 根据项目类型生成。手改结果会使校验失效 |
| build/receipt.json | 参与验证的输入及输出摘要 | 只表示一次本地软件检查，不能证明发布者身份 |
| checks.json | 附加量测范围 | 检查前定义。改变后要重跑 |
| data、backups、photos、revisions、exports | 现场资料、芯片备份、图片、版本、导出 | 仅本地保管，分享前逐份检查 |

编译入口只接收项目 firmware 目录直接下级的简单 .c 和 .h 文件。项目头使用双引号和文件名，另支持共享的 "bench.h" 和尖括号标准头 stdint.h、stdbool.h、stddef.h、stdarg.h、limits.h、float.h、stdalign.h、stdnoreturn.h。使用内置启动文件和链接脚本。自定义 F103 应用提供 `int main(void)`，保留开头 32 字节 SRAM 给心跳协议。不会执行包中自带的构建脚本。编译器本身没有沙箱，只编译你已审核且信任的代码。

通用研究工程与自定义 F103 工程可以从文档开始。夹具、三维视图和机械检查需按项目配套，不能继承另一台设备的结果。仓储车和 1-Wire 为独立项目类型，不使用上述通用控制器语法。

## 拓展量测

```json
[{"name":"参考电压","unit":"V","low":3.20,"high":3.40}]
```

将符合实际设计的附加条件写在 checks.json。合并内置项后至多 80 项，名称不重复，边界为有限数字，包含上下限。空表的检查项、单位和上下限均不得改动，只在末列填实际测量。CSV 使用 UTF-8，最大 64 KiB。导入通过只代表所给数值符合条件。

交接 ZIP 包含 SHA256.json。导入时限制大小、文件数、路径与可恢复的文件类型。接收方只恢复源输入，编译、照片、聊天、原厂手册、板内备份和现场状态不会随包恢复。清单校验无法替代对来源的审查。

## 任意模块的低压转接板

[三模块实例](../examples/module-carrier.json) 描述一个无源转接板。选用 3.3 V 接口的 STM32F103 核心板、温湿度和 OLED 模块作示范，模块型号和用电数字是设计假设。没有将裸芯片规格当作到货模块的额定值。请再核实 [SHT3x-DIS 资料](https://admin.sensirion.com/media/documents/213E6A3B/63A5A569/Datasheet_SHT3x_DIS.pdf)、[SSD1306 控制器资料](https://www.solomon-systech.com/product/ssd1306)、板卡厂商的接口定义、上拉与供电。示例没有包含通信固件。

- 顶层 version 为 1，type 为 harness，modules 为 2–5 个模块。每个模块都有 name、model、role、mv、ma、lo、hi、pins。短名须互异。lo、hi 是人民币单价区间。mv 采用 1800、2500、3000、3300、5000 mV 之一，所有模块一致。ma 为正整数毫安，供电端可用电流及所有负载之和上限各为 100 mA。此为工作台设计范围，不是板卡额定值。
- pins 是三元数组的列表。每行依次为实物丝印、网络名、方向。例如 ["PB6","SCL","bus"]。每块模块一个 GND/gnd 和一个 VCC/source 或 VCC/load。整板恰好一个 source。同名信号网络只允许一个 out 加至少一个 in，或全网为开漏 bus。不支持多电源、多电平、功率驱动及隔离设计。各模块每网一个落点。
- 最多 10 组网络。先排 GND、VCC，其余按网络名排序。面包板 A–E 对应模块顺序，自第 3 列起隔一列放一个网络。PCB 每列是一组独立通孔焊点，按参与端点从上往下编号，须独立引线连接，不能当作直插模块封装。
- 两版分别核对连接矩阵。测试向量逐端断开及桥接任意两网，比较受影响的端点对。build/trace.csv 在此类型记录故障种类、位置与变化数量。结果表明理想通断测试可观察到这些单故障，未证明能够唯一定位故障或覆盖任意多故障。
