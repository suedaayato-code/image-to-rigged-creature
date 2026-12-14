"""Step 3b: bones in, then fit the shape to the paper's proportions.
1. Voxel-remesh the TripoSG shape into one closed skin and thin it to a working size.
2. Smooth the ring-shaped lumps TripoSG leaves around the ankles.
3. Build bones from raptor_fit.json and weight the skin automatically.
4. Pose: straighten the tail (seen from above) and lower it to a near-level line, line the neck and
   head up with the body, set shin and foot lengths to the paper's ratio to the thigh.
5. Bake that pose into the skin and make it the new rest pose; stand it on Z=0 at HeightM tall.
blender -b -P fit_2_rig.py -- <fit1.blend> <out.blend> <raptor_fit.json> [fit1 of a finer shape]
The optional 4th file is the same image made into 3D at a finer octree depth and stood up with fit_1; it
replaces the plain copy as the detail source (it must match the main shape: same image and seed).
<name>Keep (solid_fill's keep box: the image->3D triangles of the mane and the open mouth) is not
remeshed: it follows the centre-line fix, takes the weights of the skin under it after step 3 and joins
it there, in the vertex group "Keep".
"""
import bpy, bmesh, sys, os, json, math
import numpy as np
from mathutils import Vector, Matrix

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import dm_views

args = sys.argv[sys.argv.index("--") + 1:]
src, out, cfg_path = args[:3]
HIGH_SRC = args[3] if len(args) > 3 else None   # optional: a finer fit_1 .blend (octree depth 10) for the detail bake
cfg = json.load(open(cfg_path, encoding="utf-8"))
J = {k: [Vector(p) / 100.0 for p in v] for k, v in cfg["Joints"].items()}
for k in list(J):                       # a left chain without a right one is mirrored across Y=0
    if k.endswith("_L") and k[:-2] + "_R" not in J:
        J[k[:-2] + "_R"] = [Vector((p.x, -p.y, p.z)) for p in J[k]]
FIT = cfg["Fit"]
PAPER = cfg.get("Paper")   # leg bone lengths; without it the legs keep the shape's own lengths
NAME = cfg.get("Name", "Creature")

bpy.ops.wm.open_mainfile(filepath=src)
scene = bpy.context.scene
body = bpy.data.objects[NAME]
keep = bpy.data.objects.get(NAME + "Keep")
for o in list(scene.objects):
    if o is not body and o is not keep:
        bpy.data.objects.remove(o)
