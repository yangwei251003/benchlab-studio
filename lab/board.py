"""Small through-hole boards. Coordinates in mm, component side, origin top left."""
import json, math, os, re, uuid, csv, html, shutil
from pathlib import Path
from shapely.geometry import Point,LineString,box
from shapely.ops import unary_union
from .hardware import run
def layout(d):
    w,h=d['size']
    if not (5<=w<=300 and 5<=h<=300): raise ValueError('板框应在 5–300 mm 内')
    pads=[]; tracks=[]; nets={}
    for ref,(value,*pins) in d['parts'].items():
        if not re.fullmatch('[A-Z]{1,4}[1-9][0-9]{0,3}',ref) or not 1<=len(pins)<=64: raise ValueError('位号或脚数错误 '+ref)
        for i,(net,x,y,drill) in enumerate(pins,1):
            if not 0.55<=drill<=1.2 or not re.fullmatch(r'[A-Za-z0-9_+./-]{1,26}',net): raise ValueError('孔径或网络名不合法')
            pads.append((net,x,y,drill,ref,i))
            nets.setdefault(net,[]).append(ref+'.'+str(i))
    for net,*pts in d['tracks']:
        if net not in nets or len(pts)<2: raise ValueError('检查走线网络 '+net)
        for a,b in zip(pts,pts[1:]): tracks.append((net,*a,*b))
    if not pads or len(pads)+len(tracks)>800: raise ValueError('空板或图元过多')
    outline=box(0.5,0.5,w-0.5,h-0.5)
    copper={n:[] for n in nets}
    holes=[]
    for net,x,y,drill,ref,i in pads:
        p=Point(x,y)
        if any(p.distance(o)<2.10 for o in holes): raise ValueError('焊盘过近 '+ref+'.'+str(i))
        holes.append(p)
        copper[net].append(p.buffer(.90))
    for net,x,y,u,v in tracks:
        if (x,y)==(u,v): raise ValueError('零长度线段')
        copper[net].append(LineString([(x,y),(u,v)]).buffer(.20))
    checked={}
    for n,shapes in copper.items():
        combined=unary_union(shapes)
        if not outline.covers(combined): raise ValueError('铜到板边不足 0.50 mm '+n)
        if combined.geom_type!='Polygon': raise ValueError('网络未连通 '+n)
        for other,s in checked.items():
            if combined.distance(s)<0.25: raise ValueError('短路或间距不足 0.25 mm '+n+' / '+other)
        checked[n]=combined
    return pads,tracks,nets

def easyeda(d,pads,tracks,nets):
    # JLCEDA Pro 4.1.126 doc format: TPcbPad / TPcbLine / TPcbString.
    rows=[]
    def record(kind,attrs,key=None):
        meta=dict(type=kind,ticket=len(rows)+1)
        if kind in ('META','CANVAS'): meta.update(id=kind)
        elif kind!='DOCHEAD': meta.update(id=key or '%016x'%len(rows))
        dump=lambda v:json.dumps(v,ensure_ascii=False,separators=(',',':'))
        rows.append(dump(meta)+'||'+dump(attrs)+'|')
    record('DOCHEAD',dict(docType='PCB',client='BenchLab',uuid=uuid.uuid4().hex))
    record('META',dict(board='',parent='',title='BenchLab',source='',zIndex=1))
    record('CANVAS',dict(originX=0,originY=0,unit='mm',gridXSize=100,gridYSize=100,snapXSize=5,snapYSize=5,
                         gridType='GRID',multiGridType='NONE',highlightValue=.5,layerBrightness='NORMAL'))
    for n in nets:
        record('NET',dict(netType=None,specialColor=None,retLine=True,differentialName=None,isPositiveNet=True,equalLengthGroupName=None),json.dumps(['NET',n],separators=(',',':')))
    def common(layer): return dict(groupId=0,layerId=layer,locked=False,zIndex=len(rows)+1)
    def mil(v): return round(v/0.0254,4)
    w,h=d['size']
    for n,x,y,u,v in tracks+[('',0,0,w,0),('',w,0,w,h),('',w,h,0,h),('',0,h,0,0)]:
        record('LINE',dict(**common(1 if n else 11),netName=n,startX=mil(x),startY=-mil(y),endX=mil(u),endY=-mil(v),width=mil(.4 if n else .1)))
    for net,x,y,drill,ref,i in pads:
        record('PAD',dict(**common(12),netName=net,num=ref+'.'+str(i),centerX=mil(x),centerY=-mil(y),padAngle=0,
              hole=dict(holeType='ROUND',width=mil(drill),height=mil(drill)),defaultPad=dict(padType='ELLIPSE',width=mil(1.8),height=mil(1.8)),
              specialPad=[],padOffsetX=0,padOffsetY=0,relativeAngle=0,plated=True,padType='NORMAL',topSolderExpansion=mil(.06),bottomSolderExpansion=mil(.06),
              topPasteExpansion=None,bottomPasteExpansion=None,connectMode=None,spokeSpace=None,spokeWidth=None,spokeAngle=None,padLen=0))
    for s,x,y in d.get('silk',[]):
        record('STRING',dict(**common(3),x=mil(x),y=-mil(y),text=s,fontFamily='default',fontSize=mil(1.05),strokeWidth=mil(.16),
            bold=False,italic=False,origin='LEFT_MIDDLE',angle=0,reverse=False,expansion=0,mirror=False))
    return '\n'.join(rows)+'\n'

