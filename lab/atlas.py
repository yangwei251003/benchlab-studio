"""An offline, cross-project PDF with traceable endpoints and two assembly variants."""
from __future__ import annotations

from pathlib import Path
import math
import textwrap

from PySide6.QtCore import QRectF
from PySide6.QtWidgets import QApplication

from . import systems,coupling
from .assembly import TYPES,cost
from .book import Pages,make_book
from .canvas import INK,TEAL,WHITE,MUTE,AMBER,ICE,BORDER,LEFT,RIGHT,rect,text,line,disc
from .hardware import stamp
from .review import overview

PER_PAGE=4
NAVY="#133c3c"
MINT="#b7ffde"


class Atlas(Pages):
    """Keep each chapter's module/net/step targets separate from identical names."""
    title_width=534

    def __init__(self,path,title):
        super().__init__(path,title)
        self.chapter=None
        self.counter=0

    def link(self,area,key):
        super().link(area,(self.chapter,key))

    def mark(self,key,y=0):
        super().mark((self.chapter,key),y)

    def go(self,x,y,w,h,caption,key,dark=False):
        area=rect(self.p,x,y,w,h,NAVY if dark else "#def3ec",10)
        text(self.p,caption,x+5,y+1,w-10,h-2,19,MINT if dark else TEAL,True)
        super().link(area,key)

    def page(self,*args,**kwargs):
        p=super().page(*args,**kwargs)
        if self.chapter:
            k,v=self.chapter
            other="pcb" if v=="bb" else "bb"
            if self.n==self.first:
                super().mark(self.chapter)
                self.toc[-1][1]=f"{k}   /   {TYPES[v]}   /   {self.project}"
            else:
                self.toc[-1][0]=2
            self.go(632,42,143,46,"返回总览",("index",self.counter//PER_PAGE))
            self.go(787,42,154,46,"看 "+TYPES[other]+"版",(k,other),True)
        return p

    def contents(self,record,state,models):
        self.chapter=None
        rows=state["rows"]
        count=math.ceil(len(rows)/PER_PAGE)
        for page in range(count):
            p=self.page(record["name"],f"系统图册    /    工程总览     {page+1} / {count}",
                        "价格为预估补购额。多模块共用品可能重复计入，现场验收另行记录。")
            super().mark(("index",page))
            if page:
                self.go(630,42,145,45,"上一组",("index",page-1))
            if page+1<count:
                self.go(787,42,154,45,"下一组",("index",page+1))
            rect(p,48,139,1388,149,NAVY,17)
            text(p,"子项目软件通过",80,149,332,47,21,"#b5d3cc",True,LEFT)
            text(p,f"{state['passed']} / {len(rows)}",80,191,284,72,44,MINT,True,LEFT,True)
            line(p,[(391,169),(391,255)],"#507270")
            text(p,"所选版型预计补购    ·    已核价 %d / %d"%(state["known"],len(rows)),
                 432,149,600,47,21,"#b5d3cc",True,LEFT)
            text(p,cost(state["total"]) if state["known"] else "待核价",432,195,592,69,39,WHITE,True,LEFT)
            self.go(1081,179,308,65,"接口与联动记录   →","guide")
            text(p,"工程与职责",68,298,735,55,22,MUTE,True,LEFT)
            text(p,"点击看图    ·    深色为本系统选定的版型",819,298,599,55,20,TEAL,True,RIGHT)
            for i,r in enumerate(rows[PER_PAGE*page:PER_PAGE*(page+1)]):
                key=r["id"]
                y=362+i*147
                rect(p,48,y,1388,132,ICE,13)
                text(p,key,69,y+9,96,56,26,TEAL,True,LEFT,True)
                text(p,r["name"],178,y+9,514,56,26,INK,True,LEFT)
                text(p,"软件通过" if r["ok"] else "待核对",680,y+11,123,52,19,TEAL if r["ok"] else AMBER,True)
                role=" ".join((r["role"] or "职责待分配").split())
                text(p,role if len(role)<=37 else role[:36]+"…",69,y+64,718,51,19,MUTE,False,LEFT)
                if key not in models:
                    text(p,"待补齐可校验的接线图",830,y+21,581,90,23,AMBER,True)
                    continue
                budget=models[key].budget
                for j,(v,kind) in enumerate(TYPES.items()):
                    x=820+j*302
                    chosen=v==r["variant"]
                    a=rect(p,x,y+14,282,104,NAVY if chosen else WHITE,12,None if chosen else BORDER,2)
                    text(p,kind+"   /   "+str(len(models[key].active(v)))+" 步   →",x+14,y+18,254,43,19,
                         MINT if chosen else TEAL,True,LEFT)
                    text(p,cost(budget.total(v)) if budget.prices else "待核价",x+14,y+56,254,50,23,
                         WHITE if chosen else INK,True,LEFT)
                    super().link(a,(key,v))

    def guide(self,record,rows,trace,note):
        p=self.page("接口与联动记录","系统图册    /    软件预演",
                    "图纸用于方案核对。接线前按实物重新核实引脚、电压、方向和供电。")
        super().mark("guide")
        self.go(635,42,140,46,"返回总览",("index",0))
        self.go(787,42,154,46,"分工与说明","notes",True)
        text(p,"已保存的联动仿真" if trace else "联调准备",51,130,1380,50,27,INK,True,LEFT)
        if trace:
            text(p,note,51,184,1381,53,25,TEAL,True,LEFT)
            self.wave(p,trace)
            text(p,trace["detail"],55,674,1373,95,20,MUTE,False,LEFT,False,True)
        else:
            rect(p,48,201,1387,536,ICE,18)
            details=[("01","确认模块分工","分别记录电源、输入、输出、参考地与接口方向，检查共享资源。"),
                     ("02","逐项复测","在来源可信的工作区打开各项目。记录是计算、仿真还是现场测试。"),
                     ("03","需要观察低通响应时",note or "可选已验证的控制器或分压输出和一阶低通板。保存有效联动后重新导出。")]
            for i,(tag,title,body) in enumerate(details):
                y=231+163*i
                text(p,tag,82,y,102,90,39,TEAL,True,LEFT,True)
                text(p,title,199,y,1156,55,26,INK,True,LEFT)
                text(p,body,199,y+53,1156,79,22,MUTE,False,LEFT,False,True)
            text(p,"本次没有附可复现的跨项目波形。",57,739,1371,46,18,AMBER,True,LEFT)
        rect(p,48,799,1387,135,"#fff6e9",14)
        text(p,"联合运行仍待实物验证",78,811,1317,50,23,AMBER,True,LEFT)
        text(p,"子项目各自通过后，还要检查接口电平、时序、共地、电源容量和机械干涉。仿真连线不构成实物接线指令。",
             78,863,1317,53,20,INK,False,LEFT)
        groups=[["项目接口与联调条件",record["integration"]]]
        for row in rows:
            groups.append([row["id"]+"    "+row["name"],row["role"] or "职责待分配",
                           ("" if row["ok"] else "请复核    ")+row["detail"][:220]])
        notes=[]
        for group in groups:
            block=[]
            for i,phrase in enumerate(group):
                for segment in phrase.splitlines():
                    for part in textwrap.wrap(segment,61) or [""]:
                        block.append((part,i==0))
            remaining=22-len(notes)%22
            if remaining<22 and len(block)>remaining:notes.extend([("",False)]*remaining)
            notes.extend(block)
            if len(notes)%22:notes.append(("",False))
        for start in range(0,len(notes),22):
            p=self.page("项目分工与说明",f"系统图册    /    记录     {start//22+1}",
                        "状态是导出时的快照。请在本机按当前版本复测。")
            super().mark("notes")
            self.go(635,42,140,46,"返回总览",("index",0))
            self.go(787,42,154,46,"联动记录","guide",True)
            for j,(s,bold) in enumerate(notes[start:start+22]):
                text(p,s,57,131+j*37,1362,36,22 if bold else 20,TEAL if bold else INK,bold,LEFT)

    @staticmethod
    def wave(p,trace):
        rect(p,48,253,1387,415,NAVY,16)
        series=trace["rows"]
        time=series[-1][0]
        top=max(max(row[1:]) for row in series) or 3.3
        tx=lambda v:139+1230*v/time
        ty=lambda v:600-260*v/top
        amber="#ffc077"
        text(p,"输入  /  V",139,266,186,52,21,amber,True,LEFT)
        text(p,"低通输出  /  V",364,266,246,52,21,MINT,True,LEFT)
        text(p,"时间  /  ms",1038,266,334,52,21,WHITE,True,RIGHT)
        for i in range(6):
            t=i*time/5
            line(p,[(tx(t),332),(tx(t),605)],"#2d5656")
            text(p,f"{t:.5g}",tx(t)-57,608,114,52,21,WHITE,False,mono=True)
        for i in range(5):
            v=i*top/4
            line(p,[(137,ty(v)),(1370,ty(v))],"#2d5656")
            text(p,f"{v:.4g}",50,ty(v)-22,78,44,18,WHITE,False,RIGHT,True)
        previous=None
        points=[]
        for t,u,_ in series:
            if previous is not None and previous!=u:points.append((tx(t),ty(previous)))
            points.append((tx(t),ty(u)))
            previous=u
        line(p,points,amber,3,True)
        line(p,[(tx(t),ty(v)) for t,_,v in series],MINT,3.5)
        for j,c in ((1,amber),(2,MINT)):disc(p,tx(time),ty(series[-1][j]),6,c,NAVY,2)

    def chapters(self,rows,models,progress):
        for i,r in enumerate(rows):
            key=r["id"]
            if key not in models:continue
            self.project=r["name"]
            self.counter=i
            for v,kind in TYPES.items():
                progress(key+"    "+kind+"    /    "+self.project)
                self.first=self.n+1
                self.chapter=(key,v)
                self.title=key+"   /   "+self.project+"   /   "+kind
                make_book(models[key],v,album=self)


def make_atlas(home,record,dest=None,progress=lambda text:None):
    """Runs in a Qt UI process. Never reads a camera, talks to hardware or calls AI."""
    if not QApplication.instance():raise RuntimeError("图册导出需使用工作台图形环境。")
    state=systems.inspect(home,record)
    models={}
    for row in state["rows"]:
        if row["units"]:
            models[row["id"]]=overview(systems.reference(home,row["id"]))["model"]
    trace,note=coupling.latest(home,record)
    path=Path(dest) if dest else home/"exports"/("系统图册-"+stamp()+".pdf")
    book=Atlas(path,record["name"])
    try:
        book.contents(record,state,models)
        book.guide(record,state["rows"],trace,note)
        book.chapters(state["rows"],models,progress)
        progress("写入目录与交叉链接…")
        return book.finish()
    finally:
        if book.p is not None and book.p.isActive():
            if book.n:book.p.restore()
            book.p.end()
            book.p=None
        book.writer=None
        book.tmp.unlink(missing_ok=True)
