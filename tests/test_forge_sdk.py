"""Network-free invariants for the signed Arduino ARM and classic AVR adapter."""
from __future__ import annotations

import hashlib
import json
import os
from pathlib import Path
import struct
import threading
import zipfile

import pytest

from lab import forge_sdk as sdk


def _record(data, name):
    return dict(url="http://downloads.arduino.cc/cores/" + name,
                archiveFileName=name, checksum="SHA-256:" + hashlib.sha256(data).hexdigest(), size=len(data))


@pytest.fixture
def depot(tmp_path):
    # Invented release. No code from the test archive may be executed.
    w = object.__new__(sdk._Depot)
    w.root = tmp_path
    w.data = tmp_path / "data"
    w.archives = tmp_path / "archives"
    w.archives.mkdir()
    w.online = False
    w.cancel = None
    w.notify = lambda _: None
    a = w.archives / "unit.zip"
    with zipfile.ZipFile(a, "w") as z:
        z.writestr("vendor/boards.txt", "#old.name=Ignored\nS0.name=Arduino Unit Sky\n"
                   "S0.build.mcu=cortex-m3\nS0.build.variant=SKY\nS0.upload.maximum_size=81920\n"
                   "S0.upload.maximum_data_size=4096\nS1.name=Reserve\nS1.hide=true\n"
                   "S2.name=Arduino Unit Deep\nS2.upload.maximum_size=524288\n")
        z.writestr("vendor/platform.txt", "name=Test Arm\n")
        z.writestr("../unexpected.txt", "do not extract")
    item = _record(a.read_bytes(), a.name)
    core = dict(item, architecture="future", version="3.19.1", name="Future ARM",
                boards=[{"name": "Arduino Unit Sky"}, {"name": "Unit Deep"}],
                toolsDependencies=[dict(name="arm-none-eabi-gcc", version="1.2.3", packager="arduino")])
    native = dict(_record(b"tool", "compiler.zip"), host="x86_64-mingw32")
    w.package = dict(name="arduino", platforms=[dict(core, version="3.9.3"), core, dict(core, architecture="old", deprecated=True)],
                     tools=[dict(name="arm-none-eabi-gcc", version="1.2.3", systems=[native])])
    w.index_sha = "a" * 64
    return w


def test_future_arch_before_installation(depot):
    choices = depot.search("future")
    assert [b["fqbn"] for b in choices] == ["arduino:future:S0", "arduino:future:S2"]
    sky = choices[0]
    assert sky["support"] == "available" and sky["version"] == "3.19.1"
    assert (sky["ram"], sky["flash"]) == (4096, 81920)
    assert sky["source"].startswith("https://downloads.arduino.cc/")
    assert depot.search("Unit sky") == depot.search(sky["fqbn"]) == [sky]
    assert not (depot.root / "unexpected.txt").exists()
    assert not depot.search("old")
    assert not depot.search("not a board")
    assert depot.search("") == choices
    with pytest.raises(ValueError, match="尚未安装"):
        depot.ensure(sky["fqbn"], sky["version"], [])
    with pytest.raises(ValueError, match="FQBN"):
        depot.ensure("arduino:future:Unknown", "", [])
    with pytest.raises(ValueError, match="版本"):
        depot.ensure(sky["fqbn"], "1.0.0", [])


def test_unsupported_release_cannot_block_or_claim_other_boards(depot):
    original = depot.search("")
    source = depot.package["platforms"][1]
    depot.package["platforms"].extend((
        dict(source, architecture="other", url="https://example.invalid/core.zip"),
        dict(source, architecture="missing", toolsDependencies=[
            dict(name="arm-none-eabi-gcc", packager="arduino", version="8.8.8")]),
    ))
    assert depot.search("") == original
    with pytest.raises(ValueError, match="官方来源"):
        depot.search("other")
    with pytest.raises(ValueError, match="Windows"):
        depot.search("missing")


