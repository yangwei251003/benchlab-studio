"""Public distribution regression cases. All experiments live in a temporary folder."""
import json
from pathlib import Path
import pytest

from lab.config import BASE,find_program
from lab.hardware import checked_sources
from lab.lesson import solve
from lab.pipeline import materialise,run_pipeline
from lab.review import overview
from lab.spec import examples


@pytest.mark.parametrize("bad",[
    '#include "../outside.h"',
    '#include <windows.h>',
    '#include "/outside.h"',
    '#include HEADER',
    '# /**/ include_next "local.h"',
    '#import <stdint.h>',
    '#include \\\n  "external.h"',
    'asm(".incbin file");',
])
def test_inputs_scoped_to_project(tmp_path,bad):
    folder=tmp_path/"firmware"
    folder.mkdir()
    (folder/"main.c").write_text(bad,encoding="utf8")
    with pytest.raises(ValueError):
        checked_sources(tmp_path)


def test_regular_project_and_shared_sources(tmp_path):
    src=tmp_path/"firmware"
    src.mkdir()
    (src/"main.c").write_text('#include "bench.h"\n#include "local.h"\n#include <stdint.h>\n',encoding="utf8")
    (src/"local.h").write_text("#pragma once\n",encoding="utf8")
    assert checked_sources(tmp_path)==[src/"main.c"]
    (src/"bench.h").write_text("// accidental shadow",encoding="utf8")
    with pytest.raises(ValueError,match="共享"):checked_sources(tmp_path)
    assert checked_sources(BASE/"projects/001") and checked_sources(BASE/"projects/002")


def test_frequency_is_not_boolean():
    assert solve("F = 100 Hz，输入正弦信号") is None
    assert solve("F=(A & B) ^ C").table[-1]==[1,1,1,0]


def test_wrong_compiler_is_repairable(tmp_path,monkeypatch):
    home=tmp_path/"用户 空间"
    monkeypatch.setenv("BENCHLAB_EDA","off")
    assert find_program("lceda-pro") is None
    p=materialise(dict(title="路径保护",goal="闪烁"),dict(spec=examples()["blink"]),home)
    with monkeypatch.context() as context:
        context.setenv("BENCHLAB_ARM_BIN",str(tmp_path/"absent"))
        with pytest.raises(ValueError,match="BENCHLAB_ARM_BIN"):
            run_pipeline(p)
        result=overview(p)
        assert "BENCHLAB_ARM_BIN" in result["error"] and not result["valid"]
        assert (p/"design/board.epcb2").is_file()
    assert run_pipeline(p)["status"]=="verified"
    assert overview(p)["verified"]==5 and len(list((home/"projects").iterdir()))==1


def test_project_skill_references_public_commands():
    from bench import parser
    text=(BASE/"integrations/benchlab/SKILL.md").read_text(encoding="utf8")
    assert text.startswith("---\nname: benchlab\ndescription: ") and "\n---\n" in text[4:]
    for command in ("calc","catalog","new","verify","validate","compare","export","status"):
        assert "bench.py "+command in text
        assert command in parser().format_help()
    assert (BASE/"integrations/bench_mcp.py").is_file()



@pytest.mark.skipif(not all(find_program(t) for t in ("arm-none-eabi-gcc","arm-none-eabi-objcopy")),
                    reason="Arm GNU required")
def test_f103_nested_path_build_matches_short_project(tmp_path,monkeypatch):
    import shutil
    from lab import hardware
    short=tmp_path/"short"
    long=tmp_path.joinpath(*(["测试路径 firmware project"]*12))
    assert len(str(long))>260
    origin=BASE/"projects/001/firmware"
    called=[]
    actual=hardware.run
    def log(cmd,cwd,*args,**kwargs):
        called.append(Path(cwd))
        assert not Path(cwd).is_relative_to(long)
        assert not any(str(long) in str(s) for s in cmd)
        return actual(cmd,cwd,*args,**kwargs)
    monkeypatch.setattr(hardware,"run",log)
    for project in (short,long):
        shutil.copytree(origin,project/"firmware")
        hardware.build(project)
        assert hardware.current_build(project)
    assert len(called)==6 and all(not p.exists() for p in called)
    for ext in ("bin","hex","elf"):
        assert (short/("build/app."+ext)).read_bytes()==(long/("build/app."+ext)).read_bytes()
    assert set(f.name for f in (long/"build").iterdir())=={"app.elf","app.bin","app.hex","app.map","result.json"}
