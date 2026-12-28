"""Device-independent wiring checks. No external binary, account or network."""
import base64
from copy import deepcopy
import hashlib
import json
import re

import pytest

from lab import forge_wiring as fw


def simple():
    return json.loads(fw.GUIDE.splitlines()[1])


def net(name, kind, a, *to, volts=3.3, **more):
    return {"name": name, "type": kind, "volts": volts, "from": a, "to": list(to), **more}


def shared(n=2):
    w = simple()
    template = w["modules"].pop()
    w["modules"].extend(dict(template, id=f"P{i}", address=0x10+i) for i in range(n))
    w["nets"] = [
        net("0V", "ground", "U1.GND", *(f"P{i}.GND" for i in range(n)), volts=0),
        net("V", "power", "U1.3V3", *(f"P{i}.VCC" for i in range(n))),
        net("D", "i2c", "U1.PB7", *(f"P{i}.SDA" for i in range(n)), bus="bus1", line="SDA"),
        net("C", "i2c", "U1.PB6", *(f"P{i}.SCL" for i in range(n)), bus="bus1", line="SCL"),
    ]
    w["firmware"] = {"D": "PB7", "C": "PB6"}
    return w


def test_guide_is_executable_and_totals_are_exact():
    w = simple()
    w["extras"].append(dict(name="跳线", qty=12, price=0.1, stock=2, scope="both"))
    w["extras"].append(dict(name="接头", qty=2, price=3.01, owned=True, scope="pcb"))
    w["budget"] = 14
    original = deepcopy(w)
    assert fw.validate(w) is w
    assert fw.source_refs(w) == [m["source"] for m in w["modules"]]
    s = fw.summary(w)
    assert s["bb"] == 14 and s["pcb"] == 26
    assert s["bb_total"] == 49.2 and s["pcb_total"] == 67.22
    assert [t for t in s["tips"] if "超出" in t] == ["PCB 载板超出补购预算 ¥12.00，请先调整选型或预算。"]
    assert fw.render(w) == fw.render(w)
    assert w == original


@pytest.mark.parametrize("key,value", [
    ("board", "N0"), ("board", None), ("modules", {}), ("modules", []), ("nets", None),
    ("extras", []), ("title", "\0"), ("title", "abc\u202efoo"), ("title", ["X"]),
    ("budget", True), ("budget", -5), ("budget", 0.002), ("budget", float("nan")),
    ("budget", 10**500), ("firmware", []), ("firmware", {"D": "PB0"}), ("firmware", {}),
    ("firmware", {"missing": "PB6"}), ("__proto__", {}),
])
def test_invalid_root_always_gives_value_error(key, value):
    with pytest.raises(ValueError):
        fw.validate(dict(shared(), **{key: value}))