def test_index_context_not_a_fabricated_fqbn(depot):
    (depot.archives / "unit.zip").rename(depot.root / "moved.zip")
    row, = depot.search("Unit Deep")
    assert row["support"] == "index_only" and not row["fqbn"]
    assert "Unit Deep" in row["boards"]


def test_tamper_after_lookup(depot):
    assert depot.search("future")
    archive = depot.archives / "unit.zip"
    archive.write_bytes(archive.read_bytes() + b"x")
    with pytest.raises(ValueError, match="校验"):
        depot.search("future")


def test_installed_recipe_matches_signed_archive(depot):
    row = depot.package["platforms"][1]
    names, fields = depot._records(row)
    target = depot._hardware(row)
    target.mkdir(parents=True)
    (target / "installed.json").write_text(json.dumps({"packages": [depot.package]}), encoding="utf8")
    for name, data in fields.items():
        (target / name).write_bytes(data)
    assert depot._installed(row, fields)
    assert depot.search(names[0]["fqbn"])[0]["support"] == "installed"
    (target / "platform.local.txt").write_text("edited", encoding="utf8")
    with pytest.raises(ValueError, match="变更"):
        depot.search("future")


@pytest.mark.parametrize("name", ["community:future:S0", "arduino:future:evil:menu=value",
                                  "arduino:future:S0 --upload", "arduino:future:../x", "arduino:future:S0\n"])
def test_untrusted_board_no_network(name, monkeypatch):
    monkeypatch.setattr(sdk, "_session", lambda *a: pytest.fail("must reject before launching a process"))
    with pytest.raises(ValueError):
        sdk.ensure(name)


@pytest.mark.parametrize("arg", [dict(version="3.1.1 --upload"), dict(libs=["SomeMadeUpLibrary"]),
                                 dict(libs=["../../untrusted"]), dict(libs=["RTCZero"])])
def test_no_cli_injection(arg):
    with pytest.raises(ValueError):
        sdk.ensure("arduino:future:S0", **arg)


@pytest.mark.parametrize("source", [{"Main.ino": "", "../app.h": "x"}, {"Main.ino": "", "sketch.yaml": "x"},
                                    {"Main.ino": "\0"}, {"Main.ino": "x" * 500001}, {"drivers.h": ""}])
def test_only_a_single_fixed_sketch(source, tmp_path):
    with pytest.raises(ValueError):
        sdk.compile_firmware("arduino:future:S0", source, tmp_path, online=True)


def test_only_official_windows_payload(depot):
    core = depot.package["platforms"][1]
    selected, = sdk._toolchain(depot.package, core)
    assert selected["url"] == "https://downloads.arduino.cc/cores/compiler.zip"
    for change in [dict(url="https://downloads.arduino.cc.invalid/core.zip"),
                   dict(checksum="MD5:aa"), dict(size=0), dict(archiveFileName="../file.zip")]:
        with pytest.raises(ValueError):
            sdk._source(dict(core, **change))
    depot.package["tools"][0]["systems"][0]["host"] = "linux"
    with pytest.raises(ValueError, match="Windows"):
        list(sdk._toolchain(depot.package, core))


def test_cli_must_attest_exact_package_index(depot, monkeypatch):
    depot.data.mkdir()
    for name in ("package_index.json", "library_index.json"):
        (depot.data / name).write_text('{"packages":[{"name":"arduino"}]}', encoding="utf8")
        (depot.data / (name + ".sig")).write_bytes(b"sig")
    path = depot.data / "package_index.json"
    event = dict(msg="Checking signature", index=str(path), signatureFile=str(path)+".sig", trusted=True)

    def read(args, log, seconds):
        assert args == ["core", "list"]
        log.write_text(json.dumps(event), encoding="utf8")
    monkeypatch.setattr(depot, "_invoke", read)
    assert depot._read_index()[1] == sdk._sha(path)
    for change in (dict(trusted=False), dict(trusted="true"), dict(trusted=True, index="other")):
        event.update(change)
        with pytest.raises(ValueError, match="签名"):
            depot._read_index()


