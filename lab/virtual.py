"""A live test bench for the compiled Cortex-M3 controller, with no physical IO."""
import json,sys,time
from pathlib import Path
from PySide6.QtCore import QProcess,QTimer
from .agv import STAGES,FAULTS,CAUSES,STOPS,MARK,BAR,TRACK,xy_at,YC,YT,YB,X0,X1,R,TABS,TAB_REACH,TAB_WIDTH
from .canvas import *
from .style import box,label,row,button,ROOT
from .studio import combo,rule,options
from .workspace import save_json,read_json
from .hardware import stamp,current_build
from PySide6.QtWidgets import QFrame,QCheckBox,QComboBox

CASES=[
 ('','正常取货与返航',''),('stop','按下物理急停','STOP'),('range','测距断线','RANGE'),
 ('white','白地丢线','IR3'),('dark','五路全黑','IR3'),('limit','双限位冲突','LOW'),
 ('empty','货架没有货盘','LOAD'),('lost','运输途中掉货','LOAD'),('stuck','卸货开关卡住','LOAD'),
 ('jam','升降卡在下限','LIFT'),('no_top','收不到上限位','HIGH'),('stall','轮子停转','PWMA'),
 ('adc','ADC 无响应','IR1'),('no_mark','停车横标消失','IR3'),('wrong','左右站码贴反','IR1'),('no_code','漏贴站码','IR5'),
 ('no_low','下限位断开','LOW'),('late','控制周期超时','')]
FAULT_NET={1:'STOP',2:'RANGE',3:'HIGH',4:'LOW',5:'IR3',6:'HIGH',7:'LOAD',8:'LOAD',9:'LOAD',10:'IR3',11:'PWMA',12:'IR1',14:'IR3',15:'LIFT',16:'IR1',17:'IR3'}

class Oled(QWidget):
    def __init__(self):
        super().__init__();self.frame=None
        self.setFixedHeight(132);self.setMinimumWidth(128);self.setToolTip('128 × 64 · 直接显示 ARM 固件 agv_display 写入的 SSD1306 位图')
    def update_data(self,hex_string):
        data=bytes.fromhex(hex_string)
        if len(data)!=1024:return
        # A page is 8 vertical pixels, LSB at the top.
        pix=bytes((data[page*128+x]>>y)&1 for page in range(8) for y in range(8) for x in range(128))
        img=QImage(pix,128,64,128,QImage.Format_Indexed8).copy()
        img.setColorTable([QColor('#0b1d2a').rgb(),QColor('#90f6ff').rgb()])
        self.frame=img;self.update()
    def paintEvent(self,e):
        p=QPainter(self)
        rect(p,0,0,self.width(),self.height(),'#0b1d2a',10)
        if self.frame:
            w=min(self.width()-8,248);p.drawImage(QRectF((self.width()-w)/2,(self.height()-w/2)/2,w,w/2),self.frame)
        else:text(p,'等待 ARM 固件',0,0,self.width(),self.height(),14,'#b1dfdf')
        p.end()

