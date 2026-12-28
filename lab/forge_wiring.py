"""Validated, device-independent wiring documents with an offline HTML viewer.

Only inert JSON crosses the rendering boundary. Structural checks cannot certify
parts, assembly, real pricing, source authenticity or copper geometry.
"""
from __future__ import annotations

import base64
import hashlib
import json
import math
import re
import unicodedata
from collections import defaultdict
from decimal import Decimal
from pathlib import Path


GUIDE = """接线 JSON，直接传对象。最小结构示例（型号、文档 ID 和价格仅示范，交付时换成所选实物的资料）
{"title":"状态输入","board":"U1","modules":[{"id":"U1","name":"XYZ32 开发板","role":"采集数字电平","source":"cb929e6fa73fcb929e6fa73f","price":35,"owned":true},{"id":"U2","name":"ABC12 输入板","role":"把开关状态送到主控","source":"98aacb1a9c6e98aacb1a9c6e","price":5}],"nets":[{"name":"GND","type":"ground","volts":0,"from":"U1.GND","to":["U2.GND"]},{"name":"SIGNAL","type":"gpio","volts":3.3,"from":"U2.OUT","to":["U1.PA0"]},{"name":"3V3","type":"power","volts":3.3,"from":"U1.3V3","to":["U2.VCC"]}],"extras":[{"name":"面包板和跳线","price":8,"scope":"bb"},{"name":"PCB 打样和插座","price":20,"scope":"pcb"}],"firmware":{"SIGNAL":"PA0"},"budget":80}
规则
• board 为主控 ID。每个实物模块单独一项，id 用 ASCII 字母开头，name 包含型号和板型，role 写作用和预期效果，source 只填已登记的 24 位资料 ID。可附 pins 字符串数组限定可接端口，powerV、logicV 为单供电和单逻辑电压。外接有源模块默认须接电源和共地。另供电写 supply:"external"，无源写 supply:"passive"。板载器件写 builtin:true、price:0，内部连线按 type:"internal" 声明。仅需说明内置功能可不单列器件。
• nets 按电气网络合并。一个物理引脚只出现一次。from 是起点，to 是同网全部其他端点数组，端点写 ID.实际脚名。type 用 ground、power、gpio、pwm、analog、i2c、spi、uart、internal、other。volts 是名义电平或满量程，地填 0。根和网络都能写 note。firmware 可选，键是网络名，值是该网络实际使用的主控脚名。
• i2c、spi、uart 都要写 bus 和 line。例 {"name":"I2C1_SDA","type":"i2c","bus":"I2C1","line":"SDA","volts":3.3,"from":"U1.PB7","to":["U2.SDA","U3.SDA"]}。I²C 同一主控发出 SDA 和 SCL，每个外设模块另填 address 如 "0x3C"，同总线不得重址。SPI 要 SCK 及 MOSI 或 MISO，共享时各从机独立 CS。UART 的 TX/RX 以主控为准，允许单向，板间 TX 接 RX。总线编号在各协议间应区分。
• price 人民币估算单价，最多两位小数。可写 owned:true 表示已有。extras 至少各一项 scope 为 bb 和 pcb 的实际耗材，共用填 both。qty 默认 1，部分备齐可用 stock 整数代替 owned。可填 budget 总补购上限。价格估算不等于报价。实物型号、电气额定值、板载上拉、连接器顺序、封装与 PCB 仍须独立复核。"""

_ID = re.compile(r"[A-Za-z][A-Za-z0-9_-]{0,19}")
_REF = re.compile(r"[0-9a-f]{24}")
_PIN = re.compile(r"[\w +./:()#\[\]~±-]{1,42}")
_GROUND = re.compile(r"(?:[ADP]?GND|VSS)(?:[._#-]?\d+)?|0V", re.I)
_SUPPLY = re.compile(r"(?:VCC|VDD|VBUS|VIN|AVDD)", re.I)
_TYPES = {"power", "ground", "i2c", "spi", "uart", "gpio", "pwm", "analog", "other", "internal"}
_BUS_LINES = {"i2c": {"SDA", "SCL"}, "spi": {"SCK", "MISO", "MOSI", "CS"}, "uart": {"TX", "RX"}}
_SCOPE = {"bb", "pcb", "both"}
_ROOT_FIELDS = {"title", "board", "modules", "nets", "extras", "note", "budget", "firmware"}
_MODULE_FIELDS = {"id", "name", "role", "source", "price", "owned", "pins", "address", "powerV",
                  "logicV", "supply", "builtin", "note"}
