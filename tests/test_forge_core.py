"""Local invariants for arbitrary, previously unseen device projects."""
from __future__ import annotations

from copy import deepcopy
import threading
import json
from types import SimpleNamespace

import pytest

from lab import forge_firmware as fw, forge_contract as c, forge_model, forge_trial as trial
from lab import forge_checks as checks, forge_cpu, forge_elf
from lab.forge_agent import amend, Work
from lab.forge_bus import Bus, OPS
from lab.team_store import exclusive, running_elsewhere
from lab.forge_store import create

FQ="arduino:family:custom"
ID="8b"*12
RAW=dict(title="多通道采样单元",fqbn=FQ,board="Unit-7",features=["i2c","usb"],period=5,
         devices=[dict(id="U2",part="NEW872",links=["i2c"],task="按就绪位分组读取数据")],
         comparison=["低频连续采样并批量输出","按需读取，降低数据吞吐"],
         decision="需要两根总线，板载 USB 可供串行输出",budget=200)
BOARDS={FQ:dict(version="1.2.3",name="Arduino Unit-7")}
FACT=dict(summary="测试用协议摘要，无实测证据。",facts=[
    dict(id=ID,page=1,anchor=s,fact="根据模拟说明核对 "+s) for s in ["NEW872","register","byte order"]])
NOTES={"U1":FACT,"U2":FACT}
PLAN=dict(design="按周期读取寄存器并转发到 USB 上，失败后清空历史重新开始。",
          behavior="在当前采样周期内记录成功读取到的原始字节并按序转发，故障后下个周期重新采集，处理时钟回绕与设备缺失。",
          interfaces=[dict(id="U2",api="namespace Device { int read(); }")],
          jobs={k:"核查总线与响应 "+k for k in ("code","qa","stress","docs")},
          requirements=["读取测试寄存器","允许通信恢复","报告失败状态"],
          wiring=dict(title="电源及数据总线",board="U1",budget=200,
            modules=[dict(id="U1",name="Unit-7 主板",role="调度和采样",source=ID,price=50),
                     dict(id="U2",name="NEW872 单元",role="原始样本输入",source=ID,price=9,address="0x31")],
            nets=[dict(name="VCC",type="power",volts=3.3,**{"from":"U1.3V3","to":["U2.VCC"]}),
                  dict(name="GND",type="ground",volts=0,**{"from":"U1.GND","to":["U2.GND"]}),
                  *[dict(name=k,type="i2c",line=k,bus="Wire",volts=3.3,
                         **{"from":"U1."+k,"to":["U2."+k]}) for k in ("SDA","SCL")]],
            extras=[dict(name="通用线束和原型板",price=8,scope="bb"),dict(name="载板和连接器",price=12,scope="pcb")],
            firmware={"SDA":"SDA","SCL":"SCL"}))
DRIVER="namespace Device { int read(){ uint8_t b; return B::i2c(49,nullptr,0,&b,1)?b:-1; } }\n"
APP="""void appBegin(uint32_t now){ B::wireBegin(); B::serialBegin(0,115200); }
void appTick(uint32_t now){ int v=Device::read(); if(v>=0){ uint8_t b=v; B::serialWrite(0,&b,1); } }
"""
SCRIPT="""for k=1,4 do
case('独立样本'..k,100,5,function()
  local found=0
  return function(op,a,b,d,n,t,path)
    if op=='i2c' then return string.char(k) end
    if op=='serialWrite' then check(d==string.char(k),'bytes'); found=found+1 end
  end,function(files) check(found==20,'rate') end
end)
end
"""


def cases():
    return c.route(deepcopy(RAW),BOARDS,{})


def test_query_must_resolve_and_cost():
    spec=cases()
    assert spec["version"]=="1.2.3" and spec["official_name"]==BOARDS[FQ]["name"]
    result=c.plan(PLAN,spec,NOTES)
    assert (result["pricing"]["bb"],result["pricing"]["pcb"])==(67,71)
    assert result["wiring"]["firmware"]["SDA"]=="SDA"
    with pytest.raises(ValueError,match="discover"):
        c.route(RAW,{},{})


@pytest.mark.parametrize("key,bad",[
    ("features",["spi"]),("features",["i2c","i2c"]),("period",0),("period",1.1),("period",True),
    ("devices",[dict(id="U3")]),("devices",{}),("decision","X"),("board","../x"),
    ("title",None),("budget",-1),("budget",float("inf")),("budget",True),("comparison",["ok","ok"])])
def test_invalid_routes(key,bad):
    with pytest.raises(ValueError):c.route({**RAW,key:bad},BOARDS,{})


