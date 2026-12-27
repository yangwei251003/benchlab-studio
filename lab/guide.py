"""Instruction and commissioning dialog. Only the operator records real-world checks."""
from __future__ import annotations
from .studio import *
from .mechanics import Mechanics
from .assembly import TYPES
from .workspace import read_json,save_json
from PySide6.QtCore import QUrl
from PySide6.QtWidgets import QDialog,QListWidget,QTextBrowser,QStackedWidget
import re,markdown
CHECKS=(
 '核对主控与屏幕丝印、接插件朝向、驱动引脚与额定值',
 '断电连通检查完成，3V3、5V、执行器电源和地之间无误接',
 '两组常闭触点相互绝缘，按下急停时两组各自断开',
 '轮子架空、机架稳固、执行器供电断开，已核对逻辑电源',
 '现场写入和读回通过，心跳递增，输出保持关闭',
 '五路黑白读数可分、测距正常，按键与三个开关逐一触发',
 '舵机拆连杆校中，空托板上下限、急停切电有效',
 '架空试车，两侧正向正确，暂停、避障和急停有效',
 '手推通过货架，空载取放、卸货与返回 H 站全部实测通过',
 '轻质货物实测通过，保存现场照片或 BL2 记录')
class Guide(QDialog):
    def __init__(self,win,page=0):
        super().__init__(win)
        self.host=win;self.s=win.studio
        self.folder=win.ws.path;self.v=self.s.v;self.setStyleSheet(VISUAL_STYLE)
        self.setWindowTitle('装配指南   /   '+win.ws.info['name']+'   ·   '+TYPES[self.v]+'版')
        self.resize(min(1135,win.width()-50),min(744,win.height()-39))
        l=QVBoxLayout(self);l.setContentsMargins(16,15,16,12);l.setSpacing(10)
        self.stack=flexible(QStackedWidget())
        self.tabs=options(['装配手册','轨道尺寸','站码贴法','升降结构','实物验收'],self.choose,'option')
        self.template_btn=button('A4 模板',self.print_templates,'smallBtn','folder')
        self.files_btn=button('现场资料',lambda:open_path(self.folder/'exports'),'smallBtn','folder')
        self.files_btn.setToolTip('打开本项目目录中的图册、待购清单、现场手册和压缩包。请核对图纸版本。')
        self.files_btn.setVisible((self.folder/'exports').is_dir())
        l.addLayout(row(self.tabs,None,self.template_btn,self.files_btn,button('关闭',self.accept,'smallBtn')))
        l.addWidget(self.stack,1)
        from .app import SafeBrowser
        self.book=SafeBrowser();self.book.setOpenExternalLinks(False)
        self.toc=QListWidget();self.toc.setObjectName('choices');self.toc.setFixedWidth(222)
        f,body=box('card',16,18,True)
        body.addWidget(self.toc);body.addWidget(self.book,1);self.stack.addWidget(f)
        self.geom=Mechanics();self.stack.addWidget(self.geom)
        card,self.list=box('card',24,13);self.stack.addWidget(scroll(card))
        self.attachments=sorted(self.folder.glob('*.md'))
        self.sources=[]
        for file in self.attachments:
            doc=file.read_text(encoding='utf-8-sig')
            self.sources.extend(t for t in re.split(r'(?=^## )',doc,flags=re.M) if t.strip())
        for t in self.sources:
            title=t.strip().splitlines()[0].lstrip('# ').strip()
            self.toc.addItem(title)
        self.toc.currentRowChanged.connect(self.chapter)
        self.toc.setCurrentRow(0)
        self.list.addWidget(label('现场核对记录','title'))
        self.list.addWidget(label('仿真不会勾选这些项目。请在完成对应实物测试后手动记录，每种版型单独保存。','muted',True))
        self.file=self.folder/'field-check.json'
        self.state=read_json(self.file,{})
        self.key=self.s.m.key+'-'+self.v
        self.nums=label('','ok');self.list.addWidget(self.nums)
        completed=self.state.get(self.key,[])
        for j,t in enumerate(CHECKS):
            c=QCheckBox(f'{j+1:02d}    '+t);c.setChecked(j in completed)
            c.toggled.connect(lambda val,j=j:self.mark(j,val));self.list.addWidget(c)
        self.show_count()
        self.list.addLayout(row(button('去看接线',lambda:self.jump(0,2)),button('烧录调试',lambda:self.jump(5)),button('运行检测',lambda:self.jump(6)),None))
        self.prev=button('上节',lambda:self.turn(-1),'smallBtn');self.after=button('下节',lambda:self.turn(1),'smallBtn')
        self.zoom=wrap_widget(zoom_controls(self.geom))
        self.page_info=label('','small',True)
        l.addLayout(row(self.prev,self.after,self.page_info,None,self.zoom,button('让 Codex 帮我核对',self.ask,'plain','robot')))
        self.choose(page)
    def print_templates(self):
        from .config import available,install_hint
        if not available('pypdf'):
            from PySide6.QtWidgets import QMessageBox
            return QMessageBox.information(self,'导出图册',install_hint('导出 PDF','pypdf'))
        from .book import templates
        path=self.folder/'exports/A4原尺寸放样模板.pdf'
        if not path.exists():templates(path)
        open_path(path)
    def show_count(self):
        self.nums.setText(f"{TYPES[self.v]}  ·  已核对 {len(self.state.get(self.key,[]))} / {len(CHECKS)}")
    def mark(self,i,v):
        current=set(self.state.get(self.key,[]))
        if v:current.add(i)
        else:current.discard(i)
        self.state[self.key]=sorted(current);save_json(self.file,self.state);self.show_count()
    def jump(self,i,j=None):
        self.accept();self.host.tab(i)
        if j is not None:self.s.page(j)
    def chapter(self,i):
        if i<0:return
        # Neither imported HTML nor remote image loads are allowed in local guides.
        style='<style>p,li{line-height:150%;font-size:15px;color:#243f3d;margin-bottom:10px}h1,h2,h3{font-size:22px;color:#116853;margin:1px 0 15px}a{color:#06735a;}strong{color:#0f6256}</style>'
        body=html.escape(re.sub(r'!\[[^\]]*\]\([^)]*\)','',self.sources[i]))
        self.book.setHtml(style+markdown.markdown(body,extensions=['tables','sane_lists']))
        self.book.verticalScrollBar().setValue(0)
        if hasattr(self,'prev'):self.navigation()
    def turn(self,n):
        i=self.toc.currentRow()+n
        if 0<=i<len(self.sources):self.toc.setCurrentRow(i)
    def navigation(self):
        i=self.toc.currentRow()
        self.prev.setEnabled(i>0);self.after.setEnabled(i+1<len(self.sources))
        self.page_info.setText('第 '+str(i+1)+' / '+str(len(self.sources))+' 节')
    def choose(self,i):
        self.tabs.opts[i].setChecked(True)
        self.stack.setCurrentIndex(0 if not i else 2 if i==4 else 1)
        self.prev.setVisible(i==0);self.after.setVisible(i==0)
        self.zoom.setVisible(1<=i<=3)
        if 1<=i<=3:self.geom.select(i-1)
        if not i:self.navigation()
        else:self.page_info.setText('按实际测试情况记录。' if i==4 else '尺寸图  ·  滚轮缩放，双击复位。A4 模板须按 100% 打印。')
    def ask(self):
        tab=self.tabs.group.checkedId()
        title=self.tabs.opts[tab].text() if tab or not self.toc.currentItem() else self.toc.currentItem().text()
        self.accept();self.host.ask('请查本项目装配手册和当前固件，帮我核对'+TYPES[self.v]+'版「'+title+'」的操作与验收条件。')
