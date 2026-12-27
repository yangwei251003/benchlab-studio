"""Open instruments. All behavioural decisions live in the test project, not the workbench."""
import json

import pytest

from lab.assembly import Model
from lab.assistant import local_diagnostic
from lab.config import available, find_program
from lab.editor import accessible
from lab.evidence import check
from lab.exchange import restore
from lab.field import checks
from lab.intake import Conversation, budget_limit
from lab.io_fixture import validate
from lab.io_plan import Backplane, apply, confirm_io, normalize
from lab.pipeline import materialise, run_pipeline
from lab.review import export,overview
from lab.workspace import Workspace,read_json


ARM=pytest.mark.skipif(not (available("unicorn") and find_program("arm-none-eabi-gcc")
                             and find_program("arm-none-eabi-nm")),reason="ARM toolchain and Unicorn required")


def device(home):
    return materialise(dict(title="光学台快门",goal="短按滤波后，根据触点打开/关闭光路。",equipment="F103C8T6 和 ST-Link"),
                       dict(target="f103",name="滤波与回授"),home)


def optics():
    return dict(inputs=[dict(id="LIGHT",label="曝光",kind="oc",active="high",ms=20,pin="PB10"),
                        dict(id="HOLD",label="闭锁",kind="contact",ms=40)],
             leds=[dict(id="PHOTO",label="亮灯")],servo=dict(id="LENS",label="光圈"),oled=True,
             states={"0":"遮蔽","1":"透光"},
             layout=dict(width=270,height=200,nodes=[["HOLD",100,80],["LENS",101,80]],
                         zones=[["光路",45,56,124,60]],paths=[[0,50,250,50]]),
             materials=[["滤色片","红色 40 mm",2,1,5]])


def cases():
    return [dict(name="正常切换",steps=[
            [100,"",{"state":0,"servo":0,"text":"OFF","leds":""}],
            [10,"LIGHT",{"always":{"state":0}}],
            [20,"",{"state":0}],
            [110,"LIGHT",{"state":1,"leds":"PHOTO","servo":1800,"text":"ON"}],
            [30,"LIGHT HOLD",{"always":{"servo":1800}}],
            [40,"HOLD LIGHT",{"state":0,"value":3,"servo":0}],
            [1000,"LIGHT",{"servo":1800,"state":1,"online":True,"text":"ON"}]]),
            dict(name="没有显示屏",offline=True,steps=[
            [200,"",{"online":False}],[600,"LIGHT",{"text":"ON","servo":1800,"online":False}]])]


PROGRAM='''#include "io.h"
void control(uint32_t ms,uint32_t in,Output *out){
    (void)ms;
    out->state=!!(in & IN_LIGHT) && !(in & IN_HOLD);
    out->value=in;
    if(out->state){out->leds=LED_PHOTO; out->servo_us=1800;}
    io_line(out,0,out->state?"ON":"OFF");
    io_num(out,1,0,in);
}'''


def plan(p,spec=None):
    spec=spec or optics()
    w=Workspace(p)
    assert 'io_plan' in w.tool(dict(action='list'))
    assert 'scenarios.json' in w.tool(dict(action='io_help'))
    assert '补购' in w.tool(dict(action='io_plan',name='dry',content=json.dumps(spec)))
    assert not (p/'board.json').exists()
    w.tool(dict(action='io_plan',content=json.dumps(spec)))
    return w


def test_pins_two_builds_polarity_and_changes(tmp_path):
    p=device(tmp_path)
    assert "初始心跳" in overview(p)["phases"][3][3]
    w=plan(p)
    assert 'io.json' in accessible(w)
    assert 'bench_report' in w.tool(dict(action='read',name='firmware/bench.h'))
    c=confirm_io(p,complete=False)
    m=Model(p)
    assert m.relation['bb'][1]==m.relation['pcb'][1]
    assert m.relation['pcb'][1]['host:PB10']=='LIGHT'
    assert 'PB10 oc, high, 20 ms' in w.tool(dict(action='read',name='firmware/io.h'))
    assert c.spec["inputs"][1]["pin"]=="PA1"
    assert m.budget.total("pcb")[1]<m.budget.total("pcb",False)[1]
    assert len(checks(p))>5
    assert m.relation['pcb'][1]['LENS:V+']=='ACT5'
    assert all(n not in ('EXT5','ACT5') for n in m.nets)
    for f in ('firmware/io.h','firmware/main.c','board.json','bom.csv','装配与验收.md'):
        with pytest.raises(ValueError):w.write_file(f,"forbidden")
    (p/"firmware/io.h").write_text("broken",encoding="utf8")
    with pytest.raises(ValueError,match="io.h"):w.software("build")
    apply(p,optics());confirm_io(p,complete=False)
    with pytest.raises(ValueError,match="logic.c"):w.software("verify")
    assert not check(p)[0]
    assert list((p/'revisions').glob('*/firmware/io.h'))


