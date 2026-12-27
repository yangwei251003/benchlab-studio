"""BenchLab warehouse model. Only simulated signals enter this module.

Embedded ARM code is run in a bounded emulator. The native UI talks to a
separate instance over JSON lines, never opening a physical serial/SWD port.
Coordinates use mm, seconds, +Y down. The axis is the centre of the drive wheels.
"""
from __future__ import annotations
import collections,json,math,struct,sys,time
from pathlib import Path
from .hardware import ROOT,run,binary,digest,build
STAGES=('就绪','前往 A 站','抬起货盘','前往 B 站','放下货盘','返回 H 站','任务完成','故障锁定','舵机校中')
FAULTS=('', '急停回路断开','测距信号失效','上下限位同时触发','行驶中限位丢失','丢失引导线','升降超时','未取到货物',
        '载物状态异常','卸货后仍有压力','横标过宽或车轮停转','站间超时','循迹 ADC 错误','控制周期超时','站标间距过短','限位开关未释放','站码不匹配','未找到停车横标')
CAUSES=('', '切断执行器电源，移除危险后检查常闭触点与 PB5。','检查测距电源、PB8 脉宽与公共地。无目标也必须有脉冲。',
        '断电检查两只限位开关，确认常开端没有接反。','确认平台锁紧、上下限位触点和对应引线。','检查传感器高度、地面反光、黑线宽度和左右顺序。',
        '检查舵机负载、行程与限位，勿用手阻挡。','检查托盘位置和载物微动开关。','停止搬运，检查货盘是否脱落或托盘开关卡住。',
        '确认货架托住货盘，开关能够弹起。','确认横标宽度和电机接线，检查底盘是否被卡住。','检查站标是否完整、轮子是否打滑。','检查模拟信号线与传感器供电。','排查控制周期超时或其他阻塞任务。','站标太密或重复识别，恢复规定间距。','检查升降联动机构是否脱离下限或上限。')
CAUSES+=('核对车头左右、站码次序、五路模拟值和单侧黑胶带。','已读到站码，未及时看到全黑横标。查停车条、轮胎和底盘。')
SLUGS=('stage','fault','pause','blocked','left','right','servo','ready','ms','age','clear','missing','onbar','offbar','armed','markers','lastkey','keytime','keyup','settle','suspect','drift','mask','distance','error','prev','flags','word','leg','stable','ink','window')
# Clockwise oval. The crossbar leading edge is placed about 70 mm
# after each physical hand-off centre. The robot carries a 78 mm sensor boom.
X0=320.;X1=1320.;R=265.;YC=465.;YT=YC-R;YB=YC+R
L=X1-X0;ARC=math.pi*R;LENGTH=2*(L+ARC)
STOPS={'H':185.,'A':775.,'B':L+ARC+530.}
OFFSET=78.;MARK=82.;BAR=28.;TRACK=14.
# Centre offsets from the stop stripe, and side relative to travel.
TABS={'H':[(-154,-1),(-80,1)],'A':[(-80,-1)],'B':[(-80,1)]}
TAB_WIDTH=32.;TAB_REACH=30.
def xy_at(d):
    d%=LENGTH
    if d<L:return X0+d,YT,0.
    if d<L+ARC:
        a=(d-L)/R
        return X1+R*math.sin(a),YC-R*math.cos(a),a
    if d<2*L+ARC:return X1-(d-L-ARC),YB,math.pi
    a=(d-2*L-ARC)/R
    return X0-R*math.sin(a),YC+R*math.cos(a),math.pi+a
def track_distance(x,y):
    return abs(math.hypot(x-min(X1,max(X0,x)),y-YC)-R)
def position(x,y,yaw,forward,right):
    return x+forward*math.cos(yaw)-right*math.sin(yaw),y+forward*math.sin(yaw)+right*math.cos(yaw)

