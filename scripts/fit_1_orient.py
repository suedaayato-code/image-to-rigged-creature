"""Step 3a: take TripoSG's mesh, stand it up straight and measure it.
- head points +X (Unreal's forward), feet on Z=0, centred on the hips in Y
- scaled so the top of the head is at HEIGHT metres (the game's capsule is 1.2 m tall)
- saves <out>.blend and a side/top view with a 5 cm grid and labelled metre lines, for placing joints
blender -b -P fit_1_orient.py -- <in.glb> <out.blend> [height_m] [name] [turn_deg]
name: the species' object name (default Creature; give the same name as "Name" in <name>_fit.json; the bones become <name>Rig)
turn_deg: extra turn about the vertical axis after the automatic one, when the head does not end up at +X
(read the top view: head at -Y -> 90, head at +Y -> -90, head at -X -> 180). The automatic direction uses
only the lower 55% of the body, so big raised wings do not count as the body's length.
"""
import bpy, bmesh, sys, os, math
import numpy as np
from mathutils import Vector, Matrix

args = sys.argv[sys.argv.index("--") + 1:]
src, out = args[0], args[1]
HEIGHT = float(args[2]) if len(args) > 2 else 1.2
NAME = args[3] if len(args) > 3 else "Creature"
TURN = float(args[4]) if len(args) > 4 else 0.0

bpy.ops.wm.read_factory_settings(use_empty=True)
bpy.ops.import_scene.gltf(filepath=src)
objs = [o for o in bpy.context.scene.objects if o.type == "MESH"]
bpy.ops.object.select_all(action="DESELECT")
for o in objs:
    o.select_set(True)
bpy.context.view_layer.objects.active = objs[0]
if len(objs) > 1:
    bpy.ops.object.join()
body = bpy.context.view_layer.objects.active
body.name = NAME
for o in list(bpy.context.scene.objects):
    if o is not body:
        bpy.data.objects.remove(o)
bpy.ops.object.transform_apply(location=True, rotation=True, scale=True)
body.parent = None

v = np.array([tuple(p.co) for p in body.data.vertices])
# yaw: long axis of the body seen from above
low = v[v[:, 2] < v[:, 2].min() + 0.55 * (v[:, 2].max() - v[:, 2].min())]   # not the raised wings
xy = low[:, :2] - low[:, :2].mean(0)
w, vec = np.linalg.eigh(np.cov(xy.T))
axis = vec[:, np.argmax(w)]
yaw = math.atan2(axis[1], axis[0])
R = Matrix.Rotation(-yaw, 4, "Z")
body.data.transform(R)
v = np.array([tuple(p.co) for p in body.data.vertices])
# head end is the end whose top is higher (tail tip is low and thin)
span = v[:, 0].max() - v[:, 0].min()
front = v[v[:, 0] > v[:, 0].max() - span * 0.15]
back = v[v[:, 0] < v[:, 0].min() + span * 0.15]
if back[:, 2].max() > front[:, 2].max():
    body.data.transform(Matrix.Rotation(math.pi, 4, "Z"))
    yaw += math.pi
if TURN:
    body.data.transform(Matrix.Rotation(math.radians(TURN), 4, "Z"))
    yaw -= math.radians(TURN)
v = np.array([tuple(p.co) for p in body.data.vertices])
# floor and size
s = HEIGHT / (v[:, 2].max() - v[:, 2].min())
body.data.transform(Matrix.Scale(s, 4))
v = np.array([tuple(p.co) for p in body.data.vertices])
# feet: lowest 3 cm; centre X/Y on the feet so the capsule sits over them
feet = v[v[:, 2] < v[:, 2].min() + 0.03]
off = Vector((-feet[:, 0].mean(), -feet[:, 1].mean(), -v[:, 2].min()))
body.data.transform(Matrix.Translation(off))
body.data.update()
v = np.array([tuple(p.co) for p in body.data.vertices])
lo, hi = v.min(0), v.max(0)
print("FIT1 yaw=%.1fdeg scale=%.4f size(m) L=%.3f W=%.3f H=%.3f x[%.3f..%.3f] y[%.3f..%.3f] tris=%d" % (
    math.degrees(yaw), s, *(hi - lo), lo[0], hi[0], lo[1], hi[1], len(body.data.polygons)))

bpy.ops.wm.save_as_mainfile(filepath=out)

