"""Conservative cross-check of Arduino board declarations and observed bus calls.

Only data supplied by the caller is read. Header text is never included, run,
preprocessed, compiled or evaluated. Failures to resolve an alias are not pin
conflicts. A reported call proves neither electrical activity nor a connection.
"""
from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass
from functools import lru_cache
import re


# Symbols for the default high-level objects. Peripheral ordinals, SERCOM
# pads, USB console pins, Wire1 and SPI1 are not aliases of these defaults.
_DEFAULTS = {
    ("i2c", "SDA"): ("PIN_WIRE_SDA", "WIRE_SDA_PIN", "SDA"),
    ("i2c", "SCL"): ("PIN_WIRE_SCL", "WIRE_SCL_PIN", "SCL"),
    ("spi", "MOSI"): ("PIN_SPI_MOSI", "SPI_MOSI_PIN", "MOSI", "PIN_SPI_COPI", "COPI"),
    ("spi", "MISO"): ("PIN_SPI_MISO", "SPI_MISO_PIN", "MISO", "PIN_SPI_CIPO", "CIPO"),
    ("spi", "SCK"): ("PIN_SPI_SCK", "SPI_SCK_PIN", "SCK"),
    ("uart", "TX"): ("PIN_SERIAL1_TX", "SERIAL1_TX_PIN", "TX1"),
    ("uart", "RX"): ("PIN_SERIAL1_RX", "SERIAL1_RX_PIN", "RX1"),
}
_OBJECT = {"i2c": "Wire", "spi": "SPI", "uart": "Serial1"}
_TAGS = {"gpio": "GPIO", "adc": "ADC", "pwm": "PWM", "spi": "SPI CS"}
_VARIABLE = {"gpio": "gpio", "analog": "adc", "adc": "adc", "pwm": "pwm"}
_SYMBOL = re.compile(r"[A-Za-z_][A-Za-z_0-9]{0,95}")
_LITERAL = re.compile(r"(0[xX][\dA-Fa-f]{1,8}|0[bB][01]{1,16}|0|[1-9][0-9]{0,7})(?:[uU](?:ll|LL|[lL])?|(?:ll|LL|[lL])[uU]?)?", re.ASCII)
_CONST = re.compile(
    r"(?:(?:inline|static)\s+){0,2}(?:constexpr|const)\s+"
    r"(?:(?:unsigned\s+)?(?:int|short|long)|unsigned\s+char|unsigned|uint(?:8|16|32)_t|pin_size_t|byte|auto)"
    r"\s+([a-zA-Z_]\w*)\s*=\s*([^;]+);", re.ASCII)
_DIRECTIVE = re.compile(r"#\s*([a-z]+)\b(.*)")
_LABEL = re.compile(r"[AD](?:0|[1-9]\d{0,2})", re.ASCII)
_SECONDARY = re.compile(r"PIN_(?:(?:SPI|WIRE)\d+|SERIAL\d+)_(?:SCK|MISO|MOSI|SDA|SCL|TX|RX)")
_TABLE_WORDS = {"SDA", "SCL", "MOSI", "MISO", "SCK", "COPI", "CIPO", "TX1", "RX1"}
_EXTRA_ALIASES = {"SS", "CS", "LED_BUILTIN", "BUTTON_BUILTIN", "PIN_LED", "PIN_BUTTON", "PIN_SPI_CS", "PIN_SPI_SS"}


@dataclass(frozen=True)
class _Pin:
    value: int | None
    evidence: str


_MISSING = _Pin(None, "未见明确的 Arduino 数字编号")


def _short(value, limit=64):
    return "".join(c for c in str(value)[:limit] if c.isprintable()).strip()


def _one(facts):
    if not facts:
        return _MISSING
    if any(f.value is None for f in facts):
        return next(f for f in facts if f.value is None)
    if any(f.value != facts[0].value for f in facts):
        other = next(f for f in facts if f.value != facts[0].value)
        return _Pin(None, f"资料不唯一，{facts[0].evidence} 为 D{facts[0].value}，{other.evidence} 为 D{other.value}")
    return facts[0]


