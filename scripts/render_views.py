"""Render a mesh from 4 directions into one contact sheet (grey clay, Workbench). For checking shapes.
blender -b -P render_views.py -- <mesh.glb|fbx|obj> <out.png>"""
import bpy, sys, math, os
from mathutils import Vector

src, out = sys.argv[sys.argv.index("--") + 1:][:2]
bpy.ops.wm.read_factory_settings(use_empty=True)
ext = os.path.splitext(src)[1].lower()
if ext in (".glb", ".gltf"):
    bpy.ops.import_scene.gltf(filepath=src)
elif ext == ".fbx":
    bpy.ops.import_scene.fbx(filepath=src)
else:
    bpy.ops.wm.obj_import(filepath=src)
shapes = {pb.custom_shape for o in bpy.context.scene.objects if o.type == "ARMATURE"
          for pb in o.pose.bones if pb.custom_shape}          # glTF import adds bone display shapes
for s in shapes:
    s.hide_render = True
meshes = [o for o in bpy.context.scene.objects if o.type == "MESH" and o not in shapes]
pts = [o.matrix_world @ Vector(c) for o in meshes for c in o.bound_box]
lo = Vector((min(p.x for p in pts), min(p.y for p in pts), min(p.z for p in pts)))
hi = Vector((max(p.x for p in pts), max(p.y for p in pts), max(p.z for p in pts)))
center, size = (lo + hi) / 2, (hi - lo)
radius = size.length / 2
print("RENDERVIEWS bounds", tuple(round(v, 3) for v in size))

scene = bpy.context.scene
scene.render.engine = "BLENDER_WORKBENCH"
scene.display.shading.light = "STUDIO"
scene.display.shading.color_type = "SINGLE"
scene.display.shading.single_color = (0.6, 0.58, 0.55)
scene.display.shading.show_cavity = True
scene.render.resolution_x, scene.render.resolution_y = 800, 600
scene.world = bpy.data.worlds.new("w")
cam = bpy.data.objects.new("cam", bpy.data.cameras.new("cam"))
scene.collection.objects.link(cam)
scene.camera = cam
cam.data.type = "ORTHO"
cam.data.ortho_scale = radius * 2.1

views = {"side": (0, -1, 0), "front": (1, 0, 0), "top": (0, 0, 1), "three_quarter": (0.7, -0.7, 0.35)}
files = []
base = os.path.splitext(out)[0]
for name, d in views.items():
    d = Vector(d).normalized()
    cam.location = center + d * radius * 4
    up = Vector((0, 1, 0)) if name == "top" else Vector((0, 0, 1))
    cam.rotation_euler = (-d).to_track_quat("-Z", "Y").to_euler() if name != "top" else (0, 0, 0)
    if name == "top":
        cam.location = center + Vector((0, 0, radius * 4))
    scene.render.filepath = base + "_" + name + ".png"
    bpy.ops.render.render(write_still=True)
    files.append(scene.render.filepath)

# contact sheet 2x2
imgs = [bpy.data.images.load(f) for f in files]
W, H = 800, 600
sheet = bpy.data.images.new("sheet", W * 2, H * 2)
px = [0.0] * (W * 2 * H * 2 * 4)
for i, im in enumerate(imgs):
    ox, oy = (i % 2) * W, (1 - i // 2) * H
    p = list(im.pixels)
    for y in range(H):
        row = p[y * W * 4:(y + 1) * W * 4]
        start = ((oy + y) * W * 2 + ox) * 4
        px[start:start + W * 4] = row
sheet.pixels = px
sheet.filepath_raw = out
sheet.file_format = "PNG"
sheet.save()
for f in files:
    os.remove(f)
print("RENDERVIEWS saved", out)