class Arm:
    def __init__(self,project):
        from unicorn import Uc,UC_ARCH_ARM,UC_MODE_THUMB,UC_MODE_MCLASS
        from unicorn.arm_const import UC_ARM_REG_LR,UC_ARM_REG_PC,UC_ARM_REG_R0,UC_ARM_REG_R1,UC_ARM_REG_SP
        self.regs=UC_ARM_REG_LR,UC_ARM_REG_PC,UC_ARM_REG_R0,UC_ARM_REG_R1,UC_ARM_REG_SP
        folder=Path(project)/'build'
        data=(folder/'app.bin').read_bytes()
        self.sha=digest(data)
        meta=json.loads((folder/'result.json').read_text(encoding='utf8'))
        if self.sha!=meta['sha256']:raise ValueError('固件校验值不匹配，请先重新编译')
        self.syms={}
        for line in run([binary('arm-none-eabi-nm'),'-n',folder/'app.elf']).splitlines():
            parts=line.split()
            if len(parts)==3:self.syms[parts[-1]]=int(parts[0],16)
        if not all(k in self.syms for k in ('agv_step','agv_display','range_mm','state','frame')):raise ValueError('当前工程缺少 002 控制接口，请检查源代码')
        self.uc=Uc(UC_ARCH_ARM,UC_MODE_THUMB|UC_MODE_MCLASS)
        self.uc.mem_map(0x08000000,65536)
        self.uc.mem_map(0x20000000,20480)
        self.uc.mem_write(self.syms['__flash_start'],data)
        count=self.syms['_edata']-self.syms['_data']
        if count:self.uc.mem_write(self.syms['_data'],bytes(self.uc.mem_read(self.syms['_load'],count)))
        self.s=self.syms['state'];self.frame=self.syms['frame'];self.input=0x20003200
        self.reset()
    def reset(self):
        self.uc.mem_write(self.s,b'\x00'*128)
        self.uc.mem_write(self.frame,b'\x00'*1024)
    def call(self,key,a,b=0):
        lr,pc,r0,r1,sp=self.regs
        cpu=self.uc
        cpu.reg_write(sp,0x20005000);cpu.reg_write(lr,0x20004801)
        cpu.reg_write(r0,a);cpu.reg_write(r1,b)
        cpu.emu_start(self.syms[key]|1,0x20004800,count=50000)
        if cpu.reg_read(pc)!=0x20004800:raise RuntimeError('程序未在指令预算内返回 '+key)
        return cpu.reg_read(r0)
    def step(self,flags,mm,adc):
        self.uc.mem_write(self.input,struct.pack('<7I',flags,mm,*adc))
        self.call('agv_step',self.s,self.input)
        return dict(zip(SLUGS,struct.unpack('<24I2i6I',self.uc.mem_read(self.s,128))))
    def oled(self):
        self.call('agv_display',self.s,self.frame)
        return bytes(self.uc.mem_read(self.frame,1024))