def test_cache_cancellation_integrity_and_retry(tmp_path, monkeypatch):
    monkeypatch.setenv("BENCHLAB_ARCHIVES", str(tmp_path))
    data = b"known"
    sha = hashlib.sha256(data).hexdigest()
    source = tmp_path / (sha + ".archive")
    dest = tmp_path / "target.zip"
    dest.write_bytes(b"old")
    source.write_bytes(b"unexpected")
    stop = threading.Event()
    stop.set()
    with pytest.raises(InterruptedError):
        sdk._archive("https://downloads.arduino.cc/unit.zip", sha, dest, True, stop)
    stop.clear()
    with pytest.raises(ValueError, match="SHA-256"):
        sdk._archive("https://downloads.arduino.cc/unit.zip", sha, dest, True, stop)
    assert dest.read_bytes() == b"old"
    source.write_bytes(data)
    assert sdk._archive("https://downloads.arduino.cc/unit.zip", sha, dest, True, stop) == dest
    assert dest.read_bytes() == data
    assert sdk._archive("https://downloads.arduino.cc/unit.zip", sha, dest, False, stop) == dest


def test_previous_pair_restored_if_image_is_busy(tmp_path, monkeypatch):
    old = {"firmware.elf": b"old elf", "firmware.bin": b"old binary"}
    sdk._publish(tmp_path, old)
    original = sdk.replace_file

    def busy(src, dst):
        if dst.name == "firmware.bin":
            raise OSError("held by another app")
        original(src, dst)

    monkeypatch.setattr(sdk, "replace_file", busy)
    with pytest.raises(OSError):
        sdk._publish(tmp_path, {name: b"new" for name in old})
    assert {p.name: p.read_bytes() for p in tmp_path.iterdir()} == old


def test_no_empty_sdk_setup_offline(tmp_path, monkeypatch):
    root = tmp_path / "unconfigured"
    monkeypatch.setenv("BENCHLAB_TOOLS", str(root))
    assert sdk.discover("Unit Sky", online=False) == []
    with pytest.raises(ValueError):
        sdk.ensure("arduino:future:S0", online=False)
    assert not root.exists()


def test_compile_diagnostic_uses_relative_location():
    message = sdk._diagnostic({"builder_result": {"diagnostics": [
        {"severity": "ERROR", "file": str(Path.home() / "bench.cpp"), "line": 21, "message": "bad type"}
    ]}})
    assert message == "bench.cpp:21 bad type"


@pytest.mark.parametrize(("flags","names"), [
    ("-O binary", []),
    ('"C:/Program Files/bin/arm-none-eabi-objcopy" -O binary -j .text -j .data', [".text", ".data"]),
    ("-j.text --only-section=.rodata --only-section .data", [".text", ".rodata", ".data"]),
])
def test_bin_recipe_discriminates_explicit_load_sections(flags, names):
    props = {"recipe.objcopy.bin.pattern": flags, "recipe.objcopy.hex.pattern": "-j .irrelevant"}
    assert sdk._image_sections(props) == names


def test_ambiguous_section_pattern_is_rejected():
    with pytest.raises(ValueError):
        sdk._image_sections({"compiler.elf2hex.bin.flags": "-j .text.*"})


def test_linker_capacity_excludes_aliases_and_reservations():
    script = b"""
    MEMORY {
        ROM (rx) : ORIGIN = 0x00000000 + 0x2000, LENGTH = 0x40000-0x2000 /* 8K reserved */
        SRAM0 (rwx) : ORIGIN = 0x20000000, LENGTH = 64K
        SRAM1 (rwx) : ORIGIN = 0x20080000, LENGTH = 32K
        RAM (rwx) : ORIGIN = 0x20070000, LENGTH = 0x18000
    }
    """
    assert sdk._limits(script) == {"rom": 253952, "ram": 98304}
    assert sdk._limits(b"RAM (rx) : ORIGIN = 0, LENGTH = UNKNOWN + 4") == {}
    assert sdk._limits(b"FLASH (rx): ORIGIN = 0, LENGTH = 200K") == {"flash": 204800}
    board = b"""ac.name=Unit
ac.build.variant=ARM
ac.build.ldscript=test.ld
ac.build.extra_flags=-D__ABC42G18__
ac.upload.maximum_size=262144
"""
    r, = sdk._boards(board, {"architecture": "future", "version":"1.0.0"}, {"variants/ARM/test.ld":script})
    assert (r["ram"], r["flash"], r["app_flash_limit"], r["chip"]) == (98304,262144,253952,"ABC42G18")