# ---- views with a grid, for reading joint positions ----
scene = bpy.context.scene
scene.render.engine = "BLENDER_WORKBENCH"
scene.display.shading.light = "STUDIO"
scene.display.shading.color_type = "SINGLE"
scene.display.shading.single_color = (0.62, 0.6, 0.56)
scene.display.shading.show_xray = True
scene.display.shading.xray_alpha = 0.6
scene.world = bpy.data.worlds.new("w")
scene.world.color = (1, 1, 1)


def grid(name, plane):
    """thin bars every 5 cm (thicker every 10, darkest every 50) in the given plane"""
    mesh = bpy.data.meshes.new(name)
    bm = bmesh.new()
    x0, x1 = math.floor(lo[0] * 20) / 20 - 0.1, math.ceil(hi[0] * 20) / 20 + 0.1
    if plane == "XZ":
        a0, a1 = -0.05, math.ceil(hi[2] * 20) / 20 + 0.1
    else:
        a0, a1 = math.floor(lo[1] * 20) / 20 - 0.1, math.ceil(hi[1] * 20) / 20 + 0.1
    def bar(p0, p1, t):
        d = (p1 - p0).normalized()
        n = Vector((-d.y, d.x, 0)) if plane == "XY" else Vector((-d.z, 0, d.x))
        n *= t
        vs = [bm.verts.new(p) for p in (p0 - n, p1 - n, p1 + n, p0 + n)]
        bm.faces.new(vs)
    def P(a, b):
        return Vector((a, 0.5, b)) if plane == "XZ" else Vector((a, b, -0.01))
    k = 0
    x = x0
    while x <= x1 + 1e-6:
        t = 0.0025 if round(x * 100) % 50 == 0 else (0.0012 if round(x * 100) % 10 == 0 else 0.0005)
        bar(P(x, a0), P(x, a1), t); x += 0.05
    a = a0
    while a <= a1 + 1e-6:
        t = 0.0025 if round(a * 100) % 50 == 0 else (0.0012 if round(a * 100) % 10 == 0 else 0.0005)
        bar(P(x0, a), P(x1, a), t); a += 0.05
    bm.to_mesh(mesh)
    ob = bpy.data.objects.new(name, mesh)
    scene.collection.objects.link(ob)
    return ob, (x0, x1, a0, a1)


def label(text, loc, size=0.035):
    cu = bpy.data.curves.new("t", "FONT")
    cu.body = text
    cu.size = size
    ob = bpy.data.objects.new("t", cu)
    ob.location = loc
    scene.collection.objects.link(ob)
    return ob


cam = bpy.data.objects.new("cam", bpy.data.cameras.new("cam"))
scene.collection.objects.link(cam)
scene.camera = cam
cam.data.type = "ORTHO"
base = os.path.splitext(out)[0]
for plane in ("XZ", "XY"):
    g, (x0, x1, a0, a1) = grid("grid" + plane, plane)
    labels = []
    xs = np.arange(math.ceil(x0 * 10) / 10, x1, 0.1)
    for x in xs:
        if plane == "XZ":
            l = label("%d" % round(x * 100), (x - 0.015, 0.5, a0 - 0.05)); l.rotation_euler = (math.pi / 2, 0, 0)
        else:
            l = label("%d" % round(x * 100), (x - 0.015, a0 - 0.05, -0.01))
        labels.append(l)
    for a in np.arange(math.ceil(a0 * 10) / 10, a1, 0.1):
        if plane == "XZ":
            l = label("%d" % round(a * 100), (x0 - 0.09, 0.5, a - 0.012)); l.rotation_euler = (math.pi / 2, 0, 0)
        else:
            l = label("%d" % round(a * 100), (x0 - 0.09, a - 0.012, -0.01))
        labels.append(l)
    for l in labels:
        l.color = (0, 0, 0, 1)
    wx, wa = (x1 - x0) + 0.25, (a1 - a0) + 0.2
    cam.data.ortho_scale = max(wx, wa)
    scene.render.resolution_x = 1800
    scene.render.resolution_y = int(1800 * wa / wx) if wx >= wa else 1800
    cx, ca = (x0 + x1) / 2 - 0.05, (a0 + a1) / 2 - 0.05
    if plane == "XZ":
        cam.location = (cx, -5, ca); cam.rotation_euler = (math.pi / 2, 0, 0)
    else:
        cam.location = (cx, ca, 5); cam.rotation_euler = (0, 0, 0)
    scene.render.filepath = base + ("_side.png" if plane == "XZ" else "_top.png")
    bpy.ops.render.render(write_still=True)
    bpy.data.objects.remove(g)
    for l in labels:
        bpy.data.objects.remove(l)
print("FIT1 saved", out)
