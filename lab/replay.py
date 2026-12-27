"""Read-only replay of the software-in-the-loop mission, captured at the virtual bus."""
from __future__ import annotations
import csv,bisect
from PySide6.QtCore import Qt,QTimer,QSignalBlocker
from PySide6.QtWidgets import QDialog,QHBoxLayout,QVBoxLayout,QListWidget,QSlider,QListWidgetItem
from .style import label,button,row,box,open_path
from .studio import VISUAL_STYLE,combo
from .virtual import Route,Oled
from .workspace import read_json
from .hardware import current_build,digest,stamp
from .telemetry import FIELDS
from .agv import STAGES

def read_run(project):
    test=read_json(project/'build/simulation.json',{})
    version=read_json(project/'build/result.json',{})
    f=project/'build/drive.json'
    proof=test.get('drive',{})
    if (not current_build(project,version) or test.get('sha256')!=version.get('sha256')
          or test.get('source_sha256')!=version.get('source_sha256') or not f.exists()
          or digest(f.read_bytes())!=proof.get('file_sha256')):
        raise ValueError('请先在任务仿真中「编译并自检」，生成当前版本的全程记录。')
    data=read_json(f)
    if (data.get('sha256')!=test['sha256'] or len(data['virtual_uart'])!=len(data['trace'])
            or len(data['display'])!=data['display_frames'] or not data['display']):
        raise ValueError('全程记录不完整，请重新自检。')
    return data

def export_trace(d,dest):
    with dest.open('w',encoding='utf-8-sig',newline='') as out:
        w=csv.writer(out)
        w.writerow(['数据来源','阶段','货盘','X_mm','Y_mm','角度_rad','升降_mm',*FIELDS])
        for t,f in zip(d['trace'],d['virtual_uart']):
            ms,x,y,a,z,load=t
            w.writerow(['虚拟闪存 / 闭环试车',STAGES[f['stage']],load,x,y,a,round(z*12,2),*[f[k] for k in FIELDS]])
    return dest

