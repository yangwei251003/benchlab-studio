"""Native screens and round trips for projects that are not legacy examples."""
from __future__ import annotations
import sys
from pathlib import Path

BASE=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(BASE))
from tools.desk_check import (home,app,HOME,page,shot,flush,wait,Qt,QTest,QEvent,dest)
from lab.config import available
from lab.desk import CircuitEditor
from lab.intake import catalogue
from lab.pipeline import materialise
from lab.review import overview,export
from lab.workspace import read_json
from lab.spec import parse
from lab.exchange import restore

def test(w):
    cases=[("fanout","温湿度与显示转接板"),("loaded","带载分压实验"),("night","光控夜灯"),("four-stage","工序进度指示器")]
    for key,name in cases:
        option=(catalogue(key) if key!="four-stage" else
                 dict(name=name,spec=parse((BASE/"examples/four-stage.json").read_text(encoding="utf8"))))
        form=CircuitEditor(w,option["spec"])
        assert form.form.data()==option["spec"]
        if key=="fanout":
            form.setAttribute(Qt.WA_DontShowOnScreen);form.show();flush()
            carrier=form.form.carrier
            carrier.add.click();flush()
            assert len(carrier.modules)==4
            carrier.remove.click();flush()
            assert form.form.data()==option["spec"]
            carrier.select.setCurrentIndex(1)
            mark=carrier.modules[1]["cols"][1][0]
            mark.setText("5V");form.apply()
            assert "电压" in form.warn.text()
            mark.setText("VDD")
            form.switch.click();form.switch.click();flush()
            assert form.form.data()==option["spec"]
            shot(form,"carrier-form")
        form.close();form.deleteLater()
        p=materialise(dict(title=name,goal="跨项目检查 · "+name),option,HOME)
        w.detail(p);flush()
        w.retest.click();wait(w)
        status=overview(p)
        assert status["valid"],status["error"]
        shot(w,key+"-result")
        w.engine_for(p);flush()
        s=w.engine.studio
        assert s
        for v in (0,1):
            s.variant(v)
            s.page(0);flush()
            shot(w,key+"-assembly-"+str(v))
            s.page(1);s.set_map(0);flush()
            shot(w,key+"-map-"+str(v))
            for k in s.m.modules:
                s.pick_mod(k)
            s.page(2);flush()
            for i in range(s.items.count()):
                s.items.setCurrentRow(i);app.processEvents()
            assert not s.m.done(s.v)
            print(key,s.v,s.items.count(),"rows",flush=True)
            if available("pymupdf"):
                from lab.book import make_book
                import pymupdf
                f=make_book(s.m,s.v)
                with pymupdf.open(f) as pdf:
                    assert len(pdf)>=8,(key,len(pdf))
                    assert any("元件近景" in title for _,title,_ in pdf.get_toc()),pdf.get_toc()
                    assert sum(len(page.get_links()) for page in pdf)>0
                    print(key,s.v,len(pdf),"PDF pages",flush=True)
        w.engine.return_btn.click();flush()
        restored=restore(export(p),HOME)
        assert not overview(restored)["valid"]
        w.detail(restored);flush()
        assert w.active==restored and w.retest.isEnabled(),(key,w.alert.text())
        w.retest.click();wait(w)
        review=overview(restored)
        assert review["valid"],(key,review["summary"],review["error"],review["work"].get("current"),w.alert.text())
        print(key,status["summary"],"roundtrip PASS",flush=True)


if __name__=="__main__":
    w=page()
    try:test(w)
    finally:
        w.close();flush()
        app.sendPostedEvents(None,QEvent.DeferredDelete)
        home.cleanup()
