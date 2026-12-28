import csv,os,sys,time,re,html,json,shutil,threading,traceback
from pathlib import Path
from .fsops import move_new
from PySide6.QtCore import QTimer,QObject,Signal,Qt,QUrl
from PySide6.QtWidgets import (QMainWindow,QApplication,QStackedWidget,QMessageBox,QLineEdit,QCheckBox,
    QDialog,QDialogButtonBox,QFormLayout,QFileDialog,QListWidget,QListWidgetItem,QAbstractItemView,QInputDialog)
from PySide6.QtGui import QTextDocument,QTextCursor,QShortcut,QKeySequence
from .style import *
from .workspace import Workspace,get_parts,add_part,read_json,save_json,files,create,bind,identify
from .hardware import stamp,binary,current_build
from .assistant import Codex
from . import sensors
from .config import HOME as ROOT, available, install_hint
from .assembly import Model
from .studio import Studio,zoom_controls
from .canvas import Drawing
try: import cv2
except (ImportError,OSError):cv2=None
import numpy as np
import markdown

TABS=[('home','图解工作台'),('cam','实验镜头'),('parts','器件资料'),('board','电路设计'),('box','材料采购'),('flash','烧录调试'),('wave','运行检测'),('log','实验记录')]
class Events(QObject):
    dispatch=Signal(object)
    change=Signal(str,object)
def write_request(text):
    return bool(re.fullmatch(r'(?:请|帮我|直接|开始|执行|重新|自动|现在|给我|立即|\s)*(?:编译并)?(?:烧录|下载程序|刷写)(?:到当前板|到此板|当前固件|程序|固件|并验证|并检测|并校验|[。！!，,\s])*',text.strip()))
def resize_font(w,sz):
    f=w.font();f.setPixelSize(sz);w.setFont(f)
def combo(w=100):
    c=QComboBox()
    c.setSizeAdjustPolicy(QComboBox.AdjustToMinimumContentsLengthWithIcon)
    c.setMinimumWidth(w)
    return c
def inputs(parent,title,keys,values=None):
    d=QDialog(parent);d.setWindowTitle(title);d.setMinimumWidth(495)
    form=QFormLayout(d);form.setContentsMargins(21,22,21,22);form.setSpacing(13)
    fields=[]
    for i,key in enumerate(keys):
        edit=QLineEdit();edit.setMaxLength(700)
        if values:edit.setText(values[i])
        form.addRow(key,edit);fields.append(edit)
    buttons=QDialogButtonBox()
    buttons.addButton('取消',QDialogButtonBox.RejectRole);buttons.addButton('保存',QDialogButtonBox.AcceptRole)
    buttons.accepted.connect(d.accept);buttons.rejected.connect(d.reject)
    form.addRow(buttons)
    return [x.text().strip() for x in fields] if d.exec() else None

class SafeBrowser(QTextBrowser):
    def __init__(self):
        super().__init__();self.setOpenLinks(False)
        self.anchorClicked.connect(lambda u:external(u.toString()))
        self.setLineWrapMode(QTextBrowser.WidgetWidth)
    def loadResource(self,kind,url):
        return None

