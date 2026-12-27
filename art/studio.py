"""Original BenchLab hand-built CAD illustrations. Units are millimetres.
blender -b --factory-startup -t 6 --python art/studio.py -- 002 bb hero 24
"""
import bpy, bmesh, sys, math, json, random
from math import pi, sin, cos, radians as rad
from pathlib import Path
from mathutils import Vector, Matrix, Euler
from bpy_extras.object_utils import world_to_camera_view
ROOT=Path(__file__).resolve().parent.parent
args=sys.argv[sys.argv.index('--')+1:]
code,variant,angle,n=args[:4]
n=int(n);bb=variant=='bb'
inside=angle in ('detail','under')
project=ROOT/'projects'/code
out=project/'views';out.mkdir(exist_ok=True)
stem=out/(variant+'-'+angle)
random.seed(401)
bpy.ops.wm.read_factory_settings(use_empty=True)
S=bpy.context.scene
# Omit the local source filename from the render metadata.
if hasattr(S.render,'use_stamp_filename'):S.render.use_stamp_filename=False
S.unit_settings.system='METRIC';S.unit_settings.scale_length=0.001
S.render.engine='CYCLES';S.cycles.samples=n
S.cycles.max_bounces=5;S.cycles.diffuse_bounces=2;S.cycles.glossy_bounces=3
S.cycles.use_denoising=True
W=1792 if n>6 else 896;H=int(W*0.67)
S.render.resolution_x=W;S.render.resolution_y=H;S.render.resolution_percentage=100
S.render.image_settings.file_format='PNG'
S.view_settings.view_transform='AgX'
S.view_settings.look='AgX - Medium High Contrast'
S.world=bpy.data.worlds.new('Softbox')
S.world.use_nodes=True
S.world.node_tree.nodes['Background'].inputs[0].default_value=(.87,.93,1,1)
S.world.node_tree.nodes['Background'].inputs[1].default_value=.48
def linear(c):
    return tuple(((int(c[i:i+2],16)/255+.055)/1.055)**2.4 for i in (0,2,4))+(1.,)
def material(name,c,m=0,r=.4,em=0):
    t=bpy.data.materials.new(name)
    col=t.diffuse_color=linear(c);t.use_nodes=True
    b=t.node_tree.nodes['Principled BSDF'].inputs
    b['Base Color'].default_value=col;b['Metallic'].default_value=m;b['Roughness'].default_value=r
    if em:b['Emission Color'].default_value=col;b['Emission Strength'].default_value=em
    return t
ink=material('Graphite enamel','172532',.23,.34)
soft=material('Elastomer','1b2128',.03,.62)
nylon=material('Nylon','252f37',.05,.36)
black=material('Black epoxy','0c1014',.01,.34)
light=material('Cold aluminium','c8d2d8',.8,.22)
steel=material('Gunmetal','5e7284',.81,.23)
brass=material('Gold','e6ab51',.72,.25)
gold=material('Amber powder coat','feb127',.12,.32)
yellow=material('Lift','ffca29',.05,.34)
paper=material('Paper','f7f7eb',0,.65)
white=material('ABS','efeee7',.04,.32)
gray=material('Frame','d8dcdc',.1,.45)
cream=material('Adhesive','d5af79',.01,.28)
kraft=material('Kraft','b67c43',0,.78)
brown=material('Paper edge','774b26',0,.75)
blue=material('Blue pill','0057b0',.03,.35)
purple=material('Motor shield','604194',.1,.31)
jade=material('Green soldermask','04705a',.15,.24)
aqua=material('Conformal coat','047976',.15,.29)
trace=material('Copper trace','389b74',.35,.36)
orange=material('Orange','f2722a',0,.4)
red=material('Stop','d82226',.07,.30)
green=material('LED','38fbb6',.05,.21,2)
azure=material('Display','6defff',.10,.21,2.1)
glass=material('Smoked lens','081724',.35,.13)
deep=material('Socket','354151',.04,.48)
floor=material('Sweep','e2eae9',0,.72)
cables=[red,nylon,blue,gold,orange,aqua,purple,white]
group='Assembly';anchors={};cache={}
def part(name,point=None):
    global group
    group=name
    if point:anchors[name]=tuple(point)
