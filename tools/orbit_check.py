"""Exercise native projection, per-pixel picking, switching variants and animation without hardware."""
from gui_check import *
from lab.orbit import ThreeD,GROUPS,parent
import numpy as np
from PySide6.QtCore import QTimer

def check(view):
    w=view.win;s=w.studio
    def fit_check():
        ensure()
        assert view.switch.geometry().bottom()<view.foot.geometry().top(),(view.switch.geometry(),view.foot.geometry())
        for c in [view.view,view.sidebar,view.foot,view.switch,*[b for b in view.findChildren(ui.QPushButton) if b.isVisible()]]:
            corner=c.mapTo(view,c.rect().bottomRight())
            assert view.rect().contains(corner),(c.objectName(),corner,view.rect())
    view.setAttribute(Qt.WA_DontShowOnScreen)
    view.show();ensure()
    v=view.view
    v.grab();ensure()
    fit_check()
    assert not v.bad,v.bad
    assert view.width()<1360 and v.width()>600
    assert view.r.triangles>190000
    variant=TYPES[view.v]
    from lab.clearance import Fit
    fit=Fit(view);fit.setAttribute(Qt.WA_DontShowOnScreen);fit.show();ensure()
    assert not fit.problems
    shot(fit,'尺寸试算')
    fit.fields['car_width'].setValue(176)
    fit.fields['rail_height'].setValue(107)
    fit.fields['cargo_width'].setValue(158)
    assert len(fit.problems)==3
    fit.restore();assert not fit.problems
    fit.close();fit.deleteLater()
    assert len(view.s.events)==8
    view.preset(2);view.pick('host')
    shot(view,variant+'分层拆解')
    assert not v.bad,v.bad
    view.preset(0)
    view.hide['pallet'].click();view.hide['platform'].click();view.hide['loom'].click()
    v.home(1)
    v.grab()
    mask=view.r.ids==(1+GROUPS.index('host'))
    assert mask.sum()>500
    ys,xs=np.nonzero(mask)
    k=np.argmin((xs-np.median(xs))**2+(ys-np.median(ys))**2)
    point=QPoint(round(xs[k]*v.width()/mask.shape[1]),round(ys[k]*v.height()/mask.shape[0]))
    QTest.mouseClick(v,Qt.LeftButton,Qt.NoModifier,point)
    assert view.s.select=='host'
    assert view.only.isEnabled()
    shot(view,variant+'主控定位')
    keys=set()
    view.only.click()
    for i in range(1,view.parts.count()):
        if not view.parts.model().item(i).isEnabled():continue
        view.parts.setCurrentIndex(i);v.grab()
        target=view.parts.currentData()
        ids=set(int(j) for j in np.unique(view.r.ids) if j)
        hits=set(parent(GROUPS[i-1]) for i in ids)
        assert hits=={target},(view.v,target,hits,v.bad)
        keys.add(target)
    assert len(keys)>=19
    view.only.click()
    view.preset(0)
    view.modes.opts[1].click()
    view.jump(view.s.events['抬起货盘']);ensure()
    shot(view,variant+'全场')
    view.modes.opts[2].click()
    view.jump(view.s.pick);ensure()
    shot(view,variant+'取货')
    v.home(3);v.grab()
    assert 1+GROUPS.index('line') in view.r.ids and 1+GROUPS.index('base') not in view.r.ids
    v.home(0)
    assert view.s.z>.5
    view.speed.setCurrentIndex(3)
    view.play.click()
    until(lambda:view.s.frame>view.s.pick+2);view.pause()
    view.jump(view.s.drop);v.home(2);v.yaw=90;v.tilt=12
    shot(view,variant+'卸货')
    assert view.s.z<.5
    assert not view.view.into_image().isNull()
    view.jump(view.s.max_frame-1);view.play.click();until(lambda:not view.timer.isActive())
    assert view.s.frame==view.s.max_frame and view.s.info()[0]['stage']==6
    view.resize(1000,572)
    v.grab();fit_check()
    view.change(0);view.preset(1);view.pick('drive')
    v.grab();fit_check();shot(view,variant+'小屏三维')
    assert view.width()<=1010 and view.height()<=600 and not v.bad,(view.size(),v.bad)
    view.follow.click();ensure()
    assert s.views.currentIndex()==1 and s.route==('mod','drive')
    print(variant,'网格',view.r.triangles,'独立选中',len(keys),'动画、导出、接线跳转通过',flush=True)
    view.dispose();view.deleteLater()
    APP.sendPostedEvents(None,QEvent.DeferredDelete);ensure()

def run3d(win):
    s=win.studio
    for i in range(2):
        s.variant(i);s.page(0);check(ThreeD(win))
    s.page(0);s.variant(0)
    result=[]
    def popup_test():
        dialog=APP.activeModalWidget()
        if not dialog:dialog=next((q for q in APP.topLevelWidgets() if isinstance(q,ThreeD)),None)
        if dialog:
            result.append(dialog.s.mode);dialog.reject()
    QTimer.singleShot(60,popup_test)
    original=ThreeD.exec
    def exec_hidden(self):
        self.setAttribute(Qt.WA_DontShowOnScreen)
        QTimer.singleShot(3000,self.reject)
        return original(self)
    with patch.object(ThreeD,'exec',exec_hidden):
        s.orbit.click();ensure()
    assert result==['assembly']
    print('ORBIT PASS')
if __name__=='__main__':
    with tempfile.TemporaryDirectory(prefix='bench-orbit-') as tmp:
        prepare(Path(tmp))
        win=ui.Window(autoconnect=False)
        win.setAttribute(Qt.WA_DontShowOnScreen);win.resize(1420,751);win.show();ensure()
        try:run3d(win)
        finally:
            win.close();QTest.qWait(130)
            APP.sendPostedEvents(None,QEvent.DeferredDelete)
        ensure()
