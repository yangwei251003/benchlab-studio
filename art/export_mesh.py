"""Executed from Blender by studio.py -- 002 bb mesh 0 or 002 pcb mesh 0.
Only vertex/material attributes are stored. No pickles, drivers or scripts load in Qt.
"""
import numpy as np
import collections

part('rack')
for sign in (-1,1):
    for x in (-64,64):
        box((x,sign*113,48),(11,12,96),aqua,1.1)
        box((x,sign*113,4),(25,30,8),ink,1.2)
        for side in (-1,1):bolt(x+side*9,sign*113,8,1.3)
        box((x,sign*113,89),(14,14,13),gold,.85)
        rod((x,sign*113,69),(x,sign*88,95),2.22,steel)
    box((0,sign*101,95),(150,38,8),gold,1)
    box((0,sign*93,99.5),(150,22,1),nylon,.19)
    box((0,sign*112,44),(136,6,11),jade,.92)
    for i in range(-5,6):box((12*i,sign*120,95),(5,.5,7.55),ink,.08,(0,25,0))
    box((0,sign*117,57),(58,3,29),ink,1.3)
    label('DOCK',(0,sign*118.6,57),12,paper,X90 if sign<0 else (90,0,180))
part('obstacle')
box((12,0,39),(24,73,78),orange,2)
for h in (19,47):box((0,0,h),(.45,72,10),white,.17)
part('base')
box((0,0,-4.1),(1900,1100,8),gray,3)
for s in (-1,1):
    box((s*938,0,.3),(4,1080,1),jade)
    box((0,s*538,.3),(1877,4,1),jade)

def pack_scene():
    bpy.context.view_layer.update()
    deps=bpy.context.evaluated_depsgraph_get()
    result=collections.defaultdict(list)
    for obj in list(S.objects):
        if obj.type not in ('MESH','CURVE','FONT'):continue
        name=obj['part']
        if obj.type=='CURVE' and name!='filter':name='loom'
        ev=obj.evaluated_get(deps)
        m=ev.to_mesh()
        try:
            m.calc_loop_triangles()
            if not m.loop_triangles:continue
            mat=m.materials[0]
            shader=mat.node_tree.nodes['Principled BSDF'].inputs
            xyz=np.empty(len(m.vertices)*3,np.float32)
            m.vertices.foreach_get("co",xyz)
            corners=np.empty(len(m.loop_triangles)*3,np.int32)
            m.loop_triangles.foreach_get("vertices",corners)
            loops=np.empty(len(corners),np.int32)
            m.loop_triangles.foreach_get("loops",loops)
            no=np.empty(len(m.corner_normals)*3,np.float32)
            m.corner_normals.foreach_get("vector",no)
            mat4=np.array(ev.matrix_world,dtype=np.float32)
            pos=xyz.reshape(-1,3)[corners]@mat4[:3,:3].T+mat4[:3,3]
            norms=no.reshape(-1,3)[loops]@mat4[:3,:3].T
            attr=[*mat.diffuse_color[:3],shader['Metallic'].default_value,shader['Roughness'].default_value]
            out=np.empty((len(corners),11),np.float32)
            out[:,:3]=pos;out[:,3:6]=norms;out[:,6:]=attr
            result[name].append(out)
        finally:ev.to_mesh_clear()
    reduced={k:np.round(np.concatenate(v),5) for k,v in result.items()}
    print({k:len(v)//3 for k,v in reduced.items()},flush=True)
    np.savez_compressed(stem.with_suffix('.npz'),**reduced)
    print('Packed',stem,sum(len(v)//3 for v in reduced.values()),flush=True)
pack_scene()