def place(data,loc,rot=(0,0,0),label=None):
    o=bpy.data.objects.new(label or group,data)
    if angle=='mesh':o['part']=group
    S.collection.objects.link(o);o.location=loc
    if isinstance(rot,tuple):o.rotation_euler=tuple(rad(a) for a in rot)
    else:o.rotation_euler=rot.to_euler()
    return o
def mesh(key,mat,setup):
    k=(key,mat.name)
    if k in cache:return cache[k]
    m=bpy.data.meshes.new(group)
    b=bmesh.new();setup(b);b.to_mesh(m);b.free();m.materials.append(mat)
    cache[k]=m;return m
def bevel(obj,w,segments=3):
    if w>0:
        bv=obj.modifiers.new('Soft edges','BEVEL');bv.width=w;bv.segments=segments
        bv.harden_normals=True
        wn=obj.modifiers.new('Weighted normals','WEIGHTED_NORMAL')
    return obj
def box(loc,dim,mat,b=0,rot=(0,0,0)):
    def setup(bm):
        bmesh.ops.create_cube(bm,size=1,matrix=Matrix.Diagonal((*dim,1)))
    o=place(mesh(('box',dim),mat,setup),loc,rot)
    return bevel(o,min(b,min(dim)*.49))
def cyl(loc,r,d,mat,b=0,rot=(0,0,0),seg=32):
    def setup(bm):
        bmesh.ops.create_cone(bm,cap_ends=True,cap_tris=False,segments=seg,radius1=r,radius2=r,depth=d)
        for f in bm.faces: f.smooth=abs(f.normal.z)<.2
    o=place(mesh(('round',r,d,seg),mat,setup),loc,rot)
    return bevel(o,min(b,d*.49))
def ball(loc,r,mat):
    def setup(bm):
        bmesh.ops.create_uvsphere(bm,u_segments=28,v_segments=16,radius=r)
        for f in bm.faces:f.smooth=True
    return place(mesh(('sphere',r),mat,setup),loc)
def rod(a,b,r,mat,seg=12):
    a,b=Vector(a),Vector(b)
    return cyl((a+b)*.5,r,(a-b).length,mat,0,(a-b).to_track_quat('Z','Y'),seg)
def lead(pts,r,mat):
    c=bpy.data.curves.new('Harness','CURVE');c.dimensions='3D'
    c.bevel_depth=r;c.bevel_resolution=2;c.resolution_u=9;c.use_fill_caps=True
    spl=c.splines.new('BEZIER');spl.bezier_points.add(len(pts)-1)
    for v,pos in zip(spl.bezier_points,pts):
        v.co=pos;v.handle_left_type=v.handle_right_type='AUTO'
    c.materials.append(mat);return place(c,(0,0,0))
def label(text,pos,size,mat,rot=(0,0,0)):
    k=(text,size,mat)
    if k not in cache:
        c=bpy.data.curves.new(text,'FONT');c.body=text;c.size=size;c.space_character=1.07
        c.align_x='CENTER';c.align_y='CENTER';c.materials.append(mat);c.extrude=.015
        cache[k]=c
    return place(cache[k],pos,rot)
def bolt(x,y,z,size=1.55):
    cyl((x,y,z+.16),size*1.24,.32,steel,.15,seg=20)
    cyl((x,y,z+.67),size,1.27,light,.26,seg=18)
    cyl((x,y,z+1.31),size*.56,.08,deep,seg=6)
def resistor(a,b,bands):
    a=Vector(a);b=Vector(b);dir=(b-a).normalized()
    mid=(a+b)*.5
    for sx,sgn in ((a,-1),(b,1)):
        lead((sx-(Vector((0,0,2))),sx,mid+dir*3.1*sgn),.24,light)
    rod(mid-dir*3.1,mid+dir*3.1,1.13,gray,24)
    for c,t in zip(bands,[-2.4,-1.35,-.38,1.8]):
        rod(mid+dir*t,mid+dir*(t+.44),1.17,c,24)
