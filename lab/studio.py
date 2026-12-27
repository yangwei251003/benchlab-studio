"""Visual home for projects with a validated assembly plan."""
import csv,html,math,re,sys
from PySide6.QtWidgets import (QStackedWidget,QLineEdit,QCheckBox,QListWidget,QListWidgetItem,
    QDialog,QInputDialog,QAbstractItemView,QMessageBox,QTableWidget,QTableWidgetItem,QHeaderView,
    QButtonGroup,QProgressBar,QSplitter)
from PySide6.QtCore import QSignalBlocker,QTimer
from .style import *
from .assembly import Model,Budget,ident,TYPES,cost,fmt,color,mkey,batch,BUY_GROUPS,comparison,supplier
from .canvas import Exterior,TEAL,INK,MUTE
from .diagram import Topology,AssemblyCanvas
from .workspace import read_json,save_json
from .hardware import stamp

VISUAL_STYLE="""
QFrame#seg{background:#e3ece9;border-radius:10px;}
QPushButton#option{padding:6px 12px;background:transparent;color:#586f6b;border:1px solid transparent;font-size:13px;font-weight:600;}
QPushButton#option:hover{background:#edf5f3;}
QPushButton#option:checked{background:white;color:#076650;border:1px solid #d1dfdb;}
QPushButton#chip{border:0;background:transparent;padding:5px 10px;font-size:13px;color:#5b706d;}
QPushButton#chip:checked{background:#dff3ec;color:#05684f;font-weight:600;}
QPushButton#chip:hover{background:#e6f2ed;}
QPushButton#smallBtn{padding:4px 8px;font-size:13px;}
QPushButton#mini{padding:2px 7px;font-size:15px;min-width:16px;font-weight:600;}
QPushButton#tabPage{background:transparent;border:0;border-radius:0;font-weight:500;padding:7px 7px 8px;color:#4e655e;}
QPushButton#tabPage:checked{color:#076850;font-weight:700;border-bottom:3px solid #0b8061;padding-bottom:5px;}
QPushButton#tabPage:hover{background-color:#e0ece7;}
QTableWidget#costing {background:#fff;alternate-background-color:#f7faf9;border:0;outline:0;gridline-color:#ecf3f0;selection-background-color:#dbefe8;selection-color:#103c35;}
QHeaderView::section {background:#eef4f2;color:#456660;font:13px 'Microsoft YaHei UI';padding:6px;border:0;}
QListWidget#choices{font-size:13px;border:0;padding:0;}
QListWidget#choices::item{padding:8px 4px;margin-bottom:1px;}
QListWidget#choices::item:hover{background:#f2f8f6;}
QListWidget#choices::item:selected{background:#daf2ea;color:#154b41;}
#dollar{font:700 22px 'Segoe UI';color:#08775d;}
#ledger{background:#113c3d;border-radius:14px;}
#amount{color:#adf6dc;font:600 24px 'Segoe UI';}
#rule{background:#e3ebe8;}
#light{color:#b1d0c7;font-size:12px;}
#lead{color:white;font-size:15px;font-weight:600;}
QProgressBar{border:0;border-radius:3px;background:#e3ece8;}
QProgressBar::chunk{border-radius:3px;background:#079c76;}
#find {padding:5px 9px;font-size:13px;}
#compact{padding:5px 9px;font-size:13px;min-height:19px;}
"""
def options(items,callback,style='chip',index=0):
    b,l=box('seg' if style=='option' else '',3 if style=='option' else 0,1,True)
    b.group=QButtonGroup(b);b.opts=[]
    for i,t in enumerate(items):
        btn=button(t,None,style);btn.setCheckable(True);btn.setChecked(i==index)
        b.group.addButton(btn,i);l.addWidget(btn);b.opts.append(btn)
    b.group.idClicked.connect(callback);b.setSizePolicy(QSizePolicy.Maximum,QSizePolicy.Fixed)
    return b
def combo(items=(),minw=90):
    c=QComboBox();c.setSizeAdjustPolicy(QComboBox.AdjustToMinimumContentsLengthWithIcon)
    c.setObjectName('compact');c.setMinimumWidth(minw);c.addItems(items)
    return c
def rule():
    w=QFrame();w.setObjectName('rule');w.setFixedHeight(1);return w
def bar():
    b=QProgressBar();b.setTextVisible(False);b.setFixedHeight(6);return b
