"""Project room and reusable hardware library. No physical device operations."""
from __future__ import annotations

import json
from pathlib import Path
import threading

from PySide6.QtCore import Qt,QRectF,QPointF
from PySide6.QtGui import QColor,QPainter,QPen,QPainterPath,QLinearGradient,QFont
from PySide6.QtWidgets import QWidget,QComboBox,QLineEdit,QDialog,QVBoxLayout,QTabWidget,QSizePolicy,QGridLayout,QFileDialog
from .style import label,mark,button,box,row,open_path,external
from .team_views import reader,table,fill
from .team_store import state_for
from . import forge_store as store


class Banner(QWidget):
    """Draw a vector motif. Entirely local, independent of the submitted hardware."""
    def __init__(self,title,subtitle,tag="HARDWARE    /    LIBRARY"):
        super().__init__()
        self.title,self.caption,self.tag=title,subtitle,tag
        self.setFixedHeight(144)
        self.setAccessibleName(title+" "+subtitle)
        self.setMinimumWidth(300)

    def paintEvent(self,event):
        p=QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        w,h=self.width(),self.height()
        g=QLinearGradient(0,h,w,0)
        for pos,color in ((0,"#10383a"),(.63,"#10504e"),(1,"#126565")):
            g.setColorAt(pos,QColor(color))
        p.setBrush(g);p.setPen(Qt.NoPen)
        p.drawRoundedRect(QRectF(0,0,w,h),16,16)
        if w>525:
            p.save();p.translate(w-104,h/2)
            p.setPen(QPen(QColor("#32736b"),1.5))
            for i in range(-8,8):
                for j in range(-4,5):
                    p.drawPoint(QPointF(i*17,j*16))
            for orient in (1,-1):
                for j in range(-2,3):
                    p.setPen(QPen(QColor("#46ecb7" if abs(j)==1 else "#469184"),1.5))
                    path=QPainterPath(QPointF(orient*32,j*10))
                    path.lineTo(orient*(43+abs(j)*4),j*10)
                    path.lineTo(orient*(54+abs(j)*7),j*21)
                    path.lineTo(orient*83,j*21);p.setBrush(Qt.NoBrush)
                    p.drawPath(path);p.drawEllipse(QPointF(orient*83,j*21),3,3)
                for i in range(-3,4):
                    p.setPen(QPen(QColor("#bde9ce"),4))
                    p.drawLine(QPointF(orient*28,i*7),QPointF(orient*36,i*7))
                    p.drawLine(QPointF(i*7,orient*28),QPointF(i*7,orient*36))
            p.setPen(QPen(QColor("#7dd9bd"),1.7));p.setBrush(QColor("#102c37"))
            p.drawRoundedRect(QRectF(-29,-29,58,58),7,7)
            p.setPen(Qt.NoPen);p.setBrush(QColor("#a6ebd2"))
            p.drawEllipse(QPointF(-20,-20),2,2)
            p.setPen(QColor("#65e1bd")); f=QFont("Consolas"); f.setPixelSize(18); f.setBold(True);p.setFont(f)
            p.drawText(QRectF(-23,-18,46,36),Qt.AlignCenter,"I/O")
            p.restore()
        room=w-(229 if w>525 else 54)
        for msg,y,sz,fg in ((self.tag,32,12,"#77e6bd"),(self.title,76,26,"#f7feff"),(self.caption,113,14,"#d7f2ed")):
            f=QFont("Microsoft YaHei UI" if y!=32 else "Consolas")
            f.setPixelSize(sz);f.setBold(y!=113)
            p.setFont(f);p.setPen(QColor(fg))
            p.drawText(25,y,p.fontMetrics().elidedText(msg,Qt.ElideRight,room))
        p.end()


def doc_reader(item):
    lines=[item["summary"],""]
    for n,loc in enumerate(item["facts"],1):
        lines+=[f'{n:02d}    {loc["fact"]}',f'        第 {loc["page"]} 页   ·   {loc["id"]}',
                "        “"+loc["anchor"]+"”",""]
    return reader("\n".join(lines))


def pins_reader(pins):
    entries=[]
    for key,name in (("problems","冲突"),("pending","待核实"),("verified","已对照")):
        if pins[key]:
            entries.append(name+"\n"+"\n".join("• "+msg for msg in pins[key]))
    return reader("\n\n".join(entries+["依据为板级定义与应用总线调用。接线、电压和波形仍需实测。"]))


def report_reader(results):
    t=table(["场景","时长 / ms","步长","断言","静默反例","结果"])
    fill(t,[(x["name"],f'{x["duration"]:,}',x["step"],x["checks"],
             "检出" if x["detects_silence"] else "未检出",x.get("error") or "通过") for x in results["cases"]])
    return t