Z90=(0,0,90);Y90=(0,90,0);X90=(90,0,0);FRONT=(90,0,90)
def devboard(x,y,z):
    part('host',(x,y,z+2))
    box((x,y,z),(22,53,1.7),blue,.68)
    box((x,y,z+1.69),(8.8,8.8,1.55),nylon,.36,(0,0,45))
    label('STM32',(x,y,z+2.49),1.33,light,(0,0,45))
    for i in range(4):
        a=pi/2*i+pi/4
        for j in range(12):
            pos=(x+5.1*cos(a)-(j-5.5)*.68*sin(a),y+5.1*sin(a)+(j-5.5)*.68*cos(a),z+1.2)
            box(pos,(1.6,.34,.65),light,0,(0,0,i*90+45))
    for s in (-1,1):
        box((x+s*8.9,y,z+1.72),(2.35,50.8,2),nylon,.24)
        for j in range(20):
            box((x+s*8.9,y+24.13-2.54*j,z+3.9),(.65,.65,4),brass)
            cyl((x+s*8.9,y+24.13-2.54*j,z+.86),1,.05,light,seg=12)
        for j in range(6):
            box((x+s*6.1,y+11+j*2.3,z+1.09),(2,1,.46),light,.12)
            box((x+s*6.1,y+11+j*2.3,z+1.16),(1.1,1.1,.6),brown)
    box((x,y-23,z+2.5),(7.7,6.3,3.2),light,.48)
    box((x,y-26.18,z+2.5),(6,.15,1.8),ink)
    box((x,y-9,z+2.1),(10.2,4.3,2.6),light,1.2)
    box((x,y+11,z+2.4),(5,5,3),light,.4)
    cyl((x,y+11,z+4.9),1.72,2,nylon,.27)
    for sign in [-1,1]:box((x+sign*1.4,y+18,z+3.51),(2.55,5.1,5.1),yellow,.32)
    box((x,y+24.9,z+2.3),(10.16,2.5,2.5),nylon)
    for i in range(4):box((x+2.54*(i-1.5),y+28.3,z+2.3),(.64,6,.64),brass)
    box((x+4.7,y-15,z+1.49),(1.5,2.5,1.2),green,.2)
    label('F103',(x-2,y-16,z+1),2.68,paper)
    label('SWD',(x,y+21.8,z+1),1.4,paper)
def interposer(x,y,z):
    part('panel',(x,y,z))
    agv=code=='002'
    if bb:
        w=83 if agv else 46;h=55 if agv else 36
        box((x,y,z-4),(h,w,8),white,1.45)
        box((x,y,z+.01),(4.55,w-.4,.1),gray,.03)
        cols=30 if agv else 17
        for i in range(cols):
            b=y+(i-(cols-1)/2)*2.54
            for s in (-1,1):
                for j in range(5):
                    a=x+s*(3.81+2.54*j)
                    box((a,b,z+.065),(1.46,1.46,.11),gray)
                    box((a,b,z+.13),(1.1,1.1,.05),deep)
                if agv and (i%6!=0):
                    for j in (-1,1):box((x+s*(21+1.27*j),b,z+.03),(1.1,1.1,.12),deep)
            if i%5==4 or not i:label(str(i+1),(x+16.5,b,z+.1),1.9,steel,Z90)
        if agv:
            for s in (-1,1):
                for j,c in [(-1,blue),(1,red)]:box((x+s*(21+4*j),y,z+.04),(.46,76,.1),c)
        def pt(c):
            j='ABCDE'.index(c[0])
            return (x-13.97+2.54*j,y+(int(c[1:])-(cols+1)/2)*2.54,z)
    else:
        d=json.loads((project/'board.json').read_text(encoding='utf8'))
        w,h=d['size']
        box((x,y,z-.81),(h,w,1.62),jade,.52)
        def point(u,v):return (x+v-h/2,y+u-w/2,z)
        for k,*seg in d['tracks']:
            for a,b in zip(seg,seg[1:]):rod(point(*a),point(*b),.22,trace)
        pads={}
        for ref,(value,*pins) in d['parts'].items():
            for j,(net,u,v,r) in enumerate(pins):
                pos=point(u,v)
                pads[f'{ref}.{j+1}']=pos
                cyl(pos,.89,.17,brass,0,seg=18)
                cyl((pos[0],pos[1],z+.1),r*.5,.05,black,seg=12)
        for text,u,v in d['silk']:label(text,point(min(w-.4,u+len(text)*.32),v),1.16,paper,Z90)
        data=json.loads((project/'assembly.json').read_text(encoding='utf8'))
        def pt(c):return pads[data['pads'][c]]
    if agv:
        a,b=pt('C24'),pt('C28')
        part('filter',(*a[:2],z+3))
        resistor((*a[:2],z+1.68),(*b[:2],z+1.68),[brown,black,red,brass])
        if angle=='mesh':part('loom')
        for ca,cb in ([('E7','A15'),('E15','A26')] if bb else []):
            l,r=pt(ca),pt(cb)
            lead([l,(*l[:2],z+8),(*r[:2],z+8),r],.51,nylon)
        for idx,i in enumerate(list(range(1,15))+list(range(16,25))+[27]):
            a,b,_=pt('A'+str(i));target=46.1 if idx<13 else 28.2
            dest=-41+2.54*idx if idx<13 else -18+2.54*(idx-13)
            c=cables[(i+1)%8]
            box((a,b,z+2.09),(1.82,1.82,4.2),black,.1)
            lead([(a,b,z+4),(a-2,b,z+9+(i%4)),(target+4,dest,(56 if idx<13 else 61)+(i%3)),(target,dest,47)],.49,c)
        for i in (1,2,3,4,5,6,8,9,10,11,12,13,14,16,17,18,19,20,21,22,23,27,28):
            a,b,_=pt('E'+str(i))
            c=cables[i%len(cables)]
            box((a,b,z+1.89),(1.8,1.8,3.8),black,.15)
            lead([(a,b,z+3.6),(a+3,b,z+7+i%2),(x+16,b-4,z+4),(x+26,b-6,33)],.5,c)
        if angle=='mesh':part('panel')
        for s in (-1,1):
            for j in (-1,1):cyl((x+s*12,j*33,37),2,8,brass,.12,seg=6)
    return pt
