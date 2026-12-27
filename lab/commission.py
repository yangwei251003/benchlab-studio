"""Interactive BL2 signal replay. Physical and virtual histories never mix."""
from .canvas import *
from .style import box,row,label,button
from .workspace import read_json,save_json
from .hardware import current_build,stamp
from .telemetry import desc,validate,recent_sample,calibration_range,compare_contrast
from .agv import FAULTS,CAUSES,STAGES
from PySide6.QtCore import QSignalBlocker
from PySide6.QtWidgets import QSlider,QVBoxLayout,QFrame

class Signals(BoardCanvas):
    def __init__(self):
        super().__init__()
        self.cw=1180;self.ch=302;self.bg=ICE;self.frame=None
        self.setMinimumHeight(238);self.setMaximumHeight(296)
    def signal(self,p,x,y,w,h,title,value,net,on=False,tint=TEAL):
        focus=self.hover==('net',net)
        a=rect(p,x,y,w,h,'#e1f5ee' if on else WHITE,8,tint if focus else BORDER,3 if focus else 1)
        self.hit(a,'net',net,net+'    定位接线')
        text(p,title,x+13,y+5,w-26,h*.41,17,MUTE,False,LEFT)
        text(p,value,x+13,y+h*.41,w-26,h*.55,21,tint if on else INK,True,LEFT)
    def scene(self,p):
        draw_grid(p,self.cw,self.ch)
        d=self.frame
        if not d:
            text(p,'等待读数',270,57,640,61,34,INK,True)
            text(p,'无硬件时点「虚拟读回」，逐帧查看启动、输出、避障和急停。',68,124,1044,53,23,TEAL,True)
            text(p,'实际读取前断开动力、架空车轮。数据来自两次心跳或 4 秒串口采样。',59,183,1062,43,20,MUTE)
            return
        rect(p,14,13,427,276,'#113c3c',13)
        text(p,'循迹    /    ADC  0 – 4095',33,25,380,40,22,'#d2eee8',True,LEFT)
        for i in range(5):
            a=d.get('adc'+str(i));x=40+i*80;key='IR'+str(1+i)
            seen=bool(d['mask']&(1<<i));col='#6deac4' if seen else '#86b4c1'
            self.hit(QRectF(x-11,66,75,207),'net',key,key+'  ·  点击查看引脚')
            rect(p,x,75,53,117,'#315557',8,WHITE if self.hover==('net',key) else None)
            if a is not None:
                h=max(3,a/4095*117)
                rect(p,x,192-h,53,h,col,5)
            text(p,str(a) if a is not None else '—',x-8,193,69,40,21,WHITE,True,mono=True)
            text(p,'PA'+str(i),x-8,231,69,37,21,col,True,mono=True)
        x=456
        distance='无目标' if d['distance']==2000 else f"{d['distance']} mm" if d['distance'] else '无脉冲'
        self.signal(p,x,14,179,86,'PB8    测距',distance,'RANGE',bool(d.get('blocked')),RED)
        self.signal(p,645,14,186,86,'PB6 / 7   OLED','已应答' if d['oled'] else '未应答','SCL',bool(d['oled']))
        self.signal(p,841,14,158,86,'PA8    升降',str(d['servo'])+' µs' if d['servo'] else '无脉冲','LIFT',bool(d['servo']))
        self.signal(p,1009,14,157,86,'站标计数',str(d['markers'])+' / 3','IR3',bool(d['markers']))
        for k,(name,pin,net) in enumerate([('启停','PB11','KEY'),('下限','PB14','LOW'),('上限','PB15','HIGH'),('载物','PB9','LOAD'),('急停','PB5','STOP')]):
            active=bool(d['flags']&(1<<k))
            self.signal(p,x+k*144,110,134,82,pin+'    '+name,'1   触发' if active else '0   释放',net,active,RED if k==4 else TEAL)
        for j,(name,key,net) in enumerate([('左轮','left','PWMA'),('右轮','right','PWMB')]):
            self.signal(p,x+156*j,202,146,85,name+' PWM',f"{d[key]/10:.1f} %",net,bool(d[key]))
        bad=d['fault']
        value=f'E{bad:02}  '+FAULTS[bad] if bad else '按键暂停' if d.get('pause') else '前方有障碍' if d.get('blocked') else STAGES[d['stage']]
        rect(p,768,202,398,85,'#fbe8df' if bad else '#e8f3f0',8)
        text(p,'当前状态   /   指令值，非实测转速',781,205,365,36,16,MUTE,False,LEFT)
        text(p,value,781,238,365,45,22,RED if bad else TEAL,True,LEFT)

