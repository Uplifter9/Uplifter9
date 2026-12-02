"""blender -b -t 4 -P scripts/blender_scene.py -- output_directory 120 24"""
import bpy,sys,math
from pathlib import Path
from mathutils import Vector
args=sys.argv[sys.argv.index('--')+1:]; out=Path(args[0]).resolve();out.mkdir(parents=True,exist_ok=True);frames=int(args[1]) if len(args)>1 else 120;fps=int(args[2]) if len(args)>2 else 24
bpy.ops.object.select_all(action='SELECT');bpy.ops.object.delete(use_global=False)
s=bpy.context.scene;s.render.engine='CYCLES';s.cycles.samples=24;s.cycles.use_denoising=True;s.render.resolution_x=1280;s.render.resolution_y=720;s.render.resolution_percentage=100;s.render.fps=fps;s.frame_end=frames
s.world.color=(.025,.03,.06)
def mat(name,color,metal=.65):
 m=bpy.data.materials.new(name);m.use_nodes=True;n=m.node_tree.nodes.get('Principled BSDF');n.inputs['Base Color'].default_value=(*color,1);n.inputs['Metallic'].default_value=metal;n.inputs['Roughness'].default_value=.27;return m
blue=mat('Titanium Cyan',(.035,.45,.67));violet=mat('Violet Alloy',(.33,.07,.7));gold=mat('Warm Metal',(.8,.35,.08))
for i in range(5):
 bpy.ops.mesh.primitive_torus_add(major_radius=1.5+i*.28,minor_radius=.085,location=(0,0,i*.23));o=bpy.context.object;o.data.materials.append(blue if i%2 else violet);o.rotation_euler=(i*.27, i*.45,0);o.keyframe_insert('rotation_euler',frame=1);o.rotation_euler.z=math.tau*(1 if i%2 else -1);o.keyframe_insert('rotation_euler',frame=frames)
bpy.ops.mesh.primitive_ico_sphere_add(subdivisions=4,radius=.9);bpy.context.object.data.materials.append(gold)
for loc,color,power in [((4,-4,5),(.2,.7,1),1250),((-4,-1,2),(.8,.2,1),1000),((0,4,5),(1,.65,.35),1500)]:
 bpy.ops.object.light_add(type='AREA',location=loc);o=bpy.context.object;o.data.energy=power;o.data.color=color;o.data.shape='DISK';o.data.size=4;o.rotation_euler=(-o.location).to_track_quat('-Z','Y').to_euler()
bpy.ops.object.camera_add(location=(5,-8,4));cam=bpy.context.object;cam.rotation_euler=(-cam.location).to_track_quat('-Z','Y').to_euler();s.camera=cam;cam.keyframe_insert('location',frame=1);cam.keyframe_insert('rotation_euler',frame=1);cam.location=(3,-7,3);cam.rotation_euler=(-cam.location).to_track_quat('-Z','Y').to_euler();cam.keyframe_insert('location',frame=frames);cam.keyframe_insert('rotation_euler',frame=frames)
s.render.image_settings.file_format='PNG';s.render.filepath=str(out/'frame_');bpy.ops.wm.save_as_mainfile(filepath=str(out/'scene.blend'));bpy.ops.render.render(animation=True)