_NET_FIELDS = {"name", "type", "volts", "from", "to", "bus", "line", "note", "source"}
_EXTRA_FIELDS = {"name", "price", "scope", "owned", "qty", "stock", "note", "source"}


def _object(obj, allowed, loc):
    if type(obj) is not dict:
        raise ValueError(f"{loc} 需要 JSON 对象。")
    for key in obj:
        if type(key) is not str or key not in allowed:
            raise ValueError(f"{loc} 含不支持的字段 {str(key)[:48]}，请对照接线格式。")
    if "note" in obj:
        _text(obj["note"], f"{loc}.note", 640)


def _array(seq, loc, least, most):
    if type(seq) is not list or not least <= len(seq) <= most:
        raise ValueError(f"{loc} 需要数组，允许 {least}–{most} 项。")
    return seq


def _text(value, loc, limit=80):
    if (type(value) is not str or not value.strip() or len(value) > limit or
            value != value.strip() or any(unicodedata.category(c) in ("Cc", "Cf", "Cs", "Zl", "Zp")
                                         for c in value)):
        raise ValueError(f"{loc} 需要 1–{limit} 字的单行文本，请移除首尾空白和控制字符。")
    return value


def _select(value, options, loc):
    if type(value) is not str or value not in options:
        raise ValueError(f"{loc} 必须是 {' / '.join(sorted(options))} 之一。")
    return value


def _boolean(obj, field, loc):
    if type(obj.get(field, False)) is not bool:
        raise ValueError(f"{loc}.{field} 须为 true 或 false。")


def _key(label):
    return unicodedata.normalize("NFKC", label).casefold().replace(" ", "")


def _number(v, loc, low, high):
    if type(v) not in (float, int) or not low <= v <= high or not math.isfinite(v):
        raise ValueError(f"{loc} 需要 {low}–{high} 之间的有限数字。")
    return v


def _cents(v, loc):
    _number(v, loc, 0, 1_000_000)
    amount = Decimal(str(v)) * 100
    if amount != int(amount):
        raise ValueError(f"{loc} 须为人民币金额，最多两位小数。")
    return int(amount)


def _source(obj, loc):
    if not _REF.fullmatch(_text(obj.get("source"), loc + ".source", 24)):
        raise ValueError(f"{loc}.source 请填写本工程已登记的 24 位文档 ID，不填网址或说明文字。")


def _pin(v, loc):
    if not _PIN.fullmatch(_text(v, loc, 42)) or not any(c.isalnum() for c in v):
        raise ValueError(f"{loc} 请填写真实引脚名称，例如 PB7、3V3、GND。")
    return _key(v)


def _address(value, loc):
    if type(value) is str and re.fullmatch(r"0[xX][a-fA-F0-9]{1,2}", value):
        value = int(value, 16)
    if type(value) is not int or not 0x08 <= value <= 0x77:
        raise ValueError(f"{loc}.address 请填写常规 7 位 I²C 地址 0x08–0x77，例如 \"0x3C\"。")
    return value


