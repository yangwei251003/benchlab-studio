"""Read-only mechanical visualisation of a BL2 recording, in millimetres.

Mechanical axes are x forward, y left, z up. The recorded drive uses +y down.
Wheel angles are rolling estimates from pose, not encoder readings.
"""
from __future__ import annotations
import math
import numpy as np
from .agv import STOPS,MARK,BAR,TABS,TAB_WIDTH,TAB_REACH,TRACK,LENGTH,xy_at,STAGES

# Split groups for genuine rigid-body motion; point picks map back to wiring modules.
PARENTS={'tireL':'motorL','tireR':'motorR','crank':'lift','carriage':'lift','platform':'lift',
         'rack':'pallet'}
SCENERY={'rack','base','road','obstacle'}
GROUPS=('frame','motorR','tireR','loom','motorL','tireL','host','drive','cap','panel','filter',
        'line','range','power','display','key','stop','fuse','lift','crank','carriage','low','high',
        'weight','platform','pallet','rack','obstacle','base','road')
SHIFT={'motorL':(0,18,-21),'motorR':(0,-18,-21),'tireL':(0,59,-21),'tireR':(0,-59,-21),
       'line':(0,0,-67),'range':(49,0,-20),'host':(14,-35,55),'drive':(10,30,56),'cap':(21,49,57),
       'panel':(50,0,43),'filter':(50,0,80),'power':(-33,5,24),'display':(-55,40,57),
       'fuse':(-38,-23,52),'key':(-42,69,32),'stop':(-58,-36,22),'lift':(0,0,25),
       'crank':(0,22,25),'carriage':(0,0,64),'low':(-22,-58,46),'high':(-1,-66,72),
       'weight':(0,-37,85),'platform':(0,0,110),'pallet':(0,0,158)}
def parent(g):return PARENTS.get(g,g)
def identity():return np.eye(4,dtype=np.float32)
def offset(x=0,y=0,z=0):
    q=identity();q[:3,3]=[x,y,z];return q
def rotation(angle,axis=2):
    a,b=(axis+1)%3,(axis+2)%3
    c,s=math.cos(angle),math.sin(angle)
    q=identity();q[a,a]=q[b,b]=c;q[a,b]=-s;q[b,a]=s
    return q
def pivot(x,z,angle):
    return offset(x,0,z)@rotation(angle,1)@offset(-x,0,-z)
def seat(x,y,a):return offset(x,-y,0)@rotation(-a)
STATION={name:seat(*xy_at(d)) for name,d in STOPS.items()}
MIDDLE=offset(820,-465,0)
def camera(center,azimuth,elevation,vertical,aspect):
    a,b=math.radians(azimuth),math.radians(elevation)
    eye=np.array([math.cos(a)*math.cos(b),math.sin(a)*math.cos(b),math.sin(b)],np.float32)
    right=np.array([-math.sin(a),math.cos(a),0],np.float32)
    up=np.cross(eye,right)
    q=identity()
    q[:3,:3]=np.stack((right*(2/(vertical*aspect)),up*(2/vertical),-eye/2700))
    q[:3,3]=-q[:3,:3]@center
    return q,eye,right,up

def road_mesh():
    # Centres, widths and sides use the same definitions as the sensor model.
    verts=[]
    def quad(a,b,c,d,z,col=(.009,.015,.018)):
        for x,y in (a,b,c,a,c,d):verts.append((x,y,z,0.,0.,1.,*col,0.,.84))
    prev=None
    for d in np.linspace(0,LENGTH,724):
        x,y,a=xy_at(d)
        ox,oy=math.sin(a)*TRACK/2,math.cos(a)*TRACK/2
        side=((x-ox,-y-oy),(x+ox,-y+oy))
        if prev:quad(*prev,side[1],side[0],.14)
        prev=side
    for name,d in STOPS.items():
        x,y,a=xy_at(d);sign=math.cos(a)
        def rect(dx,dy,w,h,z=.4,col=(.009,.015,.018)):
            u=x+sign*dx;v=-y-sign*dy
            quad((u-w/2,v-h/2),(u+w/2,v-h/2),(u+w/2,v+h/2),(u-w/2,v+h/2),z,col)
        rect(MARK,0,BAR,64)
        for rel,s in TABS[name]:rect(MARK+rel,s*TAB_REACH*.5,TAB_WIDTH,TAB_REACH)
        for s in (-1,1):
            rect(0,s*146,198,4,.3,(.035,.33,.255))
            for ds in (-1,1):rect(ds*97,s*134,4,26,.3,(.035,.33,.255))
    return np.array(verts,np.float32)

