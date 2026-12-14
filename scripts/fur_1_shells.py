"""Step 5 (furry parts): fur shells over the skin, as in commercial game animal assets (README, "Fur shells"):
thin copies of the skin pushed out along the normals, cut by a pattern of hair
clumps in the alpha of T_<Name>_BaseColor, so hair sticks out of the outline.
  1. which skin gets fur, and how long: "Fur.LengthByBone" (bone weights x factor) and "Fur.LengthByAttr"
     (a colour attribute tex_1_bake.py wrote, e.g. "lock" = the mane) x factor; the largest wins; 0 = no fur
  2. <Name>Fur: the faces with fur, copied Shells times; shell i pushed out LengthCm x factor x i / Shells.
     Same UV, same bone weights (an Armature modifier on the same rig). Attribute "furshell" = i / Shells
  3. the clumps: noise stretched along the hair's flow ("hairdir", tex_1_bake.py FurFlow), ClumpCm wide,
     baked into the alpha of T_<Name>_BaseColor (the body ignores it; the shells cut by it)
  4. M_<Name>Fur: the BaseColor texture, hair visible where clump > 1 - Coverage x (1 - 0.6 x furshell)
     (fewer clumps further out), darker at the root ("RootShade": the colour there, x); both sides drawn
  5. fur_check.png: side, 3/4 and the head, without and with the shells
blender -b -P fur_1_shells.py -- <tex1.blend> <fur1.blend> <name_fit.json> <tex_dir>
"Fur": {"Shells", "LengthCm", "Coverage", "ClumpCm", "Stretch", "LengthByBone": {bone: k}, "LengthByAttr": {attr: k}}
"""
import bpy, bmesh, sys, os, json, math
import numpy as np
from mathutils import Vector

args = sys.argv[sys.argv.index("--") + 1:]
src, out, cfg_path, tex_dir = args[:4]
cfg = json.load(open(cfg_path, encoding="utf-8"))
NAME = cfg.get("Name", "Creature")
F = cfg["Skin"]["Fur"]
SH = F.get("Shells", 3)

bpy.ops.wm.open_mainfile(filepath=src)
scene = bpy.context.scene
body = bpy.data.objects[NAME]
rig = bpy.data.objects[NAME + "Rig"]
me = body.data
nv = len(me.vertices)

# 1. how long the fur is at each vertex
length = np.zeros(nv)
gname = {g.index: g.name for g in body.vertex_groups}
want = {}
for b, k in F.get("LengthByBone", {}).items():
    for s_ in (("L", "R") if b.endswith("_") else ("",)):
        want[b + s_] = k
for v in me.vertices:
    for g in v.groups:
        k = want.get(gname[g.group])
        if k:
            length[v.index] = max(length[v.index], g.weight * k)
for an, k in F.get("LengthByAttr", {}).items():
    a = me.color_attributes[an]
    for i in range(nv):
        length[i] = max(length[i], a.data[i].color[0] * k)
print("FUR1 verts with fur %d of %d" % (int((length > 0.05).sum()), nv))

# 2. the shells
fur_me = me.copy()
fur_me.name = NAME + "Fur"
fur = bpy.data.objects.new(NAME + "Fur", fur_me)
scene.collection.objects.link(fur)
fur.matrix_world = body.matrix_world.copy()
fur.parent = body.parent
fur.matrix_parent_inverse = body.matrix_parent_inverse.copy()
for g in body.vertex_groups:
    fur.vertex_groups.new(name=g.name)
for v in me.vertices:
    for g in v.groups:
        fur.vertex_groups[gname[g.group]].add([v.index], g.weight, "REPLACE")
bm = bmesh.new()
bm.from_mesh(fur_me)
bm.verts.ensure_lookup_table()
drop = [f for f in bm.faces if max(length[v.index] for v in f.verts) < 0.05]
bmesh.ops.delete(bm, geom=drop, context="FACES_ONLY")
bmesh.ops.delete(bm, geom=[v for v in bm.verts if not v.link_faces], context="VERTS")
bm.verts.ensure_lookup_table()
bm.verts.index_update()
base_faces = list(bm.faces)
lay = bm.verts.layers.int.new("src")      # the body's vertex index of each kept vert
# the body's vertex index of each kept vert: nearest by position (copies are exact)
from mathutils.kdtree import KDTree
kd = KDTree(nv)
for v in me.vertices:
    kd.insert(v.co, v.index)