def show_stage(tabs,folder,key,data,historical=False):
    if key=="plan":
        plan=data["contract"]
        container,layout=box("card",10,9)
        cost=plan["pricing"]
        layout.addLayout(row(label(f"{cost['nets']} 个网络  ·  面包板 ¥{cost['bb']:,.2f}  /  PCB ¥{cost['pcb']:,.2f}","ok"),None,
                             button("打开交互接线图",lambda:open_wiring(folder,plan["wiring"]),"primary","board")))
        t=table(["网络","类别","工作电平","起点","连接"],4)
        fill(t,[(n["name"],n["type"],str(n["volts"])+" V",n["from"],"、".join(n["to"])) for n in plan["wiring"]["nets"]])
        layout.addWidget(t)
        tabs.addTab(container,"接线与预算")
        if data.get("pins"):
            tabs.addTab(pins_reader(data["pins"]),"引脚核对")
        tabs.addTab(reader(plan["design"]+"\n\n"+plan["behavior"]+"\n\n"+"\n".join("• "+s for s in plan["requirements"])),"设计约定")
        for k,record in data["source"].items():
            tabs.addTab(doc_reader(record),k+" 依据")
    elif key=="code":
        tabs.addTab(reader(data["app"],True),"主程序")
        for k,s in data["drivers"].items():
            tabs.addTab(reader(s,True),k+" 驱动")
    elif key in ("qa","stress"):
        tabs.addTab(report_reader(data["results"]),"场景与断言")
        tabs.addTab(reader(data["source"],True),"独立模型")
    elif key=="docs":
        tabs.addTab(reader(data["text"]),"装配与排错")
    elif key=="rig":
        for k,n in [("qa","功能"),("stress","压力")]:
            tabs.addTab(report_reader(data[k]),n+"回放")
        if data.get("pins"):
            tabs.addTab(pins_reader(data["pins"]),"引脚核对")
        tabs.addTab(reader(json.dumps(data,indent=2,ensure_ascii=False)),"证据")
    elif key=="final":
        review=data["review"]
        tabs.addTab(reader(review["assessment"]+"\n\n"+"\n".join("• "+v for v in review["findings"])+
                            "\n\n现场待验\n\n"+"\n".join("• "+v for v in review["field"])+
                            "\n\nBIN  SHA-256\n"+data["sha256"]),"软件验收")


def open_wiring(folder,wiring):
    from .forge_wiring import render
    store.save_text(folder,"exports/wiring.html",render(wiring))
    open_path(folder/"exports/wiring.html")


