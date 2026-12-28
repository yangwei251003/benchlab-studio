"""Synthetic board evidence and endpoint reports. No SDK, compiler or network."""
from copy import deepcopy

import pytest

from lab.forge_pinmap import check


def sources(text, name="variant.h", ref="ref01"):
    return {ref: {"title": name, "url": "https://vendor.invalid/variants/" + name, "text": text}}


def wire(kind, pin, line="", *, name="", bus="link", reverse=False):
    a, b = "MC." + str(pin), "DEVICE." + (line or "SIGNAL")
    if reverse:
        a, b = b, a
    return {"type": kind, "line": line, "name": name or line or kind, "bus": bus, "from": a, "to": [b]}


def drawing(*rows, **extra):
    return {"board": "MC", "nets": list(rows), **extra}


def sda(pin):
    return drawing(wire("i2c", pin, "SDA"))


def do_sda(pin, text, report=()):
    return check(sda(pin), sources(text), report)


def guard(text):
    return "#ifndef _VARIANT_SYNTHETIC_\n#define _VARIANT_SYNTHETIC_\n" + text + "\n#endif\n"


DECL = r"""
#pragma once
#define PIN_A0 31ul
#define PIN_A1 (PIN_A0 + 1U)
#undef A0
static const uint8_t A0 = PIN_A0;
static const uint8_t A1 = PIN_A1;
#define WIRE_SDA_PIN PIN_A0
#define WIRE_SCL_PIN ((PIN_A1))
static const uint8_t SDA = WIRE_SDA_PIN;
static const uint8_t SCL = WIRE_SCL_PIN;
#define PIN_SPI_MISO 0x21u
#define PIN_SPI_MOSI (34ul)
#define PIN_SPI_SCK \
   (35U)
#ifdef __cplusplus
#define PIN_SERIAL1_RX (36u)
#define PIN_SERIAL1_TX 37
#endif
#define PIN_SPI1_SCK (42)
#define PIN_WIRE1_SDA (43)
#define PIN_SERIAL2_TX (44)
#define PIN_SPI_SS 38
#define PAD_SERIAL1_TX 74
#define SERIAL_PORT_HARDWARE Serial1
"""


def test_aliases_and_counters_are_separate_proofs():
    w = drawing(wire("i2c", "A0", "SDA"), wire("i2c", "A1 / SCL", "SCL"),
                wire("spi", "D33", "MISO", reverse=True), wire("spi", "D34", "MOSI"),
                wire("spi", "35", "SCK"), wire("spi", "D50", "CS"),
                wire("uart", "D36", "RX", reverse=True), wire("uart", "D37", "TX"),
                wire("analog", "D13"), wire("pwm", "D14"), wire("gpio", "D15"))
    reports = [
        {"endpoints": {"i2c:0x20": 4, "spi:50": 3, "uart": 8, "gpio:15": 1},
         "calls": {"serialRead": 4, "serialWrite": 2, "transfer": 3, "i2c": 4},
         "reads": {"uart": 1}, "writes": {"uart": 2}},
        {"endpoints": {"adc:13": 1, "pwm:14": 2}, "calls": {"adc": 1, "pwm": 2}},
    ]
    docs = sources(DECL, "pins_arduino.h")
    inputs = deepcopy((w, docs, reports))
    result = check(w, docs, reports)
    assert set(result) == {"verified", "pending", "problems"}
    assert not result["problems"] and not result["pending"]
    assert len(result["verified"]) == 11
    text = "\n".join(result["verified"])
    assert "Wire SDA 默认 D31" in text and "Wire SCL 默认 D32" in text
    assert "Serial1 TX 默认 D37" in text and "Serial1 RX 默认 D36" in text
    assert "SPI CS D50" in text and "D38" not in text
    assert "ref01 L" in text
    assert inputs == (w, docs, reports)
    assert check(w, docs, {"cases": [{"bus": r} for r in reports]}) == result


@pytest.mark.parametrize("literal, expected", [
    ("(0ul)", 0), ("12", 12), ("((12U))", 12), ("(0X3FUL)", 63), ("(0b1010u)", 10),
    ("(BASE + 0x02U)", 33), ("(BASE) + (4u)", 35), ("ALIAS", 31),
])
def test_extract_only_literals_or_explicit_aliases(literal, expected):
    text = "#define BASE 31\n#define ALIAS (BASE)\n#define PIN_WIRE_SDA " + literal
    result = do_sda("D" + str(expected), text, {"endpoints": {"i2c:0x31": 1}})
    assert not result["problems"] and not result["pending"] and len(result["verified"]) == 1
    mismatch = do_sda("D87", text)
    assert len(mismatch["problems"]) == 1 and f"D{expected}" in mismatch["problems"][0]