class Replay(QDialog):
    def __init__(self,win,data):
        super().__init__(win)
        self.win=win;self.data=data
        self.setWindowTitle('完整试车  ·  软件仿真')
        self.setStyleSheet(VISUAL_STYLE)
        self.resize(min(1270,win.width()-60),min(773,win.height()-40))
        self.frames=f=data['virtual_uart']
        self.times=[x['ms'] for x in f];self.pages=[ms for ms,_ in data['display']]
        self.timer=QTimer(self);self.timer.timeout.connect(self.next);self.timer.setTimerType(Qt.PreciseTimer)
        self.finished.connect(lambda _:self.timer.stop())
        l=QVBoxLayout(self);l.setContentsMargins(18,14,18,13);l.setSpacing(10)
        l.addLayout(row(label('完整试车回放','title'),label('仿真  ·  已断开实物接口','quiet'),None,
             button('3D 跟车',self.orbit,'smallBtn','box'),
             button('导出记录',self.export,'smallBtn','folder'),button('关闭',self.accept,'smallBtn')))
        middle=QHBoxLayout();middle.setSpacing(12);l.addLayout(middle,1)
        self.route=Route();self.route.tapped.connect(self.pinout)
        middle.addWidget(self.route,1)
        panel,side=box('card',13,8);panel.setFixedWidth(294);middle.addWidget(panel)
        self.page=label('','small');side.addLayout(row(label('OLED','h3'),None,self.page))
        self.oled=Oled();side.addWidget(self.oled)
        self.oled.setToolTip('从模拟 SDA / SCL 上截取最近一个传输完成的 128 × 64 帧。屏幕因此可能滞后。')
        side.addWidget(label('按事件跳转','h3'))
        self.events=QListWidget();self.events.setObjectName('choices')
        self.events.setMinimumHeight(111);side.addWidget(self.events,1)
        self.milestones=[]
        last=None
        for i,r in enumerate(f):
            key=(r['stage'],r['blocked'])
            if key!=last:
                name='障碍停车' if key[1] else '净空恢复' if last and last[1] else STAGES[key[0]]
                entry=QListWidgetItem(f"  {r['ms']/1000:05.2f} s      {name}")
                self.milestones.append(i);self.events.addItem(entry);last=key
        self.events.currentRowChanged.connect(self.jump)
        self.info=label('','muted',True);side.addWidget(self.info)
        self.play=button('播放',self.toggle,'primary','play')
        self.speed=combo(['1×','2×','4×','8×'],72);self.speed.setMaximumWidth(76)
        self.speed.setCurrentIndex(2);self.speed.currentIndexChanged.connect(self.change_rate)
        self.speed.setToolTip('按虚拟心跳时间播放')
        self.slider=QSlider(Qt.Horizontal);self.slider.setRange(0,len(f)-1)
        self.slider.valueChanged.connect(self.select);self.slider.sliderPressed.connect(self.stop)
        self.slider.setStyleSheet('QSlider::groove:horizontal{background:#d6e5e2;height:6px;border-radius:3px;}QSlider::sub-page:horizontal{background:#118466;border-radius:3px;}QSlider::handle:horizontal{background:white;border:2px solid #08785f;width:13px;margin:-5px 0;border-radius:8px;}')
        self.frame_index=label('','muted')
        self.frame_index.setMinimumWidth(87)
        l.addLayout(row(self.play,button('上一帧',lambda:self.move(-1),'smallBtn'),button('下一帧',lambda:self.move(1),'smallBtn'),
                        self.slider,self.frame_index,self.speed,gap=8))
        l.addWidget(label(f"模拟启动 → 循迹 → 遇障 → 取放 → 返航     ·     {len(f)} 帧串口与心跳对照     ·     {len(self.pages)} 帧 OLED 总线图像     ·     每 200 ms 取样一次。",'small',True))
        self.select(0)
    def change_rate(self,*_):
        self.timer.setInterval(200//(2**self.speed.currentIndex()))
    def toggle(self):
        if self.timer.isActive():return self.stop()
        if self.slider.value()>=len(self.frames)-1:self.slider.setValue(0)
        self.play.setText('暂停');self.change_rate();self.timer.start()
    def stop(self):
        self.timer.stop();self.play.setText('播放')
    def jump(self,index):
        if 0<=index<len(self.milestones):
            self.stop();self.slider.setValue(self.milestones[index])
    def move(self,delta):
        self.stop();self.slider.setValue(self.slider.value()+delta)
    def next(self):
        self.slider.setValue(self.slider.value()+1)
        if self.slider.value()==len(self.frames)-1:self.stop()
    def select(self,i):
        d=self.frames[i]
        ts,x,y,a,z,cargo=self.data['trace'][i]
        self.route.info={'s':d,'pos':[x,y,a,z],'adc':[d[f'adc{k}'] for k in range(5)],'payload':cargo,
            'signals':['block'] if d['distance']==130 else [],
            'history':[(t['left'],t['right']) for t in self.frames[max(0,i-101):i+1]]}
        self.route.update()
        j=bisect.bisect_right(self.pages,d['ms'])-1
        self.oled.update_data(self.data['display'][j][1] if j>=0 else '00'*1024)
        self.page.setText(f"总线帧   {j+1} / {len(self.pages)}")
        self.info.setText(f'轮轴   X {x:.1f}   Y {y:.1f}  mm\n固件   {self.data["sha256"][:12]}')
        with QSignalBlocker(self.events):self.events.setCurrentRow(bisect.bisect_right(self.milestones,i)-1)
        self.frame_index.setText(f'{i+1} / {len(self.frames)}')
    def orbit(self):
        self.stop()
        i=self.slider.value()
        self.accept()
        QTimer.singleShot(0,lambda:self.win.view_model(2,i))
    def pinout(self,kind,key):
        if not self.win.studio:return
        self.accept();self.win.tab(0);self.win.studio.focus_path(kind,key)
    def export(self):
        self.stop()
        folder=self.win.ws.path/'exports'
        folder.mkdir(exist_ok=True)
        dest=folder/('仿真试车-'+stamp()+'.csv')
        try:export_trace(self.data,dest);open_path(folder)
        except OSError as e:self.win.error(str(e))
