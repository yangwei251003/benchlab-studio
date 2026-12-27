"""Offline acceptance. The only Board/Probe is a RAM copy. Never open USB."""
import csv,json,shutil,struct
import pytest
from lab.hardware import ROOT,build,current_build,digest,decode,Probe
from lab.assembly import Model,Budget,TYPES,ident,read_money,validate_prices
from lab.workspace import Workspace,read_json,save_json
from lab.inspect_board import confirm
from lab.telemetry import parse_lines
import lab.workspace as library

@pytest.fixture
def agv(tmp_path):
    p=tmp_path/'独立副本'/'002'
    shutil.copytree(ROOT/'projects/002',p,ignore=shutil.ignore_patterns('build','backups','photos','chat*',
        'samples','revisions','activity.log','exports','views','inventory.json','quotes.json','*-check.json'))
    return p

def test_route_and_cost(agv):
    m=Model(agv)
    n=m.report()
    assert (n['modules'],n['pads'],n['net_count'],n['system_nets'],n['traces'])==(21,65,25,34,43)
    assert n['wire_steps']=={'bb':84,'pcb':82}
    assert len(set(m.active('bb'))-set(m.active('pcb')))==2
    assert m.relation['bb'][1]==m.relation['pcb'][1]
    assert m.holes['J16.1']=='A16' and m.holes['J16.2']=='E16'
    assert m.relation['bb'][1]['stop:B · NC']=='GND'
    for i,lead in enumerate(m.lines):
        for v in TYPES:
            if i in m.active(v):
                assert '→' in m.desc(i,v,True)
                assert all(m.modules[k]['check'] and m.modules[k]['role'] for k in m.ends(i))
    b=m.budget
    assert b.total('bb')==(442,823) and b.total('pcb')==(444,863)
    for v in TYPES:
        assert len([r for r in b.rows(v) if b.stock(r)])==4
    r=next(r for r in b.rows('bb') if not b.stock(r) and r['qty']>1)
    low,high=b.total('bb')
    b.quote(r,2.25)
    assert Budget(agv).total('bb')==pytest.approx((low+(2.25-r['lo'])*r['qty'],high+(2.25-r['hi'])*r['qty']))
    b.mark(r,True)
    b.export(agv/'list.csv','bb',True)
    with (agv/'list.csv').open(encoding='utf-8-sig',newline='') as file:out=list(csv.reader(file))
    assert all(row[1]=='否' and row[2]!=r['item'] for row in out[1:-1])
    assert tuple(map(float,out[-1][-2:]))==b.total('bb')
    b.mark(r,False);b.quote(r,None)
    assert Budget(agv).total('bb')==(low,high)

def test_bad_price(agv):
    for v in (float('nan'),float('inf'),-1,10000001):
        with pytest.raises(ValueError):read_money(v)
    for key,value in [('qty',0),('code',''),('url','javascript:fake'),('url','https://'),('url','https://x@a.com/'),('url','https://example.com:bad/'),('item','=unsafe'),('hi',-1),('scope','invalid')]:
        rows=read_json(agv/'prices.json')
        rows[0][key]=value
        with pytest.raises(ValueError):validate_prices(rows)

def test_progress_is_isolated(agv):
    m=Model(agv);m.set_done('bb',[0,5],True)
    assert Model(agv).done('bb')=={0,5} and not Model(agv).done('pcb')
    d=m.data;d['leads'][0]['tip']+='复核'
    assert not Model(agv,data=d).done('bb')
    m.set_done('bb',[5],False)
    assert Model(agv).done('bb')=={0}

@pytest.mark.parametrize('fault',['gap','pin','duplicate','missing','motor','shield','supply','polarity','ignore','resistor','com','star','rail','bad_map'])
def test_miswire_fails_closed(agv,fault):
    d=read_json(agv/'assembly.json');leads=d['leads']
    if fault=='gap':leads.pop(19)
    if fault=='pin':leads[27]['src']='host:PB3'
    if fault=='duplicate':leads[11]['src']='@A6'
    if fault=='missing':leads.pop(23)
    if fault=='motor':leads[67]['dst']='motorL:前进 −'
    if fault=='shield':leads[82]['src']='link:接错'
    if fault=='supply':leads[5]['src']='fuse:OUT'
    if fault=='polarity':leads[26]['dst']='uart:RX'
    if fault=='ignore':d['kind']='generic'
    if fault=='resistor':leads[76]['via']='cap'
    if fault=='com':leads[22]['dst']='low:NC'
    if fault=='star':leads[7]['dst']='host:GND'
    if fault=='rail':leads[10]['dst']='@A0'
    if fault=='bad_map':d['pads']['E1']=d['pads']['A1']
    with pytest.raises(ValueError):Model(agv,data=d)

