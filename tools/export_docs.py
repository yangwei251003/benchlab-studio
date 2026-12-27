"""Build and read back local assembly sheets. Without --publish use an isolated folder."""
import csv,sys,tempfile
from pathlib import Path
import pymupdf as pdf
from PySide6.QtWidgets import QApplication
from PySide6.QtGui import QImage
BASE=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(BASE))
from lab.book import make_book,templates
from lab.assembly import Model,TYPES
from lab.diagram import Topology
from lab.replay import export_trace,read_run

def verify(path,steps=0):
    with pdf.open(path) as doc:
        assert doc.is_pdf and not doc.is_repaired and len(doc.get_toc())==len(doc)
        links=0
        for page in doc:
            assert abs(page.rect.width-842)<1 and abs(page.rect.height-595)<1
            assert len(page.get_text().strip())>72,(path,page.number)
            assert page.get_pixmap(matrix=pdf.Matrix(.35,.35)).width>285
            for box in page.get_text('blocks'):
                assert pdf.Rect(box[:4]) in page.rect,(page.number,box)
            entries=page.get_links()
            for link in entries:
                assert link['kind']==pdf.LINK_GOTO and 0<=link['page']<len(doc)
                assert link['from'] in page.rect and link['to'] in page.rect
            links+=len(entries)
        if steps:
            assert len(doc)==22 and '全车布线' in doc[8].get_text()
            assert all(w in doc[8].get_text() for w in ('PB5','VM','PA8','SWDIO'))
            # Validate positions of all wire links and the return links from the tables.
            target=set()
            for item in doc[8].get_links():
                k=(item['page']-10)*12+round((item['to'].y*25.4*5/72-177)/63)
                assert 0<=k<steps
                num=str(k+1).zfill(2)
                box=item['from']
                assert num in doc[8].get_textbox(box+(-1,-2,1,2)),(item,num)
                target.add(k)
            assert target==set(range(steps))
            back=[item['page'] for k in range(10,17) for item in doc[k].get_links()]
            assert back==[8]*steps
        if path.name.startswith('A4'):
            assert len(doc)==6
            for i,page in enumerate(doc):
                lengths=[a['rect'].width*25.4/72 for a in page.get_drawings() if a['rect'].height<.1]
                assert any(abs(w-100)<.01 for w in lengths),i
            for i,mm in [(4,(242,100)),(5,(194,101)),(5,(104,94))]:
                assert any(abs(d['rect'].width*25.4/72-mm[0])<.01 and abs(d['rect'].height*25.4/72-mm[1])<.01
                           for d in doc[i].get_drawings())
        print(path.parent.parent.name,path.name,len(doc),'页',links,'处内部跳转',flush=True)

def generate(tmp,publish=False):
    for code in ('001','002'):
        p=BASE/'projects'/code
        dst=(p if publish else tmp/code)/'exports'
        dst.mkdir(parents=True,exist_ok=True)
        m=Model(p)
        for v,name in TYPES.items():
            file=make_book(m,v,dst/(name+'装配图册.pdf'))
            verify(file,len(m.active(v)) if code=='002' else 0)
            if code!='002':continue
            top=Topology(m);top.v=v;top.use('harness')
            img=dst/(name+'全车布线.png')
            assert top.picture(3024).save(str(img))
            assert QImage(str(img)).width()==3024
            assert not top.grab().isNull()
            assert set(i for _,k,i,_ in top.hits if k=='step')==set(m.active(v))
            cost=dst/(name+'待购清单.csv')
            m.budget.export(cost,v,True)
            with cost.open(encoding='utf-8-sig',newline='') as f:rows=list(csv.reader(f))
            assert tuple(map(float,rows[-1][-2:]))==m.budget.total(v)
            assert len(rows)==2+sum(not m.budget.stock(r) for r in m.budget.rows(v))
            print(name,'线号',len(m.active(v)),'待购行数',len(rows)-2,m.budget.total(v))
    verify(templates(dst/'A4原尺寸放样模板.pdf'))
    if not (p/'build/simulation.json').exists():
        import shutil
        from lab.workspace import Workspace
        target=tmp/'replay'
        shutil.copytree(p,target,ignore=shutil.ignore_patterns('views','build','exports','*.log','chat*'))
        Workspace(target).agv_check()
        p=target
    d=read_run(p)
    path=export_trace(d,dst/'完整试车记录.csv')
    with path.open(encoding='utf-8-sig',newline='') as f:rows=list(csv.reader(f))
    assert len(rows)==1+d['heartbeats'] and all(len(r)==len(rows[0]) for r in rows)
    print('全程回放',len(rows)-1,'帧，最后状态',rows[-1][1],rows[-1][2])
    print('PDF / PNG / CSV PASS',flush=True)

if __name__=='__main__':
    app=QApplication([])
    (BASE/'.check').mkdir(exist_ok=True)
    with tempfile.TemporaryDirectory(dir=BASE/'.check') as tmp:
        generate(Path(tmp),'--publish' in sys.argv)
