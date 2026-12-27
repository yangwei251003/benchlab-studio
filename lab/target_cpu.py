"""Execute the production tick from the target's final ELF. Model external levels and ACKs.
This is a CPU/driver boundary test, not a model of boot, USB, I2C waveforms or wall time.
"""
from __future__ import annotations

from base64 import b64encode
import json
import struct
import subprocess
import time

from .assistant import FLAGS
from .config import BASE
from .targets import profile
from .target_tools import discover, AVR8JS_VERSION


def _native(image, meta, levels, offline, riscv=False, codes=None, clock=None):
    from unicorn import Uc, UcError, UC_PROT_EXEC, UC_PROT_READ, UC_PROT_WRITE
    rw=UC_PROT_READ|UC_PROT_WRITE
    rx=UC_PROT_READ|UC_PROT_EXEC
    if riscv:
        from unicorn import UC_ARCH_RISCV, UC_MODE_RISCV32
        from unicorn.riscv_const import UC_RISCV_REG_SP as SP, UC_RISCV_REG_PC as PC, UC_RISCV_REG_RA as RA, UC_RISCV_REG_GP
        from unicorn.riscv_const import UC_RISCV_REG_A0 as ARG
        cpu=Uc(UC_ARCH_RISCV,UC_MODE_RISCV32)
        cpu.mem_map(meta.ram_base,meta.ram_end-meta.ram_base,rw)
        for addr,body in meta.fragments:
            if not meta.ram_base<=addr<meta.ram_end:
                base=addr&~4095
                size=((addr-base+len(body)+4095)//4096)*4096
                cpu.mem_map(base,size,rx if 0x40000000<=addr<0x50000000 else UC_PROT_READ)
            cpu.mem_write(addr,body)
        cpu.reg_write(UC_RISCV_REG_GP,meta.gp)
        end=meta.flash_base+0x3ffffc
        cpu.mem_map(end&~4095,4096,rx)
        link=end
    else:
        from unicorn import UC_ARCH_ARM, UC_MODE_THUMB, UC_MODE_MCLASS
        from unicorn.arm_const import UC_ARM_REG_SP as SP, UC_ARM_REG_LR as RA, UC_ARM_REG_PC as PC, UC_CPU_ARM_CORTEX_M0
        from unicorn.arm_const import UC_ARM_REG_R0 as ARG
        cpu=Uc(UC_ARCH_ARM,UC_MODE_THUMB|UC_MODE_MCLASS)
        cpu.ctl_set_cpu_model(UC_CPU_ARM_CORTEX_M0)
        size=(len(image)+8191)//4096*4096
        cpu.mem_map(meta.flash_base,size,rx)
        cpu.mem_write(meta.flash_base,image)
        cpu.mem_map(meta.ram_base,meta.ram_end-meta.ram_base,rw)
        for addr,body in meta.fragments:cpu.mem_write(addr,body)
        # Pico SDK puts some helpers in .time_critical.* copied into RAM.
        for addr,n in meta.ram_code:
            base=addr&~4095
            cpu.mem_protect(base,((addr-base+n+4095)//4096)*4096,rw|UC_PROT_EXEC)
        end=meta.flash_base+size-4
        link=end|1
    # Sentinel return address lies beyond the linked image.
    top=meta.ram_end
    cpu.reg_write(SP,top)
    ack = 0
    start = time.monotonic()
    for i, sample in enumerate(levels):
        cpu.mem_write(meta.bus,struct.pack("<HB",sample,ack))
        if codes is not None:cpu.mem_write(meta.bus+116,struct.pack("<H",codes[i]))
        cpu.reg_write(ARG,clock[i] if clock is not None else i*10)
        cpu.reg_write(RA,link)
        try:
            cpu.emu_start(meta.entry,end,count=200000)
        except UcError as err:
            raise ValueError(f"第 {i+1} 帧 CPU 异常 · {err}。检查非法访问或未建模的设备调用。") from err
        if cpu.reg_read(PC)!=end or cpu.reg_read(SP)!=top:
            raise ValueError(f"第 {i+1} 帧周期函数未正常返回。检查循环、栈及指令预算。")
        if time.monotonic()-start>25:
            raise ValueError("单场景 CPU 回放超时，请检查计算量。")
        data = bytes(cpu.mem_read(meta.bus,120))
        if data[82]:
            ack = int(not offline[i])
        yield data


def _avr(image, meta, b, levels, offline, codes=None, clock=None):
    deps = discover(b)
    node, package = deps["Node.js"], deps["AVR8js "+AVR8JS_VERSION]
    if not (node and package):
        raise ValueError("AVR 回放需要 Node.js 和 AVR8js "+AVR8JS_VERSION+"。请在主控与工具页补齐。")
    def encode(blob):
        return b64encode(blob).decode("ascii")
    request = dict(entry=meta.entry, bus=meta.bus, end=meta.ram_end, length=len(image), mega=b.key=="mega",
                   flash=encode(image), initial=[[a,encode(v)] for a,v in meta.fragments],
                   levels=levels, offline=offline, codes=codes, clock=clock)
    try:
        result = subprocess.run([node, str(BASE/"tools/avr_tick.cjs"), package], input=json.dumps(request).encode(),
                                capture_output=True, timeout=25, cwd=BASE, creationflags=FLAGS)
    except subprocess.TimeoutExpired as exc:
        raise ValueError("单场景 AVR 回放超时，请检查死循环或计算量。") from exc
    if result.returncode or len(result.stdout)!=len(levels)*120:
        detail = result.stderr.decode("utf8","replace")[:270]
        raise ValueError("AVR 镜像未正常返回。检查依赖、栈或指令预算。"+detail)
    for i in range(0,len(result.stdout),120):
        yield result.stdout[i:i+120]


def _display(screen, data, n):
    end = 83+data[82]
    if end>116:
        raise ValueError("屏幕传输超长。")
    i = 83
    while i<end:
        length = data[i]
        if length<3 or i+1+length>end or data[i+1]!=0x78:
            raise ValueError("屏幕地址或数据长度错误。")
        screen.data = list(data[i+1:i+2 if screen.offline else i+1+length])
        screen.end()
        if screen.fail:
            raise ValueError(screen.fail)
        if screen.offline:
            break
        i += 1+length
    screen.latch(n)


def simulate(image, d, case, meta):
    from .io_fixture import bits, labels, expect, Screen, FONTS, disconnections
    b = profile(d)
    if meta.target!=b.key:
        raise ValueError("可执行文件与回放目标不一致。")
    timeline, steps, levels = [], [], []
    codes=[] if d.get("pot") else None
    active_low = sum(1 << i for i,x in enumerate(d["inputs"]) if x["active"]=="low")
    for i,row in enumerate(case["steps"],1):
        ms,names,want = row[:3]
        if codes is not None:codes.extend([row[3]]*(ms//10))
        raw = bits(d["inputs"],names)
        steps.append([len(timeline)*10,*row])
        for t in range(ms//10):
            timeline.append((raw,i,want,t+1==ms//10))
            levels.append(raw^active_low)
    offline = disconnections(case,len(timeline))
    screen = Screen(offline[0])
    clock=None
    if case.get("skips"):
        from .io_fixture import times
        clock=times(case,len(timeline))
    stream = (_avr(image,meta,b,levels,offline,codes,clock) if b.backend=="avr"
              else _native(image,meta,levels,offline,b.backend=="pio",codes,clock))
    frames, runs = [], [0]*len(d["inputs"])
    stable = assertions = 0
    for n,data in enumerate(stream):
        raw, step, want, end = timeline[n]
        try:
            seq,snapshot,filtered,state,led,servo,value = struct.unpack_from("<IHHBBHH",data,4)
            if codes is not None and struct.unpack_from("<HH",data,116)!=(codes[n],codes[n]):
                raise ValueError("模拟采样码读回错误。")
            if seq!=n+1 or snapshot!=raw:
                raise ValueError("控制周期、输入极性或原始采样不符。")
            if (data[3] or led>=(1<<len(d["leds"])) or
                    (servo and (not d["servo"] or not 1000<=servo<=2000))):
                raise ValueError("应用输出超出允许的脉宽或 LED 范围。")
            for j,p in enumerate(d["inputs"]):
                runs[j] = runs[j]+10 if (raw^stable)&(1<<j) else 0
                if runs[j]>=p["ms"]:
                    stable ^= 1<<j
                    runs[j] = 0
            if filtered!=stable:
                raise ValueError("输入滤波与所选窗口不符。")
            content = []
            if d["oled"]:
                screen.offline = offline[n]
                _display(screen,data,n)
                content = [data[r:r+16].decode("ascii").rstrip(" ") for r in range(18,82,16)]
                if set("".join(content))-set(FONTS):
                    raise ValueError("显示内容超出支持的字符集。")
                screen.verify_scan(content,True)
            elif data[82]:
                raise ValueError("未配置显示器却请求传输。")
            online = screen.ack
            frame = [10*n,raw,stable,state,value,servo,led,online,content]
            if "always" in want:
                expect(d,frame,want["always"])
                assertions += len(want["always"])
            if end:
                expect(d,frame,want)
                assertions += len(set(want)-{"always"})
            frames.append(frame)
        except (ValueError, IndexError) as err:
            raise ValueError(f"第 {step} 步，{n*10} ms，注入 {labels(d['inputs'],raw) or '无'} · {err}") from err
    if len(frames)!=len(timeline):
        raise ValueError("回放帧缺失。")
    if d["oled"]:
        if not (screen.packets or screen.nacks):
            raise ValueError("没有观察到显示数据。")
        if len(frames)>=73 and not any(offline) and (not screen.on or screen.payload<1024):
            raise ValueError("未完成整屏刷新。")
    result=dict(name=case["name"],steps=steps,frames=frames,checks=assertions,display=screen.report(),offline=case.get("offline",False))
    for key in ("outages","skips"):
        if key in case:result[key]=case[key]
    if clock is not None:result["clock_ms"]=clock
    if codes is not None:result["samples"]=[[i*10,v] for i,v in enumerate(codes)]
    return result
