"""A self-contained, de-identified stage replay. No chat, filenames, plans or live controls."""
from __future__ import annotations
import json
from functools import lru_cache
from math import sin
from pathlib import Path

from .config import BASE
from .fsops import move_new
from .hardware import stamp
from .team_store import ROLES, NAMES, SECTIONS, ACTIVE


def public_events(data):
    """Copy only typed, allow-listed event metadata. Never reuse arbitrary event text."""
    from .workshop_art import PHASE
    result=[]
    kinds={"update","dispatch","submit","approve","accepted","message","return","failure","run","correction",
           "publish","finish"}
    last=-1
    for row in data.get("events",[]):
        role,kind,phase,ms=[row.get(k) for k in ("role","kind","phase","ms")]
        if role not in ROLES or phase not in PHASE or kind not in kinds:continue
        if not isinstance(ms,int) or not last<=ms<=2_147_483_647 or ms<0:raise ValueError("回看时间无效。")
        last=ms
        result.append(dict(ms=ms,role=role,kind=kind,phase=phase,to=row["to"] if row.get("to") in ROLES else "",
            section=row["section"] if row.get("section") in SECTIONS else ""))
    if not result:raise ValueError("暂无可供导出的协作事件。")
    return result


def encode(w,h,draw,scale=1.25):
    from PySide6.QtCore import QBuffer, QIODevice, Qt
    from PySide6.QtGui import QImage, QPainter
    im=QImage(round(w*scale),round(h*scale),QImage.Format_ARGB32_Premultiplied)
    im.fill(Qt.transparent)
    p=QPainter(im)
    try:
        p.scale(scale,scale)
        p.setRenderHints(QPainter.Antialiasing|QPainter.TextAntialiasing)
        draw(p)
    finally:p.end()
    out=QBuffer()
    out.open(QIODevice.WriteOnly)
    media="webp"
    if not im.save(out,"WEBP",88):
        media="png"
        out.close()
        out=QBuffer();out.open(QIODevice.WriteOnly)
        if not im.save(out,"PNG"):raise ValueError("插画编码失败。")
    url="data:image/"+media+";base64,"+bytes(out.data().toBase64()).decode("ascii")
    out.close()
    return url


@lru_cache(maxsize=1)
def sprites():
    """Paint articulated poses from the same original artwork as the desktop."""
    from . import workshop_art as art
    result={}
    for k,(x,y) in art.STATIONS.items():
        def pose(phase,t,greet=0):
            def draw(p):
                p.translate(155-x,172-y)
                art.person(p,k,t,phase,greet,False,.22*sin(t*3.6))
            return encode(310,265,draw)
        frames=dict(work=[pose("working",i*.1) for i in range(16)],
                    rest=[pose("idle",i*.48) for i in range(8)],
                    done=[pose("accepted",i*.56) for i in range(8)],
                    fix=[pose("repairing",i*.1) for i in range(12)],
                    greet=[pose("working",.7,v) for v in (.18,.55,.88,1)])
        result[k]=dict(x=x,y=y,color=art.PALETTE[k][2],name=NAMES[k],role=ROLES[k],frames=frames)
    return result


def export_replay(data,dest):
    from . import workshop_art as art
    dest=Path(dest).absolute()
    if dest.resolve()!=dest or dest.suffix.lower()!=".html":raise ValueError("请选择普通的本地 HTML 文件。")
    if dest.exists():raise FileExistsError("请另选名称，以免覆盖已有文件。")
    events=public_events(data)
    payload=dict(events=events,elapsed=events[-1]["ms"],sections=SECTIONS,phases=art.PHASE,active=ACTIVE,
                 night=encode(1200,640,lambda p:art.room(p,False),scale=1.5),
                 day=encode(1200,640,lambda p:art.room(p,True),scale=1.5),station=sprites())
    template=(BASE/"assets/studio.html").read_text(encoding="utf8")
    serial=json.dumps(payload,ensure_ascii=False,allow_nan=False,separators=(",",":"))
    serial=serial.replace("&",r"\u0026").replace("<",r"\u003c").replace(">",r"\u003e")
    dest.parent.mkdir(exist_ok=True,parents=True)
    tmp=dest.with_suffix("."+stamp()+".tmp")
    try:
        tmp.write_text(template.replace("<!--STORY-->",serial),encoding="utf8",newline="\n")
        move_new(tmp,dest)
    finally:tmp.unlink(missing_ok=True)
    return dest