def _module_table(doc):
    table, seen, pins = {}, set(), {}
    for index, row in enumerate(_array(doc.get("modules"), "modules", 2, 32)):
        loc = f"modules[{index}]"
        _object(row, _MODULE_FIELDS, loc)
        uid = _text(row.get("id"), loc + ".id", 20)
        if not _ID.fullmatch(uid) or _key(uid) in seen:
            raise ValueError(f"{loc}.id 需要不重复的 ASCII 模块编号，例如 U1、J2。")
        seen.add(_key(uid))
        name = _text(row.get("name"), uid + ".name", 120)
        if (not any(c.isalnum() for c in name) or _key(name) in {
                "未知", "未定", "待定", "模块", "外设", "主控", "开发板", "传感器", "unknown",
                "tbd", "todo", "none", "null", "n/a", "na", _key(uid)}):
            raise ValueError(f"{uid} 请填入明确型号和板型，不能只写类别或占位符。")
        _text(row.get("role"), uid + ".role", 280)
        _source(row, uid)
        _cents(row.get("price"), uid + ".price")
        _boolean(row, "owned", uid)
        _boolean(row, "builtin", uid)
        if row.get("builtin") and row["price"] != 0:
            raise ValueError(f"{uid} 是板载器件，请将价格计入主板，避免重复采购。")
        _select(row.get("supply", "rail"), {"rail", "external", "passive"}, uid + ".supply")
        if "address" in row:
            _address(row["address"], uid)
        for k in ("powerV", "logicV"):
            if k in row:
                _number(row[k], uid + "." + k, 0.01, 24)
        if "pins" in row:
            allowed = _array(row["pins"], uid + ".pins", 1, 256)
            pins[uid] = {_pin(s, uid + ".pins") for s in allowed}
            if len(pins[uid]) != len(allowed):
                raise ValueError(f"{uid}.pins 存在重复引脚。")
        table[uid] = row
    board = _text(doc.get("board"), "board", 20)
    if board not in table or table[board].get("builtin"):
        raise ValueError("board 必须指向 modules 中的独立主控板编号。")
    return table, pins


def _extras(doc):
    names, scopes = set(), set()
    for index, item in enumerate(_array(doc.get("extras"), "extras", 2, 256)):
        loc = f"extras[{index}]"
        _object(item, _EXTRA_FIELDS, loc)
        name = _text(item.get("name"), loc + ".name", 120)
        scope = _select(item.get("scope"), _SCOPE, loc + ".scope")
        scopes.add(scope)
        for v in (("bb", "pcb") if scope == "both" else (scope,)):
            code = (v, _key(name))
            if code in names:
                raise ValueError(f"耗材 {name} 在同一版型重复，请合并为一项并设置 qty。")
            names.add(code)
        qty, stock = item.get("qty", 1), item.get("stock", 0)
        if type(qty) is not int or not 1 <= qty <= 10000:
            raise ValueError(f"{loc}.qty 需要 1–10000 的整数。")
        if type(stock) is not int or not 0 <= stock <= qty:
            raise ValueError(f"{loc}.stock 需为整数且不能超出需求量。")
        if "stock" in item and "owned" in item:
            raise ValueError(f"{loc} 请选择 stock 或 owned 之一，避免库存冲突。")
        _boolean(item, "owned", loc)
        _cents(item.get("price"), loc + ".price")
        if "source" in item:
            _source(item, loc)
    if not {"bb", "pcb"} <= scopes:
        raise ValueError("extras 请分别列明面包板 bb 和 PCB 载板 pcb 的耗材与估价。")


def _voltage(pin):
    label = pin.upper().strip("+")
    match = re.fullmatch(r"(\d{1,2})(?:V(\d{1,2})|(?:\.(\d{1,2}))?V)", label)
    if match:
        return float(match[1] + "." + (match[2] or match[3] or "0"))
    return None


