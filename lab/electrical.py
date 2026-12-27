"""Register-level functional harness for the 002 runtime, including vector entry.
The virtual timers advance at explicit test events, not per instruction.
No physical peripheral is opened. Run only in the isolated ARM worker.
"""
import struct
from .hardware import BASE,BOX,decode
from .telemetry import parse_lines

PB=0x40010c00;PA=0x40010800;ADC=0x40012400;T1=0x40012c00
T2=0x40000000;T3=0x40000400;T4=0x40000800;UART=0x40013800
class Harness:
    def __init__(self,arm,display):
        self.arm=arm;self.uc=u=arm.uc
        u.mem_map(0x40000000,0x30000);u.mem_map(0xe000e000,0x1000)
        self.display=display
        self.ms=self.n=self.next_pulse=0
        self.advance=True;self.out=0;self.snap=[];self.uart=bytearray()
        self.trans=[];self.msg=None;self.bit=self.bits=0;self.ack=False
        self.motor=[];self.due=False;self.feeds=0;self.fail=False
        self.levels=[2714,2865,3234,3543,3812]
        self.road=[455,537,3479,568,482]
        self.dead_tx=False
        self.duration=1800
        from unicorn import UC_HOOK_MEM_READ,UC_HOOK_MEM_WRITE
        u.hook_add(UC_HOOK_MEM_READ,self.read,begin=0x40000000,end=0x4002ffff)
        u.hook_add(UC_HOOK_MEM_WRITE,self.write,begin=0x40000000,end=0x4002ffff)
        u.hook_add(UC_HOOK_MEM_WRITE,self.publish,begin=BOX,end=BOX+31)
    def get(self,address):
        return struct.unpack('<I',self.uc.mem_read(address,4))[0]
    def put(self,address,value):
        self.uc.mem_write(address,struct.pack('<I',value&0xffffffff))
    def publish(self,uc,access,a,size,v,ctx):
        if a==BOX and v==0x314c4245:
            self.snap.append(decode(struct.pack('<I',v)+bytes(self.uc.mem_read(BOX+4,28))))
    def read(self,u,access,a,size,v,ctx):
        if a==T2+0x24:
            if self.advance:
                self.n+=1;self.ms=self.n//14
                if self.ms>=self.next_pulse and self.get(0xe000e100)&(1<<30):
                    self.next_pulse=self.ms+10;self.due=True;u.emu_stop()
                if self.ms>=self.duration:u.emu_stop()
            self.put(a,self.ms&65535)
        elif a==PB+8:
            raw=self.switches()|(self.out&0xc0)
            if self.ack and self.display:raw&=~(1<<7)
            self.put(a,raw)
        elif a==ADC+8:self.put(a,self.get(a)&~(4|8|1<<22))
        elif a==ADC:self.put(a,2)
        elif a==ADC+0x4c:
            ch=self.get(ADC+0x34)&31
            self.put(a,self.adc_value(ch))
        elif a==UART:self.put(a,0 if self.dead_tx else 128)
    def adc_value(self,ch):
        return (self.levels if self.ms<485 else self.road)[ch]
    def switches(self):
        raw=(1<<9)|(1<<11)|(1<<15)
        if 300<=self.ms<396:raw&=~(1<<11)
        if 1475<=self.ms<1610:raw|=1<<5
        return raw
    def inputs(self):
        return 1065 if 575<=self.ms<775 else 2000
    def write(self,u,access,a,size,v,ctx):
        if a==UART+4:self.uart.append(v&255)
        elif a==PB+0x10:
            prev=self.out;self.out=((prev|v)&~(v>>16))&65535
            old_clk=prev&64;old_dat=prev&128;clk=self.out&64;dat=self.out&128
            if old_clk and clk and old_dat and not dat:
                self.msg=[];self.bits=self.bit=0;self.ack=False
            elif old_clk and clk and not old_dat and dat:
                if self.msg:self.trans.append(self.msg)
                self.msg=None;self.ack=False
            elif self.msg is not None and not old_clk and clk:
                if self.bits==8:
                    self.msg.append(self.bit);self.bits=self.bit=0;self.ack=True
                else:
                    self.bit=2*self.bit+bool(dat);self.bits+=1
            elif old_clk and not clk:self.ack=False
            if v&(1<<10) or v&(1<<26):
                self.motor.append((self.ms,(self.out>>10)&1,self.get(T3+0x34),self.get(T3+0x38),self.get(T1+0x34)))
        elif a==0x40003000 and v==0xaaaa:self.feeds+=1
    def capture(self,us):
        # Preserve the interrupted Cortex-M state and use a separate stack
        # below the thread's current SP, like an exception frame.
        from unicorn.arm_const import UC_ARM_REG_SP,UC_ARM_REG_LR,UC_ARM_REG_PC
        uc=self.uc;context=uc.context_save();self.advance=False
        start=(self.ms*1000-2160)&65535
        self.put(T4+0x3c,start);self.put(T4+0x40,(start+us)&65535)
        self.put(T4+0x10,24)
        uc.reg_write(UC_ARM_REG_SP,uc.reg_read(UC_ARM_REG_SP)-32)
        uc.reg_write(UC_ARM_REG_LR,0x20004801)
        uc.emu_start(self.get(self.arm.syms['vectors']+46*4),0x20004800,count=500)
        if uc.reg_read(UC_ARM_REG_PC)!=0x20004800:raise RuntimeError('TIM4 未正确返回')
        self.put(T4+0x10,0)
        uc.context_restore(context);self.advance=True
    def run(self,boot=None):
        from unicorn.arm_const import UC_ARM_REG_SP,UC_ARM_REG_PC
        u=self.uc
        if boot is not None:
            u.mem_write(BASE,boot)
        origin=BASE if boot is not None else self.arm.syms['vectors']
        u.reg_write(UC_ARM_REG_SP,self.get(origin))
        start=self.get(origin+4)
        while self.ms<self.duration:
            self.due=False;u.emu_start(start|1,0x20004800,count=1000000)
            start=u.reg_read(UC_ARM_REG_PC)
            if self.ms>=self.duration:break
            if not self.due:raise RuntimeError('复位后未进入有效控制周期 '+hex(start))
            self.capture(self.inputs())
        return self.checks()
    def checks(self):
        r=[]
        def check(name,ok):
            if not ok:raise ValueError(name+'，时刻 '+str(self.ms)+' ms')
            r.append(name)
        check('复位后 VTOR 与中断向量',self.get(0xe000ed08)==self.arm.syms['vectors'] and self.get(0xe000e100)==1<<30)
        check('GPIO 分配与模拟通道',self.get(PA)&0xfffff==0 and self.get(PA)>>24==0xaa and self.get(PB+4)==0x88228288)
        check('定时器预分频与周期',[(self.get(a+40),self.get(a+44))for a in (T1,T2,T3,T4)]==[(7,19999),(7999,65535),(0,499),(7,65535)])
        check('TIM4 双边沿配置',self.get(T4+28)==0x201 and self.get(T4+32)==0x3100)
        check('看门狗喂狗路径',self.feeds>=171)
        check('冷启动 STBY 与舵机静止',all(not (en or pulse) for t,en,l,h,pulse in self.motor if t<300))
        check('启停键消抖后双 PWM 输出',any(en and l>0 and h>0 and pulse==1200 for t,en,l,h,pulse in self.motor if 330<t<570))
        check('硬件捕获近距离与连续净空',all(not en for t,en,*_ in self.motor if 600<=t<=1110) and any(en for t,en,*_ in self.motor if 1160<t<1460))
        check('PB5 断开与恢复后仍锁定',not any(en or pulse for t,en,l,h,pulse in self.motor if t>1480))
        check('SWD 32 字节心跳连续',len(self.snap)>=8 and all(b['tick']==a['tick']+1 for a,b in zip(self.snap,self.snap[1:])))
        check('按下急停后读回 E01',self.snap[-1]['agv']['fault']==1)
        check('SWD 五路 ADC 原始值',all(self.snap[0]['agv'][f'adc{i}']==v for i,v in enumerate(self.levels)))
        serial=parse_lines(self.uart.decode())['frames']
        check('BL2 串口与 SWD 字段一致',len(serial)>=8 and all(all(z[k]==v for k,v in a['agv'].items()) for a,z in zip(self.snap,serial)))
        check('测距短脉冲还原 130 mm',any(z['distance']==130 and z['blocked'] for z in serial))
        if self.display:
            payload=[bytes(t[2:]) for t in self.trans if t[:2]==[120,64]]
            stream=b''.join(payload)
            check('SSD1306 地址及初始化',any(t[:3]==[120,0,174] and t[-1]==175 for t in self.trans))
            check('SSD1306 完整帧与应答',len(stream)>=1024 and sum(stream[:1024])>0 and all(z['oled'] for z in serial))
        else:
            check('OLED 拔除不阻塞控制',all(not z['oled'] for z in serial) and any(z['left'] for z in serial))
        return r
def run_system(project):
    from .agv import Arm
    return Harness(Arm(project),True).run()+Harness(Arm(project),False).run()[-1:]
if __name__=='__main__':
    import sys
    print(run_system(sys.argv[1]))