def _peel(text):
    """Strip only balanced parentheses enclosing the entire expression."""
    text = text.strip()
    for _ in range(8):
        if not text.startswith("(") or not text.endswith(")"):
            break
        depth = 0
        for c in text[:-1]:
            depth += (c == "(") - (c == ")")
            if depth <= 0:
                return text
        if depth != 1:
            return text
        text = text[1:-1].strip()
    return text


def _literal(text):
    m = _LITERAL.fullmatch(_peel(text))
    if m:
        number = int(m[1], 0)
        # Conservative range. 255 frequently denotes NOT_A_PIN.
        if 0 <= number < 255:
            return number
    return None


def _lines(text):
    """Discard comments and literals before looking for complete declarations."""
    joined, block, result = "", False, []
    for lineno, physical in enumerate(text.lstrip("\ufeff").split("\n"), 1):
        if not joined:
            first = lineno
        row = joined + physical.rstrip("\r")
        if len(row) > 8192:
            raise ValueError("声明行过长")
        if row.endswith("\\"):
            joined = row[:-1]
            continue
        joined = ""
        out, i = [], 0
        while i < len(row):
            if block:
                end = row.find("*/", i)
                if end == -1:
                    break
                i, block = end + 2, False
                out.append(" ")
            elif row.startswith("//", i):
                break
            elif row.startswith("/*", i):
                i, block = i + 2, True
                out.append(" ")
            elif row.startswith('R"', i):
                raise ValueError("含未支持的原始字符串")
            elif row[i] in "\"'":
                start, quote = i, row[i]
                i += 1
                while i < len(row) and row[i] != quote:
                    i += 2 if row[i] == "\\" else 1
                if i >= len(row):
                    raise ValueError("字符串边界不完整")
                i += 1
                out.append(' "C" ' if row[start:i] == '"C"' else ' "" ')
            else:
                out.append(row[i])
                i += 1
        line = "".join(out).strip()
        if line:
            result.append((first, line))
    if joined or block:
        raise ValueError("宏续行或注释不完整")
    return result


def _guard(rows):
    """A conventional whole-header guard is not a board-selection option."""
    if len(rows) < 3 or not re.fullmatch(r"#\s*endif", rows[-1][1]):
        return None
    opening = rows[0][1]
    m = (re.fullmatch(r"#\s*ifndef\s+(\w+)", opening)
         or re.fullmatch(r"#\s*if\s+!\s*defined\s*\(\s*(\w+)\s*\)", opening))
    if not m or not re.fullmatch(r"#\s*define\s+" + re.escape(m[1]) + r"(?:\s+1)?", rows[1][1]):
        return None
    # Avoid mistaking an optional feature flag for a file guard.
    if not re.search(r"^_+VARIANT_\w+_$|_H(?:PP)?_*$", m[1], re.I):
        return None
    depth = 0
    for _, line in rows[:-1]:
        d = _DIRECTIVE.fullmatch(line)
        if not d:
            continue
        cmd = d[1]
        if cmd in ("if", "ifdef", "ifndef"):
            depth += 1
        elif cmd == "endif":
            depth -= 1
        elif cmd in ("else", "elif") and depth == 1:
            return None
        if depth <= 0:
            return None
    return rows[0][0] if depth == 1 else None


def _branch(cmd, expr):
    # The Forge application is C++. Do not guess board, SDK or build flags.
    if cmd in ("ifdef", "ifndef"):
        if expr == "__cplusplus":
            return cmd == "ifdef"
        return None
    if expr in ("0", "1"):
        return expr == "1"
    m = re.fullmatch(r"(!?)\s*defined\s*(?:\(\s*__cplusplus\s*\)|\s+__cplusplus)", expr)
    return not m[1] if m else None