def _voltage_check(net, module, pin):
    kind, v = net["type"], net["volts"]
    uid = module["id"]
    label = f"{net['name']} · {uid}.{pin}"
    nominal = _voltage(pin)
    if _GROUND.fullmatch(pin) and kind != "ground":
        raise ValueError(f"{label} 是地脚，不能接入非地网络。")
    if nominal is not None and nominal > 0 and (kind != "power" or v != nominal):
        raise ValueError(f"{label} 与电源标称 {nominal:g} V 不符。")
    if _SUPPLY.fullmatch(pin) and kind != "power":
        raise ValueError(f"{label} 是供电引脚，请核对电源与信号。")
    # powerV describes the input rail. A regulator may source a different voltage.
    if kind == "power" and net["from"] != f"{uid}.{pin}" and v != module.get("powerV", v):
        raise ValueError(f"{label} 与模块声明的供电电压 powerV 不一致。")
    if kind not in ("power", "ground", "analog", "internal") and v != module.get("logicV", v):
        raise ValueError(f"{label} 与模块逻辑电压 logicV 不一致，请核实电平转换。")


def _net_endpoints(net, mods, pins, used):
    name = net["name"]
    points = []
    for endpoint in [net.get("from"), *_array(net.get("to"), name + ".to", 1, 63)]:
        uid, dot, pin = _text(endpoint, name + " 端点").partition(".")
        if uid not in mods or not dot:
            raise ValueError(f"{name} 中 {endpoint} 不是已登记的 模块ID.脚名。")
        key = (uid, _pin(pin, endpoint))
        if key in used:
            raise ValueError(f"引脚 {endpoint} 重复使用于 {used[key]} 和 {name}。共线请合并为同一个网络。")
        if uid in pins and key[1] not in pins[uid]:
            raise ValueError(f"{endpoint} 不在所选型号的 pins 引脚清单内。")
        used[key] = name
        _voltage_check(net, mods[uid], pin)
        points.append((uid, pin))
    nodes = set(uid for uid, _ in points)
    if len(nodes) < 2:
        raise ValueError(f"{name} 应连接至少两个不同模块。")
    if len(nodes) != len(points) and net["type"] in _BUS_LINES:
        raise ValueError(f"{name} 总线中的同一模块出现多次，请核对接线。")
    return points


def _check_buses(buses, board, mods):
    for rows in buses.values():
        label, kind = rows[0][0]["bus"], rows[0][0]["type"]
        if len({row["type"] for row, _ in rows}) != 1:
            raise ValueError(f"总线 {label} 混用多种协议，请使用不同总线编号。")
        if len({row["volts"] for row, _ in rows}) != 1:
            raise ValueError(f"总线 {label} 的逻辑电平不一致。")
        by_line, selects = {}, []
        for row, pins in rows:
            line = row["line"]
            if line == "CS":
                selects.append(pins)
            elif line in by_line:
                raise ValueError(f"{label} 的 {line} 重复，同网多个接收端请合并到 to。")
            else:
                by_line[line] = pins
        groups = {line: {uid for uid, _ in pins} for line, pins in by_line.items()}
        if kind == "i2c":
            if set(groups) != {"SCL", "SDA"} or groups["SCL"] != groups["SDA"]:
                raise ValueError(f"{label} 的 SDA 和 SCL 必须成对接入相同模块。")
            master = by_line["SCL"][0][0]
            if by_line["SDA"][0][0] != master:
                raise ValueError(f"{label} 的两个网络必须从同一个 I²C 主机发出。")
            addresses = {}
            for uid, _ in by_line["SDA"][1:]:
                addr = _address(mods[uid].get("address"), uid)
                if addr in addresses:
                    raise ValueError(f"{label} 地址 0x{addr:02X} 冲突，涉及 {addresses[addr]} 和 {uid}。")
                addresses[addr] = uid
            for line, pins in by_line.items():
                for uid, pin in pins:
                    if pin.upper() in {"SCL", "SDA"} - {line}:
                        raise ValueError(f"{label} 的 {line} 接到了 {uid}.{pin}，请核对时钟和数据。")
        elif kind == "uart":
            if len({frozenset(group) for group in groups.values()}) != 1 or len(next(iter(groups.values()))) != 2:
                raise ValueError(f"{label} 要求点对点 UART，双向时 TX、RX 连接同一对设备。")
            host = board if board in next(iter(groups.values())) else rows[0][1][0][0]
            for line, pins in by_line.items():
                for uid, pin in pins:
                    role = re.fullmatch(r"(TX|RX)D?\d*", pin.upper())
                    expected = line if uid == host else {"TX": "RX", "RX": "TX"}[line]
                    if role and role[1] != expected:
                        raise ValueError(f"{label} 的 {uid}.{pin} 应接 {expected} 端，请核对 UART 交叉接线。")
        else:
            if "SCK" not in groups or not {"MISO", "MOSI"} & groups.keys():
                raise ValueError(f"{label} 至少需要 SPI 时钟 SCK 和一条 MISO 或 MOSI。")
            for net, pins in rows:
                for uid, pin in pins:
                    if pin.upper() in _BUS_LINES["spi"] - {net["line"]}:
                        raise ValueError(f"{label} 的 {net['line']} 接到了 {uid}.{pin}，请核对 SPI 功能脚。")
            master = by_line["SCK"][0][0]
            data = set()
            for line in ("MISO", "MOSI"):
                if line in groups:
                    if master not in groups[line]:
                        raise ValueError(f"{label} 的 {line} 未接 SPI 主控。")
                    data |= groups[line]
            if data != groups["SCK"]:
                raise ValueError(f"{label} 的 SPI 时钟和数据线关联模块不一致。")
            devices = groups["SCK"] - {master}
            selected = set()
            for pins in selects:
                ids = {uid for uid, _ in pins}
                if len(ids) != 2 or master not in ids or selected & ids:
                    raise ValueError(f"{label} 的 CS 片选必须逐个独立连接。")
                selected |= ids - {master}
            if (len(devices) > 1 or selected) and devices != selected:
                raise ValueError(f"{label} 共享 SPI 总线的每个从机都必须分配独立 CS 片选。")