@pytest.mark.parametrize("expression", [
    "F(19)", "010", "(unsigned)18", "NOT_A_PIN", "255", "0xFFU", "-1", "16 - 1",
    "PORT_NUM(0, 7)", "34/2", "sizeof(int)", "19 || 18", "10 + 5", "14u << 1",
    "(4U) ;", "(14)?2:3", "((19)", "0x22Y", "16u/**/l", "77+unknown", "1.0",
    "0b100011111111", "WRAP", "INVALID", "GPIO_7", "GPIO_BASE + 2U", "0x1e9",
    '"D7"', '"#define PIN_WIRE_SDA 50"', "__import__('os').system('ignored')",
])
def test_no_evaluation_or_numeric_guess(expression):
    # A wrapped alias would map outside the supported range.
    text = "#define GPIO_BASE 254\n#define WRAP (GPIO_BASE+1)\n#define INVALID INVALID\n"
    result = do_sda("D7", text + "#define PIN_WIRE_SDA " + expression)
    assert result["pending"] and not result["problems"] and not result["verified"]


def test_lexical_boundaries_and_scope():
    text = r"""
/* #define PIN_WIRE_SDA 91
   #define SDA 92 */
const char *s = "#define PIN_WIRE_SDA 93 and //";
void example() {
  static const uint8_t SDA = 44;
}
// comment continues \
#define SDA 94
#if 0
#define PIN_WIRE_SDA 95
#endif
#ifdef __cplusplus
extern "C" {
#endif
static constexpr unsigned int SDA = (62u); // not 96
#ifdef __cplusplus
}
#endif
"""
    doc = guard(text)
    result = do_sda("D62", doc)
    assert result["verified"] and not result["problems"]
    assert any("台架" in s for s in result["pending"])
    assert do_sda("D94", doc)["problems"]


@pytest.mark.parametrize("text", [
    "#if MODE\n#define SDA 12\n#else\n#define SDA 13\n#endif",
    "#ifdef ALT_PIN\n#define SDA 12\n#endif",
    "#ifndef SPECIAL\n#define SPECIAL\n#define SDA 12\n#endif",
    "#define PIN_WIRE_SDA (12)\n#if ALT\n#undef PIN_WIRE_SDA\n#define PIN_WIRE_SDA 14\n#endif",
    "#define SDA 12\n#define SDA 13",
    "#define SDA 12\n#undef SDA",
    "#define PIN_WIRE_SDA 12\n#define SDA 15",
    "#define PIN_WIRE_SDA 12\n#define PIN_WIRE_SCL 12",
    "#define PIN_WIRE1_SDA 12\n#define SDA1 12",
    "#define SDA PIN_OTHER\n#define PIN_OTHER SDA",
    "#define SDA F\n#define F(y) 12",
    "#define SDA 12\n#if SOMETHING",
    "#define SDA 12\n#endif",
    "#define SDA 12\n/* broken",
    'const char *obj = R"(\\n#define SDA 12\\n)";',
    "#define SDA 20\n" + "A" * 9000,
])
def test_conditional_duplicate_or_ambiguous_is_pending(text):
    result = do_sda("D78", text)
    assert result["pending"] and not result["problems"] and not result["verified"]


def test_compare_sources_without_cross_file_alias_or_earliest_wins():
    docs = {**sources("#define SDA 17"), **sources("#define PIN_WIRE_SDA 18", ref="ref02")}
    a = check(sda("D42"), docs)
    b = check(sda("D42"), dict(reversed(list(docs.items()))))
    for answer in [a, b]:
        assert not answer["problems"] and not answer["verified"]
        assert any("不唯一" in msg for msg in answer["pending"])
    docs = {**sources("#define SDA OFFSET"), **sources("#define OFFSET 5", ref="ref02")}
    assert check(sda("D42"), docs)["pending"] and not check(sda("D42"), docs)["problems"]


def test_pinout_rows_no_prose_or_adjacent_lines():
    text = "D63 | A4 | SDA\nSCL / D64\nD65 Serial1 TX\nSerial1.RX D66\nD71 SPI SCK"
    w = drawing(wire("i2c", "A4", "SDA"), wire("i2c", "D64", "SCL"),
                wire("uart", "D65", "TX"), wire("uart", "D66", "RX"),
                wire("spi", "D71", "SCK"))
    q = check(w, sources(text, "Official Pinout.pdf"))
    assert len(q["verified"]) == 5 and not q["problems"]
    for paragraph in ("D18\nSDA", "maybe SDA on D18", "D18 D19 SDA", "GPIO18 SDA",
                      "D18 | SDA1", "D18 SDA SCL", "// D18 SDA", "D18 3V3 SDA"):
        result = check(sda("D72"), sources(paragraph, "pinout.pdf"))
        assert result["pending"] and not result["verified"] and not result["problems"]