def _declarations(text):
    rows = _lines(text)
    guard = _guard(rows)
    branches, braces, definitions = [], [], defaultdict(list)
    active = True
    for line_no, line in rows:
        d = _DIRECTIVE.fullmatch(line)
        if d:
            cmd, tail = d[1], d[2].strip()
            if cmd in ("if", "ifdef", "ifndef"):
                test = True if line_no == guard else _branch(cmd, tail)
                branches.append((active, test, False))
                active = False if active is False or test is False else None if None in (active, test) else True
            elif cmd in ("elif", "else"):
                if not branches or branches[-1][2]:
                    raise ValueError("条件分支不完整")
                parent, test, _ = branches[-1]
                if test is True or parent is False:
                    active = False
                elif cmd == "else" and test is False:
                    active = parent
                else:
                    active = None
                branches[-1] = (parent, True if test is True else None, cmd == "else")
            elif cmd == "endif":
                if not branches:
                    raise ValueError("条件分支缺少开头")
                active = branches.pop()[0]
            elif active is not False and cmd in ("define", "undef"):
                name = _SYMBOL.match(tail)
                if not name:
                    continue
                symbol = name[0]
                rest = tail[name.end():]
                if cmd == "undef" and active and symbol not in definitions:
                    # Some variants explicitly clear the board package's A0/D0
                    # macros before giving these names typed constant values.
                    continue
                allowed = cmd == "define" and active and rest[:1].isspace()
                definitions[symbol].append((line_no, rest.strip() if allowed else None))
            continue
        if active is False:
            continue
        # Never lift local variables or class members to the variant namespace.
        if not any(braces):
            m = _CONST.fullmatch(line)
            if m:
                definitions[m[1]].append((line_no, m[2] if active else None))
        if active is not None:
            for pos, char in enumerate(line):
                if char == "{":
                    braces.append(not re.fullmatch(r'extern\s+"C"\s*', line[:pos]))
                elif char == "}" and braces:
                    braces.pop()
        if len(definitions) > 6000:
            raise ValueError("定义数量过多")
    if branches:
        raise ValueError("条件分支未闭合")
    return definitions


def _header(text, rid):
    definitions = _declarations(text)

    @lru_cache(maxsize=12000)
    def resolve(name, depth):
        if depth > 12 or name not in definitions:
            return _MISSING
        candidates = []
        if len(definitions[name]) > 12:
            return _Pin(None, f"{rid} 的 {name} 重复定义过多")
        for line, raw in definitions[name]:
            ref = f"{rid} L{line} {name}"
            if raw is None:
                return _Pin(None, ref + " 依赖条件、撤销或函数宏")
            if not raw or len(raw) > 150:
                return _Pin(None, ref + " 不是明确编号")
            expr = _peel(raw)
            value = _literal(expr)
            if value is None:
                # Only an exact symbol, optionally followed by a non-negative
                # literal offset. No operators on strings, casts or calls.
                symbol, plus, offset = expr.partition("+")
                base = _peel(symbol)
                add = _literal(offset) if plus else 0
                if not _SYMBOL.fullmatch(base) or add is None:
                    return _Pin(None, ref + " 是未支持的表达式")
                source = resolve(base, depth + 1)
                if source.value is None or source.value + add >= 255:
                    return _Pin(None, ref + " 缺少唯一可解的别名")
                value = source.value + add
            candidates.append(_Pin(value, ref))
        return _one(candidates)

    return {s: resolve(s, 0) for s in definitions if (
        _LABEL.fullmatch(s.removeprefix("PIN_")) or _SECONDARY.fullmatch(s) or s in _EXTRA_ALIASES
        or any(s in group for group in _DEFAULTS.values())
        or s in {"UART1_RX_PIN", "UART1_TX_PIN", "PIN_UART1_RX", "PIN_UART1_TX"})}