@pytest.mark.parametrize("area,index,key,value", [
    ("modules", 0, "name", "主控"),
    ("modules", 1, "id", "u1"),
    ("modules", 1, "role", ""),
    ("modules", 1, "source", "https://example.invalid"),
    ("modules", 1, "source", "0" * 23),
    ("modules", 1, "source", "F" * 24),
    ("modules", 1, "price", True),
    ("modules", 1, "price", float("inf")),
    ("modules", 1, "owned", 1),
    ("modules", 1, "pins", ["vcc", "GND", "sda"]),
    ("modules", 1, "pins", ["SDA", "sda"]),
    ("modules", 1, "logicV", 5),
    ("modules", 1, "powerV", 1.8),
    ("modules", 2, "address", "0x10"),
    ("modules", 2, "address", 0x78),
    ("modules", 2, "address", True),
    ("modules", 1, "address", "16"),
    ("nets", 2, "volts", 0),
    ("nets", 2, "volts", 5),
    ("nets", 2, "line", "SCL"),
    ("nets", 2, "line", "MOSI"),
    ("nets", 2, "bus", "other"),
    ("nets", 0, "volts", 1),
    ("nets", 0, "type", "power"),
    ("nets", 1, "volts", 5),
    ("nets", 1, "name", "0V"),
    ("nets", 1, "from", "U1.GND1"),
    ("nets", 1, "from", "U1.gnd"),
    ("nets", 0, "to", ["P1.VDD", "P0.GND"]),
    ("nets", 0, "to", ["P1.GND"]),
    ("nets", 1, "to", ["P1.VCC", "P1.VCC", "P0.VCC"]),
    ("nets", 1, "to", []),
    ("nets", 3, "to", ["P1.SCL"]),
    ("nets", 2, "from", "P0.SDA"),
    ("nets", 2, "from", "U1.scl"),
    ("nets", 2, "to", ["U5.SDA"]),
    ("nets", 3, "from", "PB6"),
    ("nets", 1, "from", 1234),
    ("nets", 1, "source", "invalid"),
    ("nets", 1, "to", [None]),
    ("nets", 1, "to", ["P0."]),
    ("nets", 1, "line", "SDA"),
    ("extras", 1, "scope", "both"),
    ("extras", 1, "qty", True),
    ("extras", 1, "qty", -1),
    ("extras", 1, "stock", 2),
    ("extras", 1, "price", "8"),
    ("extras", 1, "price", 2.001),
])
def test_invalid_networks_and_bom(area, index, key, value):
    w = shared()
    w[area][index][key] = value
    with pytest.raises(ValueError):
        fw.validate(w)


def test_i2c_address_scope_and_pin_constraints():
    w = shared()
    w["modules"][0].update(pins=["PB6", "PB7", "3V3", "GND", "SCL2", "SDA2"], logicV=3.3)
    w["modules"][1].update(address="0x3C", pins=["SCL", "SDA", "GND", "VCC"], powerV=3.3)
    w["modules"][2]["address"] = 60
    with pytest.raises(ValueError, match="冲突"):
        fw.validate(w)
    for row in w["nets"][2:4]:
        other = row["to"].pop()
        w["nets"].append(net(row["name"]+"2", "i2c", "U1."+row["line"]+"2", other,
                             bus="bus2", line=row["line"]))
    assert fw.validate(w)
    w["nets"][0]["source"] = "9c" * 12
    w["extras"][0]["source"] = "a2" * 12
    assert fw.source_refs(w) == [w["modules"][0]["source"], w["modules"][1]["source"],
                                 "9c" * 12, "a2" * 12]


def test_spi_and_uart_including_one_way():
    w = shared()
    w["nets"] = w["nets"][:2]
    w.pop("firmware")
    w["nets"] += [
        net("CLK", "spi", "U1.SCK", "P0.CLK", "P1.SCK", line="SCK", bus="SPI1"),
        net("OUT", "spi", "U1.MOSI", "P0.DI", "P1.DI", line="MOSI", bus="SPI1"),
        net("CS0", "spi", "U1.CS0", "P0.CS", line="CS", bus="SPI1"),
    ]
    with pytest.raises(ValueError, match="片选"):
        fw.validate(w)
    w["nets"].append(net("CS1", "spi", "U1.CS1", "P1.CS", line="CS", bus="SPI1"))
    assert fw.validate(w)
    w["nets"].append(net("RX", "uart", "P1.TX", "U1.RX", line="RX", bus="UART1"))
    assert fw.validate(w)
    w["nets"].append(net("TX", "uart", "U1.TX", "P1.RX", line="TX", bus="UART1"))
    assert fw.validate(w)
    w["nets"][-1]["to"] = ["P1.TXD"]
    with pytest.raises(ValueError, match="UART"):
        fw.validate(w)
    w["nets"][-1].update(to=["P1.RX"], bus="SPI1")
    with pytest.raises(ValueError, match="混用"):
        fw.validate(w)


