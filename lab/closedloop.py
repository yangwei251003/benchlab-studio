"""Full register-driven loop. Only observe simulated bus writes and outputs.
The CPU starts at the reset vector, executes main, and receives TIM4 interrupts.
Time is explicitly incremented by the virtual timer. This is not cycle accurate.
"""
from __future__ import annotations
import math
from .agv import World,STAGES
from .electrical import Harness,T1,T3,PB
from .telemetry import parse_lines

class Floor(World):
    def __init__(self):
        self.init_rig()
    def step(self):
        raise AssertionError('This fixture may not call the controller directly')

class Run(Harness):
    def __init__(self,arm):
        super().__init__(arm,True)
        self.duration=54000
        self.floor=Floor()
        self.motion=[];self.phases=[]
        self.positions=[];self.frames=[];self.video=bytearray()
        self.arrived_at=None
        self.right_turns=0;self.forward=0;self.powered=0
        self.ordered=[];self.cmd=(0,0,0)
        self.paused=False
    def switches(self):
        r=self.floor
        return ((int(r.payload!='lift')<<9)|(int(not 300<=self.ms<394)<<11)|
                (int(r.z>.017)<<14)|(int(r.z<.983)<<15))
    def adc_value(self,ch):
        return self.floor.adc[ch]
    def inputs(self):
        # Commands come from GPIOB.ODR and the compare registers. Nothing is
        # read from the internal C state, and no path or steering is forced.
        enabled=bool(self.out&(1<<10))
        if enabled and (self.out&0x3003)!=0x1001:
            raise ValueError('驱动方向或极性与接线图不符')
        left=2*self.get(T3+0x34) if enabled else 0
        right=2*self.get(T3+0x38) if enabled else 0
        servo=self.get(T1+0x34)
        if max(left,right)>850 or (servo and not 1200<=servo<=1800):
            raise ValueError('主循环输出超过设定限幅')
        if self.ms<330 and (left or right or servo):raise ValueError('发车前有非零输出')
        if enabled:
            self.powered+=1
            self.forward+=int(left==right>0)
            self.right_turns+=int(left>right+120)
        self.cmd=(left,right,servo)
        r=self.floor
        old=r.payload
        r.physics({'left':left,'right':right,'servo':servo,'stage':None})
        if old!=r.payload:
            if enabled:raise ValueError('交接时驱动未断开')
            self.motion.append([self.ms,r.payload,round(r.x,2),round(r.y,2),round(r.z*12,2)])
        # A static 130 mm obstruction on the outbound straight, then clear.
        return 1065 if 1480<=self.ms<1890 else 2000
    def write(self,*args):
        n=len(self.trans)
        super().write(*args)
        if len(self.trans)>n and self.trans[-1][:2]==[120,64]:
            self.video.extend(self.trans[-1][2:])
            if len(self.video)==1024:
                self.frames.append([self.ms,self.video.hex()])
                self.video.clear()
    def publish(self,*args):
        n=len(self.snap)
        super().publish(*args)
        if len(self.snap)==n:return
        r=self.floor
        self.positions.append([self.ms,round(r.x,2),round(r.y,2),round(r.a,5),round(r.z,4),r.payload])
        d=self.snap[-1]['agv'];stage=d['stage']
        if d['fault']:raise ValueError('完整试车触发 E%02d，%d ms'%(d['fault'],self.ms))
        if self.ordered[-1:]!=[stage]:
            self.ordered.append(stage)
            self.phases.append((self.ms,STAGES[stage],round(self.floor.x,2),round(self.floor.y,2)))
        if stage==6 and self.arrived_at is None:
            self.arrived_at=self.ms;self.duration=min(self.ms+1600,self.duration)
    def checks(self):
        passed=[]
        def check(name,ok):
            if not ok:raise ValueError(name+' 未通过 '+str(self.phases))
            passed.append(name)
        serial=parse_lines(self.uart.decode())['frames'];last=serial[-1]
        check('主循环从重定位向量表启动',self.get(0xe000ed08)==self.arm.syms['vectors'])
        check('双路 PWM 实际执行直行与差速转弯',self.powered>2000 and self.forward>70 and self.right_turns>200)
        check('运行中遇障断输出并恢复',all(not en for t,en,*_ in self.motor if 1520<=t<=2190)
              and any(en for t,en,*_ in self.motor if 2400<t<3000)
              and any(f['distance']==130 and f['blocked'] for f in serial))
        check('SWD 按顺序读到取货、卸货和回程',self.ordered==list(range(7)))
        check('两处限位与交接由舵机脉冲驱动',[ev[1] for ev in self.motion]==['lift','B'] and self.floor.payload=='B')
        check('五路 ADC 识别三组站码并回到 H',last['markers']==3 and self.floor.aligned('H'))
        check('停止后双轮与升降脉冲归零',last['stage']==6 and self.cmd==(0,0,0) and not self.out&(1<<10))
        check('喂狗及每个心跳连续',self.feeds>=3500 and len(self.snap)>160 and all(a['tick']==i+1 for i,a in enumerate(self.snap)))
        check('全程串口与心跳字段一致',abs(len(serial)-len(self.snap))<=1 and
              all(all(f[k]==v for k,v in a['agv'].items()) for a,f in zip(self.snap,serial)))
        # Decode all SSD1306 data writes instead of building a screenshot from the model.
        pixels=b''.join(bytes(t[2:]) for t in self.trans if t[:2]==[120,64])
        pages=[pixels[i:i+1024] for i in range(0,len(pixels)-1023,1024)]
        check('OLED 经 SDA 和 SCL 收到多种完整状态页',len(pages)>=44 and len(set(pages))>=7 and len(pages)==len(self.frames))
        check('全过程到站偏差在试验模型允许范围内',all(abs(y-goal)<6 and abs(x-x0)<18 for (_,_,x,y),(x0,goal) in zip([self.phases[2],self.phases[4],self.phases[6]],[(1095,200),(790,730),(505,200)])))
        return {'cases':passed,'phases':self.phases,'motion':self.motion,'clock_ms':self.arrived_at,
            'heartbeats':len(self.snap),'display_frames':len(pages),'uart_frames':len(serial),
            'virtual_uart':serial,'trace':self.positions,'display':self.frames,
            'model':'RAM 闪存复位启动，寄存器闭环，含 130 mm 障碍。阶段时刻按每 200 ms 心跳取样。'}

def run(project,boot=None):
    from .agv import Arm
    return Run(Arm(project)).run(boot)
if __name__=='__main__':
    import json,sys
    result=run(sys.argv[1]);print(json.dumps({k:v for k,v in result.items() if k not in ('trace','virtual_uart','display')},ensure_ascii=False))
