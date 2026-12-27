"""Run the normal deployment algorithm against an explicit RAM-only flash target.
Never enumerates a device. Every path to Probe.cli is blocked in this subclass.
"""
from __future__ import annotations
import tempfile,struct,shutil,json,sys
from pathlib import Path
from .hardware import Probe,BASE,BOX,digest,vectors
from .workspace import read_json
from .agv import Arm
from .electrical import Harness
class VirtualF103(Probe):
    def __init__(self,project):
        self.project=project
        # Preserve occupied pages at both ends of an existing 128 KiB image.
        old=b'\xff'*(128*1024)
        self.original=b'\xaa\x54'*4096+old[8192:-4096]+b'\x42'*4096
        self.data=self.original
        self.selected=dict(sn='OFFLINE',uid='SOFTWARE-ONLY',size=128,device='0x410',volts=3.3,snapshot=digest(self.data))
        self.writes=[];self.reports=[]
    def identity(self):return dict(self.selected)
    def cli(self,*_):raise AssertionError('软件演练严禁打开实物')
    def read(self,sn,address,n):
        if sn!='OFFLINE' or address!=BASE or n!=131072:raise ValueError('非预期读取')
        return self.data,'RAM'
    def conn(self,sn,*a):
        if sn!='OFFLINE' or a[0]!='-w' or '-v' not in a:raise ValueError('虚拟下载参数不符')
        buf=a[1].read_bytes();off=int(a[2],16)-BASE
        if off%1024 or len(buf)%1024 or off<0 or off+len(buf)>65536:raise ValueError('越过虚拟目标范围')
        if off and self.data[off:off+len(buf)]!=b'\xff'*len(buf):raise ValueError('数据页原先不是空白')
        if not off and (len(buf)!=1024 or buf[8:]!=self.original[8:1024] or '-rst' not in a):raise ValueError('复位页变化范围异常')
        self.data=self.data[:off]+buf+self.data[off+len(buf):]
        self.writes.append((off,len(buf)))
        if self.data[off:off+len(buf)]!=buf:raise ValueError('虚拟目标读回不符')
        return 'RAM model: download verified successfully'
    def monitor(self,expected=None):
        folder=next((self.project/'backups').iterdir())
        if (folder/'before.bin').read_bytes()!=self.original or (folder/'readback.bin').read_bytes()!=self.data:
            raise ValueError('备份或读回不匹配')
        if len(self.writes)!=2 or not self.writes[0][0] or self.writes[1][0]:raise ValueError('写入次序不符')
        off,size=self.writes[0]
        if self.data[8:off]!=self.original[8:off] or self.data[off+size:]!=self.original[off+size:]:
            raise ValueError('虚拟旧程序或数据被覆盖')
        vectors(self.data[:65536])
        # Use the actual before/after image, not an unrelocated build.
        boot=self.data[:65536]
        h=folder/'test'
        shutil.copytree(folder/'linked',h/'build')
        harness=Harness(Arm(h),True)
        self.reports=harness.run(boot)
        from .telemetry import parse_lines
        serial=parse_lines(harness.uart.decode('ascii'))['frames']
        # Reboot the same relocated flash from cold, then run the full route.
        from .closedloop import run as run_mission
        drive=run_mission(h,boot)
        return {'entry':hex(struct.unpack_from('<I',boot,4)[0]),'app':hex(BASE+off),
         'original':digest(self.original),'readback':digest(self.data),'writes':self.writes,
         'runtime_cases':len(self.reports),'heartbeats':len(harness.snap),'older_data_ok':True,
         'virtual_uart':serial,'drive':drive}
def exercise(project):
    folder=Path(project)
    with tempfile.TemporaryDirectory(prefix='BenchLabRAM_') as td:
        p=Path(td)
        (p/'firmware').mkdir()
        for src in (folder/'firmware').glob('*'):
            if src.is_file() and src.suffix in ('.h','.c') and not src.is_symlink():
                shutil.copyfile(src,p/'firmware'/src.name)
        model=VirtualF103(p);progress=[]
        result=model.deploy(p,model.selected,progress.append)
        if read_json(p/'build/result.json')['sha256']!=read_json(folder/'build/result.json')['sha256']:
            raise ValueError('软件演练与当前固件不一致')
        return {'method':'RAM 中的模拟闪存，未打开任何下载器','result':result}
if __name__=='__main__':print(json.dumps(exercise(Path(sys.argv[1])),ensure_ascii=False))