def board_svg(d,pads,tracks):
    w,h=d['size']
    s=[f'<svg xmlns="http://www.w3.org/2000/svg" width="{w*36}" height="{h*36}" viewBox="0 0 {w} {h}"><rect width="{w}" height="{h}" rx=".35" fill="#115248"/>']
    for n,x,y,u,v in tracks:
        s.append(f'<path d="M{x} {y} L{u} {v}" stroke="#57c196" stroke-width=".4" stroke-linecap="round"/>')
    for n,x,y,r,ref,i in pads:
        s.append(f'<circle cx="{x}" cy="{y}" r=".9" fill="#e9be75"/><circle cx="{x}" cy="{y}" r="{r/2}" fill="#132d2d"/>')
    for label,x,y in d.get('silk',[]):
        s.append(f'<text x="{x}" y="{y+.38}" font-family="Consolas" font-size="1.22" fill="#f5f9ea">{html.escape(label)}</text>')
    return ''.join(s)+'</svg>'

def schematic_map(d):
    """SVG viewBox and clickable pin rectangles share the same coordinates."""
    items=list(d['parts'].items())
    cols=min(6,max(1,math.ceil(math.sqrt(len(items)*1.11))))
    pin_names=[n for _,(_, *pins) in items for n,*_ in pins]
    label_w=max(101,max(map(len,pin_names))*11+20)
    part_w=max(104,min(365,max(len(str(data[0])) for _,data in items)*16+36))
    stride=part_w+label_w+74
    heights=[64]*cols
    pieces=[];targets=[]
    for ref,(value,*pins) in items:
        col=min(range(cols),key=lambda k:heights[k])
        x=20+col*stride;y=heights[col];h=max(56,26*len(pins)+8)
        heights[col]+=h+14
        pieces.append((ref,value,pins,x,y,h))
        for i,(net,*_) in enumerate(pins,1):
            j=y+h/2+(i-.5-len(pins)/2)*26
            targets.append((net,ref+'.'+str(i),x+part_w-24,j-12,24+label_w+44,24))
    return stride*cols+20,max(heights)+9,part_w,label_w,pieces,targets

def schematic(d):
    from .assembly import color
    width,height,pw,nw,parts,targets=schematic_map(d)
    s=[f'<svg xmlns="http://www.w3.org/2000/svg" width="{width}" height="{height}" viewBox="0 0 {width} {height}"><rect width="{width}" height="{height}" fill="#f6faf9"/>']
    def put(x,y,value,sz=17,col='#1c3b39',mono=False):
        family='Consolas' if mono else 'Microsoft YaHei UI'
        s.append(f'<text x="{x}" y="{y}" fill="{col}" font-weight="bold" font-size="{sz}" font-family="{family}">{html.escape(str(value))}</text>')
    put(21,37,'网络标号原理图     /     同名网络相接',22)
    put(width-309,37,f'{len(parts)} 位号    ·    {len(targets)} 引脚    ·    {len(set(x[0] for x in targets))} 网络',18,'#097a67')
    for ref,value,pins,x,y,h in parts:
        s.append(f'<rect x="{x}" y="{y}" width="{pw}" height="{h}" rx="6" fill="white" stroke="#a7c8c4" stroke-width="1.6"/>')
        put(x+11,y+h/2-3,ref,21,'#143d35',True)
        put(x+11,y+h/2+18,value,min(16,max(8,int((pw-36)/max(1,len(str(value)))))), '#617b78')
        a=x+pw
        for i,(net,*_) in enumerate(pins,1):
            j=y+h/2+(i-.5-len(pins)/2)*26
            c=color(net)
            put(a-23,j+6,i,16,'#324c4c',True)
            s.append(f'<path d="M{a} {j} h32 l10 -10 h{nw} v20 h-{nw} l-10 -10" fill="#fff" stroke="{c}" stroke-width="1.5"/>')
            s.append(f'<circle cx="{a}" cy="{j}" r="3.6" fill="{c}"/>')
            put(a+50,j+6,net,17,c,True)
    return ''.join(s)+'</svg>'

def design(project):
    d=json.loads((project/'board.json').read_text(encoding='utf8'))
    pads,tracks,nets=layout(d)
    out=project/'design'
    out.mkdir(exist_ok=True)
    for filename,value in [('board.epcb2',easyeda(d,pads,tracks,nets)),('pcb.svg',board_svg(d,pads,tracks)),('schematic.svg',schematic(d)),('netlist.json',json.dumps(nets,indent=2))]:
        (out/filename).write_text(value,encoding='utf8',newline='\n')
    with (out/'pads.csv').open('w',newline='',encoding='utf-8-sig') as f:
        writer=csv.writer(f);writer.writerow(['网络','X mm','Y mm','孔径 mm','位号','脚号']);writer.writerows(pads)
    status=f'{len(pads)} 个焊盘  ·  {len(nets)} 组网络连通  ·  铜间距与板边初检通过'
    from .config import find_program
    exe=find_program('lceda-pro')
    (out/'format-check.json').unlink(missing_ok=True)
    if exe:
        ret=json.loads(run([exe,'format','validate','--file',(out/'board.epcb2').resolve().as_posix()]))
        summary={'ok':ret.get('ok') and ret.get('value',{}).get('ok'),'summary':ret.get('value',{}).get('summary')}
        (out/'format-check.json').write_text(json.dumps(summary,ensure_ascii=False,indent=2),encoding='utf8')
        if not ret['ok'] or not ret['value']['ok']: raise ValueError('嘉立创 EDA 源文件格式检查失败 '+str(ret.get('value',ret).get('problems',ret))[:500])
        status+='  ·  嘉立创 EDA 格式通过'
    else:status+='  ·  未安装嘉立创 EDA，未做官方格式检查'
    return status+'。待封装、完整 DRC 与实板复核'
