"""Exercise the actual Qt widgets, in a disposable directory. No I/O to hardware or Codex."""
import os,sys,json,shutil,tempfile,time,traceback,re
from pathlib import Path
os.environ.setdefault('QT_SCALE_FACTOR_ROUNDING_POLICY','Round')
BASE=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(BASE))
from PySide6.QtCore import Qt,QPoint,QEvent
from PySide6.QtWidgets import QApplication,QInputDialog,QCheckBox
from PySide6.QtTest import QTest
from unittest.mock import patch
from lab.assembly import Model,TYPES
from lab.hardware import build,current_build
from lab.guide import Guide,CHECKS
import lab.app as ui
import lab.workspace as library

APP=QApplication([])
APP.setStyle('Fusion');APP.setStyleSheet(ui.STYLE)
OUT=BASE/('.check/screens' if '--publish-docs' not in sys.argv else 'docs/images')
OUT.mkdir(parents=True,exist_ok=True)
errors=[]
def exception(t,v,b):
    traceback.print_exception(t,v,b)
    errors.append(str(v))
sys.excepthook=exception
def ensure():
    APP.processEvents()
    assert not errors,errors
def until(test,timeout=12):
    t=time.monotonic()
    while not test():
        ensure()
        if time.monotonic()-t>timeout:
            raise TimeoutError(str(test.__code__.co_firstlineno))
        time.sleep(.008)
    ensure()
def shot(w,name):
    ensure();QTest.qWait(56)
    assert w.grab().save(str(OUT/(name+'.png')))
def tap(canvas,kind,key):
    canvas.grab()
    pos=None
    for box,k,v,_ in canvas.hits:
        if (k,v)!=(kind,key):continue
        actual=canvas.transform().map(box.center()).toPoint()
        hit=canvas.get(actual)
        if hit and hit[1:3]==(kind,key) and canvas.rect().contains(actual):
            pos=actual;break
    assert pos is not None,(kind,key,canvas.size(),[(h[1],h[2]) for h in canvas.hits])
    QTest.mouseClick(canvas,Qt.LeftButton,Qt.NoModifier,pos)
    ensure()
def step_test(s,v):
    s.variants.opts[list(TYPES).index(v)].click()
    assert s.v==v
    s.page(2);s.clear()
    ensure()
    expect=s.m.active(v)
    assert s.items.count()==len(expect)
    for j,i in enumerate(expect):
        s.items.setCurrentRow(j);assert s.selected==s.wire.selected==i,(v,j,i,s.selected)
        result=s.wire.picture(540)
        assert not result.isNull() and s.m.lines[i]['net'] in s.current_net.text()
        assert s.hint.text().strip()
    s.start.click()
    assert s.selected==expect[0]
    assert not s.ck.isChecked()
    s.ck.click()
    assert s.m.done(v)=={0}
    s.unfinished.click();assert s.items.count()==len(expect)-1
    s.search.setText('无效结果');assert s.selected is None and not s.ck.isEnabled()
    s.clear()
    assert s.selected==0 and s.ck.isChecked()
    s.ck.click()
    assert not s.m.done(v)
    print('步骤逐图渲染与进度',s.m.kind,v,len(expect),flush=True)