class Window(QMainWindow):
    def __init__(self,autoconnect=True,hub=None,selected=None):
        super().__init__()
        self.hub=hub
        self.setWindowTitle('BenchLab Studio    ·    工程工作区');self.setWindowIcon(QIcon(svg_icon('brand',size=64)))
        self.resize(1400,755);self.setMinimumSize(1070,665)
        self.events=Events();self.events.dispatch.connect(lambda cb:cb(),Qt.QueuedConnection);self.events.change.connect(self.changed,Qt.QueuedConnection)
        self.bot=None;self.ready=False;self.busy=False;self.streaming=False;self.closing=False
        self.cam_stop=threading.Event();self.cam_stop.set();self.latest=None;self.cam_live=False;self.attached=None
        self.display_timer=QTimer(self);self.display_timer.timeout.connect(self.preview)
        self.global_data=ROOT/'data/settings.json'
        self.prefs=read_json(self.global_data,{})
        self.prefs['version']=3
        self.progress_panel=None;self.focused=False;self.studio=None;self.agv=False;self.drafts={}
        self.plan_dirty=False
        self.retry_plan=QTimer(self);self.retry_plan.setSingleShot(True)
        self.retry_plan.timeout.connect(self.reload_plan)
        outer,self.base=box('bg',0,0,True);self.setCentralWidget(outer)
        side,left=box('side',12,6);side.setFixedWidth(165);self.base.addWidget(side)
        left.addSpacing(10)
        left.addLayout(row(3,mark('brand',30),label('BenchLab','brand'),None))
        left.addSpacing(21);left.addWidget(label('    实验空间','rail'));left.addSpacing(4)
        self.tabs=[]
        for i,(icon,name) in enumerate(TABS):
            if i==5: left.addSpacing(15);left.addWidget(label('    验证与记录','rail'));left.addSpacing(4)
            b=button('   '+name,lambda i=i:self.tab(i),'nav',icon)
            b.setCheckable(True);left.addWidget(b);self.tabs.append(b)
        left.addStretch()
        folder=button('   项目文件夹',lambda:open_path(self.ws.path),'nav','folder')
        left.addWidget(folder);left.addWidget(label('    STUDIO    /    3.3','rail'));left.addSpacing(5)
        body,self.main=box('bg',0,0);self.base.addWidget(body,1)
        top,t=box('top',12,10,True);top.setFixedHeight(64);self.main.addWidget(top)
        t.addSpacing(9);t.addWidget(mark('folder'));self.projects=combo(252);self.projects.setMaximumWidth(420);t.addWidget(self.projects,2)
        if hub:
            self.return_btn=button('项目进度',lambda:hub.leave_engine(True),'plain','home')
            t.insertWidget(1,self.return_btn)
        self.new_btn=button('新对话' if hub else '新项目',hub.new_chat if hub else self.new_project,'plain','plus')
        t.addWidget(self.new_btn);t.addStretch()
        self.usb=label('○  ST-Link 检测中','quiet');self.camera_state=label('○  镜头关闭','quiet')
        t.addWidget(self.usb);t.addWidget(self.camera_state)
        self.refresh=button('',self.refresh_devices,'plain','refresh');self.refresh.setToolTip('刷新 ST-Link、串口与摄像头')
        t.addWidget(self.refresh);t.addSpacing(6)
        self.side=side;self.top=top
        self.chat_toggle=button('Codex 对话',self.toggle_chat,'primary','robot')
        self.chat_toggle.setToolTip('展开或收起本机 Codex 助手    Ctrl+J')
        t.addWidget(self.chat_toggle)
        QShortcut(QKeySequence('Ctrl+J'),self,activated=self.toggle_chat)
        QShortcut(QKeySequence('F5'),self,activated=self.reload_plan)
        QShortcut(QKeySequence('F11'),self,activated=self.focus_mode)
        QShortcut(QKeySequence('Esc'),self,activated=lambda:self.focus_mode() if self.focused else None)
        mainrow=QHBoxLayout();mainrow.setSpacing(0);self.main.addLayout(mainrow,1)
        self.stack=QStackedWidget();mainrow.addWidget(self.stack,1)
        chat,cl=box('chat',20,12);self.chat_frame=chat;chat.setFixedWidth(392);mainrow.addWidget(chat)
        self.make_chat(cl)
        chat.hide()
        self.projects.currentIndexChanged.connect(self.load_project)
        self.populate(selected or self.prefs.get('project','002'))
        self.refresh_devices()
        if autoconnect: self.connect_bot()
        else:
            self.connection.setText('本地')
            self.models.clear()
            self.models.addItem('点连接选择 Codex 模型')
            self.quota.setText('本地功能可用 · 发送前先连接')
    def resizeEvent(self,e):
        if hasattr(self,'chat_frame'):
            self.chat_frame.setFixedWidth(max(337,min(440,int(e.size().width()*.275))))
            self.layout_panels()
        super().resizeEvent(e)
    def layout_panels(self):
        show=self.chat_frame.isHidden()==False
        self.side.setVisible(not self.focused and not (show and self.width()<1300))
        self.top.setVisible(not self.focused)
        self.chat_toggle.setText('收起对话' if show else ('Codex 处理中' if self.streaming else 'Codex 对话'))
        if self.studio:self.studio.expand.setText('退出专注' if self.focused else '专注')
    def toggle_chat(self):
        if self.focused:self.focused=False
        self.chat_frame.setVisible(self.chat_frame.isHidden());self.layout_panels()
    def focus_mode(self):
        if not self.studio or self.stack.currentIndex()!=0:return
        self.focused=not self.focused
        if self.focused:
            self.old_chat=not self.chat_frame.isHidden()
            self.chat_frame.hide()
        else:self.chat_frame.setVisible(getattr(self,'old_chat',False))
        self.layout_panels()
    def async_call(self,work,done,fail=None):
        def execute():
            try:
                data=work()
                if not self.closing:self.events.dispatch.emit(lambda:done(data))
            except Exception as err:
                if not self.closing:self.events.dispatch.emit(lambda e=err:(fail or self.error)(str(e)))
        threading.Thread(target=execute,daemon=True).start()
    def error(self,s):
        self.ws.log('失败  '+str(s))
        from .diagnostics import explain
        QMessageBox.warning(self,'BenchLab',str(s)[:1600]+'\n\n'+explain(s))
    def run(self,work,done=lambda x:None,text='正在处理…'):
        if self.busy or self.streaming:return self.note('请等待当前任务结束')
        self.busy=True;self.lock_ui();self.note(text)
        self.statusBar().showMessage(text)
        def finish(value,failed=False):
            self.statusBar().clearMessage();self.statusBar().hide()
            self.busy=False;self.lock_ui()
            if failed:self.note('任务未完成，详见记录');self.error(value)
            else:self.note('操作完成');done(value)
        self.async_call(work,finish,lambda s:finish(s,True))
    def note(self,msg):
        self.notice.setText(msg)
        if self.busy:
            self.statusBar().show();self.statusBar().showMessage('   '+msg[:110])
        if self.studio and self.stack.currentIndex()==0:self.studio.say(msg)
    def lock_ui(self):
        locked=self.busy or self.streaming
        if self.progress_panel:self.progress_panel.active(self.streaming)
        for w in [self.projects,self.new_btn,self.refresh,self.models,self.net,self.reset_btn]:w.setEnabled(not locked)
        self.net.setEnabled(not locked and bool(os.environ.get('BENCHLAB_SEARCH_SCRIPT')))
        if self.hub:self.return_btn.setEnabled(not locked)
        self.send_btn.setEnabled(self.ready and not self.busy)
        self.send_btn.setIcon(QIcon(svg_icon('stop' if self.streaming else 'send','#ffffff')))
        self.send_btn.setText('停止' if self.streaming else '发送')
        if hasattr(self,'write_btn'): self.write_btn.setEnabled(bool(self.ws.target) and not locked)
        if self.studio and self.studio.live:self.studio.live.audit.setEnabled(not locked)
    def populate(self,selected):
        self.projects.blockSignals(True);self.projects.clear()
        for f in files():
            if read_json(f).get("kind")=="forge":continue
            self.projects.addItem(f.parent.name+'    '+read_json(f)['name'],f.parent.name)
        self.projects.setCurrentIndex(max(0,self.projects.findData(selected)))
        self.projects.blockSignals(False);self.load_project()
    def new_project(self):
        values=inputs(self,'创建实验项目',['项目名','想实现的效果'])
        if not values:return
        from PySide6.QtWidgets import QInputDialog
        from .targets import BOARDS
        choices={b.name+"  ·  "+b.tool:b.key for b in BOARDS.values()}
        option,ok=QInputDialog.getItem(self,"手动创建","主控与开发工具（希望自动选型时可从新对话开始）",list(choices),0,False)
        if not ok:return
        try: self.populate(create(*values,key=choices[option]).name)
        except Exception as e:self.error(e)
    def wiring_model(self):
        if self.ws.info.get("kind") in ("controller","passive"):
            from .pipeline import validate_consistency
            return validate_consistency(self.ws.path)
        return Model(self.ws.path)
    def load_project(self,*args):
        key=self.projects.currentData()
        if not key:return
        if hasattr(self,'ws'):self.drafts[self.ws.path.name]=self.entry.toPlainText()
        if self.studio:self.studio.shutdown()
        self.progress_panel=None;self.focused=False;self.studio=None;self.plan_dirty=False;self.retry_plan.stop()
        self.close_camera()
        self.ws=Workspace(ROOT/'projects'/key,self.events.change.emit)
        from .targets import BOARDS
        self.board_profile=BOARDS.get(self.ws.info.get('board','f103')) if self.ws.info.get("kind") not in ("passive","study") else None
        self.usb_build=bool(self.board_profile and not self.board_profile.legacy)
        self.allow_probe=bool(self.board_profile and self.board_profile.legacy)
        self.tabs[5].setText("   "+("构建与导出" if self.usb_build else TABS[5][1]))
        self.refresh.setToolTip("刷新 ST-Link、串口与摄像头" if self.allow_probe else "刷新串口与摄像头")
        self.prefs['project']=key;save_json(self.global_data,self.prefs)
        self.first=self.ws.info.get('kind')=='tag';self.last_probe=None;self.rom='';self.attached=None
        self.agv=self.ws.info.get('kind')=='agv'
        self.diagram_error=''
        if (self.ws.path/'assembly.json').exists():
            try:self.studio=Studio(self,self.wiring_model())
            except (ValueError,KeyError,TypeError,IndexError,AttributeError,OSError) as err:
                self.diagram_error=str(err)
        self.attach_line.hide();self.entry.setPlainText(self.drafts.get(key,''));self.log_data=''
        self.stack.setUpdatesEnabled(False)
        self.progress_panel=None
        while self.stack.count():
            w=self.stack.widget(0);self.stack.removeWidget(w);w.deleteLater()
        for maker in [self.home,self.camera_page,self.parts_page,self.board_page,self.bom_page,self.flash_page,self.monitor_page,self.log_page]:
            if maker==self.home and self.studio:
                self.stack.addWidget(self.studio)
                self.activity=label('');self.activity.hide()
                continue
            body,l=box('bg',23,15);l.setContentsMargins(24,21,24,22)
            maker(l);l.addStretch()
            self.stack.addWidget(scroll(body))
        self.stack.setUpdatesEnabled(True)
        self.tabs[5].setVisible(self.ws.info.get('kind') not in ('passive','study'))
        self.tab(0);self.render_history();self.lock_ui()
        if not self.studio:self.chat_frame.show()
        self.layout_panels()
        if hasattr(self,'devices'):self.show_devices(self.devices)
    def reload_plan(self):
        """Replace only the drawing and checklist. Keep the chat, camera and current project."""
        if self.closing:return
        if self.streaming or self.busy:
            self.plan_dirty=True;self.retry_plan.start(500);return
        self.plan_dirty=False;self.retry_plan.stop()
        active=self.stack.currentIndex()
        old=self.studio
        page=old.views.currentIndex() if old else 0
        self.diagram_error=''
        replacement=None
        if (self.ws.path/'assembly.json').exists():
            try:replacement=Studio(self,self.wiring_model())
            except (ValueError,KeyError,TypeError,IndexError,AttributeError,OSError) as e:
                self.diagram_error=str(e)
        if old:old.shutdown()
        prev=self.stack.widget(0)
        self.stack.setUpdatesEnabled(False)
        self.stack.removeWidget(prev)
        self.studio=replacement
        self.progress_panel=None
        if (self.ws.path/'io.json').exists():
            self.io_test.setVisible(True)
            self.tag_label.setText("等待读取应用输入、输出与外设状态。" if self.allow_probe else "现场结果需另行核实和记录。")
            self.bind_btn.hide()
            self.heart.setText("先核对供电与接线。运动机构应先脱离负载，独立断开动力。")

        if replacement:
            self.stack.insertWidget(0,replacement)
            self.activity=label('');self.activity.hide()
            if old:
                if old.module in replacement.m.modules:replacement.pick_mod(old.module)
                if old.m.key==replacement.m.key and old.selected is not None:
                    replacement.selected=old.selected;replacement.filter()
                replacement.page(min(page,replacement.views.count()-1))
            self.photo_ref.m=replacement.m
            self.ref_head.show()
            self.photo_compare(self.pair.isChecked())
        else:
            self.focused=False
            self.pair.setChecked(False);self.ref_head.hide();self.photo_ref.hide();self.ref_bar.hide()
            body,l=box('bg',23,15);self.home(l);l.addStretch()
            self.stack.insertWidget(0,scroll(body))
        prev.deleteLater()
        self.stack.setCurrentIndex(active)
        if active==4 and replacement:self.tab(4)
        elif active:self.tab(active)
        elif replacement:replacement.page(replacement.views.currentIndex())
        else:self.tab(0)
        self.stack.setUpdatesEnabled(True)
        self.refresh_bom();self.board_view();self.layout_panels()
        self.note('接线图待修复，请看项目首页' if self.diagram_error else '已从项目文件更新图纸和材料')
    def tab(self,index):
        if index==5 and self.ws.info.get('kind') in ('passive','study'):
            self.note('该项目没有目标固件。')
            return
        if self.focused and index:self.focus_mode()
        if self.studio and index==4:
            self.stack.setCurrentIndex(0);self.studio.page(3)
            for i,b in enumerate(self.tabs):b.setChecked(i==4)
            return
        if self.studio and index==1 and hasattr(self,'photo_ref'):self.refresh_reference()
        if self.studio and index==0 and self.studio.views.currentIndex()==3:self.studio.page(0)
        for i,b in enumerate(self.tabs):b.setChecked(i==index)
        self.stack.setCurrentIndex(index)
    def badge(self,w,text,kind):
        w.setText(text);w.setObjectName(kind);w.style().unpolish(w);w.style().polish(w)
    def refresh_devices(self):
        if self.busy or self.streaming:return
        self.refresh.setEnabled(False)
        probe=self.ws.probe if self.allow_probe else None
        def check():
            if probe:
                try: info=probe.devices()
                except Exception as e:info={'stlink':[],'ports':[],'error':str(e)}
            else:
                info={'stlink':[],'ports':[]}
                try:
                    from serial.tools import list_ports
                    info['ports']=[p.device for p in list_ports.comports()]
                except (ImportError,OSError):pass
            try: info['cams']=sensors.cameras()
            except Exception as e: info['cams']=[];info['camera_error']=str(e)
            return info
        self.async_call(check,self.show_devices)
    def show_devices(self,info):
        self.devices=info;self.refresh.setEnabled(not self.busy and not self.streaming)
        self.cam_list.setToolTip(info.get('camera_error','选择一个本地视频设备'))
        found=len(info['stlink'])
        if found!=1 or (self.ws.target and self.ws.target['sn'] not in info['stlink']):self.disarm()
        self.badge(self.usb,('●  ST-Link  × '+str(found)) if found else ('○  探针异常' if info.get('error') else '○  ST-Link 未接入'),'badge' if found else 'quiet')
        self.usb.setToolTip(info.get('error','仅检测下载器，目标板需单独读取'))
        if not self.allow_probe:
            self.badge(self.usb,self.board_profile.short+"  ·  文件交付" if self.usb_build else "无主控调试","quiet")
            self.usb.setToolTip("未探测目标板，未启用烧录。")
        for c,values in [(self.cam_list,info['cams']),(self.ports,info['ports'])]:
            old=c.currentText();c.clear();c.addItems(values)
            if old in values:c.setCurrentText(old)
            elif c is self.cam_list:
                c.setCurrentIndex(0 if len(values)==1 else -1)
        self.badge(self.camera_state,'●  本地预览' if self.cam_live else ('○  镜头待开启' if self.cam_list.currentIndex()>=0 else '○  镜头关闭'),'badge' if self.cam_live else 'quiet')
        if self.allow_probe:self.scan_text.setText(info.get('error') or ('检测到 %d 个下载器。请只保留一个，并核对目标。'%found if found else '暂未发现 ST-Link。可先编译或运行离线仿真。'))
    def changed(self,kind,payload):
        if self.progress_panel and kind in ('file','build','design','verify','simulate'):
            self.progress_panel.refresh()
        if kind=='log':
            self.terminal.appendPlainText(payload)
            if self.busy or self.streaming:self.note(payload[17:140].strip())
            self.activity.setText(payload[:100])
            self.flash_log.setText(payload[:180])
        if kind=='probe':
            self.last_probe=payload
            self.probe_text.setText(f"0x410   /   {payload['size']} KiB   /   {payload['volts']} V   /   UID …{payload['uid'][-8:]}\nPA   {payload['PA']}       PB   {payload['PB']}")
            self.arm.setEnabled(True)
        if kind=='disarm':self.disarm()
        if kind=='sample':self.show_sample(payload)
        if kind=='file':
            if payload in ('bom.csv','assembly.json'):self.refresh_bom()
            if payload in ('board.json','assembly.json','prices.json'):
                self.plan_dirty=True;self.retry_plan.start(160)
                if payload!='prices.json':
                    self.disarm();self.last_probe=None;self.arm.setEnabled(False)
                    if self.studio:self.studio.setEnabled(False)
            if (payload.startswith('firmware/') or payload in ('scenarios.json','checks.json')) and self.studio and getattr(self.studio,'replay',None):
                self.studio.replay.refresh()
            if payload.startswith('firmware/'):self.build_status.setText('源码已更新，待编译')
            if payload.startswith('firmware/') and self.studio and self.studio.live:self.studio.live.source_changed()
            if payload=='board.json':self.board_note.setText('源文件已更新，重新生成后再使用预览。')
        if kind in ('build','design','simulate','verify'):
            if kind!='design':self.build_status.setText(payload)
            if kind in ('verify','simulate') and (self.ws.path/'design/board.epcb2').exists():
                self.board_view()
                if self.studio and getattr(self.studio,'replay',None):self.studio.replay.refresh()
            if kind=='design':self.board_view();self.board_note.setText(payload)
            if kind!='design' and self.studio and self.studio.live:self.studio.live.built()
    def home(self,l):
        l.addLayout(row(label(self.ws.info['name'],'title',True),label('项目  '+self.ws.path.name,'badge')))
        if self.diagram_error:l.addWidget(label('接线数据待修复。'+self.diagram_error,'warn',True))
        c,x=box('card',16,10)
        x.addLayout(row(label('接线总图' if self.first else '项目目标','h2'),None,button('装配指南' if self.first else '项目文档',self.guide,'plain','log'),button('电路与 PCB',lambda:self.tab(3),'plain','board')))
        if self.first:
            pic=Picture(240);pic.setFixedHeight(271);pic.load(self.ws.path/'wiring.svg');x.addWidget(pic)
            x.addLayout(row(label('PB5  ·  单标签  ·  取板上 3.3 V','muted'),None,label('未知模块保持断电','warn')))
        else:
            x.addWidget(label(self.ws.info['goal'] or '在右侧告诉 Codex 你的项目目标。','muted',True))
            x.addWidget(button('让 Codex 开始设计',lambda:self.ask('请按本项目的目标选型，输出接线、材料清单、图纸和可编译的固件。'),'primary'))
        l.addWidget(c)
        c,x=box('card',17,8)
        if self.ws.info.get('kind') in ('passive','study'):
            x.addWidget(label('当前工程没有固定主控固件。可通过工程对话整理说明、材料与验证方案。','muted',True))
            l.addWidget(c);self.activity=label('等待继续设计','small',True);l.addWidget(self.activity);return
        if self.ws.info.get('kind')=='generic':
            from .progress_panel import ProgressPanel
            self.progress_panel=ProgressPanel(self)
            l.addWidget(self.progress_panel)
            self.activity=label('未连接实物，软件验证可独立执行。','small',True)
            l.addWidget(self.activity)
            return
        x.addLayout(row(label('实验步骤','h2'),None,label('STM32F103C8 / CB','small')))
        for num,title,sub,target in [('01','备料与接线','检查库存，先搭面包板',4),('02','编译与烧录','锁定目标并自动备份',5),('03','运行检测','读回心跳与标签' if self.first else '检查心跳和外设',6)]:
            btn=button('进入',lambda index=target:self.tab(index),'plain','arrow')
            x.addLayout(row(label(num,'badge'),label(title,'h3'),label(sub,'muted',True),None,btn))
        l.addWidget(c)
        self.activity=label((self.ws.logs().splitlines() or ['本地项目已就绪'])[ -1][:100],'small',True);l.addWidget(self.activity)
    def guide(self):
        if self.agv and self.studio:
            from .guide import Guide
            dialog=Guide(self);dialog.exec();dialog.deleteLater()
            return
        pages=sorted(self.ws.path.glob('*.md'))
        if not pages:
            return self.ask('请根据该项目写一份含接线和测试步骤的装配指南，保存为 装配与验收.md。')
        d=QDialog(self);d.setWindowTitle('装配与项目文档');d.resize(790,640)
        layout=QVBoxLayout(d);area=SafeBrowser()
        area.setMarkdown('\n\n'.join(p.read_text(encoding='utf-8-sig') for p in pages))
        layout.addWidget(area);layout.addWidget(button('关闭',d.accept));d.exec()
    def camera_page(self,l):
        l.addLayout(row(label('实验镜头','title'),None,button('刷新',self.refresh_devices,'','refresh')))
        c,x=box()
        self.cam_list=combo(155);self.cam_list.setPlaceholderText('选择设备')
        self.cam_btn=button('开启预览',self.toggle_camera,'primary','cam')
        self.cam_size=combo(125);self.cam_size.addItems(['1080p 细节','720p 预览','480p 动作'])
        x.addLayout(row(self.cam_list,self.cam_size,self.cam_btn,button('导入照片',self.import_photo)))
        self.view=Picture(288);self.view.tapped.connect(self.pick)
        from .diagram import AssemblyCanvas
        from .studio import zoom_controls
        self.photo_ref=AssemblyCanvas(self.studio.m if self.studio else None);self.photo_ref.hide()
        self.pair=QCheckBox('对照接线图');self.pair.toggled.connect(self.photo_compare)
        self.ref_note=label('','small',True)
        self.ref_bar,self.refline=box('',0,5,True)
        self.refline.addLayout(row(button('上一步',lambda:self.photo_move(-1),'plain'),button('下一步',lambda:self.photo_move(1),'plain'),None,zoom_controls(self.photo_ref),gap=3))
        self.ref_bar.hide()
        self.ref_head,head=box('',0,5,True)
        head.addLayout(row(self.pair,self.ref_note,None,button('返回逐线装配',lambda:(self.tab(0),self.studio.page(2)),'plain','board')))
        x.addWidget(self.ref_head);self.ref_head.setVisible(bool(self.studio))
        both=row(self.view,self.photo_ref,gap=8);both.setStretch(0,1);both.setStretch(1,1)
        x.addLayout(both);x.addWidget(self.ref_bar)
        self.cam_tip=label('本地预览。看丝印用 1080p，检测闪烁建议用 480p。点击画面选取 LED。','muted',True);x.addWidget(self.cam_tip)
        x.addLayout(row(button('保存照片',self.snapshot),button('附到对话',lambda:self.snapshot(True),'primary'),button('测明暗  4 秒',self.measure_light)))
        l.addWidget(c)
        l.addWidget(label('先断电再检查接线。让丝印、引脚和电源轨都进入画面。发送附图后，Codex 可以根据照片和手册协助核对。','muted',True))
    def photo_compare(self,active):
        self.photo_ref.setVisible(active);self.ref_bar.setVisible(active);self.refresh_reference()
    def photo_move(self,n):
        if self.studio:
            self.studio.move(n);self.refresh_reference()
    def refresh_reference(self):
        s=self.studio
        if not s:return
        self.photo_ref.v=s.v;self.photo_ref.fit();self.photo_ref.display(s.selected)
        self.ref_note.setText(s.m.desc(s.selected,s.v,True) if s.selected is not None else '清除筛选后可选线')
    def toggle_camera(self):
        if self.cam_live:return self.close_camera()
        i=self.cam_list.currentIndex()
        if i<0:return self.error('请先选择摄像头。')
        device=self.cam_list.currentText()
        capture_size=[(1920,1080),(1280,720),(640,480)][self.cam_size.currentIndex()]
        self.cam_size.setEnabled(False)
        self.cam_stop=stop=threading.Event();self.cam_live=True;self.latest=None
        self.view.spot=None;self.cam_list.setEnabled(False);self.cam_btn.setText('关闭预览')
        self.display_timer.start(80);self.badge(self.camera_state,'●  本地预览','badge')
        def put(frame):
            if not stop.is_set():self.latest=frame
        def failed(s):
            if self.cam_stop is stop and not stop.is_set():
                self.close_camera();self.error(s)
        def capture():
            current=sensors.cameras()
            if i>=len(current) or current[i]!=device: raise RuntimeError('镜头列表已改变，请刷新后重新选择')
            sensors.stream(i,stop,put,capture_size)
        self.async_call(capture,lambda _:None,failed)
    def close_camera(self):
        self.cam_stop.set();self.display_timer.stop();self.latest=None;self.presented=None;self.cam_live=False
        if hasattr(self,'cam_list'):
            self.cam_list.setEnabled(True);self.cam_size.setEnabled(True);self.cam_btn.setText('开启预览')
            self.view.image=None;self.view.spot=None;self.view.update()
            self.badge(self.camera_state,'○  镜头关闭','quiet')
    def preview(self):
        if self.latest is not None:
            frame=self.latest
            if frame is not getattr(self,'presented',None):
                self.presented=frame
                self.view.show_frame(frame)
    def pick(self,x,y):
        self.view.spot=(x,y);self.view.update()
        self.cam_tip.setText('已选检测点，可开始测量。保持镜头稳定，避免反光。')
    def import_photo(self,attach=False):
        path,_=QFileDialog.getOpenFileName(self,'选择本机照片','','Images (*.jpg *.jpeg *.png *.bmp *.webp)')
        if not path:return
        if cv2 is None:return self.error(install_hint('导入照片','OpenCV'))
        img=cv2.imdecode(np.fromfile(path,dtype=np.uint8),cv2.IMREAD_COLOR)
        if img is None:return self.error('无法解码图片')
        if attach:return self.save_photo(img,True)
        self.close_camera();self.latest=img;self.preview()
        self.cam_tip.setText('已导入本地静态照片。仍未发送给 Codex。')
    def save_photo(self,img,attach=False):
        p=self.ws.path/'photos'/(stamp()+'.jpg');p.parent.mkdir(exist_ok=True)
        ok,buffer=cv2.imencode('.jpg',img,[cv2.IMWRITE_JPEG_QUALITY,94])
        if not ok:return self.error('无法编码照片')
        p.write_bytes(buffer.tobytes())
        self.ws.log('已保存本地照片  '+p.name)
        if attach:
            self.attached=p;self.attach_line.show()
            if self.chat_frame.isHidden():self.toggle_chat()
            self.attach_text.setText(f'附图   {img.shape[1]} × {img.shape[0]}   ·   发送后交给模型')
            if not self.entry.toPlainText():self.ask('请根据照片核对器件丝印和接线，查本地手册，列出上电前还需确认的地方。')
    def snapshot(self,attach=False):
        if self.latest is None:return self.error('没有可用画面')
        self.save_photo(self.latest,attach);self.cam_tip.setText('照片已保存到本项目 photos 文件夹')
    def detach(self):
        self.attached=None;self.attach_line.hide()
    def measure_light(self):
        if not self.cam_live or not self.view.spot:return self.error('请开启预览并点选 LED')
        spot=self.view.spot
        def measure():
            samples=[];t=time.monotonic()+4;last=None
            while time.monotonic()<t:
                img=self.latest
                if img is not None and img is not last:samples.append(sensors.brightness(img,*spot));last=img
                time.sleep(.03)
            return sensors.flash_count(samples)
        def done(value):self.cam_tip.setText(value);self.ws.log('光学采样  '+value)
        self.cam_tip.setText('正在采样…');self.run(measure,done,'正在检测 LED…')
    def parts_page(self,l):
        l.addLayout(row(label('器件资料','title'),None,button('新建档案',lambda:self.edit_part(False),'primary','plus')))
        self.query=QLineEdit();self.query.setPlaceholderText('搜索型号、功能、引脚或电压…');l.addWidget(self.query)
        self.parts=QListWidget();self.parts.setFixedHeight(201);l.addWidget(self.parts)
        c,x=box();self.part_title=label('','h2');self.part_info=label('','',True)
        x.addWidget(self.part_title);x.addWidget(self.part_info)
        x.addLayout(row(button('本地手册',self.open_pdf),button('资料网页',self.part_web),button('编辑',lambda:self.edit_part(True)),button('关联 PDF',self.link_pdf),None))
        x.addWidget(button('请 Codex 核对引脚和供电',lambda:self.ask('请核对 '+self.part_title.text()+' 的引脚、供电、接法和风险。优先查本地手册并给出页码。'),'choice','code'))
        l.addWidget(c);self.query.textChanged.connect(self.update_parts)
        self.parts.currentItemChanged.connect(self.select_part);self.update_parts()
    def update_parts(self):
        self.parts.clear()
        q=self.query.text().casefold()
        for name,v in get_parts().items():
            if q not in (name+' '+str(v)).casefold():continue
            item=QListWidgetItem(name+'     ·     '+v['type']);item.setData(Qt.UserRole,name);self.parts.addItem(item)
        self.parts.setCurrentRow(0)
    def select_part(self,*args):
        item=self.parts.currentItem()
        name=item.data(Qt.UserRole) if item else ''
        part=get_parts().get(name,{})
        self.part_title.setText(name)
        self.part_info.setText('\n\n'.join(part[k] for k in ('voltage','pins','note') if part.get(k)) or '没有匹配的记录')
    def edit_part(self,edit):
        name=self.part_title.text() if edit else ''
        orig=get_parts().get(name,{})
        keys=['type','voltage','pins','note','url']
        values=inputs(self,'器件档案',['型号','类型','供电','引脚','备注','资料网址'],[name]+[orig.get(k,'') for k in keys])
        if not values or not values[0]:return
        if name!=values[0] and values[0] in get_parts():return self.error('已存在该型号，请使用编辑')
        add_part(values[0],dict(zip(keys,values[1:]),pdf=orig.get('pdf','')))
        self.query.setText(values[0]);self.update_parts()
    def open_pdf(self):
        pdf=get_parts().get(self.part_title.text(),{}).get('pdf')
        if pdf and (ROOT/'manuals'/Path(pdf).name).is_file():open_path(ROOT/'manuals'/Path(pdf).name)
        else:self.part_info.setText(self.part_info.text().split('【缺少手册】')[0].rstrip()+'\n\n【缺少手册】点「资料网页」查看来源，取得 PDF 后点「关联 PDF」。')
    def part_web(self):
        url=get_parts().get(self.part_title.text(),{}).get('url')
        if url:external(url)
        else:self.note('尚未填写资料网址')
    def link_pdf(self):
        name=self.part_title.text()
        if not name:return
        p,_=QFileDialog.getOpenFileName(self,'选择本地手册','','PDF (*.pdf)')
        if not p:return
        pdf=stamp()+'.pdf';shutil.copyfile(p,ROOT/'manuals'/pdf);part=get_parts()[name];part['pdf']=pdf
        add_part(name,part);self.note('已导入本地手册')
    def board_page(self,l):
        l.addLayout(row(label('电路设计','title'),None,button('重新生成',lambda:self.operation('design'),'primary','refresh')))
        c,x=box()
        self.drawing=combo(170);self.drawing.addItems(['PCB 元件面','原理图 · 网络标号']+(['首版接线图'] if self.first else []))
        self.dwg=Drawing();self.dwg.tapped.connect(self.follow_board)
        x.addLayout(row(self.drawing,None,zoom_controls(self.dwg),button('设计文件',lambda:open_path(self.ws.path/'design'),'','folder')))
        self.drawing.currentIndexChanged.connect(self.board_view)
        x.addWidget(self.dwg)
        self.board_note=label('本地直插板设计。先核对实物脚距、封装和方向，完成完整 DRC 后再打样。','muted',True)
        x.addWidget(self.board_note)
        x.addLayout(row(button('打开大图',lambda:open_path(self.dwg_file)),button('修改设计',lambda:self.ask('请读取 board.json，核查原理图与布线，按以下要求修改后重新生成并检查：'))))
        l.addWidget(c);self.board_view()
        l.addWidget(label('滚轮缩放，拖动平移，双击复位。设计文件包含嘉立创 EDA 专业版 PCB、网表、焊盘表和 SVG。仅支持单层走线、圆形通孔焊盘。','small',True))
    def follow_board(self,kind,net):
        if self.studio and net in self.studio.m.by_net and not self.plan_dirty:
            self.tab(0);self.studio.variant(1);self.studio.set_map(2);self.studio.focus_path(kind,net)
    def board_view(self,*args):
        self.dwg_file=[self.ws.path/'design/pcb.svg',self.ws.path/'design/schematic.svg',self.ws.path/'wiring.svg'][self.drawing.currentIndex()]
        self.dwg.setVisible(self.dwg_file.exists())
        if self.dwg_file.exists():
            try:
                self.dwg.load(self.dwg_file,self.studio.m if self.studio else None)
                if self.dwg.clicks:self.board_note.setText('点焊盘或引脚切换到 PCB 版追线。同名网络相连。制作前请复核封装、脚距与方向并完成完整 DRC。')
                elif self.studio and self.drawing.currentIndex()!=2:self.board_note.setText('当前图纸与接线数据不匹配，核对后重新生成。')
                else:self.board_note.setText('按实物复核方向、封装、脚距和供电。制作前请完成完整 DRC。')
            except (ValueError,OSError) as err:self.dwg.hide();self.board_note.setText(str(err))
        else:self.board_note.setText('请在对话里描述电路，生成 board.json 后点击重新生成。')
    def bom_page(self,l):
        l.addLayout(row(label('材料采购','title'),None,button('打开清单',lambda:open_path(self.ws.path/'bom.csv'),'','folder')))
        l.addWidget(label('勾选手头已有或已到货的材料。比价时把运费和起订量算进去，链接只打开商品页。','muted',True))
        w,self.bom_rows=box('card',15,6);l.addWidget(w);self.refresh_bom()
        l.addWidget(button('让 Codex 查价与补齐清单',lambda:self.ask('请查本项目材料，按现有库存列出需要补齐的零件，优先同店低成本方案，给出链接。区分商家报价和未核实线索。'),'choice','box'))
    def refresh_bom(self):
        x=self.bom_rows
        while x.count():
            item=x.takeAt(0)
            if item.widget():item.widget().deleteLater()
        p=self.ws.path/'bom.csv'
        if not p.exists():
            x.addWidget(label('材料表为空，请在对话中描述项目。','muted'));return
        f=self.ws.path/'inventory.json'
        states=read_json(f,{})
        def set_item(k,v):
            states[k]=v;save_json(f,states)
        with p.open(encoding='utf-8-sig',newline='') as handle:
            for data in list(csv.reader(handle))[1:]:
                if len(data)!=6:continue
                name,spec,count,channel,url,desc=data
                key=name+' '+spec
                card,line=box('',3,2)
                ck=QCheckBox(name+'  × '+count);ck.setChecked(states.get(key,channel=='已备'))
                ck.toggled.connect(lambda state,k=key:set_item(k,state))
                link=button(channel,lambda url=url:external(url),'plain') if url else label(channel,'small')
                line.addLayout(row(ck,label(spec,'h3',True),None,link))
                line.addWidget(label('       '+desc,'small',True))
                x.addWidget(card)
    def operation(self,action):
        if action=='probe':self.disarm();self.last_probe=None;self.arm.setEnabled(False)
        def done(val):
            if isinstance(val,str):self.note('已完成，详见实验记录')
            if action=='deploy':self.tab(6)
        self.run(lambda:self.ws.software(action),done,{'deploy':'正在备份、写入和校验，请勿拔线','build':'正在编译固件…','probe':'正在读取芯片…','design':'正在检查电路与源文件…'}.get(action,'检测中…'))
    def flash_page(self,l):
        b=self.board_profile
        l.addWidget(label('构建与导出' if self.usb_build else '烧录调试','title'))
        if self.usb_build:
            from .target_ui import badge
            l.addWidget(badge(self,b.key))
        c,x=box()
        x.addLayout(row(mark('code'),label('固件构建','h2'),None,label(b.tool if b else '无主控','badge')))
        r=read_json(self.ws.path/'build/result.json',{})
        self.build_status=label(('已有固件  ·  %s B  ·  %s'%(r['bytes'],r['sha256'][:12])) if r else '待编译','muted',True)
        if r and not current_build(self.ws.path,r):self.build_status.setText('源码或编译产物已变更，请重新编译')
        x.addWidget(self.build_status)
        btns=[button('编译',lambda:self.operation('build'),'primary','play'),button('源码',lambda:open_path(self.ws.path/'firmware'),'','folder')]
        self.io_test=button('固件回放' if self.usb_build else 'ARM 自检',self.sim)
        self.io_test.setVisible(bool(self.first or self.agv or self.ws.info.get('kind')=='controller' or (self.ws.path/'io.json').exists()))
        btns.insert(1,self.io_test)
        if self.agv and self.studio:btns.insert(2,button('任务仿真',lambda:(self.tab(0),self.studio.page(4))))
        x.addLayout(row(*btns,None));l.addWidget(c)
        if not self.allow_probe:
            self.scan_text=label("")
            self.probe_text=label("")
            self.arm=QCheckBox()
            self.arm.setEnabled(False)
            self.write_btn=button("未开放写入",None)
            self.write_btn.setEnabled(False)
            self.flash_log=label("")
            if self.usb_build:
                c,x=box()
                out=b.deliverable
                x.addLayout(row(mark('box'),label("文件交付","h2"),None,label(out,"badge")))
                x.addWidget(label(b.boundary,"muted",True))
                x.addWidget(label("本页不自动写入实物。"+b.boot+"先核对目标板和当前程序备份，再使用对应工具。","tip",True))
                self.package_btn=button("导出板卡固件包",self.package_board,"plain","box")
                self.package_btn.setToolTip("仅包含对应镜像、清单与校验值。无调试文件，不写入硬件。")
                x.addLayout(row(self.package_btn,button("打开构建目录",self.output_dir,"plain","folder"),None))
                self.flash_log=label("匹配的固件、场景与接线图通过软件验证后，可打开本次构建目录。","small",True)
                x.addWidget(self.flash_log);l.addWidget(c)
            return
        c,x=box()
        x.addLayout(row(mark('flash'),label('目标板与写入','h2'),None,button('读取目标',lambda:self.operation('probe'),'','refresh')))
        self.scan_text=label('正在检查探针…','muted',True);x.addWidget(self.scan_text)
        self.probe_text=label('仅支持 STM32F103C8 / CB，BOOT0 置低，使用 SWD。','',True);x.addWidget(self.probe_text)
        self.arm=QCheckBox('已核对 F103C8/CB、接线、3.3 V 供电和负载，锁定此板')
        if self.agv:
            x.addWidget(label('先把动力正线断开，架空驱动轮，移除货盘。只给主控逻辑供电。先验证急停、限位和传感器，再分阶段测试执行器。','warn',True))
            self.arm.setText('已核对 F103C8/CB、接线和逻辑电源，动力已物理断开，锁定此板')
        self.arm.setEnabled(False);self.arm.toggled.connect(self.arm_board);x.addWidget(self.arm)
        x.addWidget(label('先备份主闪存，再写空白页并切换启动向量。原程序会停止运行。最后复位、全片校验和心跳检查。备份不含选项字节或外部存储。','muted',True))
        self.write_btn=button('编译并烧录',self.deploy,'primary','flash')
        x.addLayout(row(self.write_btn,button('查看备份',lambda:open_path(self.ws.path/'backups')),None))
        l.addWidget(c)
        self.flash_log=label('可直接点烧录，也可锁定目标后在对话里说“请烧录并验证”。','small',True);l.addWidget(self.flash_log)
    def package_board(self):
        from .target_kit import package
        try:
            result=package(self.ws.path)
            path=Path(result["file"])
            self.flash_log.setText("已读回 "+path.name+"　 SHA-256 "+result["sha256"][:16]+" · 未写入设备")
            open_path(path.parent)
        except Exception as err:self.flash_log.setText(str(err))
    def output_dir(self):
        from .evidence import check
        ok,msg=check(self.ws.path)
        if not ok:
            self.flash_log.setText(msg+"。请先点「固件回放」。")
            return
        open_path(self.ws.path/'build')
    def arm_board(self,checked):
        self.ws.target=dict(self.last_probe) if checked and self.last_probe else None
        self.write_btn.setEnabled(bool(self.ws.target) and not self.busy and not self.streaming)
    def disarm(self):
        self.ws.target=None;self.ws.can_write=False;self.arm.setChecked(False);self.write_btn.setEnabled(False)
    def deploy(self):
        if not self.ws.target:return
        self.ws.can_write=True;self.operation('deploy')
    def sim(self):
        def execute():
            return self.ws.software('simulate')
        def done(value):
            self.build_status.setText(value)
            if self.studio:self.studio.say(value)
        self.run(execute,done,'正在重新编译并运行目标固件回放…')
    def view_model(self,mode=0,start=0):
        if self.busy or self.streaming:return self.note('请等待本轮任务完成')
        if not self.studio or not self.agv:return
        live=self.studio.live;paused=bool(live and live.tick.isActive())
        if paused:live.tick.stop()
        view=None
        try:
            from .orbit import ThreeD
            view=ThreeD(self,mode,start)
            view.exec()
        except Exception as exc:
            self.error('未能启动三维视图。可继续使用整机外观和试车回放。\n'+str(exc))
        finally:
            if view:view.dispose();view.deleteLater()
            if paused and self.studio and self.studio.live is live and live.isVisible():live.ensure()
    def replay_drive(self):
        if self.busy:return self.note('请等待本轮任务完成')
        from .replay import read_run,Replay
        try:run=read_run(self.ws.path)
        except (ValueError,OSError,TypeError,KeyError) as err:return self.error(str(err))
        live=self.studio.live if self.studio else None
        if live and live.proc:live.tick.stop()
        view=Replay(self,run)
        try:view.exec()
        finally:
            view.deleteLater()
            if live and self.studio and self.studio.live is live and live.isVisible():live.ensure()
    def monitor_page(self,l):
        l.addLayout(row(label('运行检测','title'),None,button('读心跳',lambda:self.operation('monitor'),'primary','wave')
                        if self.allow_probe else label('现场记录','quiet')))
        self.heart=label('读取两次心跳，检查程序是否在向前运行。','muted',True)
        self.tag_label=label('尚未读取到标签','h3',True)
        self.bind_btn=button('绑定档案',self.bind_tag);self.bind_btn.setEnabled(False)
        if self.ws.info.get('kind') in ('controller','generic','passive','study'):
            self.bind_btn.hide()
            self.tag_label.setText("等待读取应用输入、输出与外设状态。" if (self.ws.path/'io.json').exists() else "尚无运行采样。")
            if (self.ws.path/'io.json').exists():self.heart.setText("先核对供电与接线。运动机构应先脱离负载，独立断开动力。")
        if self.agv:
            from .commission import Commission
            self.signals=Commission(self)
            self.heart.setText('实测时请物理断开动力，架空驱动轮。SWD 读取两次心跳，串口仅接收 BL2。')
            self.tag_label.hide();self.bind_btn.hide()
            l.addWidget(self.heart);l.addWidget(self.signals)
        elif self.allow_probe:
            self.signals=None
            c,x=box()
            x.addLayout(row(label('SWD 采样','h2'),None,label('SRAM    0x20000000','quiet')))
            x.addWidget(self.heart);x.addWidget(self.tag_label)
            x.addLayout(row(self.bind_btn,button('查看资料',lambda:self.tab(2)),None));l.addWidget(c)
        else:
            self.signals=None
            self.heart.setText("此板卡不读取 ST-Link 心跳。可在接线图检查各信号，并用现场实测表记录复核结果。"
                               if self.usb_build else "请对照本次实验的测量要求记录数据。")
            self.tag_label.setText("传感器和逻辑回放不能替代真实板卡写入验证。")
            l.addWidget(self.heart);l.addWidget(self.tag_label)
        c,x=box()
        x.addWidget(label('串口与现场采样','h2'))
        self.ports=combo(100);self.baud=combo(95);self.baud.addItems(['115200','9600','57600','38400','19200','4800'])
        x.addLayout(row(self.ports,self.baud,button('串口采样  4 秒',self.serial_test)))
        x.addLayout(row(button('检测 LED',lambda:self.tab(1),'','cam'),button('麦克风测音  2 秒',lambda:self.run(sensors.microphone,self.sensed,'正在采样声音…'),'','wave')))
        self.sensed_text=QPlainTextEdit();self.sensed_text.setReadOnly(True);self.sensed_text.setObjectName('terminal');self.sensed_text.setFixedHeight(95);self.sensed_text.setPlainText('串口只收不发。麦克风只计算频率，不保存录音。')
        x.addWidget(self.sensed_text);l.addWidget(c)
        l.addWidget(label('串口采样只用于已确认的调试串口，打开串口可能改变控制线。音量和亮度是辅助证据。','small',True))
    def serial_test(self):
        port,rate=self.ports.currentText(),self.baud.currentText()
        def sample():
            raw=sensors.serial_sample(port,rate)
            if not self.agv:return raw
            from .telemetry import parse_lines
            report=parse_lines(raw)
            report['source']='UART'
            dest=self.ws.path/'samples'/(stamp()+'-BL2.json')
            save_json(dest,report)
            return report
        def complete(value):
            if not self.agv:return self.sensed(value)
            self.heart.setText(value['summary']);self.tag_label.setText(value['detail'])
            self.signals.show_readings(value['frames'],'实物   ·   UART   '+port,'UART/'+port)
            self.sensed(value['summary']+'\n'+value['detail']+'\n已保存到 samples 目录')
        self.run(sample,complete,'正在读取串口…')
    def sensed(self,value):
        self.sensed_text.setPlainText(value);self.ws.log('现场采样  '+value[:450])
    def show_sample(self,res):
        self.heart.setText(f"心跳  {res['first']} → {res['tick']}     ·     {res['detail']}")
        self.rom=res.get('rom','')
        self.bind_btn.setEnabled(bool(self.rom))
        if self.agv:
            if not res.get('agv'):
                self.signals.clear('当前运行的固件没有报告 BL2 搬运车状态，请核对板卡与固件。')
                return
            frames=[res['previous'],res['agv']] if 'previous' in res else [res['agv']]
            self.signals.show_readings(frames,'实物   ·   SWD 两次心跳','SWD/'+res['uid'])
            return
        if (self.ws.path/'io.json').exists():
            from .io_plan import normalize
            from .io_fixture import labels
            spec=normalize(read_json(self.ws.path/'io.json'))
            values=res.get('io')
            if not values:
                self.tag_label.setText("当前心跳没有 I/O 字段。请核对实物固件和工程版本。")
                return
            active=labels(spec["inputs"],values["inputs"]) or "无"
            state=spec.get("states",{}).get(str(values["state"]),str(values["state"]))
            lines=["按当前映射解读，先确认板上版本一致。","状态  "+state+"    /    有效输入  "+active]
            if spec["servo"]:lines.append("位置指令  "+str(values["servo"])+" µs，仅为发出的指令。")
            if spec["leds"]:lines.append("指示灯  "+(labels(spec["leds"],values["leds"]) or "全部灭"))
            if spec["oled"]:lines.append("屏幕总线  "+("已应答" if values["online"] else "尚未应答"))
            self.tag_label.setText("\n".join(lines))
            return
        if self.ws.info.get('kind') in ('controller','generic','passive','study'):
            self.tag_label.setText("已获得心跳。实际接线和效果仍须现场确认。")
            return
        name=res.get('part')
        self.tag_label.setText((self.rom+'     '+(name or '未绑定')) if self.rom else '未读到有效标签')
        if name:self.query.setText(name)
    def bind_tag(self):
        choices=list(get_parts())
        name,ok=QInputDialog.getItem(self,'绑定标签','将 '+self.rom+' 绑定到',choices,0,False)
        if ok:
            bind(self.rom,name);self.tag_label.setText(self.rom+'     '+name)
            self.ws.log('绑定标签  '+self.rom+'  →  '+name);self.query.setText(name)
    def log_page(self,l):
        l.addLayout(row(label('实验记录','title'),None,button('打开目录',lambda:open_path(self.ws.path),'','folder')))
        self.terminal=QPlainTextEdit();self.terminal.setReadOnly(True);self.terminal.setObjectName('terminal');self.terminal.setMinimumHeight(430)
        self.terminal.setPlainText(self.ws.logs());self.terminal.moveCursor(QTextCursor.End)
        l.addWidget(self.terminal)
        l.addWidget(button('让 Codex 分析最近的实验记录',lambda:self.ask('请读取实验记录，区分编译、仿真、烧录和实测，找出问题并处理能修复的软件部分。'),'choice','code'))
    def make_chat(self,l):
        self.connect_btn=button('',self.connect_bot,'plain','refresh');self.connect_btn.setToolTip('重新连接 Codex 并刷新额度')
        self.reset_btn=button('',self.clear_chat,'plain','plus');self.reset_btn.setToolTip('归档对话并开始新对话')
        self.connection=label('连接中','quiet')
        l.addLayout(row(mark('robot',23),label('Codex 助手','h2'),None,self.connection,self.connect_btn,self.reset_btn,gap=5))
        self.models=combo(150);self.models.addItem('正在连接本机 Codex…')
        self.models.setToolTip('使用桌面版 Codex 的 ChatGPT 登录')
        self.quota=label('正在读取账号额度…','small',True)
        l.addWidget(self.models);l.addWidget(self.quota)
        self.welcome,w=box('',0,11)
        intro,k=box('flat',15,8)
        k.addWidget(label('从这个项目开始','h3'))
        self.intro=label('','',True);k.addWidget(self.intro);w.addWidget(intro)
        self.intro.setMinimumHeight(56)
        w.addWidget(label('快捷任务','small'))
        for text,goal,ic in [('核对接线与供电','请先查项目资料和手册，按断电状态逐根核对接线并告诉我上电前要检查什么。','board'),('检查程序并编译','请读取源码，检查引脚、时序与目标是否一致，修复代码问题并编译，告诉我结果。','code'),('列出还要买的材料','请读取当前项目材料表和库存，给我一个按含运费总价省钱的采购方案。','box')]:
            w.addWidget(button('  '+text,lambda goal=goal:self.ask(goal),'choice',ic))
        w.addStretch();l.addWidget(self.welcome,1)
        self.dialog=SafeBrowser();self.dialog.hide();l.addWidget(self.dialog,1)
        self.notice=label('输入需求，或从上方选择一项任务','small',True);l.addWidget(self.notice)
        self.attach_line,a=box('flat',5,2,True)
        self.attach_text=label('','small',True);a.addWidget(self.attach_text);a.addWidget(button('移除',self.detach,'plain'))
        l.addWidget(self.attach_line);self.attach_line.hide()
        c,x=box('composer',11,6)
        self.entry=Composer();self.entry.setObjectName('edit');self.entry.setFixedHeight(69);self.entry.setPlaceholderText('描述想实现的效果，或告诉我你已接好的引脚…')
        self.entry.send.connect(self.submit);x.addWidget(self.entry)
        self.net=QCheckBox('查器件');self.net.setToolTip('可选 BENCHLAB_SEARCH_SCRIPT 公开料号查询，每轮最多 3 次。请只配置可信脚本，可能消耗检索额度')
        self.send_btn=button('发送',self.submit,'primary','send')
        x.addLayout(row(button('图片',lambda:self.import_photo(True),'plain','photo'),self.net,None,self.send_btn,gap=5))
        l.addWidget(c);l.addWidget(label('发送使用 Codex 账号额度   ·   Shift + Enter 换行','small'))
    def connect_bot(self,*,after=None):
        if self.busy or self.streaming or not self.connect_btn.isEnabled():return
        self.connect_btn.setEnabled(False);self.ready=False;self.lock_ui()
        if self.bot:self.bot.close()
        self.bot=Codex();self.badge(self.connection,'连接中','quiet')
        def done(models):
            self.ready=True;self.connect_btn.setEnabled(True);self.models.clear();self.models.addItems(models)
            if self.prefs.get('model') in models:self.models.setCurrentText(self.prefs['model'])
            self.badge(self.connection,'●  在线','badge');self.quota.setText(self.bot.quota);self.lock_ui()
            self.note('已连接 ChatGPT 账号，发送后开始执行')
            if after:QTimer.singleShot(0,after)
            save_json(ROOT/'data/connection.json',dict(at=stamp(),pid=os.getpid(),state='connected',model=self.models.currentText()))
        def failed(s):
            self.connect_btn.setEnabled(True);self.badge(self.connection,'离线','warn');self.quota.setText('本地功能仍可用')
            self.note(s[:190]);self.lock_ui()
            save_json(ROOT/'data/connection.json',dict(at=stamp(),pid=os.getpid(),state='offline'))
        self.async_call(self.bot.connect,done,failed)
    def clear_chat(self):
        if self.busy or self.streaming:return
        f=self.ws.path/'chat.json'
        if f.exists():move_new(f,f.with_name('chat-'+stamp()+'.json'))
        self.ws.history=[];self.render_history();self.detach()
        if self.bot:self.bot.tid=None
    def ask(self,text):
        if self.chat_frame.isHidden():self.toggle_chat()
        self.entry.setPlainText(text);self.entry.moveCursor(QTextCursor.End);self.entry.setFocus()
    def render_history(self,pending=''):
        hist=self.ws.history
        self.intro.setText('可以直接问我当前这根线怎么接，或让我查引脚、改固件、编译并自检。' if self.agv else '首板用 PB5 读取标签。可以先检查固件，或发接线照片给我核对。' if self.first else '告诉我目标、已有器件和约束。我可以在项目里准备图纸、材料和程序。')
        self.welcome.setVisible(not hist);self.dialog.setVisible(bool(hist))
        if not hist:return
        blocks=[]
        for item in (hist[-80:]+([{'role':'Codex','text':pending}] if pending else [])):
            name=html.escape(item['role']);body=html.escape(item['text'])
            body=markdown.markdown(body,extensions=['tables','fenced_code','nl2br']) if name=='Codex' else '<p>'+body.replace('\n','<br>')+'</p>'
            blocks.append('<p style="color:#09795c;font-size:12px;font-weight:700;margin-top:14px">'+name+'</p>'+body)
        self.dialog.setHtml('<style>p{line-height:135%; margin:6px 0 10px} pre,code{background:#eef4f2;font:13px Consolas;}h1,h2,h3{font-size:16px}td,th{padding:4px;}a{color:#09785e}</style>'+''.join(blocks))
        self.dialog.moveCursor(QTextCursor.End)
    def submit(self):
        if self.streaming:
            if self.bot:self.bot.interrupt();self.note('正在停止对话，已开始的写入会安全完成')
            return
        if self.busy or not self.ready:return
        question=self.entry.toPlainText().strip()
        if not question:return
        ws=self.ws;bot=self.bot
        history='\n'.join(x['role']+'  '+x['text'] for x in ws.history[-14:])
        model=self.models.currentText();self.prefs['model']=model;save_json(self.global_data,self.prefs)
        pic=self.attached;self.detach();self.entry.clear()
        ws.record('我',question+('\n附图  '+pic.name if pic else ''))
        self.render_history();self.streaming=True;self.lock_ui();self.note('Codex 正在处理…')
        ws.can_search=self.net.isChecked();ws.searches=0
        ws.can_write=bool(ws.target and write_request(question))
        prompt='项目 '+ws.path.name+' '+str(ws.info)+'\n发起本轮前预算表中计入复用的库存（可能由器材描述预填，兼容性待确认，重新选型后须按最新 wiring 的 owned、versions 复核） '+str([k for k,v in read_json(ws.path/'inventory.json',{}).items() if v])+'\n本轮查器件 '+str(ws.can_search)+'，本轮写板许可 '+str(ws.can_write)+'。\n用户需求\n'+question
        if self.studio:
            s=self.studio
            details=['版型 '+('面包板' if s.v=='bb' else 'PCB'),'选中部件 '+s.module,'当前追线 '+str(s.route)]
            if s.selected is not None:
                w=s.m.lines[s.selected]
                details+=['选中装配步骤 '+s.m.desc(s.selected,s.v,True)+' '+w['net']+' '+w['tip']]
            if s.live and s.views.currentIndex()==4 and s.live.track.info:details+=['软件仿真 '+str(s.live.track.info['s'])]
            prompt='[当前工作台显示，仅作背景]\n'+'  '.join(details)+'\n'+prompt
        last=[0]
        def notify(typ,msg):
            if typ in ('tool','problem'):
                def update():
                    from .progress_panel import task_name
                    task=task_name(msg) if typ=='tool' else '需要修正  '+msg[:186]
                    self.note(task[:110])
                    if self.progress_panel:
                        if typ=='tool':self.progress_panel.current.setText(task)
                        else:
                            self.progress_panel.issue.setText('上次工具反馈  ·  '+msg[:240])
                            self.progress_panel.issue.show()
                self.events.dispatch.emit(update)
            elif time.monotonic()-last[0]>.16:
                last[0]=time.monotonic()
                self.events.dispatch.emit(lambda:self.render_history(msg))
        def finish(answer,failed=False):
            self.streaming=False;self.ws.can_write=False;self.lock_ui();self.net.setChecked(False)
            self.ws.record('连接提示' if failed else 'Codex',answer)
            self.render_history();self.note('请检查网络或点击上方刷新重连' if failed else '任务结束，操作记录保存在本项目')
            if failed:bot.tid=None
            self.quota.setText(bot.quota)
            if self.plan_dirty:self.reload_plan()
        def work():
            answer=bot.chat(ws.path,model,prompt,history,pic,ws.tool,notify)
            bot.limits()
            return answer
        self.async_call(work,finish,lambda s:finish(s,True))
    def closeEvent(self,event):
        if self.busy or self.streaming:
            self.note('任务进行中，完成后可关闭。对话可点停止');event.ignore();return
        self.closing=True;self.close_camera()
        if self.studio:self.studio.shutdown()
        if self.bot:self.bot.close()
        event.accept()
