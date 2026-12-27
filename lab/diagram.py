"""Bundle topology, full net chart and exact hole-level instructions."""
from .canvas import *
from .assembly import mkey
class Topology(BoardCanvas):
    def __init__(self,model):
        super().__init__();self.m=model;self.v='bb';self.module='';self.net=''
        self.cw,self.ch=1180,740;self.mode='map';self.bg='#f6f9f8'
        from .visual import definition
        self.definition=definition(model)
    def use(self,key):
        self.mode=key
        self.cw=1180
        self.ch=max(730,74+math.ceil(len(self.m.by_net)/2)*43) if key=='nets' or self.m.kind=='generic' else 740
        if key=='harness':self.cw,self.ch=1680,1070
        self.fit()
    def node(self,p,key,x,y,w,h,desc='',tint=TEAL,title=''):
        if key not in self.m.modules:return
        m=self.m.modules[key]
        hi=key==self.module or self.hover==('mod',key)
        rect(p,x,y+4,w,h,'#0b092f24',12)
        a=rect(p,x,y,w,h,TEAL if hi else WHITE,12,TEAL if hi else '#ccdeda',1.7)
        if not hi:rect(p,x+9,y+10,5,h-20,tint,2)
        text(p,title or self.m.title(key,self.v),x+23,y+4,w-31,h*.49 if desc else h-8,22,WHITE if hi else INK,True,LEFT)
        if desc:text(p,desc,x+23,y+h*.49,w-31,h*.44,16,'#c2ffea' if hi else MUTE,False,LEFT)
        self.hit(a,'mod',key,m['title']+'\n'+m['role'])
    def cable(self,p,k,points,desc='',col=None,wide=3,dash=False):
        mode='net' if k in self.m.by_net else 'mod'
        hi=self.hover==(mode,k) or (mode=='net' and self.net==k) or (mode=='mod' and self.module==k)
        c=col or color(k)
        line(p,points,WHITE,wide+4)
        line(p,points,c,wide+2.4 if hi else wide,dash)
        for a,b in (points[0],points[-1]):disc(p,a,b,5,c,WHITE,1.5)
        for (x,y),(u,v) in zip(points,points[1:]):
            self.hit(QRectF(min(x,u)-5,min(y,v)-5,abs(x-u)+10,abs(y-v)+10),mode,k,desc)
        if desc:
            (x1,y1),(x2,y2)=max(zip(points,points[1:]),key=lambda pair:abs(pair[0][0]-pair[1][0]))
            x=(x1+x2)/2;y=(y1+y2)/2;w=min(abs(x1-x2)-12,max(54,len(desc)*13+18))
            if w>34:
                a=rect(p,x-w/2,y-14,w,28,c if hi else '#fbfdfc',7,c if hi else '#dae7e3',1.25)
                text(p,desc,x-w/2+3,y-14,w-6,28,17,WHITE if hi else c,True)
                self.hit(a,mode,k,desc)
    def scene(self,p):
        draw_grid(p,self.cw,self.ch)
        if self.mode=='nets':return self.net_chart(p)
        if self.mode=='harness':
            from .harness_map import draw_harness
            return draw_harness(p,self)
        if self.definition:
            from .visual import map_view
            return map_view(self,p,self.definition)
        if self.m.kind=='agv':self.agv(p)
        elif self.m.kind=='tag':self.tag(p)
        else:self.net_chart(p)
    def agv(self,p):
        N=lambda *a,**kw:self.node(p,*a,**kw)
        C=lambda *a,**kw:self.cable(p,*a,**kw)
        rect(p,12,10,1156,128,'#fff6e9',15,'#f0dec5')
        rect(p,12,590,1156,139,'#eaf1f6',15,'#d1e2e9')
        text(p,'单路供电   /   主控与执行器分支，共地回星点',33,13,780,34,17,'#995019',True,LEFT)
        text(p,'动力支路不经过信号板',780,13,359,34,17,'#995019',True,RIGHT)
        C('5V',[(223,84),(328,84)],'5 V',wide=5)
        C('5V_F',[(510,84),(663,84)],'分线',wide=5)
        C('5V_F',[(545,84),(545,164)],wide=4)
        C('STOP',[(739,117),(739,140),(659,140),(659,164)],'PB5')
        C('ACT',[(881,84),(990,84)],'切电',wide=5)
        C('ACT',[(954,84),(954,159),(1000,159),(1000,178)])
        C('ACT',[(972,84),(972,128),(1149,128),(1149,434),(1119,434)])
        N('power',33,52,190,65,'5 V  /  3 A',RED)
        N('fuse',328,52,182,65,'F1  直流保险',AMBER)
        N('stop',663,52,218,65,'A 切电   B 信号',RED)
        N('cap',990,52,150,65,'C1  470 μF',AMBER,'去耦')
        for key,y,k,sub,wire,c in [
            ('line',209,'line','QTR-MD-05A  ·  模拟','PA0 – PA4',BLUE),
            ('range',291,'RANGE','4071  ·  PWM 输入','PB8',BLUE),
            ('low',371,'LOW','常开  /  低有效','PB14','#655aba'),
            ('high',449,'HIGH','常开  /  低有效','PB15','#655aba'),
            ('weight',529,'LOAD','托盘有无货物','PB9','#655aba')]:
            C(k,[(238,y),(424,y)],wire,c,3.7)
            N(key,30,y-33,208,66,sub,c)
        C('drive',[(748,207),(923,207)],'7 路控制',TEAL,4)
        C('motorL',[(956,247),(956,284)],'',AMBER,5)
        C('motorR',[(1077,247),(1077,284)],'',AMBER,5)
        N('drive',923,178,196,69,'TB6612FNG',TEAL)
        N('motorL',845,284,132,70,'A · C2',AMBER)
        N('motorR',993,284,133,70,'B · C3',AMBER)
        C('LIFT',[(748,427),(802,427)])
        C('PWM_S',[(915,427),(969,427)])
        N('filter',802,395,113,65,'1 kΩ',AMBER,'R1')
        N('lift',969,395,150,65,'PA8 · PWM',AMBER,'升降舵机')
        C('display',[(748,525),(923,525)],'PB6 / PB7',BLUE,4)
        N('display',923,493,196,65,'SSD1306  ·  I²C',BLUE)
        C('KEY',[(274,650),(326,650),(326,571),(480,571),(480,547)],'PB11',TEAL)
        C('link',[(587,614),(587,545)],'',BLUE,3,True)
        C('UART',[(699,547),(699,571),(857,571),(857,650),(910,650)],'PA9',BLUE,3,True)
        N('key',36,615,238,71,'启动  /  暂停  /  恢复',TEAL)
        N('link',444,615,283,71,'PA13  /  PA14  /  GND',BLUE)
        N('uart',910,615,228,71,'只接 RX 与 GND',BLUE,'串口 · 选配')
        text(p,'同组信号合成线束。电源、地线、条件连接请展开「全部引脚」，断电后再操作。',35,694,1099,30,17,MUTE,False,LEFT)
        hi=self.module=='host' or self.hover==('mod','host')
        a=rect(p,424,164,324,383,'#163c40',19,TEAL2 if hi else '#143236',5 if hi else 1)
        self.hit(a,'mod','host','STM32F103C8 / CB · 主控')
        for x in (440,732):
            for n in range(17):
                disc(p,x,182+21.54*n,5.2,'#f3c472');disc(p,x,182+21.54*n,2.3,'#264443')
        text(p,'STM32',458,179,255,45,34,WHITE,True)
        text(p,'F103C8  /  CB',455,220,262,29,22,'#a8cbc1',mono=True)
        for i in range(10):
            k=554+i*7
            for s in (-1,1):
                rect(p,k,298+49*s,4,21,'#e6d6b7',1)
                rect(p,578+s*49,k-248,16,4,'#e6d6b7',1)
        rect(p,541,263,90,91,'#0c242c',6,'#728980')
        disc(p,552,275,3,'#819893')
        text(p,'ARM',549,280,74,52,23,'#e2eeea',True,mono=True)
        text(p,'5 V 输入   /   3.3 V 逻辑',454,375,263,32,19,'#d6ebe4',True)
        text(p,'循迹控制  ·  10 ms',451,409,270,30,18,'#b5d5c9')
        N('panel',456,453,261,76,'信号分配  ·  25 组网络',TEAL,TYPES[self.v]+'  /  接线区')
    def tag(self,p):
        C=lambda *a,**kw:self.cable(p,*a,**kw)
        N=lambda *a,**kw:self.node(p,*a,**kw)
        text(p,'1-Wire    /    单标签外接电源模式',38,14,910,62,33,INK,True,LEFT)
        N('power',42,122,224,87,'限流 5 V  /  USB',RED)
        N('link',41,562,224,88,'只接 SWD 与参考地',BLUE)
        N('host',41,288,225,171,'PB5 开漏  /  3.3 V',TEAL,'STM32F103')
        C('USB',[(153,209),(153,288)])
        C('link',[(153,562),(153,459)],'',BLUE,3,True)
        N('panel',431,112,285,79,'短线  ·  目标端上拉',TEAL,TYPES[self.v]+' 信号板')
        for y,net,code in [(305,'GND','GND'),(373,'DQ','PB5'),(441,'3V3','3V3')]:
            C(net,[(266,y),(947,y)],code,wide=4)
            text(p,net,769,y-40,138,30,22,color(net),True,mono=True)
        N('tag',947,260,199,216,'1 地   2 DQ   3 正',TEAL,'DS18B20+')
        C('DQ',[(423,373),(423,550)])
        C('3V3',[(493,441),(493,550)])
        C('GND',[(711,305),(711,550)])
        C('3V3',[(798,441),(798,550)])
        N('pull',347,550,234,103,'4.7 kΩ  ·  DQ 上拉',AMBER,'R1')
        N('cap',637,550,232,103,'100 nF  ·  去耦',AMBER,'C1')
        text(p,'有实心点的交叉处相连。查看全部引脚可定位每个端点。',34,677,1080,45,20,MUTE,False,LEFT)
    def net_chart(self,p):
        rows=list(self.m.by_net);half=math.ceil(len(rows)/2)
        text(p,'按网络追线   /   同名网络电气相连，点击任一行查看逐点接法',23,12,840,40,21,INK,True,LEFT)
        text(p,f'{len(rows)} 组   ·   {len(self.m.active(self.v))} 步',874,12,283,40,21,TEAL,True,RIGHT)
        for i,net in enumerate(rows):
            x=15+579*(i//half)
            h=min(95,(self.ch-75)/half)
            y=62+(i%half)*h
            wires=[self.m.lines[j] for j in self.m.by_net[net] if j in self.m.active(self.v)]
            ends=list(dict.fromkeys(self.m.display(t,self.v) for w in wires for k,t in enumerate((w['src'],w['dst'])) if not t.startswith('@') and (w.get('other',w['net']) if k else w['net'])==net))
            holes=list(dict.fromkeys(self.m.display(t,self.v) for w in wires for k,t in enumerate((w['src'],w['dst'])) if t.startswith('@') and (w.get('other',w['net']) if k else w['net'])==net))
            ends+=list(dict.fromkeys('R1' if self.m.kind=='agv' else self.m.title(w['via'],self.v) for w in wires if w.get('via')))
            parts=ends[:1]+([' · '.join(holes)] if holes else [])+ends[1:]
            msg='  ─  '.join(parts)
            hi=(self.net==net or self.hover==('net',net));c=color(net)
            a=rect(p,x,y,569,h-4,WHITE if not hi else '#e4f5ed',8,c if hi else BORDER,2 if hi else 1)
            self.hit(a,'net',net,msg)
            rect(p,x+4,y+5,76,h-14,c,6)
            text(p,net,x+7,y+4,70,h-12,18,WHITE,True,mono=True)
            if len(msg)>44 and len(ends)>=2:msg=f'{ends[0]}  ─  {ends[1]}    ·    共 {len(ends)} 个端点，点此展开'
            text(p,msg,x+92,y,464,h-4,17,INK,True,LEFT)

class AssemblyCanvas(BoardCanvas):
    """All signals are clickable in context, including normally hidden bridges."""
    def __init__(self,model):
        super().__init__();self.m=model;self.v='bb';self.selected=None;self.net=''
        self.cw,self.ch=1180,680;self.bg='#f6f9f8'
    def display(self,idx):
        self.selected=idx
        self.net=self.m.lines[idx]['net'] if idx is not None else ''
        self.update()
    def scene(self,p):
        draw_grid(p,self.cw,self.ch)
        m=self.m;i=self.selected
        w=m.lines[i] if i is not None else None
        self.locations={};self.aim=[]
        if w:self.aim=[t[1:] for t in (w['src'],w['dst']) if t.startswith('@')]
        self.used=m.relation[self.v][0]
        if w and not self.aim:return self.direct(p,w)
        if w:self.prompt(p,w)
        else:
            text(p,TYPES[self.v]+'  /  元件面',38,20,500,50,32,INK,True,LEFT)
            text(p,'点击彩色孔位查看网络与接线步骤',584,22,553,44,20,MUTE,False,RIGHT)
        if self.v=='bb':self.breadboard(p)
        else:self.pcb(p)
        if w:
            for k,port in enumerate((w['src'],w['dst'])):
                if port.startswith('@'):
                    x,y=self.locations[port[1:]]
                    c=color(w.get('other',self.net) if k else self.net)
                    if len(self.aim)==1:
                        tx=196 if k==0 else 984
                        path=QPainterPath(QPointF(tx,102))
                        gap=(17 if self.v=='bb' else 29 if m.kind=='tag' else 18)
                        near=x+(-gap if x<590 else gap)
                        path.cubicTo(tx,144,near,110,near,159);path.lineTo(near,y-19);path.lineTo(x,y)
                        p.setBrush(Qt.NoBrush);p.setPen(pen('#eaffffff',8));p.drawPath(path)
                        p.setPen(pen(c,4));p.drawPath(path)
                    disc(p,x,y,19,'#43ffffff','#ffffff',6);disc(p,x,y,17,WHITE,c,4)
                    text(p,str(k+1),x-14,y-16,28,32,22,c,True,mono=True)
            if len(self.aim)==2:
                (x,y),(u,v)=[self.locations[h] for h in self.aim]
                edge=[(x,y-18),(x,min(y,v)-36),(u,min(y,v)-36),(u,v-18)]
                line(p,edge,WHITE,9);line(p,edge,color(self.net),4)
                if w.get('via'):
                    a,b=(x+u)/2,min(y,v)-36
                    rect(p,a-40,b-16,80,32,'#fbe3b4',7,AMBER,2)
                    text(p,'R1 1k' if m.kind=='agv' else m.title(w['via'],self.v),a-34,b-13,68,26,18,INK,True)
        foot=('同列 A–E 内部相通，F–J 与上半区隔离。彩色孔可点，灰孔留空。' if self.v=='bb' else
            '元件面朝上，孔中心按板图定位。彩色环为焊盘，线条为铜走线。')
        if self.v=='pcb' and m.kind=='agv':foot='元件面朝上。焊盘 J 列号.脚序，右侧 A–E 是行位置。R1 两脚分属不同网络。'
        text(p,foot,30,615,1120,50,20,MUTE,True)
    def port(self,p,end,x,y,w,h,n,k):
        border=color(n);hi=self.hover==('mod',mkey(end))
        a=rect(p,x,y,w,h,WHITE,14,TEAL if hi else BORDER,3)
        disc(p,x+35,y+h*.5,19,border)
        text(p,str(k+1),x+17,y+h*.5-18,36,36,26,WHITE,True,mono=True)
        text(p,self.m.display(end,self.v,True),x+70,y+4,w-83,h-8,27,INK,True)
        if not end.startswith('@'):self.hit(a,'mod',mkey(end),self.m.modules[mkey(end)]['role'])
        else:self.hit(a,'net',n,n)
    def prompt(self,p,w):
        c=color(self.net)
        line(p,[(367,62),(813,62)],c,5)
        self.port(p,w['src'],20,22,365,80,self.net,0)
        self.port(p,w['dst'],795,22,365,80,w.get('other',self.net),1)
        a=rect(p,444,38,292,48,c,14)
        name=w['op']+'   '+self.net+(' / '+w['other'] if w.get('via') else '')
        text(p,name,451,40,278,44,22,WHITE,True)
        self.hit(a,'net',self.net,'展开本组接线')
    def hole(self,p,h,x,y,diam,pcb=False):
        self.locations[h]=(x,y)
        net=self.used.get(h)
        if not net and pcb:net=self.m.pin_info[self.m.pads[h]][0]
        if net:
            hot=h in self.aim or self.hover==('net',net) or net==self.net
            c=color(net)
            if pcb:disc(p,x,y,diam*.53,'#efc073','#f5e8c0',1.4)
            disc(p,x,y,diam*(.49 if hot else .41),c,WHITE if hot or pcb else '#e9eded',2.4 if hot else 1.2)
            disc(p,x,y,diam*.13,WHITE if hot else '#182f38')
            self.hit(QRectF(x-diam*.59,y-diam*.59,diam*1.18,diam*1.18),'net',net,self.m.display('@'+h,self.v,True)+' · '+net)
        elif not pcb:
            rect(p,x-diam*.25,y-diam*.25,diam*.5,diam*.5,'#bec9ce',2)
            rect(p,x-diam*.19,y-diam*.19,diam*.38,diam*.38,'#839599',1)
    def breadboard(self,p):
        cols=self.m.cols;pitch=min(34.,990/max(1,cols-1))
        w=pitch*(cols-1)+122;l=(1180-w)/2;r=l+w
        rect(p,l+2,154,w,458,'#d3e2df',16)
        rect(p,l,146,w,458,WHITE,16,'#c5d5d3',2)
        rect(p,l+1,345,w-2,47,'#e6edec',3,'#dae3e2',1)
        if cols==30:
            for y,c,mark in [(163,RED,'+'),(180,BLUE,'−'),(551,RED,'+'),(568,BLUE,'−')]:
                text(p,mark,l+13,y-12,25,24,24,c,True)
                for start in range(0,30,6):
                    x=l+61+start*pitch
                    line(p,[(x-9,y),(x+pitch*4+10,y)],c,2)
                    for j in range(5):disc(p,x+pitch*j,y,4,'#a4adb3',WHITE)
            text(p,'两侧电源轨留空',399,574,382,28,17,MUTE)
        for j,row in enumerate('ABCDEFGHIJ'):
            y=216+(j+(0 if j<5 else 2))*26.2
            for x in (l+7,r-38):text(p,row,x,y-13,30,26,21,TEAL,True,mono=True)
        for i in range(1,cols+1):
            cx=l+61+(i-1)*pitch
            mark=any(h[1:]==str(i) for h in self.aim)
            key=next((n for h,n in self.used.items() if h[1:]==str(i) and h[0]<'F'),'')
            if key:
                c=QColor(color(key));c.setAlpha(74 if mark else 33)
                rect(p,cx-pitch*.41,202,pitch*.82,132,c,8)
            if mark:rect(p,cx-12,177,24,24,TEAL,6)
            text(p,str(i),cx-pitch*.49,mark and 177 or 178,pitch*.98,24,19,WHITE if mark else TEAL,True,mono=True)
            text(p,str(i),cx-pitch*.49,519,pitch*.98,24,18,MUTE,False,mono=True)
            for j,row in enumerate('ABCDEFGHIJ'):
                y=216+(j+(0 if j<5 else 2))*26.2
                self.hole(p,row+str(i),cx,y,min(24,pitch*.8))
        if self.m.kind=='agv':
            text(p,'A–E    /    同列相通                       中间隔断                       F–J    /    本项目留空',l+14,345,w-28,47,19,MUTE,True)
        elif self.m.kind=='tag':
            text(p,'DS18B20+    /    平面印字朝向 E 排',l+14,345,w-28,47,18,INK,True)
        if self.m.kind=='agv' and len(self.aim)<2:
            x,y=self.locations['C24'];u,v=self.locations['C28']
            line(p,[(x,y),(u,v)],'#eed097',5);line(p,[(x,y),(u,v)],'#965d0b',2)
            rect(p,(x+u)/2-33,y-11,66,22,'#f7d796',5,'#b17b31')
            text(p,'R1 1k',(x+u)/2-30,y-11,60,22,15,INK,True)
    def pcb(self,p):
        m=self.m;w,h=m.pcb['size']
        scale=min(1110/w,455/h);dx=(1180-w*scale)/2;dy=371-h*scale/2
        def xy(u,v):return dx+scale*u,dy+scale*v
        rect(p,dx,dy+7,w*scale,h*scale,'#c0d3ce',13)
        rect(p,dx,dy,w*scale,h*scale,'#115747',13,'#123f38',3)
        for n,x,y,u,v in m.traces:
            hot=(self.net==n or self.hover==('net',n))
            line(p,[xy(x,y),xy(u,v)],'#f6ed9a' if hot else '#64b999',min(10,.45*scale) if hot else min(7,.36*scale))
        for s,x,y in m.pcb.get('silk',[]):
            u,v=xy(x,y)
            text(p,s,u,v-16,min(dx+w*scale-u-2,max(21,len(s)*scale*.73)),32,scale*1.24,'#eaffef',True,LEFT,True)
        for n,x,y,d,ref,i in m.contacts:
            h=m.holes[f'{ref}.{i}']
            self.hole(p,h,*xy(x,y),min(46,1.75*scale),True)
    def direct(self,p,w):
        # End-to-end connection, not routed through the interposer.
        self.prompt(p,w)
        c=color(self.net)
        for i,end in enumerate((w['src'],w['dst'])):
            key=mkey(end);module=self.m.modules[key]
            x=45+i*717;hi=self.hover==('mod',key)
            a=rect(p,x,181,373,317,WHITE,23,TEAL if hi else BORDER,3)
            self.hit(a,'mod',key,module['role'])
            rect(p,x+19,200,335,76,'#173f40',13)
            text(p,module['label'],x+31,204,311,68,29,WHITE,True)
            text(p,module['title'],x+22,289,329,48,23,INK,True)
            rect(p,x+36,351,301,94,'#f2f6f5',14)
            text(p,end.split(':',1)[1],x+52,354,269,88,33,c,True)
            for j in range(7):disc(p,x+46+46*j,475,6,'#d2dfdc')
        line(p,[(381,398),(794,398)],'#c3d1cc',18)
        line(p,[(381,398),(794,398)],c,11)
        for x in (381,794):
            disc(p,x,398,18,'#e8bd76');disc(p,x,398,11,'#314949');disc(p,x,398,7,c)
        text(p,self.net,443,268,294,61,35,c,True,mono=True)
        text(p,'直接连接',437,310,306,66,28,INK,True)
        text(p,'不经'+TYPES[self.v],433,424,314,45,24,MUTE)
        rect(p,45,541,1090,98,'#fff5df',16)
        text(p,w.get('tip','') or '检查两端丝印后，断电接线。',76,549,1022,82,23,'#805115',True,MID,False,True)