def wheels():
    for s in (-1,1):
        part('motorL' if s>0 else 'motorR',(0,s*69,20))
        box((0,s*30.3,20),(13.6,33,12),light,1.42)
        box((0,s*42.5,20),(10.8,10.8,11.8),brass,.39)
        box((0,s*29,27),(18,17,6),ink,.8)
        for i in (-1,1):bolt(i*9,s*29,33)
        cyl((0,s*51,20),1.5,8,steel,.25,X90)
        if angle=='mesh':part('tireL' if s>0 else 'tireR')
        cyl((0,s*61,20),19.28,16.2,soft,1.7,X90,72)
        for j in range(34):
            a=2*pi*j/34
            for k in (-1,1):
                box((19.4*sin(a),s*61+k*4,20+19.4*cos(a)),(2.7,7.8,1.37),soft,.49,(0,j*360/34,k*11))
        for r,depth,off,mat in [(14.4,2,69,gold),(12,2.7,69,ink),(10.65,2.95,69,gold),(5,1.28,71,steel),(3,1.3,71.6,light),(1.48,1.55,71.9,ink)]:
            cyl((0,s*off,20),r,depth,mat,.32,X90,48)
        for j in range(6):
            a=pi*j/3
            cyl((7.83*sin(a),s*70.45,20+7.83*cos(a)),1.99,.26,nylon,.1,X90,24)
        if angle=='mesh':part('loom')
        for i,c in enumerate([red,nylon]):
            lead([(3*i-1,s*14,18),(11,s*(14+i*3),19),(26+i*2,42*s,27),(35,42*s,35),(40,38,44)],.67,c)
    part('frame')
    for x in (-92,99):
        ball((x,0,7 if x<0 else 9),7,steel)
        cyl((x,0,17),10,13,light,1.6)
        cyl((x,0,26),12,8,ink,1.3)
