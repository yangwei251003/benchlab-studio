"""Closed build recipe, open device logic. No build flags or paths come from a model."""
from __future__ import annotations

import hashlib
from pathlib import Path
import re

from .config import BASE

BSP = BASE / "firmware" / "forge"
BUSES = ("i2c", "spi", "usb", "uart", "sd", "gpio", "adc", "pwm")
SKETCH = ("Main.ino", "bench.h", "bench.cpp", "drivers.h", "app.h")
ABI = "bench-port-v1"

PORTS = {
    "wireBegin": "i2c", "i2c": "i2c", "serialBegin": "serial",
    "serialRead": "serial", "serialWrite": "serial", "spiBegin": "spi",
    "transfer": "spi", "mode": "gpio", "read": "gpio", "write": "gpio",
    "adc": "adc", "pwm": "pwm", "sdMount": "sd", "sdAppend": "sd",
    "sdRead": "sd", "sdSize": "sd",
}

_DOC = """接口版本 bench-port-v1。C++11，标准整数、size_t、math.h、stdio.h、stdlib.h、string.h 已包含。
""" + "namespace B"+(BSP/"bench.h").read_text(encoding="utf8").split("namespace B",1)[1] + """
硬件只允许直接 B::函数(...)，板卡初始化包含在这些函数中。Serial 端口 0=Serial（原生 USB 或 USB 转串口，usb 特性；UNO R3 与 D0/D1 共用），1=硬件 Serial1（uart 特性，必须板上支持），读非阻塞，读写返回实际字节数或 -1；每次至多 2048 B。
wireBegin 后 i2c 为原始字节，tx/rx分别≤32 B；都非空时写后 repeated start 读；不带 tx 用 nullptr,0。
SPI 先 spiBegin，再 transfer 一次拉低 CS、MSB first 全双工、释放 CS，rx 可空。文件名限根目录 8.3 大写英数_-，无斜杠；sdMount(-1) 仅在 SDCARD_SS_PIN 已定义的平台用；成功 sdAppend 返回写入字节数，每次同步关闭，sdRead 返回读取字节数。-1 表示失败。SD 库 flush 无确认，关键数据按需读回；不保证耐掉电。GPIO/ADC/PWM 传 Arduino 数字脚号，不直接使用 A0/D1 等板宏。
app.h 提供 void appBegin(uint32_t now) 和 void appTick(uint32_t now)，now 为 millis()，Tick 第一次在一个 period 后，调度晚时跳过过期拍而不补。用 uint32_t(now-then) 处理回绕。避免阻塞。全局对象只能零初始化或常量初始化，禁止依赖构造、动态内存、STL、文件系统、宏、预处理、内联汇编、指令、寄存器、Arduino 全局对象、隐式声明和模拟器特判。禁止 using namespace、extern 和 __ 开头的名称，直接写命名空间限定符。勿调用跨文件未定义符号。浮点格式化常不可用，请优先定点与有界缓冲区。"""
GUIDE = _DOC + """
经典 AVR 上指针与 int 都是 16 位，注意高字节位移和算式提升，用明确的 uint32_t、UL、对应的 long 格式符。只支持普通 SRAM，控制字符串、栈与静态 RAM 占用，给中断和硬件库留足空间。"""

_BAD = re.compile(
    r"\b(?:asm|__\w+|_Pragma|attribute|namespace\s+B|using\s+namespace|extern|volatile\s+asm|"
    r"new|delete|typeid|reinterpret_cast|throw|try|catch|malloc|calloc|realloc|free|"
    r"fopen|fwrite|fread|popen|printf|puts|system|exit|exec\w*|getenv|"
    r"delay|millis|micros|digitalWrite|pinMode|analogWrite|setup|loop|Serial\d*|Wire|SPI|SD|bl_\w+|BL_\w+)\b"
)
_TOKENS = re.compile(r'//[^\r\n]*|/\*[\s\S]*?\*/|"(?:\\[^\r\n]|[^"\\\r\n])*"|\'(?:\\[^\r\n]|[^\'\\\r\n])*\'')


