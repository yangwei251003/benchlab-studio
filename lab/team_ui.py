"""Background execution controls and passive studio are deliberately separate."""
from __future__ import annotations

from pathlib import Path
import time

from PySide6.QtCore import Qt,QTimer,QSignalBlocker,QEvent
from PySide6.QtWidgets import (QComboBox,QFrame,QSizePolicy,QListWidget,QListWidgetItem,QPlainTextEdit,
                               QVBoxLayout,QWidget,QGridLayout,QDialog,QHBoxLayout,QButtonGroup,QLabel)

from .style import button,label,box,row
from .observer import Watch,Cinema,clock,DESCRIPTION,ORDER
from .workshop_art import PHASE
from .team_store import (TEAM,ROLES,NAMES,SECTIONS,ACTIVE,state_for,snapshot_status,efficiency,running_elsewhere)
from .team import Director
from .team_project import audit_copy
from .team_views import Criteria,Viewer
from .workspace import read_json


STATES={"completed":"软件通过","running":"后台开发","starting":"正在连接","paused":"已暂停","blocked":"待处理"}
ABBR=dict(plan="设计与接线",code="程序",qa="功能测试",stress="压力测试",docs="指南",rig="台架",final="报告")
THEME="""
QPushButton#phase{color:#758781;background:#e8efed;border:1px solid #dae6e1;min-height:25px;
         padding:5px 4px;font-size:13px;border-radius:9px;}
QPushButton#phase[state=ready]{color:#04634d;background:#ddf7e9;border-color:#a5dec4;}
QPushButton#phase[state=ready]:hover{color:#fff;background:#118067;border-color:#118067;}
QPushButton#phase[state=doing]{color:#3064a4;background:#e1eefb;border-color:#c0d9f4;}
QPushButton#phase[state=issue]{color:#9d5015;background:#fff1df;border-color:#f3d5ae;}
QPushButton#viewTab{padding:6px 10px;border:0;background:transparent;color:#4c6864;font-size:14px;}
QPushButton#viewTab:hover{background:#e6eeeb;}
QPushButton#viewTab:checked{background:#163e40;color:#f1fffa;}
QListWidget#timeline{border:1px solid #d7e5df;background:white;border-radius:9px;outline:0;}
QListWidget#timeline::item{padding:11px 10px;border-bottom:1px solid #edf3ef;}
QListWidget#timeline::item:selected{background:#e0f5ec;color:#075e4c;}
"""


def join_text(s,n):
    s=" ".join(str(s).split())
    return s if len(s)<=n else s[:n-1]+"…"


def busy(job):
    return bool(job and not job.done.is_set())


def display_name(e):
    return NAMES[e["role"]]+("  →  "+NAMES[e["to"]] if e.get("to") else "")


