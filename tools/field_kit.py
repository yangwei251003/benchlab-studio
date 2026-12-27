"""Reproducible, local field pack for the 002 reference design. No accounts or live data."""
from __future__ import annotations
import os,sys,re,tempfile,zipfile
from pathlib import Path
BASE=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(BASE))
import pymupdf as pdf
from PySide6.QtWidgets import QApplication
from PySide6.QtGui import QPageSize,QPageLayout,QPdfWriter,QTextLayout,QTextOption
from PySide6.QtCore import QMarginsF
from lab.canvas import *
from lab.assembly import Model
from lab.guide import CHECKS

P=BASE/'projects/002'
HEAD='仓储搬运机器人'
FILE='装配与现场验收手册.pdf'
def page_header(p,n,title):
    rect(p,55,50,92,46,TEAL,9)
    text(p,'%02d'%n,56,49,90,46,29,WHITE,True,mono=True)
    text(p,title,165,38,706,66,35,INK,True,LEFT)
    rect(p,854,50,141,46,'#e6f3ee',10)
    text(p,'返回目录',854,50,141,46,22,TEAL,True)
    line(p,[(55,127),(995,127)],BORDER,2)
    line(p,[(55,1390),(995,1390)],BORDER,2)
    text(p,'BenchLab   /   002    ·    '+HEAD,55,1400,515,42,19,TEAL,True,LEFT)
    text(p,'低压试验样机   /   断电改线   /   现场复核',564,1400,430,42,17,MUTE,False,RIGHT)
def paragraph(s,sz,bold,width):
    f=QFont('Microsoft YaHei UI');f.setPixelSize(sz);f.setBold(bold)
    doc=QTextLayout(s,f)
    opt=QTextOption();opt.setWrapMode(QTextOption.WrapAtWordBoundaryOrAnywhere);doc.setTextOption(opt)
    doc.beginLayout();h=0.
    while True:
        ln=doc.createLine()
        if not ln.isValid():break
        ln.setLineWidth(width);ln.setPosition(QPointF(0,h));h+=ln.height()+sz*.23
    doc.endLayout()
    return doc,h
def composition(body,size):
    y=162;items=[]
    for line0 in body.splitlines():
        line0=line0.strip()
        if not line0:continue
        bold=line0.startswith('**')
        line0=line0.replace('**','')
        m=re.match(r'^(\d+\.|-)\s+',line0)
        prefix=m[1] if m else ''
        if m:line0=line0[m.end():]
        doc,h=paragraph(line0,size,bold,884 if prefix else 932)
        items.append((y,doc,prefix,bold,h));y+=h+size*.57
    return y,items