def digest(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def config(spec):
    if not isinstance(spec, dict):
        raise ValueError("缺少板卡与接口配置")
    features, period = spec.get("features"), spec.get("period")
    if (not isinstance(features, list) or not features or
            any(b not in BUSES for b in features) or len(set(features)) != len(features)):
        raise ValueError("features 使用不重复的接口名 " + ", ".join(BUSES))
    if type(period) != int or not 1 <= period <= 1000:
        raise ValueError("period 为 1–1000 毫秒的整数。")
    return sorted(features), period


def check_source(body, spec, *, driver=False):
    features, _ = config(spec)
    if not isinstance(body, str) or not 20 <= len(body.encode("utf-8")) <= 80000:
        raise ValueError("源文件须有 20–80000 字节的 C++ 正文。")
    # Reject preprocessor alternate spellings, escaped newlines, compiler extensions
    # and embedded controls before comment removal. The text is never executed on host.
    if re.search(r"\\[ \t]*(?:\r|\n|\Z)|\?\?[=/]|%:|\\[uU][\da-fA-F]|[\x00-\x08\x0b\x0c\x0e-\x1f\u202a-\u202e\u2066-\u2069]", body):
        raise ValueError("不允许转义换行、替换标记或控制字符。")
    clean = _TOKENS.sub(" ", body)
    if re.search(r"""[#"'`$]|[^\x00-\x7f]""", clean) or "/*" in clean:
        raise ValueError("请删除所有预处理指令和 Markdown 围栏，检查引号、注释及标识符。")
    bad = _BAD.search(clean)
    if bad:
        raise ValueError(f"禁止使用 {bad[0]}，改用 B:: 接口、固定缓冲区及标准计算函数。")
    if not driver:
        for name in ("appBegin","appTick"):
            if not re.search(r"\bvoid\s+" + name + r"\s*\(\s*(?:const\s+)?uint32_t\b", clean):
                raise ValueError(f"请定义 void {name}(uint32_t now)。")
    for fn in re.findall(r"\bB\s*::\s*(\w+)", clean):
        group = PORTS.get(fn)
        if group not in features and not (group == "serial" and {"uart","usb"}.intersection(features)):
            raise ValueError(f"B::{fn} 不在本项目声明的接口集合中。")
    return body.strip()+"\n"


def make_sketch(spec, drivers, app):
    features, period = config(spec)
    if not isinstance(drivers, list) or len(drivers) > 8:
        raise ValueError("请提供最多 8 份独立模块驱动的列表。")
    main = ["// BenchLab hardware project. setup() and loop() live in bench.cpp.", "#include <Arduino.h>"]
    if "i2c" in features:
        main.append("#include <Wire.h>")
    if {"sd","spi"}.intersection(features):
        main.append("#include <SPI.h>")
    if "sd" in features:
        main.append("#include <SD.h>")
    defs = [f"#define BL_PERIOD {period}u", *["#define BL_"+n.upper()+" 1" for n in features]]
    bridge = (BSP/"bench.cpp").read_text(encoding="utf8")
    if spec.get("fqbn","").startswith("arduino:avr:"):
        bridge = bridge.replace('==32,"Requires 32-bit pointers"', '==26,"AVR port ABI"')
        bridge = bridge.replace('static int io(', 'static int32_t io(')
    return {"Main.ino":"\n".join(main)+"\n", "bench.h":(BSP/"bench.h").read_text(encoding="utf8"),
            "bench.cpp":"\n".join(defs)+"\n"+bridge,
            "drivers.h":"\n".join(check_source(s,spec,driver=True) for s in drivers) or "// No additional device driver required.\n",
            "app.h":check_source(app,spec)}


def compile_target(spec, drivers, app, out:Path, *, notify=print, cancel=None):
    from .forge_sdk import compile_firmware
    from .forge_elf import load
    sketch = make_sketch(spec,drivers,app)
    artifact = compile_firmware(spec["fqbn"], sketch, out, version=spec["version"],
                                libs=("SD",) if "sd" in spec["features"] else (),
                                online=False, notify=notify, cancel=cancel)
    meta = load(out, artifact)
    artifact.update(elf_sha256=digest((out/"firmware.elf").read_bytes()),
                    abi=ABI, static_ram=meta.static, stack_top=hex(meta.top),
                    loaded=meta.matched)
    return artifact, sketch
