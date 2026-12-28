"""Native launch, conversation, proposal selection and project control room."""
from __future__ import annotations

import json
from pathlib import Path
import os
import re
import threading
from PySide6.QtCore import Qt,Signal,QTimer,QSize,QSignalBlocker,QPoint
from PySide6.QtWidgets import (QApplication,QMainWindow,QStackedWidget,QWidget,QFrame,QHBoxLayout,QVBoxLayout,
    QScrollArea,QPlainTextEdit,QComboBox,QCheckBox,QLineEdit,QLabel,QDialog,QPushButton,QFormLayout,
    QFileDialog,QMessageBox,QProgressBar,QSizePolicy,QButtonGroup,QGridLayout,QSlider,QMenu)
from PySide6.QtGui import QIcon,QKeySequence,QShortcut,QTextCursor,QImageReader,QImage
from .style import label,mark,box,button,row,scroll,open_path,external,svg_icon
from .widgets import Entry,Preview,graph,SKIN
from .config import BASE, HOME, available, ensure_home, seed
from .workspace import read_json,save_json,files,Workspace
from .hardware import stamp
from .assistant import Codex
from .diagnostics import inspect_runtime,explain
from .targets import BOARDS
from .target_ui import open_boards, badge as board_badge
from .intake import Conversation,auto_reason,SUGGESTIONS,LEVELS,FIELDS,catalogue,estimates,check_brief,local_options
from .lesson import EXERCISES
from .resistive import BRIDGE
from .pipeline import run_pipeline,materialise
from .system_ui import SystemPages
from .team_ui import TeamPages
from .forge_ui import ForgePages
from .review import overview,observe,export
from .evidence import check
from .spec import SCHEMA,examples,parse
from .assembly import TYPES, cost

def divider():
    w=QFrame();w.setObjectName("divider");w.setFixedHeight(1)
    return w


def trim(t,n):
    val=" ".join(t.split())
    return val if len(val)<=n else val[:n-1]+"…"


def field(title,placeholder="",initial=""):
    widget=QLineEdit()
    widget.setAccessibleName(title)
    widget.setPlaceholderText(placeholder)
    widget.setText(initial)
    return widget


class CircuitEditor(QDialog):
    """Only validates declarative configuration. The original project stays untouched."""
    def __init__(self,parent,source):
        super().__init__(parent)
        self.setWindowTitle("编辑电路定义 · 保存为独立方案")
        self.resize(min(parent.width()-55,1040),min(parent.height()-45,730))
        l=QVBoxLayout(self);l.setContentsMargins(20,18,20,18);l.setSpacing(12)
        l.addLayout(row(label("修改电路","title"),None,label("保留原工程","badge")))
        l.addWidget(label("核对引脚、器件和状态转换。应用后生成新版本，不会覆盖手动改过的源码。","muted",True))
        mid=QHBoxLayout()
        self.source=QPlainTextEdit()
        self.source.setObjectName("terminal")
        self.source.setAccessibleName("电路定义 JSON")
        self.source.setPlainText(json.dumps(source,ensure_ascii=False,indent=2))
        mid.addWidget(self.source,3)
        right,c=box("card",17,12)
        c.addWidget(label("电路规则","h2"))
        c.addWidget(label(SCHEMA.split("控制器 {")[0]+ "\n\n"+SCHEMA.split("同一个输入")[-1],"muted",True))
        c.addStretch()
        c.addWidget(label("操作示例","h3"))
        c.addWidget(label("每个模块的 pins 填入实物丝印、对应网络及方向。按 J 序号连接独立引线。" if source.get("type")=="harness" else "把 PB12 换成 PB8，或把 500 ms 改成 250 ms。若有重复引脚，检查会给出冲突位置。","muted",True))
        mid.addWidget(scroll(right),2)
        from .parameters import Parameters
        self.modes=QStackedWidget()
        self.form=Parameters(source)
        self.modes.addWidget(self.form)
        advanced=QWidget();advanced.setLayout(mid)
        self.modes.addWidget(advanced)
        l.addWidget(self.modes,1)
        self.switch=button("高级 JSON",self.switch_view,"plain","code")
        self.warn=label("","problemText",True)
        l.addWidget(self.warn)
        l.addLayout(row(self.switch,None,button("取消",self.reject),button("检查并应用",self.apply,"primary","check")))

    def switch_view(self):
        try:
            self.warn.clear()
            if self.modes.currentIndex()==0:
                self.source.setPlainText(json.dumps(self.form.data(),ensure_ascii=False,indent=2))
                self.modes.setCurrentIndex(1);self.switch.setText("返回参数表")
            else:
                from .parameters import Parameters
                new=Parameters(parse(self.source.toPlainText()))
                self.modes.removeWidget(self.form)
                self.form.deleteLater();self.form=new
                self.modes.insertWidget(0,new)
                self.modes.setCurrentIndex(0);self.switch.setText("高级 JSON")
        except (TypeError,ValueError,RecursionError) as e:self.warn.setText(str(e))

    def apply(self):
        try:self.definition=self.form.data() if self.modes.currentIndex()==0 else parse(self.source.toPlainText())
        except (TypeError,ValueError,RecursionError) as e:self.warn.setText(str(e));return
        self.accept()


