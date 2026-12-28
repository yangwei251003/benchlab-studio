"""Replay production ARM or AVR instructions with one peripheral call gate (worker use only)."""
from __future__ import annotations

from collections import Counter
import struct
import re
import time

from .forge_bus import Bus, OPS
from .forge_model import program


class Machine:
    def __init__(self, image, model):
        import unicorn as u
        from unicorn import arm_const as arm
        self.reg=arm
        self.cpu=cpu=u.Uc(u.UC_ARCH_ARM,u.UC_MODE_MCLASS | u.UC_MODE_THUMB)
        self.image=image
        self.model=model
        self.clock=0
        cpu.ctl_set_cpu_model(getattr(arm,"UC_CPU_ARM_CORTEX_"+image.family.upper()))
        if image.family in ("m4","m7","m33"):
            cpu.reg_write(arm.UC_ARM_REG_FPEXC,0x40000000)
        mapped=set()
        def region(addr,n,prot):
            # Map fresh regions, not the entire address span between segments.
            for p in range(addr & ~4095, addr+n, 4096):
                if p not in mapped:
                    mapped.add(p)
                    cpu.mem_map(p,4096,prot)
        for p,data in image.code:
            region(p,len(data),u.UC_PROT_EXEC|u.UC_PROT_READ)
            cpu.mem_write(p,data)
        region(image.bottom,image.top-image.bottom,u.UC_PROT_WRITE|u.UC_PROT_READ)
        for p,data in image.init:
            cpu.mem_write(p,data)
        self.end=0x0ffff000
        if self.end in mapped:
            raise ValueError("回放哨兵地址冲突")
        cpu.mem_map(self.end,4096,u.UC_PROT_READ|u.UC_PROT_EXEC)
        cpu.reg_write(arm.UC_ARM_REG_SP,image.top)
        self.fail=None
        self.hook=cpu.hook_add(u.UC_HOOK_CODE,self._callback,begin=image.port-1,end=image.port-1)

    def close(self):
        self.cpu.hook_del(self.hook)

    def _callback(self,cpu,addr,size,_):
        try:
            r=self.reg
            rq=cpu.reg_read(r.UC_ARM_REG_R0)
            op,a,b,tx,sz,rx,n,name=struct.unpack("<8I",cpu.mem_read(rq,32))
            if not 1<=op<len(OPS) or max(sz,n)>2048:
                raise ValueError("端口传输大小或编号不合法")
            data=bytes(cpu.mem_read(tx,sz)) if sz else b""
            path=b""
            if name:
                for i in range(13):
                    ch=bytes(cpu.mem_read(name+i,1))
                    if ch==b"\x00":
                        break
                    path+=ch
            rc,answer=self.model.exchange(op,a,b,data,n,self.clock,path)
            if answer:
                if not self.image.bottom<=rx<=self.image.top-len(answer):
                    raise ValueError("读缓冲区越界")
                cpu.mem_write(rx,answer)
            cpu.reg_write(r.UC_ARM_REG_R0,rc&0xffffffff)
            cpu.reg_write(r.UC_ARM_REG_PC,cpu.reg_read(r.UC_ARM_REG_LR))
        except Exception as exc:
            self.fail=exc
            cpu.emu_stop()

    def invoke(self, target, elapsed, since):
        self.clock=elapsed
        cpu,r=self.cpu,self.reg
        cpu.reg_write(r.UC_ARM_REG_LR,self.end|1)
        cpu.reg_write(r.UC_ARM_REG_R0,(elapsed+since)&0xffffffff)
        cpu.emu_start(target,self.end,count=1200000)
        if self.fail is not None:
            raise self.fail
        if cpu.reg_read(r.UC_ARM_REG_PC)!=self.end or cpu.reg_read(r.UC_ARM_REG_SP)!=self.image.top:
            raise ValueError("应用未正常返回。请检查超长循环、栈与首次初始化。")