def make(manual):
    model=Model(P)
    raw=(P/'装配与验收.md').read_text(encoding='utf-8-sig')
    sections=[s.strip().split('\n',1) for s in re.split('(?=^## )',raw,flags=re.M) if s.strip()]
    titles=[re.sub(r'^[#\d\s]+','',a) for a,b in sections]+['现场验收记录']
    assert len(titles)==12
    writer=QPdfWriter(str(manual));writer.setTitle(HEAD+' · 装配与现场验收');writer.setCreator('BenchLab')
    writer.setResolution(254)
    lay=QPageLayout(QPageSize(QPageSize.A4),QPageLayout.Portrait,QMarginsF(),QPageLayout.Millimeter)
    lay.setMode(QPageLayout.FullPageMode);writer.setPageLayout(lay)
    p=QPainter(writer);links=[]
    def start(first=False):
        if not first:
            p.restore();assert writer.newPage()
        p.save();p.scale(2,2);init_painter(p)
    try:
        start(True)
        rect(p,0,0,1050,258,'#103738')
        text(p,'BENCHLAB    /    002      •      STM32F103',55,38,838,48,25,'#9aebce',True,LEFT,True)
        text(p,HEAD,52,90,836,85,62,WHITE,True,LEFT)
        text(p,'装配与现场验收     /     面包板与 PCB 共用',56,180,867,48,26,'#d7eeea',False,LEFT)
        e=Exterior(model);e.v='bb';e.load()
        im=e.picture(1620);p.drawImage(QRectF(85,278,880,589.6),im)
        text(p,'结构设计示意     ·     固件通过软件仿真，等待真实硬件验证',54,880,942,42,22,TEAL,True)
        for i,title in enumerate(titles):
            x=55+480*(i%2);y=960+(i//2)*64
            a=rect(p,x,y,460,54,ICE,10);links.append((a,i+1))
            text(p,'%02d'%i,x+11,y,69,54,23,TEAL,True,mono=True)
            text(p,title,x+81,y,366,54,23,INK,True,LEFT)
        text(p,'点章节名跳转   /   线号对应两版图册第 9 页   /   图纸 '+model.key[:12],43,1379,965,57,19,MUTE)
        photos={7:'轨道尺寸',8:'面包板取货',9:'急停锁定',10:'电路设计'}
        for i,(_,body) in enumerate(sections):
            start();page_header(p,i,titles[i])
            for size in range(26,16,-1):
                end,items=composition(body,size)
                if end<=1372:break
            assert end<=1372,(i,end)
            print('手册',i,size,round(end))
            for y,doc,prefix,bold,h in items:
                if prefix:
                    if prefix=='-':disc(p,74,y+size*.63,5,TEAL)
                    else:
                        rect(p,56,y,38,36,TEAL,7)
                        text(p,prefix[:-1],56,y,38,36,20,WHITE,True)
                p.setPen(QColor(TEAL if bold else INK))
                doc.draw(p,QPointF(107 if prefix else 58,y))
            if i in photos and 1370-end>=170:
                img=QImage(str(BASE/f'docs/images/{photos[i]}.png'));assert not img.isNull()
                k=min((1360-end)/img.height(),931/img.width())
                w,h=img.width()*k,img.height()*k
                p.drawImage(QRectF((1050-w)/2,end+3,w,h),img)
        start();page_header(p,11,titles[-1])
        text(p,'项目版型    □ 面包板     □ PCB          日期 ___________          主控型号 ________________',53,141,948,63,23,INK,True,LEFT)
        text(p,'逐项实测后再填写。软件模拟、结构示意图与测试截图不能代替现场验收。',55,204,940,57,21,TEAL,True,LEFT)
        for i,desc in enumerate(CHECKS):
            y=280+i*75
            rect(p,55,y,940,65,ICE if i%2==0 else WHITE,9)
            rect(p,73,y+19,26,26,None,2,TEAL,2)
            text(p,str(i+1).zfill(2),104,y,69,65,21,TEAL,True,mono=True)
            text(p,desc,180,y,792,65,23,INK,False,LEFT)
        text(p,'记录停车偏差、取卸货情况、暂停与急停表现，异常时先切断动力。',54,1046,948,63,23,INK,True,LEFT)
        for i in range(3):
            y=1118+i*81
            text(p,'第 '+str(i+1)+' 趟',55,y,128,63,21,MUTE,False,LEFT)
            line(p,[(153,y+50),(990,y+50)],BORDER,2)
    finally:p.restore();p.end();del p,writer
    from lab.pdf_links import add_navigation
    def region(r):return tuple(t*72/(5*25.4) for t in (r.x(),r.y(),r.right(),r.bottom()))
    toc=[[1,HEAD,1]]+[[1,'%02d  '%i+s,i+2] for i,s in enumerate(titles)]
    pairs=[]
    for r,k in links:
        pairs.append((0,region(r),k,0))
        pairs.append((k,region(QRectF(850,43,150,59)),0,0))
    add_navigation(manual,toc,pairs)
    with pdf.open(manual) as d:
        assert len(d.get_toc())==13 and len(d[0].get_links())==12
        for i,page in enumerate(d):
            assert all(pdf.Rect(b[:4]) in page.rect for b in page.get_text('blocks'))
            if i:
                assert page.get_links()[0]['page']==0 and titles[i-1] in page.get_text()
                assert len(page.get_text())>230
            if i in (0,1,2,7,10,12):page.get_pixmap(matrix=pdf.Matrix(.91,.91)).save(str(BASE/f'.check/field{i}.png'))

def kit():
    dest=P/'exports'
    with tempfile.TemporaryDirectory(dir=BASE/'.check') as tmp:
        manual=Path(tmp)/FILE;make(manual)
        tmpzip=Path(tmp)/'仓储搬运机器人-现场资料.zip'
        files={'00 从这里开始/'+FILE:manual,'00 从这里开始/A4原尺寸放样模板.pdf':dest/'A4原尺寸放样模板.pdf'}
        for v in ('面包板','PCB'):
            for tail in ('装配图册.pdf','待购清单.csv','全车布线.png'):
                files[v+'/'+v+tail]=dest/(v+tail)
        for file in ('schematic.svg','pcb.svg','pads.csv'):
            files['PCB/信号板预览/'+file]=P/'design'/file
        files['仿真参考/完整试车记录.csv']=dest/'完整试车记录.csv'
        for file in ('全程回放','面包板分层拆解','PCB取货','升降结构','尺寸试算'):
            files['仿真参考/'+file+'.png']=BASE/f'docs/images/{file}.png'
        with zipfile.ZipFile(tmpzip,'w',compression=zipfile.ZIP_DEFLATED) as archive:
            for name,src in files.items():archive.write(src,name)
        with zipfile.ZipFile(tmpzip) as archive:
            assert not archive.testzip() and set(archive.namelist())==set(files)
            assert all(archive.read(n)==v.read_bytes() for n,v in files.items())
        os.replace(manual,dest/manual.name);os.replace(tmpzip,dest/tmpzip.name)
        print('现场资料包通过',len(files),'文件')
if __name__=='__main__':
    app=QApplication([])
    (BASE/'.check').mkdir(exist_ok=True)
    kit()