class Desk(QMainWindow,SystemPages,TeamPages,ForgePages):
    dispatch=Signal(object)
    def __init__(self):
        super().__init__()
        self.setWindowTitle("BenchLab Studio   ·   电子实验工作台")
        self.setWindowIcon(QIcon(svg_icon("brand",size=64)))
        self.resize(1380,825)
        self.setMinimumSize(970,610)
        self.setStyleSheet(SKIN)
        self.dispatch.connect(lambda cb:cb(),Qt.QueuedConnection)
        self.home=ensure_home()
        seed(self.home)
        self.session=None;self.bot=None;self.working=False;self.closing=False
        self.setup_team()
        self.engine=None;self.active=None;self.pending="";self.attachment=None
        self.screen="";self.settings=self.home/"data/desk.json"
        self.conf=read_json(self.settings,{})
        self.draft={};self.cta=None;self.cancel_fn=None
        self.envrows=None
        self.book=QStackedWidget()
        self.setCentralWidget(self.book)
        page,split=box("landing",0,0,True)
        self.book.addWidget(page)
        rail,menu=box("railMenu",15,6)
        rail.setFixedWidth(202);self.rail=rail
        split.addWidget(rail)
        menu.addSpacing(6);menu.addLayout(row(5,mark("brand",31),label("BenchLab","brand"),None))
        menu.addSpacing(20)
        self.new_btn=button("   新对话",self.new_chat,"startChat","plus")
        menu.addWidget(self.new_btn);menu.addSpacing(9)
        self.nav={}
        for key,name,icon,action in (
           ("home","工作台","home",self.landing),("history","对话记录","robot",self.history),
           ("projects","项目库","folder",self.projects),("team","协作工坊","wave",self.team_page),
           ("hardware","硬件资料库","parts",self.hardware_page),
           ("systems","系统集成","board",self.systems_page),("environment","环境检查","parts",self.environment)):
            b=button("   "+name,action,"nav",icon);b.setCheckable(True);self.nav[key]=b;menu.addWidget(b)
        menu.addSpacing(18);menu.addWidget(label("   最近项目","railText"))
        self.recent=QVBoxLayout();self.recent.setSpacing(3)
        menu.addLayout(self.recent);menu.addStretch()
        self.manual=button("   使用指南",self.help_page,"nav","log")
        menu.addWidget(self.manual)
        menu.addSpacing(6)
        menu.addWidget(label("    STUDIO   /   3.4","railVer"))
        menu.addSpacing(3)
        body,self.layout_main=box("landing",0,0)
        split.addWidget(body,1)
        head,top=box("mast",13,11,True)
        head.setFixedHeight(65)
        self.layout_main.addWidget(head)
        self.caption=label("工作台","h3");top.addSpacing(16);top.addWidget(self.caption)
        top.addStretch()
        self.connection=label("本地工具可用","quiet")
        self.models=QComboBox();self.models.setFixedWidth(181);self.models.hide()
        self.models.currentTextChanged.connect(self.choose_model)
        self.connect_btn=button("连接 Codex",self.connect_bot,"","robot")
        top.addWidget(self.connection);top.addWidget(self.models);top.addWidget(self.connect_btn);top.addSpacing(12)
        self.banner,self.alert_layout=box("problem",12,12,True)
        self.alert=label("","problemText",True)
        self.alert_layout.addWidget(self.alert,1)
        self.alert_environment=button("环境检查",self.environment,"plain")
        self.alert_layout.addWidget(self.alert_environment)
        self.alert_layout.addWidget(button("关闭",self.banner.hide,"plain"))
        self.layout_main.addWidget(self.banner);self.banner.hide()
        self.area=QScrollArea()
        self.area.setWidgetResizable(True)
        self.area.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.area.setStyleSheet("QScrollArea {background:#f4f7f6;}")
        self.layout_main.addWidget(self.area,1)
        self.status,self.statusrow=box("mast",12,10,True)
        self.busy_text=label("","ok",True);self.statusrow.addWidget(self.busy_text,1)
        self.stop=button("停止对话",self.interrupt,"danger","stop")
        self.statusrow.addWidget(self.stop)
        self.layout_main.addWidget(self.status);self.status.hide()
        self.shortcuts=[
            QShortcut(QKeySequence("Ctrl+N"),self,activated=self.new_chat),
            QShortcut(QKeySequence("Ctrl+Shift+P"),self,activated=self.projects)]
        self.landing()

    def choose_model(self,v):
        if v:
            self.conf["model"]=v;save_json(self.settings,self.conf)

    def post(self,fn):
        if not self.closing:self.dispatch.emit(fn)

    def banner_message(self,message,success=False):
        for widget,name in [(self.banner,"confirmed" if success else "problem"),(self.alert,"ok" if success else "problemText")]:
            widget.setObjectName(name);widget.style().unpolish(widget);widget.style().polish(widget)
        self.alert_environment.setVisible(not success)
        self.alert.setText(str(message)[-450:]);self.banner.show()

    def interrupted(self,s):
        self.banner_message(str(s)[-260:]+"\n"+explain(s))

    def run(self,title,job,done,fail=None,cancel=None):
        if self.working:return
        self.working=True
        self.banner.hide()
        self.status.show();self.busy_text.setText(title)
        self.cancel_fn=cancel;self.stop.setVisible(cancel is not None)
        for w in (self.area,self.rail,self.connect_btn,self.models):w.setEnabled(False)
        def finish(result,failed):
            self.working=False;self.cancel_fn=None
            self.status.hide()
            for w in (self.area,self.rail,self.connect_btn,self.models):w.setEnabled(True)
            if failed:(fail or self.interrupted)(result)
            else:done(result)
        def task():
            try:value=job()
            except Exception as err:
                self.post(lambda msg=str(err):finish(msg,True))
            else:self.post(lambda:finish(value,False))
        threading.Thread(target=task,daemon=True).start()

    def progress(self,message):
        self.post(lambda:self.busy_text.setText(trim(message,114)))

    def interrupt(self):
        if self.cancel_fn:
            self.cancel_fn()
            self.busy_text.setText("正在停止本轮对话，保留已生成的资料。")

    def connect_bot(self,after=None):
        if self.working:return
        if self.bot:self.bot.close()
        bot=Codex()
        self.connection.setText("正在连接…")
        def ready(models):
            self.bot=bot;self.connection.setText("●  Codex 在线")
            self.connection.setToolTip(bot.quota)
            self.models.show()
            preferred=self.conf.get("model")
            with QSignalBlocker(self.models):
                self.models.clear();self.models.addItems(models)
                if preferred in models:self.models.setCurrentText(preferred)
            self.choose_model(self.models.currentText())
            self.connect_btn.setText("重连")
            if self.screen in ("home","conversation"):
                self.ai.setText("使用 Codex")
                self.ai.setToolTip(bot.quota)
                self.ai.setChecked(True)
            if after:after()
        def failed(s):
            bot.close();self.bot=None
            self.models.hide();self.connection.setText("本地工具可用")
            self.connect_btn.setText("连接 Codex")
            if self.screen in ("home","conversation"):self.ai.setChecked(False)
            self.interrupted(s)
        self.run("正在检查本机 Codex 登录、模型和可用额度…",bot.connect,ready,failed)

    def save_draft(self):
        if self.screen in ("home","conversation") and getattr(self,"entry",None):
            key=self.session.key if self.session else "home"
            self.draft[key]=self.entry.toPlainText()

    def page(self,name,title):
        self.save_draft()
        self.screen=name
        self.banner.hide()
        self.book.setCurrentIndex(0)
        self.caption.setText(title)
        self.update_recent()
        for k,b in self.nav.items():b.setChecked(k==name or k=="projects" and name=="detail" or k=="history" and name=="conversation")
        holder,row1=box("landing",0,0,True)
        row1.setContentsMargins(27,0,27,0)
        row1.addStretch()
        body,l=box("landing",0,17)
        self.body=body
        body.setMaximumWidth(1080)
        body.setSizePolicy(QSizePolicy.Expanding,QSizePolicy.Preferred)
        l.setContentsMargins(0,23,0,24)
        row1.addWidget(body,100);row1.addStretch()
        old=self.area.takeWidget()
        self.area.setWidget(holder)
        if old:old.deleteLater()
        self.area.verticalScrollBar().setValue(0)
        self.entry=None
        return l

    def update_recent(self):
        while self.recent.count():
            a=self.recent.takeAt(0)
            if a.widget():
                a.widget().hide()
                a.widget().deleteLater()
        for f in sorted(files(),key=lambda f:(f.parent/"activity.log" if (f.parent/"activity.log").exists() else f).stat().st_mtime,reverse=True)[:3]:
            info=read_json(f)
            title=f.parent.name+"   "+trim(info["name"],8)
            b=button(title,lambda p=f.parent:self.detail(p),"ghost")
            b.setToolTip(f.parent.name+"   "+info["name"])
            b.setAccessibleName(b.toolTip())
            self.recent.addWidget(b)
        self.fit_recent()

    def fit_recent(self):
        n=min(3,max(1,(self.height()-560)//47))
        for i in range(self.recent.count()):
            self.recent.itemAt(i).widget().setVisible(i<n)

    def resizeEvent(self,event):
        super().resizeEvent(event)
        if hasattr(self,"recent"):self.fit_recent()

    def heading(self,kicker,title,detail=""):
        h,l=box("landing",0,5)
        if kicker:l.addWidget(label(kicker,"kicker"))
        l.addWidget(label(title,"pageHeading",True))
        if detail:l.addWidget(label(detail,"deck",True))
        return h

    def landing(self):
        if self.working or self.book.currentIndex()!=0:return
        l=self.page("home","实验空间    /    工作台")
        self.session=None;self.attachment=None;self.forge_preferred=""
        l.addWidget(self.heading("BENCHLAB    /    STUDIO","今天想做什么实验？",
              "直接提问或比较方案。遇到新主控和模块，可让团队查阅原厂资料、补齐工具和验证驱动。"))
        self.composer(l)
        l.addLayout(row(label("从实例开始","section"),None,button("主控与工具",lambda:open_boards(self),"plain","board"),
                        button("查看项目库",self.projects,"plain","arrow")))
        cards=QHBoxLayout();cards.setSpacing(13)
        for kind,title,sub,cta,action in [
            ("rc","一阶 RC 低通","计算截止频率，拖动曲线读数。","解一道题",lambda:self.example(EXERCISES[1],"quick")),
            ("signal","按键交通灯","比较控制逻辑，生成两版接线。","比较方案",lambda:self.example(SUGGESTIONS[0],"project")),
            ("agv","仓储搬运机器人","查看三维结构、线束与试车。","打开示例",lambda:self.open_sample("002"))]:
            item,t=box("card",13,8)
            item.setSizePolicy(QSizePolicy.Ignored,QSizePolicy.Preferred)
            t.addWidget(Preview(kind,BASE/"projects/002/views/bb-hero.png" if kind=="agv" else None))
            t.addWidget(label(title,"h2",True));t.addWidget(label(sub,"muted",True));t.addStretch()
            t.addLayout(row(button(cta,action,"plain","arrow"),None))
            cards.addWidget(item,1)
        l.addLayout(cards)
        l.addLayout(row(mark("parts"),label("首次使用可先检查环境。离线计算无需账号，仿真与设备组件可按需安装。","muted",True),None,
                        button("检查环境",self.environment,"plain")))
        l.addLayout(row(label("更多本地练习","muted"),
                        button("LED 限流",lambda:self.example(EXERCISES[0],"quick"),"plain"),
                        button("空载分压",lambda:self.example(EXERCISES[2],"quick"),"plain"),
                        button("电阻功率",lambda:self.example(EXERCISES[3],"quick"),"plain"),
                        button("组合逻辑",lambda:self.example(EXERCISES[4],"quick"),"plain"),
                        button("电阻网络",lambda:self.example(BRIDGE,"quick"),"plain"),
                        button("模块转接板",lambda:self.example("做一个三模块转接板，从零开始，预算 150 元，进阶","project"),"plain"),None))
        l.addStretch()

    def composer(self,l):
        item,c=box("promptBox",16,10)
        top=QHBoxLayout();top.setSpacing(6)
        self.mode=QButtonGroup(self)
        self.mode_keys=["auto","quick","project"]
        selected=self.session.data["mode"] if self.session else "auto"
        for i,title in enumerate(("自动识别","解题与排错","完整项目")):
            b=button(title,None,"chip")
            b.setCheckable(True);b.setChecked(self.mode_keys[i]==selected)
            self.mode.addButton(b,i);top.addWidget(b)
        top.addStretch()
        self.ai=QCheckBox("使用 Codex")
        self.ai.setChecked(bool(self.bot))
        self.ai.setToolTip("勾选时会通过本机 Codex 发送当前需求和本次对话，消耗账号额度。")
        self.auto_team=QCheckBox("按首推方案自动开发")
        self.auto_team.setToolTip("仅本次提交。使用当前 Codex 账号多轮额度，由工作台选择本轮第一项可执行方向并启动团队。不会安装软件或操作设备。")
        top.addWidget(self.auto_team)
        top.addSpacing(9)
        top.addWidget(self.ai);c.addLayout(top)
        self.forge_mode=QCheckBox("联网适配新硬件")
        self.forge_mode.setToolTip("仅本轮。允许查公开型号、从 Arduino 官方源安装板卡工具，经典 AVR 另从 Node.js 和 npm 安装固定版本的回放工具，均使用独立目录、编译和回放。本机 Codex 会处理需求与厂商资料并消耗额度。不会写入设备。")
        self.entry=Entry()
        self.entry.setPlaceholderText("描述想做的装置、已有器材和预算。主控还没定？让 Codex 比较板卡与开发工具…"
                  if not self.session else "补充条件，或继续追问…")
        key=self.session.key if self.session else "home"
        self.entry.setPlainText(self.draft.get(key,""))
        self.entry.submit.connect(self.submit)
        c.addWidget(self.entry)
        self.attach=button("附图",self.photo,"plain","photo")
        self.attach.setToolTip("选择参考图。只在明确发给 Codex 时传送，图片将转为无元数据的 JPEG。")
        self.send=button("发送",self.submit,"primary","send")
        self.send.setMinimumWidth(95)
        self.send_hint=label("本地计算   ·   Enter 发送，Shift + Enter 换行","small",True)
        def hint(*_):
            available=self.mode.checkedId()!=1
            self.auto_team.setEnabled(available)
            if not self.ai.isChecked() or not available:self.auto_team.setChecked(False)
            self.forge_mode.setEnabled(available)
            if not available or not self.auto_team.isChecked():self.forge_mode.setChecked(False)
            if self.forge_mode.isChecked():
                self.send.setText("适配并开发")
                self.send_hint.setText("仅本轮 · 允许下载官方工具、消耗 Codex 额度 · 不写板")
                return
            automatic=self.auto_team.isChecked()
            self.send.setText("发送并开发" if automatic else "发送")
            self.send_hint.setText("仅本轮  ·  多次使用 Codex 额度  ·  不操作实物" if automatic else
                ("发送将使用 Codex 账号额度" if self.ai.isChecked() else "仅使用本地工具")+"    ·    Shift + Enter 换行")
        def auto_change(checked):
            if checked:self.ai.setChecked(True)
            hint()
        def forge_toggle(checked):
            if checked:self.auto_team.setChecked(True)
            hint()
        self.forge_mode.toggled.connect(forge_toggle)
        self.auto_team.toggled.connect(auto_change)
        self.mode.idToggled.connect(hint)
        self.ai.toggled.connect(hint);hint()
        c.addLayout(row(self.attach,4,self.forge_mode,None,self.send_hint,8,self.send))
        l.addWidget(item)

    def photo(self):
        if self.attachment:
            self.attachment=None;self.attach.setText("附图");return
        file,_=QFileDialog.getOpenFileName(self,"参考照片或电路图","","图像 (*.jpg *.jpeg *.png *.webp)")
        if not file:return
        reader=QImageReader(file);reader.setAutoTransform(True)
        img=reader.read()
        if img.isNull():return self.banner_message("无法读取图片，请使用本地 PNG 或 JPEG 文件。")
        target=self.home/"sessions"/("image-"+stamp()+".jpg")
        image=img.scaled(1920,1920,Qt.KeepAspectRatio,Qt.SmoothTransformation)
        clean=QImage(image.size(),QImage.Format_RGB32);clean.fill(Qt.white)
        from PySide6.QtGui import QPainter
        p=QPainter(clean);p.drawImage(0,0,image);p.end()
        if not clean.save(str(target),"JPEG",91):return self.banner_message("未能保存参考图，请检查个人目录权限。")
        self.attachment=target;self.attach.setText("移除附图");self.ai.setChecked(True)

    def new_chat(self):
        if self.working:return
        if self.book.currentIndex()!=0 and not self.leave_engine():return
        self.landing()
        self.entry.clear();self.entry.setFocus()

    def example(self,text,mode):
        self.entry.setPlainText(text)
        self.mode.button(self.mode_keys.index(mode)).setChecked(True)
        self.ai.setChecked(False)
        self.submit()

    def submit(self):
        if self.working:return
        text=self.entry.toPlainText().strip()
        if not text:return self.banner_message("请输入问题或想完成的实验。")
        use_ai=self.ai.isChecked()
        if self.attachment and not use_ai:return self.banner_message("本地计算不读取图片。请移除附图，或勾选使用 Codex。")
        if use_ai and not self.bot:
            self.connect_bot(self.submit);return
        automatic=self.auto_team.isChecked() and use_ai and self.mode.checkedId()!=1
        if automatic and self.team_busy():return self.banner_message("已有团队在开发，待它停止或完成后再自动启动。")
        expand=automatic and self.forge_mode.isChecked()
        mode="project" if automatic else self.mode_keys[self.mode.checkedId()]
        session=self.session or Conversation(self.home)
        try:session.receive(text,mode)
        except (ValueError,OSError) as e:return self.banner_message(e)
        self.entry.clear()
        self.session=session
        self.draft.pop(session.key,None);self.draft.pop("home",None)
        if expand:
            self.start_adaptation(session,preferred=getattr(self,"forge_preferred",""))
        elif not use_ai:
            session.local()
            self.conversation(session)
        else:self.ask_ai(session,automatic=automatic)

    def ask_ai(self,session,*,automatic=False):
        if not self.bot:
            self.connect_bot(lambda:self.ask_ai(session))
            return
        model=self.models.currentText();bot=self.bot
        attachment=self.attachment
        original=dict(session.data.get("brief",{}))
        cancelled=threading.Event()
        proposed=threading.Event()
        def cancel():
            cancelled.set()
            bot.interrupt()
        def preview():
            if self.working and not self.closing:
                self.conversation(session)
                self.area.setEnabled(True)
                for b in self.body.findChildren(QPushButton):b.setEnabled(False)
                for widget in self.body.findChildren(QWidget):
                    if callable(getattr(widget,"setReadOnly",None)):widget.setReadOnly(True)
                self.busy_text.setText("方案已就绪，可以先滚动比较。正在收尾…")
        def notify(k,s):
            if k=="proposal":
                proposed.set();self.post(preview)
            elif k=="tool":self.progress("Codex 正在调用工作台工具   /   "+s)
            elif k=="delta":self.progress("Codex   ·   "+s[-100:])
        def done(answer):
            self.attachment=None
            self.conversation(session)
            if not automatic or cancelled.is_set() or self.closing:return
            if session.data.get("adaptation"):return
            if not proposed.is_set():
                self.banner_message("本轮尚未生成新方案，不会自动启动。可补充条件后继续。")
                return
            reason=auto_reason(session.data,original)
            if reason:return self.banner_message(reason)
            if self.bot is not bot or self.models.currentText()!=model:
                return self.banner_message("模型配置已变化，方案已保存，请核对后再开发。")
            self.accept(0,team=True,automatic=True)
        def failed(err):
            bot.tid=None
            self.conversation(session)
            self.interrupted(err)
        self.run("正在和 Codex 讨论需求…",lambda:session.ask_ai(bot,model,notify,attachment),done,failed,cancel)


    def history(self):
        l=self.page("history","实验空间    /    对话记录")
        l.addWidget(self.heading("CONVERSATIONS","所有对话","讨论与方案保存在个人目录。重新打开可补齐条件，继续上次的决定。"))
        count=0
        for path in sorted((self.home/"sessions").glob("*.json"),key=lambda p:p.stat().st_mtime,reverse=True):
            try:
                chat=Conversation(self.home,path.stem);data=chat.data
                title=next(m["text"] for m in data["messages"] if m["role"]=="我")
                last=data["messages"][-1]["text"]
            except (ValueError,StopIteration,KeyError,TypeError,AttributeError,OSError):continue
            count+=1
            card,col=box("card",16,7)
            col.addLayout(row(label("完整项目" if data["mode"]=="project" else "解题与排错","badge"),
                label(trim(title,44),"h3",True),None,button("继续",lambda s=chat:self.conversation(s),"plain","arrow")))
            col.addWidget(label(data["at"][:8]+"   ·   "+trim(last,95),"muted",True));l.addWidget(card)
        if not count:
            l.addWidget(label("还没有保存的对话。发一条问题即可开始。","muted"))
            l.addLayout(row(button("开始新对话",self.new_chat,"primary","plus"),None))
        l.addStretch()

    def conversation(self,session,position="last"):
        d=session.data
        project_mode=d["mode"]=="project"
        l=self.page("conversation","对话    /    "+("完整项目" if project_mode else "解题与排错"))
        self.session=session
        self.attachment=None
        l.addLayout(row(label("项目讨论" if project_mode else "解题与排错","pageHeading"),None,
                        button("导出笔记",self.export_notes,"plain","folder"),button("新对话",self.new_chat,"","plus")))
        self.last_h=None
        messages=d["messages"]
        for i,m in enumerate(messages):
            if m["role"]=="我":
                f,q=box("me",15,5)
                q.addWidget(label(m["text"],"deskText",True))
                l.addWidget(f)
                self.last_h=f
            else:
                f,q=box("card",17,9)
                q.addLayout(row(mark("robot" if m["role"]=="Codex" else "wave"),
                                  label(m["role"],"ok"),None))
                answer=d.get("answer") if not project_mode and i==len(messages)-1 else None
                if answer:
                    q.addWidget(label(answer["title"],"h2",True))
                    q.addWidget(label(answer["value"],"answer",True))
                    for j,line in enumerate(answer["derivation"],1):
                        q.addWidget(label(str(j)+"    "+line,"deskText",True))
                    if answer.get("curve"):q.addWidget(graph(answer["curve"],answer["axes"]))
                    if answer.get("network"):
                        from .network_ui import NetworkPanel
                        def rerun(text):
                            try:
                                session.receive(text,"quick")
                                session.local()
                                self.conversation(session)
                            except (ValueError,OSError) as err:self.interrupted(err)
                        self.network_panel=NetworkPanel(answer["network"],rerun)
                        q.addWidget(self.network_panel)
                        self.last_h=f
                    elif answer.get("table"):
                        from .widgets import truth_table
                        q.addWidget(truth_table(answer["table"]))
                    q.addWidget(label(answer["caution"],"muted",True))
                if not answer or m["role"]=="Codex":
                    if m["role"]=="Codex":
                        import html,markdown
                        from .app import SafeBrowser
                        t=SafeBrowser()
                        t.setHtml(markdown.markdown(html.escape(m["text"]),extensions=["tables","fenced_code","nl2br"]))
                        t.document().setTextWidth(max(370,self.width()-368))
                        t.setFixedHeight(min(430,max(50,round(t.document().size().height())+14)))
                        q.addWidget(t)
                    else:q.addWidget(label(m["text"],"deskText",True))
                l.addWidget(f)
        if d.get("project"):
            folder=self.home/"projects"/Path(d["project"]).name
            l.addWidget(button("已选定方向，继续工程 "+folder.name,lambda:self.detail(folder),"primary","arrow"))
            l.addStretch();return
        if project_mode:
            if d.get("adaptation"):
                self.adapt_prompt(l,session)
            self.requirements(l)
            if d["choices"]:
                self.options(l)
        elif messages:
            l.addLayout(row(label("局部问题无需创建工程。","muted",True),None,
                button("请 Codex 分析",lambda:self.ask_ai(session),"plain","robot"),
                button("继续做成项目",self.to_project,"plain","arrow")))
        self.composer(l)
        l.addStretch()
        target=getattr(self,"options_header",None) if d["choices"] and project_mode else self.last_h
        if position=="last" and target:
            def focus():
                if self.session==session and self.screen=="conversation":
                    try:self.area.verticalScrollBar().setValue(max(0,target.mapTo(self.area.widget(),QPoint(0,0)).y()-22))
                    except RuntimeError:pass
            QTimer.singleShot(115,focus)

    def export_notes(self):
        d=self.session.data
        content="\n\n".join("## "+m["role"]+"\n\n"+m["text"] for m in d["messages"])
        path=self.home/"sessions"/("讨论记录-"+stamp()+".md")
        path.write_text("# BenchLab 实验笔记\n\n"+content+"\n",encoding="utf8")
        self.banner_message("已导出本机笔记   "+str(path),True)

    def to_project(self):
        s=self.session
        text=next(a["text"] for a in reversed(s.data["messages"]) if a["role"]=="我")
        if (s.data.get("answer") or {}).get("network"):
            text="；".join(text.splitlines())
        s.data.pop("answer",None)
        s.fields({"goal":text[:3000]})
        s.message("本地助手","下面可以把刚才的实验做成项目。请补充现有器材、预算和希望达到的难度。")
        self.conversation(s)

    def requirements(self,l):
        data=self.session.data["brief"]
        item,c=box("card",17,11)
        c.addLayout(row(label("确认实验条件","section"),None,label("选方案前可修改","quiet")))
        self.fields={}
        grid=QGridLayout();grid.setHorizontalSpacing(18);grid.setVerticalSpacing(7)
        for i,(key,name) in enumerate(FIELDS.items()):
            j=i//2;k=i%2
            if key=="level":
                edit=QComboBox();edit.addItems(["选择难度",*LEVELS])
                edit.setCurrentText(data.get(key,""))
                edit.setAccessibleName(name)
            else:
                edit=field(name,{"goal":"需要实现什么、如何判断成功","equipment":"已有开发板和模块，或无现成器材","budget":"例如 150，或不限"}[key],data.get(key,""))
                edit.setMaxLength(3000)
            self.fields[key]=edit
            grid.addWidget(label(name,"muted"),j*2,k)
            grid.addWidget(edit,j*2+1,k)
            grid.setColumnStretch(k,1)
        c.addLayout(grid)
        self.compare=button("比较方案",self.refresh_choices,"primary","arrow")
        c.addLayout(row(label("复刻时请写明参考型号和想保留的效果。","small",True),None,
             button("请 Codex 设计",lambda:self.refresh_choices(True),"","robot"),self.compare))
        l.addWidget(item)

    def combination(self):
        props={k:w.text().strip() if k!="level" else w.currentText() for k,w in self.fields.items()}
        check_brief(props)
        return props

    def refresh_choices(self,online=False):
        try:
            props=self.combination()
            self.session.fields(props)
            if not online:
                self.session.compare()
                self.conversation(self.session)
            else:
                self.session.message("我","根据已确认的实验条件提出可比较的方向，请调用 propose，并说明采购和验证限制。")
                self.ask_ai(self.session)
        except ValueError as e:self.banner_message(e)

    def options(self,l):
        self.options_header=label("比较实现方向","section")
        l.addLayout(row(self.options_header,None,button("主控与工具",lambda:open_boards(self),"plain","board")))
        l.addWidget(label("以下是教学估价，非商家实时报价。已有器材按型号暂扣，落地前请在预算页复核。","muted",True))
        self.project_name=field("项目名称","可选，留空时沿用所选方案名称",self.session.data.get("title",""))
        self.project_name.setMaxLength(90)
        self.project_name.textEdited.connect(lambda v,s=self.session:s.data.update(title=v))
        l.addLayout(row(label("项目名称","h3"),self.project_name))
        self.pick_buttons=[]
        self.team_buttons={}
        for i,item in enumerate(self.session.data["choices"]):
            frame,c=box("card",17,9)
            title=item["name"]
            scope=("生成电路与固件" if item.get("spec",{}).get("type")=="controller" else
                   "无源转接 · 通断仿真" if item.get("spec",{}).get("type")=="harness" else "无 MCU · 数值仿真" if item.get("spec") else "独立工程副本" if item.get("example") else "开放式主控" if item.get("target") in BOARDS else "需继续设计")
            c.addLayout(row(label(f"{i+1:02}","number"),label(title,"section",True),None,label(item["level"],"quiet"),label(scope,"badge")))
            c.addWidget(label(item["detail"],"deskText",True))
            if item.get("target") in BOARDS:
                target=item["target"]
                card=board_badge(self,target,item.get("needs"))
                c.addWidget(card)
                if item.get("reason"):c.addWidget(label("选型依据　"+item["reason"],"deskText",True))
                hint=label("","warn",True);c.addWidget(hint);card.bind_hint(hint)
            c.addWidget(label("注意　"+item["risk"],"muted",True))
            if item.get("assumed"):c.addWidget(label("暂按已有　"+"、".join(item["assumed"]),"muted",True))
            c.addLayout(row(label(item["estimate"],"h3",True),None,label(item.get("alert","待核价"),
                    "warn" if "超" in item.get("alert","") else "quiet")))
            agent=bool(item.get("target") in BOARDS and self.bot)
            if agent:
                c.addWidget(label("选择开发会发送已确认的方案和工程信息，使用当前 Codex 模型与额度。仅做软件验证，不连接实物。","small",True))
            b=button("选择并让 Codex 开发" if agent else "选择并创建",lambda j=i,a=agent:self.accept(j,develop=a),"primary","arrow")
            self.pick_buttons.append(b)
            secondary=(button("仅建工程",lambda j=i:self.accept(j),"plain","folder") if agent else
                       button("调整电路",lambda j=i:self.edit_option(j),"plain","code") if item.get("spec") else label("由你选择后开始","small"))
            if agent:
                c.addWidget(label("团队开发  ·  主理人分工，四个独立工位并行。完成一项放行一项，自动压力复测。多轮请求会使用更多额度。","tip",True))
                team_btn=button("团队开发",lambda j=i:self.accept(j,team=True),"primary","robot")
                self.team_buttons[i]=team_btn
                b.setObjectName("plain")
                links=row(secondary,None,b,team_btn)
            else:links=row(secondary,None,b)
            c.addLayout(links)
            l.addWidget(frame)

    def edit_option(self,index):
        s=self.session;value=s.data["choices"][index]
        editor=CircuitEditor(self,value["spec"])
        if editor.exec()!=QDialog.Accepted:return
        custom=estimates(dict(name="自定义电路 "+str(index+1),detail="按当前定义生成独立电路、材料与仿真。",
                risk="配置已更改，请在新版本中重新核对器件和行为。",level=s.data["brief"]["level"],spec=editor.definition),s.data["brief"])
        s.data["choices"][index]=custom;s.save();self.conversation(s)

    def accept(self,index,*,develop=False,team=False,automatic=False):
        if team and self.team_busy():return self.banner_message("已有后台项目，请先查看协作工坊。")
        s=self.session
        try:
            if self.combination()!=s.data["brief"]:
                return self.banner_message("条件已更改，请先重新比较方案，避免沿用旧预算。")
            option=s.data["choices"][index]
            if automatic:option=dict(option,selection_mode="first-proposal")
            brief=dict(s.data["brief"],title=self.project_name.text().strip() or option["name"][:90])
            if option.get("calculation") and option.get("target")=="study":
                option=dict(option,detail=option["detail"]+"\n\n"+option["calculation"])
            folder=materialise(brief,option,self.home)
            s.data["project"]=folder.name;s.save()
            if team and option.get("target") in BOARDS:
                return self.start_team(folder)
            self.detail(folder)
            if option.get("spec") or option.get("example"):
                self.verify(folder)
            elif option.get("target") in BOARDS:
                if develop and self.bot:self.engine_for(folder,chat=True,develop=True)
            elif self.bot:self.engine_for(folder,chat=True)
        except (OSError,TypeError,ValueError,KeyError) as err:self.interrupted(err)

    def projects(self):
        if self.working or self.book.currentIndex()!=0:return
        l=self.page("projects","实验空间    /    项目库")
        l.addLayout(row(label("项目库","pageHeading"),None,
                    button("导入交接包",self.receive_package,"plain","box"),button("导入定义",self.import_definition,"plain","folder"),button("新对话",self.new_chat,"primary","plus")))
        l.addWidget(label("资料与历史分开保存。选中项目可继续设计、定位接线或查看上次失败的步骤。","deck",True))
        self.query=field("搜索工程","搜索名称、编号或实验目标")
        l.addWidget(self.query)
        self.cards=[]
        to_verify=[]
        for f in reversed(files()):
            p=f.parent;info=read_json(f)
            frame,c=box("card",16,10)
            name,goal=info["name"],info.get("goal","")
            prefix="示例" if p.name in ("001","002") else "项目"
            if info.get("kind")=="forge":
                status_label=label("核对中…","quiet")
                to_verify.append((p,status_label))
            else:
                ok,summary=check(p)
                status_label=label("软件已验证" if ok else "待验证","badge" if ok else "quiet")
            c.addLayout(row(label(prefix+"   "+p.name,"quiet"),label(trim(name,48),"section",True),None,
                   status_label))
            c.addWidget(label(trim(goal,155) or "尚未填写目标","muted",True))
            if info.get("kind")=="forge":
                c.addLayout(row(label(info.get("target","开放硬件"),"ok",True),None,
                    button("协作工坊",lambda x=p:self.team_page(x),"plain","robot") if (p/".bench-team/journal.json").is_file() else None,
                    button("查看工程",lambda x=p:self.detail(x),"","arrow")))
            else:
                c.addLayout(row(label(info.get("target","自定义"),"ok",True),None,
                       button("进入工作区",lambda x=p:self.engine_for(x),"plain","board"),
                       button("查看进度",lambda x=p:self.detail(x),"","arrow")))
            self.cards.append((frame,(p.name+name+goal).lower()))
            l.addWidget(frame)
        if not self.cards:l.addWidget(label("暂无项目，可从新对话开始。","muted"))
        l.addLayout(row(button("打开个人目录",lambda:open_path(self.home),"plain","folder"),None))
        l.addStretch()
        self.query.textChanged.connect(lambda t:[c.setVisible(t.lower() in s) for c,s in self.cards])
        if to_verify:
            def show(results):
                for (_,badge),(ok,note) in zip(to_verify,results):
                    badge.setText("软件已验证" if ok else "待验证")
                    badge.setToolTip(str(note))
                    badge.setObjectName("badge" if ok else "quiet")
                    badge.style().unpolish(badge);badge.style().polish(badge)
            paths=[p for p,_ in to_verify]
            self._inspect_hardware(lambda:[check(p) for p in paths],show)

    def open_sample(self,code):
        path=self.home/"projects"/code
        if not (path/"project.json").is_file():
            return self.banner_message("找不到此示例。可在新对话中复刻同类项目。")
        self.detail(path)

    def receive_package(self):
        path,_=QFileDialog.getOpenFileName(self,"打开可信来源的交接包","","BenchLab ZIP (*.zip)")
        if not path:return
        from .exchange import restore
        def ready(folder):
            self.detail(folder)
            self.banner_message("已导入独立项目。请先检查来源、图纸和代码，确认可信后再运行验证。旧仿真、库存和实测记录不会沿用。",True)
        self.run("校验内容并导入新项目…",lambda:restore(Path(path),self.home),ready)

    def import_definition(self):
        path,_=QFileDialog.getOpenFileName(self,"导入电路定义","","Circuit JSON (*.json)")
        if not path:return
        try:
            source=Path(path)
            if source.stat().st_size>60000:raise ValueError("请导入小于 60 KB 的电路定义。")
            spec=parse(source.read_text(encoding="utf-8-sig"))
            self.edit_circuit(spec)
        except (ValueError,TypeError,OSError,RecursionError) as err:self.banner_message(err)

    def edit_circuit(self,spec,folder=None):
        editor=CircuitEditor(self,spec)
        if editor.exec()!=QDialog.Accepted:return
        previous=read_json(folder/"project.json") if folder else {}
        title=previous.get("name","我的电路")[:65]+" · 修订 "+stamp()[9:15]
        brief=read_json(folder/"decision.json",{}).get("brief",{}) if folder else {}
        info=dict(brief,title=title,goal=previous.get("goal",title))
        try:
            path=materialise(info,dict(name=title,spec=editor.definition,origin=folder.name if folder else "import"),self.home)
            self.detail(path);self.verify(path)
        except Exception as e:self.interrupted(e)


    def detail(self,folder):
        if self.working:return
        if self.team_busy(folder):return self.team_page(folder)
        try:
            if folder.resolve().parent!=(self.home/"projects").resolve() or not folder.name.isdecimal():raise ValueError("项目路径无效")
            if read_json(folder/"project.json",{}).get("kind")=="forge":return self.forge_detail(folder)
            status=overview(folder)
        except Exception as exc:
            self.interrupted(exc);return
        self.active=folder
        l=self.page("detail","项目库    /    "+folder.name+"    /    进度与验收")
        info=status["info"];m=status["model"]
        l.addLayout(row(label(info["name"],"pageHeading",True),
                     button("工程对话",lambda:self.engine_for(folder,chat=True),"","robot"),
                     button("打开工作区",lambda:self.engine_for(folder),"primary","arrow")))
        if info.get("goal"):l.addWidget(label(info["goal"],"deck",True))
        if info.get("kind")=="generic" and info.get("board","f103") in BOARDS:
            chosen=status["decision"].get("chosen",{})
            l.addWidget(board_badge(self,info.get("board","f103"),chosen.get("needs")))
            if chosen.get("reason"):l.addWidget(label("选型依据　"+chosen["reason"],"muted",True))
        self.team_shortcuts(l,folder,info)
        self.retest=button("重跑验证" if status["work"] else "软件验证",lambda:self.verify(folder),"primary","play")
        if status["error"]:
            warn,w=box("problem",17,8)
            w.addWidget(label("需要处理   ·   "+status["work"].get("current","数据核对"),"h2",True))
            w.addWidget(label(status["error"][-580:],"problemText",True))
            w.addWidget(label(explain(status["error"]),"deskText",True))
            w.addLayout(row(button("环境检查",self.environment,"plain","parts"),
                button("打开项目文件",lambda:open_path(folder),"plain","folder"),None))
            l.addWidget(warn)
        status_card,c=box("card",17,12)
        c.addLayout(row(mark("check"),label("已确认 "+str(status["verified"])+" / 6","h2"),None,
                     label("软件已验证" if status["valid"] else "待软件确认","badge" if status["valid"] else "quiet"),
                     label(status["phases"][-1][3],"badge" if status["phases"][-1][1] else "warn")))
        bar=QProgressBar();bar.setTextVisible(False);bar.setFixedHeight(7);bar.setRange(0,6);bar.setValue(status["verified"])
        c.addWidget(bar)
        c.addLayout(row(label("下一步　"+status["next"],"h3",True),None,self.retest))
        from .review import optional_notes
        extras=optional_notes(folder)
        selected=set()
        docs=button("附加文档 0 / "+str(len(extras)),lambda:None,"plain")
        docs.setVisible(bool(extras))
        if extras:
            menu=QMenu(docs)
            def add_note(name,tick):
                if tick:selected.add(name)
                else:selected.discard(name)
                docs.setText(f"附加文档 {len(selected)} / {len(extras)}")
            for name in extras:
                a=menu.addAction(name)
                a.setCheckable(True);a.toggled.connect(lambda tick,k=name:add_note(k,tick))
            docs.setMenu(menu)
            docs.setToolTip("常用工程文档随包交接。其他文档检查后勾选，本次导出时生效。")
        c.addLayout(row(button("文件与版本",lambda:self.source_files(folder),"plain","code"),
                     button("现场记录",lambda:self.observations(folder),"plain","log"),docs,
                     button("导出交接包",lambda:self.handover(folder,tuple(selected)),"plain","folder"),None))
        if m:
            c.addWidget(divider())
            v=self.conf.get("variant","bb")
            if v not in TYPES:v="bb"
            c.addLayout(row(label("预计补购","muted"),label(status["price"],"h3",True),None,button(
                  "看材料",lambda:self.engine_for(folder,0,3),"plain","box")))
            warning=m.budget.risk()
            if warning:c.addWidget(label(warning,"warn",True))
            c.addLayout(row(button("整机外观",lambda:self.engine_for(folder,0,0),"","home"),
                            button("接线总览",lambda:self.engine_for(folder,0,1),"","board"),
                            button("逐线装配",lambda:self.engine_for(folder,0,2),"","check"),
                            button("PCB 与原理图",lambda:self.engine_for(folder,3),"","code"),None))
        l.addWidget(status_card)
        if status["valid"]:
            from .challenge import current
            challenge=current(folder)
            self.challenge_button=button("独立复测",lambda:self.challenge(folder),"plain","wave")
            self.challenge_button.setToolTip("使用当前软件模型补测边界，不连接设备，不需要模型账号。")
            note=challenge.get("summary","可额外复测边界输入与异常条件。使用本机软件台架，不消耗模型额度。")
            l.addLayout(row(label(note,"problemText" if challenge.get("status")=="failed" else "tip",True),
                            self.challenge_button))
            data=read_json(folder/"build/simulation.json",{})
            card,ev=box("card",16,9)
            ev.addLayout(row(label("本次软件结果","section"),None,label("软件环境","quiet")))
            ev.addWidget(label(status["summary"],"ok",True))
            if data.get("frames"):
                controller=data["kind"]=="arm"
                ev.addWidget(graph(data["frames"],["输入 / V","输出 / V"] if data["kind"]=="dc" else ["时间 / ms","输出 / %"],
                       read_json(folder/"circuit.json") if controller else None))
                if data["kind"]=="dc":
                    ev.addWidget(label(f"空载 {data['no_load']:.5g} V   /   当前负载 {data['vout']:.5g} V   /   等效源电阻 {data['source_ohms']:.5g} Ω","muted",True))
                else:ev.addWidget(label("  →  ".join(f'{event["label"]} ({event["ms"]:.4g} ms)' for event in data["events"]),"muted",True))
                ev.addWidget(label(" · ".join(data["cases"]),"muted",True))
            elif data.get("kind")=="io":
                ev.addLayout(row(label("全部场景从复位启动。选择一组，查看输入、滤波和输出。","muted",True),
                              None,button("离线演示",lambda:self.offline_view(folder),"plain","folder")))
                cases=QComboBox()
                cases.setAccessibleName("选择要查看的场景")
                cases.setSizePolicy(QSizePolicy.Ignored,QSizePolicy.Fixed)
                cases.setMinimumWidth(150);cases.setMaxVisibleItems(14)
                query=QLineEdit();query.setPlaceholderText("搜索场景或编号");query.setClearButtonEnabled(True)
                query.setAccessibleName("搜索验证场景")
                query.setMaximumWidth(190)
                preview=label("","small",True)
                opener=button("查看场景回放",lambda:self.engine_for(folder,0,4,case=cases.currentData()),"primary","play")
                choices=[]
                for i,run in enumerate(data["runs"]):
                    prefix=f"{i+1:02}"
                    title=run["name"] if run["name"].startswith(prefix+" ") else prefix+"    "+run["name"]
                    choices.append((title,"    ·    ".join([f'{len(run["steps"])} 步',f'{len(run["frames"])/100:.2f} 秒',
                        f'{run["checks"]} 项断言', "从复位开始"])))
                def describe():
                    i=cases.currentData()
                    preview.setText(f"匹配 {cases.count()} 组    /    "+choices[i][1] if i is not None else "没有匹配的场景，清空搜索可查看全部。")
                    cases.setToolTip(cases.currentText());opener.setEnabled(i is not None)
                def filter_cases(value):
                    with QSignalBlocker(cases):
                        cases.clear()
                        for i,(title,_) in enumerate(choices):
                            if value.strip().casefold() in title.casefold():cases.addItem(title,i)
                    describe()
                cases.currentIndexChanged.connect(lambda _:describe())
                query.textChanged.connect(filter_cases);filter_cases("")
                query.returnPressed.connect(opener.click)
                line=row(query,cases,opener);line.setStretch(1,1)
                ev.addLayout(line);ev.addWidget(preview)
            elif data.get("kind")=="harness":
                ev.addWidget(label(f"标称 {data['mv']/1000:g} V  ·  已分配 {data['demand']} / {data['capacity']} mA  ·  {data['connected']} 对相通，{data['pairs']-data['connected']} 对隔离","h3",True))
                ev.addWidget(label("每个端点断开、任意两网短接均会改变通断矩阵。此项只验证无源转接板，未验证真实模块、电源或通信。","muted",True))
                ev.addLayout(row(button("查看故障与端点",lambda:self.view_faults(data),"","log"),None))
            elif data.get("drive"):
                drive=data["drive"]
                ev.addLayout(row(label(f'含障碍 {drive["clock_ms"]/1000:g} s    /    OLED {drive["display_frames"]} 帧    /    心跳 {drive["heartbeats"]} 次',"muted",True),
                      None,button("试车与回放",lambda:self.engine_for(folder,0,4),"","play")))
            else:ev.addWidget(label("  /  ".join(data.get("cases",[])),"muted",True))
            board=data.get("board",{})
            if board:ev.addWidget(label(board.get("description","")+"。待现场验证。","small",True))
            l.addWidget(card)
        plan,steps=box("card",17,10)
        steps.addLayout(row(label("阶段与通过条件","section"),None,button("查看决策",lambda:self.show_decision(status),"plain","log")))
        for i,(name,ok,inputs,result,condition) in enumerate(status["phases"],1):
            steps.addWidget(divider())
            steps.addLayout(row(label(f"{i:02}","number"),label(name,"h3"),label("已确认" if ok else "待核对","badge" if ok else "quiet"),None,
                     button("重跑" if i==5 else "查看",lambda index=i:self.open_phase(folder,index),"plain","arrow")))
            steps.addWidget(label("输入　"+inputs+"　　　通过条件　"+condition,"muted",True))
            steps.addWidget(label("成果　"+result,"ok" if ok else "muted",True))
        l.addWidget(plan)
        controls=row()
        if (folder/"circuit.json").exists():
            controls.addWidget(button("修改电路",lambda:self.revise(folder),"","code"))
        controls.addStretch()
        controls.addWidget(button("打开文件夹",lambda:open_path(folder),"plain","folder"))
        l.addLayout(controls);l.addStretch()

    def view_faults(self,data):
        from PySide6.QtWidgets import QTableWidget,QTableWidgetItem,QAbstractItemView,QHeaderView
        dlg=QDialog(self);dlg.setWindowTitle("通断故障模拟")
        dlg.resize(min(self.width()-60,776),min(self.height()-60,620))
        l=QVBoxLayout(dlg)
        l.addWidget(label("一次注入一个故障","title"))
        l.addWidget(label("假设各模块未接电，按断开的单个端点或短接的两条网络，统计与正常情况不同的端点对。","muted",True))
        t=QTableWidget(len(data["faults"]),4)
        t.setEditTriggers(QAbstractItemView.NoEditTriggers)
        t.setHorizontalHeaderLabels(["模拟故障","引脚或网络","相关网络","变化的端点对数"])
        t.horizontalHeader().setSectionResizeMode(QHeaderView.Stretch)
        for i,(fault,name,count) in enumerate(data["faults"]):
            for j,v in enumerate((fault,name.upper(),data["connections"].get(name,name),str(count))):
                item=QTableWidgetItem(v);item.setTextAlignment(Qt.AlignCenter);t.setItem(i,j,item)
        l.addWidget(t);l.addLayout(row(None,button("返回",dlg.accept,"primary")))
        dlg.exec();dlg.deleteLater()

    def offline_view(self,folder):
        try:
            from .io_report import export_report
            dest=export_report(folder)
        except Exception as error:
            self.interrupted(error);return
        self.banner_message("离线演示已导出，含项目名称、场景、图纸和目录估价，分享前请检查。"+str(dest),True)
        open_path(dest)

    def source_files(self,folder):
        from .editor import WorkspaceEditor
        try:
            dialog=WorkspaceEditor(self,folder)
            dialog.exec()
            if dialog.saved:self.detail(folder)
            dialog.deleteLater()
        except Exception as error:self.interrupted(error)

    def open_phase(self,folder,i):
        if i==1:return self.show_decision(overview(folder))
        if i==6:return self.observations(folder)
        if i==5:return self.verify(folder)
        if i==2:return self.engine_for(folder,4)
        if i==3:return self.engine_for(folder,3)
        return self.source_files(folder)

    def revise(self,folder):
        try:self.edit_circuit(read_json(folder/"circuit.json"),folder)
        except Exception as e:self.interrupted(e)

    def show_decision(self,status):
        entry=status["decision"]
        if not entry:
            return self.banner_message("此工程未附方案选择记录。目标为 "+status["info"].get("goal","未填写"))
        details=entry.get("brief",{})
        dialog=QDialog(self);dialog.setWindowTitle("选择依据");dialog.resize(660,420)
        l=QVBoxLayout(dialog)
        l.addWidget(label(entry["chosen"]["name"],"section",True))
        for k,t in FIELDS.items():
            l.addWidget(label(t+"　"+details.get(k,"未登记"),"deskText",True))
        for k in ("detail","risk","estimate"):
            if k in entry["chosen"]:l.addWidget(label(entry["chosen"][k],"muted",True))
        l.addStretch();l.addLayout(row(None,button("返回",dialog.accept,"primary")))
        dialog.exec()

    def observations(self,folder):
        from . import field
        d=QDialog(self);d.resize(810,650);d.setWindowTitle("现场记录")
        l=QVBoxLayout(d)
        l.addWidget(label("现场核对与待办","section"))
        l.addWidget(label("先按实际版型逐线装配。导出空表后只填实测值，保留 UTF-8 CSV 格式。记录条件和结论，核对后由现场操作者确认。","muted",True))
        variant=QComboBox()
        for k,t in TYPES.items():variant.addItem(t,k)
        history=QPlainTextEdit();history.setReadOnly(True)
        info=label("","problemText",True)
        sign=QCheckBox("我是现场操作者，已核实当前版本、版型、实测表和项目运行效果")
        sign.setEnabled(False)
        imported=[]
        def blank():
            try:
                path=field.template(folder);open_path(path.parent)
                info.setText("已导出空表   "+path.name)
            except Exception as err:info.setText(str(err))
        def compare():
            path,_=QFileDialog.getOpenFileName(d,"导入实测表","","UTF-8 CSV (*.csv)")
            if not path:return
            sign.setChecked(False);sign.setEnabled(False);imported.clear()
            try:
                data=field.compare_file(folder,path)
                imported.append(data)
                history.setPlainText(field.describe(data))
                info.setText("请填写仪器、测量条件和异常处理。")
                sign.setEnabled(data["accepted"])
            except Exception as err:info.setText(str(err))
        l.addLayout(row(label("装配版型","h3"),variant,None,
                    button("导出实测空表",blank,"plain","folder"),button("导入并比对",compare,"","check")))
        profile=read_json(folder/"project.json",{}).get("kind")
        help_text={"controller":"D1 记 1、D2 记 2、D3 记 4，按二进制相加。如 D1、D3 同亮填 5。延时按 ±10% 或一拍取较大值。",
                   "passive":"测量到达阶跃幅值 63.2% 所需的时间。教学判据为标称时间常数的 ±10%，请核实实际公差。",
                   "agv":"请先完成指南中的十个现场检查项，确认是封闭场地。","tag":"按实物识别结果填写。每项通过填 1，否则填 0。"}.get(
                        profile,"可用 checks.json 定义量化条件。没有自动仿真夹具的工程只保留人工记录。")
        if read_json(folder/"circuit.json",{}).get("type")=="divider":help_text="教学判据为输入 ±1%、输出 ±5%。核对表笔插孔与直流电压档，计算假设电表输入阻抗无限大。"
        if read_json(folder/"circuit.json",{}).get("type")=="harness":help_text="所有模块与电源拔下，逐点核对裸板的同网通断、异网隔离。模块通信和电源另行验证。"
        hardware=read_json(folder/"project.json",{}).get("board","f103")
        if hardware in BOARDS and not BOARDS[hardware].legacy:
            result=read_json(folder/"build/result.json",{})
            help_text=("实际板型和版本请逐一核对，外部写入、校验和重启测试由操作者据实填写，"
                       "记录中说明工具、文件与实测条件。工作台没有自动读取该板，回放不能充当现场结果。"
                       "当前 BIN 指纹  "+result.get("sha256","尚未编译")[:12])
            sign.setText("我是现场操作者，已核实交付文件、外部写入校验、重启、实际装配与运行效果")
        l.addWidget(label(help_text,"muted",True))
        entries=read_json(folder/"data/observations.json",[])
        texts=[v["at"][:8]+"    ·    "+v["text"] for v in entries]
        for item in read_json(folder/"data/field-results.json",[]):
            texts.append(item["at"][:8]+"    "+TYPES[item["variant"]]+"    "+("操作者已确认" if item["confirmed"] else "对比记录")+"\n"+item["note"]+"\n"+field.describe(item))
        history.setPlainText("\n\n".join(sorted(texts,reverse=True)) or "暂无人工记录。")
        l.addWidget(history)
        note=QPlainTextEdit();note.setPlaceholderText("例如，核对供电和板型、写入校验、输入条件、预期、实测值、异常与下一步。")
        note.setMaximumHeight(99);l.addWidget(note);l.addWidget(sign);l.addWidget(info)
        variant.currentIndexChanged.connect(lambda:sign.setChecked(False))
        def commit():
            try:
                if imported:field.record(folder,imported[0],variant.currentData(),note.toPlainText(),sign.isChecked())
                else:observe(folder,note.toPlainText())
            except (ValueError,OSError) as e:return info.setText(str(e))
            d.accept();self.detail(folder)
        l.addLayout(row(button("关闭",d.reject),None,button("保存记录",commit,"primary")))
        d.exec()

    def verify(self,folder):
        if self.team_busy(folder):return self.team_page(folder)
        def done(_):
            self.detail(folder)
        def fail(msg):
            self.detail(folder)
            if not (folder/"build/workflow.json").exists():self.interrupted(msg)
        self.run("正在核对项目…",lambda:run_pipeline(folder,self.progress),done,fail)

    def challenge(self,folder):
        if self.team_busy(folder):return self.team_page(folder)
        from .challenge import run
        def done(value):
            self.detail(folder)
            self.banner_message(value["summary"],True)
        def failed(msg):
            self.detail(folder)
            self.interrupted(msg)
        self.run("独立复测中，正在核对当前源码、固件与模拟输入…",lambda:run(folder),done,failed)

    def handover(self,folder,notes=()):
        if self.team_busy(folder):return self.team_page(folder)
        def success(path):
            self.banner_message("已回读校验交接包。外发前请检查说明、源码、价格和设计许可。\n"+str(path),True)
            open_path(path.parent)
        self.run("整理交接资料并核对文件摘要…",lambda:export(folder,notes),success)

    def environment(self):
        if self.working:return
        l=self.page("environment","实验空间    /    环境检查")
        l.addLayout(row(label("安装与环境检查","pageHeading"),None,button("主控与工具",lambda:open_boards(self),"primary","board"),
                        button("重新检测",self.environment,"","refresh")))
        l.addWidget(label("基础功能无需账号。此处检查程序和依赖，不连接目标板、不请求摄像头权限，也不烧录。","deck",True))
        frame,q=box("card",17,9)
        q.addWidget(label("缺组件时如何继续","section"))
        q.addWidget(label("主控与工具可筛选板卡、检查工具链并编译临时固件，在实际目标指令集上跑自检。","tip",True))
        q.addWidget(label("在工作台目录运行 install.cmd full 补齐实验组件。工具链或账号按需配置，重启后回到项目点「重跑验证」。","muted",True))
        q.addLayout(row(button("复制安装命令",lambda:self.copy_install(),"","code"),
                        button("安装指南",lambda:self.handbook("docs/INSTALL.md"),"plain","log"),None,
                        button("打开程序目录",lambda:open_path(BASE),"plain","folder")))
        l.addWidget(frame)
        def done(entries):
            self.envrows=entries
            for req,heading in ((True,"必装与运行条件"),(False,"设备与可选工具")):
                card,col=box("card",16,9)
                col.addWidget(label(heading,"section"))
                for e in entries:
                    if e["required"]!=req:continue
                    col.addWidget(divider())
                    state=e["status"]
                    name=label(e["name"],"h3")
                    name.setFixedWidth(142)
                    col.addLayout(row(name,label({"found":"发现程序","ready":"可用","missing":"待配置" if req else "可选 · 缺少","other":"未验证"}[state],
                                "badge" if state=="ready" else "warn" if state!="found" else "quiet"),label(e["detail"],"muted",True)))
                    if e["fix"]:col.addWidget(label(e["fix"],"tip",True))
                l.addWidget(card)
            l.addStretch()
        self.run("检查依赖与本机命令版本…",lambda:inspect_runtime(True),done)

    def handbook(self,start):
        from .manualview import Handbook
        dialog=Handbook(self,start)
        dialog.exec();dialog.deleteLater()

    def copy_agent_install(self):
        try:
            text=(BASE/"docs/INSTALL_AGENT.md").read_text(encoding="utf-8-sig")
            _,opening,body=text.partition("```text\n")
            prompt,closing,_=body.partition("\n```")
            if not (opening and closing and prompt.strip()):
                raise ValueError("未找到完整提示词")
        except (ValueError,OSError):
            self.banner_message("安装提示词缺失或损坏。请从完整源码包恢复 docs/INSTALL_AGENT.md 后重试。")
            return
        QApplication.clipboard().setText(prompt)
        self.banner_message("已复制便携安装提示词。请交给打开目标源码目录的本地 Agent。",True)

    def copy_install(self):
        QApplication.clipboard().setText("Set-Location -LiteralPath '"+str(BASE).replace("'","''")+"'\n.\\install.cmd full")
        self.banner_message("已复制 PowerShell 命令。它只在此程序目录安装实验组件。",True)

    def help_page(self):
        l=self.page("guide","实验空间    /    使用指南")
        l.addWidget(self.heading("GETTING STARTED","从一道题到一台设备"))
        l.addLayout(row(button("完整操作手册",lambda:self.handbook("docs/USAGE.md"),"plain","log"),
                        button("复制安装提示词",self.copy_agent_install,"plain","robot"),None))
        for name,body,action,caption in [
            ("01    首次打开","先试离线 RC 题。绿色结果可复算，曲线能用鼠标或方向键查看。登录 Codex 后，可用自然语言继续讨论。",self.new_chat,"新对话"),
            ("02    选择设计方向","描述目标、器材、预算与难度。选定方向后才会创建工程。未覆盖的项目可在工程对话中按模块实现并注明未验证部分。",self.projects,"项目库"),
            ("03    找到每一根线","从项目进度打开工作区，切换面包板或 PCB。点器件看用途，点网络查端点，逐线勾选。F11 专注，Ctrl+J 展开工程对话。",self.projects,"查看项目"),
            ("04    失败后继续","先看失败阶段与处理提示。改电路可保留旧版，修改固件后重跑验证。只有直接请求、确认目标并执行写入才会操作芯片。",self.environment,"检查环境"),
            ("05    整理交接","导出前先重跑软件验证。交接包含代码与项目说明，默认不带聊天、相机照片和原始芯片备份。",lambda:self.handbook("README.md"),"阅读文档")]:
            card,c=box("card",17,10)
            c.addLayout(row(label(name,"section"),None,button(caption,action,"plain","arrow")))
            c.addWidget(label(body,"deskText",True));l.addWidget(card)
        l.addStretch()

    def engine_for(self,folder,tab=0,page=None,chat=False,*,develop=False,case=None):
        if self.working:return
        if self.team_busy(folder):return self.team_page(folder)
        if read_json(folder/"project.json",{}).get("kind")=="forge":return self.detail(folder)
        from .app import Window
        if self.engine and not self.leave_engine():return
        if not (folder/"project.json").exists():return self.banner_message("项目已移动，原文件夹未找到。")
        try:
            self.active=folder
            self.engine=Window(autoconnect=False,hub=self,selected=folder.name)
            self.engine.setWindowFlags(Qt.Widget)
            self.engine.setMinimumSize(960,590)
            self.book.addWidget(self.engine)
            self.book.setCurrentWidget(self.engine)
            self.engine.tab(tab)
            if page is not None and self.engine.studio:self.engine.studio.page(page)
            if case is not None and self.engine.studio:
                replay=self.engine.studio.replay
                if replay and 0<=case<len(replay.runs):replay.cases.setCurrentIndex(case)
            if chat:
                decision=read_json(folder/"decision.json",{})
                brief=decision.get("brief",{})
                text="请核对当前工程，列出还缺哪些证据，完成你能自动验证的部分。"
                if self.engine.ws.info.get("kind") in ("generic","study"):
                    text="按已选方案继续本项目，先读取 decision.json 和项目文件，完成你能执行的选型、接线、材料表、软件和检查。明确待验证部分。"
                if self.engine.ws.info.get("kind")=="generic":
                    text=("请按选定方向继续开发。先核对 decision.json 和项目现有文件，保持目标和器材约束。"
                          "完成选型、两版接线与预算、程序、正常和异常场景、软件验证。自行排错复测，写好使用说明.md，"
                          "说明操作、项目状态、边界和待实测项。不要操作硬件、采购或发布。")
                self.engine.ask(text)
            if self.bot or chat:
                if develop and chat:
                    win=self.engine
                    model=self.models.currentText()
                    def start():
                        if (self.engine is win and not win.closing and win.ws.path==folder and
                                win.entry.toPlainText()==text and not win.attached and not win.net.isChecked()):
                            if model and win.models.findText(model)<0:
                                win.note("模型已变化，请选择可用模型再发送。")
                                return
                            if model:win.models.setCurrentText(model)
                            win.submit()
                    win.connect_bot(after=start)
                else:self.engine.connect_bot()
        except Exception as e:
            self.book.setCurrentIndex(0)
            self.interrupted(e)

    def leave_engine(self,show_detail=False):
        if not self.engine:return True
        if self.engine.busy or self.engine.streaming:
            self.engine.note("请先完成或停止正在运行的对话。")
            return False
        win=self.engine;folder=win.ws.path
        self.book.setCurrentIndex(0)
        win.close()
        self.book.removeWidget(win);win.deleteLater();self.engine=None
        if show_detail:self.detail(folder)
        return True

    def closeEvent(self,event):
        if self.working or not self.leave_engine():
            event.ignore()
            return
        if self.team_busy():
            self.team_exit=True
            self.team_job.interrupt()
            self.banner_message("正在安全暂停后台协作，保留断点后自动关闭。")
            event.ignore()
            return
        self.closing=True
        if self.bot:self.bot.close()
        event.accept()