def test_guards_and_local_errors(tmp_path):
    p=device(tmp_path);w=Workspace(p)
    w.write_file("firmware/main.c","int main(void){}")
    with pytest.raises(ValueError,match="自定义文件"):apply(p,optics())
    assert (p/"firmware/main.c").read_text()=="int main(void){}"
    private=str(p/"firmware/main.c")+":3:9: error"
    out=local_diagnostic(private,p)
    assert str(p) not in out and "main.c" in out
    with pytest.raises(ValueError,match="list"):w.tool(dict(action="read",name="board.json"))
    bad='{"size":[25,15],"parts":{"BAD":["X",["A",3,4,1]]},"tracks":[]}'
    with pytest.raises(ValueError,match="draft"):w.tool(dict(action="write",name="board.json",content=bad))
    assert not (p/"board.json").exists()
    assert w.tool(dict(action="draft",name="board.json"))==bad
    with pytest.raises(ValueError):Workspace(p).tool(dict(action="draft",name="board.json"))


def test_wide_carrier_and_dense_board(tmp_path):
    d=dict(inputs=[dict(id=f"KEY{i}",label=f"按钮{i}",kind="button") for i in range(12)],
           leds=[dict(id="L"+str(i),label="通道"+str(i)) for i in range(4)],oled=True,servo=dict(id="ROT",label="调节"))
    m=Backplane(d)
    assert m.position<=63 and m.assembly["cols"]==63
    assert not (set(m.pins)&{"PA12","PC13"})
    assert len(Model(tmp_path,m.assembly,m.board).active("bb"))>80
    assert normalize(m.spec)==m.spec


@pytest.mark.parametrize("change",[
    {"pin":"PA13"},{"pin":"PA0"},{"pin":"PB6"},{"pin":"PB12"},{"ms":11},{"id":"PWM"},
    {"id":"EXT5"},{"id":"PHOTO"},{"id":"HOLD"},{"id":"A|!"},{"kind":"unknown"},{"ms":True}])
def test_external_scheme_rejected(change):
    spec=optics();spec["inputs"][0].update(change)
    with pytest.raises(ValueError):normalize(spec)


def test_notes_cannot_become_hardware_scripts():
    spec=optics()
    for key,value in (("materials",[["=1","b",1,1,2]]),("layout",dict(width=400,height=250,nodes=[["BAD",1,1]])),
                      ("states",{"256":"结束"}),("script","no"),("oled","yes")):
        with pytest.raises(ValueError):normalize(dict(spec,**{key:value}))
    spec["inputs"][1]["pin"]="PB10"
    with pytest.raises(ValueError):normalize(spec)
    spec=optics()
    spec.pop("layout")
    spec["inputs"]=[dict(id="I"+str(i),kind="beam",label="源") for i in range(12)]
    with pytest.raises(ValueError,match="预留"):normalize(spec)


def test_scenario_validation():
    d=normalize(optics())
    validate(d,cases())
    for bad in ([0,"",{}],[10,"NOPE",{}],[20,"HOLD HOLD",{}],[100,"",{"servo":500}],
                [10,"",{"state":-1}],[11,"",{}],[20,"",{"run":"bad"}],[50,"",{"always":{}}]):
        data=cases()
        data[0]["steps"].append(bad)
        with pytest.raises(ValueError):validate(d,data)
    data=cases()
    for row in data[0]['steps']:row[1]="LIGHT"
    with pytest.raises(ValueError,match="HOLD"):validate(d,data)