class Route(BoardCanvas):
    def __init__(self):
        super().__init__();self.cw=1170;self.ch=770;self.bg='#f5f9f7'
        self.info=None;self.message='正在载入 ARM 程序…'
    def scene(self,p):
        draw_grid(p,self.cw,self.ch)
        if not self.info:return text(p,self.message,70,60,1030,645,24,MUTE,True,MID,False,True)
        r=self.info;s=r['s']
        fault=s['fault'];stage=s['stage']
        state=FAULTS[fault] if fault else '暂停' if s['pause'] else '避障停车' if s['blocked'] else STAGES[stage]
        tone=RED if fault else AMBER if s['pause'] or s['blocked'] else TEAL
        if stage==8:return self.service(p,r)
        rect(p,20,15,1130,77,WHITE,14,BORDER)
        disc(p,50,54,8,tone)
        text(p,state,70,25,307,55,27,tone,True,LEFT)
        for i,lab in enumerate(('H  起点','A  取货','B  卸货','H  返航')):
            x=395+i*145;done=0 if stage==0 else min(3,s['markers'])
            if i:line(p,[(x-24,54),(x-5,54)],'#afc4bc',2.5)
            rect(p,x,31,115,46,'#ddf4ea' if i<=done else '#eff3f2',13)
            text(p,lab,x,29,115,48,20,TEAL if i<=done else MUTE,True)
        text(p,'%05.2f s'%(s['ms']/1000),955,25,164,58,26,INK,True,RIGHT,True)
        # Analytic circular ends and straight segments are shared with World.
        p.save();p.translate(103,86);p.scale(.586,.501)
        rect(p,X0-R-23,YT-23,X1-X0+2*R+46,2*R+46,None,R+23,'#dfebe7',79)
        rect(p,X0-R,YT,X1-X0+2*R,2*R,None,R,'#233b3a',TRACK)
        for k,dist in STOPS.items():
            x,y,a=xy_at(dist);sgn=1 if k!='B' else -1
            rect(p,x+MARK*sgn-BAR/2,y-32,BAR,64,BLACK)
            for along,side in TABS[k]:
                rect(p,x+(MARK+along)*sgn-TAB_WIDTH/2,y+min(0,TAB_REACH*side*sgn),TAB_WIDTH,TAB_REACH,BLACK)
            if k!='H':
                for o in (-1,1):
                    rect(p,x-92,y+o*92-9,184,18,'#aa8050',5,'#7e623d',2)
                    for d in (-1,1):disc(p,x+72*d,y+o*92,4,WHITE)
            else:
                rect(p,x-108,y-73,216,146,None,12,TEAL,4)
            text(p,{'H':'H  出发','B':'B  卸货','A':'A  取货'}[k],x-143,y-190 if sgn==1 else y+117,286,65,36,INK,True)
            if r['payload']==k:parcel(p,x,y)
        for x,y,f in [(782,YT,1),(1105,YB,-1)]:
            poly(p,[(x-15*f,y-22),(x+20*f,y),(x-15*f,y+22)],'#159d7c')
        x,y,yaw,z=r['pos']
        p.save();p.translate(x,y);p.rotate(math.degrees(yaw))
        for o in (-1,1):rect(p,-22,o*61-12,45,24,BLACK,6)
        rect(p,-120,-50,242,100,INK,12,WHITE,4)
        rect(p,-40,-46,83,92,'#f5b637',7)
        rect(p,-108,-33,47,66,'#639d94',4)
        disc(p,-88,21,11,'#db4b34')
        rect(p,49,-42,58,84,WHITE,4)
        for j in range(4):line(p,[(60,-26+j*16),(96,-26+j*16)],TEAL,6)
        poly(p,[(113,-22),(146,0),(113,22)],'#00a786')
        if r['payload']=='lift':parcel(p,0,0)
        if 'block' in r['signals']:
            rect(p,251,-68,31,136,RED,7,WHITE,3)
            for cy in (-48,-12,24):line(p,[(257,cy),(276,cy+16)],WHITE,7)
        p.restore();p.restore()
        rect(p,337,270,490,101,WHITE,14,BORDER)
        cargo={'A':'货盘在 A 站','B':'货盘已送达 B 站','lift':'载货运输','lost':'货盘掉落'}[r['payload']]
        text(p,cargo,348,281,242,34,22,RED if r['payload']=='lost' else INK,True)
        text(p,'升降   %.1f mm'%(12*z),580,281,230,34,22,INK,True)
        mm=s['distance']
        dist='无目标' if mm==2000 else str(mm)+' mm' if mm else '无信号'
        text(p,'前方  '+dist,349,322,238,35,20,RED if s['blocked'] else MUTE)
        text(p,(str(s['servo'])+' µs' if s['servo'] else '舵机无脉冲'),585,322,219,35,20,MUTE)
        self.hit(QRectF(337,270,490,101),'net','LOAD','货盘状态、距离和升降信号')
        self.indicators(p,r)
    def service(self,p,r):
        s=r['s'];pulse=s['servo'];pos=(1500,1200,1800)[s['word']]
        rect(p,20,15,1130,507,WHITE,17,BORDER)
        text(p,'舵机校中    /    电机始终禁用',55,45,991,53,29,TEAL,True,LEFT)
        text(p,'模拟上电时按住启停键 2.2 秒并松开。实物需先摘掉舵臂、断开两台电机。',56,105,1051,41,21,MUTE,False,LEFT)
        rect(p,104,225,332,201,BLACK,22)
        for x in (87,454):
            rect(p,x-28,272,56,106,INK,14);disc(p,x,325,14,'#e2b657')
        disc(p,269,324,82,'#91a09d');disc(p,269,324,62,'#efbd50')
        p.save();p.translate(269,324)
        if pulse:p.rotate((pulse-1500)*.09)
        rect(p,-19,-143,38,160,WHITE,15,'#7b8d84',2)
        for i in range(5):disc(p,0,-120+i*18,5,'#9caea5')
        disc(p,0,0,17,MUTE);p.restore()
        for j,k in enumerate((1500,1200,1800)):
            x=566+184*j;hot=k==pos
            rect(p,x,221,162,100,TEAL if hot else ICE,15)
            text(p,['中位','低位','高位'][j],x,231,162,35,20,WHITE if hot else MUTE,True)
            text(p,f'{k} µs',x,269,162,43,25,WHITE if hot else INK,True)
        text(p,('输出中    ' if pulse else '下一档    ')+str(pos)+' µs',565,353,544,64,35,TEAL if pulse else INK,True)
        text(p,'仅示意角度，实际方向与行程请空载核对。',202,447,764,47,20,MUTE)
        self.indicators(p,r)
    def indicators(self,p,r):
        s=r['s']
        rect(p,20,548,1130,207,'#142f33',17)
        text(p,'循迹 ADC   ·   左 → 右',45,563,308,37,20,'#e7faf5',True,LEFT)
        for i,n in enumerate(r['adc']):
            x=48+i*58;d=(n/4095)*80
            rect(p,x,616,39,80,'#29484b',7)
            rect(p,x,696-d,39,d,'#65e7b9' if s['mask']&(1<<i) else '#548da1',5)
            text(p,str(n),x-9,700,57,33,19,'#dcf6f4',True,mono=True)
            self.hit(QRectF(x,611,42,124),'net','IR'+str(i+1),'PA'+str(i)+' · '+str(n))
        line(p,[(350,575),(350,730)],'#365658',2)
        text(p,'轮速指令  PWM',376,564,230,35,20,'#e7faf5',True,LEFT)
        for j,(k,c) in enumerate([('left','#5ceab6'),('right','#7cc6ff')]):
            text(p,('左' if not j else '右')+' %.1f%%'%(s[k]*.1),571+117*j,564,111,36,19,c,True)
        for y in (619,668,717):line(p,[(379,y),(797,y)],'#325356',1.4)
        for j,c in enumerate(['#5ceab6','#7cc6ff']):
            values=r['history'][-102:]
            points=[(798-(len(values)-i-1)*4.1,718-d[j]*.103) for i,d in enumerate(values)]
            if len(points)>1:line(p,points,c,3.2 if j else 4,j==1)
        self.hit(QRectF(364,560,435,166),'mod','drive','电机占空比指令，不代表实测轮速')
        line(p,[(820,575),(820,730)],'#365658',2)
        for i,(lab,k,net) in enumerate([('下限',2,'LOW'),('上限',4,'HIGH'),('货物',8,'LOAD'),('急停',16,'STOP')]):
            x=848+i%2*141;y=575+i//2*55;on=s['flags']&k
            rect(p,x,y,129,42,('#ab3f36' if i==3 else '#136f5e') if on else '#26484b',8)
            disc(p,x+19,y+21,6,'#fff9e8' if on else '#6f9394')
            text(p,lab+('  1' if on else '  0'),x+31,y+2,90,38,20,'#d4f1e7' if on else '#a5c6c1',True)
            self.hit(QRectF(x,y,128,42),'net',net,'有效为 1，点击定位引脚')
        text(p,'触发为 1  ·  点击查线',852,686,265,40,18,'#c3e4d9')