def no_markup(s):return html.escape(str(s)).replace('\n','<br>')
def zoom_controls(canvas):
    b=button('100%',canvas.fit,'plain');b.setFixedWidth(60);b.setToolTip('适配画布  0')
    canvas.zoomed.connect(lambda z:b.setText(str(z)+'%'))
    minus=button('−',lambda:canvas.zoom(.8),'mini');plus=button('＋',lambda:canvas.zoom(1.25),'mini')
    minus.setAccessibleName('缩小');plus.setAccessibleName('放大')
    return row(minus,b,plus,gap=1)
def flexible(q):
    q.setSizePolicy(QSizePolicy.Ignored,QSizePolicy.Ignored)
    q.setMinimumSize(0,0);return q
def fill_list(l,entries,select=None):
    with QSignalBlocker(l):
        l.clear()
        for i,d,t,c in entries:
            item=QListWidgetItem(d)
            item.setData(Qt.UserRole,i);item.setToolTip(t)
            if c:item.setForeground(QColor(c))
            l.addItem(item)
            if i==select:l.setCurrentItem(item)
    if l.currentItem():l.scrollToItem(l.currentItem())
def wrap_widget(layout):
    w=QWidget();w.setLayout(layout);return w
def wrap_help(area,body):
    area.setOpenLinks(False)
    area.setHtml('<style>body{color:#233b37;font-size:14px} p{line-height:145%;margin-top:5px;margin-bottom:11px;} h4{color:#0c755c;font-size:13px;margin:9px 0px 5px 0px} h3{font-size:17px;margin:0px 0px 9px 0px}</style>'+body)
    area.verticalScrollBar().setValue(0)

