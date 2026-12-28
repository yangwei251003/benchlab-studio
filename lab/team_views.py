"""Project-bound, read-only previews of signed artifacts while other jobs still run."""
from __future__ import annotations

from PySide6.QtCore import Qt,QSignalBlocker
from PySide6.QtWidgets import (QDialog,QTabWidget,QWidget,QPlainTextEdit,QVBoxLayout,QListWidget,
    QComboBox,QTableWidget,QTableWidgetItem,QHeaderView,QAbstractItemView,QSizePolicy,QStackedWidget,QScrollArea)

from .style import label,button,box,row
from .assembly import Model, TYPES, cost, ident
from .canvas import Exterior
from .diagram import Topology,AssemblyCanvas
from .studio import zoom_controls
from .editor import Syntax
from .team_project import blueprint,guide
from .team_store import SECTIONS,artifact
from .observer import clock


def reader(text,code=False):
    w=QPlainTextEdit()
    w.setReadOnly(True)
    w.setPlainText(text)
    if code:
        w.setLineWrapMode(QPlainTextEdit.NoWrap)
        w.setStyleSheet('QPlainTextEdit{background:#f5faf8;color:#193651;font:15px "Consolas";padding:11px;}')
        w.highlighter=Syntax(w.document())
    else:w.setStyleSheet('QPlainTextEdit{background:white;color:#213d3d;font-size:15px;padding:13px;border-radius:8px;}')
    return w


def table(fields,stretch=0):
    t=QTableWidget(0,len(fields))
    t.setHorizontalHeaderLabels(fields)
    t.setAlternatingRowColors(True)
    t.setSelectionBehavior(QAbstractItemView.SelectRows)
    t.setEditTriggers(QAbstractItemView.NoEditTriggers)
    t.setSelectionMode(QAbstractItemView.SingleSelection)
    t.setStyleSheet("QTableWidget{background:white;alternate-background-color:#f2f8f6;gridline-color:#e4ece9;"
                    "font-size:13px;border:1px solid #dce6e2;}QHeaderView::section{padding:6px;"
                    "background:#e7f2ee;font-weight:600;border:1px solid #deebe4;}")
    t.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeToContents)
    t.horizontalHeader().setSectionResizeMode(stretch,QHeaderView.Stretch)
    t.verticalHeader().setDefaultSectionSize(38)
    return t


def fill(t,rows):
    t.setRowCount(0)
    for i,cols in enumerate(rows):
        t.insertRow(i)
        for j,value in enumerate(cols):
            item=QTableWidgetItem(str(value));item.setToolTip(str(value))
            t.setItem(i,j,item)
    t.resizeRowsToContents()


def wiring_view(m):
    widget=QWidget()
    l=QVBoxLayout(widget)
    v=QComboBox();v.addItems([s+"版" for s in TYPES.values()])
    modes=QComboBox();modes.addItems(["整机外观","载板近看","接线总览","全部引脚","板上孔位"])
    widget.variant=v;widget.modes=modes
    body=QStackedWidget()
    zoom=QStackedWidget()
    zoom.setFixedWidth(154)
    tip=label("点部件或连线查看角色和引脚。滚轮缩放，拖动平移。","muted",True)
    l.addLayout(row(v,modes,tip,zoom))
    face=Exterior(m)
    topo=Topology(m)
    pads=AssemblyCanvas(m)
    canvas=(face,topo,pads)
    for view in canvas:
        w=QWidget()
        w.setLayout(zoom_controls(view))
        zoom.addWidget(w)
        body.addWidget(view)
    holder,r=box("flat",9,7)
    holder.setFixedWidth(252)
    description=label("","h3",True)
    desc=label("","muted",True)
    matches=QListWidget()
    matches.setWordWrap(True);matches.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
    matches.setObjectName("choices")
    r.addWidget(description);r.addWidget(desc);r.addWidget(matches,1)
    l.addLayout(row(body,holder),1)
    selection=["mod","host"]
    def content(kind,key):
        variant=list(TYPES)[v.currentIndex()]
        if kind=="step":
            if key is None or key not in m.active(variant):return
            net=m.lines[key]["net"]
            content("net",net)
            pads.display(key)
            desc.setText(m.desc(key,variant,True)+"\n"+m.lines[key]["tip"])
            return
        if kind not in ("mod","net"):return
        if kind=="mod" and key not in m.modules:return
        selection[:]=[kind,key]
        face.selected=topo.module=key if kind=="mod" else ""
        pads.selected=None
        pads.net=topo.net=key if kind=="net" else ""
        if kind=="mod":
            info=m.modules[key];ids=m.by_module.get(key,[])
            description.setText(info["label"]+"  /  "+key)
            desc.setText(info["role"]+"\n"+info["pins"])
        else:
            ids=m.by_net.get(key,[])
            description.setText("网络   "+key)
            desc.setText("点连接项定位对应的孔位或焊盘。")
        matches.clear()
        for i in m.active(variant):
            if i in ids:
                matches.addItem(m.desc(i,variant,True))
                matches.item(matches.count()-1).setData(Qt.UserRole,i)
        for view in canvas:view.update()
    def change(*_):
        idx=modes.currentIndex()
        for view in canvas:view.v=list(TYPES)[v.currentIndex()]
        face.angle="hero" if idx==0 else "detail"
        face.load()
        topo.use("nets" if idx==3 else "map")
        view=0 if idx<2 else 1 if idx<4 else 2
        body.setCurrentIndex(view)
        zoom.setCurrentIndex(view)
        canvas[view].fit()
        content(*selection)
    def locate(item):
        step=item.data(Qt.UserRole)
        modes.setCurrentIndex(4)
        content("step",step)
    for view in canvas:view.tapped.connect(content)
    matches.itemClicked.connect(locate)
    modes.currentIndexChanged.connect(change)
    v.currentIndexChanged.connect(change)
    change()
    return widget


