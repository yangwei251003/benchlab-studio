"""All hardware in these tests is fake. No USB writes or model calls."""
import json,struct,shutil
import numpy as np
import pytest
from lab.hardware import Probe,ROOT,BASE,build,digest,parse_target,decode,crc8,rom_id,vectors
from lab.board import layout,design
from lab.sim import simulate,simulation
from lab.sensors import flash_count,brightness,tone
from lab.workspace import Workspace,read_json,manual,SPEC
import lab.workspace as ws

@pytest.fixture
def project(tmp_path):
    p=tmp_path/'001'
    shutil.copytree(ROOT/'projects/001',p,ignore=shutil.ignore_patterns('build','backups','revisions','chat*','photos','design','activity.log','views','exports'))
    return p

def test_arm(project):
    assert '仿真通过' in simulation(project)
    image=(project/'build/app.bin').read_bytes()
    assert 300<len(image)<1024 and (project/'build/app.hex').exists()
    with pytest.raises(ValueError):vectors(b'\x00'*512)

def test_rom(tmp_path,monkeypatch):
    raw=bytes.fromhex('28112233445566')
    tag=raw+bytes([crc8(raw)])
    assert crc8(b'123456789')==0xA1 and crc8(tag)==0
    out=decode(struct.pack('<III8sI',0x314C4245,42,5,tag,42))
    assert out['rom']==tag.hex().upper()
    with pytest.raises(ValueError):rom_id(tag[:-1]+bytes([tag[-1]^1]))
    with pytest.raises(ValueError):decode(struct.pack('<III8sI',0x314C4245,42,5,tag,41))
    monkeypatch.setattr(ws,'ROOT',tmp_path)
    ws.add_part('模块',{'pins':'test'})
    assert not ws.identify(out['rom'])
    ws.bind(out['rom'],'模块')
    assert ws.identify(out['rom'])=='模块'

def test_flash_parser():
    text='Voltage : 3.28V\nDevice ID : 0x410\nNVM size : 128 KBytes'
    assert parse_target(text,bytes(range(12)))['size']==128
    for bad in ('3.28','410','128'):
        with pytest.raises(RuntimeError):parse_target(text.replace(bad,'0'),bytes(range(12)))

class MemoryProbe(Probe):
    def __init__(self,mode='good'):
        self.mode=mode
        self.data=b'\x44'*4096+b'\xff'*(128*1024-4096)
        if mode=='full':self.data=b'\x33'*(128*1024)
        self.target=dict(sn='dummy',uid='TEST',device='0x410',size=128,volts=3.25,snapshot=digest(self.data))
        self.writes=[]
        self.reads=0
    def cli(self,*a):raise AssertionError("Hardware blocked in test")
    def identity(self):
        if self.mode=='swap':return dict(self.target,uid='CHANGED')
        return self.target
    def read(self,sn,address,n):
        assert address==BASE
        self.reads+=1
        if self.mode=='unstable' and self.reads==2:return b'\x01'*n,''
        return self.data,''
    def conn(self,sn,*args):
        assert args[0]=='-w' and '-v' in args and '-e' not in args
        data=args[1].read_bytes()
        loc=int(args[2],16)-BASE
        self.writes.append(loc)
        assert len(data)%1024==0
        if self.mode=='corrupt' and loc==0:data=b'!'*len(data)
        self.data=self.data[:loc]+data+self.data[loc+len(data):]
        return 'Download verified successfully' if self.mode!='failed' else 'No ACK'
    def monitor(self,expected):
        # Run the relocated image using the new reset address in the original page.
        from lab.hardware import run
        import sys,tempfile
        with tempfile.TemporaryDirectory() as tmp:
            path=ws.Path(tmp)/'rom.bin'
            path.write_bytes(self.data[:65536])
            output=run([sys.executable,'-X','utf8','-m','lab.sim',path],ROOT)
            return {'state':5 if '仿真通过' in output else -1}

def test_transaction(project):
    p=MemoryProbe();original=p.data
    out=p.deploy(project,p.target,lambda x:None)
    assert out['state']==5
    assert p.writes==[64512,0]
    assert p.data[8:64512]==original[8:64512] and p.data[65536:]==original[65536:]
    assert next(project.glob('backups/*/before.bin')).read_bytes()==original
    assert next(project.glob('backups/*/readback.bin')).read_bytes()==p.data

@pytest.mark.parametrize('mode,writes',[('swap',0),('unstable',0),('failed',1),('corrupt',2),('full',0),('stale',0)])
def test_abort(project,mode,writes):
    p=MemoryProbe(mode)
    if mode=='stale':p.target['snapshot']='old'
    with pytest.raises(RuntimeError):p.deploy(project,p.target,lambda x:None)
    assert len(p.writes)==writes

def test_user_files(project):
    w=Workspace(project)
    for name in ('../bad.c','firmware/../../bad.c','lab/app.py','C:/x.md','CON.md','firmware/start.S','project.json'):
        with pytest.raises(ValueError):w.tool(dict(action='write',name=name,content='abc'))
    for a in ['deploy','search','arbitrary']:
        with pytest.raises(ValueError):w.tool(dict(action=a,name='DS18B20'))
    old=(project/'firmware/main.c').read_bytes()
    w.tool(dict(action='write',name='firmware/main.c',content='int main(void){return 0;}'))
    assert next(project.glob('revisions/*/firmware/main.c')).read_bytes()==old
    import pymupdf
    from unittest.mock import patch
    with patch.object(ws,'ROOT',project.parent):
        with pytest.raises(ValueError,match='关联 PDF'):manual('DS18B20+',1)
        path=project.parent/'manuals'/ws.get_parts()['DS18B20+']['pdf']
        path.parent.mkdir()
        with pymupdf.open() as doc:
            doc.new_page().insert_text((30,50),'DS18B20 synthetic fixture')
            doc.save(path)
        assert 'DS18B20 synthetic fixture' in manual('DS18B20+',1)
        with pytest.raises(ValueError,match='页码'):manual('DS18B20+',2)
    assert 'main.c' in w.tool(dict(action='list'))

def test_board(project):
    d=read_json(project/'board.json')
    pads,tracks,nets=layout(d)
    assert nets=={'GND':['J1.1','C1.1','U1.1'],'DQ':['J1.2','R1.1','U1.2'],'3V3':['J1.3','R1.2','C1.2','U1.3']}
    assert '通过' in design(project)
    source=(project/'design/board.epcb2').read_text(encoding='utf8')
    rows=[tuple(json.loads(p) for p in l[:-1].split('||')) for l in source.splitlines()]
    assert {(v['num'],v['netName']) for k,v in rows if k['type']=='PAD'}=={(pin,n) for n,pins in nets.items() for pin in pins}
    d['tracks'].append(['GND',[3.81,5.08],[3.81,10.16]])
    with pytest.raises(ValueError):layout(d)
    d['tracks']=d['tracks'][:-2]
    with pytest.raises(ValueError):layout(d)

def test_synthetic_signals():
    assert brightness(np.full((64,64,3),200,dtype=np.uint8),.5,.5)==200
    assert '3 次' in flash_count(([20]*10+[235]*10)*2)
    assert '0 次' in flash_count([50,54]*20)
    assert '2000 Hz' in tone(np.sin(2*np.pi*2000*np.arange(48000)/48000),48000)
    assert '未检测' in tone(np.zeros(48000),48000)
