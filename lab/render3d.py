"""Tiny offscreen OpenGL renderer. Never creates a visible GL window.
RGBA alpha is an object-ID buffer. Hits follow actual occlusion and projection.
"""
from __future__ import annotations
import math,zipfile
import numpy as np
from PySide6.QtGui import QImage
import moderngl as gl
from .scene import GROUPS,parent,road_mesh,Scene,camera,STATION

VERT="""#version 330
in vec3 pos,norm,pigment;
in vec2 surface;
uniform mat4 model,view,sun;
out vec3 N,col,shade;
out vec2 mat;
void main(){
    vec4 pt=model*vec4(pos,1.);
    gl_Position=view*pt;
    N=mat3(model)*norm;
    col=pigment;
    mat=surface;
    shade=(sun*pt).xyz*.5+.5;
}
"""
FRAG="""#version 330
in vec3 N,col,shade;
in vec2 mat;
uniform float code,chosen;
uniform vec3 eye,light;
uniform sampler2D shadow;
out vec4 color;
void main(){
    vec3 n=normalize(N);
    float facing=dot(n,eye);
    if(facing<0.)n=-n;
    float solar=dot(n,light);
    float spread=0.;
    vec2 uv=shade.xy;
    float z=shade.z-.00023-.00033*(1.-max(0.,solar));
    if(solar>0. && all(lessThan(abs(uv-.5),vec2(.498)))){
        for(int i=-1;i<=1;i++)for(int j=-1;j<=1;j++){
            float h=texture(shadow,uv+vec2(i,j)*.00069).r;
            spread+=step(h,z)*.079;
        }
    }
    vec3 fill=normalize(vec3(-.38,.61,.67));
    float visibility=1.-spread;
    float diffuse=.37+.69*max(0.,solar)*visibility+
                  .29*max(0.,dot(fill,n))+.07*n.z;
    float shine=pow(max(0.,dot(n,normalize(eye+light))),mix(64.,8.,mat.y));
    vec3 rgb=col*diffuse+(mat.x*.48+.077)*shine*visibility;
    float edge=pow(1.-abs(facing),3.);
    rgb+=edge*(vec3(.057,.08,.09)+mat.x*.15);
    rgb=mix(rgb,rgb*.84+vec3(.002,.245,.165)+edge*vec3(.005,.56,.28),chosen);
    color=vec4(pow(clamp(rgb,0.,1.),vec3(1./2.2)),code);
}
"""
DEPTH="""#version 330
in vec3 pos;
uniform mat4 model,view;
void main(){gl_Position=view*model*vec4(pos,1.);}
"""
def data(m):return m.T.astype('f4').tobytes()
class Renderer:
    def __init__(self,path):
        self.ctx=None;self.frame=None;self.ids=None;self.shadow_key=None
        try:
            # Mesh archives are static local design illustrations. Cap decoded size
            # and prohibit object arrays, extra files and non-finite coordinates.
            with zipfile.ZipFile(path) as z:
                if (sum(q.file_size for q in z.infolist())>120_000_000 or
                    set(z.namelist())!={k+'.npy' for k in GROUPS if k!='road'}):raise ValueError('模型文件不完整')
            self.ctx=c=gl.create_standalone_context(require=330)
            c.enable(gl.DEPTH_TEST)
            self.shader=s=c.program(vertex_shader=VERT,fragment_shader=FRAG)
            self.depth=d=c.program(vertex_shader=DEPTH,fragment_shader='#version 330\nvoid main(){}')
            self.zmap=c.depth_texture((1536,1536));self.zmap.compare_func=''
            self.zmap.repeat_x=self.zmap.repeat_y=False;self.zmap.filter=gl.NEAREST,gl.NEAREST
            self.sunbuf=c.framebuffer(depth_attachment=self.zmap)
            self.bounds={};self.vao={};self.triangles=0
            with np.load(path,allow_pickle=False) as t:
                for k in GROUPS:
                    a=road_mesh() if k=='road' else t[k]
                    if (a.dtype!=np.dtype('float32') or a.ndim!=2 or a.shape[1]!=11 or len(a)%3 or not len(a)
                         or not np.isfinite(a).all()):raise ValueError('三维网格数据异常')
                    lo=a[:,:3].min(axis=0);hi=a[:,:3].max(axis=0)
                    self.triangles+=len(a)//3
                    self.bounds[k]=np.array([[x,y,z,1] for x in (lo[0],hi[0]) for y in (lo[1],hi[1]) for z in (lo[2],hi[2])],np.float32).T
                    buf=c.buffer(a.tobytes())
                    self.vao[k]=(c.vertex_array(s,[(buf,'3f 3f 3f 2f','pos','norm','pigment','surface')]),
                                 c.vertex_array(d,[(buf,'3f 32x','pos')]),buf)
            self.size=None;self.projection=None
        except BaseException:
            self.close()
            raise
    def close(self):
        if self.ctx:
            self.ctx.release();self.ctx=None
    def reshape(self,size):
        if self.size==size:return
        if self.frame:
            self.frame.release();self.color.release();self.z.release()
        self.color=self.ctx.texture(size,4)
        self.z=self.ctx.depth_renderbuffer(size)
        self.frame=self.ctx.framebuffer(self.color,self.z)
        self.size=size
    def project(self,x,y,z,w,h):
        p=self.projection@np.array([x,y,z,1.])
        return (p[0]+1)*w/2,(1-p[1])*h/2
    def pose(self,scene,ms,angle,tilt,aspect,zoom,pan):
        if scene.mode=='warehouse':
            center=[820,-465,26]
            _,_,right,up=camera(center,angle,tilt,1,aspect)
            extent=np.array([1900,1100,300])
            v=max(1260,1.08*abs(right)@extent/aspect,1.05*abs(up)@extent)
        elif scene.mode=='follow':
            center=(scene.car@np.array([0,0,70,1]))[:3]
            v=max(351,535/aspect)
        elif scene.only and scene.select:
            focus=[m@self.bounds[k] for k,l in ms.items() for m in l]
            if not focus:raise ValueError('所选部件被隐藏')
            points=np.concatenate(focus,axis=1)[:3,:]
            lo,hi=points.min(axis=1),points.max(axis=1)
            center=(lo+hi)*.5
            v=max(17,float(np.linalg.norm(hi-lo))*1.15)*max(1,1/aspect)
        else:
            e=scene.explosion
            center=[0,0,(72 if 'pallet' in ms else 56)+e*48]
            v=max(272+240*e,(358+205*e)/aspect)
        span=v/zoom
        self.scale=span
        _,_,right,up=camera(center,angle,tilt,span,aspect)
        adj=center+(-pan[0]*right+pan[1]*up)*span
        return camera(adj,angle,tilt,span,aspect)
    def paint(self,scene,width,height,angle=-54,tilt=27,zoom=1,pan=(0,0),ss=1.4):
        w,h=max(32,round(width*ss)),max(32,round(height*ss))
        if w>3300 or h>2400:
            f=min(3300/w,2400/h);w,h=max(32,int(w*f)),max(32,int(h*f))
        self.reshape((w,h))
        ms=scene.matrices()
        # Inspect the undercarriage without the opaque floor blocking the view.
        if tilt<0:
            ms.pop('base',None);ms.pop('road',None)
        q,eye,_,_=self.pose(scene,ms,angle,tilt,w/h,zoom,pan)
        self.projection=q
        shadow_key=(scene.mode,scene.frame,scene.lift,scene.explosion,scene.only,scene.select if scene.only else None,tuple(ms.keys()))
        if shadow_key!=self.shadow_key:
            self.sunbuf.use();self.sunbuf.clear(depth=1.)
            if scene.mode=='warehouse':center,span=(820,-465,0),2300
            elif scene.mode=='follow':center,span=scene.car[:3,3],720
            else:center,span=(0,0,77),575
            sun,light,_,_=camera(center,-49,58,span,1)
            self.shader['sun'].write(data(sun));self.shader['light'].value=tuple(light)
            self.depth['view'].write(data(sun))
            for k,poses in ms.items():
                if k in ('base','road'):continue
                for mat in poses:
                    self.depth['model'].write(data(mat))
                    self.vao[k][1].render()
            self.shadow_key=shadow_key
        self.frame.use()
        self.frame.clear(.922,.95,.949,0)
        s=self.shader;s['view'].write(data(q));s['eye'].value=tuple(eye)
        self.zmap.use(0);s['shadow'].value=0
        for k,poses in ms.items():
            s['code'].value=(1+GROUPS.index(k))/255.
            s['chosen'].value=.84 if parent(k)==scene.select and not scene.only else 0.
            for mat in poses:
                s['model'].write(data(mat))
                self.vao[k][0].render()
        pixels=bytearray(self.frame.read(components=4,alignment=1))
        a=np.frombuffer(pixels,dtype='u1').reshape(h,w,4)
        self.ids=a[::-1,:,3].copy()
        a[:,:,3]=255
        return QImage(pixels,w,h,4*w,QImage.Format_RGBX8888).flipped()
    def pick(self,x,y):
        if self.ids is None or not (0<=x<1 and 0<=y<1):return ''
        h,w=self.ids.shape
        value=int(self.ids[int(y*h),int(x*w)])
        return GROUPS[value-1] if 0<value<=len(GROUPS) else ''