def test_sources_recorded(agv):
    build(agv)
    assert current_build(agv)
    for name in ('firmware/agv.h','firmware/control.c','build/app.elf','build/app.bin'):
        src=agv/name;old=src.read_bytes()
        src.write_bytes(old+b' ')
        assert not current_build(agv)
        src.write_bytes(old)
        assert current_build(agv)
    class Block(Probe):
        def cli(self,*_):raise AssertionError('No hardware')
    with pytest.raises(RuntimeError,match='通过自检'):
        Block().deploy(agv,{'sn':'dummy'},lambda _:None,verified={'sha256':'old'})

def test_copper_readback_rejects_edit(agv):
    m=Model(agv)
    src=agv/'design/board.epcb2';before=src.read_text(encoding='utf8')
    assert 'STOP' in before
    src.write_text(before.replace('STOP','BAD'),encoding='utf8')
    with pytest.raises(ValueError,match='不一致'):confirm(agv,m)
    src.write_text(before,encoding='utf8')
    save_json(agv/'design/netlist.json',{})
    with pytest.raises(ValueError,match='不一致'):confirm(agv,m)

def test_wiring_tool(agv):
    w=Workspace(agv)
    data=json.loads(w.tool(dict(action='wiring',name='STOP')))
    assert len(data['steps']['bb'])==len(data['steps']['pcb'])==2
    assert 'J16.1' in data['steps']['pcb'][0]['connection'] and 'PB5' in data['steps']['bb'][0]['connection']
    assert len(data['owned'])==4
    for file in ('project.json','inventory.json','quotes.json','assembly-check.json','field-check.json','build/simulation.json'):
        with pytest.raises(ValueError):w.tool(dict(action='write',name=file,content='{}'))
    w.target={'sn':'DUMMY'}
    with pytest.raises(ValueError):w.tool(dict(action='deploy'))
    with pytest.raises(ValueError):w.tool(dict(action='search',name='电机'))

def test_serial_and_swd():
    line='BL2,{},1,0,2,2000,4,370,390,0,0,1,55,66,3500,22,11,0,0,1,1'
    d=parse_lines('boot\n'+line.format(4294967250)+'\n'+line.format(80)+'\nBL2,1,2')
    assert len(d['frames'])==2 and d['frames'][-1]['adc2']==3500
    with pytest.raises(ValueError,match='时间戳'):parse_lines(line.format(100)+'\n'+line.format(90))
    with pytest.raises(ValueError,match='立即'):parse_lines('BL2,100,7,1,16,2000,4,370,0,0,0,1')
    with pytest.raises(ValueError):parse_lines('BL2,100,7,0,16,2000,4,0,0,0,0,1')
    a=[55,66,3500,22,11]
    frame=struct.pack('<6IQ',0x314C4245,8,0xa6890001,2000|(4<<16)|(2<<21),370|(390<<10),8,sum(n<<(j*12) for j,n in enumerate(a)))
    snap=decode(frame)
    assert snap['agv']['left']==370 and snap['agv']['adc2']==3500 and snap['agv']['flags']==2 and snap['agv']['ready']==1