def test_controller_instance_is_not_arduino_serial_number():
    w = drawing(wire("uart", "D7", "TX"), wire("uart", "D8", "RX"))
    docs = sources("#define UART1_TX_PIN 87\n#define UART1_RX_PIN 88\n#define PIN_SERIAL_TX 56")
    result = check(w, docs, {"reads": {"uart": 1}, "writes": {"uart": 1}})
    assert not result["verified"] and not result["problems"]
    assert any("UART1" in x and "Serial1" in x for x in result["pending"])
    verified = check(w, sources("#define SERIAL1_TX_PIN 7\n#define SERIAL1_RX_PIN 8"),
                     {"calls": {"serialWrite": 2}, "writes": {"usb": 2}})
    assert len(verified["verified"]) == 2 and any("台架" in x for x in verified["pending"])


def test_only_match_unique_host_bus_not_other_nodes():
    w = drawing(wire("i2c", "D51", "SDA", bus="abc"), wire("i2c", "D53", "SDA", bus="xyz"))
    assert not check(w, sources(DECL))["problems"]
    assert any("多组" in x for x in check(w, sources(DECL))["pending"])
    w = drawing({"name": "local", "type": "i2c", "line": "SDA", "from": "X.D17", "to": ["Y.SDA"]})
    result = check(w, sources(DECL))
    assert not result["problems"] and not result["verified"] and result["pending"]


@pytest.mark.parametrize("kind,line,bus,pin", [
    ("spi", "SCK", "SPI1", "D42"),
    ("i2c", "SDA", "Wire1", "D43"),
    ("uart", "TX", "Serial2", "D44"),
])
def test_explicit_alternate_object_does_not_prove_default_bus(kind, line, bus, pin):
    w = drawing(wire(kind, pin, line, bus=bus))
    result = check(w, sources(DECL))
    assert not result["problems"] and not result["verified"] and result["pending"]


def test_independent_program_and_alias_problems():
    w = drawing(wire("i2c", "A0", "SDA"), wire("gpio", "D31"))
    result = check(w, sources(DECL))
    assert len(result["problems"]) == 1 and "重复占用" in result["problems"][0]
    w = drawing(wire("i2c", "D31", "SDA"), firmware={"SDA": "A1"})
    result = check(w, sources(DECL))
    assert result["problems"] and "程序声明" in result["problems"][0]
    w = drawing(wire("i2c", "D31", "SDA"), firmware={"SDA": "A0"})
    assert not check(w, sources(DECL))["problems"]
    # This D-label is an explicit variant alias, not the suffix's number.
    docs = sources("#define PIN_D9 31\n#define PIN_WIRE_SDA 31")
    assert check(sda("D9"), docs)["verified"]
    assert check(sda("9"), docs)["problems"]
    w = drawing(wire("i2c", "SDA", "SDA"), firmware={"SDA": "D29"})
    assert check(w, docs)["problems"]


def test_explicit_board_aliases_and_file_guard():
    text = "#if !defined(SYNTHETIC_PINS_H)\n#define SYNTHETIC_PINS_H\n" + DECL + "\n#endif"
    assert do_sda("SDA", text)["verified"]
    assert do_sda("A0", text)["verified"]
    assert do_sda("A0", text.replace("PIN_A0 31ul", "PIN_A0 41ul"))["verified"]
    assert do_sda("D31", text.replace("PIN_A0 31ul", "PIN_A0 41ul"))["problems"]
    # No independent evidence tying a symbolic silk label to that pin.
    symbolic = do_sda("SDA", "#define PIN_WIRE_SDA 25")
    assert not symbolic["verified"] and "D25" in symbolic["pending"][0]


def test_never_treat_example_code_or_table_comments_as_a_header():
    for text in ("\x60\x60\x60c\n#define SDA 8\n\x60\x60\x60", "<html>\n#define SDA 19\n</html>"):
        r = do_sda("D32", text)
        assert r["pending"] and not r["problems"] and not r["verified"]
    r = check(sda("D32"), sources("// D18 SDA\nD31 SCL", "board_pinout.pdf"))
    assert r["pending"] and not r["problems"] and not r["verified"]


@pytest.mark.parametrize("pin",["GPIO31", "PB31", "SDA1", "A12", "J2.31", "SD", "D31/D32", "31 ?", "D255"])
def test_unresolved_physical_label_cannot_pass_or_block(pin):
    result = do_sda(pin, DECL)
    assert result["pending"] and not result["verified"] and not result["problems"]