def test_modes_and_currency(tmp_path):
    assert budget_limit("补购预算不超过 320 元以内")==320
    assert budget_limit("另外预算 300 元")==300
    with pytest.raises(ValueError):budget_limit("-100")
    c=Conversation(tmp_path)
    c.receive("做一套检测系统","project")
    assert "Ω" in c.tool(dict(action="calculate",content="LED 5 V 2 V 10 mA 限流电阻"))
    assert not c.data.get("answer")


@ARM
def test_real_binary_mixed_instrument_and_import(tmp_path):
    p=device(tmp_path);w=plan(p)
    w.write_file("firmware/logic.c",PROGRAM)
    w.write_file("scenarios.json",json.dumps(cases()))
    assert "ARM 仿真通过" in w.tool({"action":"verify"})
    assert check(p)[0] and overview(p)["verified"]==5
    data=read_json(p/"build/simulation.json")
    a,b=data["runs"]
    assert json.loads(w.tool(dict(action="trace")))["固件"]==data["sha256"]
    trace=json.loads(w.tool(dict(action="trace",name="1",offset=100)))
    assert trace["帧"]==a["frames"][10:70] and trace["输入从低位开始"]==["LIGHT","HOLD"]
    for bad in [-10, 15, 99999]:
        with pytest.raises(ValueError):w.tool(dict(action="trace",name="1",offset=bad))
    assert a["display"]["lit"] and a["display"]["payload"]>=1024
    assert any(bytes.fromhex(a["display"]["pixels"]))
    from lab.io_replay import PixelHistory
    panel=PixelHistory(a["display"]["changes"])
    assert panel.at(len(a["frames"])-1)==bytes.fromhex(a["display"]["pixels"])
    assert panel.at(71) is None
    assert panel.at(72) is not None
    assert b["display"]["changes"]==[]
    assert b["display"]["nacks"] and not b["display"]["lit"]
    assert a["frames"][10][1:3]==[1,0] and a["frames"][14][1:3]==[1,1]
    archive=export(p)
    imported=restore(archive,tmp_path/"独立")
    assert not check(imported)[0]
    confirm_io(imported)
    assert run_pipeline(imported)["status"]=="verified"
    data=cases();data[0]["steps"][3][2]["servo"]=1600
    w.write_file("scenarios.json",json.dumps(data))
    assert not check(p)[0]
    with pytest.raises(Exception,match="1600"):w.software("simulate")
    assert not (p/"build/receipt.json").exists()
    w.write_file("scenarios.json",json.dumps(cases()))
    assert "ARM 仿真" in w.software("simulate")
    w.write_file("firmware/logic.c",PROGRAM.replace("1800","2500"))
    with pytest.raises(ValueError,match="verify"):w.tool(dict(action="trace",name="1"))
    with pytest.raises(Exception,match="超出允许"):w.software("verify")
    assert not check(p)[0]


@ARM
def test_fully_different_student_timer_no_oled(tmp_path):
    p=device(tmp_path)
    spec={"inputs":[{"id":"STEP","label":"脚踏","kind":"button","pin":"PA4","ms":30}],
          "leds":[{"id":"READY","label":"待机"},{"id":"WORK","label":"进行中"}]}
    w=plan(p,spec)
    w.write_file("firmware/logic.c",'''#include "io.h"
void control(uint32_t ms,uint32_t in,Output *out){
  out->leds= (in&IN_STEP) && ms>=100 ? LED_WORK : LED_READY;
}''')
    w.write_file("scenarios.json",json.dumps([
        dict(name="到时允许",steps=[[100,"STEP",{"always":{"leds":"READY"}}],[10,"STEP",{"leds":"WORK"}]]),
        dict(name="滤波去抖",steps=[[200,"",{"leds":"READY"}],[20,"STEP",{"leds":"READY"}],
                             [10,"",{}],[30,"STEP",{"leds":"WORK"}]])]))
    assert run_pipeline(p)["status"]=="verified"
    assert Model(p).relation["bb"][1]["host:PA4"]=="STEP"
    assert not (p/"build/simulation.json").read_text(encoding="utf8").count("PHOTO")