def live_test(w):
    s=w.studio;s.page(4)
    v=s.live
    state=lambda:v.track.info['s']
    if '--full' in sys.argv:
        previous=library.read_json(w.ws.path/'build/simulation.json',{}).get('at')
        v.audit.click();assert w.busy and not v.audit.isEnabled()
        until(lambda:not w.busy,270)
        checks=library.read_json(w.ws.path/'build/simulation.json')
        assert checks['at']!=previous and len(checks['cases'])>=89
        assert v.audit.isEnabled() and '仿真通过' in w.build_status.text()
        print('GUI 完整重编译、EDA、ARM 离线自检和虚拟写入',w.build_status.text(),flush=True)
    until(lambda:v.track.info and v.btn.isEnabled())
    assert '通过' in v.trial.text(),v.trial.text()
    assert 'ARM' in v.sha.text()
    v.rate.setCurrentIndex(3)
    v.btn.click();until(lambda:state()['stage']==1 and state()['age']>460)
    v.block.click();until(lambda:state()['blocked'])
    assert not state()['left'] and not state()['right']
    shot(w,'前方障碍')
    v.block.click();until(lambda:not state()['blocked'])
    v.btn.click();until(lambda:state()['pause'])
    assert not state()['left'] and not state()['right']
    v.hold.click();until(lambda:not v.busy)
    now=state()['ms'];v.step.click();until(lambda:not v.busy)
    assert state()['ms']==now+10
    v.btn.click();until(lambda:not state()['pause'])
    v.reset();until(lambda:state()['stage']==0 and state()['ready'] and not v.busy)
    v.case.setCurrentIndex(1)
    v.btn.click();until(lambda:state()['fault'])
    assert state()['stage']==7 and state()['fault']==1 and state()['left']==0
    shot(w,'急停锁定')
    v.locate.click()
    assert s.views.currentIndex()==1 and s.route==('net','STOP')
    s.page(4);v.service_btn.click()
    until(lambda:state()['stage']==8 and state()['keyup'] and not v.busy)
    for width in (1500,1200,1800):
        v.btn.click();until(lambda:state()['servo']==width)
        assert state()['stage']==8 and not state()['left'] and not state()['right']
        v.rate.setCurrentIndex(3)
        until(lambda:not state()['servo'] and state()['keyup'])
    v.reset();until(lambda:state()['stage']==0 and state()['ready'] and not v.busy)
    v.btn.click();until(lambda:state()['stage']>=2)
    assert state()['stage']==2
    v.hold.click();until(lambda:not v.busy)
    shot(w,'取货动作')
    v.hold.click()
    until(lambda:state()['stage']==3 and state()['age']>5200)
    v.hold.click();until(lambda:not v.busy)
    shot(w,'搬运仿真')
    v.hold.click();until(lambda:state()['stage']>=6,25)
    assert state()['stage']==6 and not state()['fault']
    assert v.track.info['events']==library.read_json(w.ws.path/'build/simulation.json')['nominal']
    assert [r[1] for r in v.track.info['events']][-1]=='任务完成'
    shot(w,'返航完成')
    print('实际界面  障碍、暂停、单步、急停回查、舵机三档和正常全程',v.track.info['events'],flush=True)
    assert (w.ws.path/'build/last-run.json').exists()
    assert not (w.ws.path/'field-check.json').exists()
def guide_test(w):
    folder=w.ws.path/'exports';folder.mkdir(exist_ok=True)
    g=Guide(w);g.setAttribute(Qt.WA_DontShowOnScreen);g.show();ensure()
    assert g.files_btn.isVisible()
    with patch('lab.guide.open_path') as op:
        g.files_btn.click();op.assert_called_once_with(folder)
    assert g.toc.count()>=11
    for i in range(g.toc.count()):
        g.toc.setCurrentRow(i);assert len(g.book.toPlainText())>45
    g.toc.setCurrentRow(0);shot(g,'操作指南')
    for i,n in enumerate(['轨道尺寸','站码贴法','升降结构','实物验收'],1):
        g.tabs.opts[i].click();shot(g,n)
    boxes=g.findChildren(QCheckBox)
    assert len(boxes)==len(CHECKS) and not any(b.isChecked() for b in boxes)
    boxes[0].click();assert len(g.state[g.key])==1
    g.close()
    other=Guide(w,4);other.setAttribute(Qt.WA_DontShowOnScreen)
    assert other.findChildren(QCheckBox)[0].isChecked()
    other.accept();other.deleteLater();g.deleteLater()
    print('指南目录、尺寸与独立现场表',len(CHECKS),flush=True)
