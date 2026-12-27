"""Execute project-defined input traces on the built M3 image, from reset.

Only the peripherals needed for a BenchLab I/O carrier are modelled. This does
not estimate CPU deadlines or generate forces, light, current or physical travel.
"""
from __future__ import annotations
import csv
from functools import lru_cache
import json
import re
import struct
import sys
from pathlib import Path

from .hardware import BASE, BOX, binary, digest, run as execute, vectors
from .io_firmware import port
from .io_plan import confirm_io, _integer, _label
from .workspace import read_json
from .targets import profile, project_board

A,B,T2,T3=0x40010800,0x40010c00,0x40000000,0x40000400
FONTS=" 0123456789ABCDEFGHIJKLMNOPQRSTUVWXYZ:.-/+=!?[]_%*<>"
FIELDS=["ms","raw","in","state","value","servo","leds","online","text"]
BITFIELDS=("servo","state","value","leds","text","online")


def bits(items,value):
    ids=[p["id"] for p in items]
    if not isinstance(value,str):raise ValueError("激活集合应为用空格分隔的 ID 字符串，全部释放用空串。")
    names=value.split()
    invalid=set(names)-set(ids)
    if invalid or len(names)!=len(set(names)):
        raise ValueError("重复或未知通道 "+value[:80]+"。可用 "+" ".join(ids))
    return sum(1<<ids.index(k) for k in names)


def labels(items,mask):
    return " ".join(p["id"] for i,p in enumerate(items) if mask>>i&1)


def _expect(d,want,covered,*,nested=False):
    if not isinstance(want,dict) or set(want)-set(BITFIELDS)-({"always"} if not nested else set()):
        raise ValueError("期望应为对象，支持 state/value/servo/leds/text/online，always 内不能嵌套 always。")
    for key,value in want.items():
        if key=="always":
            if not value:raise ValueError("always 至少需要一个断言。")
            _expect(d,value,covered,nested=True)
            continue
        if key=="text":
            if not d["oled"] or not isinstance(value,str) or not value.strip() or len(value)>16 or set(value)-set(FONTS):
                raise ValueError("text 需要 OLED 和一行内非空的 1–16 个支持的英文大写、数字或标点。")
        elif key=="online":
            if not d["oled"] or value not in (True,False) or type(value)!=bool:raise ValueError("online 必须为布尔值，且需要屏。")
        elif key=="leds":
            if not d["leds"]:raise ValueError("未配置 LED。")
            bits(d["leds"],value)
        elif key=="servo":
            if not d["servo"]:raise ValueError("未配置舵机。")
            _integer(value,0,2000,key)
            if 0<value<1000:raise ValueError("servo 应为 0 或 1000–2000。")
        else:_integer(value,0,255 if key=="state" else 65535,key)
        covered.add(key)


def times(case,count):
    """Map nominal test slots to the firmware uint32_t ms argument, not wall-clock measurements."""
    events=case.get("skips",[])
    if "skips" in case and (not isinstance(events,list) or not 1<=len(events)<=32):
        raise ValueError("skips 需为 1–32 项数组。")
    jump={}
    last=0
    for pair in events:
        if (not isinstance(pair,list) or len(pair)!=2 or any(type(v)!=int or v%10 for v in pair)
                or not last<pair[0]<count*10 or not 0<pair[1]<=0xffffffff):
            raise ValueError("skips 逐项写 [非首帧刻度ms,额外跳过ms]。刻度递增、在场景内，两项都是 10 的正整数倍。")
        last=pair[0];jump[last]=pair[1]
    result=[]
    delay=0
    for t in range(0,count*10,10):
        delay+=jump.get(t,0)
        result.append((t+delay)&0xffffffff)
    return result