def test_builtin_only_does_not_invent_a_driver():
    spec=c.route(dict(RAW,features=["usb"],devices=[]),BOARDS,{})
    sketch=fw.make_sketch(spec,[],"void appBegin(uint32_t t){} void appTick(uint32_t t){B::serialWrite(0,&t,4);}")
    assert not spec["devices"] and "namespace Device" not in sketch["drivers.h"]


def test_reuse_checks_exact_install_and_link():
    cards={ID:dict(part="new-872",links=["i2c"],kind="driver")}
    item=dict(RAW["devices"][0],reuse=ID)
    assert c.route(dict(RAW,devices=[item]),BOARDS,cards)["devices"][0]["reuse"]==ID
    for row in [dict(part="other",links=["i2c"],kind="driver"),dict(part="new-872",links=["spi"],kind="driver"),
                dict(part="new-872",links=["i2c"],kind="board")]:
        with pytest.raises(ValueError,match="复用"):
            c.route(dict(RAW,devices=[item]),BOARDS,{ID:row})


@pytest.mark.parametrize("attr,value",[("name","unknown-9"),("source","9"*24)])
def test_no_mismatched_display(attr,value):
    doc=deepcopy(PLAN)
    doc["wiring"]["modules"][1][attr]=value
    with pytest.raises(ValueError):
        c.plan(doc,cases(),NOTES)


@pytest.mark.parametrize("bad",['{"a":1,"a":2}','{"n":NaN}',"[]",'{"a":Infinity}'])
def test_reject_ambiguous_submission(bad):
    with pytest.raises(ValueError):c.decode(bad)


def test_citations_require_actual_excerpt_and_page():
    readings={(ID,1):[dict(text="NEW872 Register BYTE  ORDER")]}
    assert c.evidence(FACT,readings)==FACT
    for bad in ({}, {(ID,2):readings[(ID,1)]}, {(ID,1):[dict(text="register")]}):
        with pytest.raises(ValueError):c.evidence(FACT,bad)


@pytest.mark.parametrize("extra",[
    "#include <custom.h>", "%:include <custom.h>", "??=pragma once", "/*gap*/ #error", "__asm(\"nop\");",
    "int main0=0; extern void main();","// comment \\\nint key;", "auto s=Serial;", "int *p=new int;",
    "B::transfer(0,0,0,0,0,0);","namespace B {bool sdMount();}","using namespace std;", "\x01"])
def test_driver_has_no_build_directives_or_foreign_ports(extra):
    with pytest.raises(ValueError):fw.check_source(extra+"\n"+DRIVER,RAW,driver=True)


def test_source_scrubber_recognizes_literals():
    result=fw.make_sketch(cases(),[DRIVER+'// test Serial\nconst char *s="Wire # SD";'],APP)
    assert set(result)==set(fw.SKETCH)
    assert "#define BL_PERIOD 5u\n" in result["bench.cpp"]
    assert "#include <SD.h>" not in result["Main.ino"]


def test_partial_edits_unique_or_atomic_rejection():
    payload=lambda rows:json.dumps({"patches":rows})
    edit=dict(before="one",after="two")
    assert amend("one",payload([edit]))=="two"
    for edits in ([],[edit,edit],[dict(before="",after="x")],[dict(edit,path="/tmp/x")]):
        with pytest.raises(ValueError):amend("one",payload(edits))
    with pytest.raises(ValueError):amend("one one",payload([edit]))


def test_read_complete_tail_not_just_last_character():
    w=Work(SimpleNamespace(j=None),"review","lead")
    files={"code":"a"*51000}
    with pytest.raises(ValueError):w.tool("inspect",dict(name="code",offset=50999),files)
    offset=24000
    while offset:
        assert not w.visited
        offset=w.tool("inspect",dict(name="code",offset=offset),files)["next_offset"]
    assert w.visited=={"code"}


def test_lease_is_observable_without_stealing(tmp_path):
    folder=create(tmp_path,"含未知总线器件的板级系统")
    assert not running_elsewhere(folder)
    with exclusive(folder):
        assert running_elsewhere(folder)
        with pytest.raises(RuntimeError):
            with exclusive(folder):pass
    assert not running_elsewhere(folder)


def test_event_ranking_and_digest_are_independent_of_sampling():
    def response(op,a,b,d,n,t,path):
        if op==b"serialWrite" and t in (120,130):return -1 if t==120 else 0
    def simulate(duration):
        bus=Bus(response,["usb"],duration)
        for i in range(280):
            bus.exchange(OPS.index("serialWrite"),0,0,b"abc",0,i,b"")
        return bus.report()
    r=simulate(280)
    assert r["errors"]==r["short"]=={"serialWrite":1}
    assert r["trace_sha256"]==simulate(0)["trace_sha256"]
    assert {120,121,130}<={e["ms"] for e in r["trace"]}
    assert sum(g[2] for g in r["activity"])==2