class World:
    def __init__(self,project,arm=None):
        self.arm=arm or Arm(project)
        self.reset()
    def reset(self,service=False):
        self.arm.reset()
        self.init_rig()
        if service:self.press=236
        for _ in range(245 if service else 30):self.step()
    def init_rig(self):
        self.x,self.y,self.a=xy_at(STOPS['H'])
        self.vl=self.vr=self.z=self.lag=0.
        self.signals=set()
        self.payload='A'
        self.events=[]
        self.press=0;self.stats={};self.adc=[0]*5
        self.history=collections.deque(maxlen=125)
        self.line_lost=0
        self.offset=0;self.speed=1.
        self.setups={k:xy_at(s) for k,s in STOPS.items()}
    def key(self):
        self.press=max(self.press,134 if self.stats['stage']==8 else 9)
    def sensor(self,lateral):
        x,y=position(self.x,self.y,self.a,OFFSET,lateral)
        dist=track_distance(x,y)
        if 'white' in self.signals:return 420
        if 'dark' in self.signals:return 3540
        for name,(cx,cy,d) in self.setups.items():
            s=1 if name!='B' else -1
            along=(x-cx)*s-MARK;across=(y-cy)*s
            if 'no_mark' not in self.signals and abs(across)<32 and abs(along)<=BAR/2:return 3610
            if 'no_code' not in self.signals:
                for offset,side in TABS[name]:
                    if 'wrong' in self.signals:side=-side
                    if abs(along-offset)<=TAB_WIDTH/2 and 0<=across*side<=TAB_REACH:return 3610
        return int(380+3180*max(0,min(1,(TRACK/2+3-dist)/6)))
    def aligned(self,name):
        x,y,yaw=self.setups[name]
        return abs(x-self.x)<18 and abs(y-self.y)<6 and math.cos(yaw-self.a)>.9985
    def physics(self,st):
        # Process last command. Inertia makes the rig roll a few mm after STBY.
        cmd=st.get('servo',0)
        stop='stop' in self.signals
        if cmd and not stop and 'jam' not in self.signals and st['stage']!=8:
            target=(cmd-1200)/600
            self.z+=min(.02,max(-.02,target-self.z))
        if self.payload=='A' and self.aligned('A') and self.z>.63 and 'empty' not in self.signals:self.payload='lift'
        if self.payload=='lift' and self.aligned('B') and self.z<.43 and 'stuck' not in self.signals:self.payload='B'
        if self.payload=='lift' and 'lost' in self.signals and st.get('stage')==3:self.payload='lost'
        u=0 if stop or 'stall' in self.signals else .206*self.speed
        self.vl+=(u*st.get('left',0)-self.vl)*.25
        self.vr+=(u*st.get('right',0)*(1+self.offset)-self.vr)*.25
        v=(self.vl+self.vr)/2
        omega=(self.vl-self.vr)/122
        self.x+=.01*v*math.cos(self.a+.005*omega);self.y+=.01*v*math.sin(self.a+.005*omega)
        self.a=(self.a+.01*omega)%(2*math.pi)
        self.adc=[self.sensor(i) for i in (-16,-8,0,8,16)]
    def step(self):
        st=self.stats
        self.physics(st)
        stop='stop' in self.signals
        flags=int(self.press>0)|(2 if self.z<=.017 else 0)|(4 if self.z>=.983 else 0)| (8 if self.payload=='lift' else 0)
        if 'limit' in self.signals:flags|=6
        if 'no_top' in self.signals:flags&=~4
        if 'no_low' in self.signals:flags&=~2
        if 'late' in self.signals:flags|=128
        if 'adc' in self.signals:flags|=64
        if stop:flags|=16
        if 'range' not in self.signals:flags|=32
        pulse=0 if 'range' in self.signals else 1065 if 'block' in self.signals else 2000
        mm=self.arm.call('range_mm',pulse)
        self.stats=new=self.arm.step(flags,mm,self.adc)
        self.press=max(0,self.press-1)
        for key in ('stage','blocked','pause'):
            if new[key]!=st.get(key,-1) and (key=='stage' or st):
                msg=STAGES[new['stage']] if key=='stage' else {('blocked',1):'前方有障碍',('blocked',0):'前方净空',('pause',1):'按键暂停',('pause',0):'恢复行驶'}[key,new[key]]
                if new['fault']:msg+=' · '+FAULTS[new['fault']]
                self.events.append([new['ms'],msg,round(self.x,1),round(self.y,1)])
        if new['ms']%100==0:self.history.append((new['left'],new['right'],new['error'],round(self.z*1000)))
        return self.stats
    def report(self):
        return {'s':self.stats,'pos':[round(self.x,2),round(self.y,2),self.a,round(self.z,4)],'adc':self.adc,'payload':self.payload,'sha':self.arm.sha,'screen':self.arm.oled().hex(),'events':self.events[-12:],'signals':sorted(self.signals),'history':list(self.history)}
    def until(self,condition,limit=7500):
        for _ in range(limit):
            if condition(self.step()):return True
        return False