class ForgePages:
    def start_adaptation(self,session,*,preferred=""):
        if self.working or self.team_busy():
            return self.banner_message("已有任务，待它完成后再开始。")
        if not self.bot:
            return self.connect_bot(lambda:self.start_adaptation(session,preferred=preferred))
        if session.data.get("project"):
            return self.detail(self.home/"projects"/session.data["project"])
        messages=[m["text"] for m in session.data["messages"] if m["role"]=="我"]
        try:
            goal="\n".join(messages)
            if len(messages)>1:
                goal+="\n以最后补充或修订的条件为准。"
            folder=store.create(self.home,goal,preferred=preferred)
            photo=self.attachment
            self.attachment=None
            self.forge_preferred=""
            session.data.update(project=folder.name,mode="project")
            session.message("工作台","已建立独立工程 "+folder.name+"。工坊会核对官方资料和工具，完成交叉编译、测试与审查后才能入库。")
            self.start_team(folder,attachment=photo)
        except (OSError,ValueError,RuntimeError) as exc:
            self.interrupted(exc)

    def adapt_prompt(self,layout,session):
        frame,q=box("greenBand",15,8)
        q.addWidget(label("需要新的板卡或驱动","section"))
        q.addWidget(label(session.data["adaptation"],"deskText",True))
        q.addWidget(label("启动会查询公开型号，按需安装官方工具，使用 Codex 额度编写与验证。只做软件验证，不写入设备。","tip",True))
        q.addLayout(row(button("联网适配并开发",lambda:self.start_adaptation(session),"primary","board"),None))
        layout.addWidget(frame)

    def use_part(self,entry=None):
        self.new_chat()
        if self.screen!="home":
            return
        self.forge_mode.setChecked(True)
        if entry:
            self.forge_preferred=entry["id"]
            self.entry.setPlainText("请复用资料库里 "+entry["part"]+" 的"+
                                    ("驱动" if entry["kind"]=="driver" else "主控平台")+"，为我开发")
            self.entry.moveCursor(self.entry.textCursor().MoveOperation.End)
            self.entry.setFocus()

    def _inspect_hardware(self,read,show):
        """Check a snapshot off the GUI thread. At most one run and the newest request survive."""
        self._queued_hardware=(self.body,read,show)
        if getattr(self,"_reading_hardware",False):
            return
        self._read_hardware()

    def _read_hardware(self):
        current,self._queued_hardware=self._queued_hardware,None
        if not current or self.closing or self.body is not current[0]:
            return
        self._reading_hardware=True
        body,read,show=current

        def finish(result,error=None):
            self._reading_hardware=False
            if self.closing:
                return
            if self.body is body:
                if error is not None:self.interrupted(error)
                else:show(result)
            if self._queued_hardware:self._read_hardware()

        def work():
            try:
                value=read()
            except Exception as exc:
                self.post(lambda msg=str(exc):finish(None,msg))
            else:
                self.post(lambda:finish(value))
        threading.Thread(target=work,name="BenchLab-Library",daemon=True).start()

    def hardware_page(self):
        if self.working or self.book.currentIndex()!=0:
            return
        l=self.page("hardware","硬件资料    /    主控与驱动")
        banner=Banner("硬件资料库","正在后台核对本机记录，期间可继续查资料或发现主控。")
        l.addWidget(banner)
        l.addLayout(row(label("主控与驱动","section"),None,
                button("新硬件项目",self.use_part,"primary","plus"),
                button("发现主控",self.hardware_boards,"plain","board"),
                button("手动查资料",self.source_search,"plain","log")))
        l.addWidget(label("复用前会重新核对原厂文件、代码、目标镜像与审签。跨项目使用仍会重新编译并验证整机行为。","muted",True))
        home=self.home
        def ready(result):
            cards,issues=result
            drivers=sum(v["kind"]=="driver" for v in cards.values())
            banner.caption=f"{len(cards)-drivers} 份主控记录   /   {drivers} 份驱动   /   {len(issues)} 组待复核"
            banner.setAccessibleName("硬件资料库 "+banner.caption)
            banner.update()
            self._render_hardware(l,cards,issues)
        self._inspect_hardware(lambda:store.inventory(home),ready)

    def _render_hardware(self,l,cards,issues):
        if issues:
            l.addWidget(label("以下记录暂不参与自动复用\n"+"\n".join(issues[:6]),"problemText",True))
        if not cards:
            frame,q=box("card",22,14)
            q.addWidget(label("让一次验证，成为下一个项目的起点","h2",True))
            for i,(title,body) in enumerate([("描述需求","在新对话勾选「联网适配新硬件」，写明板型、传感器、精度与预算。"),
                                            ("原厂查证","团队定位原文页码，从签名索引选工具，给每种模块单独编写驱动。"),
                                            ("软件复测","用最终镜像检查总线和故障行为。通过独立审查的主控和驱动会出现在这里。")],1):
                q.addLayout(row(label(" 0"+str(i)+" ","badge"),label(title,"h3"),label(body,"muted",True)))
            l.addWidget(frame)
        else:
            search=QLineEdit()
            search.setPlaceholderText("搜索主控、模块、总线或工程编号")
            l.addWidget(search)
            rows=[]
            for data in sorted(cards.values(),key=lambda d:(d["project"],d["kind"]),reverse=True):
                frame,q=box("card",18,9)
                what="主控" if data["kind"]=="board" else "驱动"
                q.addLayout(row(label(what,"badge"),label(data["part"],"h2",True),None,
                                button("查看依据",lambda x=data:self.part_dialog(x),"plain","log"),
                                button("复用",lambda x=data:self.use_part(x),"primary","arrow")))
                q.addWidget(label(" / ".join(s.upper() for s in data["links"])+"     ·     "+data["target"]+
                                  "     ·     工程 "+data["project"]+"     ·     "+data["id"][:10],"ok",True))
                q.addWidget(label(data["source"]["summary"][:200],"muted",True))
                l.addWidget(frame)
                rows.append((frame," ".join([data["part"],data["fqbn"],data["board"],data["project"],*data["links"]]).lower()))
            search.textChanged.connect(lambda word:[w.setVisible(word.strip().lower() in t) for w,t in rows])
        l.addStretch()

    def doc_dialog(self,title):
        dlg=QDialog(self)
        dlg.setWindowTitle(title)
        dlg.resize(1020,690)
        dlg.setAttribute(Qt.WA_DeleteOnClose)
        if self.testAttribute(Qt.WA_DontShowOnScreen):
            dlg.setAttribute(Qt.WA_DontShowOnScreen)
        dlg.setWindowFlags(dlg.windowFlags()|Qt.WindowMaximizeButtonHint)
        lay=QVBoxLayout(dlg);lay.setSpacing(10);lay.setContentsMargins(20,18,20,18)
        lay.addLayout(row(label(title,"section",True),None,button("关闭",dlg.close,"plain")))
        tabs=QTabWidget()
        tabs.setStyleSheet("QTabWidget::pane{background:white;border:1px solid #dde8e4;}"
            "QTabBar::tab{background:#e9f0ed;color:#35554c;min-width:75px;padding:10px;margin-right:3px;}"
            "QTabBar::tab:selected{color:white;background:#167460;font-weight:600;}")
        lay.addWidget(tabs,1)
        self.hardware_dialog=dlg
        return dlg,tabs,lay


    def part_dialog(self,entry):
        dlg,tabs,l=self.doc_dialog(entry["part"]+"    /    原厂依据与版本")
        tabs.addTab(doc_reader(entry["source"]),"证据卡")
        if "driver" in entry:
            tabs.addTab(reader(entry["api"]),"接口")
            tabs.addTab(reader(entry["driver"],True),"驱动源码")
        tabs.addTab(reader(json.dumps({k:v for k,v in entry.items() if k not in ("driver","api","source")},
                                     indent=2,ensure_ascii=False)),"构建凭证")
        pages=QComboBox();pages.setMinimumContentsLength(18);pages.setMaximumWidth(550)
        pages.setSizeAdjustPolicy(QComboBox.AdjustToMinimumContentsLengthWithIcon)
        for i,loc in enumerate(entry["source"]["facts"],1):
            meta=entry["documents"][loc["id"]]
            pages.addItem(f"{i:02d}   /   {meta['host']}    p.{loc['page']}    {loc['anchor'][:21]}",loc)
        def read():
            loc=pages.currentData()
            self.page_dialog(loc["id"],loc["page"],loc["anchor"])
        l.addLayout(row(pages,button("定位原文",read,"plain","log"),None,
                        button("来源工程",lambda:(dlg.close(),self.detail(self.home/"projects"/entry["project"])),"plain"),
                        button("复用到新对话",lambda:(dlg.close(),self.use_part(entry)),"primary")))
        dlg.show()

    def page_dialog(self,ident,page=1,query=""):
        try:
            library=store.source_index(self.home)
            meta=library.verify(ident)
            dlg,tabs,layout=self.doc_dialog(meta["host"]+"    /    "+meta["title"][:55])
            text=reader("")
            tabs.addTab(text,"离线原文")
            tabs.addTab(reader(json.dumps(meta,ensure_ascii=False,indent=2)),"来源与摘要")
            t=QLineEdit(query)
            t.setPlaceholderText("查找原厂术语")
            pos=label("","muted")
            state={"page":page,"offset":0,"next_offset":None,"history":[]}
            def render(page,offset=0,keyword=""):
                try:
                    data=library.read(ident,page=page,query=keyword,offset=offset)
                except (ValueError,KeyError,OSError) as exc:
                    pos.setText(str(exc)[:60]);return
                state.update(data)
                pos.setText(f"第 {data['page']} / {data['pages']} 页    ·    字符 {data['offset']}")
                text.setPlainText(data["text"])
                if keyword:
                    text.find(keyword)
            def move(direction):
                nxt=state.get("next_offset")
                if direction>0 and nxt is not None:
                    state["history"].append((state["page"],state["offset"]))
                    render(state["page"],nxt)
                elif direction<0 and state["history"]:
                    render(*state["history"].pop())
                elif 1<=state["page"]+direction<=meta["pages"]:
                    render(state["page"]+direction)
            def search():
                state["history"]=[]
                render(1,0,t.text().strip())
            layout.addLayout(row(t,button("查找",search,"plain"),button("上一段",lambda:move(-1),"plain"),
                                 button("下一段",lambda:move(1),"plain"),button("原厂链接",lambda:external(meta["url"]),"primary")))
            layout.addWidget(pos)
            render(page,0,query)
            t.returnPressed.connect(search)
            dlg.show()
        except (ValueError,OSError,KeyError,RuntimeError) as exc:
            self.interrupted(exc)

    def hardware_boards(self):
        """Query the official index without enrolling a test as a product."""
        from . import forge_sdk as sdk
        from .forge_probe import exercise
        layout=self.page("hardware","硬件资料    /    发现主控")
        layout.addWidget(self.heading("HARDWARE    /    DISCOVER","发现主控",
            "输入板名、架构或芯片型号，或留空看各平台。联网查询可更新签名索引及板型定义。"))
        self.board_query=term=QLineEdit()
        term.setPlaceholderText("例如 MKR Zero、ATmega32U4、samd 或完整 FQBN")
        box1,l=box("card",16,10)
        status=label("选择板型后，可单独验证编译器和回放工具。无需接线或登录 Codex。","muted",True)
        self.board_list=listing=table(["官方板型或平台","核心","版本","状态"])
        listing.verticalHeader().hide()
        record=label("","h3",True)
        profile=label("","deskText",True)
        outcome=label("","muted",True)
        rows=[]
        cache={}
        def current():
            pos=listing.currentRow()
            return rows[pos] if 0<=pos<len(rows) else None
        def show(*args):
            obj=current()
            for w in (record,profile,outcome,buttons):w.setVisible(bool(obj))
            if not obj:
                return
            fqbn=obj["fqbn"]
            record.setText(obj["name"]+"   ·   "+(fqbn or obj["core"]))
            pick.setVisible(bool(fqbn))
            local.setVisible(bool(fqbn and obj["installed"]))
            online.setVisible(bool(fqbn))
            expand.setVisible(not fqbn)
            if not fqbn:
                profile.setText("平台索引    /    "+" · ".join(obj.get("boards",[]))[:375])
                outcome.setText("展开时下载并核对官方板包，暂不安装工具。")
                return
            def memory(key):
                return f"{obj[key]:,} B" if obj.get(key) else "编译时核实"
            profile.setText("   ·   ".join([obj.get("chip") or obj.get("mcu") or "芯片待核",
                "应用区 "+memory("app_flash_limit" if obj.get("app_flash_limit") else "flash"),"RAM "+memory("ram"),"核心 "+obj["version"]]))
            outcome.setText(cache.get(fqbn,"工具自检验证编译与虚拟收发。仅在完成正式项目并通过审查后才会入库。"))
        def records(data):
            rows.clear()
            rows.extend(sorted(data,key=lambda r:(not r["installed"],r["core"],r["name"])))
            state=lambda r:("自检通过" if r["fqbn"] in cache else "已安装" if r["installed"] else
                             "可安装" if r["fqbn"] else "待展开")
            listing.clearSelection()
            fill(listing,[(r["name"],r["core"],r["version"],state(r)) for r in rows])
            listing.setFixedHeight(min(320,listing.horizontalHeader().sizeHint().height()+sum(listing.rowHeight(i) for i in range(min(9,len(rows))))+8))
            listing.setVisible(bool(rows))
            if rows:
                status.setText(f"共 {len(rows)} 条   ·   选择一行查看详情。工具自检状态仅保留在当前页面。")
                listing.setCurrentCell(0,0)
            else:
                status.setText("未找到可用板型。先联网查询架构或精确板名。若无受支持的编译或回放路径，保留要求并换用有依据的方案。")
            show()
        def find(allow):
            query=term.text().strip()
            stop=threading.Event()
            self.run("核对板包与工具来源…",
                     lambda:sdk.discover(query,online=allow,notify=self.progress,cancel=stop),
                     records,cancel=stop.set)
        def handle():
            obj=current()
            if obj:
                term.setText(obj["core"])
                find(True)
        def use():
            obj=current()
            if not obj or not obj["fqbn"]:return
            self.use_part()
            if self.screen=="home" and self.forge_mode.isChecked():
                self.entry.setPlainText(f"请用 {obj['name']}（{obj['fqbn']}，默认板卡选项），开发")
                self.entry.moveCursor(self.entry.textCursor().MoveOperation.End)
                self.entry.setFocus()
        def probe(allow):
            obj=current()
            if not obj or not obj["fqbn"]:return
            stop=threading.Event()
            def done(data):
                obj["installed"]=True
                cache[obj["fqbn"]]=(f"工具自检通过    ·    {data['image_bytes']:,} B   /   {data['scenarios']} 组   /   "
                    f"{data['checks']} 项断言   /   {data['transactions']} 笔事务    ·    SHA-256 {data['sha256'][:14]}"
                    "\n已验证虚拟总线、时钟回绕和通信恢复。没有写入板卡或资料库。")
                listing.item(listing.currentRow(),3).setText("自检通过")
                listing.resizeColumnToContents(3)
                show()
            def failed(err):
                cache.pop(obj["fqbn"],None)
                listing.item(listing.currentRow(),3).setText("待复核")
                show()
                self.interrupted(err)
            self.run("验证官方工具与目标执行环境…",
                     lambda:exercise(obj["fqbn"],obj["version"],online=allow,notify=self.progress,cancel=stop),
                     done,fail=failed,cancel=stop.set)
        pick=button("用此板开发",use,"primary","plus")
        expand=button("展开平台",handle,"primary","arrow")
        local=button("本机自检",lambda:probe(False),"plain","wave")
        online=button("联网补齐并自检",lambda:probe(True),"plain","board")
        buttons=QWidget()
        actions=row(expand,pick,local,online,None)
        actions.setContentsMargins(0,0,0,0)
        buttons.setLayout(actions)
        listing.currentCellChanged.connect(show)
        term.returnPressed.connect(lambda:find(False))
        layout.addLayout(row(term,button("查本机",lambda:find(False),"plain"),
                button("联网查询",lambda:find(True),"primary"),button("返回",self.hardware_page,"plain")))
        for w in (status,listing,record,profile,outcome,buttons):l.addWidget(w)
        layout.addWidget(box1)
        layout.addWidget(label("工具来自 Arduino 官方索引。经典 AVR 回放另需固定版本的 Node.js 和 AVR8js。按需下载到用户工具目录，不更改系统环境变量。","tip",True))
        layout.addStretch()
        listing.hide()
        show()

    def source_search(self):
        l=self.page("hardware","硬件资料    /    原厂文档")
        l.addWidget(self.heading("HARDWARE    /    SOURCE","核对原厂资料","请输入公开型号或厂家文档 HTTPS 网址。检索只向官方站点发送器件信息，不要输入工程或账号资料。"))
        self.source_query=entry=QLineEdit()
        entry.setPlaceholderText("公开型号或官方 HTTPS 地址")
        results,items=box("card",15,11)
        def records(data):
            while items.count():
                obj=items.takeAt(0).widget()
                if obj:
                    obj.hide()
                    obj.deleteLater()
            if not data:
                items.addWidget(label("未发现官方线索。可输入官网数据手册完整地址。","muted",True))
            for info in data:
                f,q=box("card",12,6)
                q.addWidget(label(info["title"][:100] or info["url"],"h3",True))
                q.addWidget(label(info["url"],"muted",True))
                q.addLayout(row(label("待查证" if not info.get("id") else "本机已缓存","tip"),None,
                    button("核对并查看",lambda u=info["url"]:fetch(u),"plain","arrow")))
                items.addWidget(f)
        def fetch(url):
            self.run("查阅官方资料…",lambda:store.source_index(self.home,True).fetch(url),
                     lambda data:self.page_dialog(data["id"]))
        def go():
            query=entry.text().strip()
            if query.startswith("https://"):
                fetch(query)
            else:
                self.run("检索原厂资料…",lambda:store.source_index(self.home,True).search(query),records)
        entry.returnPressed.connect(go)
        l.addLayout(row(entry,button("联网查询",go,"primary"),button("返回",self.hardware_page,"plain")))
        l.addWidget(results)
        items.addWidget(label("原件和摘要只在本机保存。查到手册后，仍须完成编译、目标指令回放和审查，才能生成可复用的硬件卡。","muted",True))
        l.addStretch()


    def forge_detail(self,folder):
        self.active=folder
        l=self.page("detail","项目库    /    "+folder.name+"    /    开放硬件")
        info=store.body(folder,"project")
        j=state_for(folder)
        ok,why=store.verified(folder)
        spec=store.body(folder,"route")
        subtitle=info["target"]+"    ·    "+("软件已验证，实物待测" if ok else "软件待验证")
        l.addWidget(Banner(info["name"],subtitle,"OPEN HARDWARE    /    "+folder.name))
        l.addLayout(row(button("协作工坊",lambda:self.team_page(folder),"plain","robot"),
                        button("硬件资料库",self.hardware_page,"plain","parts"),None,
                        button("项目目录",lambda:open_path(folder),"plain","folder")))
        from .forge_exchange import received
        imported=received(folder)
        from .team_store import running_elsewhere
        if imported:
            f,q=box("card",16,10)
            q.addWidget(label("只读交接副本","section"))
            q.addWidget(label("已检查包内文件的完整性，未继承外部审签。先核对交接方、原理、代码与测试。确认可信后再重建，结果只和对方给的参考值比较。不会自动入库。","deskText",True))
            q.addLayout(row(button("检查源文件",lambda:open_path(folder/"handover"),"plain","folder"),
                            button("离线复现",lambda:self.forge_repeat(folder),"plain","wave"),
                            button("从官方补齐工具并复现",lambda:self.forge_repeat(folder,True),"primary"),None))
            l.addWidget(f)
        elif not ok and j.get("status")=="running" and (self.team_busy(folder) or running_elsewhere(folder)):
            l.addWidget(label("开发进行中，点协作工坊可旁观进度。","ok",True))
        elif not ok:
            f,q=box("problem",14,9)
            q.addWidget(label(j.get("reason") if j.get("status") in ("blocked","paused") else why,"problemText",True))
            if j.get("status")!="completed":
                q.addLayout(row(button("继续联网开发" if j else "开始联网开发",
                              lambda:self.start_team(folder,resume=bool(j)),"primary"),None))
            q.addWidget(label("继续开发会使用本机 Codex 账号和官方工具下载。重新设计会另开独立项目。","tip",True))
            l.addWidget(f)
        if spec:
            plan=store.body(folder,"contract")
            if plan and (imported or j.get("cards",{}).get("plan",{}).get("approved")):
                from .team_store import artifact
                phase={"contract":plan} if imported else artifact(folder,j["cards"]["plan"])
                design=phase["contract"]
                cost=design["pricing"]
                f,q=box("card",18,12)
                q.addLayout(row(label("装配与采购","section"),None,
                        button("查看交互接线图",lambda:open_wiring(folder,design["wiring"]),"primary","board")))
                q.addWidget(label("    ·    ".join([spec["board"],*[p["part"] for p in spec["devices"]]]),"ok",True))
                q.addWidget(label(f"共 {cost['modules']} 个模块，{cost['nets']} 个网络。面包板预计补购 ¥{cost['bb']:.2f}，PCB 载板 ¥{cost['pcb']:.2f}。","deskText",True))
                if cost["tips"]:
                    q.addWidget(label("\n".join(cost["tips"]),"tip",True))
                summary=design["design"]
                q.addWidget(label(summary[:215]+("…" if len(summary)>215 else ""),"muted",True))
                def expand():
                    dlg,tabs,_=self.doc_dialog("总体设计与验收目标")
                    tabs.addTab(reader(summary),"整体方案")
                    tabs.addTab(reader(design["behavior"]),"运行约定")
                    tabs.addTab(reader("\n\n".join(f"{i:02}   {r}" for i,r in enumerate(design["requirements"],1))),"验收目标")
                    dlg.show()
                q.addLayout(row(button("展开设计与验收目标",expand,"plain","arrow"),
                    button("复核当前引脚",lambda:self.forge_pins(folder),"plain","log") if ok else None,None))
                l.addWidget(f)
            else:
                l.addWidget(label(spec["decision"],"deck",True))
        if ok:
            results=[store.body(folder,"build/"+k) for k in ("qa","stress")]
            count=lambda k:sum(x[k] for x in results)
            f,q=box("card",18,13)
            q.addLayout(row(label("验证与交付","section"),None,
                            button("独立复测",lambda:self.forge_repeat(folder),"plain","wave"),
                            button("导出工程",lambda:self.forge_export(folder),"primary","box")))
            q.addWidget(label(f"{count('scenarios')} 组场景   ·   {count('checks'):,} 个断言   ·   {count('transactions'):,} 笔总线事务","ok",True))
            q.addWidget(label("各场景独立执行目标镜像中的应用和驱动。端口由模型应答，未验证上电启动及实物。","muted",True))
            q.addLayout(row(button("查看事务与故障",lambda:self.forge_trace(folder),"plain","log"),
                            button("固件包",lambda:self.forge_export(folder,True),"plain"),
                            button("资料入库复核",lambda:self.republish(folder),"plain"),None))
            l.addWidget(f)
        if j.get("cards"):
            l.addWidget(label("已审成果","section"))
            from .team_store import SECTIONS
            grid=QGridLayout()
            count=0
            for k,name in SECTIONS.items():
                if not j["cards"].get(k,{}).get("approved"):continue
                action=button(name,lambda key=k:self.forge_preview(folder,key,not ok),"plain","arrow")
                action.setToolTip(j["cards"][k]["short"])
                grid.addWidget(action,count//4,count%4)
                count+=1
            l.addLayout(grid)
        l.addLayout(row(label("原始要求","h3"),None,button("在新对话中修订",lambda:self.forge_revision(folder),"plain")))
        l.addWidget(label(info["goal"],"muted",True))
        l.addStretch()

    def forge_revision(self,folder):
        goal=store.body(folder,"project")["goal"]
        self.use_part()
        self.entry.setPlainText(goal+"\n本轮调整：")
        self.entry.moveCursor(self.entry.textCursor().MoveOperation.End)

    def forge_preview(self,folder,key,historical=False):
        from .team_views import Viewer
        try:
            dlg=Viewer(self,folder,key,state_for(folder)["cards"][key],historical=historical)
            if self.testAttribute(Qt.WA_DontShowOnScreen):
                dlg.setAttribute(Qt.WA_DontShowOnScreen)
            self.hardware_dialog=dlg
            dlg.show()
        except (OSError,ValueError,KeyError,TypeError) as exc:
            self.interrupted(exc)

    def republish(self,folder):
        self.run("核对本机原厂资料与交付记录…",lambda:store.publish(folder),
                 lambda data:self.banner_message(f"已核对 {len(data)} 张资料卡。",True))

    def forge_pins(self,folder):
        from .forge_checks import inspect_approved_pins
        def show(pins):
            n=len(pins["verified"])
            dlg,tabs,_=self.doc_dialog("当前引脚复核    /    "+folder.name)
            tabs.addTab(pins_reader(pins),f"{n} 项一致   ·   {len(pins['pending'])} 项待核   ·   {len(pins['problems'])} 项冲突")
            tabs.addTab(reader("使用当前工作台的解析规则、原厂资料、原板包定义和已审事务记录。历史签核保留当时的核验结果。"
                               "本次只读检查没有重编译、重新仿真或连接真板。若有冲突，先核对板型和版本，再提交工程修订。"),"复核范围")
            dlg.show()
        self.run("核对原厂引脚、板包和历史事务…",lambda:inspect_approved_pins(folder),show)

    def forge_repeat(self,folder,online=False):
        from .forge_exchange import retest
        stopped=threading.Event()
        self.run("在隔离副本中重新编译与回放…",
                 lambda:retest(folder,notify=self.progress,cancel=stopped,online=online),
                 lambda result:self.banner_message("复测一致 · "+result["sha256"][:12]+" · 原工程没有改动。",True),
                 cancel=stopped.set)

    def forge_export(self,folder,firmware=False):
        from .forge_exchange import export
        name=("Firmware-" if firmware else "OpenHardware-")+folder.name+".zip"
        path,_=QFileDialog.getSaveFileName(self,"导出至新文件",str(Path.home()/"Downloads"/name),"ZIP (*.zip)")
        if path:
            self.run("校验构建和导出内容…",lambda:export(folder,Path(path),firmware=firmware),
                     lambda _:self.banner_message("已导出并校验 "+Path(path).name,True))

    def forge_trace(self,folder):
        from .forge_report import render
        try:
            def generate():
                store.save_text(folder,"exports/trace.html",render(folder,replay=True))
                return folder/"exports/trace.html"
            self.run("生成独立总线回放…",generate,open_path)
        except (ValueError,OSError,KeyError) as exc:
            self.interrupted(exc)


    def forge_progress(self,folder,data,selected=""):
        """Inspect a consistent hand-off without pausing any agent or changing approval."""
        try:
            state=store.body(folder,".bench-team/forge-state") or {}
            journal=state_for(folder)
            if state and journal.get("forge_checkpoint")!=store.fingerprint(state):
                # A writer may have committed the next checkpoint between reads.
                state=store.body(folder,".bench-team/forge-state") or {}
                if journal.get("forge_checkpoint")!=store.fingerprint(state):
                    raise ValueError("此刻正在更新交接文件或副本已变化。请稍后再打开。")
            route=state.get("route",{})
            cards=journal.get("cards",{})
            plan=state.get("design",{})
            dlg,tabs,layout=self.doc_dialog("研发进度    /    "+(route.get("title") or "正在检索官方索引"))
            tabs.setUsesScrollButtons(True)
            tabs.tabBar().setExpanding(False)
            message="打开时的只读快照。未审稿件随返修更新，供观察，不能用来装配或烧录。"
            layout.insertWidget(1,label(message,"tip",True))
            parts={"U1":route.get("official_name","正在选型")}
            parts.update({p["id"]:p["part"] for p in route.get("devices",[])})
            summary=[parts["U1"]+"    "+route.get("fqbn","")+"    "+route.get("version",""),
                     route.get("decision","主理人会先查可用板型，再分派查证和开发。"),
                     *("• "+v for v in route.get("comparison",[])),"","原厂查证"]
            refs=[]
            for key,name in parts.items():
                study=state.get("study_"+key)
                status=f'{len(study["facts"])} 条依据' if study else "待交接"
                summary.append(f"{key}   {name}    /    {status}")
                if study:
                    refs.append((key,study))
            units=[(p["id"],p["part"]+" 驱动","code") for p in route.get("devices",[])]
            units+=[("app","主程序","code"),("qa","独立功能","qa"),("stress","压力与恢复","stress"),("docs","操作指南","docs")]
            groups={}
            if plan:
                summary+=["","验收目标",*("• "+s for s in plan["requirements"]),"","工位交接"]
                for key,label_,section in units:
                    approved=cards.get(section,{}).get("approved")
                    status=("已审" if approved else "退回修改" if state.get("fix",{}).get(key)
                            else "已交稿，待审" if "task_"+key in state else "待交接")
                    summary.append(f"{label_}    /    {status}")
            if state.get("audits"):
                summary+=["","审查与返修"]
                for i,item in enumerate(state["audits"],1):
                    summary+=[f"第 {i} 轮    {item['assessment']}",*(k+"   "+v for k,v in item["fix"].items())]
            tabs.addTab(reader("\n".join(summary)),"进度")
            pages=QComboBox()
            pages.setSizePolicy(QSizePolicy.Expanding,QSizePolicy.Fixed)
            pages.setMinimumContentsLength(12)
            pages.setSizeAdjustPolicy(QComboBox.AdjustToMinimumContentsLengthWithIcon)
            for key,evidence in refs:
                tabs.addTab(doc_reader(evidence),key+" 依据")
                for i,fact in enumerate(evidence["facts"],1):
                    pages.addItem(f"{key} · {i:02}     p.{fact['page']}    {fact['fact'][:38]}",fact)
            def locate():
                loc=pages.currentData()
                if loc:
                    self.page_dialog(loc["id"],loc["page"],loc["anchor"])
            if pages.count():
                layout.addLayout(row(pages,button("查看原文",locate,"plain","log")))
            for key,title,section in units:
                content=state.get("task_"+key)
                if not content:
                    continue
                tag="✓ " if cards.get(section,{}).get("approved") else "稿 · "
                groups.setdefault(section,tabs.count())
                tabs.addTab(reader(content,key!="docs"),tag+title)
            if state.get("last_run"):
                groups["rig"]=tabs.count()
                tabs.addTab(reader(json.dumps(state["last_run"],ensure_ascii=False,indent=2),True),"台架记录")
            tabs.setCurrentIndex(groups.get(selected,0))
            dlg.show()
        except (RuntimeError,AttributeError,OSError,ValueError,KeyError,TypeError) as exc:
            self.interrupted(exc)