def test_storage_short_writes_are_observable():
    bus=Bus(lambda op,*args: 2 if op==b"sdAppend" else None,["sd"])
    op=lambda name,*args: bus.exchange(OPS.index(name),*args,0,b"OUT.LOG")
    assert op("sdAppend",0,0,b"test",0)[0]==-1
    assert op("sdMount",0xffffffff,0,b"",0)[0]==0
    assert op("sdAppend",0,0,b"abcd",0)[0]==2
    assert op("sdRead",0,0,b"",8)==(2,b"ab")
    with pytest.raises(ValueError):
        bus.exchange(OPS.index("sdRead"),0,0,b"",8,0,b"../oops")


def test_bus_checks_device_addresses_and_access():
    bus=Bus(lambda op,*args: b'x' if op==b'i2c' else None,RAW["features"])
    bus.exchange(1,100000,0,b"",0,0,b"")
    bus.exchange(2,0x32,0,b"",1,1,b"")
    bus.exchange(3,0,115200,b"",0,2,b"")
    bus.exchange(5,0,0,b"x",0,3,b"")
    info=dict(bus.report(),ticks=80,cases=[])
    with pytest.raises(ValueError):bus.exchange(3,1,115200,b"",0,0,b"")
    assert "0x31" in checks.coverage(cases(),PLAN,[info,info])["problems"][0]


@pytest.mark.parametrize("value",[1,b"xx",-2,True,2**40])
def test_invalid_bus_results(value):
    with pytest.raises(ValueError):
        Bus(lambda *_:value,["i2c"]).exchange(2,0x33,0,b"",1,1,b"")


def test_lua_cannot_access_host_and_validates_strict_arguments():
    pytest.importorskip("lupa.lua54")
    assert len(trial.validate("assert(os==nil and io==nil and debug==nil and python==nil and load==nil)\n"+SCRIPT,5))==4
    with pytest.raises(ValueError):trial.validate(SCRIPT,10)
    lua,cases_,_ =forge_model.program(SCRIPT.replace("found==20","found"),5)
    _,finish=cases_[0][3]()
    with pytest.raises(Exception,match="expected|expects") as failed:finish(lua.table())
    assert "fixture" in str(failed.value)
    with pytest.raises(ValueError):trial.validate(SCRIPT.replace("100,5","2000000,5"),5)


def test_cancelled_before_new_worker():
    token=threading.Event();token.set()
    with pytest.raises(InterruptedError):trial.validate(SCRIPT,5,cancel=token)


def test_wrong_elf_or_unexpected_payload_is_rejected():
    for raw in (b"",b"\0"*180,b"ELF32"+b"\0"*80):
        with pytest.raises(ValueError):forge_elf.parse(raw,b"abc",{"ram":4096,"flash":10000})



def test_probe_bad_syntax_does_not_spend_real_runs_or_change_models():
    from types import SimpleNamespace
    owner=SimpleNamespace(j=SimpleNamespace(event=lambda *a,**kw:None),
                          probe=lambda group,index,script:(group,index,script))
    files={"qa":"local x=1"}
    w=Work(owner,"review_2","lead")
    for wrong in ("[]","{}",'{"patches":[{"before":"x=2","after":"x=0"}]}'):
        with pytest.raises(ValueError,match="patches"):
            w.tool("probe",dict(name="qa#2",content=wrong),files)
    assert w.probes==0
    patch=json.dumps(dict(patches=[dict(before="x=1",after="x=2")]))
    assert w.tool("probe",dict(name="qa#2",content=patch),files)==("qa",2,"local x=2")
    for i in (1,2):
        assert w.tool("probe",dict(name=f"qa#{i}"),files)==("qa",i,"local x=1")
    with pytest.raises(ValueError):w.tool("probe",dict(name="qa#1"),files)
    with pytest.raises(ValueError):Work(owner,"author_qa","qa").tool("probe",dict(name="qa#1"),files)
    assert files=={"qa":"local x=1"}


