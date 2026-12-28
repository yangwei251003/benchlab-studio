"""Trusted board descriptions. A project selects a key, never a build command.

The electrical, UI and build layers all consume this same table. Counts describe
the tested carrier and driver, not the manufacturer's total GPIO count.
"""
from __future__ import annotations

from dataclasses import dataclass
import json
from pathlib import Path


@dataclass(frozen=True)
class Board:
    key: str
    name: str
    short: str
    chip: str
    backend: str
    tool: str
    cpu: str
    clock: str
    volts: str
    rail_pin: str
    pins: tuple[str, ...]
    lamps: tuple[str, ...]
    pwm: str
    scl: str
    sda: str
    flash: int
    sram: int
    price: tuple[int, int]
    source: str
    fit: str
    boot: str
    fqbn: str = ""
    bridge: bool = False
    knob: str = ""

    @property
    def adc_max(self):
        if not self.knob:return 0
        return 1023 if self.backend == "avr" else 4095

    def digital_limit(self, *, pot=False, servo=False):
        return self.maximum - int(pot and self.knob in self.pins) - int(servo and self.pwm in self.pins)

    @property
    def rail(self):
        return "5V" if self.volts == "5 V" else "3V3"

    @property
    def maximum(self):
        return min(12 if self.bridge else 16, len(self.pins))

    @property
    def legacy(self):
        return self.key == "f103"

    @property
    def sim(self):
        return "ARM 仿真" if self.legacy else self.cpu + " 逻辑回放"

    @property
    def deliverable(self):
        return {"pico":"app.uf2","pio":"flash.json","avr":"app.hex","stm32":"app.bin"}[self.backend]

    @property
    def oled(self):
        return ("SSD1306 128×64，0x3C，限带双向电平转换、稳压和自动复位的 5 V 兼容版"
                if self.rail == "5V" else "SSD1306 128×64，0x3C，3.3 V 上拉")

    @property
    def boundary(self):
        if self.legacy:
            return "从复位运行 ARM 固件，模拟选定的 GPIO、定时器和显示总线。"
        return (f"从 {self.cpu} 交付固件进入同一周期函数，注入引脚电平、选配的采样码和显示应答，"
                "核查极性、滤波、输出命令和屏幕数据。未仿真启动、板级引脚寄存器、总线时序或真实外设。")

    def number(self, pin):
        if not pin or pin not in (*self.pins, *self.lamps, self.pwm, self.scl, self.sda, self.knob):
            raise ValueError(f"{pin} 不是 {self.short} 的可用引脚。")
        if self.legacy:
            return (16 if pin[1] == "B" else 0) + int(pin[2:])
        if pin.startswith("A"):
            return int(pin[1:]) + (54 if self.key == "mega" else 14)
        return int(pin.removeprefix("GPIO").removeprefix("GP").removeprefix("D"))


def _pins(prefix, ns):
    return tuple(f"{prefix}{n}" for n in ns)


F103 = Board("f103", "STM32F103C8/CB", "STM32F103", "STM32F103C8/CB",
             "stm32", "Arm GCC", "Cortex-M3", "8 MHz HSI", "3.3 V", "3V3",
             _pins("PA", range(1, 8)) + _pins("PB", (0, 1, 5, 8, 9, 10, 11)),
             _pins("PB", range(12, 16)), "PA0", "PB6", "PB7", 65536, 20480, (12, 32),
             "https://www.st.com/en/microcontrollers-microprocessors/stm32f103c8.html",
             "已有 SWD / ST-Link、需读回心跳或 HX711。下载另需探针。",
             "ST-Link · SWD。只在目标、接线、供电和备份均已核对后使用。", bridge=True)
UNO = Board("uno", "Arduino UNO R3", "UNO R3", "ATmega328P", "avr", "Arduino CLI",
            "AVR8", "16 MHz", "5 V", "5V",
            _pins("D", range(2, 8)) + _pins("A", range(4)),
            _pins("D", (8, 10, 11, 12)), "D9", "A5", "A4", 32256, 2048, (22, 58),
            "https://docs.arduino.cc/hardware/uno-rev3/",
            "紧凑 5 V 数字系统、入门教学。SRAM 仅 2 KiB，避免大数组，不含 UNO R4。",
            "USB · UNO R3 引导程序，保留 D0、D1 与板载灯 D13。", "arduino:avr:uno", knob="A3")
MEGA = Board("mega", "Arduino Mega 2560 R3", "Mega 2560", "ATmega2560", "avr", "Arduino CLI",
             "AVR8", "16 MHz", "5 V", "5V", _pins("D", range(22, 38)),
             _pins("D", range(40, 44)), "D11", "D21", "D20", 253952, 8192, (49, 115),
             "https://docs.arduino.cc/hardware/mega-2560/",
             "多路 5 V 数字通道、需更大的 AVR 存储或沿用 Mega 教具。",
             "USB · Mega 2560 引导程序，保留 D0、D1 与板载灯 D13。", "arduino:avr:mega:cpu=atmega2560", knob="A0")
