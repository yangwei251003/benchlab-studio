"""One sheet maps every 002 lead, including conductors that bypass the board."""
from .canvas import *
from .assembly import mkey

SHORT={'host':'主控','line':'循迹','key':'按键','display':'屏幕','drive':'驱动','filter':'串阻','weight':'载物',
       'stop':'急停','low':'下限','high':'上限','lift':'舵机','uart':'串口','range':'测距'}
def map_cell(m,v,i,h):
    w=m.lines[i]
    port='@'+h
    other=w['dst'] if w['src']==port else w['src']
    n=w['net'] if w['src']==port else w.get('other',w['net'])
    if w.get('via'):return ('R1',m.pads[h] if v=='pcb' else '1 kΩ',n)
    if other.startswith('@'):return ('地桥',m.display(other,v),n)
    slug,pin=other.split(':')
    return (SHORT.get(slug,m.title(slug,v)),pin.replace(' · ','.'),n)

def draw_harness(p,t):
    m=t.m;v=t.v
    active=m.active(v);nums={i:j+1 for j,i in enumerate(active)}
    pins={};cables=[]
    for i in active:
        w=m.lines[i]
        holes=[w[k][1:] for k in ('src','dst') if w[k].startswith('@')]
        if not holes:cables.append(i)
        for h in holes:pins[h]=i
    col_w=57;ox=46;oy=113;rh=79
    hot=t.hover[1] if t.hover and t.hover[0]=='step' else None
    def related(i):
        if hot is not None:
            h=m.lines[hot]
            return bool({m.lines[i]['net'],m.lines[i].get('other','-')} & {h['net'],h.get('other','?')})
        if t.net:return t.net in (m.lines[i]['net'],m.lines[i].get('other'))
        return False
    def attach(cell,i,hint):
        t.hit(cell,'step',i,f'第 {nums[i]} 步    '+m.desc(i,v,True)+'\n'+hint)
    text(p,TYPES[v]+'   /   全车布线',32,14,497,46,34,INK,True,LEFT)
    text(p,'每格标注外接部件和脚名。点格子或线号，定位装配步骤。',511,14,836,46,23,MUTE,False,LEFT)
    text(p,f'{len(active)} 步  ·  元件面',1336,14,310,46,24,TEAL,True,RIGHT)
    rect(p,15,71,1650,457,'#ebf1ef' if v=='bb' else '#19433d',16)
    ink=TEAL if v=='bb' else '#acebd5'
    for r,k in enumerate('ABCDE'):
        text(p,k,17,oy+r*rh,27,rh,22,ink,True,mono=True)
    for col in range(1,29):
        x=ox+(col-1)*col_w
        text(p,('J' if v=='pcb' and col!=25 else '')+str(col),x,76,col_w,32,22,ink,True,mono=True)
        holes=[(r,k+str(col)) for r,k in enumerate('ABCDE')]
        for r,h in holes:
            y=oy+r*rh
            if v=='bb':disc(p,x+col_w/2,y+rh/2,5,'#bfd1cd')
            if h not in pins and h not in m.pads:continue
            if h in m.pads:
                net=m.pin_info[m.pads[h]][0]
                see=[j for j,g in holes if j>r and g in m.pads and m.pin_info[m.pads[g]][0]==net]
                if see:
                    line(p,[(x+col_w/2,y+rh/2),(x+col_w/2,oy+(min(see)+.5)*rh)],color(net) if v=='bb' else '#78bfaa',4)
        for r,h in holes:
            y=oy+r*rh
            if h not in pins:
                if h in m.pads and v=='pcb':
                    rect(p,x+3,y+10,col_w-6,rh-20,'#36625a',6,'#6c938c',1.5)
                    text(p,'留空',x+4,y+11,col_w-8,28,17,'#cff1e8',True)
                    text(p,m.pads[h],x+4,y+36,col_w-8,26,15,WHITE,True,mono=True)
                continue
            i=pins[h];module,pin,net=map_cell(m,v,i,h)
            c=color(net);selected=related(i)
            cell=rect(p,x+2,y+3,col_w-4,rh-6,'#d5f5e9' if selected else WHITE,7,c if selected else BORDER,3 if selected else 1)
            attach(cell,i,m.lines[i]['tip'])
            rect(p,x+2,y+3,col_w-4,21,c,5)
            text(p,str(nums[i]).zfill(2),x+4,y+2,col_w-8,23,18,WHITE,True,mono=True)
            text(p,module,x+4,y+24,col_w-8,24,18,INK,True)
            text(p,pin,x+5,y+47,col_w-10,25,19,c,True,mono=pin.isascii())
    hint=('共地跳线  E7 → A15、E15 → A26。R1 横跨 C24 与 C28。第 25、29、30 列及 F–J 和电源轨留空。'
          if v=='bb' else '地桥已走铜。格子按行列定位，实际焊盘编号点开查看。R1 横跨 C24 与 C28，25 列无焊盘。')
    text(p,hint,36,533,1600,44,22,TEAL,True,LEFT)
    text(p,'独立线束   /   绕过信号板',34,584,620,48,28,INK,True,LEFT)
    text(p,'左侧数字为步骤号。先断电，核对额定值和开关触点。',663,584,975,48,22,MUTE,False,RIGHT)
    # Groups retain the power, motors and separate debug wiring boundaries.
    pos={};counts=[0,0,0]
    for i in cables:
        w=m.lines[i]
        col=1 if w['net'] in ('A1','A2','B1','B2') else 2 if 'link' in m.ends(i) else 0
        pos[i]=(col,counts[col]);counts[col]+=1
    for i,(col,k) in pos.items():
        x=27+546*col;y=639+k*41
        w=m.lines[i];c=color(w['net']);hi=related(i)
        a=rect(p,x,y,535,38,'#d5f5e9' if hi else WHITE,7,c if hi else BORDER,2 if hi else 1)
        rect(p,x+3,y+3,43,32,c,5)
        text(p,str(nums[i]).zfill(2),x+5,y+2,39,34,20,WHITE,True,mono=True)
        text(p,m.display(w['src'],v),x+53,y,186,38,19,INK,True,RIGHT)
        line(p,[(x+246,y+19),(x+316,y+19)],c,3)
        for tx in (x+246,x+316):disc(p,tx,y+19,4,c)
        text(p,m.display(w['dst'],v),x+329,y,198,38,19,INK,True,LEFT)
        attach(a,i,w['tip'])
    rect(p,1119,821,535,224,'#fff4df',12,'#f2dcb5')
    for j,s in enumerate(['动力地各自回星点。','急停 A 切动力，B 接 PB5 和地。','ST-Link 的 3V3 输出保持悬空。','仅明确为参考输入时按需接 VTref。','串口只接 RX 和 GND，行驶前拔掉调试线。']):
        text(p,s,1138,833+40*j,499,38,20,'#845212',j==0,LEFT)