def _graph_check(board, mods, points, nets):
    kinds = defaultdict(set)
    edges = defaultdict(set)
    grounded = set()
    active = {key for key, m in mods.items() if not m.get("builtin") and m.get("supply") != "passive"}
    for net in nets:
        name, kind = net["name"], net["type"]
        ids = {uid for uid, _ in points[name]}
        for uid in ids:
            kinds[uid].add(kind)
            edges[uid] |= ids
        if kind == "ground" and board in ids:
            grounded |= ids
        if kind == "internal":
            if any(uid != board and not mods[uid].get("builtin") for uid in ids):
                raise ValueError(f"{name} 内部连线不得包含外接模块。")
        elif any(mods[uid].get("builtin") for uid in ids):
            raise ValueError(f"{name} 连接板载器件，请改为 internal，禁止生成外部跳线。")
    connected, queue = {board}, [board]
    while queue:
        for uid in edges[queue.pop()] - connected:
            connected.add(uid)
            queue.append(uid)
    for uid, row in mods.items():
        if row.get("builtin"):
            continue
        if uid not in connected:
            raise ValueError(f"{uid} 没有到主控模块的接线，请补全端点。")
        if uid != board and uid in active:
            if uid not in grounded:
                raise ValueError(f"{uid} 缺少与主控共地的网络，请核实 GND。")
            if row.get("supply", "rail") == "rail" and "power" not in kinds[uid]:
                raise ValueError(f"{uid} 缺少电源网络，请核对供电方式。")