def test_entire_offline_cycle(agv,monkeypatch):
    monkeypatch.setattr(library,'ROOT',agv.parent.parent)
    w=Workspace(agv)
    class Block:
        def __getattr__(self,_):raise AssertionError('No hardware')
    w.probe=Block()
    assert '通过' in w.tool(dict(action='design'))
    assert '仿真通过' in w.tool(dict(action='simulate'))
    d=read_json(agv/'build/simulation.json')
    assert d['sha256']==digest((agv/'build/app.bin').read_bytes()) and current_build(agv)
    assert len(d['cases'])>=89 and d['register_cases']>=17
    from lab.replay import read_run
    drive=read_run(agv)
    assert len(drive['cases'])>=11 and len(drive['display'])>=44
    assert drive['phases'][-1][1]=='任务完成' and drive['trace'][-1][-1]=='B'
    assert any(frame['blocked'] for frame in drive['virtual_uart'])
    assert len(drive['trace'])==len(drive['virtual_uart'])==drive['heartbeats']
    assert all(len(bytes.fromhex(b))==1024 for ms,b in drive['display'])
    from lab.scene import Scene,swept_fit
    metrics=swept_fit(drive)
    assert min(metrics.values())>0 and metrics['side_mm']>6
    assert 10<metrics['support_mm']<16 and metrics['border_mm']>70
    assert swept_fit(drive,rail_height=107)['raised_mm']<0
    assert swept_fit(drive,cargo_width=154)['support_mm']<0
    assert swept_fit(drive,car_width=168)['side_mm']<0
    assert swept_fit(drive,body_width=180)['side_mm']<0
    scene=Scene(drive);scene.mode='follow'
    import numpy as np
    before=None
    for k in range(scene.max_frame+1):
        scene.frame=k;transforms=scene.matrices()
        base=transforms['pallet'][0]@np.array([0,0,106,1])
        platform=transforms['platform'][0]@np.array([0,0,106,1])
        assert base[2]>=99.99 and base[2]>=platform[2]-.01
        if k in (scene.pick,scene.drop):assert np.linalg.norm((base-before)[:2])<.5
        before=base
    assert [s[1] for s in d['nominal']]==['就绪','前往 A 站','抬起货盘','前往 B 站','放下货盘','返回 H 站','任务完成']
    assert 32000<d['nominal'][-1][0]<46000
    assert len(d['variants'])>=4 and all(x['events'][-1][1]=='任务完成' for x in d['variants'])
    ram=d['offline_flash']['result']
    assert ram['heartbeats']>=5 and ram['older_data_ok'] and ram['original']!=ram['readback']
    assert len(ram['writes'])==2 and ram['writes'][-1]==[0,1024] and not (agv/'backups').exists()
    assert not (agv/'field-check.json').exists() and not (agv/'assembly-check.json').exists()
def test_calibration_and_restore(agv):
    from lab.telemetry import calibration_range,compare_contrast,recent_sample
    base=dict(stage=0,fault=0,flags=34,distance=2000,mask=0,left=0,right=0,servo=0,markers=0,oled=1)
    def frame(v):return dict(base,**{f'adc{i}':v+i*20 for i in range(5)})
    w=calibration_range([frame(310),frame(475)])
    b=calibration_range([frame(2890),frame(3450)])
    result=compare_contrast(w,b)
    assert result['gap']==2335 and result['threshold']==1722
    assert compare_contrast(b,w)['threshold'] is None
    with pytest.raises(ValueError):calibration_range([dict(frame(100),stage=2,servo=1500)])
    with pytest.raises(ValueError):calibration_range([base])
    with pytest.raises(ValueError):recent_sample(agv)
    save_json(agv/'samples/9999-BL2.json',{'source':'virtual','frames':[frame(4050)]})
    with pytest.raises(ValueError):recent_sample(agv)
    save_json(agv/'samples/0001-BL2.json',{'source':'UART','frames':[dict(frame(500),ms=123)]})
    assert recent_sample(agv)['frames'][0]['adc2']==540
    assert json.loads(Workspace(agv).tool({'action':'measurements'}))['source']=='UART'

def test_swd_read_is_saved_without_identifier(agv):
    from lab.telemetry import recent_sample
    current=dict(stage=0,fault=0,flags=34,distance=2000,mask=0,left=0,right=0,servo=0,markers=0,oled=1)
    class Fixture:
        def monitor(self,_):
            return dict(rom='',uid='OFFLINE_ID',first=6,tick=8,previous=current,agv=current)
    w=Workspace(agv);w.probe=Fixture()
    report=w.tool({'action':'monitor'})
    assert 'uid' not in report
    assert recent_sample(agv)['frames']==[current,current]
    assert 'OFFLINE_ID' not in w.tool({'action':'measurements'})

def test_qualified_write_request():
    from lab.app import write_request
    for want in ['请烧录并验证','编译并烧录','请烧录到当前板']:
        assert write_request(want)
    for other in ['不要烧录','能烧录吗？','帮我查一查怎么烧录','先模拟烧录','我想明天烧录','“请烧录并验证”是什么意思']:
        assert not write_request(other)

def test_scene_centre_and_crank():
    from lab.scene import Scene,camera
    import numpy as np
    s=Scene()
    for z in (0,.25,.5,.87,1):
        s.lift=z
        mats=s.matrices()
        pin=mats['crank'][0]@np.array([7.53,19,66,1])
        slot=mats['carriage'][0]@np.array([6,19,66,1])
        assert abs(pin[2]-slot[2])<.02 and abs(pin[0]-slot[0])<5
        mat,*_=camera(pin[:3],45,38,276,1.5)
        assert np.abs((mat@pin)[:3]).max()<1e-5