bpy.context.view_layer.objects.active = body
body.select_set(True)
if FIT.get("CenterLine"):
    # image->3D can leave the head turned to one side (and the tail curved). Before mirroring, slide every
    # thin slice across the body (along X) so its middle sits on Y=0; otherwise mirroring makes two snouts.
    co = np.array([tuple(v.co) for v in body.data.vertices])
    top = co[:, 2].max()
    xs = np.arange(co[:, 0].min(), co[:, 0].max() + 0.02, 0.02)
    hw = FIT.get("CenterLineHalfWidthCm")

    def slice_mid(x, around):
        if hw:      # wide parts (wings): only points near the middle, and low parts too (a low tail)
            s = co[(np.abs(co[:, 0] - x) < 0.02) & (np.abs(co[:, 1] - around) < hw / 100.0)]
        else:
            s = co[(np.abs(co[:, 0] - x) < 0.02) & (co[:, 2] > 0.5 * top)]   # above the knees: no legs
        return 0.5 * (np.percentile(s[:, 1], 1) + np.percentile(s[:, 1], 99)) if len(s) > 20 else np.nan

    mid = np.full(len(xs), np.nan)
    if hw and FIT.get("CenterLineTrack"):
        # thin body turned to one side (neck, head, tail tip): start in the middle of the spine and walk out
        # to each end, each slice looking only near the previous slice's middle
        i0 = int(np.argmin(np.abs(xs - np.mean([p.x for p in J["spine"]]))))
        mid[i0] = slice_mid(xs[i0], 0.0)
        for rng in (range(i0 + 1, len(xs)), range(i0 - 1, -1, -1)):
            last = 0.0 if np.isnan(mid[i0]) else mid[i0]
            for i in rng:
                mid[i] = slice_mid(xs[i], last)
                if not np.isnan(mid[i]):
                    last = mid[i]
    else:
        mid = np.array([slice_mid(x, 0.0) for x in xs])
    ok = ~np.isnan(mid)
    mid = np.interp(xs, xs[ok], mid[ok])
    mid = np.convolve(np.pad(mid, 3, mode="edge"), np.ones(7) / 7, mode="valid")    # smooth over ~14 cm
    shift = np.interp(co[:, 0], xs, mid)
    co[:, 1] -= shift
    CENTRE = (xs, mid)
    if keep:
        kc = np.array([tuple(v.co) for v in keep.data.vertices])
        kc[:, 1] -= np.interp(kc[:, 0], xs, mid)
        keep.data.vertices.foreach_set("co", kc.ravel())
        keep.data.update()
    if FIT.get("CenterLineTrack"):
        # joints off the middle (legs, wings) were read from fit_1's pictures, before this shift: move them
        # with the body. Joints at Y=0 (spine, neck, head, tail) are meant to be on the new middle already.
        for k, pts in J.items():
            for p in pts:
                if abs(p.y) > 0.01:
                    p.y -= float(np.interp(p.x, xs, mid))
    body.data.vertices.foreach_set("co", co.ravel())
    body.data.update()
    print("FIT2 centre line: moved up to %.1f cm (head end %.1f, tail end %.1f)" % (
        np.abs(mid).max() * 100, mid[-1] * 100, mid[0] * 100))
# untouched copy of the image->3D shape (wrinkles, lips, muscles): it follows the same pose fixes and
# tex_1_bake.py bakes its surface into the normal map of the thinned skin, then removes it
if HIGH_SRC:
    with bpy.data.libraries.load(HIGH_SRC) as (src_data, dst_data):
        dst_data.objects = [NAME]
    high = dst_data.objects[0]
    high.name = NAME + "High"
    scene.collection.objects.link(high)
    if FIT.get("CenterLine"):
        hc = np.array([tuple(v.co) for v in high.data.vertices])
        hc[:, 1] -= np.interp(hc[:, 0], *CENTRE)
        high.data.vertices.foreach_set("co", hc.ravel())
        high.data.update()
    print("FIT2 detail source from %s" % HIGH_SRC)
else:
    high = body.copy()
    high.data = body.data.copy()
    high.name = NAME + "High"
    scene.collection.objects.link(high)

def _islands_of(faces):
    """Groups of the given faces joined by shared edges (only through faces in the list)."""
    left, out = set(faces), []
    while left:
        st = [left.pop()]
        isl = [st[0]]
        while st:
            f_ = st.pop()
            for e_ in f_.edges:
                for g_ in e_.link_faces:
                    if g_ in left:
                        left.remove(g_)
                        st.append(g_)
                        isl.append(g_)
        out.append(isl)
    return out


def _islands(bm):
    """faces joined by edges, piece by piece"""
    seen, out_ = set(), []
    for f0 in bm.faces:
        if f0.index in seen:
            continue
        stack, isl = [f0], []
        seen.add(f0.index)
        while stack:
            f = stack.pop()
            isl.append(f)
            for e in f.edges:
                for g in e.link_faces:
                    if g.index not in seen:
                        seen.add(g.index)
                        stack.append(g)
        out_.append(isl)
    return out_


# 1. one closed skin
mod = body.modifiers.new("remesh", "REMESH")
mod.mode = "VOXEL"
mod.voxel_size = FIT["VoxelCm"] / 100.0
bpy.ops.object.modifier_apply(modifier=mod.name)
n = len(body.data.polygons)
if n > FIT["WorkTris"] / 2:
    mod = body.modifiers.new("dec", "DECIMATE")
    mod.ratio = (FIT["WorkTris"] / 2) / n          # remesh gives quads; triangulated later
    bpy.ops.object.modifier_apply(modifier=mod.name)
