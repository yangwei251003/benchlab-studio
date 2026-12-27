from PySide6.QtCore import Qt,QSize,QPointF,QRectF,QUrl,Signal
from PySide6.QtGui import QIcon,QPixmap,QImage,QPainter,QColor,QPen,QFont,QDesktopServices
from PySide6.QtSvg import QSvgRenderer
from PySide6.QtWidgets import (QFrame,QLabel,QPushButton,QVBoxLayout,QHBoxLayout,QScrollArea,
    QSizePolicy,QComboBox,QTextBrowser,QPlainTextEdit,QWidget,QLayout)
from pathlib import Path
from .hardware import ROOT
STYLE="""
QWidget{color:#203331;font:14px "Microsoft YaHei UI";selection-background-color:#2e8a74;}
QMainWindow,#bg {background:#f3f6f5;}
#side {background:#122e30;}
#top,#chat {background:#ffffff;border:0;}
#top {border-bottom:1px solid #e1e8e6;}
#chat{border-left:1px solid #dae4e1;}
QFrame#card{border:1px solid #dce6e2;border-radius:14px;background:#ffffff;}
QFrame#flat{border-radius:11px;background:#eff5f3;}
QFrame#composer{border:1px solid #b6cfca;border-radius:14px;background:#fbfdfc;}
#rail{color:#8daba9;font-weight:500;font-size:12px;}
#brand{color:white;font-family:"Segoe UI";font-size:22px;font-weight:700;}
#title{font-size:23px;font-weight:700;color:#152f2c;}
#h2 {font-size:17px;font-weight:700;color:#193c37;}
#h3 {font-size:14px;font-weight:700;}
#small{font-size:12px;color:#667d76;}
#muted{font-size:13px;color:#667b77;}
#ok{color:#097960;font-size:13px;font-weight:600;}
#badge,#quiet,#warn{font-size:12px;font-weight:600;background:#e2f4eb;color:#107558;padding:5px 10px;border-radius:10px;}
#quiet{background:#edf1f1;color:#5f736f;}
#warn{background:#fff2d9;color:#945d0c;}
QPushButton{padding:7px 13px;border:1px solid #d5e1de;border-radius:8px;background:#fff;color:#23473f;font-weight:500;min-height:20px;}
QPushButton:hover{background:#ecf6f1;border-color:#8fc5b7;}
QPushButton:pressed{background:#d7ede4;}
QPushButton#primary{background:#0a785e;color:white;border:1px solid #0a785e;font-weight:600;}
QPushButton#primary:hover{background:#086348;}
QPushButton#danger{background:#fff1ed;color:#9d4531;border:1px solid #edc5b9;}
QPushButton#plain{padding:4px 7px;border:0;background:transparent;color:#23725e;}
QPushButton#plain:hover{background:#e5f5ee;}
QPushButton#nav{border:0;padding:12px 15px;text-align:left;color:#c1d4d0;background:transparent;font-size:14px;}
QPushButton#nav:hover{background:#1a4143;}
QPushButton#nav:checked{color:white;background:#24534d;font-weight:600;}
QPushButton#choice{text-align:left;font-size:13px;padding:9px 13px;background:#f7faf9;border:1px solid #e0eae7;}
QPushButton#choice:hover{background:#e1f5ed;}
QPushButton:disabled,QPushButton#primary:disabled{color:#96aba4;border-color:#e2ece7;background:#edf2f0;}
QSpinBox,QDoubleSpinBox,QComboBox,QLineEdit,QTextEdit,QPlainTextEdit,QListWidget{background:white;border:1px solid #dbe5e2;border-radius:8px;padding:7px;}
QSpinBox,QDoubleSpinBox{color:#123f38;padding:4px 8px;min-height:22px;selection-color:white;selection-background-color:#137a61;}
QSpinBox::up-button,QSpinBox::down-button{width:16px;}
QComboBox{padding:6px 10px;min-height:20px;}
QComboBox::drop-down{border:none;width:25px;}
QComboBox::down-arrow{image:url(__ASSETS__/arrow.svg);width:12px;height:12px;}
QComboBox QAbstractItemView{padding:4px;background:white;selection-color:#085d4a;selection-background-color:#ddf3ed;}
QLineEdit:focus,QPlainTextEdit:focus{border-color:#56a28e;}
QPlainTextEdit#edit{border:none;background:transparent;padding:0px;}
QPlainTextEdit#terminal{background:#142e31;color:#c8e5d9;border:0;border-radius:10px;font:13px "Consolas","Microsoft YaHei UI";padding:12px;}
QListWidget{padding:5px;outline:none;}
QListWidget::item{padding:9px;border-radius:6px;}
QListWidget::item:selected{background:#dbefe8;color:#15503f;}
QTextBrowser{border:0;background:transparent;padding:0;}
QScrollArea{background:transparent;border:none;}
QScrollBar:vertical{background:transparent;width:7px;border:0;}
QScrollBar::handle:vertical{background:#c5d5d0;border-radius:3px;min-height:30px;}
QScrollBar::add-line:vertical,QScrollBar::sub-line:vertical{height:0;}
QScrollBar::add-page:vertical,QScrollBar::sub-page:vertical{background:transparent;}
QCheckBox{spacing:8px;font-size:13px;}
QCheckBox::indicator,QTableWidget#costing::indicator{height:15px;width:15px;background:white;border:1px solid #93ada6;border-radius:4px;}
QCheckBox::indicator:checked,QTableWidget#costing::indicator:checked{background:#137a61;border:1px solid #137a61;image:url(__ASSETS__/checked.svg);}
QCheckBox::indicator:disabled{background:#e2ece8;border-color:#d3e2dc;}
QToolTip{color:white;background:#1d403e;border:0;padding:5px;}
QDialog{background:#f7faf9;}
""".replace('__ASSETS__',(ROOT/'assets').as_posix())
PATHS={
'home':'M3 11h7V3H3z M14 21h7v-8h-7z M3 21h7v-6H3z M14 9h7V3h-7z',
'cam':'M3 7h4l2-3h6l2 3h4v13H3z M16 13a4 4 0 1 1-8 0a4 4 0 1 1 8 0',
'parts':'M5 5h14v14H5z M9 9h6v6H9z M2 9h3m-3 6h3m14-6h3m-3 6h3M9 2v3m6-3v3M9 19v3m6-3v3',
'flash':'M13.5 2L4 14h7l-1 8L20 9h-7z',
'wave':'M2 12h5L10 4l4 16 3-8h5',
'board':'M4 3h16v18H4z M4 8h6l4 4h6M4 17h5l2-2 M16 7h1M15 17h2',
'box':'M3 7l9-5 9 5v10l-9 5-9-5zM3 7l9 5 9-5M12 12v10M8 5l9 5',
'log':'M5 3h14v18H5z M9 8h6M9 12h6M9 16h4',
'send':'M12 20V4m-7 7 7-7 7 7','plus':'M12 4v16M4 12h16','folder':'M2 6a2 2 0 0 1 2-2h5l3 3h8a2 2 0 0 1 2 2v10H2z M2 11h20',
'arrow':'M4 12h16m-6-6 6 6-6 6','refresh':'M20 10a8 8 0 1 0 0 5M20 4v6h-6',
'photo':'M3 4h18v16H3zM3 17l5-5 4 4 4-5 5 5M10 9a1.5 1.5 0 1 1-3 0a1.5 1.5 0 1 1 3 0',
'play':'M6 4l13 8-13 8z',
'check':'M4 12l5 5L20 6','code':'M8 6l-6 6 6 6M16 6l6 6-6 6M14 3l-4 18',
'stop':'M5 5h14v14H5z','robot':'M4 6h16v13H4z M12 3v3 M9 11v3 M15 11v3M2 10v5M22 10v5'}
def svg_icon(key,color='#327861',size=20):
    if key=='brand':
        svg='<rect width="24" height="24" rx="6" fill="#55dab0"/><path d="M6 7h5l5 5h2M6 17h5l5-5" fill="none" stroke="#123b36" stroke-width="1.8"/><g fill="#123b36"><circle cx="6" cy="7" r="2"/><circle cx="6" cy="17" r="2"/><circle cx="18" cy="12" r="2"/></g>'
    else: svg='<path d="'+PATHS[key]+'" stroke="'+color+'" stroke-width="1.75" fill="none" stroke-linecap="round" stroke-linejoin="round"/>'
    svg='<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24">'+svg+'</svg>'
    pix=QPixmap(size*3,size*3); pix.fill(Qt.transparent)
    painter=QPainter(pix);QSvgRenderer(svg.encode()).render(painter);painter.end();pix.setDevicePixelRatio(3)
    return pix