def _table(text, rid):
    """Accept one explicit D-number per pinout row. No spatial inference from PDFs."""
    rows = defaultdict(list)
    if "/*" in text or "*/" in text or "\x60\x60\x60" in text:
        return {}
    for lineno, raw in enumerate(text.splitlines(), 1):
        if not 2 <= len(raw) <= 128 or "//" in raw:
            continue
        row = re.sub(r"\bSERIAL1[\s_.:]+(TX|RX)\b", r"\g<1>1", raw.upper())
        row = re.sub(r"\b(?:WIRE|SPI)[\s_.:]+(?=(?:SDA|SCL|SCK|MOSI|MISO)\b)", "", row)
        tokens = [t for t in re.split(r"[\s|(),/:=·↔]+", row) if t]
        if not 2 <= len(tokens) <= 4:
            continue
        if any(t not in _TABLE_WORDS and not _LABEL.fullmatch(t) for t in tokens):
            continue
        digital = [t for t in tokens if t.startswith("D")]
        if len(digital) != 1 or int(digital[0][1:]) >= 255:
            continue
        if sum(t in _TABLE_WORDS for t in tokens) > 1:
            continue
        for key in tokens:
            rows[key].append(_Pin(int(digital[0][1:]), f"{rid} L{lineno} {key}"))
    return {s: _one(items) for s, items in rows.items()}


class _Maps:
    """Keep per-document aliases separate. Never infer an include graph."""

    def __init__(self, documents, pending):
        self.all = defaultdict(list)
        self.incomplete = False
        if not isinstance(documents, dict):
            return
        if len(documents) > 64:
            pending.append("板卡资料超过 64 份，请只提供当前板型的原始引脚定义。")
            self.incomplete = True
            return
        budget = 4_000_000
        for index, (key, doc) in enumerate(documents.items()):
            if not isinstance(doc, dict):
                continue
            rid = _short(key, 48) if isinstance(key, str) and re.fullmatch(r"[\w.-]{1,48}", key) else f"板卡资料 {index+1}"
            text = doc.get("text")
            if not isinstance(text, str):
                continue
            source = _short(doc.get("title", ""), 240) + " " + _short(doc.get("url", ""), 1024).split("?")[0]
            is_header = re.search(r"(?<![\w.])(?:variant|pins_arduino)\.h\b", source, re.I)
            is_table = re.search(r"(?<![a-z])pin[\s_-]?(?:outs?|maps?|definitions?|assignments?)(?![a-z])|引脚|管脚", source, re.I)
            # A trusted excerpt may contain only stand-alone C declarations,
            # with no file name. A prose/code sample is deliberately excluded.
            if not is_header and len(text) <= 32768:
                lines = [x.strip() for x in text.splitlines() if x.strip()]
                is_header = lines and all(x.startswith(("#", "//", "static ", "const ", "constexpr ", "inline ")) for x in lines)
            if not is_header and not is_table:
                continue
            budget -= len(text)
            if budget < 0 or len(text) > 512_000 or "\x00" in text:
                self.incomplete = True
                pending.append(f"{rid} 不是可完整核对的引脚原文。")
                continue
            if is_header and re.search(r"^[ \t]*(?:\x60{3}|<!doctype\b|<html\b|<pre\b)", text, re.I | re.M):
                pending.append(f"{rid} 是页面或代码示例，请补充原始板级头文件。")
                self.incomplete = True
                continue
            try:
                facts = (_header if is_header else _table)(text, rid)
            except ValueError as err:
                pending.append(f"{rid} 的引脚定义待核，{err}。")
                self.incomplete = True
                continue
            for symbol, fact in facts.items():
                self.all[symbol].append(fact)

    def get(self, symbols):
        if self.incomplete:
            return _Pin(None, "资料不完整")
        return _one([f for s in symbols for f in self.all.get(s, ())])

    def default(self, role):
        pin = self.get(_DEFAULTS[role])
        if pin.value is not None:
            for other, symbols in _DEFAULTS.items():
                if other != role and role[0] == other[0] and self.get(symbols).value == pin.value:
                    return _Pin(None, f"{role[1]} 与 {other[1]} 均标 D{pin.value}，需核对板级定义")
        if role[0] == "uart" and pin is _MISSING:
            signal = role[1]
            raw = self.get((f"UART1_{signal}_PIN", f"PIN_UART1_{signal}"))
            if raw.value is not None:
                return _Pin(None, f"只见硬件 UART1 {signal} 指向 D{raw.value}，未证明 Serial1 绑定关系")
        return pin

    def terminal(self, label):
        """D-number notation is an explicit claim, never a guess from a GPIO name."""
        if isinstance(label, int) and not isinstance(label, bool):
            label = str(label)
        if not isinstance(label, str) or not 1 <= len(label) <= 80:
            return _MISSING
        label = label.upper().strip()
        tokens = [s for s in re.split(r"[\s/(),]+", label) if s]
        if not tokens or len(tokens) > 4:
            return _MISSING
        claims = []
        for token in tokens:
            if re.fullmatch(r"0|[1-9][0-9]{0,2}", token):
                if len(tokens) > 1 or int(token) >= 255:
                    return _MISSING
                claims.append(_Pin(int(token), "图示数字编号"))
            elif _LABEL.fullmatch(token):
                pin = self.get((token, "PIN_" + token))
                if pin is _MISSING and token.startswith("D") and int(token[1:]) < 255:
                    pin = _Pin(int(token[1:]), "图示数字编号")
                claims.append(pin)
            elif token in _TABLE_WORDS | _EXTRA_ALIASES or any(token in group for group in _DEFAULTS.values()):
                pin = self.get((token,))
                # A descriptive suffix such as /SDA must not override an
                # independently printed D-number in the same terminal.
                if len(tokens) == 1 or token in _EXTRA_ALIASES:
                    claims.append(pin)
            elif token not in ("TX", "RX", "TXD", "RXD"):
                return _MISSING
        return _one(claims)