print("FIT2 skin faces=%d (after remesh %d)" % (len(body.data.polygons), n))
def _face_out(ob, core):
    """image->3D leaves open sheets facing either way: make each piece consistent, then turn the pieces that
    face into the closed skin (the mouth's roof and floor, the lips, mane sheets) to face out of it"""
    bm = bmesh.new()
    bm.from_mesh(ob.data)
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
    flipped = 0

    def _out(f):                      # this face's facing against the closed skin's outward side right under it
        hit_, n_, _, _ = core.find_nearest(f.calc_center_median())
        return 0.0 if hit_ is None else n_.dot(f.normal)
    for isl in _islands(bm):
        if sum(_out(f) * f.calc_area() for f in isl) < 0:
            bmesh.ops.reverse_faces(bm, faces=isl)
            flipped += 1
    bm.to_mesh(ob.data)
    bm.free()
    return flipped


if keep:
    from mathutils.bvhtree import BVHTree
    core = BVHTree.FromObject(body, bpy.context.evaluated_depsgraph_get())   # the closed skin just under the sheets
    print("FIT2 kept surface: normals made consistent, %d pieces turned to face out of the closed skin" % _face_out(keep, core))
    if HIGH_SRC:                      # the detail source has the same sheets: facing in, they bake dark (inverted) bumps
        print("FIT2 detail source: %d pieces turned to face out" % _face_out(high, core))

# 2. ankle rings
r = FIT["SmoothAnkleCm"] / 100.0
ankles = [J[c][i] for c, i in FIT.get("SmoothAt", [["leg_L", 2], ["leg_R", 2]])]
for ob in (body, high):
    bm = bmesh.new()
    bm.from_mesh(ob.data)
    sel = [v for v in bm.verts if min((v.co - a).length for a in ankles) < r]
    for _ in range(12):
        bmesh.ops.smooth_vert(bm, verts=sel, factor=0.6, use_axis_x=True, use_axis_y=True, use_axis_z=True)
    bm.to_mesh(ob.data)
    bm.free()
print("FIT2 ankle smooth verts=%d" % len(sel))

def fill_weights(ob, arm_obj):
    """Blender's automatic (bone heat) weights can fail on thin parts such as wing membranes, leaving
    vertices with no weight. Give those vertices weights from their distance to the nearest bones."""
    vs = np.array([tuple(v.co) for v in ob.data.vertices])
    tot = np.zeros(len(vs))
    for v in ob.data.vertices:
        tot[v.index] = sum(g.weight for g in v.groups)
    miss = np.where(tot < 1e-4)[0]
    if len(miss) == 0:
        return 0
    bones = [b for b in arm_obj.data.bones if b.use_deform]
    mw = arm_obj.matrix_world
    d = np.zeros((len(miss), len(bones)))
    P = vs[miss]
    for j, b in enumerate(bones):
        a, c = np.array(mw @ b.head_local), np.array(mw @ b.tail_local)
        ab = c - a
        t = np.clip(((P - a) @ ab) / max(ab @ ab, 1e-12), 0, 1)
        d[:, j] = np.linalg.norm(P - (a + t[:, None] * ab), axis=1)
    near = d.min(1, keepdims=True)
    w = np.exp(-((d - near) / np.maximum(near * 0.35, 1e-3)) ** 2)   # the nearest bone, blended into close ones
    w[w < 0.05] = 0
    w /= w.sum(1, keepdims=True)
    for j, b in enumerate(bones):
        g = ob.vertex_groups.get(b.name) or ob.vertex_groups.new(name=b.name)
        for i in np.where(w[:, j] > 0)[0]:
            g.add([int(miss[i])], float(w[i, j]), "REPLACE")
    return len(miss)


