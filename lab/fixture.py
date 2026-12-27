"""Execute the actual reset vector in a separate process and check each sample."""
from __future__ import annotations

import json
import math
from pathlib import Path
import struct
import sys
from .hardware import BASE, BOX, digest, vectors
from .spec import validate

GPIO = {"A": 0x40010800, "B": 0x40010C00}
ADC = 0x40012400
SYSTICK = 0xE000E010
RCC = 0x40021018


def vectors_for(spec):
    # Boundary probes and bounce. Derive expected I/O without reading compiled tables.
    trace=[]
    index=0
    while True:
        s=spec["states"][index]
        cond,n=s["when"],s["value"]
        if cond=="after":
            vals=[0]*(n//10)
        elif cond in ("pressed","released"):
            x=int(cond=="pressed")
            vals=[1-x]*3 + [x]*max(0,n//10-1) + [1-x,x if n>10 else 1-x,1-x]+[x]*(n//10)
        elif cond=="above":
            vals=[0,n-1,n-1,n]
        else:
            vals=[4095,n+1,n+1,n]
        trace.extend((index,value) for value in vals)
        index=s["goto"]
        if not index:break
    trace.append((0,0))
    if len(trace)>14000:raise ValueError("验证周期超过 140 秒。缩短演示周期后重试。")
    return trace


def simulate(image,spec,interrupt_adc=False,*,stimulus=None):
    from unicorn import Uc, UC_ARCH_ARM, UC_MODE_THUMB, UC_MODE_MCLASS, UC_HOOK_MEM_READ, UC_HOOK_MEM_WRITE
    from unicorn.arm_const import UC_ARM_REG_SP
    validate(spec)
    vectors(image)
    sp,entry=struct.unpack_from("<II",image)
    cpu=Uc(UC_ARCH_ARM, UC_MODE_THUMB|UC_MODE_MCLASS)
    for addr,size in ((BASE,65536),(BOX,0x5000),(0x40000000,0x30000),(0xE000E000,0x1000)):cpu.mem_map(addr,size)
    cpu.mem_write(BASE,image)
    cpu.reg_write(UC_ARM_REG_SP,sp)
    def put(addr,value):cpu.mem_write(addr,struct.pack("<I",value & 0xffffffff))
    def get(addr):return struct.unpack("<I",cpu.mem_read(addr,4))[0]
    for base in GPIO.values():
        put(base,0x44444444)
        put(base+4,0x44444444)
    trace=(stimulus if stimulus is not None else vectors_for(spec)) if not interrupt_adc else [(255,0)]
    inp=spec["input"]
    outs=spec["outputs"]
    kind=inp["kind"]
    readings=[]
    events=[]
    idx=0
    clocks=0
    last_tick=None
    latched={b:0 for b in GPIO.values()}
    faults=[]
    adc_started=False

    def pin_info(pin):
        return GPIO[pin[1]],int(pin[2:])

    def mode(pin):
        bank,num=pin_info(pin)
        return (get(bank+(num//8)*4) >> (4*(num%8)))&15

    def require(value,reason):
        if not value:raise ValueError(f"ARM 第 {idx+1} 帧校验失败，{reason}")

    def read(uc,access,addr,size,value,ctx):
        nonlocal clocks,adc_started
        if idx>=len(trace):return
        if addr==SYSTICK:
            clocks+=1
            put(addr,get(addr)|65536)
        elif addr in (GPIO["A"]+8,GPIO["B"]+8) and kind=="button":
            bank,num=pin_info(inp["pin"])
            put(addr,(1<<num) if bank+8==addr and not trace[idx][1] else 0)
        elif addr==ADC+8:
            put(addr,get(addr)&~(12 | (1<<22)))
        elif addr==ADC:put(ADC,2 if adc_started and not interrupt_adc else 0)
        elif addr==ADC+76:
            put(addr,trace[idx][1]);adc_started=False

    def frame():
        nonlocal idx,last_tick
        st,expected=trace[idx]
        _,count,code,raw,mask,mirror=struct.unpack("<6I",bytes(cpu.mem_read(BOX,24)))
        require(count==idx+1 and mirror==count,"心跳计数错误")
        require(get(RCC)&12==12,"GPIO 时钟未打开")
        require(get(SYSTICK+4)==7999 and get(SYSTICK)&7==5,"SysTick 时基异常")
        require(last_tick is None or clocks-last_tick==10,"采样周期并非 10 个节拍")
        last_tick=clocks
        if kind=="button":
            bank,num=pin_info(inp["pin"])
            require(mode(inp["pin"])==8 and latched[bank]&(1<<num),"按键未设为内部上拉")
        if kind in ("light","pot"):
            ch=int(inp["pin"][2:])
            require(mode(inp["pin"])==0 and (get(ADC+52)&31)==ch and get(RCC)&512,"ADC 脚或通道错误")
            require((get(ADC+16)>>(ch*3))&7==7,"ADC 采样时间错误")
        require(code==0xb3000000|st,f"状态应为 {st}，读到 {code&255}")
        require(raw==expected,"输入采样不符")
        expected_mask=0 if interrupt_adc else sum(1<<i for i in spec["states"][st]["on"])
        actual=0
        for i,out in enumerate(outs):
            bank,num=pin_info(out["pin"])
            require(mode(out["pin"])==2,out["pin"]+" 未配为推挽输出")
            if latched[bank]&(1<<num):actual |= 1<<i
        require(expected_mask==actual==mask,f"引脚实际输出 {actual}，预期掩码 {expected_mask}")
        if not readings or readings[-1][1]!=st:
            events.append(dict(ms=idx*10,state=st,label="ADC 超时，所有输出熄灭" if interrupt_adc else spec["states"][st]["label"],mask=mask))
        readings.append([idx*10,st,raw,mask])
        idx+=1
        if idx==len(trace):cpu.emu_stop()

    def write(uc,access,addr,size,value,ctx):
        nonlocal adc_started
        if addr in (GPIO["A"]+16,GPIO["B"]+16):
            bank=addr-16
            latched[bank]=(latched[bank]|(value&65535))&~(value>>16)
        elif addr==ADC+8 and value&(1<<22):
            adc_started=True
        elif addr==BOX and value==0x314c4245:
            try:frame()
            except Exception as err:
                faults.append(err);cpu.emu_stop()
    cpu.hook_add(UC_HOOK_MEM_READ,read,begin=0x40000000,end=0x4002ffff)
    cpu.hook_add(UC_HOOK_MEM_READ,read,begin=SYSTICK,end=SYSTICK+3)
    cpu.hook_add(UC_HOOK_MEM_WRITE,write,begin=BOX,end=0x4002ffff)
    cpu.emu_start(entry,BASE+len(image),timeout=18_000_000,count=10_000_000)
    if faults:raise faults[0]
    if idx!=len(trace):raise ValueError(f"ARM 未完成，预期 {len(trace)} 帧，实得 {idx} 帧。检查时钟或阻塞。")
    return readings,events


def run(path):
    spec=validate(json.loads((path/"circuit.json").read_text(encoding="utf8")))
    image=(path/"build/app.bin").read_bytes()
    readings,events=simulate(image,spec)
    checks=["复位向量与时基","引脚模式与实际输出","逐帧心跳与回环"]
    if spec["input"]["kind"]=="button":checks.append("短按抖动与稳定窗口")
    if spec["input"]["kind"] in ("light","pot"):
        simulate(image,spec,True)
        checks.extend(["临界值及相邻采样","ADC 超时熄灯"])
    return dict(kind="arm",sha256=digest(image),cases=checks,events=events,frames=readings,
                clock_ms=readings[-1][0],columns=["ms","state","input","LED_mask"])


def sweep(spec):
    """Nodal DC solution vs. an independently loaded Thevenin equivalent."""
    d=validate(spec)
    a,b,r=d["top"],d["bottom"],d["load"]
    supply=d["mv"]/1000
    Rth=a*b/(a+b)
    frames=[]
    residual=0.0
    for i in range(101):
        u=i/100*supply
        y=(u/a)/(1/a+1/b+(1/r if r else 0))
        unloaded=u*b/(a+b)
        theory=unloaded*r/(r+Rth) if r else unloaded
        error=abs((u-y)/a-y/b-(y/r if r else 0))
        residual=max(residual,error)
        if abs(y-theory)>1e-10 or error>1e-12:
            raise ValueError("节点电压与戴维南等效或电流守恒不一致")
        frames.append([u,y,unloaded])
    return dict(kind="dc",frames=frames,columns=["input_V","output_V","unloaded_V"],
        cases=["节点电流守恒","戴维南等效","零输入与满量程"],vout=frames[-1][1],no_load=frames[-1][2],
        source_ohms=Rth,residual_A=residual,events=[])


def analog(spec):
    """Independent RK4 transient check against the analytic step and -3 dB point."""
    validate(spec)
    tau = spec["r"]*spec["nf"]*1e-9
    dt = tau/100
    y=0.
    error=0.
    rows=[]
    for i in range(501):
        t=i*dt
        theory=1-math.exp(-t/tau)
        error=max(error,abs(theory-y))
        rows.append([t*1000,100*y,100*theory])
        k1=(1-y)/tau
        k2=(1-y-k1*dt/2)/tau
        k3=(1-y-k2*dt/2)/tau
        k4=(1-y-k3*dt)/tau
        y+=dt*(k1+2*k2+2*k3+k4)/6
    fc=1/(2*math.pi*tau)
    if error>1e-8 or not .632<rows[100][1]/100<.633:
        raise ValueError("RC 时域方程与解析结果偏离")
    gain=abs(1/(1+2j*math.pi*fc*tau))
    if abs(gain-2**-.5)>1e-8:raise ValueError("截止频率不符")
    return dict(kind="transient",cases=["初始条件及 5τ 响应","时间常数 63.2%","截止点 −3.01 dB"],
                fc=fc, tau=tau, max_error=error, frames=rows,columns=["ms","voltage_pct","analytic_pct"],
                events=[dict(ms=rows[i][0],label=f"幅度 {rows[i][1]:.2f}%") for i in (0,100,300,500)])


if __name__=="__main__":
    print(json.dumps(run(Path(sys.argv[1]))))