def controller():
    devboard(37.1,-16.87,41)
    part('drive',(37.8,30,43))
    box((38,28,41),(21,27,1.6),purple,.64)
    box((38,28,43),(7.2,8.1,2.4),nylon,.28)
    for s in (-1,1):
        for i in range(12):box((38+s*4.52,28+(i-5.5)*.635,42.2),(2,.34,.74),light)
        box((38+s*8.75,28,43),(2.3,22.85,2.45),black,.23)
        for i in range(9):box((38+s*8.75,17.82+i*2.54,45),(.56,.56,4.72),brass)
    label('6612',(38,28,44.23),2.56,light)
    label('MOTOR',(38,36,41.96),2.21,paper,Z90)
    for i in range(3):box((32+4*i,19,42.8),(2.7,1.72,1.75),brown,.18)
    part('cap',(54,41,46));cyl((54,41,41.5),4.03,15,ink,.4)
    cyl((54,41,49.1),3.84,.47,light,.12)
    for a in (0,90):box((54,41,49.36),(6,.21,.1),steel,0,(0,0,a))
    interposer(89,0,45.5 if bb else 42.5)
    part('line',(78,-14,6))
    box((78,0,7),(12,41,1.6),black,.55)
    for s in (-1,1):
        cyl((78,s*17.9,19),1.71,22,brass,.2,seg=6)
    for i in range(5):
        box((78,8*(i-2),5.62),(4.05,3.82,1.64),nylon,.39)
        cyl((78,8*(i-2),4.78),1.43,.31,glass,.14)
        lead([(81,8*(i-2),8),(86,8*(i-2),14),(90,12+5*i,24),(90,12+5*i,35)],.5,cables[4-i])
    part('range',(125.5,-2,25))
    box((119,0,26),(7,34,22),ink,1.7)
    box((123,0,25),(1.75,23,18),aqua,.7)
    box((124.6,0,26),(2.42,11,6.8),black,.48)
    for s in (-1,1):
        cyl((125.76,s*3,26),2.08,.55,glass,.14,Y90)
        cyl((124.2,s*9,26),1.3,1.3,light,.14,Y90)
    label('DIST',(124.06,0,20),1.9,paper,FRONT)
def rear():
    part('power',(-57,24,55))
    box((-61,0,44),(48,87,21),deep,4.23)
    box((-61,0,54.64),(36,68,.43),ink,.18)
    for x in (-74,-49):box((x,0,55.13),(5.4,84,1.1),nylon,.27)
    label('5V   /   3A',(-61,0,55.13),5,gray,Z90)
    for i in (-1,1):bolt(-65,i*46,33)
    part('display',(-103,15,52))
    for j in (-1,1):box((-103,15+11*j,41),(20,3,15),gold,.6)
    box((-103,15,49),(26.5,27.7,1.8),blue,.7)
    box((-103,15,50.9),(17.98,25.5,1.9),black,.88)
    box((-103,15,51.99),(15,24,.35),glass,.17)
    label('BL 02   /   ST 1',(-107.3,15,52.21),1.83,azure,Z90)
    label('PICK A',(-102,15,52.21),3.88,azure,Z90)
    for j in range(5):box((-97.78,9.23+j*2.88,52.21),(1.3,2,.13),azure if j==2 else steel)
    for s in (-1,1):
        for j in (-1,1):bolt(-103+10.8*s,15+j*11,50,.91)
    for i in range(4):lead([(-91,11+2.54*i,50),(-86,14+2.54*i,60),(-79,42,58),(-48,46-i*1.45,53),(-15,42-i*1.45,35)],.63,cables[i])
    part('key',(-102,38,47))
    cyl((-102,38,38),6.5,10,nylon,.7);cyl((-102,38,44),5.55,4,green,.74)
    part('stop',(-100,-26,78))
    box((-100,-26,42.5),(24,26,19),ink,1.5)
    cyl((-100,-26,53),17,4,yellow,.83)
    cyl((-100,-26,58),9.1,10,black,1.27)
    cyl((-100,-26,65),10,9,red,1.5)
    cyl((-100,-26,71),15.35,9.8,red,2.7)
    label('STOP',(-100,-26,76),5.93,white,Z90)
    part('fuse',(-53,-39,60))
    box((-57,-35,60),(24,10,9),nylon,2.21)
    box((-57,-35,64.2),(13.8,5.4,3.3),orange,.51)
    label('F 1',(-57,-35,65.91),3.3,white)
    for i in range(2):
        c=[red,nylon][i]
        lead([(-99,-17,52),(-91,-41+i*3,56),(-77,-35+i*3,61),(-69,-35+i*2,61)],1.09,c)
        lead([(-45,-35+i*2,61),(-32,-44+i*2,48),(-19,-43+i*3,39),(14,-43+i*3,36),(21,-27,38),(26,25+i*3,43)],1.02,c)