def explanation(exc,script=""):
    message=str(exc).split("stack traceback")[0]
    # With encoding=None, Lupa maps Lua bytes to Latin-1 and splits
    # traceback lines at 0x85 (NEL). Restore only continuation positions
    # inside a complete UTF-8 sequence. Preserve genuine line breaks.
    if type(exc).__module__.startswith("lupa.") and all(ord(ch)<256 for ch in message):
        raw=message.encode("latin-1")
        raw=re.sub(rb"[\xc2-\xdf][\x80-\xbf\n]|[\xe0-\xef][\x80-\xbf\n]{2}|[\xf0-\xf4][\x80-\xbf\n]{3}",
                   lambda m:m[0].replace(b"\n",b"\x85"),raw)
        message=raw.decode("utf-8","backslashreplace")
    if "fixture instruction limit" in message:
        message+=" · 单个场景的模型指令已耗尽，请分段检查，避免每拍重复扫描完整记录，保留原有断言"
    message=message.strip() or type(exc).__name__
    loc=re.search(r'fixture"\]:(\d+):',message)
    if loc and script:
        at=int(loc[1])-1
        lines=script.splitlines()
        if 0<=at<len(lines):
            message+=" · "+lines[at].strip()[:195]
    return message[:680]


def run_cases(image, spec, script):
    from lupa.lua54 import LuaError, lua_type
    machine = Machine
    if image.family == "avr":
        from .forge_avr import AvrMachine
        machine = AvrMachine
    lua, cases, count = program(script,spec["period"])
    selected=spec.get("focus")
    if selected is not None and (type(selected)!=int or not 1<=selected<=len(cases)
                                 or cases[selected-1][1]//cases[selected-1][2]>16000):
        raise ValueError("只读诊断请选一个现有场景，至多 16000 拍。")
    started=time.monotonic()
    calls=0
    results=[]
    for i,(name,duration,step,make,start) in enumerate(cases):
        if selected is not None and i+1!=selected:
            continue
        # Each factory gets its own Lua state. Shared mutable globals would
        # otherwise make an individual fault impossible to reproduce.
        if i:
            lua,fresh,count=program(script,spec["period"])
            if [r[:3]+r[4:] for r in fresh]!=[r[:3]+r[4:] for r in cases]:
                raise ValueError("场景注册顺序或名称不稳定，请使用有序循环。")
            make=fresh[i][3]
        bus=cpu=None
        ticks=t=0
        result=dict(name=name,duration=duration,step=step,start=start,passed=False,
                    detects_silence=False,error="")
        before=count()
        try:
            callback,finish=make()
            if lua_type(callback)!="function" or lua_type(finish)!="function":
                raise ValueError("工厂函数须返回 bus, finish 两个 Lua 函数")
            bus=Bus(callback,spec["features"],duration)
            cpu=machine(image,bus)
            cpu.invoke(image.begin,0,start)
            for t in range(step,duration+1,step):
                cpu.invoke(image.tick,t,start)
                ticks+=1
                if calls+bus.count>800000 or (ticks%100==0 and time.monotonic()-started>200):
                    raise ValueError("台架超出事务或执行时间上限")
            at_end=count()
            finish(lua.table_from({k:bytes(v) for k,v in bus.files.items()}))
            if count()==at_end:
                raise ValueError("场景结束时未用 check 对固件输出做可验收的检查")
            if bus.count==0:
                raise ValueError("该场景没有任何可观察的端口事务")
            # Suppress the entire firmware. A closing assertion should notice
            # missing results. Rebuild the fixture so no state is shared.
            neg,mutants,_=program(script,spec["period"])
            _,verify=mutants[i][3]()
            try:
                verify(neg.table())
            except LuaError as exc:
                if "CHECK: " in str(exc):
                    result["detects_silence"]=True
            result["passed"]=True
        except Exception as exc:
            result.update(error=f"{t} ms · {explanation(exc,script)}")
        finally:
            if cpu is not None:
                cpu.close()
        if bus:
            result.update(bus.report())
            calls+=bus.count
        result.update(ticks=ticks,checks=count()-before)
        results.append(result)
        if calls>800000 or time.monotonic()-started>200:
            raise ValueError("整组测试超出台架预算，请降低空转频率并删除重复遍历。")
    failed=[f'{c["name"]}　{c["error"]}' for c in results if not c["passed"]]
    sensitive=sum(c["detects_silence"] for c in results)
    if selected is None and sensitive<max(1,(len(results)+1)//2):
        failed.append("屏蔽全部固件后仍有过多场景未通过明确 check 发现异常。请在至少半数 finish 中核对实际输出。")
    def aggregate(k):
        total=Counter()
        for c in results:
            total.update(c.get(k,{}))
        return dict(total)
    return dict(passed=not failed,failed=failed,scenarios=len(results),ticks=sum(c["ticks"] for c in results),
                checks=sum(c["checks"] for c in results),sensitive=sensitive,transactions=calls,cases=results,
                reads=aggregate("reads"),writes=aggregate("writes"),calls=aggregate("calls"),
                endpoints=aggregate("endpoints"),errors=aggregate("errors"))