def prices(m):
    page=QWidget();l=QVBoxLayout(page)
    select=QComboBox();select.addItems(list(TYPES.values()))
    total=label("","h3",True)
    l.addLayout(row(select,total))
    warning=label("","warn",True);l.addWidget(warning)
    data=table(["名称","规格","数量","单价区间","小计","备料"],1)
    l.addWidget(data,1)
    note=label("","muted",True)
    l.addWidget(note)
    def show(i):
        key=list(TYPES)[i]
        b=m.budget
        total.setText("全套 "+cost(b.total(key,False))+"　 /　 补购 "+cost(b.total(key))+"　 ·　 估价，实物和报价需复核")
        alert=b.risk(key)
        warning.setText(alert);warning.setVisible(bool(alert))
        rows=b.rows(key)
        fill(data,[[r["item"],r["spec"],r["qty"],cost(b.unit(r)),cost(b.subtotal([r])),
                    "待核复用" if b.stock(r) else "待购"] for r in rows])
        note.setText("点选材料查看核对事项。")
    def explain(i,*_):
        if i<0:return
        items=m.budget.rows(list(TYPES)[select.currentIndex()])
        if i<len(items):
            r=items[i]
            note.setText(ident(r)+"　"+r.get("note",""))
    data.currentCellChanged.connect(explain);select.currentIndexChanged.connect(show)
    show(0)
    return page


def cases(payload):
    page=QWidget();l=QVBoxLayout(page)
    menu=QComboBox()
    menu.addItems([c["name"] for c in payload["cases"]])
    title=label("","h3",True)
    l.addLayout(row(menu,title))
    view=table(["时段 / ms","输入","原码","断言"],3)
    l.addWidget(view,1)
    l.addWidget(label("左闭右开。默认核对最后一拍。逐帧项在整个时段都应成立。原码列中 — 表示未接采集板。","muted",True))
    def fmt(w):
        keys=dict(state="状态",value="数值",leds="点亮",online="显示应答",text="显示含",servo="脉宽")
        return "　".join("逐帧 ["+fmt(v)+"]" if k=="always" else keys[k]+" "+(str(v) if v!="" else "无") for k,v in w.items())
    def show(i):
        c=payload["cases"][i]
        title.setText("规则 "+" · ".join(map(str,payload["covers"][i]))+("　/　OLED 断线" if c.get("offline") else "")+
                      ("　/　时钟跳变 "+str(c["skips"])+" ms" if c.get("skips") else ""))
        rows=[];t=0
        for ms,inp,want,*adc in c["steps"]:
            rows.append([f"{t} – {t+ms}",inp or "释放",("无样本" if adc[0] is None else adc[0]) if adc else "—",fmt(want) or "过渡"])
            t+=ms
        fill(view,rows)
    menu.currentIndexChanged.connect(show)
    show(0)
    return page


def rig(payload):
    page=QWidget();l=QVBoxLayout(page)
    l.addWidget(label(f"{payload.get('processor','ARM')}　{payload['ticks']} 帧　 /　 {payload['assertions']} 项行为断言　 /　 {payload['samples']} 笔采样数据","h2"))
    t=table(["来源","名称","结果","帧数","断言","轨迹摘要"],1)
    l.addWidget(t,1)
    rows=[]
    for key,name in (("original","原验收"),("guard","抗扰对照"),("qa","功能"),("stress","压力"),("auto","自动守卫")):
        for item in payload["groups"].get(key,[]):
            rows.append([name,item["name"],"通过" if item["status"]=="pass" else "异常",item.get("ticks","—"),
                         item.get("checks",0) or "—",item.get("trace","")])
    fill(t,rows)
    l.addWidget(label("自动守卫核对心跳、输入滤波、输出范围、寄存器及复位重放的一致性。与业务断言分开统计。","muted",True))
    return page