def lift():
    part('lift',(-4,-18.5,61))
    box((-4,0,37),(35,35,7.5),ink,.8)
    box((-4,-7,54),(23.5,13.6,26.5),deep,1.42)
    box((-4,-7,63),(31.61,15,2.31),nylon,.53)
    box((-4,-14.08,53), (19,.3,10.2),gold,.1)
    label('MG90S',(-4,-14.3,53.6),3.6,black,X90)
    for s in (-1,1):
        cyl((-4+s*13.42,-7,50),2,25,brass,.23,seg=6)
        bolt(-4+s*13.42,-7,64.6,1.21)
    # A crank with horizontal sliding pin in a vertical carriage.
    box((-4,4,60),(16,9,16),deep,.62)
    cyl((-4,10,60),5,7,light,.46,X90)
    if angle=='mesh':part('crank')
    rod((-4,14,60),(7.53,14,66),2.6,white,24)
    cyl((7.53,19,66),1.52,11,brass,.06,X90)
    if angle=='mesh':part('carriage')
    for z in (62.73,69.27):box((6,19,z),(23,4,3),gold,.8)
    box((6,19,86.4),(7,5,34.1),light,.56)
    if angle=='mesh':part('loom')
    for i,c in enumerate((brown,red,orange)):
        lead([(-4,-7,43),(-6,-22,43),(16,-38+i*2,40),(19,-21,43),(23,-10,43)],.68,c)
    for k,s in enumerate((-1,1)):
        part('low' if k==0 else 'high',(s*19,-25,57+11*k))
        box((s*19,-25,57+11*k),(10,5,6),nylon,.49)
        rod((s*22,-25,61+11*k),(s*16,-25,63+11*k),.56,light)
        box((s*19,-28,49+6*k),(5,1,29+8*k),light,.32)
    for x in (-29,22):
        for y in (-39,39):
            part('lift')
            cyl((x,y,39),5,12,steel,.36,seg=18)
            cyl((x,y,64),3,48,light,.58)
            if angle=='mesh':part('carriage')
            cyl((x,y,90),4.8,26,brass,.66)
    part('weight',(0,-5,106))
    if angle=='mesh':
        box((1,-16,94),(17,6,7),nylon,.75)
        box((1,-16,98.9),(20,2,2.6),steel,.25)
        rod((-6,-16,97),(5,-16,104.6),.55,light)
        cyl((5,-16,104.6),1.52,3.7,steel,.2,X90)
    if inside:
        box((0,-5,84),(18,7,7),nylon,.47)
        rod((-7,-5,88),(7,-5,91),.7,light)
        cyl((7,-5,92),2,3.7,steel,.13,X90)
        return
    part('lift',(41,-48,103))
    if angle=='mesh':
        part('platform')
        # Leave the low-force contact an opening.
        for y,d in [(-36,32),(20,64)]:box((0,y,102.2),(94,d,6),gold,1)
        for x in (-29,29):box((x,-16,102.2),(36,8,6),gold,.55)
    else:box((0,0,102),(94,104,6),gold,2.54)
    for j in (-1,1):
        box((0,j*50,105.28),(88,3.1,1.0),black,.32)
        for i in range(-3,4):box((i*12,j*52.12,102),(5.9,.25,5.5),ink,.08,(0,22,0))
        for i in (-1,1):bolt(i*39,j*43,104 if angle=='mesh' else 105)
    part('pallet',(0,-36,165))
    box((0,0,108),(101,194,4),deep,1.6)
    for j in (-1,1):
        box((0,88*j,110.7),(93,11,1.44),steel,.57)
        box((0,73*j,110.35),(91,8,.82),gold,.27)
        for i in range(-3,4):box((i*12,j*73,110.84),(6,7,.22),ink,.06,(0,0,-24))
        for i in (-1,1):bolt(i*41,j*89,111.35,1.15)
    box((0,0,138),(84,104,56),kraft,1.27)
    for d in (-1,1):
        box((42*d,0,138),(.34,103,54.33),kraft,.14)
        box((0,52*d,138),(17,.55,55),cream,.15)
        box((0,d*25.95,166),(83.3,51.6,.48),kraft,.19)
    box((0,0,166.34),(17,103.88,.43),cream,.19)
    box((0,0,166.59),(.52,103.63,.025),brown)
    box((24,-12,166.31),(24,49,.28),paper,.12)
    label('BL / 002',(19.67,-14,166.5),4.6,black,Z90)
    for i in range(25):
        box((29,-31+i*1.52,166.48),(6,random.choice([.4,.7,1.09]),.12),black)
    box((42.23,-7,141),(.22,67,32),paper,.1)
    label('B - 02',(42.42,-13,147.3),10.69,ink,FRONT)
    for i in range(33):
        box((42.42,-36+i*1.27,134),(.11,random.choice([.27,.71,1]),9.7),black)
    label('UP',(42.25,39,147),7.38,ink,FRONT)
    for y in (35,43):
        box((42.28,y,135),(.21,1.61,13),ink)
        for j in (-1,1):rod((42.3,y,142),(42.3,y+j*3.13,137),.73,ink)
    label('02',(22,-52.12,144),14.6,ink,X90)
    label('BENCHLAB',(22,-52.12,131),3.86,ink,X90)
    for j in (-1,1):
        for i in (-1,1):box((i*41.18,j*52,137),(.31,.11,53),brown)
