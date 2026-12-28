"""Public, synthetic two-slave I2C example. No project files, account or real sensors.

Requires a verified Nano 33 IoT toolchain. Emits only two offline HTML files
and a compact measurement summary, never an executable or a project receipt.
"""
from __future__ import annotations

import argparse
from hashlib import sha256
import json
import os
from pathlib import Path
import sys
import tempfile

BASE = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(BASE))

SPEC = dict(fqbn="arduino:samd:nano_33_iot",version="1.8.14",period=50,features=["i2c"],
            devices=[dict(id="U2",part="INPUT",links=["i2c"]),dict(id="U3",part="PANEL",links=["i2c"])])
INPUT = """namespace Input {
  int sample(){
    uint8_t cmd=0x11, value=0;
    return B::i2c(0x49,&cmd,1,&value,1)?value:-1;
  }
}
"""
PANEL = """namespace Panel {
  bool set(uint8_t state, uint8_t value, uint8_t failures){
    uint8_t buf[4]={0x10,state,value,failures};
    return B::i2c(0x26,buf,4,nullptr,0);
  }
}
"""
APP = """static bool high=false;
static uint8_t misses=0;
void appBegin(uint32_t now){
  B::wireBegin(100000);
}
void appTick(uint32_t now){
  int x=Input::sample();
  if(x>=160) high=true;
  if(x>=0 && x<=120) high=false;
  bool ok=Panel::set(x<0 ? 2 : (high ? 1 : 0), x<0 ? 0 : (uint8_t)x, misses);
  if(!ok && misses<255) ++misses;
}
"""
# Use fixed or independently tabulated sequences. No host file or peripheral access.
SCRIPT = r"""
for idx,label in ipairs(names) do
  case(label, duration[idx],50,function()
    local reads,published,lost=0,0,0
    local seq={0,120,159,160,159,121,120,255}
    local want={0,0,0,1,1,1,0,1}
    local cycle=0
    local fault=false
    return function(op,a,b,d,n,t,path)
      if op=="wireBegin" then check(a==100000,"speed") end
      if op~="i2c" then return end
      if a==0x49 then
        check(d=="\x11" and n==1,"register")
        reads=reads+1
        cycle=(reads-1)%8+1
        fault=(stress and idx==1 and cycle==2) or (stress and idx==2 and cycle==6)
        if fault then return idx==1 and -1 or "" end
        local x=seq[cycle]
        if not stress and idx==1 then x=120 end
        if not stress and idx==2 then x=200 end
        return string.char(x)
      end
      check(a==0x26 and n==0 and #d==4,"panel packet")
      local state,x=want[cycle],seq[cycle]
      if not stress and idx==1 then state,x=0,120 end
      if not stress and idx==2 then state,x=1,200 end
      if fault then state,x=2,0 end
      check(d==string.char(16,state,x,math.min(255,lost)),"state, input, cumulative write failures")
      if stress and ((idx==3 and cycle==1) or (idx==4 and reads<=260)) then
        lost=lost+1
        return -1
      end
      published=published+1
      return 0
    end,function(files)
      check(published>0,"no true output")
      check(published+lost==duration[idx]//50,"all frames attempted")
      check(reads==published+lost,"one read per output")
      if stress and idx==4 then check(lost==260,"saturation and recovery") end
    end
  end, idx==4 and 4294967200 or 0)
end
"""
NORMAL = r"""
local stress=false
local names={"低位保持 · 120","高位保持 · 200","迟滞区进出 · 120 ↔ 160","时间回绕 · 边界序列"}
local duration={800,1600,3200,1600}
""" + SCRIPT
STRESS = r"""
local stress=true
local names={"读失败 · 恢复采样","短读 · 显式故障","写入拒绝 · 累计丢帧","连续拒绝 260 次 · 计数饱和后恢复"}
local duration={1600,1200,2400,13600}
""" + SCRIPT


def schematic():
    from lab.forge_wiring import validate
    modules=[]
    for ref,name,role,price,source,address in [
        ("U1","Arduino Nano 33 IoT","按 50 ms 调度读写，处理回绕和上下阈值。",165,SPEC["fqbn"],None),
        ("U2","INPUT · 虚拟采样端","响应 0x11 寄存器读取，返回 0 至 255 或注入故障。",12,INPUT,"0x49"),
        ("U3","PANEL · 虚拟状态端","接收状态、读数和累计失败数，模拟设备拒绝写入。",10,PANEL,"0x26")]:
        module=dict(id=ref,name=name,role=role,price=price,logicV=3.3,source=sha256(source.encode()).hexdigest()[:24])
        if address:
            module.update(address=address,powerV=3.3)
        modules.append(module)
    return validate(dict(title="双端 I²C 总线 · 虚拟装配样例",board="U1",budget=250,modules=modules,
        note="软件示例。两端为虚拟器件，价格用来演示计算，来源标识为示例内容摘要。不可据图采购或上电。",
        nets=[dict(name="3V3",type="power",volts=3.3,**{"from":"U1.3V3","to":["U2.VCC","U3.VCC"]}),
              dict(name="GND",type="ground",volts=0,**{"from":"U1.GND","to":["U2.GND","U3.GND"]}),
              *[dict(name=k,line=k,type="i2c",bus="Wire",volts=3.3,
                     **{"from":"U1."+pin,"to":["U2."+k,"U3."+k]}) for k,pin in [("SDA","A4"),("SCL","A5")]]],
        firmware={"SDA":"A4","SCL":"A5"},
        extras=[dict(name="面包板和跳线",scope="bb",price=10),
                dict(name="载板及插座",scope="pcb",price=26)]))


def produce(dest):
    from lab import forge_checks as checks, forge_wiring as wiring, forge_report as report, forge_store as db
    wire=schematic()
    data=dict(title="双端 I²C 故障回放 · 虚拟外设",cases=[],platform=SPEC["fqbn"],version=SPEC["version"])
    with tempfile.TemporaryDirectory(prefix="bl-model-") as temp:
        root=Path(temp)
        result=checks.run(root,SPEC,dict(wiring=wire),
            dict(U2=INPUT,U3=PANEL,app=APP,qa=NORMAL,stress=STRESS,docs="软件样本"),print)
        if not result["passed"]:
            raise ValueError(result["problems"])
        target=db.body(root,"build/result")
        data.update(board=target["name"],image=target["image_sha256"],bytes=target["flash_used"],
                    ram=target["ram"],used=target["static_ram"])
        for group,label in (("qa","功能"),("stress","压力")):
            data["cases"].extend(dict(c,suite=label) for c in db.body(root,"build/"+group)["cases"])
        summary=dict(fqbn=SPEC["fqbn"],physical=False,fixture="two virtual I2C endpoints",
                     cases=len(data["cases"]),sha256=data["image"],pins=result["pins"],
                     **{k:sum(c[k] for c in data["cases"]) for k in ("checks","ticks","transactions")})
        files={"hardware.html":report.html(data),"wiring.html":wiring.render(wire),
               "measurements.json":json.dumps(summary,ensure_ascii=False,indent=2)+"\n"}
    dest.mkdir(parents=True,exist_ok=True)
    for name,body in files.items():
        with (dest/name).open("x",encoding="utf8",newline="\n") as f:
            f.write(body)
    return summary


if __name__=="__main__":
    args=argparse.ArgumentParser(description=__doc__)
    args.add_argument("directory",type=Path)
    params=args.parse_args()
    with tempfile.TemporaryDirectory(prefix="bl-sample-") as temp:
        os.environ["BENCHLAB_HOME"]=temp
        print(json.dumps(produce(params.directory),ensure_ascii=False))