def test_storage_build_dependency_does_not_count_as_direct_bus():
    raw=dict(RAW,features=["i2c","sd","spi","usb"])
    spec=c.route(raw,BOARDS,{})
    with pytest.raises(ValueError,match="sd 已包含"):
        c.check_direct_ports(spec)
    assert c.reviewed_ports(spec,{})==spec
    item=dict(internal_only="存储库已经负责了内部总线，不存在独立片选器件。",wiring={"nets":[]})
    clarified=c.reviewed_ports(spec,item)
    c.check_direct_ports(clarified)
    assert clarified["features"]==["i2c","sd","usb"]
    assert "spi" in spec["features"]
    assert c.route(clarified,BOARDS,{})==clarified
    with pytest.raises(ValueError,match="SPI 接线"):
        c.reviewed_ports(spec,dict(item,wiring={"nets":[{"type":"spi"}]}))
    direct=c.route(dict(raw,devices=[dict(raw["devices"][0],links=["spi"])]),BOARDS,{})
    c.check_direct_ports(direct)
    with pytest.raises(ValueError,match="独立 SPI"):
        c.reviewed_ports(direct,item)


def test_rejected_long_submission_stays_local_and_is_checked_in_full(tmp_path):
    seen=[]
    def accept(body):
        seen.append(body)
        if "FAIL" in body:raise ValueError("invalid operation")
        return body
    class Reply:
        tid="unit"
        def chat(self,folder,model,message,history,attachment,send,notify,**kwargs):
            def op(before,after):
                return send(dict(action="revise",content=json.dumps(dict(patches=[dict(before=before,after=after)]))))
            with pytest.raises(ValueError,match="没有被退回"):
                op("FAIL","X")
            with pytest.raises(ValueError,match="revise"):
                send(dict(action="source",content="a FAIL once and FAIL twice"))
            with pytest.raises(ValueError):
                op("FAIL","ok")
            with pytest.raises(ValueError,match="revise"):
                op("FAIL once","OK")
            op("FAIL twice","YES")
            assert "本轮已结束" in op("OK","FAIL")
    j=SimpleNamespace(event=lambda *a,**k:None,elapsed=lambda:4)
    owner=SimpleNamespace(j=j,guard=lambda:None,folder=tmp_path,model="test",
                          link=SimpleNamespace(channel=lambda key:Reply()))
    result=Work(owner,"driver","code").ask("task","draft","source",accept)
    assert seen==["a FAIL once and FAIL twice","a OK and FAIL twice","a OK and YES"]
    assert result==seen[-1]


@pytest.mark.parametrize("message",["全部通过前拒绝", "单次 I²C，电源 🔅\n重新装载", "素数不含负号", "Е и х", "x\n全\n≅\n🠅"])
def test_binary_lua_reports_utf8_without_spurious_newlines(message):
    from lupa.lua54 import LuaRuntime, LuaError
    lua=LuaRuntime(encoding=None)
    source="local p=...\nerror('CHECK: '..p)"
    with pytest.raises(LuaError) as caught:
        lua.execute(source.encode(),message.encode(),name=b"fixture")
    assert forge_cpu.explanation(caught.value,source)==f"""[string "fixture"]:2: CHECK: {message} · error('CHECK: '..p)"""
    assert forge_cpu.explanation(ValueError(message))==message


def test_model_error_keeps_binary_diagnostics_and_limits_readable():
    from lupa.lua54 import LuaRuntime, LuaError
    lua=LuaRuntime(encoding=None)
    with pytest.raises(LuaError) as caught:
        lua.execute(b"error(...)", "全".encode()+b"\xff\x9c")
    assert forge_cpu.explanation(caught.value).endswith("全\\xff\\x9c")
    msg=forge_cpu.explanation(RuntimeError("fixture instruction limit"))
    assert "模型指令" in msg and "保留原有断言" in msg


def test_checkpoint_review_routes_ambiguous_dependencies_to_design_once():
    from lab.forge_team import Forge
    log=[]
    old=c.route(dict(RAW,features=["i2c","sd","spi","usb"]),BOARDS,{})
    state=dict(route=old,design=PLAN,fix=dict(qa="独立断言",design="保留引脚核对"))
    team=SimpleNamespace(spec=old,state=state,remember=state.update,
                         j=SimpleNamespace(event=lambda *a,**kw:log.append(kw)))
    Forge.design(team)
    assert team.plan_data==PLAN and team.spec==old and "spi" in old["features"]
    assert "存储" in state["fix"]["design"] or "sd" in state["fix"]["design"]
    assert "保留引脚核对" in state["fix"]["design"] and state["fix"]["qa"]=="独立断言"
    Forge.design(team)
    assert log==[dict(kind="return",section="plan")]
    # A real user-facing SPI endpoint must never be discarded.
    team.spec=c.route(dict(RAW,features=["spi","sd","usb"],
                          devices=[dict(RAW["devices"][0],links=["spi"])]),BOARDS,{})
    state["fix"]={}
    Forge.design(team)
    assert not state["fix"] and len(log)==1