def agv():
    part('frame')
    box((1,0,31.5),(242,100,3),ink,1.42)
    box((0,0,29),(223,94,3),aqua,1.35)
    for s in (-1,1):
        for x in (-77,77):
            box((x,s*50.1,29),(83,3.1,11),gold,1.2)
            box((x,s*51.8,29),(60,.77,8),ink,.3)
            if s<0:label('BENCHLAB    /    02' if x>0 else 'MOBILE    LIFT', (x,-52.31,29),5.3,white,X90)
            for u in (-36,36):cyl((x+u,s*51.66,29),2.33,1.26,light,.4,X90,12)
        for x in (-114,-85,-39,45,74,114):bolt(x,s*46,33)
        box((118,34*s,26),(10,29,14),gold,2)
        box((123,34*s,26),(2.3,23,7),ink,1)
        box((124.3,34*s,26),(.84,14,2.56),yellow,.28)
    wheels();controller();rear();lift()
def shoot(cam,center,width):
    part('Stage')
    if angle!='under':box((0,0,-5.01),(3200,3100,10),floor)
    else:box((0,0,220),(3200,3100,10),floor)
    def area(key,loc,pow,size,col):
        d=bpy.data.lights.new(key,'AREA');d.energy=pow;d.shape='DISK';d.size=size;d.color=col
        o=place(d,loc);o.rotation_euler=(Vector(center)-o.location).to_track_quat('-Z','Y').to_euler()
    area('Key',(210,-320,410),1800000,333,(1,.905,.795))
    area('Fill',(-355,-181,272),970000,322,(.73,.88,1))
    area('Edge',(48,335,333),1970000,225,(.86,.98,1))
    if angle=='under':
        area('Under',(181,98,-330),2125000,275,(.86,.98,1))
        area('Under fill',(-291,164,-240),1275000,230,(1,.97,.89))
    c=bpy.data.cameras.new('Product')
    S.camera=place(c,cam);c.clip_start=.1;c.clip_end=3500
    S.camera.rotation_euler=(Vector(center)-S.camera.location).to_track_quat('-Z','Y').to_euler()
    c.type='ORTHO';c.ortho_scale=width
    bpy.context.view_layer.update()
    def uv(pt):
        v=world_to_camera_view(S,S.camera,Vector(pt))
        return [round(v.x,5),round(1-v.y,5)]
    stem.with_suffix('.json').write_text(json.dumps({k:uv(v) for k,v in anchors.items()},indent=1),encoding='utf8')
    S.render.filepath=str(stem.with_suffix('.png'))
    if n>6:bpy.ops.wm.save_as_mainfile(filepath=str(stem.with_suffix('.blend')),compress=True)
    print('Rendering',stem,flush=True)
    bpy.ops.render.render(write_still=True)