@pytest.mark.parametrize("kind,signal,tag", [
    ("spi","CS","spi"), ("analog","","adc"), ("gpio","","gpio"), ("pwm","","pwm"),
])
def test_one_observed_assignment_vs_multiple_unbound_calls(kind, signal, tag):
    name = signal or kind
    w = drawing(wire(kind, "D46", signal), firmware={name: "D46"})
    one = {"endpoints": {tag+":36": 2}, "calls": {}, "reads": {}, "writes": {}}
    more = {"endpoints": {tag+":37": 3}}
    result = check(w, sources(DECL), one)
    assert len(result["problems"]) == 1 and "D36" in result["problems"][0] and "D46" in result["problems"][0]
    multi = check(w, sources(DECL), [one, more])
    assert multi["pending"] and not multi["problems"] and not multi["verified"]
    w["modules"] = [{"id":"embedded", "builtin": True}]
    embedded = check(w, sources(DECL), one)
    assert not embedded["problems"] and not embedded["verified"]


def test_incomplete_counter_is_never_a_negative_proof():
    w = drawing(wire("spi", "D44", "CS"))
    for stats in [
        {"calls": {"transfer": 4}, "endpoints": {"spi:38": 1}},
        {"reads": {"spi:38": 1}, "calls": {"transfer": 2}},
        {"endpoints": {"spi:38": True}}, {"endpoints": {"spi:-1": 1}},
        {"calls": {"mode": 5}}, {"endpoints": {"spi": 1}}, {"endpoints": {"adc:38": 1}},
        {"endpoints": {"spi:255": 1}}, None, {"calls": ["x"]},
    ]:
        result = check(w, sources(DECL), stats)
        assert not result["problems"] and not result["verified"] and result["pending"]
    # The symbol SS is only relevant when the wiring explicitly uses it.
    assert check(w, sources(DECL), {"endpoints": {"spi:44": 1}})["verified"]


def test_no_fake_pins_from_i2c_address_or_generic_port_or_sd_mount():
    report = {"calls": {"i2c": 5, "serialWrite": 2, "sdMount": 1},
              "endpoints": {"i2c:0x2d": 5, "sd": 1, "usb": 2, "gpio": 2},
              "writes": {"usb": 2}}
    w = drawing(wire("gpio", "D45"))
    result = check(w, sources(DECL), report)
    assert not result["problems"] and not result["verified"] and result["pending"]
    assert not check(w, sources(DECL), {"endpoints": {"gpio:33": 1}})["problems"]


def test_empty_or_bounded_inputs_remain_pending():
    w = sda("D11")
    for headers in [{}, None, {"d": None}, {"a": {"text": None}}, sources("a"*515000),
                    sources("#define SDA 32\n\x00"), {str(i):{} for i in range(67)}]:
        result = check(w, headers)
        assert result["pending"] and not result["verified"] and not result["problems"]
    for raw in ({}, {"nets": []}, drawing(), drawing(None), None):
        result = check(raw, {})
        assert result["pending"] and not result["verified"] and not result["problems"]



@pytest.mark.parametrize("alias,field,label", [
    ("LED_BUILTIN", "writes", "板载 LED"), ("BUTTON_BUILTIN", "reads", "板载按键")])
def test_board_io_without_a_cable_needs_direction_and_unambiguous_header(alias,field,label):
    io={"endpoints":{"gpio:23":1},field:{"gpio:23":1}}
    head=f"#define PIN_D23 (23UL)\n#define {alias} PIN_D23\n"
    plan=drawing(wire("i2c","D31","SDA"))
    report=check(plan,sources(DECL+head),[io])
    assert any(label in s and "D23" in s for s in report["verified"])
    assert not any("D23" in s for s in report["pending"])
    for info,src in [
        ({"endpoints":{"gpio:23":1}},head),
        ({"endpoints":{"gpio:23":2},"reads":{"gpio:23":1},"writes":{"gpio:23":1}},head),
        (io,head+f"#define {alias} 18\n"),
        (io,"#define LED_BUILTIN 23\n#define BUTTON_BUILTIN 23\n")]:
        result=check(plan,sources(DECL+src),[info])
        assert any("D23" in s for s in result["pending"])
        assert all(label not in s for s in result["verified"])


def test_onboard_alias_does_not_mask_the_wrong_external_pin():
    diagram=drawing(wire("gpio","D5",name="ENABLE"),firmware={"ENABLE":"D5"})
    report=check(diagram,sources("#define LED_BUILTIN 22\n"),
                 [{"endpoints":{"gpio:22":2},"writes":{"gpio:22":2}}])
    assert report["problems"]
    assert not any("板载 LED" in s for s in report["verified"])