kd.balance()
for v in bm.verts:
    v[lay] = kd.find(v.co)[1]
shell_lay = bm.verts.layers.float.new("shell")
layers = []
for i in range(1, SH + 1):
    dup = bmesh.ops.duplicate(bm, geom=base_faces)
    nverts = [e for e in dup["geom"] if isinstance(e, bmesh.types.BMVert)]
    for v in nverts:
        k = length[v[lay]]
        v.co = v.co + v.normal * (F["LengthCm"] / 100.0 * k * i / SH)
        v[shell_lay] = i / SH
    layers.append(nverts)
bmesh.ops.delete(bm, geom=base_faces, context="FACES_ONLY")
bmesh.ops.delete(bm, geom=[v for v in bm.verts if not v.link_faces], context="VERTS")
bm.to_mesh(fur_me)
bm.free()
att = fur_me.color_attributes.new("furshell", "FLOAT_COLOR", "POINT")
sl = fur_me.attributes["shell"]
for i in range(len(fur_me.vertices)):
    s_ = sl.data[i].value
    att.data[i].color = (s_, s_, s_, 1)
fur_me.attributes.remove(fur_me.attributes["shell"])
fur_me.attributes.remove(fur_me.attributes["src"])
for m in list(fur.modifiers):
    fur.modifiers.remove(m)
am = fur.modifiers.new("Armature", "ARMATURE")
am.object = rig
print("FUR1 %s: %d shells, %d faces" % (fur.name, SH, len(fur_me.polygons)))

# 3. clumps baked into the BaseColor's alpha
img_c = bpy.data.images.load(os.path.join(tex_dir, "T_%s_BaseColor.png" % NAME), check_existing=False)
W, H = img_c.size
clump = bpy.data.images.new("clump", W, H, float_buffer=True)
tmp = bpy.data.materials.new("clump_bake")
tmp.use_nodes = True
nt = tmp.node_tree
N, L = nt.nodes, nt.links
for n in list(N):
    N.remove(n)
o = N.new("ShaderNodeOutputMaterial")
em = N.new("ShaderNodeEmission")
L.new(em.outputs[0], o.inputs["Surface"])
geo = N.new("ShaderNodeNewGeometry")
hd = N.new("ShaderNodeAttribute"); hd.attribute_name = "hairdir"
dv = N.new("ShaderNodeVectorMath"); dv.operation = "MULTIPLY_ADD"
L.new(hd.outputs["Vector"], dv.inputs[0]); dv.inputs[1].default_value = (2, 2, 2); dv.inputs[2].default_value = (-1, -1, -1)
dn = N.new("ShaderNodeVectorMath"); dn.operation = "NORMALIZE"; L.new(dv.outputs[0], dn.inputs[0])
pd = N.new("ShaderNodeVectorMath"); pd.operation = "DOT_PRODUCT"
L.new(geo.outputs["Position"], pd.inputs[0]); L.new(dn.outputs[0], pd.inputs[1])
k_ = N.new("ShaderNodeMath"); k_.operation = "MULTIPLY"; L.new(pd.outputs["Value"], k_.inputs[0])
k_.inputs[1].default_value = 1.0 - 1.0 / F.get("Stretch", 6)
sq = N.new("ShaderNodeVectorMath"); sq.operation = "SCALE"; L.new(dn.outputs[0], sq.inputs[0]); L.new(k_.outputs[0], sq.inputs["Scale"])
ps = N.new("ShaderNodeVectorMath"); ps.operation = "SUBTRACT"; L.new(geo.outputs["Position"], ps.inputs[0]); L.new(sq.outputs[0], ps.inputs[1])
vo = N.new("ShaderNodeTexVoronoi"); vo.voronoi_dimensions = "3D"; vo.feature = "F1"
vo.inputs["Scale"].default_value = 100.0 / F.get("ClumpCm", 1.5)
L.new(ps.outputs[0], vo.inputs["Vector"])
# 1 in the middle of a clump, 0 at its edge (clumps = Voronoi cells stretched along the hair)
inv = N.new("ShaderNodeMath"); inv.operation = "SUBTRACT"; inv.inputs[0].default_value = 1.0
L.new(vo.outputs["Distance"], inv.inputs[1])
tn = N.new("ShaderNodeTexImage"); tn.image = clump
L.new(inv.outputs[0], em.inputs["Color"])
nt.nodes.active = tn
old_mats = list(me.materials)
me.materials.clear()
me.materials.append(tmp)
scene.render.engine = "CYCLES"
try:
    prefs = bpy.context.preferences.addons["cycles"].preferences
    prefs.compute_device_type = "OPTIX"
    prefs.get_devices()
    for d in prefs.devices:
        d.use = d.type == "OPTIX"
    scene.cycles.device = "GPU"