if code=='002':
    agv()
    if angle=='mesh':
        helper=ROOT/'art/export_mesh.py'
        exec(compile(helper.read_text(encoding='utf8'),str(helper),'exec'))
    elif angle=='detail':shoot((116,-277,585),(0,0,44),350)
    elif angle=='under':shoot((82,-247,-422),(0,0,22),355)
    else:shoot((335,-450,296),(1,0,77),406)
def tag():
    devboard(-27,-7,3.24)
    part('power',(-27,-41,5))
    box((-27,-40,5.45),(9,14,6),nylon,1.88)
    lead([(-27,-45,5.45),(-27,-50,4),(-35,-57,2),(-106,-55,2)],1.91,ink)
    for j in range(3):box((-27,-47.3-j*1.06,5.32),(4.8,.52,3.9),ink,.22)
    part('link',(-28,48,4))
    box((-28,49,4),(19,29,8),aqua,1.62)
    box((-28,70,3.8),(12,13,5.1),light,.67)
    for s in (-1,1):box((-28+s*2.57,71,6.36),(2.44,2.14,.16),black)
    label('SWD',(-28,49,8.1),4.5,paper)
    label('ST-LINK',(-28,56,8.1),2.7,paper)
    box((-28,35,4),(16.47,4.3,5),black,.23)
    for k,mat in enumerate((nylon,blue,orange)):
        x=-30.84+k*2.54
        lead([(x,33,5),(x,31,6),(x+.43*k,26,7),(x,23.5,5.56)],.73,mat)
        box((x,23,5.57),(2.48,3,2.51),nylon,.18)
    pt=interposer(21 if bb else 15,1,8.1 if bb else 2.2)
    for j,(hole,mat) in enumerate([('A8',black),('A9',blue),('A10',red)]):
        x,y,z=pt(hole);t=-17.1+j*2.54
        box((x,y,z+2.9),(1.99,2.3,5.68),nylon,.28)
        box((-18.18,t,10),(2.34,2.4,5.92),nylon,.26)
        lead([(x,y,z+5),(x-1,y,z+11),(-5,y-5,20+2*j),(-17.4,t,18),(-18.18,t,11)],.73,mat)
    a,b=pt('C9'),pt('C13')
    part('pull',tuple((Vector(a)+Vector(b))*.5+Vector((0,0,2))))
    resistor((*a[:2],a[2]+1.84),(*b[:2],b[2]+1.84),[yellow,purple,red,brass])
    if bb:
        a,b=pt('E10'),pt('A13')
        lead([a,(a[0]+2,a[1]+5,a[2]+3),(a[0],b[1]+4,b[2]+4),(b[0],b[1],b[2]+5),b],.45,red)
    a,b=pt('B8'),pt('B10')
    x,y,z=(Vector(a)+Vector(b))*.5
    part('cap',(x,y,z+5))
    for p in (a,b):rod(p,(*p[:2],z+4),.21,light)
    cyl((x,y,z+5.62),3.22,1.3,orange,.54,Y90 if bb else X90)
    label('104',(x+.69,y,z+5.6) if bb else (x,y-.69,z+5.6),1.76,ink,FRONT if bb else X90)
    pins=tuple(pt('D'+str(k)) for k in [8,9,10])
    x,y,z=pins[1]
    part('tag',(x,y,z+9))
    for j,p in enumerate(pins):
        q=(x,y+(j-1)*1.27,z+5) if bb else (x+(j-1)*1.27,y,z+5)
        lead([p,(*p[:2],z+2),q],.24,light)
    # Flat marking toward +x on the breadboard and toward -y on the PCB.
    cyl((x-.55 if bb else x,y if bb else y+.5,z+7.5),2.35,5,black,.2)
    box((x+.63 if bb else x,y if bb else y-.59,z+7.5),(2.48,4.62,5) if bb else (4.62,2.48,5),nylon,.33)
    for j,t in enumerate(['18B20','+ 1']):
        label(t,(x+1.907,y,z+8.47-1.64*j) if bb else (x,y-1.871,z+8.47-1.64*j),1.08,paper,FRONT if bb else X90)
    if not inside:shoot((239,-100,252),(-4,6,5),178)
    elif bb:shoot((214,-112,274),(17,2,9),70)
    else:shoot((90,-167,232),(14,0,5),49)
if code=='001':tag()