PICO = Board("pico", "Raspberry Pi Pico", "Pico", "RP2040", "pico", "Pico SDK + CMake",
             "Cortex-M0+", "125 MHz", "3.3 V", "3V3(OUT)",
             _pins("GP", (*range(12), 14, 15, 18, 19)), _pins("GP", (20, 21, 22, 26)),
             "GP16", "GP13", "GP12", 2*1024*1024, 264*1024, (20, 46),
             "https://www.raspberrypi.com/documentation/microcontrollers/pico-series.html",
             "3.3 V 多路采集、历史缓冲和 32 位计算，使用原版 Pico。非 Pico 2 或无线板。",
             "USB · 仅原版 Pico，核对板型后可使用 BOOTSEL 与 UF2。保留 SWD。", knob="GP27")

C3 = Board("c3", "ESP32-C3-DevKitM-1", "ESP32-C3", "ESP32-C3", "pio", "PlatformIO",
           "RV32IMC", "160 MHz", "3.3 V", "3V3", _pins("GPIO", (0,1,3,4)),
           _pins("GPIO", (5,6)), "GPIO4", "GPIO10", "GPIO7", 0x140000, 320*1024, (26, 55),
           "https://docs.espressif.com/projects/esp-dev-kits/en/latest/esp32c3/esp32-c3-devkitm-1/user_guide.html",
           "紧凑 3.3 V 控制器。4 路输入或 3 路加舵机，最多两灯。仅本地逻辑，不启用无线功能。",
           "保留 USB、UART 和启动配置脚。仅限 4 MB DevKitM-1。固件含分区，禁止将应用镜像直接写入 0 地址。")

BOARDS = {b.key: b for b in (F103, UNO, MEGA, PICO, C3)}


def board(key):
    if not isinstance(key, str) or key not in BOARDS:
        raise ValueError("不支持的主控。自动构建仅限 " + " / ".join(BOARDS) + "，其余请先研究选型。")
    return BOARDS[key]


def profile(spec):
    return board(spec.get("target", "f103"))


def project_board(folder):
    """Reject contradictory or unknown manifests before compilation/device access."""
    root = Path(folder)
    def read(name):
        p = root / name
        if not p.is_file():
            return {}
        if p.resolve() != p.absolute() or p.stat().st_size > 1_048_576:
            raise ValueError("主控定义路径或大小无效。")
        data = json.loads(p.read_text(encoding="utf-8-sig"))
        if not isinstance(data, dict):
            raise ValueError("主控定义格式不正确。")
        return data
    info = read("project.json")
    if info.get("kind")=="forge" or (root/"forge.json").exists():
        raise ValueError("新硬件工程使用独立编译与端口台架，禁止进入 SWD 写入流程。")
    key = info.get("board", "f103")
    b = board(key)
    if info and (str(info.get("target", "")).replace(" ", "") != b.name.replace(" ", "")
                 or (not b.legacy and info.get("kind") != "generic")):
        raise ValueError("工程目标与主控记录不符，已阻止编译及设备操作。请核对选型或恢复工程。")
    if (root / "io.json").is_file() and profile(read("io.json")) != b:
        raise ValueError("接线与工程选择了不同的主控。请恢复原方案或重新规划接线。")
    if info.get("kind") == "generic":
        choice = read("decision.json").get("chosen", {})
        if not isinstance(choice, dict) or choice.get("target", key) != key:
            raise ValueError("选型与工程主控不符。请恢复原设计。")
    return b


def bind(spec, b):
    """A model may omit the target. Only the user-approved choice can supply it."""
    if not isinstance(spec, dict):
        raise ValueError("需提供 I/O 定义对象。")
    if spec.get("target", b.key) != b.key:
        raise ValueError(f"本工程锁定 {b.name}，不可更改主控。请另建方案。")
    return dict(spec) if b.legacy else dict(spec, target=b.key)


def limits(b):
    return (f"{b.name} / {b.chip}，{b.tool}，{b.volts}，1–{b.maximum} 路输入，最多 {len(b.lamps)} 灯，"
            f"可选一路 {b.pwm} 舵机、{b.oled}。"
            + (f"有舵机时仅 {b.maximum-1} 路输入。" if b.pwm in b.pins else "")
            + ("支持一路 HX711。" if b.bridge else "无 HX711。")
            + (f"可选 1 路 B10K 旋钮 {b.knob}，原码 0–{b.adc_max}，选配后可接 0–{b.digital_limit(pot=True)} 路数字输入。" if b.knob else "")
            + "载板总列数 2 + 3×数字输入 + 4×LED + 4×屏 + 3×舵机 + 6×全桥 + 4×旋钮 ≤ 63。"
            + ("AVR 的 int/unsigned 为 16 位，掩码及乘法用 uint32_t、UL，保留栈余量。" if b.backend == "avr" else "")
            + ("" if b.legacy else '时钟正常每拍 10 ms。可选场景字段 skips 如 [[100,30]]，使场景第100 ms起传给控制器的 now 额外增加30 ms（32位回绕），不补采样，按键滤波仍按真实样本数。仿真刻度与步长不受影响。')
            + b.boundary)