def test_long_path_recovery_only_passes_cpu_options(depot, monkeypatch):
    gcc = depot.root / "arm/bin"
    include = depot.root / "arm/arm-none-eabi/include/c++/7.2.1/arm-none-eabi/thumb/v7/hard"
    (include / "bits").mkdir(parents=True)
    (include / "bits/c++config.h").write_bytes(b"")
    commands = []
    def fake_run(args, *unused):
        commands.append(args)
        return 0, b"thumb/v7/hard\n"
    monkeypatch.setattr(sdk, "_env", lambda network: {})
    monkeypatch.setattr(sdk, "_run", fake_run)
    props = ["compiler.cpp.flags=-Os -mcpu=cortex-m4 -mfloat-abi=hard -mthumb -DTEST -Ip -include bad.h"]
    assert Path(depot._cpp_headers(gcc, props, depot.root)).samefile(include)
    assert commands == [[gcc / "arm-none-eabi-g++.exe","-mcpu=cortex-m4","-mfloat-abi=hard","-mthumb",
                         "-print-multi-directory"]]


def test_cancellation_precedes_cli_install(tmp_path, monkeypatch):
    root = tmp_path / "absent"
    monkeypatch.setenv("BENCHLAB_TOOLS", str(root))
    stop = threading.Event()
    stop.set()
    with pytest.raises(InterruptedError):
        sdk.ensure("arduino:future:S0", cancel=stop)
    assert not root.exists()


def test_offline_mode_strips_user_tool_and_build_settings(monkeypatch, tmp_path):
    monkeypatch.setenv("SystemRoot", str(tmp_path))
    for k in ("ARDUINO_DIRECTORIES_USER","ARDUINO_BOARD_MANAGER_ADDITIONAL_URLS","CPLUS_INCLUDE_PATH",
              "GCC_EXEC_PREFIX","GITHUB_TOKEN","HOME"):
        monkeypatch.setenv(k,"sample-value")
    env = sdk._env(False)
    assert "sample-value" not in env.values()
    assert env["ARDUINO_NETWORK_PROXY"].endswith(":0")


def test_installed_version_remains_preferred(depot):
    preferred = {("future", "3.9.3")}
    (p, _, _), = sdk._find_platforms(depot.package, "future", preferred)
    assert p["version"] == "3.9.3"


def test_cpu_family_from_real_flags():
    assert sdk._mcu({"compiler.cpp.flags":"-Os -mcpu=cortex-m0plus -mthumb"}, "unknown") == "cortex-m0plus"
    assert sdk._mcu({"build.mcu":"cortex-m3"}, "") == "cortex-m3"
    assert sdk._mcu({}, "") == ""


def test_retry_once_with_clean_directory_on_windows_archive_contention(depot, monkeypatch):
    calls = []
    depot.cli = depot.root / "cli.exe"
    depot.staging = depot.root / "cache"
    job = depot.root / "job"
    message = "arm-none-eabi-ar: build/core/core.a: Permission denied"
    def fake_run(argv, cwd, env, *unused):
        calls.append((argv, env["ARDUINO_BUILD_CACHE_PATH"]))
        return 1, json.dumps({"compiler_err": message}).encode()

    monkeypatch.setattr(sdk, "_env", lambda network: {})
    monkeypatch.setattr(sdk, "_run", fake_run)
    args = ["compile", "--jobs", "5", job / "Main"]
    with pytest.raises(ValueError, match="Permission denied"):
        depot._invoke(args, compiler=depot.root, job=job)
    assert len(calls) == 2 and calls[0][1] != calls[1][1]
    assert "--build-path" not in calls[0][0]
    assert calls[1][0][-3:] == ["--build-path", job / "fresh", job / "Main"]
    assert args[2] == "5"  # No mutation outside the retry.
    message = "app.cpp: unknown type"
    calls.clear()
    with pytest.raises(ValueError, match="unknown type"):
        depot._invoke(args, compiler=depot.root, job=job)
    assert len(calls) == 1


