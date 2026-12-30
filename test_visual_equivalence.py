# SPDX-License-Identifier: GPL-3.0-or-later
"""Synthetic native Cycles render-equivalence smoke test for Atlas UV Copy.
Run: blender -b -t 2 --python-exit-code 9 --python test_visual_equivalence.py
"""
import bpy, math, hashlib, sys
from tempfile import TemporaryDirectory
from mathutils import Euler, Vector
from pathlib import Path
import array
sys.path.insert(0, str(Path(__file__).resolve().parent))
output_dir = TemporaryDirectory(prefix="atlas-uv-render-")
import atlas_uv_copy
bpy.ops.wm.read_factory_settings(use_empty=True)
sc=bpy.context.scene
sc.render.engine='CYCLES'
sc.cycles.device='CPU'
sc.cycles.samples=8
sc.cycles.use_denoising=False
sc.render.resolution_x=192
sc.render.resolution_y=128
sc.render.resolution_percentage=100
sc.render.image_settings.file_format='PNG'
sc.view_settings.view_transform='Standard'
sc.render.film_transparent=True
verts=[]; faces=[]
for i in range(6):
    x=(i%3)-1; y=(i//3)-.5
    start=len(verts);verts += [(x-.42,y-.42,0),(x+.42,y-.42,0),(x+.42,y+.42,0),(x-.42,y+.42,0)]
    faces.append(tuple(range(start,start+4)))
mesh=bpy.data.meshes.new('RootSyntheticCards');mesh.from_pydata(verts,[],faces);mesh.update()
obj=bpy.data.objects.new('RootSyntheticCards',mesh);sc.collection.objects.link(obj)
uv=mesh.uv_layers.new(name='SourceUV')
for p in mesh.polygons:
    for li,xy in zip(p.loop_indices,[(.07,.11),(.89,.11),(.89,.92),(.07,.92)]): uv.data[li].uv=xy
img=bpy.data.images.new('Synthetic palette atlas',width=32,height=32)
pixels=[]
for y in range(32):
    for x in range(32):
        pixels.extend([(x//4)/7,(y//4)/7,((x//4+y//4)%4)/3,1])
img.pixels.foreach_set(pixels);img.update()
params=[((.08,.10,0),(0,0,.0),(.29,.29,1)),((.71,.05,0),(0,0,math.pi/2),(.32,.31,1)),((.95,.92,0),(0,0,math.pi),(.4,.4,1))]
for i,(loc,rot,scale) in enumerate(params):
    mat=bpy.data.materials.new('SyntheticMat'+str(i));mat.use_nodes=True
    n=mat.node_tree.nodes;l=mat.node_tree.links;n.clear()
    uvn=n.new('ShaderNodeUVMap');uvn.uv_map='SourceUV'
    mp=n.new('ShaderNodeMapping');mp.vector_type='POINT';mp.inputs['Location'].default_value=loc;mp.inputs['Rotation'].default_value=rot;mp.inputs['Scale'].default_value=scale
    tex=n.new('ShaderNodeTexImage');tex.image=img;tex.interpolation='Closest';tex.extension='EXTEND'
    em=n.new('ShaderNodeBsdfPrincipled');em.inputs['Emission Strength'].default_value=1;em.inputs['Base Color'].default_value=(0,0,0,1);out=n.new('ShaderNodeOutputMaterial')
    l.new(uvn.outputs['UV'],mp.inputs['Vector']);l.new(mp.outputs['Vector'],tex.inputs['Vector']);l.new(tex.outputs['Color'],em.inputs['Emission Color']);l.new(em.outputs['BSDF'],out.inputs['Surface'])
    mesh.materials.append(mat)
for p in mesh.polygons:p.material_index=p.index%3
camdata=bpy.data.cameras.new('Camera');cam=bpy.data.objects.new('Camera',camdata);sc.collection.objects.link(cam);cam.location=(0,0,6);camdata.type='ORTHO';camdata.ortho_scale=3.2;sc.camera=cam
bpy.context.view_layer.objects.active=obj;obj.select_set(True)
def render(name):
    sc.render.filepath=str(Path(output_dir.name) / (name+".png"))
    bpy.ops.render.render(write_still=True)
    im=bpy.data.images.load(sc.render.filepath,check_existing=False)
    a=array.array('f',[0])*len(im.pixels);im.pixels.foreach_get(a);bpy.data.images.remove(im)
    return a
baseline=render('before')
source_uv=[tuple(x.uv) for x in uv.data]
source_map=[tuple((n.name,n.type) for n in mat.node_tree.nodes) for mat in mesh.materials]
source_atlas=hashlib.sha256(array.array('f',img.pixels[:]).tobytes()).hexdigest()
clone=atlas_uv_copy.make_copy(obj)
assert clone.data != mesh and len(clone.data.uv_layers)==1
assert source_uv==[tuple(x.uv) for x in uv.data]
assert source_map==[tuple((n.name,n.type) for n in mat.node_tree.nodes) for mat in mesh.materials]
assert source_atlas==hashlib.sha256(array.array('f',img.pixels[:]).tobytes()).hexdigest()
assert all(next(n for n in mat.node_tree.nodes if n.type=='TEX_IMAGE').image==img for mat in clone.data.materials)
obj.hide_render=True
after=render('after')
values=[abs(a-b) for a,b in zip(baseline,after)]
print('NATIVE_RENDER_DIFF',len(values),max(values),sum(v>1/255 for v in values),sum(values)/len(values),flush=True)
assert max(values) < 1e-6
assert sum(1 for p in range(3,len(baseline),4) if baseline[p]>0)>1000
print('SOURCE_ATLAS',hashlib.sha256(array.array('f',img.pixels[:]).tobytes()).hexdigest(),flush=True)
# Negative control: simply removing mapping nodes without baking UVs visibly fails.
for i,uv0 in enumerate(source_uv):
    clone.data.uv_layers[0].data[i].uv=uv0
clone.data.update()
negative=render("unbaked_negative")
bad=sum(abs(a-b)>1/255 for a,b in zip(baseline,negative))
print("UNBAKED_NEGATIVE_DIFF_CHANNELS",bad,flush=True)
assert bad>1000
output_dir.cleanup()
print("PASS native synthetic render equivalence and unbaked negative")