class Criteria(QDialog):
    """A read-only copy of the independent survey, available before the team settles on a design."""
    def __init__(self,parent,data):
        super().__init__(parent)
        self.setAttribute(Qt.WA_DeleteOnClose)
        self.setWindowTitle("协作工坊   /   验收目标")
        self.resize(780,614)
        outer=QVBoxLayout(self)
        outer.setContentsMargins(22,20,22,20)
        outer.setSpacing(12)
        self.state=label("","badge")
        outer.addLayout(row(label("独立验收目标","section"),self.state,None,button("关闭",self.close,"plain")))
        self.scope=scope=data["scope"]
        self.detail=label("","muted",True)
        outer.addWidget(self.detail)
        scroll=QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QScrollArea.NoFrame)
        pane,body=box("landing",2,9)
        self.goals=[]
        for i,(title,expect) in enumerate(scope["criteria"],1):
            panel,card=box("card",14,7)
            card.addLayout(row(label(f"{i:02}","badge"),label(title,"h3",True),None))
            description=label(expect,"deskText",True)
            description.setTextInteractionFlags(Qt.TextSelectableByMouse)
            card.addWidget(description)
            self.goals.append(description)
            body.addWidget(panel)
        body.addStretch()
        scroll.setWidget(pane)
        outer.addWidget(scroll,1)
        policy={"sample":"采样信号","contact":"数字输入","none":"按功能约定"}
        outer.addWidget(label("扰动复测   /   "+policy.get(scope["policy"],"待核对")+"\n"+scope["reason"],"tip",True))
        self.follow(data)

    def follow(self,data):
        if data.get("scope")!=self.scope:
            status,detail="先前版本","验收目标已变更。重新打开查看最新目标。"
        elif data.get("cards",{}).get("plan",{}).get("approved"):
            status,detail="已纳入设计","主理人已读过这份独立清单。打开设计与接线可看具体判定约定，测试结果见台架记录和验收报告。"
        else:
            status,detail="草案 · 待主理人审核","米粒先根据需求列出这些可观察的效果。设计仍在核对，这份清单暂不计入已审成果。"
        self.state.setText(status)
        self.detail.setText(detail+"  目标本身不代表通过。")


class Viewer(QDialog):
    def __init__(self,parent,folder,key,card,*,historical=False,rechecked=False):
        super().__init__(parent)
        self.setAttribute(Qt.WA_DeleteOnClose)
        self.setWindowFlags(self.windowFlags()|Qt.WindowMaximizeButtonHint)
        self.setWindowTitle("阶段快照   /   "+SECTIONS[key]+"   ·   r"+str(card["rev"]))
        self.setStyleSheet("QTabWidget::pane{background:#f4f8f7;border:1px solid #dde8e4;border-radius:8px;}"
                           "QTabBar::tab{background:#e9f0ed;color:#35554c;min-width:90px;padding:9px;"
                           "border-top-left-radius:8px;border-top-right-radius:8px;margin-right:3px;}"
                           "QTabBar::tab:selected{color:white;background:#167460;font-weight:600;}"
                           "QTabWidget > QStackedWidget{background:#f4f8f7;}"
                           "QTableCornerButton::section{background:#e7f2ee;border:0;}")
        self.resize(1152,755)
        data=artifact(folder,card)
        l=QVBoxLayout(self)
        l.setContentsMargins(20,16,20,16);l.setSpacing(12)
        self.key=key
        self.version=(card["sha"],card["rev"])
        self.historical=historical
        self.stamp=label(clock(card["when"])+f"   /   r{card['rev']}   主理人已审","badge")
        self.notice=label("历史快照 · 验证状态见项目进度" if historical else
                          "原版审签 · 本版同一固件已复测 · 现场待验" if rechecked else "只读快照 · 现场待验","quiet")
        l.addLayout(row(label(SECTIONS[key],"section"),self.stamp,self.notice,None,button("关闭",self.close,"plain")))
        tabs=self.tabs=QTabWidget()
        l.addWidget(tabs,1)
        if (folder/"forge.json").is_file():
            from .forge_ui import show_stage
            show_stage(tabs,folder,key,data,historical)
            return
        if key=="plan":
            m=Model(folder) if not historical else None
            if m and m.report()["wiring_id"]==data["network"]["wiring_id"]:
                tabs.addTab(wiring_view(m),"整机与接线")
                tabs.addTab(prices(m),"两版预算")
            tabs.addTab(reader(blueprint(data)),"接口约定")
        if key=="code":tabs.addTab(reader(data["source"],True),"firmware / logic.c")
        if key in ("qa","stress"):tabs.addTab(cases(data),"步骤与预期")
        if key=="docs":tabs.addTab(reader(guide(data)),"操作指南")
        if key=="rig":tabs.addTab(rig(data),"台架实跑")
        if key=="final":tabs.addTab(reader(data["report"]),"验收记录")
        note=label(card["reason"],"tip",True)
        note.setMaximumHeight(102);note.setToolTip(card["reason"])
        l.addWidget(note)

    def follow(self,data):
        """Keep the reader's place but stop displaying a stale approval after a return."""
        card=data.get("cards",{}).get(self.key,{})
        if self.historical:return
        if (card.get("sha"),card.get("rev"))==self.version and card.get("approved"):return
        self.historical=True
        self.stamp.setText("先前版本   /   r"+str(self.version[1]))
        self.notice.setText("已有更新，重新打开可看最新成果" if card.get("approved") else "本版已退回，暂不作为交付依据")
        self.notice.setStyleSheet("color:#97400c;background:#fff1dc;padding:6px 10px;border-radius:6px;")