class Scene:
    def __init__(self,record=None):
        self.data=record
        self.mode='assembly'
        self.frame=0.
        self.explosion=0.
        self.lift=1.
        self.hidden=set()
        self.select=''
        self.only=False
        if record:
            t=record['trace']
            self.frames=record['virtual_uart']
            self.samples=np.array([r[1:5] for r in t],np.float64)
            self.samples[:,2]=np.unwrap(self.samples[:,2])
            assert len(t)==len(self.frames)
            ds=np.diff(self.samples,axis=0,prepend=self.samples[0:1])
            mid=self.samples[:,2]-ds[:,2]/2
            dist=ds[:,0]*np.cos(mid)+ds[:,1]*np.sin(mid)
            self.roll=np.cumsum(np.stack([dist+61*ds[:,2],dist-61*ds[:,2]],axis=1)/20.,axis=0)
            # Do not teleport cargo to an ideal vehicle centre during hand-off.
            self.pick=next(i for i,r in enumerate(t) if r[-1]=='lift')
            self.drop=next(i for i,r in enumerate(t) if r[-1]=='B')
            self.mount=np.linalg.inv(seat(*self.samples[self.pick,:3]))@STATION['A']
            self.dropped=seat(*self.samples[self.drop,:3])@self.mount
            self.events={}
            for i,f in enumerate(self.frames):
                self.events.setdefault('障碍停车' if f['blocked'] else STAGES[f['stage']],i)
            self.max_frame=len(t)-1
    def info(self):
        k=int(self.frame)
        f=self.frames[k]
        return f,'障碍停车' if f['blocked'] else STAGES[f['stage']]
    def matrices(self):
        d={};world=self.mode!='assembly'
        self.car=identity()
        self.z=self.lift
        self.cargo=self.lift
        spin=(0.,0.);e=0 if world else self.explosion
        if world:
            i=int(self.frame);j=min(self.max_frame,i+1);t=self.frame-i
            x,y,a,self.z=(1-t)*self.samples[i]+t*self.samples[j]
            spin=(1-t)*self.roll[i]+t*self.roll[j]
            self.car=seat(x,y,a)
            d['base']=[MIDDLE];d['rack']=[STATION['A'],STATION['B']];d['road']=[identity()]
            if self.frames[i]['distance']==130:d['obstacle']=[self.car@offset(256,0,0)]
            tray=STATION['A'] if i<self.pick else self.dropped if i>=self.drop else self.car@self.mount
            self.cargo=max(.5,self.z)
            d['pallet']=[tray@offset(0,0,12*(self.cargo-1))]
        crank=math.asin(6/13)-math.asin((self.z*12-6)/13)
        for g in GROUPS:
            if g in SCENERY or g in d:continue
            if (g in self.hidden or (g=='loom' and e>0) or
                (not world and self.only and self.select and parent(g)!=self.select)):continue
            m=identity()
            if g in ('platform','carriage','weight','pallet'):m=offset(0,0,12*(self.z-1))
            if g=='crank':m=pivot(-4,60,crank)
            if g in ('tireL','tireR'):m=pivot(0,20,spin[int(g=='tireR')])
            if e and g in SHIFT:m=offset(*(v*e for v in SHIFT[g]))@m
            d[g]=[self.car@m]
        return d