def validate_events(d,case,duration):
    if "skips" in case:
        if profile(d).legacy:raise ValueError("此主控不支持额外的时钟跳变注入。")
        times(case,duration//10)
    if "outages" in case:
        outages=case["outages"]
        if (not d["oled"] or case.get("offline") or not isinstance(outages,list)
                or not 1<=len(outages)<=32):
            raise ValueError("outages 仅用于带屏场景，需 1–32 个离线时段，不得与 offline:true 合用。")
        last=0
        for pair in outages:
            if (not isinstance(pair,list) or len(pair)!=2 or
                    any(type(x)!=int or x%10 for x in pair) or not last<=pair[0]<pair[1]<=duration):
                raise ValueError("outages 按顺序填写不重叠的 [起始毫秒,结束毫秒]，10 ms 对齐且不越界。")
            last=pair[1]


def validate(d,tests,*,full=True):
    if not isinstance(tests,list) or not 1<=len(tests)<=60 or (full and len(tests)<2):
        raise ValueError("scenarios.json 需要 2–60 个独立场景。")
    on=off=total=samples=0
    codes=set()
    seen=set();covered=set()
    for case in tests:
        if not isinstance(case,dict) or set(case)-{"name","steps","offline","outages","skips"}:
            raise ValueError("场景包含 name、steps 和可选 offline、outages 或 skips。")
        name=_label(case.get("name"),45,"场景名")
        if name in seen:raise ValueError("场景重名 "+name)
        seen.add(name)
        if type(case.get("offline",False))!=bool or (case.get("offline") and not d["oled"]):
            raise ValueError("offline 仅适用于 OLED，值为布尔。")
        steps=case.get("steps")
        if not isinstance(steps,list) or not 1<=len(steps)<=400:raise ValueError(name+" 的步骤数须为 1–400。")
        checks=set();duration=0
        for i,row in enumerate(steps,1):
            try:
                if not isinstance(row,list) or len(row)!=(4 if d.get("hx711") or d.get("pot") else 3):
                    if d.get("pot"):raise ValueError('每步用 [毫秒,"激活 ID",期望,旋钮原码]。')
                    raise ValueError('每步用 [毫秒,"激活 ID",期望,原码或 null]。' if d.get("hx711") else '每步用 [毫秒,"所有当前有效 ID",期望对象]。')
                ms,names,want=row[:3]
                if _integer(ms,10,60000,"持续时间")%10:raise ValueError("需要 10 ms 的整数倍。")
                if d.get("pot"):
                    codes.add(_integer(row[3],0,profile(d).adc_max,"旋钮原码"))
                if d.get("hx711") and row[3] is not None:
                    _integer(row[3],-8388608,8388607,"原码")
                    samples+=int(max(400,((duration+99)//100)*100)<duration+ms)
                duration+=ms
                mask=bits(d["inputs"],names)
                on|=mask
                off|=~mask
                _expect(d,want,checks)
            except ValueError as err:raise ValueError(f"{name} 第 {i} 步 · {err}") from err
        if not checks:raise ValueError(name+" 至少需要一个断言。")
        if duration>90000:raise ValueError(name+" 超过单场景 90 秒的上限。")
        validate_events(d,case,duration)
        covered.update(checks);total+=duration
    if total>360000:raise ValueError("合计最大 360 秒。请拆分场景。")
    missed=labels(d["inputs"],~(on&off))
    if full and d.get("hx711") and not samples:raise ValueError("至少在 400 ms 起每 100 ms 的采样点提供一笔有效原码。")
    if full and d.get("pot") and len(codes)<2:raise ValueError("请至少测试两种不同的旋钮原码。")
    if full and missed:raise ValueError("尚未覆盖激活和释放 "+missed)
    needed={k for k,s in (("servo","servo"),("leds","leds"),("text","oled")) if d[s]}
    if full and needed-covered:raise ValueError("缺少输出断言 "+" ".join(sorted(needed-covered)))
    if full and d["oled"] and not any(not case.get("offline") for case in tests):
        raise ValueError("至少需要一个显示在线场景。")
    return tests


def disconnections(case, ticks):
    flags=[case.get("offline",False)]*ticks
    for start,stop in case.get("outages",[]):
        flags[start//10:stop//10]=[True]*((stop-start)//10)
    return flags


@lru_cache(maxsize=1)
def _glyphs():
    """Reference raster from the shared 5×7 artwork, independent of the driver's scan order."""
    from .config import BASE as root
    artwork=(root/"firmware/io_driver.c").read_text(encoding="utf8")
    data=artwork.split("ink[][5]={",1)[1].split("};",1)[0]
    glyphs=[bytes([0,*map(int,g.split(",")),0,0]) for g in re.findall(r"\{([0-9,]+)\}",data)]
    if len(glyphs)!=len(FONTS) or any(len(x)!=8 for x in glyphs):
        raise ValueError("内置字库不完整。")
    return dict(zip(FONTS,glyphs))


class Screen:
    """Observe GPIO edges, ACK bytes, page address commands and GDDRAM writes."""
    def __init__(self,offline):
        self.offline=offline
        self.active=self.on=False
        self.nbits=self.byte=self.packets=self.payload=self.nacks=0
        self.addr=self.page=0
        self.data=[]
        self.ram=bytearray(1024)
        self.changes=[]
        self.dirty=set()
        self.visible=False
        self.ack=False
        self.remaining=self.scans=self.recoveries=0
        self.retrying=False
        self.capture=None
        self.fail=""

    def edge(self,before,after):
        if before&after&64 and (before^after)&128:
            if not after&128:
                self.active=True;self.nbits=self.byte=0;self.data=[]
            elif self.active:
                self.active=False
                self.end()
        elif self.active and after&64 and not before&64:
            self.nbits+=1
            if self.nbits==9:
                self.data.append(self.byte)
                self.byte=self.nbits=0
            else:self.byte=(self.byte<<1)|int(bool(after&128))

    def end(self):
        if not self.data or self.data[0]!=0x78:
            self.fail="OLED 地址或起止条件错误，应为 0x3C 写事务。";return
        if self.offline:
            if len(self.data)!=1:self.fail="未按 OLED 无应答终止传输。"
            self.nacks+=1
            self.on=self.ack=False
            self.retrying=True
            self.remaining=0
            return
        self.packets+=1
        self.ack=True
        if len(self.data)<3:self.fail="显示事务缺少有效数据。";return
        cmd=self.data[1];data=self.data[2:]
        if cmd==0x40:
            for b in data:
                offset=128*self.page+self.addr
                if self.ram[offset]!=b:self.dirty.add(offset//16)
                self.ram[offset]=b
                self.addr=(self.addr+1)%128
            self.payload+=len(data)
        elif cmd==0 and data==[0xaf]:self.on=True
        elif cmd==0 and data[0]==0xae:
            self.on=False
            self.remaining=65
            self.base=self.payload
        elif (cmd==0 and len(data)==3 and 0xb0<=data[0]<=0xb7
              and data[1]<16 and 0x10<=data[2]<0x18):
            self.page=data[0]-0xb0
            self.addr=data[1]+(data[2]-16)*16
        else:self.fail="OLED 页地址命令不合法。"

    def pins(self,latched):
        return latched & ~128 if self.active and self.nbits==0 and self.data and not self.offline else latched

    def latch(self,index):
        """Capture what has actually been sent, after the software tick but before the next input."""
        if self.on!=self.visible:
            self.changes.append([index,0 if self.on else -1,self.ram.hex() if self.on else ""])
            self.visible=self.on
        elif self.on:
            for slot in sorted(self.dirty):
                start=slot*16
                self.changes.append([index,start,self.ram[start:start+16].hex()])
        self.dirty.clear()

    def verify_scan(self,lines,coherent):
        # Initialization takes one tick. First pass clears eight pages, later
        # passes update four text pages, skipping blank rows. Re-initializing
        # after a bus error starts a fresh pass even if the text is unchanged.
        if not self.remaining:return
        if self.remaining in (64,32) and (self.remaining==64 or self.on):
            self.capture=tuple(lines)
        self.remaining-=1
        if self.remaining:return
        if not self.on or self.payload-self.base<1024:
            raise ValueError("屏幕未完成整屏初始化或恢复。")
        if coherent:
            font=_glyphs()
            expected=b"".join(b"".join(font[c] for c in row.ljust(16))+bytes(128)
                              for row in self.capture)
            if expected!=self.ram:
                raise ValueError("整屏扫描结束时，屏幕像素与本轮开始时的四行文字不一致。")
        self.scans+=1
        if self.retrying:self.recoveries+=1
        self.retrying=False
        self.remaining=32

    def report(self):
        return dict(packets=self.packets,payload=self.payload,nacks=self.nacks,lit=self.on,changes=self.changes,
                    scans=self.scans,recoveries=self.recoveries,
                    pixels=self.ram.hex() if self.on else "")


def expect(d,frame,want):
    live=dict(zip(FIELDS,frame))
    for key,value in want.items():
        if key=="always":continue
        actual=live[key]
        if key=="leds":
            if bits(d["leds"],value)==actual:continue
            actual=labels(d["leds"],actual) or "全部灭"
        if key=="text":
            if any(value in s for s in actual):continue
            actual=" / ".join(actual)
        if actual!=value:
            raise ValueError(f"{key} 期望 {value!r}，读到 {actual!r}。当拍状态 {live['state']}，"
                             f"数值 {live['value']}，指令 {live['servo']} µs，过滤后输入 "
                             f"{labels(d['inputs'],live['in']) or '无'}。")


def symbols(folder):
    b=project_board(folder)
    if not b.legacy:
        from .target_image import load_elf
        from .hardware import current_build
        if not current_build(folder):raise ValueError("可执行文件与源码或目标板不匹配，请重新构建。")
        return load_elf(folder/"build/app.elf",(folder/"build/app.bin").read_bytes(),b)
    table=execute([binary("arm-none-eabi-nm"),"-n",folder/"build/app.elf"])
    m=re.search(r"(?m)^([A-Fa-f0-9]{8})\s+[Bb]\s+io_surface\s*$",table)
    if not m or not BOX+32<=int(m[1],16)<=BOX+0x5000-68:raise ValueError("ELF 缺少有效显示缓冲区。请重新编译。")
    addr=int(m[1],16)
    spec=read_json(folder/"io.json",{})
    if spec.get("raw_inputs"):
        r=re.search(r"(?m)^([A-Fa-f0-9]{8})\s+[Bb]\s+io_snapshot\s*$",table)
        if not r or not BOX+32<=int(r[1],16)<=BOX+0x5000-4:raise ValueError("ELF 缺少有效的原始采样快照。")
        addr=(addr,int(r[1],16))
    if not spec.get("hx711"):return addr
    h=re.search(r"(?m)^([A-Fa-f0-9]{8})\s+[Bb]\s+io_bridge\s*$",table)
    if not h or not BOX+32<=int(h[1],16)<=BOX+0x5000-8:raise ValueError("ELF 缺失采集缓冲区。")
    return addr,int(h[1],16)


class Bridge:
    """Respond to the actual PD_SCK edges. This is a digital, not an analog or cycle model."""
    def __init__(self):
        self.pulses=self.last=0
        self.samples=[]

    def edge(self,before,after):
        if after&2048 and not before&2048:self.pulses+=1

    def pin(self,sample):
        if sample is None or self.pulses>=25:return 1024
        if not self.pulses:return 0
        return ((sample>>(24-self.pulses))&1)<<10

    def frame(self,n,sample,actual,latch):
        if self.pulses!=(25 if sample is not None else 0) or latch&2048:
            raise ValueError(f"HX711 时钟数量错误 {self.pulses} 或空闲非低。")
        if sample is not None:
            self.last=sample
            self.samples.append([n*10,sample])
        self.pulses=0
        if actual!=(self.last,int(sample is not None)):
            raise ValueError(f"采集原码或新样本标志不符，实际 {actual}，期待 {self.last} / {int(sample is not None)}。")


def simulate(image,d,case,surface):
    if not profile(d).legacy:
        from .target_cpu import simulate as portable
        return portable(image,d,case,surface)
    from unicorn import Uc, UcError, UC_ARCH_ARM, UC_MODE_THUMB, UC_MODE_MCLASS, UC_HOOK_MEM_READ, UC_HOOK_MEM_WRITE
    from unicorn.arm_const import UC_ARM_REG_SP
    vectors(image)
    sp,entry=struct.unpack_from("<II",image)
    cpu=Uc(UC_ARCH_ARM,UC_MODE_THUMB|UC_MODE_MCLASS)
    for addr,size in ((BASE,65536),(BOX,0x5000),(T2,0x30000),(0xe000e000,0x1000)):cpu.mem_map(addr,size)
    cpu.mem_write(BASE,image)
    cpu.reg_write(UC_ARM_REG_SP,sp)
    def put(addr,value):cpu.mem_write(addr,struct.pack("<I",value&0xffffffff))
    def get(addr):return struct.unpack("<I",cpu.mem_read(addr,4))[0]
    def mode(pin):
        r=port(pin)
        return (get((B if r>=16 else A)+(4 if r&8 else 0))>>((r%8)*4))&15
    for bank in (A,B):
        put(bank,0x44444444);put(bank+4,0x44444444)
    timeline=[];levels={};steps=[]
    bridge=Bridge() if d.get("hx711") else None
    if bridge:surface,buffer=surface
    if d.get("raw_inputs"):surface,snapshot=surface
    def code_at(n):
        if n>=40 and n%10==0:return steps[timeline[n][1]-1][4]
    for i,row in enumerate(case["steps"],1):
        ms,names,want=row[:3]
        mask=bits(d["inputs"],names)
        levels[mask]=sum(((int(p["active"]=="low")^((mask>>j)&1))<<port(p["pin"])) for j,p in enumerate(d["inputs"]))
        steps.append([len(timeline)*10,*row])
        for tick in range(ms//10):timeline.append((mask,i,want,tick==ms//10-1))
    frames=[];errors=[]
    offline=disconnections(case,len(timeline))
    screen=Screen(offline[0])
    latched=clocks=stable=assertions=0
    runs=[0]*len(d["inputs"])
    def check(ok,why):
        if not ok:raise ValueError(why)
    def read(uc,access,addr,size,value,ctx):
        nonlocal clocks
        if addr==T3+16:
            clocks+=1;put(addr,1)
        elif addr==A+8 or addr==B+8:
            raw=levels[timeline[len(frames)][0]]
            if addr==B+8 and bridge:raw|=bridge.pin(code_at(len(frames)))<<16
            put(addr,raw&65535 if addr==A+8 else (raw>>16)|(screen.pins(latched)&0xc0))
    def configuration():
        check((get(0x40021018)&12)==12 and (get(0x4002101c)&2),"没有打开 GPIO 或 TIM3 时钟。")
        check(get(T3+40)==7 and get(T3+44)==9999 and get(T3)&1,"TIM3 周期与逻辑步长不符。")
        for p in d["inputs"]:check(mode(p["pin"])==4,p["pin"]+" 未设为高阻输入。")
        for p in d["leds"]:check(mode(p["pin"])==2,p["pin"]+" 未设为 LED 推挽输出。")
        if d["servo"]:
            check(mode("PA0")==10 and get(0x4002101c)&1,"PA0/TIM2 信号未开启。")
            check(get(T2+40)==7 and get(T2+44)==19999 and (get(T2)&129)==129 and get(T2+24)==104
                  and get(T2+32)==1,"TIM2 预装载、极性或分频错误。")
        if bridge:check(mode("PB10")==8 and latched&1024 and mode("PB11")==2,"采集引脚未配置为上拉输入和推挽输出。")
        if d["oled"]:check(mode("PB6")==mode("PB7")==6,"I²C 必须为开漏输出。")
    def frame():
        nonlocal stable,assertions
        n=len(frames)
        raw,step,want,end=timeline[n]
        try:
            seq,code,lo,hi,last=struct.unpack("<5I",cpu.mem_read(BOX+4,20))
            check(last==seq==n+1 and clocks==n and code>>16==0x494f,"心跳、时基或复位次序错误。")
            check(not code&512,"应用输出超出允许的脉宽或 LED 范围。")
            if n==0 or end:configuration()
            if d.get("raw_inputs"):check(get(snapshot)==raw,"同拍原始激活掩码与输入激励不符。")
            if bridge:bridge.frame(n,code_at(n),struct.unpack("<2i",cpu.mem_read(buffer,8)),latched)
            for j,p in enumerate(d["inputs"]):
                runs[j]=runs[j]+10 if (raw^stable)&(1<<j) else 0
                if runs[j]>=p["ms"]:
                    stable^=1<<j
                    runs[j]=0
            check((lo&65535)==stable,"GPIO 极性或滤波窗口与接线不符。")
            pwm=get(T2+52) if d["servo"] else 0
            led=(latched>>12)&((1<<len(d["leds"]))-1)
            check(pwm==(hi&65535) and led==hi>>16,"物理端口寄存器与应用输出不符。")
            content=[];online=bool(code&256)
            if d["oled"]:
                check(not screen.fail,screen.fail)
                screen.latch(n)
                check(online==screen.ack,"屏幕状态与总线的实际应答不符。")
                data=bytes(cpu.mem_read(surface,68))
                content=[data[r:r+16].decode("ascii").rstrip() for r in range(0,68,17)]
                check(set("".join(content))<=set(FONTS),"显示缓冲存在字库不支持的字符。")
                screen.verify_scan(content,d.get("version",1)>=2)
                if n+1<len(offline):screen.offline=offline[n+1]
            row=[n*10,raw,stable,code&255,lo>>16,pwm,led,online,content]
            if "always" in want:
                expect(d,row,want["always"]);assertions+=len(want["always"])
            if end:
                expect(d,row,want);assertions+=len(set(want)-{"always"})
            frames.append(row)
        except Exception as exc:
            raise ValueError(f"第 {step} 步，{n*10} ms，注入 {labels(d['inputs'],raw) or '无'} · {exc}") from exc
        if len(frames)==len(timeline):cpu.emu_stop()
    def write(uc,access,addr,size,value,ctx):
        nonlocal latched
        if addr==B+16:
            after=(latched|(value&65535))&~(value>>16)
            if bridge:bridge.edge(latched,after)
            if d["oled"] and latched!=after:screen.edge(latched,after)
            latched=after
        elif addr==BOX and value==0x314c4245:
            try:frame()
            except Exception as exc:errors.append(exc);cpu.emu_stop()
    cpu.hook_add(UC_HOOK_MEM_READ,read,begin=T3+16,end=B+8)
    for address in (B+16,BOX):cpu.hook_add(UC_HOOK_MEM_WRITE,write,begin=address,end=address+3)
    try:
        cpu.emu_start(entry,BASE+len(image),timeout=15_000_000,count=min(175_000_000,2000000+len(timeline)*33000))
    except UcError as err:raise ValueError(f"运行在 {len(frames)*10} ms 中断 · {err}") from err
    if errors:raise errors[0]
    if len(frames)!=len(timeline):raise ValueError(f"ARM 只运行 {len(frames)}/{len(timeline)} 帧。检查延时、死循环和内存。")
    if d["oled"] and len(frames)>=9:
        check(screen.nacks or screen.packets,"未观察到 OLED 地址或应答。")
    if d["oled"] and not any(offline) and len(frames)>=73:
        check(screen.payload>=1024 and screen.on,"未完成 OLED 整屏写入与点亮命令。")
    result=dict(name=case["name"],steps=steps,frames=frames,checks=assertions,display=screen.report(),offline=case.get("offline",False))
    for key in ("outages","skips"):
        if key in case:result[key]=case[key]
    if bridge:result["samples"]=bridge.samples
    return result


def run(folder,cases=None):
    folder=Path(folder).resolve()
    d=confirm_io(folder).spec
    tests=validate(d,read_json(folder/"scenarios.json") if cases is None else cases,full=cases is None)
    surface=symbols(folder)
    image=(folder/"build/app.bin").read_bytes()
    results=[]
    for i,case in enumerate(tests,1):
        try:results.append(simulate(image,d,case,surface))
        except ValueError as err:raise ValueError(f"场景 {i}「{case['name']}」{err}") from err
    if cases is None and d["oled"] and not any(r["display"]["lit"] for r in results):
        raise ValueError("至少安排一个有屏幕且持续 730 ms 以上的场景，以便实际检查完整刷新。")
    return dict(kind="io",target=profile(d).key,boundary=profile(d).boundary,cases=[x["name"] for x in results],sha256=digest(image),runs=results,columns=FIELDS,
                ticks=sum(len(r["frames"]) for r in results),checks=sum(r["checks"] for r in results))


def trace(folder,data):
    with (folder/"build/trace.csv").open("w",encoding="utf-8-sig",newline="") as file:
        writer=csv.writer(file)
        extra=["adc_fresh_code"] if data["runs"] and "samples" in data["runs"][0] else []
        ts=any("clock_ms" in r for r in data["runs"])
        writer.writerow(["case",*FIELDS,*extra,*(["firmware_now_ms"] if ts else [])])
        for r in data["runs"]:
            samples=dict(r.get("samples",[]))
            for row in r["frames"]:
                tail=[samples.get(row[0],"")] if extra else []
                if ts:tail.append(r["clock_ms"][row[0]//10] if "clock_ms" in r else row[0])
                writer.writerow([r["name"],*row[:-1]," / ".join(row[-1]),*tail])


if __name__=="__main__":
    try:print(json.dumps(run(Path(sys.argv[1])),ensure_ascii=True,separators=(",",":")))
    except Exception as exc:
        print(str(exc),file=sys.stderr)
        raise SystemExit(1)