def signal_test(w):
    from lab.replay import read_run,Replay,export_trace
    data=read_run(w.ws.path)
    view=Replay(w,data)
    view.setAttribute(Qt.WA_DontShowOnScreen);view.show();ensure()
    assert len(view.frames)==data['heartbeats']==data['uart_frames']
    assert len(data['display'])==data['display_frames']>=44
    view.events.setCurrentRow(2);ensure()
    assert view.route.info['s']['blocked']
    view.speed.setCurrentIndex(3);view.play.click()
    until(lambda:view.slider.value()>=61)
    view.stop();view.slider.setValue(64)
    assert view.route.info['payload']=='lift'
    shot(view,'全程回放')
    view.events.setCurrentRow(view.events.count()-1);view.slider.setValue(len(view.frames)-1)
    assert view.route.info['s']['stage']==6 and view.route.info['payload']=='B'
    assert not view.oled.frame.isNull()
    assert export_trace(data,w.ws.path/'offline.csv').stat().st_size>9000
    view.accept();view.deleteLater()
    print('试车回放和曲线导出',len(data['display']),len(view.frames),flush=True)
    folder=w.ws.path/'samples'
    assert not folder.exists()
    s=w.signals
    s.demo.click();ensure()
    assert not s.live and not s.white_btn.isEnabled()
    assert len(s.frames)>=8 and s.plot.frame['fault']==1
    assert not folder.exists()
    s.slider.setValue(next(i for i,d in enumerate(s.frames) if d.get('blocked')))
    shot(w,'虚拟读回')
    tap(s.plot,'net','RANGE')
    assert w.studio.route==('net','RANGE')
    w.tab(6)
    # Both samples are programmatically generated in the disposable project only.
    ref=s.frames[0]
    def capture(v):
        raw=dict(ref,**{f'adc{i}':v+23*i for i in range(5)})
        w.show_sample(dict(detail='隔离回归',uid='FAKE',previous=raw,agv=raw,first=1,tick=3,rom=''))
    capture(420);s.white_btn.click()
    assert s.white and not s.black_btn.isEnabled()
    capture(3240);s.black_btn.click()
    assert '可试阈值' in s.note.text(),s.note.text()
    assert list(folder.glob('*-contrast.json'))
    s.demo.click()
    assert not s.live and not s.white and 'E01' in w.heart.text()
    frames=s.frames.copy()
    demo='\n'.join('BL2,'+','.join(str(z[k]) for k in __import__('lab.telemetry',fromlist=['FIELDS']).FIELDS) for z in frames)
    with patch.object(ui.sensors,'serial_sample',return_value=demo):
        w.ports.addItem('TEMPFIXTURE');w.serial_test();until(lambda:not w.busy)
    assert w.signals.frames==frames
    w.signals.recent.click();ensure()
    assert not w.signals.live and w.signals.frames==frames and '历史实测' in w.signals.origin
    def monitor(_):return dict(agv=frames[-1],previous=frames[-2],rom='',first=1,tick=3,uid='TEST',detail='隔离回放')
    with patch.object(w.ws.probe,'monitor',side_effect=monitor):
        w.operation('monitor');until(lambda:not w.busy)
    assert w.signals.live and 'SWD' in w.signals.origin
    s.recent.click();ensure()
    assert not s.live and 'SWD' in s.origin and s.frames==frames[-2:]
    assert '历史记录' in w.heart.text()
    print('信号回放、定位、隔离标定 通过',flush=True)
def prepare(folder):
    (folder/'data').mkdir()
    shutil.copyfile(BASE/'parts.json',folder/'parts.json')
    shutil.copytree(BASE/'firmware',folder/'firmware')
    for code in ('001','002'):
        p=folder/'projects'/code
        def ignore(root,names):
            return set(names)&{'activity.log','chat.json','revisions','quotes.json','photos','samples','backups','assembly-check.json',
                'field-check.json','exports','last-run.json','inventory.json'} | {x for x in names if x.endswith('.blend')}
        shutil.copytree(BASE/'projects'/code,p,ignore=ignore)
        if not current_build(p):build(p)
        if code=='002' and '--full' not in sys.argv and not (p/'build/simulation.json').is_file():
            library.Workspace(p).agv_check()
    library.ROOT=folder;ui.ROOT=folder
    def silent(win):
        win.show_devices(dict(stlink=[],ports=[],cams=[]))
    ui.Window.refresh_devices=silent
    ui.Window.error=lambda _,s:errors.append(str(s))
    def blocked(*args,**kw):raise AssertionError('物理接口已封锁')
    library.Probe.cli=blocked;ui.sensors.stream=blocked