def validate(wiring: dict) -> dict:
    """Check declared constraints without mutating the design."""
    _object(wiring, _ROOT_FIELDS, "接线图")
    _text(wiring.get("title"), "title", 160)
    if "budget" in wiring:
        _cents(wiring["budget"], "budget")
    mods, allowed = _module_table(wiring)
    board = wiring["board"]
    _extras(wiring)
    names, points, used, buses = set(), {}, {}, defaultdict(list)
    nets = _array(wiring.get("nets"), "nets", 0, 128)
    if not nets and any(uid != board and not m.get("builtin") for uid, m in mods.items()):
        raise ValueError("外接模块须提供非空接线网络。")
    for index, net in enumerate(nets):
        loc = f"nets[{index}]"
        _object(net, _NET_FIELDS, loc)
        name = _text(net.get("name"), loc + ".name", 56)
        if _key(name) in names:
            raise ValueError(f"网络名 {name} 重复，请将同网端点合并。")
        names.add(_key(name))
        kind = _select(net.get("type"), _TYPES, name + ".type")
        v = _number(net.get("volts"), name + ".volts", 0, 24)
        if (kind == "ground") != (v == 0):
            raise ValueError(f"{name} 地线电压须为 0 V，其他网络请写正的标称电平。")
        nominal = _voltage(name)
        if ((nominal is not None and v != nominal)
                or (_GROUND.fullmatch(name) and kind != "ground")
                or (_SUPPLY.fullmatch(name) and kind != "power")):
            raise ValueError(f"{name} 网络名与电压或电源类型冲突，请核实标注。")
        if "source" in net:
            _source(net, name)
        points[name] = _net_endpoints(net, mods, allowed, used)
        if kind in _BUS_LINES:
            bus = _text(net.get("bus"), name + ".bus", 32)
            _select(net.get("line"), _BUS_LINES[kind], name + ".line")
            buses[_key(bus)].append((net, points[name]))
        elif "bus" in net or "line" in net:
            raise ValueError(f"{name} 仅 i2c、spi、uart 使用 bus 和 line。")
    _graph_check(board, mods, points, nets)
    _check_buses(buses, board, mods)
    if "firmware" in wiring:
        config = wiring["firmware"]
        if type(config) is not dict or not config:
            raise ValueError("firmware 请写成网络名到主控脚名的非空映射。")
        for name, pin in config.items():
            if type(name) is not str or name not in points:
                raise ValueError("firmware 含未声明的网络名，请同步图纸。")
            if used.get((board, _pin(pin, "firmware." + name))) != name:
                raise ValueError(f"firmware 中 {name} 配置为 {board}.{pin}，与接线端点不一致。")
    return wiring


def source_refs(wiring: dict) -> list[str]:
    """Return cited IDs in stable order. Authenticity is checked by the source store."""
    validate(wiring)
    return list(dict.fromkeys(row["source"] for key in ("modules", "nets", "extras")
                              for row in wiring[key] if "source" in row))


def _rows(wiring):
    for item in (*wiring["modules"], *wiring["extras"]):
        qty = item.get("qty", 1)
        stocked = qty if item.get("owned") or item.get("builtin") else item.get("stock", 0)
        unit = _cents(item["price"], item["name"])
        yield dict(item, qty=qty, stock=stocked, need=qty - stocked, scope=item.get("scope", "both"),
                   total=qty * unit / 100, buy=(qty - stocked) * unit / 100)


def summary(wiring: dict) -> dict:
    """Per-variant estimated CNY to buy, plus totals before existing stock."""
    validate(wiring)
    tips = []
    result = dict(modules=len(wiring["modules"]), nets=len(wiring["nets"]), tips=tips)
    for variant, label in [("bb", "面包板方案"), ("pcb", "PCB 载板")]:
        rows = [r for r in _rows(wiring) if r["scope"] in ("both", variant)]
        cost = sum(r["need"] * _cents(r["price"], r["name"]) for r in rows)
        result[variant] = cost / 100
        result[variant + "_total"] = sum(r["qty"] * _cents(r["price"], r["name"]) for r in rows) / 100
        if "budget" in wiring:
            delta = cost - _cents(wiring["budget"], "budget")
            if delta > 0:
                tips.append(f"{label}超出补购预算 ¥{delta / 100:.2f}，请先调整选型或预算。")
    nets = wiring["nets"]
    if any(n["type"] == "i2c" for n in nets):
        tips.append("I²C 请核对板载上拉、电平、地址焊桥和总线负载。")
    if any(n["type"] == "spi" for n in nets):
        tips.append("SPI 请逐个核对片选、空闲电平和采样时序，独占且未接 CS 时确认硬件允许。")
    if any(n["type"] == "uart" for n in nets):
        tips.append("UART 请核对双方电平、收发方向、帧格式和波特率。")
    if any("pins" not in m for m in wiring["modules"] if not m.get("builtin")):
        tips.append("部分模块未附引脚清单，请分别核对原厂引脚表和实物丝印。")
    if "firmware" not in wiring:
        tips.append("未附程序引脚映射，接线前请单独核对固件配置。")
    else:
        tips.append("程序引脚仅核对所声明的映射。请用实际固件和板级配置复核复用功能及默认总线引脚。")
    if any(r["need"] and not r["price"] for r in _rows(wiring)):
        tips.append("有待购项标为零元，请核实价格后重新计算预算。")
    tips.append("估算只含表内物料。断电接线，先核对极性、通断、电源余量及输入耐压。")
    return result