class StudioPage(QWidget):
    def __init__(self,desk,folders,chosen):
        super().__init__()
        self.desk=desk
        self.folder=chosen
        self.data={}
        self.last_version=None
        self.tkey=None
        self.follower=QTimer(self)
        self.follower.setInterval(1800)
        self.follower.timeout.connect(self.follow_external)
        self.folders=folders
        self.setStyleSheet(THEME)
        main=QVBoxLayout(self);main.setContentsMargins(0,0,0,0);main.setSpacing(10)
        self.menu=QComboBox()
        self.menu.setAccessibleName("协作工程")
        self.menu.setSizePolicy(QSizePolicy.Ignored,QSizePolicy.Fixed);self.menu.setMinimumWidth(155)
        for path in self.folders:
            self.menu.addItem(path.name+"   "+read_json(path/"project.json",{}).get("name",""),path.name)
        if chosen:self.menu.setCurrentIndex(self.folders.index(chosen))
        else:self.menu.addItem("从新对话开始 · 观察室待命")
        self.menu.currentIndexChanged.connect(lambda i:self.desk.team_page(self.folders[i]))
        self.state=label("","quiet")
        self.action=button("暂停开发",self.control,"plain")
        self.open=button("回到工程",lambda:self.desk.detail(self.folder),"plain","folder")
        self.open.hide()
        top=row(self.menu,self.state,self.action,self.open,gap=7);top.setStretch(0,1)
        main.addLayout(top)
        self.problem,w=box("problem",12,8)
        self.message=label("","problemText",True)
        w.addWidget(self.message)
        w.addLayout(row(button("环境检查",desk.environment,"plain","parts"),button("查看记录",lambda:self.change(2),"plain"),None))
        self.problem.hide()
        main.addWidget(self.problem)
        self.steps={}
        strip=QHBoxLayout();strip.setSpacing(5)
        for key in SECTIONS:
            b=button("",lambda k=key:self.preview(k),"phase")
            b.setSizePolicy(QSizePolicy.Expanding,QSizePolicy.Fixed)
            strip.addWidget(b)
            self.steps[key]=b
        main.addLayout(strip)
        self.group=QButtonGroup(self)
        self.buttons=[]
        self.badge=label("","small")
        self.mode=-1
        for i,name in enumerate(("观察室","分工与验收","通信记录")):
            b=button(name,lambda n=i:self.change(n),"viewTab");b.setCheckable(True)
            self.group.addButton(b)
            self.buttons.append(b)
        self.goals=button("验收目标",lambda:self.preview("scope"),"plain")
        self.goals.setToolTip("独立测试员从原始需求提取的检查重点。目标和实跑结果分开查看。")
        self.goals.hide()
        main.addLayout(row(*self.buttons,self.goals,None,self.badge,gap=5))
        self.watch=Watch()
        desk.area.viewport().installEventFilter(self)
        self.watch.cap=max(360,desk.area.viewport().height()-155)
        self.watch.expand.connect(self.cinema)
        self.board,board=box("landing",0,10)
        self.member={}
        grid=QGridLayout();grid.setSpacing(12)
        for i,k in enumerate(ORDER):
            card,layout=box("card",14,8)
            title=label("","badge")
            note=label("","deskText",True)
            sub=label("","muted",True)
            layout.addLayout(row(label(NAMES[k]+"  /  "+ROLES[k],"h3"),None,title))
            layout.addWidget(note);layout.addWidget(sub)
            layout.addStretch()
            layout.addLayout(row(button("看工位",lambda key=k:self.locate(key),"plain"),
                                 button("看通信",lambda key=k:self.activity(key),"plain"),None))
            self.member[k]=(title,note,sub)
            grid.addWidget(card,i//2,i%2)
        board.addLayout(grid)
        self.stats=label("","muted",True);board.addWidget(self.stats)
        self.log,ll=box("card",14,9)
        self.filter=QComboBox()
        self.filter.addItem("全部工位","")
        for k in ORDER:self.filter.addItem(NAMES[k]+" · "+ROLES[k],k)
        self.filter.currentIndexChanged.connect(self.timeline)
        self.entries=QListWidget()
        self.entries.setObjectName("timeline");self.entries.setMinimumHeight(248)
        self.entries.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.entries.currentItemChanged.connect(self.read_event)
        self.body=QPlainTextEdit();self.body.setReadOnly(True);self.body.setFixedHeight(115)
        self.jump=button("回看此刻",self.rewind,"plain")
        self.reference=button("对应原文",self.inspect_document,"plain")
        self.reference.hide()
        self.replay_out=button("导出离线回放",self.save_replay,"plain")
        self.replay_out.setToolTip("本机生成单个网页。只保留工位、交接类型、状态和时刻，隐去项目与对话内容。")
        ll.addLayout(row(self.filter,label("任务与交接","muted"),None,self.reference,self.jump,self.replay_out))
        ll.addWidget(self.entries,1);ll.addWidget(self.body)
        self.pages=[self.watch,self.board,self.log]
        for item in self.pages:main.addWidget(item)
        self.explanation=label("","muted",True)
        main.addWidget(self.explanation)
        self.change(0)

    def eventFilter(self,obj,event):
        if event.type()==QEvent.Resize and obj==self.desk.area.viewport():
            self.watch.cap=max(360,event.size().height()-155)
            self.watch.fit_height()
        return False

    def locate(self,key):
        self.change(0)
        self.watch.room.choose(key)

    def activity(self,key):
        self.filter.setCurrentIndex(self.filter.findData(key))
        self.change(2)

    def change(self,i):
        self.mode=i
        self.buttons[i].setChecked(True)
        for n,w in enumerate(self.pages):w.setVisible(n==i)
        if i==2:self.timeline()
        if i==0:self.watch.feed(self.data)
        if i==1:self.people()

    def cinema(self):
        dlg=Cinema(self.desk)
        self.desk.screens.append((dlg,self.folder))
        dlg.view.feed(self.data)
        if self.watch.room.day:dlg.view.toggle_day()
        if self.watch.room.rain:dlg.view.rain.click()
        if not self.watch.room.motion:dlg.view.motion.click()
        if self.watch.cursor is not None:dlg.view.seek(self.watch.cursor)
        if self.watch.room.selected:dlg.view.room.choose(self.watch.room.selected)
        if self.watch.room.zoom:dlg.view.room.toggle_zoom()
        dlg.finished.connect(lambda *_:self.desk.forget_view(dlg))
        if self.desk.testAttribute(Qt.WA_DontShowOnScreen):dlg.setAttribute(Qt.WA_DontShowOnScreen)
        dlg.showMaximized()

    def save_replay(self):
        if not self.folder or self.desk.team_busy(self.folder):return
        from .team_replay import export_replay
        from .hardware import stamp
        from .style import open_path
        record=self.data
        path=self.folder/"exports"/("协作回放-"+stamp()+".html")
        def ready(dest):
            self.desk.banner_message("已导出只读回放，未写入对话或项目内容。  "+str(dest),True)
            open_path(dest.parent)
        self.desk.run("本机绘制工位动画并整理交接时间轴…",lambda:export_replay(record,path),ready)

    def inspect_document(self):
        item=self.entries.currentItem()
        if item:
            e=item.data(Qt.UserRole)
            if e.get("document"):
                self.desk.page_dialog(e["document"],e.get("page",1))

    def read_event(self,item,*_):
        self.reference.setVisible(False)
        if not item:return
        e=item.data(Qt.UserRole)
        self.reference.setVisible(bool(e.get("document")))
        extra=("　/　r"+str(e["rev"])) if e.get("rev") else ""
        if e.get("sha"):extra+="    "+e["sha"][:12]
        self.body.setPlainText(clock(e["ms"])+"   "+display_name(e)+extra+"\n\n"+e["note"])

    def rewind(self):
        item=self.entries.currentItem()
        if not item:return
        e=item.data(Qt.UserRole)
        self.change(0)
        self.watch.seek(e["ms"])
        self.watch.room.choose(e["role"])

    def timeline(self,*_):
        chosen=self.entries.currentItem()
        selected=chosen.data(Qt.UserRole)["id"] if chosen and self.entries.currentRow()>0 else None
        role=self.filter.currentData()
        self.entries.clear()
        index=0
        for e in reversed(self.data.get("events",[])):
            if role and role not in (e["role"],e.get("to")):continue
            if e["kind"]=="turn":continue
            text=clock(e["ms"])+"     "+display_name(e)+"     "+join_text(e["note"],57)
            it=QListWidgetItem(text);it.setToolTip(e["note"]);it.setData(Qt.UserRole,e)
            self.entries.addItem(it)
            if e["id"]==selected:index=self.entries.count()-1
        self.jump.setEnabled(self.entries.count()>0)
        self.entries.setCurrentRow(index)
        if not self.entries.count():self.body.setPlainText("项目开始后会在这里出现分工、反馈和审签记录。")

    def people(self):
        events=self.data.get("events",[])
        for k,(status,note,sub) in self.member.items():
            last=self.data.get("roles",{}).get(k,{})
            status.setText(PHASE.get(last.get("phase"),"待命"))
            duty=next((e["note"] for e in events if e.get("to")==k and e.get("section")==k and e["kind"]=="dispatch"),DESCRIPTION[k])
            note.setText(join_text(duty,80));note.setToolTip(duty)
            s=last.get("note","等候任务")
            sub.setText(join_text(s,80));sub.setToolTip(s)
        metrics=efficiency(events)
        self.stats.setText(f"已结束模型任务的并发峰值 {metrics['peak']}　 ·　重叠 {metrics['overlap']/1000:.1f} 秒　 ·　台架为本地程序，独立计时。"
                           "首批审签仅表示材料可读，最终报告还需所有检查通过。")

    def follow_external(self):
        if not self.isVisible() or self.desk.team_busy(self.folder):
            return
        try:
            fresh=state_for(self.folder)
            self.feed(fresh)
            for dlg,source in tuple(self.desk.previews.items()):
                if source==self.folder:dlg.follow(fresh)
            for dlg,source in tuple(self.desk.screens):
                if source==self.folder:dlg.view.feed(fresh)
        except (OSError,RuntimeError,ValueError):
            self.badge.setText("正在等待另一窗口完成保存…")

    def feed(self,data,active=False):
        self.data=data
        other=(not active and self.folder is not None and data.get("status") in ("running","starting")
               and running_elsewhere(self.folder))
        if other and not self.follower.isActive():self.follower.start()
        elif not other and self.follower.isActive():self.follower.stop()
        active=active or other
        if self.mode==0:self.watch.feed(data)
        token=(len(data.get("events",[])),active,other,data.get("status"))
        if token==self.last_version:return
        self.last_version=token
        state=data.get("status","idle")
        self.replay_out.setEnabled(bool(self.folder and data.get("events")) and not active)
        self.warning,renewed=snapshot_status(self.folder,data) if self.folder and not active else ("",False)
        cards=data.get("cards",{})
        scope=data.get("scope")
        forge=data.get("kind")=="forge"
        drafts=set()
        if forge:
            for e in data.get("events",[]):
                if e["kind"] in ("submit","reuse_driver") and e.get("worker"):
                    drafts.add(e.get("section") or "code")
                if e["kind"]=="tested":drafts.add("rig")
            facts=sum(e["kind"] in ("source","reuse") for e in data["events"])
            self.goals.setText(f"研发进度  ·  {facts} 份依据" if facts else "研发进度")
            self.goals.setToolTip("查看已交接的原厂依据、草稿与返修记录。只有带勾的成果已审。")
            title=data.get("title")
            if title and self.menu.currentIndex()>=0:
                self.menu.setItemText(self.menu.currentIndex(),self.folder.name+"   "+title)
        self.goals.setVisible(bool(scope) or forge)
        if scope:
            approved_design=cards.get("plan",{}).get("approved")
            self.goals.setText(("验收目标  " if approved_design else "验收草案  ")+str(len(scope["criteria"])))
        approved=sum(1 for k,v in cards.items() if v.get("approved"))
        if state in ("running","starting") and not active:state="paused"
        self.status=state
        self.open.setVisible(bool(self.folder and not active))
        self.state.setText("历史快照" if self.warning else "本版复测通过" if renewed else
                           STATES.get(state,"待命")+"   "+str(approved)+"/7" if self.folder else "只读观察")
        self.action.setText("暂停开发" if active else "继续开发" if state in ("blocked","paused") else "新对话")
        self.action.setEnabled(not other and (not active or not self.desk.team_job.cancel.is_set()))
        if other:
            self.state.setText("另一窗口运行中 · "+str(approved)+"/7")
            self.action.setText("只读跟随")
        self.action.setToolTip("只影响当前协作任务。暂停会保留已提交的成果，继续会使用本机 Codex 额度。" if active or state in ("paused","blocked") else "在新对话里选择协作方案")
        if other:self.action.setToolTip("由另一工作台执行。可观察进度，请在原窗口暂停。")
        for k,b in self.steps.items():
            item=cards.get(k,{})
            ready=item.get("approved",False)
            role=data.get("roles",{}).get("lead" if k=="plan" else k,{})
            issue=item.get("returned") or role.get("phase")=="failed"
            pending=item or (role.get("phase") in ACTIVE)
            draft=not self.warning and not ready and (k in drafts or (forge and k=="plan" and facts))
            b.setEnabled(ready or draft)
            b.setText(("旧 " if self.warning else "✓ " if ready else "稿 " if draft else "! " if issue else "· " if pending else "")+ABBR[k])
            b.setToolTip((item.get("short","")+"\n"+item["reason"]+"\n点开只读快照") if ready else
                         item.get("returned") or item.get("short","") or role.get("note","尚未放行"))
            b.setProperty("state","issue" if self.warning else "ready" if ready else "issue" if issue else "doing" if pending else "pending")
            b.style().unpolish(b);b.style().polish(b)
        self.problem.setVisible(state in ("blocked","paused") or bool(self.warning))
        if self.warning:self.message.setText(self.warning+" 下方仅可回看当时的记录。")
        if state in ("blocked","paused"):
            why=data.get("reason") or "上次会话已中断。"
            self.message.setText(why+"\n可在通信记录查看最后交接。解决原因后继续开发，已放行成果保留。")
        n=sum(r.get("phase") in ACTIVE for r in data.get("roles",{}).values())
        if active:self.badge.setText(f"{n} 个工位活动中　 ·　 点亮的成果可打开")
        elif renewed:self.badge.setText("原版审签  ·  同一固件已在本版复测")
        elif self.folder:self.badge.setText("记录可回看   ·   "+clock(data.get("elapsed",0)))
        else:self.badge.setText("观察操作不改变任务")
        if self.mode==1:self.people()
        if self.mode==2:self.timeline()
        self.explanation.setText(("本页是只读观察室。角色动作只表达已收到的任务事件。近看、静帧和回看都不控制后台。"
            "先审签再上架，程序编译通过后仍须独立回放，现场另验。") if self.folder else
            "新对话中连接 Codex，说明目标、器材、预算与难度。选开放式主控方案的「团队开发」即可启动。也可以到已有 I/O 工程点「独立复审副本」。")

    def control(self):
        if self.desk.team_busy(self.folder) and self.folder:
            self.action.setEnabled(False);self.action.setText("正在暂停")
            self.desk.team_job.interrupt()
        elif self.status in ("paused","blocked") and self.folder:
            self.desk.start_team(self.folder,resume=True)
        else:self.desk.new_chat()

    def preview(self,k):
        try:
            if self.data.get("kind")=="forge" and (k=="scope" or not self.data.get("cards",{}).get(k,{}).get("approved")):
                return self.desk.forge_progress(self.folder,self.data,k)
            if k=="scope":
                dlg=Criteria(self.desk,self.data)
            else:
                card=self.data["cards"][k]
                warning,renewed=snapshot_status(self.folder,self.data)
                dlg=Viewer(self.desk,self.folder,k,card,historical=bool(warning),rechecked=renewed)
            desk=self.desk
            desk.previews[dlg]=self.folder
            dlg.finished.connect(lambda *_:desk.previews.pop(dlg,None))
            self.viewer=dlg
            if self.desk.testAttribute(Qt.WA_DontShowOnScreen):dlg.setAttribute(Qt.WA_DontShowOnScreen)
            dlg.show()
        except (KeyError,ValueError,TypeError,OSError) as err:self.desk.interrupted(str(err))


class TeamPages:
    def setup_team(self):
        self.team_job=None
        self.team_view=None
        self.team_timer=QTimer(self)
        self.team_timer.setInterval(400)
        self.team_timer.timeout.connect(self.poll_team)
        self.screens=[]
        self.previews={}
        self.team_exit=False

    def team_busy(self,folder=None):
        return busy(self.team_job) and (folder is None or self.team_job.folder==folder)

    def forget_view(self,dlg):
        self.screens[:]=[v for v in self.screens if v[0]!=dlg]

    def poll_team(self):
        job=self.team_job
        if not job:return
        snap=job.snapshot()
        active=busy(job)
        if self.screen=="team" and self.team_view and self.team_view.folder==job.folder:
            self.team_view.feed(snap,active)
        for dlg,source in self.screens:
            if source==job.folder:dlg.view.feed(snap)
        for dlg,source in tuple(self.previews.items()):
            if source==job.folder:dlg.follow(snap)
        self.nav["team"].setText("   协作工坊   • "+str(sum(1 for c in snap["cards"].values() if c["approved"]))+"/7"
                                 if active else "   协作工坊")
        if not active:
            self.team_timer.stop()
            if self.team_exit:
                self.team_exit=False
                self.close()
            elif self.screen!="team" and not self.working:
                self.banner_message("协作工坊   /   "+snap.get("title","")+"   ·   "+snap.get("reason",""),snap["status"]=="completed")

    def start_team(self,folder,*,resume=False,copy=False,attachment=None):
        if self.working:return
        if self.team_busy():return self.banner_message("已有后台任务。可切到协作工坊查看，结束或暂停后再开始另一项。")
        if not self.bot:
            return self.connect_bot(lambda:self.start_team(folder,resume=resume,copy=copy,attachment=attachment))
        try:
            from .forge_store import is_forge
            if is_forge(folder):
                from .forge_team import Forge
                if copy:raise ValueError("请用硬件资料库的复用入口。")
                job=self.team_job=Forge(folder,self.models.currentText(),resume=resume,attachment=attachment)
            else:
                if copy:folder=audit_copy(folder)
                job=self.team_job=Director(folder,self.models.currentText(),resume=resume)
            self.active=folder
            job.begin()
            self.team_timer.start()
            self.team_page(folder)
        except (ValueError,OSError,RuntimeError) as exc:self.interrupted(str(exc))

    def team_destination(self,folders):
        """A live job owns the activity shortcut. Otherwise follow the item on screen."""
        if self.team_busy() and self.team_job.folder in folders:
            return self.team_job.folder
        if self.screen in ("team","detail") and self.active in folders:
            return self.active
        if self.screen=="conversation" and self.session:
            key=self.session.data.get("project")
            for path in folders:
                if path.name==key:return path
        return folders[0] if folders else None

    def team_page(self,folder=None):
        if self.working or self.book.currentIndex()!=0:return
        running=self.team_job.folder if self.team_job else None
        folders=sorted([f for f in (self.home/"projects").iterdir() if f.name.isdecimal() and
                       (f/TEAM/"journal.json").is_file() and f.resolve()==f and (f/"project.json").is_file()],
                       key=lambda f:(f/TEAM/"journal.json").stat().st_mtime,reverse=True)
        if running and running not in folders and running.exists():folders.insert(0,running)
        if folder is None:folder=self.team_destination(folders)
        if folder and folder not in folders:folders.insert(0,folder)
        try:
            data=self.team_job.snapshot() if running and folder==running else state_for(folder) if folder else {}
            self.active=folder
            l=self.page("team","协作工坊    /    任务与观察")
            self.body.setMaximumWidth(1340)
            l.setContentsMargins(0,12,0,12)
            self.team_view=view=StudioPage(self,folders,folder)
            l.addWidget(view)
            l.addStretch()
            view.feed(data,self.team_busy(folder))
        except Exception as exc:self.interrupted(str(exc))

    def team_shortcuts(self,l,folder,info):
        if info.get("kind")!="generic":return
        saved=(folder/TEAM/"journal.json").is_file()
        io=(folder/"io.json").exists()
        frame,b=box("greenBand",13,8)
        if saved:
            action=button("查看协作",lambda:self.team_page(folder),"plain","robot")
        else:
            action=label("多智能体","h3")
        hint=label("独立测试与压力复测。复审另建副本，使用本机 Codex 模型与额度。" if io else
                   "由主理人分工，逐项交付并复测。会使用本机 Codex 额度。","tip",True)
        if io:
            self.audit_button=button("独立复审副本",lambda:self.start_team(folder,copy=True),"plain","check")
        elif not saved:self.audit_button=button("团队开发",lambda:self.start_team(folder),"plain","robot")
        else:self.audit_button=label("可恢复","badge")
        b.addLayout(row(action,hint,self.audit_button))
        l.addWidget(frame)