def test_io_mailbox_interpretation_is_separate_from_tag_and_actuation():
    import struct
    from lab.hardware import decode
    sample=struct.pack("<6I",0x314C4245,14,0x494f0107,6<<16|17,1<<16|1230,14)
    d=decode(sample)
    assert d["rom"]=="" and d["tick"]==14
    assert d["io"]==dict(online=True,invalid=False,leds=1,state=7,inputs=17,value=6,servo=1230)
    with pytest.raises(ValueError):decode(sample[:-4]+bytes(4))


def test_additional_notes_are_opt_in_and_local(tmp_path):
    from lab.review import optional_notes
    p=device(tmp_path)
    for n in ("额外操作规范.md","聊天备忘.md","私密笔记.md","使用说明.md"):
        (p/n).write_text("本地说明",encoding="utf8")
    assert optional_notes(p)==["额外操作规范.md"]
    q=restore(export(p),tmp_path/'甲')
    assert (q/'使用说明.md').exists() and not (q/'额外操作规范.md').exists()
    q=restore(export(p,["额外操作规范.md"]),tmp_path/'乙')
    assert (q/'额外操作规范.md').exists() and not (q/'聊天备忘.md').exists()
    with pytest.raises(ValueError):export(p,["../外部.md"])


def test_panel_from_transmitted_page_data_random_access():
    from lab.io_fixture import Screen
    from lab.io_replay import PixelHistory
    s=Screen(False)
    def command(*message):
        s.data=[0x78,*message]
        s.end()
        assert not s.fail
    command(0,0xb3,0,0x11)
    command(0x40,0x41,0x5a)
    s.latch(0)
    assert not s.changes
    command(0,0xaf)
    s.latch(4)
    first=bytes(s.ram)
    assert first[400:402]==bytes.fromhex("415a")
    command(0x40,0x16,0x28)
    s.latch(7)
    second=bytes(s.ram)
    command(0,0xae)
    s.latch(9)
    command(0,0xaf)
    s.latch(12)
    history=PixelHistory(s.report()["changes"])
    assert history.at(3) is None
    assert history.at(6)==first
    assert history.at(7)==second
    assert history.at(10) is None
    assert history.at(12)==second
    assert history.at(4)==first
    assert history.at(1) is None
    assert history.at(8)==second
    assert len(s.changes)==4 and len(s.changes[1][-1])==32


def test_cli_io_dry_apply_and_notes(tmp_path,monkeypatch):
    import bench
    import zipfile
    monkeypatch.setattr(bench,"HOME",tmp_path.resolve())
    p=device(tmp_path.resolve())
    f=tmp_path/"kit.json"
    f.write_text(json.dumps(optics()),encoding="utf8")
    def execute(*args):
        return bench.execute(bench.parser().parse_args(args))
    args=["io-plan",p.name,str(f)]
    assert execute("io-schema")["type"]=="io"
    preview=execute(*args)
    assert not preview["written"] and not (p/"io.json").exists()
    assert execute(*args,"--apply")["channels"]==preview["channels"]
    assert confirm_io(p,complete=False).spec["inputs"][0]["pin"]=="PB10"
    (p/"调试笔记.md").write_text("已复核",encoding="utf8")
    with zipfile.ZipFile(execute("export",p.name,"--note","调试笔记.md")["file"]) as z:
        assert "调试笔记.md" in z.namelist()
    with pytest.raises(ValueError):
        execute("export",p.name,"--note","../笔记.md")


def test_append_preserves_existing_and_recovers_only_new_tail(tmp_path):
    from lab.assistant import ACTIONS
    p=device(tmp_path)
    w=plan(p)
    assert {'append_cases','revise_case'} <= ACTIONS.keys()
    assert "append_cases" in w.tool(dict(action="list"))
    fn="scenarios.json"
    good=cases()
    w.tool(dict(action="write",name=fn,content=json.dumps(good)))
    before=(p/fn).read_bytes()
    stale=cases()
    del stale[0]["steps"][1][2]["always"]["state"]
    stale[1]["offline"]=1
    new=dict(name="临界脉冲",steps=[[10,"LIGHT",{"always":{"servo":0}}]])
    for value in [good[:1],good[::-1],stale+[new]]:
        with pytest.raises(ValueError,match="拦截"):
            w.tool(dict(action="write",name=fn,content=json.dumps(value)))
        assert (p/fn).read_bytes()==before
    assert '保留原 2' in w.tool(dict(action='append_cases',name='draft'))
    assert read_json(p/fn)==good+[new]
    assert any(path.read_bytes()==before for path in (p/'revisions').rglob(fn))
    with pytest.raises(ValueError):w.tool(dict(action='append_cases',name='draft'))
    with pytest.raises(ValueError,match="重名"):
        w.tool(dict(action='append_cases',content=json.dumps([new])))
    with pytest.raises(ValueError,match="重复键"):
        w.tool(dict(action='append_cases',content='[{"name":"A","name":"B"}]'))
    assert read_json(p/fn)==good+[new]