class Costs(QFrame):
    """An inventory and two independently calculated variant totals."""
    def __init__(self,studio):
        super().__init__()
        self.host=studio;self.b=studio.m.budget
        self.setObjectName('card')
        l=QVBoxLayout(self);l.setContentsMargins(15,14,15,13);l.setSpacing(10)
        self.tiles=[]
        summary=QHBoxLayout();summary.setSpacing(12);l.addLayout(summary)
        for v in TYPES:
            b,x=box('ledger',12,6,True)
            name=label(TYPES[v]+'  补购','lead')
            total=label('','amount');detail=label('','light',True)
            x.addWidget(name);x.addWidget(total);x.addWidget(detail,1)
            self.tiles.append((v,name,total,detail));summary.addWidget(b,1)
        self.warning=label('','warn',True);l.addWidget(self.warning)
        self.missing=QCheckBox('只看待购');self.missing.toggled.connect(self.refresh)
        self.find=QLineEdit();self.find.setObjectName('find');self.find.setPlaceholderText('筛选型号 / 规格')
        self.find.setClearButtonEnabled(True);self.find.textChanged.connect(self.refresh)
        self.count=label('','muted')
        self.batch=combo(['全部批次',*BUY_GROUPS,'其他'],102)
        self.batch.currentIndexChanged.connect(self.refresh);self.batch.setVisible(self.b.agv)
        self.source=button('采购链接',self.buy,'smallBtn')
        self.compare=button('国内比价',self.compare_at,'smallBtn')
        self.compare.setToolTip('使用固定公开型号打开淘宝检索，未核实库存或实时价格')
        self.compare.setVisible(self.b.agv)
        l.addLayout(row(self.missing,self.batch,self.find,self.count,button('填单价',self.set_quote,'smallBtn'),
                        self.source,self.compare,button('导出 CSV',self.export,'smallBtn'),gap=7))
        self.table=t=QTableWidget(0,7);t.setObjectName('costing')
        t.setHorizontalHeaderLabels(['已备','物料','规格','数量','单价 ¥','小计 ¥','估算依据'])
        t.verticalHeader().hide();t.verticalHeader().setDefaultSectionSize(36)
        t.setShowGrid(False);t.setAlternatingRowColors(True)
        t.setSelectionBehavior(QAbstractItemView.SelectRows);t.setSelectionMode(QAbstractItemView.SingleSelection)
        t.setEditTriggers(QAbstractItemView.NoEditTriggers);t.setWordWrap(False)
        t.setHorizontalScrollMode(QAbstractItemView.ScrollPerPixel);t.setMinimumHeight(100)
        for i,w in enumerate([55,152,233,60,104,109,157]):
            t.setColumnWidth(i,w)
        t.horizontalHeader().setSectionResizeMode(2,QHeaderView.Stretch)
        t.horizontalHeader().setMinimumSectionSize(55)
        t.itemChanged.connect(self.check);t.currentCellChanged.connect(self.describe)
        t.cellDoubleClicked.connect(lambda a,c:self.set_quote() if c in (4,5) else self.buy() if c==6 else None)
        l.addWidget(t,1)
        self.hint=label('','',True);self.hint.setMinimumHeight(39);l.addWidget(self.hint)
        self.locate_btn=button('定位模块',self.locate,'plain','board')
        self.basis=label('按一套估算，含预留运费。核对库存、起订量与运费后再购。','small',True)
        l.addLayout(row(self.locate_btn,self.basis,
                        button('让 Codex 比价',self.ask,'plain','robot')))
    def update_cost(self):
        for v,name,total,detail in self.tiles:
            name.setText(('● ' if v==self.host.v else '')+TYPES[v]+'  补购')
            total.setText(cost(self.b.total(v)))
            rows=self.b.rows(v)
            detail.setText('全套 '+cost(self.b.total(v,False))+'\n已有 '+str(sum(bool(self.b.stock(r)) for r in rows))+' / '+str(len(rows))+' 项')
        warning=self.b.risk()
        self.warning.setText(warning);self.warning.setVisible(bool(warning))
        self.host.update_cost()
        if self.b.agv:
            self.basis.setText('当前列表 '+cost(self.b.subtotal(self.view))+'   ·   先做面包板再改 PCB，复用其余材料，另加 '+cost(self.b.upgrade())+'，含再次运费预留。')
    def refresh(self,*args):
        query=self.find.text().strip().lower()
        b=self.b;t=self.table
        old=self.current()
        self.view=[r for r in b.rows(self.host.v) if (not self.missing.isChecked() or not b.stock(r))
                   and (not self.batch.currentIndex() or self.batch.currentText()==batch(r))
                   and query in (ident(r)+' '+r['note']+' '+supplier(r)).lower()]
        with QSignalBlocker(t):
            t.clearContents();t.setRowCount(len(self.view))
            for j,r in enumerate(self.view):
                lo,hi=b.unit(r);sub=cost((lo*r['qty'],hi*r['qty']))
                texts=('',r['item'],r['spec'],str(r['qty']),cost((lo,hi))[1:],sub[1:],
                       '手填单价' if ident(r) in b.overrides else r['source'])
                for i,d in enumerate(texts):
                    it=QTableWidgetItem(d);it.setToolTip(ident(r)+'\n'+r['note']+'\n'+r['url'])
                    if i==0:
                        it.setFlags(it.flags()|Qt.ItemIsUserCheckable)
                        it.setCheckState(Qt.Checked if b.stock(r) else Qt.Unchecked)
                    if i in (3,4,5):it.setTextAlignment(Qt.AlignCenter)
                    if i==5:it.setForeground(QColor(TEAL))
                    t.setItem(j,i,it)
            if self.view:t.setCurrentCell(self.view.index(old) if old in self.view else 0,1)
        self.count.setText(str(len(self.view))+' 项');self.describe();self.update_cost()
    def current(self):
        i=self.table.currentRow()
        return self.view[i] if i>=0 and i<len(getattr(self,'view',[])) else None
    def check(self,it):
        if it.column()!=0:return
        self.b.mark(self.view[it.row()],it.checkState()==Qt.Checked)
        self.update_cost()
        if self.missing.isChecked():QTimer.singleShot(0,self.refresh)
    def describe(self,*args):
        r=self.current()
        self.hint.setText('  ·  '.join(([batch(r)] if self.b.agv else [])+[r['item'],r['spec'],r['note'] or '采购前核对实际尺寸与数量。']) if r else '没有匹配材料，试试全部批次或另一种版型。')
        self.source.setText(supplier(r) if r else '采购链接');self.source.setEnabled(bool(r and r['url']))
        self.compare.setEnabled(bool(r and comparison(r)))
        self.locate_btn.setEnabled(bool(r and self.key(r) in self.host.m.modules))
    def key(self,r):
        return {'bread':'panel','pcb':'panel','motors':'motorL','switch':'low','site':'pallet','bb':'panel','mount':'lift','roller':'motorR'}.get(r['code'],r['code'])
    def locate(self):
        if self.current():self.host.pick_mod(self.key(self.current()),True)
    def set_quote(self):
        r=self.current()
        if not r:return
        t,ok=QInputDialog.getText(self,'填写实际单价','每件人民币单价，留空恢复估算\n'+ident(r),text=str(self.b.overrides.get(ident(r),'')))
        if ok:
            try:self.b.quote(r,t.strip() or None);self.refresh()
            except ValueError:QMessageBox.warning(self,'请检查数字','请输入有效的非负单价。')
    def export(self):
        path=self.b.path/'exports';path.mkdir(exist_ok=True)
        filtered=self.batch.currentIndex() or self.find.text().strip()
        result=path/(TYPES[self.host.v]+('筛选材料' if filtered else '待购清单' if self.missing.isChecked() else '全套材料')+stamp()+'.csv')
        self.b.export(result,self.host.v,self.missing.isChecked(),self.view if filtered else None)
        self.host.say('已保存 '+result.name);open_path(path)
    def compare_at(self):
        r=self.current()
        if r and self.b.agv and comparison(r):external(comparison(r))
    def buy(self):
        r=self.current()
        if r and r['url']:external(r['url'])
        else:self.host.say('这项是费用预留，没有商品链接。')
    def ask(self):
        self.host.win.ask('帮我按'+TYPES[self.host.v]+'版本查 prices.json，结合现有库存与实际单价，优先同一渠道，给出还要采购的具体型号、替代约束与含运费预估。仅比较，不下单。')