def test_core_cache_isolates_targets_tools_and_sketches(tmp_path, monkeypatch):
    monkeypatch.setattr(sdk, "_CORES", sdk.OrderedDict())
    spec = dict(fqbn="arduino:samd:board", source_sha256="src", cli_sha256="cli",
                tools=[dict(sha256="gcc")], libraries=[dict(sha256="sd")])
    src, dst = tmp_path / "source", tmp_path / "next"
    compiler = tmp_path / "bin"
    key = sdk._core_key(spec, compiler)
    folder = src / "b/cores/arduino_samd_abc123"
    folder.mkdir(parents=True)
    (folder / "core.a").write_bytes(b"platform code")
    (folder / "app.h").write_bytes(b"private")
    sdk._retain_core(key, src)
    for changes in (dict(fqbn="arduino:samd:other"), dict(source_sha256="next"),
                    dict(tools=[dict(sha256="new")]), dict(libraries=[])):
        assert not sdk._reuse_core(sdk._core_key(dict(spec, **changes), compiler), dst)
    assert not sdk._reuse_core(sdk._core_key(spec, tmp_path / "other"), dst)
    assert sdk._reuse_core(key, dst)
    assert (dst / "r/cores" / folder.name / "core.a").read_bytes() == b"platform code"
    assert not list(dst.rglob("app.h"))


@pytest.fixture
def classic(depot):
    # A board never seen by the adapter. The first CPU option has different
    # resources from both the base board and the alphabetically first option.
    blob = depot.archives / "avr-unit.zip"
    with zipfile.ZipFile(blob, "w") as z:
        z.writestr("vendor/boards.txt", """
menu.cpu=Processor
testboard.name=Arduino Voyager
testboard.build.variant=demo
testboard.build.board=AVR_VOYAGER
testboard.build.mcu=base
testboard.build.f_cpu=8000000L
testboard.upload.maximum_size=10000
testboard.upload.maximum_data_size=2048
testboard.menu.cpu.zed=Main
testboard.menu.cpu.zed.build.mcu=atmega999
testboard.menu.cpu.zed.build.f_cpu=16000000UL
testboard.menu.cpu.zed.upload.maximum_size=32344
testboard.menu.cpu.alpha=Alternative
testboard.menu.cpu.alpha.build.mcu=atmega111
testboard.menu.cpu.alpha.upload.maximum_size=9216
""")
        z.writestr("vendor/platform.txt", "name=AVR Test\n")
    platform = dict(_record(blob.read_bytes(), blob.name), architecture="avr", version="1.3.0",
                    name="Arduino AVR Boards", boards=[{"name": "Arduino Voyager"}],
                    toolsDependencies=[dict(name="avr-gcc", version="2.3.4", packager="arduino")])
    depot.package["platforms"].extend([platform, dict(platform, architecture="megaavr"),
                                      dict(platform, architecture="other")])
    dependency = dict(_record(b"another tool", "avr-gcc.zip"), host="i686-mingw32")
    depot.package["tools"].append(dict(name="avr-gcc", version="2.3.4", systems=[dependency]))
    depot.capacities = {}
    return depot


