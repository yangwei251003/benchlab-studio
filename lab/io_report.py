"""A self-contained, read-only offline demonstration for any verified open instrument."""
from __future__ import annotations
import json
from pathlib import Path
from .fsops import move_new

from .assembly import Model, TYPES
from .config import BASE
from .evidence import check
from .hardware import stamp
from .io_plan import confirm_io
from .workspace import read_json


def picture(view):
    from PySide6.QtGui import QImage,QPainter
    from PySide6.QtCore import Qt,QBuffer,QIODevice
    from .canvas import init_painter
    image=QImage(2*view.cw,2*view.ch,QImage.Format_RGB32)
    image.fill(Qt.white)
    painter=QPainter(image)
    try:
        painter.scale(2,2);init_painter(painter)
        view.hits=[];view.scene(painter)
    finally:painter.end()
    hits=[]
    for box,kind,key,_ in view.hits:
        if kind not in ("mod","net"):continue
        entry=[kind,key,*[round(100*val/dim,3) for val,dim in zip(
                    (box.left(),box.top(),box.width(),box.height()),(view.cw,view.ch,view.cw,view.ch))]]
        # A cable label and the line behind it are one interactive region. They must
        # not compete for pointer focus in the exported accessible document.
        if kind=="net" and view.__class__.__name__=="Topology":
            for old in hits:
                if old[:2]!=entry[:2]:continue
                if (entry[2]<=old[2]+old[4]/2<=entry[2]+entry[4] and
                    entry[3]<=old[3]+old[5]/2<=entry[3]+entry[5]):
                    right=max(old[2]+old[4],entry[2]+entry[4])
                    bottom=max(old[3]+old[5],entry[3]+entry[5])
                    old[2]=min(old[2],entry[2]);old[3]=min(old[3],entry[3])
                    old[4]=right-old[2];old[5]=bottom-old[3]
                    break
            else:hits.append(entry)
        else:hits.append(entry)
    buffer=QBuffer()
    buffer.open(QIODevice.WriteOnly)
    if not image.save(buffer,"PNG"):raise ValueError("图纸编码失败。")
    encoded=bytes(buffer.data().toBase64()).decode("ascii")
    buffer.close()
    return dict(png=encoded,hits=hits)


def views(m,v):
    from .canvas import Exterior
    from .diagram import Topology,AssemblyCanvas
    art={}
    e=Exterior(m)
    for mode in ("hero","detail"):
        e.angle=mode;e.v=v;e.load();art[mode]=picture(e)
    g=Topology(m);g.v=v;g.use("map")
    art["map"]=picture(g)
    t=AssemblyCanvas(m);t.v=v
    art["pins"]=picture(t)
    return art


def build_data(folder):
    from PySide6.QtWidgets import QApplication
    if QApplication.instance() is None:raise RuntimeError("请在工作台界面中导出带图演示。")
    folder=Path(folder).resolve()
    ok,note=check(folder)
    if not ok:raise ValueError(note)
    from .targets import profile
    spec=confirm_io(folder).spec
    board=profile(spec)
    m=Model(folder)
    proof=read_json(folder/"build/receipt.json")
    data=read_json(folder/"build/simulation.json")
    if data.get("kind")!="io":raise ValueError("仅适用于已通过场景验证的开放式 I/O 工程。")
    result=dict(name=read_json(folder/"project.json")["name"],spec=spec,sha=data["sha256"],summary=note,
                board=board.name,cpu=board.cpu,tool=board.tool,adc_max=board.adc_max,boundary=board.boundary,
                variants={},modules={k:{s:a[s] for s in ("label","role","pins","check")} for k,a in m.modules.items()},
                columns=data["columns"],runs=[])
    for r in data["runs"]:
        # Keep every change and exact frame count without repeating equal samples.
        events=[]
        for frame in r["frames"]:
            if not events or frame[1:]!=events[-1][1:]:events.append(frame)
        result["runs"].append(dict(name=r["name"],events=events,count=len(r["frames"]),steps=r["steps"],
                                   clock_ms=r.get("clock_ms"),checks=r["checks"],payload=r["display"]["payload"],nacks=r["display"]["nacks"],
                                   changes=r["display"].get("changes",[]),samples=r.get("samples",[])))
    for key in TYPES:
        # Use catalogue estimates only. No individual inventory, overrides or chat are exported.
        boq=[{name:row[name] for name in ("item","spec","qty","lo","hi","note")} for row in m.budget.rows(key)]
        wires=[]
        for i in m.active(key):
            wire=m.lines[i]
            wires.append(dict(desc=m.desc(i,key,True),net=wire["net"],other=wire.get("other",""),op=wire["op"],
                        tip=wire["tip"],keys=sorted(m.ends(i)),via=m.modules[wire["via"]]["label"] if wire.get("via") else ""))
        result["variants"][key]=dict(art=views(m,key),wires=wires,prices=boq)
    if not check(folder)[0] or proof!=read_json(folder/"build/receipt.json"):
        raise ValueError("导出时验证依据发生变化，请重试。")
    return result


def export_report(folder,destination=None):
    folder=Path(folder).resolve()
    data=build_data(folder)
    template=(BASE/"assets/io-report.html").read_text(encoding="utf8")
    serial=json.dumps(data,ensure_ascii=False,allow_nan=False,separators=(",",":"))
    serial=serial.replace("&",r"\u0026").replace("<",r"\u003c").replace(">",r"\u003e")
    dest=Path(destination) if destination else folder/"exports"/("离线演示-"+stamp()+".html")
    dest.parent.mkdir(exist_ok=True,parents=True)
    if dest.exists():raise FileExistsError("文件已存在，请改用新文件名。")
    temp=dest.with_suffix("."+stamp()+".tmp")
    try:
        temp.write_text(template.replace("<!--PAYLOAD-->",serial),encoding="utf8",newline="\n")
        move_new(temp,dest)
    finally:temp.unlink(missing_ok=True)
    return dest
