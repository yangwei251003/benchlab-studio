"""Execute the compiled ARM binary with simulated timer and PB5 inputs.
Functional branch test only. No physical device or cycle-accurate timing.
"""
import struct
from unicorn import Uc, UC_ARCH_ARM, UC_MODE_THUMB, UC_MODE_MCLASS, UC_HOOK_MEM_READ, UC_HOOK_MEM_WRITE
from unicorn.arm_const import UC_ARM_REG_SP
from .hardware import decode,BASE,BOX,crc8

def simulate(image,case,*,serial=None):
    sp,entry=struct.unpack_from('<II',image)
    cpu=Uc(UC_ARCH_ARM,UC_MODE_THUMB|UC_MODE_MCLASS)
    for addr,length in [(BASE,65536),(BOX,0x5000),(0x40000000,0x30000),(0xE000E000,0x1000)]:
        cpu.mem_map(addr,length)
    cpu.mem_write(BASE,image)
    cpu.reg_write(UC_ARM_REG_SP,sp)
    rom=bytes.fromhex('28112233445566') if serial is None else serial
    if not isinstance(rom,bytes) or len(rom)!=7:raise ValueError('需要七字节模拟标签。')
    rom+=bytes([crc8(rom)^(case=='crc')])
    values=[int(case!='short'),int(case=='open'),1]+[(b>>k)&1 for b in rom for k in range(8)]
    reads=iter(values)
    tick=0
    pulse=[]
    last=None
    def read(uc,access,addr,size,value,context):
        nonlocal tick
        if addr==0x40000024:
            tick+=1
            uc.mem_write(addr,struct.pack('<I',tick & 65535))
        elif addr==0x40010C08:
            uc.mem_write(addr,struct.pack('<I',next(reads,0)<<5))
    def write(uc,access,addr,size,value,context):
        nonlocal last
        if addr==BOX and value==0x314C4245: uc.emu_stop()
        if addr==0x40010C10:
            if value==(32<<16): last=tick
            elif value==32 and last is not None: pulse.append(tick-last);last=None
    cpu.hook_add(UC_HOOK_MEM_READ,read,begin=0x40000000,end=0x4002FFFF)
    cpu.hook_add(UC_HOOK_MEM_WRITE,write,begin=BOX,end=0x4002FFFF)
    cpu.emu_start(entry,BASE+len(image),timeout=2000000,count=400000)
    result=decode(bytes(cpu.mem_read(BOX,24)))
    if case in ('valid','crc'):
        if len(pulse)!=73 or sum((v<15)<<i for i,v in enumerate(pulse[1:9]))!=0x33: raise ValueError('Read ROM 指令或时隙数不符')
        if case=='valid' and result['rom']!=rom.hex().upper(): raise ValueError('ROM 不一致')
    return result
def simulated_cases(img):
    messages=[]
    for case,name,state in [('valid','有效标签',5),('crc','CRC 错误',2),('open','未接标签',1),('short','总线低电平',3)]:
        res=simulate(img,case)
        if res['state']!=state: raise RuntimeError(name+' 分支不符 '+str(res))
        messages.append(name)
    return 'ARM 功能仿真通过  ·  '+' / '.join(messages)+'。未测实物及时序'

def simulation(project):
    import sys
    from pathlib import Path
    from .hardware import build,run,ROOT
    build(project)
    return run([Path(sys.executable).with_name('python.exe'),'-X','utf8','-m','lab.sim',
                (project/'build/app.bin').resolve()],ROOT,timeout=30)

if __name__=='__main__':
    import sys
    from pathlib import Path
    print(simulated_cases(Path(sys.argv[1]).read_bytes()))