except Exception as e:
    print("FUR1 GPU setup failed, CPU", e)
scene.cycles.samples = 4
scene.render.bake.margin = 8
for ob in scene.objects:
    ob.select_set(False)
body.select_set(True)
bpy.context.view_layer.objects.active = body
bpy.ops.object.bake(type="EMIT")
cl = np.array(clump.pixels[:]).reshape(H, W, 4)[..., 0]
# even out: each pixel's rank among the baked ones (outside the UV islands stays 0), so Coverage is the share
inside = cl > 1e-4
r_ = np.empty(int(inside.sum()))
r_[np.argsort(cl[inside])] = np.linspace(0, 1, len(r_))
cl[:] = 0
cl[inside] = r_
px = np.array(img_c.pixels[:]).reshape(H, W, 4)
px[..., 3] = cl
# the PNG tex_1_bake.py wrote has no alpha: a new RGBA picture with the same colours and the clumps
bc_path = os.path.join(tex_dir, "T_%s_BaseColor.png" % NAME)
rgba = bpy.data.images.new("T_%s_BaseColor_A" % NAME, W, H, alpha=True)
rgba.alpha_mode = "STRAIGHT"
rgba.pixels.foreach_set(px.astype(np.float32).ravel())
rgba.filepath_raw = bc_path
rgba.file_format = "PNG"
rgba.save()
bpy.data.images.remove(img_c)
img_c = bpy.data.images.load(bc_path, check_existing=False)
img_c.alpha_mode = "CHANNEL_PACKED"    # alpha = the clumps, not transparency of the colour
for m in bpy.data.materials:       # the body's game material reads the same file
    if m.node_tree:
        for n in m.node_tree.nodes:
            if n.type == "TEX_IMAGE" and n.image and os.path.normcase(bpy.path.abspath(n.image.filepath)) == os.path.normcase(bc_path):
                n.image = img_c
me.materials.clear()
for m in old_mats:
    me.materials.append(m)
bpy.data.materials.remove(tmp)
print("FUR1 clumps baked into the alpha of T_%s_BaseColor (%.1f cm, x%d along the hair)" % (NAME, F.get("ClumpCm", 1.5), F.get("Stretch", 6)))

# 4. the shells' material
mf = bpy.data.materials.new("M_%sFur" % NAME)
mf.use_nodes = True
nt = mf.node_tree
N, L = nt.nodes, nt.links
bs = N["Principled BSDF"]
tx = N.new("ShaderNodeTexImage"); tx.image = img_c
img_c.colorspace_settings.name = "sRGB"
fs = N.new("ShaderNodeAttribute"); fs.attribute_name = "furshell"
cov = F.get("Coverage", 0.55)
t1 = N.new("ShaderNodeMath"); t1.operation = "MULTIPLY_ADD"          # 1 - Coverage x (1 - 0.6 s) = 1 - cov + 0.6 cov s
L.new(fs.outputs["Fac"], t1.inputs[0]); t1.inputs[1].default_value = 0.6 * cov; t1.inputs[2].default_value = 1.0 - cov
gt = N.new("ShaderNodeMath"); gt.operation = "GREATER_THAN"
L.new(tx.outputs["Alpha"], gt.inputs[0]); L.new(t1.outputs[0], gt.inputs[1])
L.new(gt.outputs[0], bs.inputs["Alpha"])
rt = N.new("ShaderNodeMath"); rt.operation = "MULTIPLY_ADD"           # root darker: RootShade .. 1.0
L.new(fs.outputs["Fac"], rt.inputs[0]); rt.inputs[1].default_value = 1.0 - F.get("RootShade", 0.75); rt.inputs[2].default_value = F.get("RootShade", 0.75)
mc = N.new("ShaderNodeMix"); mc.data_type = "RGBA"; mc.blend_type = "MULTIPLY"; mc.inputs["Factor"].default_value = 1.0
L.new(tx.outputs["Color"], mc.inputs[6])
cc = N.new("ShaderNodeCombineColor")
for i in range(3):
    L.new(rt.outputs[0], cc.inputs[i])