def label(text,kind='',wrap=False):
    w=QLabel(text);w.setTextFormat(Qt.PlainText);w.setObjectName(kind);w.setWordWrap(wrap)
    if wrap: w.setMinimumWidth(30);w.setSizePolicy(QSizePolicy.Expanding,QSizePolicy.Preferred)
    w.setTextInteractionFlags(Qt.TextSelectableByMouse)
    return w
def mark(key,size=20,c='#17785f'):
    w=QLabel();w.setPixmap(svg_icon(key,c,size));w.setFixedSize(size,size);return w
def button(text,fn,kind='',icon=None):
    w=QPushButton(text);w.setObjectName(kind);w.setCursor(Qt.PointingHandCursor)
    if icon:
        w.setIcon(QIcon(svg_icon(icon,'#fff' if kind=='primary' else '#b3e0d7' if kind=='nav' else '#24755e')))
        w.setIconSize(QSize(19 if kind=='nav' else 17,19 if kind=='nav' else 17))
    if fn: w.clicked.connect(lambda checked=False:fn())
    return w
def box(kind='card',margin=18,gap=12,row=False):
    w=QFrame();w.setObjectName(kind)
    lay=(QHBoxLayout if row else QVBoxLayout)(w)
    lay.setContentsMargins(margin,margin,margin,margin);lay.setSpacing(gap)
    return w,lay