def test_builtin_self_powered_passive():
    w = simple()
    w["modules"][1].update(builtin=True, price=0)
    w["nets"] = [net("SIGNAL", "internal", "U1.PA0", "U2.OUT")]
    plan = fw._assembly(fw.validate(w))
    assert plan["nets"][0]["sys"] and not plan["boards"] and not plan["nets"][0]["pcb"]
    w.pop("firmware")
    w["nets"] = []
    assert fw.render(w)
    w = simple()
    w["nets"].pop()
    with pytest.raises(ValueError, match="电源"):
        fw.validate(w)
    w["modules"][1]["supply"] = "external"
    assert fw.validate(w)
    w["nets"].pop(0)
    w["modules"][1]["supply"] = "passive"
    assert fw.validate(w)


def assert_connected_plan(w):
    plan = fw._assembly(fw.validate(w))
    occupied, jacks, clusters = set(), set(), {}
    for n in plan["nets"]:
        if n["type"] == "internal":
            continue
        ends = [n["from"], *n["to"]]
        assert [wire["a"] for wire in n["pcb"]] == ends
        assert [wire["a"] for wire in n["bb"] if not wire.get("bridge")] == ends
        for item in n["pcb"]:
            uid = item["a"].split(".")[0]
            assert item["b"] not in jacks and item["b"].startswith(plan["jacks"][uid]+".")
            jacks.add(item["b"])
        islands = set()
        bridges = []
        for item in n["bb"]:
            spots = [item["a"], item["b"]] if item.get("bridge") else [item["b"]]
            ids = []
            for hole in spots:
                assert hole not in occupied
                occupied.add(hole)
                m = re.fullmatch(r"B(\d+)\.([A-J])(\d+)", hole)
                page, row, col = int(m[1]), m[2], int(m[3])
                assert page == n["page"] and 1 <= col <= plan["boards"][page-1]
                group = (page, row in "ABCDE", col)
                assert clusters.setdefault(group, n["name"]) == n["name"], "two nets shorted"
                islands.add(group)
                ids.append(group)
            if len(ids) == 2:
                bridges.append(ids)
        reachable = {next(iter(islands))}
        for _ in range(len(bridges)):
            for edge in bridges:
                if reachable.intersection(edge):
                    reachable.update(edge)
        assert islands == reachable
    return plan


def test_hole_allocation_handles_fanout_and_page_boundaries():
    for n in range(1, 32):
        assert_connected_plan(shared(n))
    w = shared(1)
    # Include additional ground and supply pin names on the same modules.
    for i in range(124):
        w["nets"].append(net("NET"+str(i), "gpio", "U1.P"+str(i), "P0.P"+str(i)))
    assert len(assert_connected_plan(w)["boards"]) == 3
    w = simple()
    w["nets"][0]["to"].extend("U2.GND"+str(i) for i in range(62))
    assert_connected_plan(w)


def test_html_is_self_contained_escapes_data_and_pins_exact_script():
    bad = "</script><img src=x onerror=alert(1)><script>fetch('evil') & 中文"
    w = simple()
    w.update(title=bad)
    w["modules"][0]["role"] = bad
    w["extras"][1]["name"] = "=1+1"
    html = fw.render(w)
    assert bad not in html
    assert html.count("</script>") == 2
    raw = html.split('id="data">')[1].split("</script>")[0]
    data = json.loads(raw)
    assert data["title"] == bad and data["modules"][0]["role"] == bad
    assert data["report"]["bb"] == 13
    script = html.split("<script>")[1].split("</script>")[0]
    digest = base64.b64encode(hashlib.sha256(script.encode()).digest()).decode()
    assert "script-src 'sha256-" + digest + "'" in html
    assert "default-src 'none'" in html
    for dangerous in ("innerHTML", "document.write", "eval(", "new Function", "fetch(", "localStorage"):
        assert dangerous not in script
    assert "http://" not in html.replace("http://www.w3.org/2000/svg", "")
    assert "https://" not in html