def test_avr_signed_default_profile_before_install(classic):
    board, = classic.search("arduino:avr")
    assert board["fqbn"] == "arduino:avr:testboard"
    assert board["mcu"] == "atmega999" and board["menu_defaults"] == {"cpu": "zed"}
    assert board["clock_hz"] == 16000000
    assert board["flash"] == 32344 and board["ram"] == 2048
    assert classic.search("ATmega999") == classic.search("Voyager") == classic.search(board["fqbn"]) == [board]
    assert not classic.search("atmega111")
    assert not classic.search("megaavr")
    assert not classic.search("other")
    assert board not in classic.search("arm")
    assert board in classic.search("")
    with pytest.raises(ValueError):
        sdk.ensure("arduino:avr:testboard:cpu=alpha")
    with pytest.raises(ValueError, match="megaAVR"):
        sdk.ensure("arduino:megaavr:testboard")


def test_avr_actual_options_must_agree_with_default(classic):
    board, = classic.search("avr")
    props = {"build.mcu": "atmega999", "build.f_cpu": "16000000L", "build.variant": "demo",
             "build.board": "AVR_VOYAGER", "upload.maximum_size": "32344", "upload.maximum_data_size": "2048",
             "recipe.c.o.pattern": "avr-gcc -mmcu=atmega999 -DF_CPU=16000000L -c",
             "recipe.cpp.o.pattern": "avr-g++ -mmcu=atmega999 -DF_CPU=16000000L -c",
             "recipe.c.combine.pattern": "avr-gcc -Os -mmcu=atmega999"}
    sdk._check_avr_build(board, props)
    for key in props:
        with pytest.raises(ValueError):
            sdk._check_avr_build(board, dict(props, **{key: "wrong"}))


def test_avr_missing_ram_uses_the_same_mcu_header(classic, monkeypatch):
    board, = classic.search("avr")
    compiler = classic.root / "avr-gcc/bin"
    commands = []

    def run(args, cwd, *unused):
        commands.append(args)
        if args[0].name == "avr-objcopy.exe":
            args[-1].write_bytes(struct.pack("<III", 256, 2048, 32768))
        return 0, b""

    monkeypatch.setattr(sdk, "_run", run)
    monkeypatch.setattr(sdk, "_env", lambda network: {})
    result = classic._avr_capacity(dict(board, ram=0), compiler)
    assert result["ram"] == 2048 and result["physical_flash"] == 32768
    assert result["flash"] == 32344 and result["ram_start"] == 256
    assert "-mmcu=atmega999" in commands[0]
    with pytest.raises(ValueError):
        classic._avr_capacity(dict(board, flash=32769), compiler)
    with pytest.raises(ValueError):
        classic._avr_capacity(dict(board, mcu="--extra-flag"), compiler)
    assert len(commands) == 2


def _hex_record(offset, data=b"", kind=0):
    record = struct.pack(">BHB", len(data), offset, kind) + data
    return b":" + (record + bytes([-sum(record) & 255])).hex().encode("ascii") + b"\r\n"


@pytest.mark.parametrize(("kind", "base"), [(2, b"\x10\x00"), (4, b"\x00\x01")])
def test_extended_avr_hex_crosses_64k(kind, base):
    records = [_hex_record(i, b"\x5a" * 128) for i in range(0, 65536, 128)]
    raw = b"".join(records) + _hex_record(0, base, kind) + _hex_record(0, b"new") + _hex_record(0, kind=1)
    assert sdk._avr_hex(raw, 253952) == b"\x5a" * 65536 + b"new"


def test_avr_hex_rejects_incomplete_and_non_application_images():
    eof = _hex_record(0, kind=1)
    row = _hex_record(0, b"abcd")
    assert sdk._avr_hex(row + eof, 4) == b"abcd"
    cases = [
        row[:-4] + b"00\r\n" + eof,  # bad checksum
        row, eof, eof + row, row + eof + eof, row + b"\n" + eof,
        _hex_record(1, b"b") + eof, row + _hex_record(2, b"z") + eof,
        row + _hex_record(4, b"x") + eof, row + _hex_record(0, b"\x00\x02", 7) + eof,
        _hex_record(0, b"\x00\x81", 4) + row + eof,  # EEPROM address
        row + _hex_record(1, kind=1), b":0\n" + eof, b":ff00000001\n" + eof,
    ]
    for data in cases:
        with pytest.raises(ValueError):
            sdk._avr_hex(data, 4)