# 3. bones
arm_data = bpy.data.armatures.new(NAME + "Rig")
rig = bpy.data.objects.new(NAME + "Rig", arm_data)
scene.collection.objects.link(rig)
bpy.context.view_layer.objects.active = rig
bpy.ops.object.mode_set(mode="EDIT")
eb = arm_data.edit_bones
NAMES = {
    "spine": ["pelvis", "spine1", "chest"],
    "neck": ["neck1", "neck2"],
    "head": ["head"],
    "tail": ["tail%d" % i for i in range(1, 8)],
    "leg_L": ["thigh_L", "shin_L", "foot_L", "toe_L"],
    "leg_R": ["thigh_R", "shin_R", "foot_R", "toe_R"],
    "arm_L": ["upperarm_L", "forearm_L", "hand_L"],
    "arm_R": ["upperarm_R", "forearm_R", "hand_R"],
}
PARENT = {"spine": None, "neck": "chest", "head": "neck2", "tail": "pelvis",
          "leg_L": "pelvis", "leg_R": "pelvis", "arm_L": "chest", "arm_R": "chest"}
for k, c in cfg.get("Chains", {}).items():      # other body plans: {"chain": {"Bones": [...], "Parent": "bone"}}
    for side in (("_L", "_R") if k.endswith("_L") else ("",)):
        kk = k[:-2] + side if side else k
        NAMES[kk] = [b[:-2] + side if b.endswith("_L") else b for b in c["Bones"]]
        par = c.get("Parent")
        PARENT[kk] = par[:-2] + side if par and par.endswith("_L") else par
for k in [k for k in NAMES if k not in J]:      # chains the species does not have (a dragon: no "arm")
    del NAMES[k]
for chain, names in NAMES.items():
    pts = J[chain]
    prev = eb[PARENT[chain]] if PARENT[chain] else None
    for i, name in enumerate(names):
        b = eb.new(name)
        b.head, b.tail = pts[i], pts[i + 1]
        b.roll = 0
        b.inherit_scale = "NONE"
        if prev is not None:
            b.parent = prev
            b.use_connect = (i > 0)
        prev = b
bpy.ops.object.mode_set(mode="OBJECT")
bpy.ops.object.select_all(action="DESELECT")
body.select_set(True)
rig.select_set(True)
bpy.context.view_layer.objects.active = rig
bpy.ops.object.parent_set(type="ARMATURE_AUTO")
vg_w = np.zeros(len(body.data.vertices))
for v in body.data.vertices:
    vg_w[v.index] = sum(g.weight for g in v.groups)
print("FIT2 weights: unweighted verts=%d of %d (filled by distance: %d)" % (
    int((vg_w < 1e-4).sum()), len(vg_w), fill_weights(body, rig)))
if keep:
    # the kept sheets take the weights of the closed skin right under them (bone heat fails on loose pieces,
    # and weights by distance to the bones gave the neck under the head to the raised front leg)
    for g in body.vertex_groups:
        keep.vertex_groups.new(name=g.name)
    dt = keep.modifiers.new("weights", "DATA_TRANSFER")
    dt.object = body
    dt.use_vert_data = True
    dt.data_types_verts = {"VGROUP_WEIGHTS"}
    dt.vert_mapping = "POLYINTERP_NEAREST"
    dt.layers_vgroup_select_src = "ALL"
    dt.layers_vgroup_select_dst = "NAME"
    bpy.ops.object.select_all(action="DESELECT")
    keep.select_set(True)
    bpy.context.view_layer.objects.active = keep
    bpy.ops.object.modifier_apply(modifier=dt.name)
    kg = keep.vertex_groups.new(name="Keep")
    kg.add(list(range(len(keep.data.vertices))), 1.0, "REPLACE")
    nk = len(keep.data.polygons)
    keep.select_set(True)
    body.select_set(True)
    bpy.context.view_layer.objects.active = body
    bpy.ops.object.join()
    keep = None
    print("FIT2 kept image->3D surface: weights from the skin under it, joined: %d faces (vertex group Keep)" % nk)
# the detail copy takes the skin's weights (nearest face) so the pose moves it the same way
for g in body.vertex_groups:
    high.vertex_groups.new(name=g.name)