def run(w):
    s=w.studio
    assert not w.ready and s and not w.diagram_error
    assert s.m.path.name=='002' and s.v=='bb' and not w.write_btn.isEnabled()
    shot(w,'整机工作台')
    tap(s.exterior,'mod','panel');assert s.module=='panel'
    s.exterior.zoom(2.1);assert s.exterior.z>2
    QTest.mouseDClick(s.exterior,Qt.LeftButton);assert s.exterior.z==1.
    for i,n in [(1,'拆盖布置'),(2,'底部循迹')]:
        s.angle_opt.opts[i].click()
        if i==1:tap(s.exterior,'mod','high')
        shot(w,n)
    s.angle(0);s.variants.opts[1].click()
    assert s.v=='pcb' and not s.exterior.img.isNull()
    s.pick_mod('panel');shot(w,'PCB整机')
    s.variants.opts[0].click()
    s.sections.opts[1].click()
    shot(w,'接线总览')
    tap(s.network,'mod','stop');assert s.route==('mod','stop') and s.routes.count()==5
    s.map_types.opts[1].click()
    tap(s.network,'net','STOP')
    assert s.routes.count()==2
    shot(w,'全部引脚')
    s.map_types.opts[2].click()
    tap(s.holes,'net','STOP');s.by_wire.click();assert s.selected==27
    s.search.setText('PB5');assert s.matches==[27,28]  # tip on both segments warns against 5V on PB5
    s.search.setText('主控 PB5');assert s.matches==[27]
    s.search.clear();s.open_wire(38)
    shot(w,'逐线装配')
    s.camera_btn.click();ensure()
    assert w.stack.currentIndex()==1 and w.pair.isChecked() and w.photo_ref.selected==38
    frame=s.wire.picture(1440)
    arr=ui.np.array(frame.constBits()).reshape(frame.height(),frame.width(),4)
    w.latest=ui.cv2.cvtColor(arr,ui.cv2.COLOR_BGRA2BGR);w.preview();w.snapshot(True)
    assert w.attached and w.attached.is_file() and not w.chat_frame.isHidden()
    w.detach();w.toggle_chat();w.entry.clear()
    w.photo_move(1);assert w.photo_ref.selected==39
    if '--full' in sys.argv:
        # Virtual DirectShow & synthetic LEDs only. Never touch a live device.
        import threading
        ended=threading.Event()
        def stream(index,stop,put,size):
            assert index==0 and size==(640,480)
            k=0
            while not stop.is_set():
                put(ui.np.full((480,640,3),230 if (k//8)%2 else 17,dtype=ui.np.uint8))
                k+=1;stop.wait(.035)
            ended.set()
        with patch.object(ui.sensors,'cameras',return_value=['Fake-Only']),patch.object(ui.sensors,'stream',new=stream):
            w.close_camera()
            w.cam_list.addItem('Fake-Only');w.cam_list.setCurrentIndex(0);w.cam_size.setCurrentIndex(2)
            w.cam_btn.click();until(lambda:w.cam_live and w.view.image is not None)
            w.pick(.51,.52);w.measure_light();until(lambda:not w.busy)
            changes=re.search(r'检测到\s*(\d+)\s*次明暗切换',w.cam_tip.text())
            assert changes and int(changes[1])>=2,w.cam_tip.text()
            print('隔离镜头、本地取点、明暗检测',w.cam_tip.text(),flush=True)
            w.cam_btn.click();until(lambda:ended.is_set())
            assert w.latest is None and w.view.image is None
            w.latest=ui.cv2.cvtColor(arr,ui.cv2.COLOR_BGRA2BGR);w.preview()
    w.tab(0);s.variants.opts[1].click();s.open_wire(27);shot(w,'PCB逐线')
    s.expand.click();ensure();assert w.focused and w.side.isHidden()
    s.expand.click();ensure();assert not w.focused
    s.ask_selected();ensure();assert 'PB5' in w.entry.toPlainText() and w.chat_frame.isVisible()
    w.resize(1090,665);shot(w,'小屏并排')
    w.resize(1070,665);s.page(0);ensure();shot(w,'小屏整机')
    assert s.angle_opt.opts[0].text()=='整车' and s.angle_opt.opts[0].width()>=s.angle_opt.opts[0].minimumSizeHint().width()-3
    s.page(2)
    w.toggle_chat();w.resize(1420,751);w.entry.clear()
    print('整机、追线、缩放、照片与对话',flush=True)
    for v in TYPES:step_test(s,v)
    for v in TYPES:
        s.variant(list(TYPES).index(v));s.page(1);s.map_types.opts[3].click()
        shot(w,'全车布线'+v)
        assert {h[2] for h in s.network.hits if h[1]=='step'}==set(s.m.active(v))
        tap(s.network,'step',27)
        assert s.views.currentIndex()==2 and s.selected==27
    s.variants.opts[0].click();w.tabs[4].click()
    c=s.costs
    assert s.views.currentIndex()==3 and c.table.rowCount()==20
    shot(w,'预算对照')
    c.missing.click()
    assert c.table.rowCount()==16
    c.batch.setCurrentText('关键传感器')
    assert c.table.rowCount()==2 and c.b.subtotal(c.view)==(210,290)
    assert c.b.upgrade()==(25,105)
    assert c.compare.isEnabled() and c.source.isEnabled()
    shot(w,'关键件')
    c.batch.setCurrentIndex(0)
    c.find.setText('N20');assert c.table.rowCount()==1
    with patch.object(QInputDialog,'getText',return_value=('31.25',True)):
        c.set_quote()
    assert c.b.unit(c.current())==(31.25,31.25)
    c.table.item(0,0).setCheckState(Qt.Checked)
    until(lambda:c.table.rowCount()==0)
    c.missing.click()
    c.table.item(0,0).setCheckState(Qt.Unchecked)
    c.b.quote(c.current(),None)
    c.find.clear();assert c.b.total('bb')==(442,823)
    w.tabs[0].click()
    print('双版预算、筛选与手填价格',flush=True)
    live_test(w)
    guide_test(w)
    for tab in (1,2,3,4,5,6,7,0):
        w.tabs[tab].click();ensure()
        assert w.stack.currentIndex()==(0 if tab==4 else tab)
        if tab==2:
            w.query.setText('TB6612');ensure()
            assert 'TB6612' in w.part_title.text(),w.part_title.text()
        if tab==3:
            shot(w,'电路设计')
            assert len(w.dwg.clicks)==65
            w.drawing.setCurrentIndex(1);shot(w,'原理图')
            tap(w.dwg,'net','STOP')
            assert s.v=='pcb' and s.route==('net','STOP') and s.views.currentIndex()==1
            s.variant(0)
        if tab==5:shot(w,'编译与烧录')
        if tab==6:signal_test(w)
    s.page(2);s.open_wire(27)
    w.entry.setPlainText('保留当前草稿')
    price=library.read_json(w.ws.path/'prices.json')
    price[0]['note']='界面更新验收'
    w.ws.tool(dict(action='write',name='prices.json',content=json.dumps(price,ensure_ascii=False)))
    until(lambda:w.studio is not s)
    assert w.studio.m.budget.prices[0]['note']=='界面更新验收' and w.studio.selected==27
    assert w.entry.toPlainText()=='保留当前草稿' and w.latest is not None
    assert w.photo_ref.m is w.studio.m
    modified=w.ws.path/'firmware/main.c'
    modified.write_bytes(modified.read_bytes()+b'\n\n')
    w.reload_plan();ensure()
    assert w.studio.live.done=='stale'
    w.projects.setCurrentIndex(w.projects.findData('001'));ensure()
    assert w.studio and not w.studio.live and not w.entry.toPlainText()
    shot(w,'标签识别板')
    for v in TYPES:step_test(w.studio,v)
    w.projects.setCurrentIndex(w.projects.findData('002'));ensure()
    assert w.entry.toPlainText()=='保留当前草稿' and w.studio
    new=library.create('验收台','通用项目需要可更新')
    w.populate(new.name);ensure()
    assert not w.studio and w.chat_frame.isVisible()
    if '--full' in sys.argv:
        w.operation('build');until(lambda:not w.busy,60)
        assert current_build(new)
    prev=ui.ROOT/'projects/001'
    for name in ('board.json','prices.json','assembly.json'):
        data=library.read_json(prev/name)
        if name=='assembly.json':data['kind']='generic'
        w.ws.tool(dict(action='write',name=name,content=json.dumps(data,ensure_ascii=False)))
    until(lambda:w.studio is not None)
    assert w.studio.m.kind=='generic'
    for n in range(4):
        w.studio.page(n);ensure();assert not w.grab().isNull()
    w.studio.open_wire(0);w.tab(1);w.pair.click();ensure()
    assert w.photo_ref.m is w.studio.m
    print('图纸更新、失效检测、旧项目兼容、新项目对话写图 通过',flush=True)

if __name__=='__main__':
    (BASE/'.check').mkdir(exist_ok=True)
    with tempfile.TemporaryDirectory(dir=BASE/'.check') as tmp:
        prepare(Path(tmp))
        win=ui.Window(autoconnect=False)
        win.setAttribute(Qt.WA_DontShowOnScreen);win.resize(1420,751);win.show()
        try:
            run(win)
        finally:
            win.close();QTest.qWait(120)
            APP.sendPostedEvents(None,QEvent.DeferredDelete)
        ensure()
        print('GUI PASS',flush=True)