def _assembly(doc):
    """Allocate real five-hole groups and independent connector numbers.

    Each shorted group has five positions. Between adjacent groups the jumper
    takes one position on either side. Thus k groups hold 3*k+2 endpoints.
    All islands for a net stay on the same half of the same board.
    """
    modules = sorted(doc["modules"], key=lambda m: m["id"] != doc["board"])
    jacks = {m["id"]: f"J{i}" for i, m in enumerate(
        (m for m in modules if not m.get("builtin")), 1)}
    pins = defaultdict(int)
    pages = []
    plan = []
    rank = {"ground": 0, "power": 2, "internal": 3}
    for net in sorted(doc["nets"], key=lambda n: rank.get(n["type"], 1)):
        ends = [net["from"], *net["to"]]
        sys = [{"a": net["from"], "b": target} for target in net["to"]]
        if net["type"] == "internal":
            plan.append(dict(net, sys=sys, bb=[], pcb=[]))
            continue
        groups = max(1, len(ends) // 3)
        if not pages or min(pages[-1]) + groups > 30:
            pages.append([0, 0])
        page = len(pages)
        side = int(pages[-1][0] > pages[-1][1])
        rows = "FGHIJ" if side else "ABCDE"
        start = pages[-1][side] + 1
        pages[-1][side] += groups
        holes, jumpers, pcb = [], [], []
        for offset in range(groups):
            col = start + offset
            remaining = offset < groups - 1
            free = rows[int(offset > 0):4 if remaining else 5]
            holes += [f"B{page}.{r}{col}" for r in free]
            if remaining:
                jumpers.append(dict(a=f"B{page}.{rows[4]}{col}", b=f"B{page}.{rows[0]}{col+1}", bridge=True))
        bb = [dict(a=end, b=hole) for end, hole in zip(ends, holes)]
        bb[1:1] = jumpers
        for end in ends:
            uid = end.split(".", 1)[0]
            pins[uid] += 1
            pcb.append(dict(a=end, b=f"{jacks[uid]}.{pins[uid]}"))
        plan.append(dict(net, sys=sys, bb=bb, pcb=pcb, page=page))
    return dict(nets=plan, boards=[17 if max(p) <= 17 else 30 for p in pages], jacks=jacks,
                modules=modules)


def render(wiring: dict) -> str:
    """Write no files. Return a self-contained document with a hash-pinned script."""
    report = summary(wiring)
    payload = {**wiring, **_assembly(wiring), "report": report, "items": list(_rows(wiring))}
    data = json.dumps(payload, ensure_ascii=False, separators=(",", ":"), allow_nan=False)
    data = (data.replace("&", r"\u0026").replace("<", r"\u003c").replace(">", r"\u003e")
            .replace("\u2028", r"\u2028").replace("\u2029", r"\u2029"))
    template = (Path(__file__).resolve().parents[1] / "assets" / "forge-wiring.html").read_text(encoding="utf8")
    script = template.split("<script>", 1)[1].split("</script>", 1)[0]
    encoded = base64.b64encode(hashlib.sha256(script.encode("utf8")).digest()).decode("ascii")
    return template.replace("@@SCRIPT_HASH@@", encoded).replace("@@WIRING_JSON@@", data)