class Studio(QFrame):
    """One project selection drives all five views."""
    def __init__(self,window,model):
        super().__init__()
        self.win=window;self.m=model;self.setObjectName('bg')
        self.v=window.prefs.get('variants',{}).get(model.path.name,'bb')
        if self.v not in TYPES:self.v='bb'
        self.module='pallet' if model.kind=='agv' else 'tag' if model.kind=='tag' else next(iter(model.modules))
        self.route=('mod','host' if 'host' in model.modules else self.module)
        self.selected=model.active(self.v)[0];self.matches=[];self.view=None
        self.live=None;self.replay=None
        self.setStyleSheet(VISUAL_STYLE)
        self.root=l=QVBoxLayout(self);l.setSpacing(11);l.setContentsMargins(18,11,18,12)
        names=['整机外观','接线总览','逐线装配','用料预算']
        if model.kind=='agv':names.append('任务仿真')
        elif (model.path/'io.json').is_file():names.append('场景回放')
        self.sections=options(names,self.page,'tabPage')
        self.variants=options(list(TYPES.values()),self.variant,'option',list(TYPES).index(self.v))
        self.expand=button('专注',window.focus_mode,'smallBtn')
        self.expand.setToolTip('收起两侧面板  F11    ·    Esc 退出')
        self.guide=button('指南',window.guide,'smallBtn','log')
        l.addLayout(row(self.sections,None,self.variants,self.guide,self.expand,gap=7))
        self.views=flexible(QStackedWidget());l.addWidget(self.views,1)
        self.side_panels=[]
        self.appearance();self.topology();self.wiring()
        self.costs=Costs(self);self.views.addWidget(self.costs)
        if model.kind=='agv':
            from .virtual import Live
            self.live=Live(self);self.views.addWidget(self.live)
        elif (model.path/'io.json').is_file():
            from .io_replay import Replay
            self.replay=Replay(model.path,window.run);self.views.addWidget(self.replay)
        self.status=label('','small',True)
        self.export_btn=button('图册 PDF',self.export,'plain','folder')
        self.export_btn.setToolTip('导出此版全部图纸、逐线步骤与预算')
        self.next=button('',self.advance,'primary','arrow')
        self.next.setMinimumWidth(112)
        self.estimate=button('',lambda:self.page(3),'plain')
        self.estimate.setToolTip('按当前库存计算，点此核对价格')
        foot=row(self.estimate,self.status,self.export_btn,self.next,gap=9)
        foot.setStretch(1,1);l.addLayout(foot)
        self.sync()
    def sizeHint(self):
        return QSize(1070,620)
    def resizeEvent(self,e):
        super().resizeEvent(e)
        small=e.size().width()<910
        tight=e.size().width()<790
        for side in getattr(self,'side_panels',[]):
            side.setFixedWidth(247 if tight else 267 if small else min(332,max(276,int(self.width()*.245))))
        self.root.setContentsMargins(10 if small else 18,8 if small else 11,10 if small else 18,8 if small else 12)
        self.guide.setText('' if small else '指南')
        self.expand.setVisible(not tight or self.win.focused)
        self.export_btn.setText('' if tight else '图册 PDF')
        self.hint_controls()
    def hint_controls(self):
        if not hasattr(self,'labels'):return
        self.labels.setText('标注' if self.width()<940 else '显示标注')
        if self.m.kind=='agv':
            self.angle_opt.opts[0].setText('整车' if self.width()<860 else '载货整机')
            self.orbit.setText('3D' if self.width()<795 else '3D 拆解')
        self.camera_btn.setVisible(self.width()>=909)
        self.fw_btn.setText('引脚' if self.width()<870 else '全部引脚')
        for b,large,short in zip(self.map_types.opts,['全景图','全部引脚','板上孔位','全车布线'],['全景','引脚','孔位','全车']):
            b.setText(large if self.width()>=958 else short)
    def say(self,t):self.status.setText(t)
    def update_cost(self):
        self.estimate.setText('待购 '+cost(self.m.budget.total(self.v)) if self.m.budget.prices else '编制预算')
    def pane(self):
        q,x=box('',0,12,True)
        body,l=box('card',12,9);x.addWidget(body,1)
        side,s=box('card',15,10);side.setFixedWidth(284);self.side_panels.append(side);x.addWidget(side)
        self.views.addWidget(q)
        return l,s
    def appearance(self):
        l,s=self.pane()
        self.exterior=e=Exterior(self.m);e.tapped.connect(self.select)
        self.angles=(['载货整机','拆盖','底盘'] if self.m.kind=='agv' else ['整机','近看'])
        self.angle_opt=options(self.angles,self.angle)
        self.labels=QCheckBox('显示标注');self.labels.setChecked(True);self.labels.toggled.connect(self.toggle_names)
        self.orbit=button('3D 拆解',self.win.view_model,'smallBtn','box')
        self.orbit.setVisible(self.m.kind=='agv')
        self.orbit.setToolTip('旋转装配模型、对照托板与货架、查看完整三维试车过程')
        l.addLayout(row(self.angle_opt,self.orbit,None,self.labels,zoom_controls(e),gap=6))
        l.addWidget(e,1)
        self.caption=label('','small',True);l.addWidget(self.caption)
        self.part_select=combo(minw=176)
        for key,m in self.m.modules.items():self.part_select.addItem('%02d   '%self.part_select.count()+m['label'],key)
        self.part_select.currentIndexChanged.connect(lambda *_:self.pick_mod(self.part_select.currentData(),True))
        s.addLayout(row(label('部件','muted'),self.part_select))
        self.part_select.setSizePolicy(QSizePolicy.Expanding,QSizePolicy.Preferred)
        self.part_text=QTextBrowser();self.part_text.anchorClicked.connect(lambda u:external(u.toString()))
        s.addWidget(self.part_text,1)
        self.role_link=button('定位接线',self.locate,'primary','board')
        self.role_ask=button('问 Codex',self.ask_selected,'smallBtn')
        s.addLayout(row(self.role_link,self.role_ask,gap=6))
        s.addWidget(rule())
        self.phase=label('','ok',True);s.addWidget(self.phase)
        self.progress=bar();s.addWidget(self.progress)
        self.start=button('继续装配',self.resume,'plain','arrow');s.addWidget(self.start)
    def topology(self):
        l,s=self.pane()
        self.network=net=Topology(self.m);net.tapped.connect(self.select)
        self.map_types=options(['全景图','全部引脚','板上孔位']+(['全车布线'] if self.m.kind=='agv' else []),self.set_map)
        self.fw_btn=self.map_types.opts[1]
        self.holes=AssemblyCanvas(self.m);self.holes.tapped.connect(self.select)
        self.map_zoom=wrap_widget(zoom_controls(net));self.pin_zoom=wrap_widget(zoom_controls(self.holes));self.pin_zoom.hide()
        l.addLayout(row(self.map_types,None,self.map_zoom,self.pin_zoom,gap=3))
        l.addWidget(net,1);l.addWidget(self.holes,1);self.holes.hide()
        l.addWidget(label('点模块、线束或孔位查看连接。滚轮放大，拖动平移，双击复位。','small',True))
        self.pick_path=combo();self.pick_path.currentIndexChanged.connect(self.choose_path);s.addWidget(self.pick_path)
        self.summary=label('','muted',True);s.addWidget(self.summary)
        self.routes=QListWidget();self.routes.setObjectName('choices');self.routes.setWordWrap(True)
        self.routes.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.routes.itemClicked.connect(lambda it:self.open_wire(it.data(Qt.UserRole)))
        self.routes.itemActivated.connect(lambda it:self.open_wire(it.data(Qt.UserRole)))
        s.addWidget(self.routes,1)
        self.by_wire=button('跟着接线',self.open_path_step,'primary','arrow')
        s.addLayout(row(self.by_wire,button('问 Codex',self.ask_selected,'smallBtn'),gap=5))
    def wiring(self):
        l,s=self.pane()
        self.wire=wc=AssemblyCanvas(self.m);wc.tapped.connect(self.follow_endpoint)
        self.idx=label('','badge');self.current_net=label('','h3',True)
        self.camera_btn=button('核对照片',lambda:(self.win.tab(1),self.win.pair.setChecked(True)),'plain','cam')
        l.addLayout(row(self.idx,self.current_net,None,self.camera_btn,zoom_controls(wc),gap=3))
        l.addWidget(wc,1)
        self.hint=label('','',True);self.hint.setMinimumHeight(40);l.addWidget(self.hint)
        self.prev=button('上一步',lambda:self.move(-1),'smallBtn')
        self.after=button('下一步',lambda:self.move(1),'smallBtn')
        self.ck=QCheckBox('已核对');self.ck.toggled.connect(self.check)
        self.ask_step=button('问 Codex',self.ask_selected,'plain')
        l.addLayout(row(self.prev,self.ck,None,self.ask_step,self.after,gap=6))
        self.group=combo(['全部步骤']);self.group.addItems(list(dict.fromkeys(w['group'] for w in self.m.lines)))
        self.group.currentIndexChanged.connect(self.filter)
        self.unfinished=QCheckBox('未核对');self.unfinished.toggled.connect(self.filter)
        s.addLayout(row(self.group,self.unfinished))
        self.search=QLineEdit();self.search.setObjectName('find');self.search.setClearButtonEnabled(True)
        self.search.setPlaceholderText('搜引脚、孔位、模块或网络')
        self.search.textChanged.connect(self.filter);s.addWidget(self.search)
        self.items=QListWidget();self.items.setWordWrap(True);self.items.setObjectName('choices')
        self.items.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.items.currentItemChanged.connect(self.choose_wire);s.addWidget(self.items,1)
        self.subcount=label('','small',True);self.checkbar=bar()
        s.addLayout(row(self.subcount,button('清除筛选',self.clear,'plain'),gap=0));s.addWidget(self.checkbar)
    def variant(self,n):
        self.variants.opts[n].setChecked(True)
        self.v=list(TYPES)[n]
        self.win.prefs.setdefault('variants',{})[self.m.path.name]=self.v
        save_json(self.win.global_data,self.win.prefs)
        self.sync()
    def sync(self):
        for c in (self.exterior,self.network,self.holes,self.wire):c.v=self.v;c.fit()
        self.exterior.load()
        self.pick_mod(self.module)
        self.path_choices()
        self.filter()
        self.update_cost()
        self.page(self.views.currentIndex())
    def angle(self,i):
        self.exterior.angle=['hero','detail','under'][i];self.exterior.load()
        self.angle_opt.opts[i].setChecked(True)
        self.caption_text()
    def caption_text(self):
        if self.exterior.definition:self.caption.setText('点击器件看作用。图中走线已简化，逐线页提供精确端点。');return
        if self.exterior.img.isNull():self.caption.setText('项目没有装配渲染图，显示模块功能图。');return
        if self.exterior.angle=='under':t='底部朝向观察者，按车辆前进方向区分左右。'
        elif self.exterior.angle=='detail' and self.m.kind=='agv':t='拆盖示意。开关标注为安装区域，配合尺寸请看指南。'
        else:t='点标注查作用与接法。外观为设计示意，线束简化，接线以逐线图为准。'
        self.caption.setText(TYPES[self.v]+'版   ·   '+t)
    def toggle_names(self,v):self.exterior.show_names=v;self.exterior.update()
    def pick_mod(self,key,locate=False):
        if key not in self.m.modules:return
        self.module=key;a=self.m.modules[key]
        self.exterior.selected=key
        if locate and (self.exterior.definition or {}).get("type")=="io":
            from .io_visual import channels
            scene={i["id"] for i in channels(self.exterior.definition)}|{"host","power","display","panel","aux"}
            self.angle(0 if key in scene else 1)
            self.page(0)
        elif locate:
            order=['hero','detail','under']
            current=order.index(self.exterior.angle)
            for i in [current]+list(range(len(self.angles))):
                labels=self.exterior.MARKS.get((self.m.kind,order[i]),[])
                if key in [k for side in labels for k,y in side]:
                    if i!=current:self.angle(i)
                    break
            else:
                if self.m.kind=='agv' and key in ('low','high','weight','power'):self.angle(1)
            self.page(0)
        self.exterior.update()
        with QSignalBlocker(self.part_select):
            for i,k in enumerate(self.m.modules):self.part_select.setItemText(i,'%02d   '%(i+1)+self.m.title(k,self.v))
            self.part_select.setCurrentIndex(self.part_select.findData(key))
        info='<h3>'+no_markup(a['title'])+'</h3><p>'+no_markup(a['role'])+'</p>'
        info+='<h4>连接与参数</h4><p>'+no_markup(a['pins'])+'</p><h4>怎样确认</h4><p>'+no_markup(a['check'])+'</p>'
        if a['url']:info+='<p><a href="'+no_markup(a['url'])+'" style="color:#06735a">器件资料 ↗</a></p>'
        wrap_help(self.part_text,info)
        self.role_link.setText('定位接线' if self.m.by_module.get(key) else '装配指南')
        self.caption_text()
    def locate(self):
        if self.m.by_module.get(self.module):self.focus_path('mod',self.module)
        elif self.module=='pallet':
            from .guide import Guide
            dialog=Guide(self.win,3);dialog.exec();dialog.deleteLater()
        else:self.win.guide()
    def select(self,kind,key):
        if kind=='step':self.open_wire(key)
        elif self.views.currentIndex()==0 and kind=='mod':self.pick_mod(key)
        else:self.focus_path(kind,key)
    def follow_endpoint(self,k,key):self.focus_path(k,key)
    def path_choices(self):
        box=self.pick_path
        with QSignalBlocker(box):
            box.clear();self.path_keys=[]
            for k in self.m.modules:
                if not self.m.by_module.get(k):continue
                box.addItem('部件    '+self.m.title(k,self.v));self.path_keys.append(('mod',k))
            for n in self.m.by_net:
                box.addItem('网络    '+n);self.path_keys.append(('net',n))
            if self.route not in self.path_keys:self.route=self.path_keys[0]
            box.setCurrentIndex(self.path_keys.index(self.route))
        self.update_routes()
    def focus_path(self,kind,key):
        pair=(kind,key)
        if pair not in self.path_keys:return
        self.route=pair
        with QSignalBlocker(self.pick_path):self.pick_path.setCurrentIndex(self.path_keys.index(pair))
        self.update_routes();self.page(1)
    def choose_path(self,idx):
        if idx<0:return
        self.route=self.path_keys[idx];self.update_routes()
    def set_map(self,idx):
        self.map_types.opts[idx].setChecked(True)
        self.holes.setVisible(idx==2);self.pin_zoom.setVisible(idx==2)
        self.network.setVisible(idx!=2);self.map_zoom.setVisible(idx!=2)
        if idx!=2:self.network.use('harness' if idx==3 else 'nets' if idx==1 else 'map')
        else:self.holes.fit()
        self.update_routes()
    def route_ids(self):
        k,key=self.route
        possible=self.m.by_module[key] if k=='mod' else self.m.by_net[key]
        return [i for i in self.m.active(self.v) if i in possible]
    def update_routes(self):
        k,key=self.route
        self.network.module=key if k=='mod' else ''
        self.network.net=self.holes.net=key if k=='net' else ''
        self.network.update();self.holes.update()
        ids=self.route_ids()
        if k=='mod':hint=self.m.modules[key]['role']
        else:
            joints=[]
            for i in ids:
                w=self.m.lines[i]
                for j,port in enumerate((w['src'],w['dst'])):
                    if (w.get('other',w['net']) if j else w['net'])==key and not port.startswith('@'):
                        name=self.m.display(port,self.v)
                        if name not in joints:joints.append(name)
            hint='  ↔  '.join(joints[:3])+('  等' if len(joints)>3 else '')
        self.summary.setText(hint+'\n共 '+str(len(ids))+' 步，点一行定位。')
        self.list_steps(self.routes,ids)
        self.by_wire.setEnabled(bool(ids))
    def open_path_step(self):
        it=self.routes.currentItem() or self.routes.item(0)
        if it:self.open_wire(it.data(Qt.UserRole))
    def open_wire(self,i):
        self.selected=i
        self.clear();self.page(2);self.wire.fit()
    def clear(self):
        with QSignalBlocker(self.search),QSignalBlocker(self.group),QSignalBlocker(self.unfinished):
            self.search.clear();self.group.setCurrentIndex(0);self.unfinished.setChecked(False)
        self.filter()
    def list_steps(self,target,indices,select=None):
        active=self.m.active(self.v);done=self.m.done(self.v)
        data=[]
        for i in indices:
            w=self.m.lines[i]
            name=w['net']
            prefix='✓ ' if i in done else ''
            text=prefix+'%02d    '%(active.index(i)+1)+name+'   ·   '+w['op']+'\n'+self.m.desc(i,self.v)
            data.append((i,text,w['tip'],TEAL if i in done else None))
        fill_list(target,data,select)
    def filter(self,*args):
        g=self.group.currentText() if self.group.currentIndex() else ''
        q=self.search.text().lower().strip()
        done=self.m.done(self.v)
        def match(i):
            w=self.m.lines[i]
            if self.unfinished.isChecked() and i in done:return False
            if g and w['group']!=g:return False
            hay=' '.join([self.m.desc(i,self.v,True),w['net'],w['group'],w['tip'],w['op']])
            return q in hay.lower()
        self.matches=[i for i in self.m.active(self.v) if match(i)]
        if self.selected not in self.matches:self.selected=self.matches[0] if self.matches else None
        self.list_steps(self.items,self.matches,self.selected)
        self.update_step()
    def resume(self):
        left=[i for i in self.m.active(self.v) if i not in self.m.done(self.v) and self.m.lines[i]['op'] not in ('可选','按需')]
        self.open_wire(left[0] if left else self.m.active(self.v)[0])
    def choose_wire(self,item,*args):
        if item:
            self.selected=item.data(Qt.UserRole)
            self.wire.fit();self.update_step()
    def update_step(self):
        active=self.m.active(self.v);done=self.m.done(self.v)
        required=[i for i in active if self.m.lines[i]['op'] not in ('可选','按需')]
        left=len(set(required)-done)
        self.phase.setText('装配进度    '+str(len(done))+' / '+str(len(active))+'   ·   '+('必查已核对' if not left else f'必查剩 {left} 步'))
        self.start.setText('继续逐线核对' if done else '开始逐线装配')
        for b in [self.progress,self.checkbar]:b.setRange(0,len(active));b.setValue(len(done))
        self.subcount.setText(f'匹配 {len(self.matches)}  ·  已核 {len(done)}/{len(active)}')
        i=self.selected;self.wire.display(i)
        self.ck.setEnabled(i is not None)
        if i is None:
            self.idx.setText('—');self.current_net.setText('无匹配项');self.hint.setText('试试清除筛选条件。')
            self.ck.setChecked(False);self.prev.setEnabled(False);self.after.setEnabled(False)
            return
        w=self.m.lines[i]
        self.idx.setText('%02d / %02d'%(active.index(i)+1,len(active)))
        self.current_net.setText(w['group']+'   ·   '+w['net'])
        self.hint.setText(('仅按需连接。' if w['op'] in ('可选','按需') else '')+(w.get('tip') or self.m.desc(i,self.v,True)))
        with QSignalBlocker(self.ck):self.ck.setChecked(i in done)
        j=self.matches.index(i);self.prev.setEnabled(j>0);self.after.setEnabled(j+1<len(self.matches))
    def move(self,n):
        if self.selected in self.matches:
            j=self.matches.index(self.selected)+n
            if 0<=j<len(self.matches):self.items.setCurrentRow(j)
    def check(self,value):
        if self.selected is None:return
        self.m.set_done(self.v,[self.selected],value)
        self.filter();self.update_routes()
    def ask_selected(self):
        j=self.views.currentIndex()
        if j==0:detail=self.m.modules[self.module]['title']
        elif j==1:detail=self.pick_path.currentText()
        elif j==2:detail=self.m.desc(self.selected,self.v,True) if self.selected is not None else '接线'
        else:detail='任务仿真'
        self.win.ask('请结合本项目 '+TYPES[self.v]+' 版的 assembly.json、固件和器件资料，帮我检查「'+detail+'」，解释作用、实物怎么接和如何验证。')
    def page(self,i):
        if not 0<=i<self.views.count():return
        self.sections.opts[i].setChecked(True)
        self.views.setCurrentIndex(i)
        if getattr(self.win,'studio',None) is self:
            for n,b in enumerate(self.win.tabs):b.setChecked(n==(4 if i==3 else 0))
        if i==3:self.costs.refresh()
        if i==4 and self.live:self.live.ensure()
        if i==4 and self.replay:self.replay.refresh()
        self.next.setText(['接线总览','逐线装配','编译与烧录','开始装配','编译与烧录'][i])
        if i==0 and self.live:self.next.setText('运行仿真')
        if i==4 and self.replay:self.next.setText('重跑验证')
        if i==2 and self.win.ws.info.get('kind') in ('passive','study'):self.next.setText('软件验证')
        self.say(['先看结构和模块作用，再按图接线。','点击图中端点可逐根追线。','请断电操作。勾选只记录人工核对。','区间为估算，手填单价覆盖该项估算。','软件在环，仿真不会操作真实设备。'][i])
        self.hint_controls()
    def advance(self):
        i=self.views.currentIndex()
        if i==0:self.page(4 if self.live else 1)
        elif i==4 and self.replay:self.win.operation('verify')
        elif i in (1,3):self.resume()
        elif self.win.ws.info.get('kind') in ('passive','study'):self.win.operation('verify')
        else:self.win.tab(5)
    def export(self):
        try:
            from .config import available,install_hint
            if not available('pypdf'):raise RuntimeError(install_hint('导出 PDF','pypdf'))
            from .book import make_book
            self.say('正在排版…')
            out=make_book(self.m,self.v)
            self.say('已导出到项目的 exports 目录');open_path(out)
        except Exception as err:self.win.error(str(err))
    def shutdown(self):
        if self.live:self.live.close_worker()
        if self.replay:self.replay.stop()