class Commission(QFrame):
    def __init__(self,win):
        super().__init__()
        self.win=win;self.folder=win.ws.path;self.frames=[];self.origin='';self.live=False;self.identity=''
        self.white=None;self.sequence=0;self.setObjectName('card')
        l=QVBoxLayout(self);l.setSpacing(8);l.setContentsMargins(13,11,13,13)
        self.source=label('尚无读数','quiet')
        self.demo=button('虚拟读回',self.replay,'','play')
        self.recent=button('上次实测',self.from_disk)
        l.addLayout(row(self.source,None,button('全程回放',win.replay_drive,'plain','play'),self.demo,self.recent,button('问 Codex',self.ask,'plain','robot')))
        self.plot=Signals();self.plot.tapped.connect(self.focus);l.addWidget(self.plot)
        self.slider=QSlider(Qt.Horizontal);self.slider.valueChanged.connect(self.update_frame)
        self.slider.setStyleSheet('QSlider::groove:horizontal{background:#d6e5e2;height:6px;border-radius:3px;}QSlider::sub-page:horizontal{background:#118466;border-radius:3px;}QSlider::handle:horizontal{background:white;border:2px solid #08785f;width:13px;margin:-5px 0;border-radius:8px;}')
        self.slider.setPageStep(1);self.slider.setSingleStep(1);self.slider.setEnabled(False)
        self.position=label('暂无帧','muted');self.position.setMinimumWidth(165)
        l.addLayout(row(button('‹',lambda:self.skip(-1),'smallBtn'),self.slider,button('›',lambda:self.skip(1),'smallBtn'),self.position))
        self.issue=label('点图中通道可以追线。离线回放不会写入现场记录。','muted',True);l.addWidget(self.issue)
        self.white_btn=button('记白底',lambda:self.remember(True))
        self.black_btn=button('记黑面',lambda:self.remember(False))
        self.white_btn.setEnabled(False);self.black_btn.setEnabled(False)
        self.note=label('实测全白、全黑各一次。两组样本需来自同一设备。','small',True)
        l.addLayout(row(self.white_btn,self.black_btn,self.note))
    def focus(self,kind,net):
        if not self.win.studio:return
        self.win.tab(0);s=self.win.studio;s.set_map(1);s.focus_path(kind,net)
    def skip(self,delta):self.slider.setValue(self.slider.value()+delta)
    def clear(self,message):
        self.frames=[];self.white=None;self.live=False;self.origin=''
        self.win.heart.setText('当前没有可显示的搬运车数据，需重新采样或选择回放。')
        self.slider.setEnabled(False);self.plot.frame=None;self.plot.update()
        self.white_btn.setEnabled(False);self.black_btn.setEnabled(False)
        self.issue.setText(message);self.position.setText('暂无帧');self.source.setText('尚无读数')
        self.note.setText('需要新采样后才能标定。')
    def replay(self):
        test=read_json(self.folder/'build/simulation.json',{})
        version=read_json(self.folder/'build/result.json',{})
        frames=test.get('offline_flash',{}).get('result',{}).get('virtual_uart')
        if not (frames and current_build(self.folder,version) and test.get('sha256')==version.get('sha256')
                and test.get('source_sha256')==version.get('source_sha256')):
            return self.clear('请先到「任务仿真」点「编译并自检」，再读回对应的虚拟记录。')
        self.show_readings(frames,'仿真  ·  虚拟闪存启动  /  BL2')
    def from_disk(self):
        try:r=recent_sample(self.folder)
        except ValueError as e:return self.clear(str(e))
        self.show_readings(r['frames'],'历史实测   ·   '+r['source']+'   '+r['at'][:15])
    def show_readings(self,frames,label_text,device=''):
        self.frames=[validate(d) for d in frames];self.origin=label_text
        self.live=bool(device);self.sequence+=1
        if not self.live:
            self.win.heart.setText('历史记录，仅显示采样时的状态。请重新采样后再标定。' if '历史' in label_text
                                   else '虚拟读回演示。最后一帧主动触发 E01 急停，用来核对停机输出。')
        if device!=self.identity or not self.live:self.white=None
        self.identity=device
        self.win.badge(self.source,label_text,'badge' if self.live else 'quiet')
        with QSignalBlocker(self.slider):
            self.slider.setRange(0,len(frames)-1);self.slider.setValue(len(frames)-1)
        self.slider.setEnabled(len(frames)>1)
        self.white_btn.setEnabled(self.live);self.black_btn.setEnabled(self.live and bool(self.white))
        self.note.setText('请将五路全部对准白底，读数后点「记白底」。' if self.live and not self.white else '请铺满黑面重新读取，再点「记黑面」。' if self.live else '回放模式不参与实物标定。')
        self.update_frame()
    def update_frame(self,*_):
        if not self.frames:return
        i=self.slider.value();d=self.frames[i]
        self.plot.frame=d;self.plot.update()
        self.position.setText(f"第 {i+1} / {len(self.frames)} 帧"+(f"   {d['ms']} ms" if 'ms' in d else ''))
        self.issue.setText(CAUSES[d['fault']] if d['fault'] else '前方有障碍。清空后等待持续净空。' if d.get('blocked') else 'OLED 未应答，核对 PB6 / PB7、上拉、电源与地址。' if not d['oled'] else '点击任一数值追线。急停输入为 1 时，须独立核实动力断电。')
    def remember(self,is_white):
        if not self.live:return
        try:
            sample=calibration_range(self.frames)
            if is_white:
                self.white=(self.sequence,sample);self.black_btn.setEnabled(False)
                self.note.setText('白底已记。换全黑面，重新采样后再点「记黑面」。')
                return
            if not self.white or self.sequence==self.white[0]:raise ValueError('请重新采样黑面')
            r=compare_contrast(self.white[1],sample)
            save_json(self.folder/'samples'/(stamp()+'-contrast.json'),r)
            self.note.setText(r['summary']);self.win.ws.log('循迹标定  '+r['summary'])
            self.white=None;self.black_btn.setEnabled(False)
        except ValueError as e:self.note.setText(str(e))
    def ask(self):
        if not self.plot.frame:return self.win.ask('请指导我使用本项目运行检测页做断动力静态测试。')
        self.win.ask(self.origin+'，当前帧 '+str(self.plot.frame)+'。'+self.note.text()+' 请解释读数和可能的接线问题，先查项目和固件，不要直接写入硬件。')
