"""Readable progress for an open project while no verified drawing exists."""
from __future__ import annotations
import time
from PySide6.QtCore import QTimer
from PySide6.QtWidgets import QFrame,QVBoxLayout
from .config import BASE
from .evidence import check
from .style import row,label,button
from .workspace import read_json


TASKS={"list":"核对工程文件","read":"读取","draft":"核对失败草稿","io_help":"核对可用的接口与测试方式",
       "io_plan":"生成双版图纸、材料与驱动","write":"保存","build":"交叉编译","wiring":"核对接线",
       "verify":"运行软件验证","simulate":"运行场景","design":"生成电路资料","log":"查看操作记录",
       "parts":"查阅器件目录","measurements":"查询本地记录","search":"查找公开规格","manual":"查阅手册"}


def task_name(msg):
    action,_,what=msg.strip().partition(" ")
    if action=="io_plan" and what.strip()=="dry":return "试算预算和引脚分配"
    return (TASKS.get(action,action)+"  "+what.strip()).strip()


class ProgressPanel(QFrame):
    def __init__(self,win):
        super().__init__()
        self.win=win;self.path=win.ws.path
        self.setObjectName("card")
        self.started=0
        l=QVBoxLayout(self);l.setContentsMargins(16,15,16,15);l.setSpacing(10)
        self.title=label("开发进度","h2")
        self.elapsed=label("本地工程","quiet")
        l.addLayout(row(self.title,None,self.elapsed))
        self.rows=[]
        for i,k in enumerate(("方向与约束","选型与电路","应用程序","软件验证","使用文档")):
            line=label("","muted",True)
            number=label(f"{i+1:02}","quiet")
            l.addLayout(row(number,label(k,"h3"),line,None))
            self.rows.append((number,line))
        self.current=label("","ok",True);l.addWidget(self.current)
        self.issue=label("","warn",True);self.issue.hide();l.addWidget(self.issue)
        self.retry=button("继续完成",lambda:win.ask("请核对上次进度和诊断，保留已通过的部分，修复问题，继续实现并重新验证。"),"plain","robot")
        l.addLayout(row(label("可随时停止对话，已经保存的文件会保留。","small",True),None,self.retry))
        self.timer=QTimer(self);self.timer.setInterval(1000);self.timer.timeout.connect(self.tick)
        self.refresh()

    def tick(self):
        seconds=int(time.monotonic()-self.started)
        self.elapsed.setText(f"本轮  {seconds//60:02}:{seconds%60:02}")

    def active(self,running):
        self.retry.setVisible(not running)
        if running and not self.timer.isActive():
            self.started=time.monotonic();self.timer.start()
            self.tick();self.current.setText("Codex 正在核对工程…");self.issue.hide()
        elif not running and self.timer.isActive():
            self.timer.stop();self.refresh()
            self.current.setText("对话已结束，可到项目进度查看各阶段证据。")

    def refresh(self):
        def has(name):return (self.path/name).is_file()
        try:
            starter=has("firmware/main.c") and (self.path/"firmware/main.c").read_bytes()==(BASE/"firmware/default.c").read_bytes()
            code=(has("firmware/logic.c") if has("io.json") else has("firmware/main.c") and not starter)
            wired=all(has(x) for x in ("prices.json","assembly.json","board.json","bom.csv"))
            verified,why=check(self.path)
            workflow=read_json(self.path/"build/workflow.json",{})
            documents=[f.name for f in self.path.glob("*.md") if f.name not in ("装配与验收.md","需求与验证.md","交接说明.md")]
            values=[(has("decision.json"),"方向已选定","请先补全目标"),
                    (wired,"图纸与材料已保存","等待接线与用料定义"),
                    (code,"应用源码已保存","等待应用层程序"),
                    (verified,why,"已保存场景，待验证" if has("scenarios.json") else
                     "仅部分完成，缺少自动验证依据" if workflow.get("status")=="partial" else "等待当前版本通过"),
                    (bool(documents),"、".join(documents[:3]),"待整理调试与使用说明")]
            for (n,q),(exists,ok,todo) in zip(self.rows,values):
                n.setObjectName("badge" if exists else "quiet")
                n.style().unpolish(n);n.style().polish(n)
                q.setText(ok if exists else todo)
        except (OSError,ValueError,KeyError) as error:
            self.issue.setText(str(error)[:220]);self.issue.show()