def row(*children,gap=9):
    l=QHBoxLayout();l.setSpacing(gap);l.setContentsMargins(0,0,0,0)
    for v in children:
        if v is None:l.addStretch()
        elif isinstance(v,int):l.addSpacing(v)
        elif isinstance(v,QLayout):l.addLayout(v)
        else:l.addWidget(v)
    return l
def scroll(child):
    w=QScrollArea();w.setWidgetResizable(True);w.setWidget(child)
    w.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff);w.viewport().setAutoFillBackground(False);child.setAutoFillBackground(False)
    return w
def open_path(path):
    if Path(path).exists(): QDesktopServices.openUrl(QUrl.fromLocalFile(str(Path(path).resolve())))
def external(url):
    u=QUrl(url)
    if u.scheme()=='https' and u.host(): QDesktopServices.openUrl(u)
class Picture(QWidget):
    tapped=Signal(float,float)
    def __init__(self,height=265):
        super().__init__();self.svg=None;self.image=None;self.spot=None;self.rect_img=QRectF()
        self.setMinimumHeight(height);self.setSizePolicy(QSizePolicy.Expanding,QSizePolicy.Expanding)
    def load(self,path):
        self.svg=QSvgRenderer(str(path));self.image=None;self.update()
    def show_frame(self,img):
        self.image=QImage(img.data,img.shape[1],img.shape[0],img.strides[0],QImage.Format_BGR888).copy()
        self.svg=None;self.update()
    def paintEvent(self,event):
        p=QPainter(self);p.setRenderHint(QPainter.SmoothPixmapTransform);p.setRenderHint(QPainter.Antialiasing)
        if not self.svg and self.image is None:
            p.setPen(Qt.NoPen);p.setBrush(QColor('#172f32'));p.drawRoundedRect(self.rect(),14,14)
            p.setPen(QColor('#adc9c3'));p.drawText(self.rect(),Qt.AlignCenter,'选择摄像头并开启预览，或导入一张接线照片')
        else:
            sz=self.svg.defaultSize() if self.svg else self.image.size()
            sz.scale(self.size(),Qt.KeepAspectRatio)
            self.rect_img=QRectF((self.width()-sz.width())/2,(self.height()-sz.height())/2,sz.width(),sz.height())
            if self.svg:self.svg.render(p,self.rect_img)
            else:p.drawImage(self.rect_img,self.image)
            if self.spot:
                x,y=self.spot
                p.setPen(QPen(QColor('#5affb3'),2));p.drawEllipse(self.rect_img.topLeft()+QPointF(x*sz.width(),y*sz.height()),10,10)
        p.end()
    def mousePressEvent(self,e):
        r=self.rect_img
        if r.contains(e.position()): self.tapped.emit((e.position().x()-r.x())/r.width(),(e.position().y()-r.y())/r.height())
class Composer(QPlainTextEdit):
    send=Signal()
    def keyPressEvent(self,e):
        if e.key() in (Qt.Key_Return,Qt.Key_Enter) and not e.modifiers()&Qt.ShiftModifier:
            self.send.emit();return
        super().keyPressEvent(e)