dt = high.modifiers.new("weights", "DATA_TRANSFER")
dt.object = body
dt.use_vert_data = True
dt.data_types_verts = {"VGROUP_WEIGHTS"}
dt.vert_mapping = "POLYINTERP_NEAREST"
dt.layers_vgroup_select_src = "ALL"
dt.layers_vgroup_select_dst = "NAME"
bpy.ops.object.select_all(action="DESELECT")
high.select_set(True)
bpy.context.view_layer.objects.active = high
bpy.ops.object.modifier_apply(modifier=dt.name)
am = high.modifiers.new("Armature", "ARMATURE")
am.object = rig
print("FIT2 detail copy %s faces=%d" % (high.name, len(high.data.polygons)))

# 4. pose
bpy.context.view_layer.objects.active = rig
bpy.ops.object.mode_set(mode="POSE")
pb = rig.pose.bones


def aim(name, target_dir):
    p = pb[name]
    bpy.context.view_layer.update()
    head = Vector(p.head)
    cur = (Vector(p.tail) - head).normalized()
    rot = cur.rotation_difference(target_dir.normalized()).to_matrix().to_4x4()
    p.matrix = Matrix.Translation(head) @ rot @ Matrix.Translation(-head) @ p.matrix
    bpy.context.view_layer.update()


drop = math.radians(FIT["TailDropDeg"])
for name in NAMES["tail"]:
    aim(name, Vector((-math.cos(drop), 0, -math.sin(drop))))
for name in NAMES["spine"][1:] + NAMES["neck"] + NAMES["head"]:
    p = pb[name]
    d = Vector(p.tail) - Vector(p.head)
    aim(name, Vector((d.x, 0, d.z)))       # no sideways bend


def length(name):
    return (Vector(pb[name].tail) - Vector(pb[name].head)).length


for side in (("L", "R") if PAPER else ()):
    thigh = length("thigh_" + side)
    for bone, key in (("shin_", "Tibia"), ("foot_", "Metatarsus")):
        want = thigh * PAPER[key] / PAPER["Femur"]
        have = arm_data.bones[bone + side].length
        pb[bone + side].scale = (1, want / have, 1)   # stretch along the bone only
        bpy.context.view_layer.update()
    print("FIT2 leg_%s thigh=%.1f shin=%.1f foot=%.1f cm (paper ratio 238:255:99)" % (
        side, thigh * 100, length("shin_" + side) * 100, length("foot_" + side) * 100))

# 5. bake pose -> new rest pose
bpy.ops.object.mode_set(mode="OBJECT")
for ob in (body, high):
    bpy.context.view_layer.objects.active = ob
    for m in list(ob.modifiers):
        if m.type == "ARMATURE":
            bpy.ops.object.modifier_apply(modifier=m.name)
high.vertex_groups.clear()
bpy.context.view_layer.objects.active = rig
bpy.ops.object.mode_set(mode="POSE")
bpy.ops.pose.armature_apply(selected=False)
bpy.ops.object.mode_set(mode="OBJECT")
for b in rig.pose.bones:
    b.scale = (1, 1, 1)

# stand on the floor, centred over the feet, HeightM tall
v = np.array([tuple(p.co) for p in body.data.vertices])
s = FIT["HeightM"] / (v[:, 2].max() - v[:, 2].min())
feet = v[v[:, 2] < v[:, 2].min() + 0.03]
cx, cy = feet[:, 0].mean(), feet[:, 1].mean()
if FIT.get("CenterOn") == "spine":
    # the feet are not level (a paw raised, legs splayed for floating): only one foot is lowest, so centre
    # on the middle of the spine joints instead
    cx, cy = float(np.mean([p.x for p in J["spine"]])), float(np.mean([p.y for p in J["spine"]]))