def swept_fit(data,car_width=146.,rail_gap=164.,cargo_width=194.,rail_height=100.,body_width=110.):
    """Side clearance for the nominal rigid, level envelope along the replay.

    This is a geometry sanity check, not dynamics, a dimensioned CAD assembly,
    physical bearing capacity or a guarantee of mechanical suitability.
    """
    s=Scene(data)
    # Densify for checking between the 200 ms heartbeat samples. The vehicle
    # includes the outer wheel hubs, front sensor housing and rear bumper.
    steps=np.arange(s.max_frame*10+1)*.1
    x,y,a,z=[np.interp(steps,np.arange(s.max_frame+1),col) for col in s.samples.T]
    u=np.abs(np.cos(a));v=np.abs(np.sin(a))
    # The wheel hubs are the widest section but only span 40 mm along X.
    # A single 252×146 box exaggerates tail sweep as the vehicle exits A.
    hx=u*126+v*body_width*.5;hy=u*body_width*.5+v*126
    wx=u*20+v*car_width*.5;wy=u*car_width*.5+v*20
    # The platform and cargo are only a short distance above the rails when
    # moving. Exclude stopped hand-over during the vertical movement.
    delta=np.hypot(np.diff(x,prepend=x[0]),np.diff(y,prepend=y[0]))
    high=(steps>=s.pick)&(steps<s.drop)
    mount=s.mount
    # Local X and Y of the carried pallet centre, relative to the wheel axis.
    cx=x+mount[0,3]*np.cos(a)+mount[1,3]*np.sin(a)
    cy=y+mount[0,3]*np.sin(a)-mount[1,3]*np.cos(a)
    cx=np.where(high,cx,x);cy=np.where(high,cy,y)
    ox=np.where(high,50.5*u+v*cargo_width/2,47*u+52*v)
    oy=np.where(high,50.5*v+u*cargo_width/2,47*v+52*u)
    # Dimensions relative to the paper plan's origin, x+130, y+85.
    def border(x,y,hx,hy):
        return min((x-hx+130).min(),(1770-x-hx).min(),(y-hy+85).min(),(1015-y-hy).min())
    edge=min(border(x,y,hx,hy),border(x,y,wx,wy),border(cx,cy,ox,oy))
    side=above=below=float('inf')
    for k in ('A','B'):
        ax,ay=STATION[k][0,3],-STATION[k][1,3]
        for r,b in [(hx,hy),(wx,wy)]:
            near=(np.abs(x-ax)<=r+77)&(np.abs(y-ay)<=b+120)
            side=min(side,(rail_gap/2-np.abs(y[near]-ay)-b[near]).min())
        sliding=(np.abs(cx-ax)<=ox+75)&(np.abs(cy-ay)<=oy+120)&(delta>.05)
        if (sliding & high).any():
            above=min(above,(94+12*z[sliding & high]-rail_height).min())
        if (sliding & ~high).any():
            below=min(below,(rail_height-94-12*z[sliding & ~high]).min())
    # Verify both rails will support the pallet at the end of the hand-over.
    def contact(matrix,site):
        q=np.linalg.inv(STATION[site])@matrix
        err=abs(q[1,3])+abs(q[1,0])*50.5
        overlap=min(22,cargo_width*.5*abs(q[1,1])-rail_gap/2-err)
        margin=75-abs(q[0,3])-50.5*abs(q[0,0])-cargo_width*.5*abs(q[0,1])
        return overlap,margin
    rests=[contact(st,'A' if i==0 else 'B') for i,st in enumerate((STATION['A'],s.dropped))]
    metrics={'samples':len(steps),'side_mm':side,'raised_mm':above,'lowered_mm':below,
             'support_mm':min(v[0] for v in rests),'end_mm':min(v[1] for v in rests),'border_mm':edge}
    if not all(math.isfinite(v) for v in metrics.values()):raise ValueError('缺少交接记录')
    return {k:round(float(v),2) if k!='samples' else v for k,v in metrics.items()}