def test_case_draft_ambiguity_revision_and_stale_edits(tmp_path):
    p=device(tmp_path)
    w=Workspace(p)
    with pytest.raises(ValueError):w.tool(dict(action='append_cases',content=json.dumps(cases())))
    w=plan(p)
    fn='scenarios.json'
    w.tool(dict(action='append_cases',content=json.dumps(cases())))
    new=dict(name="触点保持",steps=[[100,"HOLD",{"state":0}]])
    with pytest.raises(ValueError,match="拦截"):
        w.tool(dict(action='write',name=fn,content=json.dumps(cases()[::-1]+[new])))
    with pytest.raises(ValueError,match="顺序"):w.tool(dict(action='append_cases',name='draft'))
    w.tool(dict(action='append_cases',content=json.dumps([new])))
    corrected={**new,"steps":[[120,"HOLD",{"always":{"state":0}}]]}
    revise=dict(before=new,after=corrected,reason='输入保持时间按规格修订　120\u00a0ms')
    with pytest.raises(ValueError,match="依据"):
        w.tool(dict(action='revise_case',content=json.dumps({**revise,"reason":""})))
    with pytest.raises(ValueError):
        w.tool(dict(action='revise_case',content=json.dumps({**revise,"after":cases()[0]})))
    assert read_json(p/fn)==cases()+[new]
    w.tool(dict(action='revise_case',content=json.dumps(revise)))
    assert '输入保持时间按规格修订 120 ms' in w.logs()
    with pytest.raises(ValueError,match="before"):
        w.tool(dict(action='revise_case',content=json.dumps(revise)))
    assert read_json(p/fn)==cases()+[corrected]
    with pytest.raises(ValueError):
        w.tool(dict(action='write',name=fn,content=json.dumps(cases()+[new])))
    w.write_file(fn,json.dumps(cases()+[new]),source="手工")
    with pytest.raises(ValueError,match="未变化"):
        w.tool(dict(action='append_cases',name='draft'))


def test_case_index_and_local_edits_are_atomic(tmp_path):
    p=device(tmp_path)
    w=plan(p)
    assert json.loads(w.tool(dict(action="cases")))['场景数']==0
    w.tool(dict(action='append_cases',content=json.dumps(cases())))
    assert json.loads(w.tool(dict(action="cases")))['剩余场景数']==58
    assert json.loads(w.tool(dict(action="cases",name="2")))==cases()[1]
    with pytest.raises(ValueError):w.tool(dict(action="cases",name="0"))
    fn="firmware/logic.c"
    w.write_file(fn,PROGRAM)
    def patch(*changes,name=fn):
        return w.tool(dict(action="edit_text",name=name,content=json.dumps(
            [dict(before=a,after=b) for a,b in changes])))
    before=(p/fn).read_bytes()
    for bad in ("not found","out->","", "1800","180"):
        with pytest.raises(ValueError):
            patch(("1800","1500"),(bad,"700"))
        assert (p/fn).read_bytes()==before
    for protected in ("firmware/main.c","firmware/io.h","scenarios.json","io.json","../a.md"):
        with pytest.raises(ValueError):patch(("x","y"),name=protected)
    patch(("1800","1650"),("OFF","IDLE"))
    assert (p/fn).read_text(encoding="utf8")==PROGRAM.replace("1800","1650").replace("OFF","IDLE")
    assert any(f.read_bytes()==before for f in (p/'revisions').rglob("logic.c"))
    with pytest.raises(ValueError):patch(("1800","1510"))