M = Matrix.Scale(s, 4) @ Matrix.Translation(Vector((-cx, -cy, -v[:, 2].min())))
body.data.transform(M)
high.data.transform(M)
arm_data.transform(M)
if FIT.get("Symmetrize"):
    # image->3D from a three-quarter view leaves the two sides different (the far side is guessed).
    # Copy the named side over the other along Y=0 and weight the skin again.
    for ob in (body, high):
        bm = bmesh.new()
        bm.from_mesh(ob.data)
        bmesh.ops.symmetrize(bm, input=bm.verts[:] + bm.edges[:] + bm.faces[:],
                             direction="Y" if FIT["Symmetrize"] == "+Y" else "-Y", dist=0.002)
        bm.to_mesh(ob.data)
        bm.free()
    body.vertex_groups.clear()
    bpy.ops.object.select_all(action="DESELECT")
    body.select_set(True)
    rig.select_set(True)
    bpy.context.view_layer.objects.active = rig
    bpy.ops.object.parent_set(type="ARMATURE_AUTO")
    print("FIT2 weights after mirroring: filled by distance %d of %d verts" % (fill_weights(body, rig), len(body.data.vertices)))
    print("FIT2 symmetrized from %s side, faces=%d" % (FIT["Symmetrize"], len(body.data.polygons)))
else:
    mod = body.modifiers.new("Armature", "ARMATURE")
    mod.object = rig
    body.parent = rig

def _smooth(t):
    t = max(0.0, min(1.0, t))
    return t * t * (3 - 2 * t)