def assess(project):
    w=World(project);result=[]
    def test(name,ok):
        if not ok:raise AssertionError(name+' '+str(w.events[-4:]))
        result.append(name)
    test('上电输出关闭',w.stats['ready'] and not any(w.stats[k] for k in ('left','right','servo')))
    w.key()
    w.until(lambda st:st['stage']>=6)
    test('取货、送达与返航',w.stats['stage']==6 and w.stats['markers']==3 and w.payload=='B' and w.aligned('H'))
    normal=w.report()
    w.reset();w.key()
    for _ in range(90):w.step()
    w.signals.add('block')
    st=w.step();test('遇障停车',st['blocked'] and not st['left'] and not st['right'])
    w.signals.clear()
    for _ in range(34):w.step()
    test('等待连续净空',w.stats['blocked'] and w.step()['left']>0)
    w.key()
    for _ in range(20):w.step()
    test('按键暂停',w.stats['pause'] and w.stats['left']==0)
    w.key()
    for _ in range(20):w.step()
    test('按键恢复',not w.stats['pause'] and w.stats['left']>0)
    w.reset();w.key();w.signals.add('dark')
    w.until(lambda st:st['fault']!=0,200)
    test(FAULTS[10],w.stats['fault']==10)
    for sig,code in [('stop',1),('range',2),('limit',3),('white',5),('dark',14),('adc',12),
                     ('no_top',6),('empty',7),('lost',8),('stuck',9),('jam',15),('stall',11),('wrong',16),('no_code',16),('no_mark',17)]:
        w.reset();w.key()
        for _ in range(130):w.step()
        w.signals.add(sig)
        w.until(lambda st:st['fault']!=0)
        test(FAULTS[code],w.stats['fault']==code and not any(w.stats[k] for k in ('left','right','servo')))
        w.signals.clear();w.key()
        for _ in range(10):w.step()
        test('故障锁定 · '+sig,w.stats['fault']==code)
    for sig,code in [('no_low',4),('late',13)]:
        w.reset();w.key()
        for _ in range(80):w.step()
        w.signals.add(sig)
        w.until(lambda st:st['fault']!=0,200)
        test(FAULTS[code],w.stats['fault']==code and w.stats['left']==w.stats['right']==w.stats['servo']==0)
    w.reset();w.key();w.until(lambda st:st['stage']==2 and st['servo']>1400)
    w.signals.add('stop');w.step()
    test('升降中急停',w.stats['fault']==1 and w.stats['servo']==0)
    w.reset();w.key();w.until(lambda st:st['stage']==3)
    w.signals.add('no_top');w.until(lambda st:st['fault']!=0,32)
    test('运输中上限失效',w.stats['fault']==4)
    w.reset();w.signals.add('range');w.until(lambda st:st['fault']!=0,100)
    test('冷启动缺少测距脉冲',w.stats['fault']==2)
    for us,mm in ((0,0),(920,0),(1000,1),(1065,130),(1110,220),(1140,280),(1650,1300),(2000,2000),(2200,0)):
        test('测距脉宽 %s µs'%us,w.arm.call('range_mm',us)==mm)
    trials=[]
    for speed,drift in ((1.,-.15),(1.,.15),(.8,.05),(1.15,-.05)):
        w.reset();w.speed=speed;w.offset=drift;w.key();w.until(lambda st:st['stage']>=6)
        test(f'轮速系数 {speed:g} / 右轮偏差 {drift:+.0%}',w.stats['stage']==6 and w.payload=='B' and w.aligned('H'))
        trials.append({'scale':speed,'right_bias':drift,'events':w.events})
    w.reset(True)
    test('复位长按进入校中，输出保持关闭',w.stats['stage']==8 and not w.stats['servo'] and not w.stats['left'])
    for expected in (1500,1200,1800):
        w.key()
        series=[w.step() for _ in range(143)]
        test('校中 %d µs 限时并禁用轮驱动'%expected,
             sum(t['servo']==expected for t in series)==120 and all(not t['left'] and not t['right'] for t in series) and series[-1]['servo']==0)
    w.key()
    for _ in range(16):w.step()
    w.press=0
    test('校中松键即停',w.step()['servo']==0)
    for _ in range(12):w.step()
    w.key()
    for _ in range(12):w.step()
    w.signals.add('stop')
    test('校中急停保护',w.step()['fault']==1 and w.stats['servo']==0)
    from .electrical import run_system
    reg=run_system(project)
    return {'sha256':w.arm.sha,'cases':result+reg,'nominal':normal['events'],'variants':trials,'register_cases':len(reg),'status':'软件在环通过'}
def worker(folder):
    w=World(folder)
    print(json.dumps(w.report(),ensure_ascii=False),flush=True)
    for line in sys.stdin:
        req=json.loads(line)
        if req.get('reset'):w.reset(bool(req.get('service')))
        if req.get('key'):w.key()
        if 'signals' in req:w.signals=set(req['signals'])
        for _ in range(min(100,max(0,int(req.get('steps',0))))):
            if req.get('after_start') and (w.stats['stage']>1 or (w.stats['stage']==1 and w.stats['age']>=1300)):
                w.signals.add(req['after_start'])
            if w.step()['stage'] in (6,7):break
        print(json.dumps(w.report(),ensure_ascii=False),flush=True)
if __name__=='__main__':
    folder=Path(sys.argv[1]).resolve()
    if '--live' in sys.argv:worker(folder)
    else:print(json.dumps(assess(folder),ensure_ascii=False))
