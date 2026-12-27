"""What-if mechanical fit, separate from planning files and hardware sign-off."""
from PySide6.QtWidgets import QDialog,QDoubleSpinBox,QVBoxLayout,QHBoxLayout,QGridLayout
from PySide6.QtCore import Qt,QSignalBlocker
from .style import button,label,row,box
from .scene import swept_fit

PARAMETERS=[
 ('car_width','两轮最外侧间距',146,105,240),('body_width','车身含接头的宽度',110,100,240),
 ('rail_gap','两轨内缘净宽',164,100,280),('rail_height','托轨上沿离地',100,70,140),
 ('cargo_width','货盘横向宽度',194,110,300)]
OUTPUTS=[
 ('side_mm','车身及轮毂通过','轮毂区按长 40，车身区按长 252 估算。'),
 ('raised_mm','带货驶入或驶离','高位时货盘底与托轨上沿的最小距离。'),
 ('lowered_mm','空车驶入或驶离','低位托板上表面与托轨上沿的最小距离。'),
 ('support_mm','放下后单侧搭接','两站取较小值，有效轨面按 22 宽。'),
 ('end_mm','货盘到轨端','按托轨长 150、货盘纵长 101 估算。'),
 ('border_mm','外廓到场地边缘','按 1900 × 1100 平面估算，不含缓冲区。')]

class Fit(QDialog):
    def __init__(self,owner):
        super().__init__(owner);self.source=owner.s.data;self.owner=owner
        self.setWindowTitle('断电试装前的尺寸核对')
        self.resize(min(944,owner.width()-38),min(572,owner.height()-43))
        l=QVBoxLayout(self);l.setContentsMargins(16,14,16,14);l.setSpacing(11)
        l.addLayout(row(label('货架与车辆间隙','title'),label('模拟试算  ·  mm','quiet'),None,
                         button('恢复设计值',self.restore,'smallBtn'),button('关闭',self.accept,'smallBtn')))
        self.status=label('','h3',True);l.addWidget(self.status)
        middle=QHBoxLayout();l.addLayout(middle,1)
        left,form=box('card',14,8);left.setFixedWidth(310);middle.addWidget(left)
        form.addWidget(label('填入实际尺寸','h3'))
        self.fields={}
        for key,name,value,lo,hi in PARAMETERS:
            c=QDoubleSpinBox();c.setRange(lo,hi);c.setDecimals(1);c.setValue(value)
            c.setSingleStep(.5);c.setFixedWidth(100);c.setAccessibleName(name);c.setKeyboardTracking(False)
            c.setStyleSheet('QDoubleSpinBox{padding:4px 6px;border:1px solid #cee1dd;border-radius:5px;background:white;}')
            form.addLayout(row(label(name),None,c));self.fields[key]=c
            c.valueChanged.connect(self.recalc)
        form.addStretch()
        form.addWidget(label('车身宽度含外伸的接插件和线束。只把最宽的轮子与轮毂计入第一行。','small',True))
        table,layout=box('card',14,5);middle.addWidget(table,1)
        self.outputs={}
        for key,name,meaning in OUTPUTS:
            val=label('','h3')
            self.outputs[key]=val
            layout.addLayout(row(label(name,'h3'),None,val))
            layout.addWidget(label(meaning,'small',True))
            layout.addStretch()
        self.sub=label('','small',True);l.addWidget(self.sub)
        l.addLayout(row(button('带尺寸问 Codex',self.ask,'primary','robot'),None,
            label('试算不会改图、写板或勾选实物验收。','muted')))
        self.recalc()
    def restore(self):
        for k,_,v,*_ in PARAMETERS:
            c=self.fields[k]
            with QSignalBlocker(c):c.setValue(v)
        self.recalc()
    def recalc(self,*_):
        params={k:c.value() for k,c in self.fields.items()}
        self.result=swept_fit(self.source,**params)
        self.problems=[]
        for key,name,_ in OUTPUTS:
            n=self.result[key];v=self.outputs[key]
            v.setText(f'{n:.2f} mm')
            v.setStyleSheet('color:'+('#b43832' if n<=0 else '#077458'))
            if n<=0:self.problems.append(name)
        self.status.setText('请先修正　'+'、'.join(self.problems) if self.problems else '各项几何余量为正，仍需断电手推复核。')
        self.status.setStyleSheet('color:'+('#b43832' if self.problems else '#077458'))
        self.sub.setText(f"采用 {len(self.source['trace'])} 帧软件试车轨迹，按 20 ms 插值得到 {self.result['samples']} 个位置。仅计算平放时的几何余量。升降按 94–106 mm 的托板顶面估算，排除静止交接。没有计入公差、打滑、倾翻及托板挠曲。负值或零表示可能干涉或无法承托。")
    def ask(self):
        query='请结合 002 的试车记录和装配指南，检查这些尺寸，找出最需要断电手推验证的部位。单位 mm。'+ '，'.join(name+str(self.fields[k].value()) for k,name,*_ in PARAMETERS)
        query+='。按当前软件轨迹计算的最小值为'+'，'.join(name+str(self.result[k]) for k,name,_ in OUTPUTS)+'。先给出调整方案。'
        self.accept();self.owner.accept();self.owner.win.ask(query)