def test_avr_elf_load_addresses_checked_independently():
    code = bytearray(52)
    code[:7] = b"\x7fELF\x01\x01\x01"
    struct.pack_into("<HHIII", code, 16, 2, 83, 1, 0, 52)
    struct.pack_into("<HH", code, 42, 32, 2)
    code += struct.pack("<8I", 1, 116, 0, 0, 4, 4, 5, 2)
    code += struct.pack("<8I", 1, 120, 0x800100, 4, 2, 2, 6, 2)
    code += b"abcdEF"
    sdk._verify_avr_elf(code, b"abcdEF")
    for image in (b"abcd", b"abcdEZ", b"abcdEF\xff"):
        with pytest.raises(ValueError):
            sdk._verify_avr_elf(code, image)
    for offset, wrong in ((18, 40), (24, 1), (28, 12), (42, 8), (44, 3), (56, 127), (76, 4), (96, 2)):
        variant = code[:]
        variant[offset] = wrong
        with pytest.raises(ValueError):
            sdk._verify_avr_elf(variant, b"abcdEF")


# Explicit opt-in never installs a core or talks to a device. The zero-network
# suite above remains usable without a compiler, account or display.
_trial_boards = [v.strip() for v in os.environ.get("BENCHLAB_TEST_FORGE_SDK", "").split(",") if v.strip()]
if _trial_boards:
    @pytest.mark.parametrize("fqbn", _trial_boards)
    def test_installed_sdk_build_and_load(fqbn, tmp_path):
        if fqbn.startswith("arduino:avr:"):
            program = """#include <Arduino.h>
#include <avr/eeprom.h>
uint8_t EEMEM startupMode = 37;
volatile uint8_t mode;
void setup() { mode = eeprom_read_byte(&startupMode); }
void loop() { mode++; }
"""
            out = tmp_path / "经典 AVR 固件"
            meta = sdk.compile_firmware(fqbn, {"Main.ino": program}, out, online=False)
            assert meta["fqbn"] == fqbn and 0 < meta["flash_used"] <= meta["flash"] <= meta["physical_flash"]
            assert meta["mcu"] and meta["clock_hz"] > 0 and meta["ram"] <= meta["physical_ram"]
            assert meta["source_format"] == "intel_hex" and meta["image_origin"] == 0
            assert {f.name for f in out.iterdir()} == {"firmware.bin", "firmware.elf"}
            raw, image = (out / "firmware.elf").read_bytes(), (out / "firmware.bin").read_bytes()
            assert b".eeprom\0" not in raw and b"Users\\" not in raw
            assert hashlib.sha256(image).hexdigest() == meta["image_sha256"]
            sdk._verify_avr_elf(raw, image)
            with pytest.raises(ValueError):
                sdk._verify_avr_elf(raw, image + b"X")
            return

        from lab.forge_elf import load
        from lab.forge_firmware import compile_target

        target = sdk.ensure(fqbn, online=False)
        info = dict(target, features=["gpio"], period=100)
        out = tmp_path / "编译与读回"
        driver = "int readInput(uint8_t pin) { return B::read(pin); }"
        app = ("void appBegin(uint32_t now){B::mode(5,2);B::mode(6,1);}\n"
               "void appTick(uint32_t now){B::write(6,readInput(5)>0);}")
        artifact, sketch = compile_target(info, [driver], app, out)
        assert artifact["fqbn"] == fqbn and artifact["version"] == target["version"]
        assert artifact["loaded"] > 0 and artifact["static_ram"] < target["ram"]
        assert artifact["image_sha256"] == sdk._sha(out / "firmware.bin")
        assert artifact["elf_sha256"] == sdk._sha(out / "firmware.elf")
        assert set(sketch) == sdk._INPUT
        binary = out / "firmware.bin"
        binary.write_bytes(binary.read_bytes() + b"x")
        with pytest.raises(ValueError):
            load(out, artifact)