def parcel(p,x,y):
    rect(p,x-48,y-97,96,194,'#94683f',6,WHITE,3)
    rect(p,x-40,y-56,80,112,'#ecab61',5)
    rect(p,x-6,y-53,12,106,'#ffe2af',1)
    rect(p,x+10,y-38,19,36,WHITE,1)
class Live(QFrame):
    def __init__(self,host):
        super().__init__()
        self.studio=host
        self.path=host.m.path
        self.proc=None;self.busy=False;self.turn=0;self.pin=False;self.sent_reset=False
        self.delay=False;self.freeze=False;self.trace={};self.done='';self.service_mode=False
        self.tick=QTimer(self);self.tick.setInterval(40);self.tick.setTimerType(Qt.PreciseTimer);self.tick.timeout.connect(self.advance)
        layout=row(gap=12);self.setLayout(layout)
        panel,l=box('card',12,8);layout.addWidget(panel,1)
        side,r=box('card',14,9);side.setFixedWidth(294);host.side_panels.append(side);layout.addWidget(side)
        self.btn=button('模拟发车',self.key,'primary','play');self.btn.setEnabled(False)
        self.hold=button('定格',self.toggle,'smallBtn')
        self.step=button('单步',self.single,'smallBtn');self.step.setToolTip('冻结仿真时钟并运行一个 10 ms 控制周期')
        self.rate=combo(['1×','2×','4×','8×'],64);self.rate.setCurrentIndex(2);self.rate.setMaximumWidth(73)
        l.addLayout(row(self.btn,button('复位',self.reset,'smallBtn','refresh'),self.hold,self.step,None,self.rate,gap=6))
        self.track=Route();self.track.tapped.connect(host.focus_path)
        l.addWidget(self.track,1)
        self.events=label('当前只运行软件仿真。','muted',True);self.events.setMinimumHeight(34)
        l.addWidget(self.events)
        self.sha=label('ARM','small')
        self.service_btn=button('校中',lambda:self.reset(True),'plain')
        self.service_btn.setToolTip('模拟长按复位进入舵机校中，当前仿真进度会重置')
        r.addLayout(row(label('OLED','h3'),self.sha,None,self.service_btn,gap=3))
        self.oled=Oled();r.addWidget(self.oled)
        self.block=QCheckBox('前方放置障碍  ·  130 mm');self.block.toggled.connect(self.input_changed);r.addWidget(self.block)
        self.case=combo([x[1] for x in CASES]);self.case.currentIndexChanged.connect(self.choose_case)
        self.case.setToolTip('发车前选择故障会在启动 1.3 秒后注入，行驶中选择立即生效。复位清空情景。')
        r.addLayout(row(label('情景','muted'),self.case))
        r.addWidget(rule())
        self.tip=label('按模拟发车，观察取货、送货和返航。','',True)
        self.tip.setMinimumHeight(55);r.addWidget(self.tip)
        self.locate=button('查对应引脚',self.pinout,'plain','board')
        self.explain=button('问 Codex',self.consult,'plain','robot')
        r.addLayout(row(self.locate,self.explain,gap=3))
        r.addStretch()
        self.audit=button('编译并自检',lambda:host.win.sim(),'smallBtn')
        self.info=button('记录',self.history,'smallBtn')
        self.replay=button('全程回放',self.studio.win.replay_drive,'smallBtn')
        self.replay.setToolTip('从复位启动到送货返航。按时间回看 PWM、传感器和 OLED 总线帧。')
        r.addLayout(row(self.audit,self.replay,self.info,gap=4))
        self.trial=label('','small',True);r.addWidget(self.trial)
        self.result()
    def result(self):
        test=read_json(self.path/'build/simulation.json',{})
        compiled=read_json(self.path/'build/result.json',{})
        if compiled and not current_build(self.path,compiled):
            self.source_changed()
            return
        if self.validated(test,compiled):
            self.trial.setText(f"{len(test['cases'])} 项通过"+('  ·  虚拟写入已验证' if test.get('offline_flash') else '  ·  软件自检'))
        else:self.trial.setText('未自检此版本，实物待验证')
    def validated(self,test,compiled):
        return (bool(test) and bool(compiled) and test.get('sha256')==compiled.get('sha256')
                and test.get('source_sha256')==compiled.get('source_sha256')
                and test.get('wiring',{}).get('wiring_id')==self.studio.m.key)
    def source_changed(self):
        self.close_worker();self.track.info=None;self.track.message='固件已修改，请点「编译并自检」。';self.track.update()
        self.btn.setEnabled(False);self.done='stale';self.trial.setText('需要重新编译')
    def built(self):
        self.done='';self.close_worker();self.track.info=None;self.result()
        if self.isVisible():self.ensure()
    def showEvent(self,e):
        super().showEvent(e)
        QTimer.singleShot(0,self.ensure)
    def hideEvent(self,e):
        self.tick.stop()
        super().hideEvent(e)
    def ensure(self):
        if not self.isVisible() or self.done=='stale':return
        if not (self.path/'build/app.bin').exists():
            self.track.message='还没有固件，请点「编译并自检」。';self.track.update();return
        if not current_build(self.path):self.source_changed();return
        if self.proc is not None:
            if self.proc.state()!=QProcess.NotRunning:self.tick.start()
            return
        self.rx=bytearray();self.err='';self.pending=bool(self.block.isChecked());self.busy=True;self.freeze=False
        self.pin=False;self.sent_reset=False;self.turn=0;self.service_mode=False
        self.hold.setText('定格');self.delay=bool(self.case.currentIndex())
        self.track.info=None;self.track.message='正在加载 ARM 固件…';self.track.update()
        self.btn.setEnabled(False);self.btn.setText('载入中')
        self.proc=q=QProcess(self)
        q.setWorkingDirectory(str(ROOT))
        q.readyReadStandardOutput.connect(self.collect)
        q.readyReadStandardError.connect(self.read_error)
        q.errorOccurred.connect(self.problem);q.finished.connect(self.finished)
        q.start(str(Path(sys.executable).with_name('python.exe')),['-X','utf8','-m','lab.agv',str(self.path),'--live'])
        self.tick.start()
    def problem(self,*args):
        if self.proc:
            self.err+=self.proc.errorString()
            self.failed()
    def read_error(self):
        if self.proc:self.err+=bytes(self.proc.readAllStandardError()).decode('utf8','replace')
    def finished(self,*args):
        if self.proc:self.failed()
    def failed(self):
        self.tick.stop();self.read_error()
        self.track.info=None;self.track.message='仿真未运行，请重新编译或检查固件。\n'+(self.err.splitlines()[-1] if self.err else '仿真进程结束')[:150]
        self.track.update();self.btn.setEnabled(False);self.tip.setText('请点「编译并自检」检查控制接口。')
    def close_worker(self):
        self.tick.stop()
        if self.proc:
            q=self.proc;self.proc=None
            q.closeWriteChannel()
            if not q.waitForFinished(900):q.kill();q.waitForFinished(1300)
            q.deleteLater()
    def collect(self):
        if not self.proc:return
        self.rx.extend(bytes(self.proc.readAllStandardOutput()))
        while b'\n' in self.rx:
            line,_,self.rx=self.rx.partition(b'\n')
            try:
                packet=json.loads(line.decode('utf-8'))
                self.paint_packet(packet)
            except Exception as e:
                self.err=str(e);self.failed();return
            self.busy=False
    def paint_packet(self,r):
        self.track.info=r;self.track.update();self.oled.update_data(r['screen'])
        s=r['s'];k=s['stage'];fault=s['fault']
        self.sha.setText('ARM  ·  '+r['sha'][:9])
        self.btn.setEnabled(k not in (6,7) and (k!=0 or bool(s['ready'])))
        self.btn.setText('点动一档' if k==8 else '已锁定' if fault else '任务完成' if k==6 else '模拟发车' if not k else '模拟恢复' if s['pause'] else '模拟暂停')
        events=r['events']
        self.events.setText('   →   '.join('%.2fs  %s'%(t/1000,m) for t,m,x,y in events[-3:]))
        self.tip.setText((f'E{fault:02}  {FAULTS[fault]}\n'+CAUSES[fault]) if fault else
                 '点动时输出最长 1.2 秒。三档循环，点复位退出。' if k==8 else
                 '停车等待。移开障碍后，净空达到 280 mm 并保持 350 ms 才能继续。' if s['blocked'] else
                 '货盘到达 B，车辆返回 H。复位可恢复场景并重试。' if k==6 else
                 '已按键暂停，再按恢复。' if s['pause'] else
                 '已预选情景，发车 1.3 秒后生效。故障时点复位清除。' if not k and self.case.currentIndex() else
                 '情景会改变传感器输入。故障锁定后请清除并复位。' if self.case.currentIndex() else
                 '按模拟发车，观察 A 站取货、B 站卸货和返航。可随时加入障碍。' if not k else
                 ['','抵达 A 前，确保平台在下限。','到上限后核对载物开关。','载货低速循迹，监测上限和货物。','下降到下限后，载物开关应释放。','空车返回 H，找第三条横标。'][k])
        if k in (6,7) and not self.sent_reset:
            self.tick.stop()
            if self.done!=r['sha']+str(k)+str(s['ms']):
                self.done=r['sha']+str(k)+str(s['ms'])
                name=STAGES[k] if not fault else 'E%02d '%fault+FAULTS[fault]
                self.studio.win.ws.log('软件仿真  '+name+'  %.2f 秒  '%(s['ms']/1000)+r['sha'][:12])
                self.trace={key:r[key] for key in ('sha','pos','s','events','signals','payload','adc','history')}
                save_json(self.path/'build/last-run.json',self.trace)
    def choose_case(self,*args):
        self.delay=not self.track.info or self.track.info['s']['stage']==0
        if self.delay and self.case.currentIndex():self.tip.setText('已预选情景，模拟发车 1.3 秒后生效。')
        self.input_changed()
    def input_changed(self,*args):
        self.pending=True
        if self.proc and not self.freeze:self.tick.start()
    def send(self,steps):
        if self.busy or not self.proc or self.proc.state()!=QProcess.Running:return
        if self.sent_reset:steps=0  # World.reset() already advances through its 300 ms startup
        signal=CASES[self.case.currentIndex()][0]
        signals=[signal] if signal and not self.delay else []
        if self.block.isChecked():signals.append('block')
        data={'signals':signals,'key':self.pin,'steps':steps,'reset':self.sent_reset,'after_start':signal if self.delay else ''}
        data['service']=self.service_mode
        self.pin=False;self.pending=False;self.sent_reset=False;self.busy=True
        self.proc.write((json.dumps(data)+'\n').encode())
    def advance(self):
        if self.busy or self.freeze or not self.track.info:return
        s=self.track.info['s']
        if not self.pending and not self.pin and ((s['stage']==0 and s['ready']) or s['stage'] in (6,7)
                 or (s['stage']==8 and not s['servo'] and s['keyup'] and not s['blocked'])):return
        self.send(4*(2**self.rate.currentIndex()))
    def key(self):
        self.pin=True;self.pending=True
        self.freeze=False;self.hold.setText('定格');self.tick.start();self.advance()
    def toggle(self):
        self.freeze=not self.freeze
        self.hold.setText('继续' if self.freeze else '定格')
        if not self.freeze:self.tick.start()
    def single(self):
        if not self.freeze:self.toggle()
        self.send(1)
    def reset(self,service=False):
        self.service_mode=service
        if service:self.rate.setCurrentIndex(0)
        self.case.setCurrentIndex(0);self.block.setChecked(False)
        self.freeze=False;self.hold.setText('定格')
        self.pin=False;self.sent_reset=True;self.pending=True;self.done='' if self.done!='stale' else self.done
        if self.proc and self.proc.state()==QProcess.NotRunning:self.close_worker()
        self.ensure()
        if not self.proc:return
        self.service_mode=service;self.sent_reset=True;self.pending=True;self.tick.start();self.advance()
    def pinout(self):
        if not self.track.info:return
        s=self.track.info['s']
        net=CASES[self.case.currentIndex()][2] or FAULT_NET.get(s['fault']) or ('RANGE' if s['blocked'] else 'KEY')
        self.studio.focus_path('net',net)
    def consult(self):
        if self.track.info:
            r=self.track.info
            self.studio.win.ask('这是 ARM 软件仿真。情景 '+self.case.currentText()+'。请根据记录、control.c 和 assembly.json 解释当前反应，列出后续实物怎么检查。\n'+str(r['s'])+'\n'+str(r['events'][-4:]))
    def history(self):
        if not self.track.info:return
        from PySide6.QtWidgets import QDialog,QVBoxLayout,QTextBrowser
        d=QDialog(self);d.setWindowTitle('仿真记录');d.resize(660,505);l=QVBoxLayout(d)
        t=QTextBrowser();rows=['ARM 控制器  '+self.track.info['sha'][:16]+'    ·    轴心坐标 mm']
        for ms,n,x,y in self.track.info['events']:rows.append('%6.2f s     %-14s    X %.1f    Y %.1f'%(ms/1000,n,x,y))
        report=read_json(self.path/'build/simulation.json',{})
        if self.validated(report,read_json(self.path/'build/result.json',{})) and report.get('sha256')==self.track.info['sha']:
            if report.get('offline_flash'):
                res=report['offline_flash']['result']
                rows+=['','虚拟闪存演练  /  未接触实物',report['board']['description'],
                   f"重定位地址 {res['app']}   ·   复位入口 {res['entry']}   ·   心跳 {res['heartbeats']} 次",'备份、写入、全片读回及旧数据核对通过']
            if report.get('drive'):
                drive=report['drive']
                rows+=['','含障碍主循环试车   ·   软件仿真',
                    f"完成 {drive['clock_ms']/1000:.2f} s    心跳 {drive['heartbeats']} 次    串口 {drive['uart_frames']} 帧    OLED {drive['display_frames']} 帧",
                    '以上时间按 200 ms 心跳采样。实时互动仿真按控制周期记录。']
            rows+=['','该固件通过的自检']+['✓  '+x for x in report['cases']]
        t.setPlainText('\n'.join(rows));l.addWidget(t);l.addWidget(button('关闭',d.accept));d.exec()
