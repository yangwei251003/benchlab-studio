"""Stateful byte transport used only by the replay worker. No physical device adapters."""
from __future__ import annotations

import base64
from collections import Counter, deque
import hashlib
import re
import struct

from .forge_firmware import PORTS

OPS = ("",*PORTS)
STORAGE = re.compile(rb"[A-Z0-9_-]{1,8}(?:\.[A-Z0-9_-]{1,3})?")


class Bus:
    def __init__(self, respond, features, duration=0):
        self.respond, self.features = respond, features
        self.count = 0
        self.calls = Counter()
        self.started = set()
        self.before_start = {}
        self.activity = Counter()
        self.endpoints = Counter()
        self.reads = Counter()
        self.writes = Counter()
        self.errors = Counter()
        self.trace = []
        self.tail = deque(maxlen=12)
        self.duration = duration
        self.bins = [[0,0,0,0] for _ in range(96)]
        self.first, self.last = {}, {}
        self.pending = set()
        self.faults, self.recent = [], deque(maxlen=64)
        self.fault_first, self.recoveries = {}, {}
        self.short = Counter()
        self.omit = 0
        self.log = hashlib.sha256()
        self.files = {}
        self.mounted = False
        self.tx = self.rx = 0

    def storage(self,op,a,data,n,key,value):
        if op=="sdMount":
            self.mounted = value in (None,0)
            return 0 if self.mounted else -1
        if not STORAGE.fullmatch(key):
            raise ValueError("非法 8.3 文件名。")
        if not self.mounted:
            return -1
        if op=="sdAppend":
            count=len(data) if value is None else value
            if type(count)!=int or not -1<=count<=len(data):
                raise ValueError("sdAppend 短写长度无效")
            if count>=0:
                if key not in self.files and len(self.files)>=64:
                    raise ValueError("单场景最多 64 个文件。")
                self.files.setdefault(key,bytearray()).extend(data[:count])
                if sum(map(len,self.files.values()))>1<<20:
                    raise ValueError("单场景写入量超过 1 MiB。")
            return count
        if value is not None:
            return value
        existing=self.files.get(key)
        if existing is None:
            return -1
        if op=="sdRead":
            return bytes(existing[a:a+n])
        return len(existing)

    def exchange(self, code, a, b, data, n, now, path):
        self.count+=1
        op=OPS[code]
        facility=PORTS[op]
        if facility=="serial":
            if a>1:
                raise ValueError("串口编号无效")
            facility=("usb","uart")[a]
        if facility not in self.features:
            raise ValueError(f"{op} 使用了未接入的 {facility}。")
        if op=="sdMount" and a==4294967295:
            a=-1
        answer=self.respond(op.encode(),a,b,data,n,now,path)
        if op.startswith("sd"):
            answer=self.storage(op,a,data,n,path,answer)
        if answer is None:
            if op=="serialRead": answer=b""
            elif op=="serialWrite": answer=len(data)
            elif op=="read": answer=1
            elif n: answer=-1
            else: answer=0
        if type(answer)==bytes:
            if len(answer)>n or op not in ("i2c","transfer","sdRead","serialRead"):
                raise ValueError(f"{op} 应答长度 {len(answer)} 无效，读缓冲为 {n}")
            rx,rc=answer,len(answer)
            if op in ("i2c","transfer") and rc!=n:
                rc,rx=-1,b""
        elif type(answer)==int and -1<=answer<1<<31:
            rc,rx=answer,b""
            if n and rc>0:
                raise ValueError(op+" 读数据请返回原始字节串，不要返回长度。")
            if op=="serialWrite" and rc>len(data):
                raise ValueError("串口返回值大于发送长度")
            if op=="read" and rc>1:
                raise ValueError("数字输入只接受 0 或 1。")
        else:
            raise ValueError(op+" 要求应答 nil、整数或字节串。")
        if op in ("serialBegin","wireBegin","spiBegin","sdMount"):
            if rc==0:
                self.started.add(facility)
        elif facility in ("usb","uart","spi","i2c","sd"):
            if facility not in self.started:
                self.before_start.setdefault(facility,dict(ms=now,op=op))
            if rc>=0 and (rx or data or op=="sdSize"):
                self.activity[facility]+=1
        self.calls[op]+=1
        if op=="i2c":
            tag=f"i2c:{a:#04x}"
        elif op=="transfer":
            tag=f"spi:{a&255}"
        elif op in ("read","write","adc","pwm"):
            tag=f"{facility}:{a}"
        else:
            tag=facility
        self.endpoints[tag]+=1
        if rc<0:
            self.errors[op]+=1
        else:
            if rx or op in ("read","adc","sdSize"):
                self.reads[tag]+=1
            if (data and (rc or op not in ("serialWrite","sdAppend"))) or op in ("write","pwm"):
                self.writes[tag]+=1
        self.tx+=len(data)
        self.rx+=len(rx)
        self.log.update(struct.pack("<8I",now,code,a&0xffffffff,b,len(data),n,rc&0xffffffff,len(rx)))
        self.log.update(path+b"\0"+data+rx)
        if self.tx+self.rx>8<<20:
            raise ValueError("场景总线流量超过 8 MiB。")
        short = op in ("serialWrite","sdAppend") and 0<=rc<len(data)
        if short:
            self.short[op]+=1
        if op=="serialRead" and rc==0:
            self.omit+=1
        else:
            summary=self.bins[min(95,now*96//max(self.duration,1))]
            summary[0]+=len(rx)
            summary[1]+=len(data)
            summary[2]+=int(rc<0 or short)
            summary[3]+=1
            event=dict(seq=self.count,ms=now,op=op,a=a,b=b,tx=data[:96].hex(),rx=rx[:64].hex(),limit=n,
                       size=len(data),status=rc,file=path.decode("ascii"),short=short)
            where=(op,tag)
            if len(self.trace)<30:
                self.trace.append(event)
            else:
                self.tail.append(event)
            if len(self.first)<32 or where in self.first:
                self.first.setdefault(where,event)
                self.last[where]=event
            # Keep failure samples and recovery context even when the middle
            # of a long run is omitted. Bound diagnostic storage per fixture.
            if rc<0 or short:
                reason=(op,"short" if short else "error")
                self.fault_first.setdefault(reason,event)
                if len(self.faults)<192:
                    self.faults.append(event)
                else:
                    self.recent.append(event)
                if len(self.pending)<64:
                    self.pending.add(where)
            elif where in self.pending:
                event["recovered"]=True
                self.pending.discard(where)
                self.recoveries.setdefault(op,event)
        return rc,rx

    def report(self):
        files={}
        for key,data in self.files.items():
            files[key.decode()]={"bytes":len(data), "sha256":hashlib.sha256(data).hexdigest(),
                                 "prefix":base64.b64encode(data[:1024]).decode()}
        rows=(*self.trace,*self.tail,*self.first.values(),*self.last.values(),
              *self.faults,*self.recent,*self.fault_first.values(),*self.recoveries.values())
        series={event["seq"]:event for event in rows}
        return dict(calls=dict(self.calls), endpoints=dict(self.endpoints),reads=dict(self.reads),
                    transferred=dict(self.activity),before_start=self.before_start,
                    writes=dict(self.writes),errors=dict(self.errors),transactions=self.count,
                    trace_sha256=self.log.hexdigest(),tx=self.tx,rx=self.rx,files=files,
                    trace=[series[k] for k in sorted(series)],short=dict(self.short),empty_reads=self.omit,
                    activity=self.bins if self.duration else [])