# 6. reshape (optional, final cm, rest pose): bring a part closer to the drawing
#    Jaw: verts in Box ([[x0,x1],[z0,z1]] cm) bend round Hinge [x,z] by TurnDeg (+ = the tip swings
#         forward and up) and grow Stretch times from the hinge; the bend fades in over BlendCm from the
#         hinge (and over TopBlendCm from the box's top, if given: that folded the jaw's front wall inside
#         out, a dark sheet in the mouth; without it the jaw's top turns up into the closed head)
#    Stretch: everything in front of FromXCm moves forward Factor times as far, between the heights
#         AboveZCm [0 at, 1 at] and BelowZCm [1 at, 0 at] (a longer muzzle; the mane above stays)
#    Taper: verts in Box ([[x0,x1],[z0,z1]] cm) move towards the middle line CentreYCm, down to ToFactor
#         of their width at x1 (a narrower chin)
#    DropKeep: in Box ([[x0,x1],[z0,z1]] cm) the kept image->3D sheets lose pieces smaller than MaxIslandCm2
#         (and faces facing into the closed skin more than "Facing", if given); "TwoSided" gives the sheets
#         left in the box ("all": everywhere) a back side (better: tex_1_bake.py's Skin.KeepTwoSided, after the
#         thinning; twins made here were thinned apart and poked through); anywhere, pieces under FloatMaxCm2 further than FloatCm from the
#         closed skin go (flakes floating round the neck)
#    Fangs: [{"AtCm": [x, y, z] root (y from the middle line CentreYCm, mirrored), "Dir": [x, y, z],
#         "LenCm", "RadiusCm"}]: cones in the vertex group "Fang" (tex_1_bake.py colours it with a Part's
#         "Or"), moved by the head bone
for op in FIT.get("Reshape", []):
    for ob in (body, high):
        if "Jaw" in op:
            J_ = op["Jaw"]
            hx, hz = J_["HingeCm"][0] / 100.0, J_["HingeCm"][1] / 100.0
            (x0, x1), (z0, z1) = [[c / 100.0 for c in r] for r in J_["BoxCm"]]
            bl = J_.get("BlendCm", 8) / 100.0
            a_ = math.radians(J_["TurnDeg"])
            ca, sa = math.cos(a_), math.sin(a_)
            k_ = J_.get("Stretch", 1.0)
            n_ = 0
            for p in ob.data.vertices:
                x, y, z = p.co
                if not (x0 < x < x1 and z0 < z < z1):
                    continue
                dx, dz = x - hx, z - hz
                tb = J_.get("TopBlendCm", 0) / 100.0      # 0: the whole jaw turns as one (its top goes into the head)
                w = _smooth(math.hypot(dx, dz) / bl) * (_smooth((z1 - z) / tb) if tb > 0 else 1.0)
                if w <= 0:
                    continue
                rx, rz = (dx * ca - dz * sa) * k_, (dx * sa + dz * ca) * k_
                p.co = Vector((hx + dx + w * (rx - dx), y, hz + dz + w * (rz - dz)))
                n_ += 1
            if ob is body:
                print("FIT2 reshape jaw: %d verts turned %.0f deg, x%.2f" % (n_, J_["TurnDeg"], k_))
        if "Stretch" in op:
            S_ = op["Stretch"]
            fx, f = S_["FromXCm"] / 100.0, S_["Factor"]
            za = [c / 100.0 for c in S_.get("AboveZCm", [-100, -99])]
            zb = [c / 100.0 for c in S_.get("BelowZCm", [99, 100])]
            n_ = 0
            for p in ob.data.vertices:
                x, y, z = p.co
                if x <= fx:
                    continue
                w = _smooth((z - za[0]) / (za[1] - za[0])) * _smooth((zb[1] - z) / (zb[1] - zb[0]))
                if w > 0:
                    p.co.x = fx + (x - fx) * (1 + (f - 1) * w)
                    n_ += 1
            if ob is body:
                print("FIT2 reshape stretch: %d verts in front of x=%.0f cm, x%.2f" % (n_, fx * 100, f))
        if "Taper" in op:
            T_ = op["Taper"]
            (x0, x1), (z0, z1) = [[c / 100.0 for c in r] for r in T_["BoxCm"]]
            yc = T_.get("CentreYCm", 0) / 100.0
            n_ = 0
            for p in ob.data.vertices:
                x, y, z = p.co
                if x0 < x < x1 + 0.5 and z0 < z < z1:
                    f = 1 + (T_["ToFactor"] - 1) * _smooth((x - x0) / (x1 - x0))
                    p.co.y = yc + (y - yc) * f
                    n_ += 1
            if ob is body:
                print("FIT2 reshape taper: %d verts, to x%.2f wide" % (n_, T_["ToFactor"]))
        if "DropKeep" in op and ob is body and body.vertex_groups.get("Keep"):
            D_ = op["DropKeep"]
            (x0, x1), (z0, z1) = [[c / 100.0 for c in r] for r in D_["BoxCm"]]
            kgi = body.vertex_groups["Keep"].index
            bm = bmesh.new()
            bm.from_mesh(body.data)
            dl = bm.verts.layers.deform.active
            iskeep = lambda f_: all(kgi in v_[dl] for v_ in f_.verts)
            inbox = lambda f_: (lambda c_: x0 < c_.x < x1 and z0 < c_.z < z1)(f_.calc_center_median())
            from mathutils.bvhtree import BVHTree
            core_f = [f_ for f_ in bm.faces if not iskeep(f_)]
            vi_ = {v_: i for i, v_ in enumerate({v_ for f_ in core_f for v_ in f_.verts})}
            core = BVHTree.FromPolygons([tuple(v_.co) for v_ in vi_], [[vi_[v_] for v_ in f_.verts] for f_ in core_f])
            kf = [f_ for f_ in bm.faces if iskeep(f_) and inbox(f_)]
            drop = set()
            for isl in _islands_of(kf):
                if sum(f_.calc_area() for f_ in isl) * 1e4 < D_.get("MaxIslandCm2", 20):
                    drop.update(isl)
            if "Facing" in D_:          # dropping the faces that face in left real gaps in the upper lip
                for f_ in kf:
                    hit_, n_c, _, _ = core.find_nearest(f_.calc_center_median())
                    if hit_ is not None and n_c.dot(f_.normal) < D_["Facing"]:
                        drop.add(f_)
            if D_.get("FloatCm"):         # pieces hanging in the air, off the closed skin (round the neck)
                fc = D_["FloatCm"] / 100.0
                for isl in _islands_of([f_ for f_ in bm.faces if iskeep(f_) and f_ not in drop]):
                    if sum(f_.calc_area() for f_ in isl) * 1e4 > D_.get("FloatMaxCm2", 400):
                        continue
                    near = min((core.find_nearest(v_.co)[3] or 9.0) for f_ in isl for v_ in f_.verts)
                    if near > fc:
                        drop.update(isl)
            bmesh.ops.delete(bm, geom=list(drop), context="FACES")
            n_two = 0
            if D_.get("TwoSided"):        # the kept sheets in the box get a back side (UE draws one side only:
                keep_left = [f_ for f_ in bm.faces if iskeep(f_) and (D_["TwoSided"] == "all" or inbox(f_))]
                                                                                    # seen from behind = a hole)
                dup = bmesh.ops.duplicate(bm, geom=keep_left)
                back = [g_ for g_ in dup["geom"] if isinstance(g_, bmesh.types.BMFace)]
                bmesh.ops.reverse_faces(bm, faces=back)
                bm.normal_update()
                for v_ in {v_ for f_ in back for v_ in f_.verts}:    # 2 mm off the front side: baked AO
                    v_.co += v_.normal * 0.002                         # saw the twin face as a cover (red mouth)
                n_two = len(back)
            loose = [v_ for v_ in bm.verts if not v_.link_faces]
            bmesh.ops.delete(bm, geom=loose, context="VERTS")
            bm.to_mesh(body.data)
            bm.free()
            print("FIT2 reshape drop kept flakes: %d faces dropped, %d faces given a back side" % (len(drop), n_two))
        if "Fangs" in op:
            yc = op.get("CentreYCm", 0) / 100.0
            bm = bmesh.new()
            bm.from_mesh(ob.data)
            dl = bm.verts.layers.deform.verify()
            hg = body.vertex_groups["head"].index
            fg = (body.vertex_groups.get("Fang") or body.vertex_groups.new(name="Fang")).index
            n_ = 0
            for F_ in op["Fangs"]:
                for side in (1, -1):
                    at = Vector((F_["AtCm"][0], F_["AtCm"][1] * side, F_["AtCm"][2])) / 100.0 + Vector((0, yc, 0))
                    d_ = Vector((F_["Dir"][0], F_["Dir"][1] * side, F_["Dir"][2])).normalized()
                    ln, rr = F_["LenCm"] / 100.0, F_["RadiusCm"] / 100.0
                    r_ = bmesh.ops.create_cone(bm, cap_ends=True, segments=8, radius1=rr, radius2=rr * 0.08, depth=ln)
                    vs = r_["verts"]
                    q_ = Vector((0, 0, 1)).rotation_difference(d_)
                    mt = Matrix.Translation(at + d_ * (ln / 2 - 0.02)) @ q_.to_matrix().to_4x4()
                    bmesh.ops.transform(bm, matrix=mt, verts=vs)
                    if ob is body:
                        for v_ in vs:
                            v_[dl][hg] = 1.0
                            v_[dl][fg] = 1.0
                    n_ += 1
            bm.normal_update()
            bm.to_mesh(ob.data)
            bm.free()
            if ob is body:
                print("FIT2 reshape fangs: %d" % n_)
v = np.array([tuple(p.co) for p in body.data.vertices])
print("FIT2 size(m) L=%.3f W=%.3f H=%.3f scale=%.3f" % (*(v.max(0) - v.min(0)), s))
for b in arm_data.bones:
    if b.name in ("thigh_L", "shin_L", "foot_L", "head", "pelvis"):
        print("FIT2 bone %-8s len=%.1fcm head=(%.0f,%.0f,%.0f)" % (b.name, b.length * 100, *(b.head_local * 100)))

bpy.ops.wm.save_as_mainfile(filepath=out)
joints = [tuple(b.head_local) for b in arm_data.bones] + [tuple(b.tail_local) for b in arm_data.bones if not b.children]
dm_views.render(os.path.splitext(out)[0], [body], joints)
print("FIT2 saved", out)