def _observations(reports):
    """Read endpoint counters, never treat an address/mode/port as a D-number."""
    numbers = {key: set() for key in _TAGS}
    activity, incomplete = set(), False
    stack, visited = [reports], set()
    while stack:
        group = stack.pop()
        if id(group) in visited:
            continue
        visited.add(id(group))
        if len(visited) > 1024 or len(stack) > 2048:
            incomplete = True
            break
        if isinstance(group, (list, tuple)):
            if len(group) > 512:
                incomplete = True
                continue
            stack.extend(group)
            continue
        if not isinstance(group, dict):
            if group is not None:
                incomplete = True
            continue
        endpoints = group.get("endpoints", {})
        calls = group.get("calls", {})
        if isinstance(endpoints, dict) and isinstance(calls, dict) and len(endpoints) <= 2048:
            for tag, ops in (("spi", ("transfer",)), ("gpio", ("read", "write")),
                             ("pwm", ("pwm",)), ("adc", ("adc",))):
                want = sum(calls[op] for op in ops if type(calls.get(op)) is int)
                found = sum(count for k, count in endpoints.items()
                            if isinstance(k, str) and k.startswith(tag + ":") and type(count) is int)
                if want > found:
                    incomplete = True
        for key in ("bus", "report", "reports", "cases", "scenarios", "summary", "aggregate", "results"):
            if isinstance(group.get(key), (dict, list, tuple)):
                stack.append(group[key])
        for field in ("endpoints", "reads", "writes", "calls"):
            counters = group.get(field, {})
            if not isinstance(counters, dict) or len(counters) > 2048:
                incomplete = True
                continue
            for tag, count in counters.items():
                if not isinstance(tag, str) or type(count) is not int or count < 0:
                    incomplete = True
                    continue
                if not count:
                    continue
                if field == "calls":
                    if tag in ("transfer", "i2c"):
                        activity.add("spi" if tag == "transfer" else "i2c")
                    continue
                if tag.startswith("i2c:"):
                    activity.add("i2c")
                if tag == "uart" and field in ("writes", "reads"):
                    activity.add("TX" if field == "writes" else "RX")
                kind, colon, value = tag.partition(":")
                if kind in numbers and colon:
                    if field != "endpoints" and (not isinstance(endpoints, dict)
                            or type(endpoints.get(tag)) is not int or endpoints[tag] < count):
                        incomplete = True
                    if not re.fullmatch(r"(?:0|[1-9]\d{0,2})", value, re.ASCII) or int(value) >= 255:
                        incomplete = True
                        continue
                    numbers[kind].add(int(value))
                    activity.add(kind)
                    if kind == "gpio" and field in ("writes", "reads"):
                        activity.add((field, int(value)))
    return numbers, activity, incomplete