L.new(cc.outputs[0], mc.inputs[7])
L.new(mc.outputs[2], bs.inputs["Base Color"])
bs.inputs["Roughness"].default_value = 0.85
mf.use_backface_culling = False
try:
    mf.surface_render_method = "DITHERED"
except Exception:
    pass
fur_me.materials.clear()
fur_me.materials.append(mf)
for p in fur_me.polygons:
    p.material_index = 0
bpy.ops.wm.save_as_mainfile(filepath=out)
print("FUR1 saved", out)

# 5. check pictures: without / with the shells
co = np.array([tuple(body.matrix_world @ v.co) for v in me.vertices])
lo, hi = co.min(0), co.max(0)
size = (hi - lo).max()
cam = bpy.data.objects.new("fur_cam", bpy.data.cameras.new("fur_cam"))
scene.collection.objects.link(cam)
scene.camera = cam
cam.data.type = "ORTHO"
scene.render.resolution_x, scene.render.resolution_y = 800, 600
scene.cycles.samples = 24
scene.render.image_settings.color_mode = "RGB"
sun = bpy.data.objects.new("fur_sun", bpy.data.lights.new("fur_sun", "SUN"))
sun.data.energy = 3.0
sun.rotation_euler = (math.radians(50), 0, math.radians(-40))
scene.collection.objects.link(sun)
if scene.world is None:
    scene.world = bpy.data.worlds.new("w")
scene.world.color = (0.35, 0.37, 0.4)
fur_v = np.array([tuple(fur.matrix_world @ v.co) for v in fur_me.vertices]) if len(fur_me.vertices) else co
fur_v = fur_v[fur_v[:, 0] > fur_v[:, 0].max() - 2.0]      # the front-most 2 m of fur (the head's mane)
fc = Vector(fur_v.mean(0))
fsz = max((fur_v.max(0) - fur_v.min(0)).max() * 1.3, 0.5)
views = [("side", Vector(((lo + hi) / 2).tolist()), Vector((0, -1, 0)), size * 1.05),
         ("34", Vector(((lo + hi) / 2).tolist()), Vector((0.7, -0.6, 0.3)).normalized(), size * 1.05),
         ("fur", fc, Vector((0.5, -0.8, 0.3)).normalized(), fsz)]
shots = []
for fn, c, d, sc in views:
    for with_fur in (False, True):
        fur.hide_render = not with_fur
        cam.data.ortho_scale = sc
        cam.location = c + d * 20
        cam.rotation_euler = (c - cam.location).to_track_quat("-Z", "Y").to_euler()
        path = os.path.join(os.path.dirname(out), "fur_%s_%d.png" % (fn, with_fur))
        scene.render.filepath = path
        bpy.ops.render.render(write_still=True)
        shots.append(path)
sheet = bpy.data.images.new("fur_check", 1600, 600 * len(views))
pxs = np.zeros((600 * len(views), 1600, 4), np.float32)
for k, pth in enumerate(shots):
    im = bpy.data.images.load(pth)
    a = np.array(im.pixels[:]).reshape(600, 800, 4)
    r, c_ = k // 2, k % 2
    pxs[600 * (len(views) - 1 - r):600 * (len(views) - r), 800 * c_:800 * (c_ + 1)] = a
    os.remove(pth)
sheet.pixels.foreach_set(pxs.ravel())
sheet.filepath_raw = os.path.join(os.path.dirname(out), "fur_check.png")
sheet.file_format = "PNG"
sheet.save()
print("FUR1 check picture", sheet.filepath_raw)