def _dynamic(assignments, actual, has_internal, incomplete, problems, verified, pending):
    for tag, label in _TAGS.items():
        targets, hits = assignments[tag], actual[tag]
        proven = set()
        for name, pin, bound in targets:
            if pin.value is None:
                pending.append(f"{name} 的 {label} 引脚待核，{pin.evidence}。")
                continue
            proven.add(pin.value)
            if pin.value in hits:
                verified.append(f"{name} · {label} D{pin.value} 与台架调用的编号一致，{pin.evidence}。")
            elif (len(targets) == len(hits) == 1 and not has_internal and not incomplete
                  and (tag in ("spi", "pwm") or bound)):
                problems.append(f"{name} 标为 {label} D{pin.value}，唯一同类台架调用使用 D{next(iter(hits))}。请核对引脚或补充缺失的端点。")
                proven.update(hits)
            else:
                pending.append(f"{name} · 未在台架观察到 {label} D{pin.value}，请核对用例覆盖和引脚映射。")
        extra = sorted(hits - proven)
        if extra:
            values = "、".join(f"D{i}" for i in extra[:20])
            pending.append(f"台架中的 {label} {values} 没有唯一对应的图纸端点，请区分板载器件和外接模块。")


def check(wiring, documents, reports=()):
    """Compare a validated wiring object to trusted U1 documents and Bus reports.

    Each message describes a specific fact. A non-empty 'verified' list does
    not approve other nets, electrical safety, or physical operation.
    """
    problems, verified, pending = [], [], []
    result = dict(problems=problems, verified=verified, pending=pending)
    if not isinstance(wiring, dict) or not isinstance(wiring.get("nets"), list):
        pending.append("缺少结构化接线网络，无法定位板卡引脚。")
        return result
    board = wiring.get("board")
    if not isinstance(board, str) or not board:
        pending.append("请先明确主控模块编号。")
        return result
    db = _Maps(documents, pending)
    if not db.all:
        pending.append("未读到当前主控可解析的引脚定义，请提供对应版本的 variant.h、pins_arduino.h 或明确标注数字脚的原厂引脚表。")
    actual, activity, incomplete = _observations(reports)
    if incomplete:
        pending.append("台架端点统计不完整，无法用缺失的调用判定冲突。")
    firmware = wiring.get("firmware")
    if not isinstance(firmware, dict):
        firmware = {}
    modules = wiring.get("modules", [])
    has_internal = not isinstance(modules, list) or any(isinstance(m, dict) and m.get("builtin") for m in modules)
    used = {}
    assignments, groups = defaultdict(list), defaultdict(set)
    rows = []
    for net in wiring["nets"]:
        if not isinstance(net, dict) or not isinstance(net.get("to"), list):
            pending.append("有网络缺少端点清单。")
            continue
        kind, line = net.get("type"), net.get("line")
        if kind == "internal":
            has_internal = True
        if not isinstance(kind, str) or kind in ("ground", "power", "internal"):
            continue
        contacts = [e for e in [net.get("from"), *net["to"]] if isinstance(e, str) and e.startswith(board + ".")]
        if not contacts:
            continue
        name = _short(net.get("name", "未命名网络"))
        if len(contacts) != 1:
            pending.append(f"{name} 有多个主控端点，请分别核对。")
            continue
        if kind in _OBJECT:
            groups[kind].add(_short(net.get("bus", "")))
        rows.append((kind, _short(line or ""), name, contacts[0]))

    no_calls = set()
    for kind, line, name, end in rows:
        role = (kind, line)
        label = end.split(".", 1)[1]
        identity = name + " · " + _short(end)
        pin = db.terminal(label)
        recorded = name in firmware
        mapped = db.terminal(firmware.get(name)) if recorded else _MISSING
        if recorded and mapped.value is None and firmware[name] != label:
            pending.append(f"{identity} 的程序映射未能解析，{mapped.evidence}。")
        if recorded and pin.value is not None and mapped.value is not None and mapped.value != pin.value:
            problems.append(f"{identity} 指向 D{pin.value}，程序声明为 D{mapped.value}，请同步图纸和固件。")
            continue
        if pin.value is not None:
            previous = used.setdefault(pin.value, identity)
            if previous != identity:
                problems.append(f"Arduino D{pin.value} 在 {previous} 和 {identity} 两个网络中重复占用，请核对别名。")
        if role in _DEFAULTS:
            channel = _OBJECT[kind] + " " + line
            if len(groups[kind]) > 1:
                pending.append(f"{_OBJECT[kind]} 存在多组总线，无法唯一指定默认接口，请逐组核实。")
                continue
            default = db.default(role)
            group = next(iter(groups[kind])).upper()
            if group != _OBJECT[kind].upper() and re.fullmatch(_OBJECT[kind].rstrip("1").upper() + r"\d+", group):
                alternate = db.get((f"PIN_{group}_{line}",))
                if ((alternate.value is not None and alternate.value == pin.value and alternate.value != default.value)
                        or kind != "spi"):
                    pending.append(f"{identity} 标为 {group}，需确认它是否绑定到默认 {_OBJECT[kind]}。")
                    continue
            if default.value is None:
                pending.append(f"{identity} · {channel} 待核，{default.evidence}。")
                continue
            evidence = f"{channel} 默认 D{default.value}（{default.evidence}）"
            if mapped.value is not None and mapped.value != default.value and pin.value is None:
                problems.append(f"{identity} 的程序声明为 D{mapped.value}，与 {evidence} 冲突。")
            elif pin.value is None:
                pending.append(f"{identity} · {evidence}，图纸端点待核，{pin.evidence}。")
            elif pin.value != default.value:
                problems.append(f"{identity} 指向 D{pin.value}，与 {evidence} 冲突。")
            else:
                verified.append(f"{identity} 与 {evidence} 一致。")
            if (line if kind == "uart" else kind) not in activity:
                no_calls.add(channel if kind == "uart" else _OBJECT[kind])
        elif role == ("spi", "CS") or kind in _VARIABLE:
            tag = "spi" if kind == "spi" else _VARIABLE[kind]
            assignments[tag].append((identity, pin, recorded and mapped.value is not None))
        elif recorded:
            pending.append(f"{identity} 没有可用于此类引脚的台架映射。")

    if no_calls:
        pending.append("未观察到 " + "、".join(sorted(no_calls)) + " 的对应台架收发，板级定义不代替运行证据。")
    if not rows:
        pending.append("当前没有可核对的主控外接信号。")
    # A successful GPIO call may be to an on-board device. Only identify it
    # from an unambiguous board definition and a matching transfer direction.
    # Never consume a hit which could instead reveal a miswired external pin.
    gpios = actual["gpio"]
    if not incomplete and all(pin.value in gpios for _, pin, _ in assignments["gpio"]):
        led = db.get(("LED_BUILTIN", "PIN_LED"))
        button = db.get(("BUTTON_BUILTIN", "PIN_BUTTON"))
        for purpose, pin, other, io, opposite in (
                ("板载 LED", led, button, "writes", "reads"),
                ("板载按键", button, led, "reads", "writes")):
            n = pin.value
            if (n is not None and n in gpios and n not in used and other.value != n
                    and (io, n) in activity and (opposite, n) not in activity
                    and not any(n in hits for kind, hits in actual.items() if kind != "gpio")):
                verified.append(f"{purpose} · GPIO D{n} 与台架调用的编号和方向一致，{pin.evidence}。")
                gpios.remove(n)
    _dynamic(assignments, actual, has_internal, incomplete, problems, verified, pending)
    if not (problems or verified or pending):
        pending.append("当前信号没有可核对的默认总线或台架数字引脚。")
    for key, messages in result.items():
        result[key] = list(dict.fromkeys(messages))
    return result
