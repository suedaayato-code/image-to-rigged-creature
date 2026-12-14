"""Step 4: colour the skin and bake it to textures.
The FLUX images are drawn one by one (each angle differs) and the shape was refitted after TripoSG,
so instead of projecting them we build the skin in a material and take only the colours from the
image (raptor_fit.json "Skin"):
  - dark back, lighter sides, pale belly (by which way the surface faces), pale throat
  - dark cross stripes on back and tail, broken up by noise; soft mottling
  - small scales (Voronoi cells) as bumps, with a little brightness variation per scale
Then: UV unwrap, bake BaseColor / Normal (tangent, OpenGL = +Y; flip green in Unreal) / Roughness
to <tex_dir>, and render a lit preview with the baked textures.
Optional, only for species that list them in "Skin" (ideas learned by looking at how game-ready animal assets are textured):
  UVBoost    {"bone": k}: that part's UV islands k times larger (more texels where the eye goes, the head)
  BodyFrame  {"Chain": [head .. tail tip], "NoPlates": [...]}: back / side / belly by the body's own up along the
             chain (an S-shaped neck keeps its belly on the throat), not by the world's up
  Plates     {"Cm", "Edge", "Bump", "Dark", "Seam"}: belly plates across the body (needs BodyFrame)
  Tips       {"Color", "ThickCm": [0 at, 1 at], "Share", "NotBones"}: thin parts (horns, spikes, fins) a paler colour
  Parts      [{"Bones" / "Near" / "Up" / "Box" / "Streak", "Color" (+ "Tint") or "Photo", "Share", "Rough"}]: colour by part
             (Streak with Near: solid near the joint, thinning into tongues of noise toward Near.Cm: flames)
  DetailAO   {"Cm", "Strength", "Gamma"}: dark creases from the untouched image->3D shape (<Name>High)
  Locks      {"MaxIslandCm2", "SkinIslandCm2", "HornCm", "HeadFromXCm", "Face": {"XFromCm", "ZBelowCm"}}: hair from the image->3D triangles
             solid_fill kept (vertex group "Keep"): small pieces reaching further than HornCm from the body are
             horns ("horn"); the rest on the head is mane ("lock"), except the face (in front of XFromCm and below
             ZBelowCm: snout, jaw); behind HeadFromXCm (the neck) only pieces smaller than MaxIslandCm2 are; "CoreHair":
             {"ZAboveCm", "NeckAlongCm", "NeckUp"}: the body's own surface there (higher than ZAboveCm) is hair too,
             and down the back of the neck (facing up more than NeckUp, nearer the snout than NeckAlongCm); each piece's
             hair runs along its long axis, root to tip ("hairdir")
  FurFlow    {"StrandCm", "Stretch", "Bump", "ColorVar", "Parts": [i, ..]}: hair strands along "hairdir" (head to
             tail along the BodyFrame chain, down the legs, along each lock) as bumps and light/dark streaks, on
             the listed Parts (all of the body when Parts is missing). fur_1_shells.py's shells use the same flow
  KeepTwoSided true: solid_fill's kept sheets get a reversed twin (UE draws one side; seen from behind = a hole)
  Mouth      {"Box": [[x0, x1], [y0, y1] or null, [z0, z1]] (cm), "AOCm", "AO": [from, to], "Color"}: inside the
             mouth (deep in the box: little light reaches it, ambient occlusion) flesh, without scales
  Parts "Or": ["lock", ..]: that attribute (or vertex group, such as fit_2's "Fang") also counts as the part
  HideStrip  {"Girths", "Bump", "Edge": [from, to]}: the hide laid flat as one long strip (skin_1_prep.py's T_Strip_*:
             belly at its top and bottom edges, the back's centre line in the middle, head to the right), wrapped
             round the body along the BodyFrame chain, cut open along the belly midline (needs BodyFrame). Across
             the strip = the angle round the bone chain; along it = the distance along the chain divided by the
             girth there, so the scales keep their shape on the thin neck and tail. One picture covers its
             width/height times "Girths" girths. Head and legs keep SkinPhotos; where the chain's weight (not
             the head's) is between Edge[0] and Edge[1] the two blend. "AlongCm": [from, to]: instead, the strip
             comes in by the distance from the snout along the chain (a smooth change, no seam where the head's
             weight ends).
blender -b -P tex_1_bake.py -- <fit3.blend> <out.blend> <raptor_fit.json> <tex_dir>
"""
import bpy, sys, os, json, math
from mathutils import Vector

args = sys.argv[sys.argv.index("--") + 1:]
src, out, cfg_path, tex_dir = args[:4]
S = json.load(open(cfg_path, encoding="utf-8"))["Skin"]
os.makedirs(tex_dir, exist_ok=True)
SIZE = S["TextureSize"]


def lin(hexstr):
    h = hexstr.lstrip("#")
    c = [int(h[i:i + 2], 16) / 255 for i in (0, 2, 4)]
    return tuple(((x + 0.055) / 1.055) ** 2.4 if x > 0.04045 else x / 12.92 for x in c) + (1,)


bpy.ops.wm.open_mainfile(filepath=src)
scene = bpy.context.scene
NAME = json.load(open(cfg_path, encoding="utf-8")).get("Name", "Creature")
body = bpy.data.objects[NAME]
bpy.context.view_layer.objects.active = body
for o in scene.objects:
    o.select_set(o is body)

# ---- kept sheets two-sided (optional "KeepTwoSided"): solid_fill's kept image->3D sheets are open and face
# either way, and UE draws one side only, so a sheet seen from behind is a hole. Each kept face gets a reversed
# twin 1 mm behind it (vertex group KeepBack). Done here, after fit_3 thinned the mesh: twins made before the
# thinning were thinned apart and poked through the front in dark patches.
if S.get("KeepTwoSided") and body.vertex_groups.get("Keep"):
    import bmesh as _bm2
    kgi_, fgi_ = body.vertex_groups["Keep"].index, (body.vertex_groups["Fang"].index if body.vertex_groups.get("Fang") else -1)
    kb_ = (body.vertex_groups.get("KeepBack") or body.vertex_groups.new(name="KeepBack")).index
    bm2 = _bm2.new()
    bm2.from_mesh(body.data)
    dl2 = bm2.verts.layers.deform.active
    kf_ = [f for f in bm2.faces if all(kgi_ in v[dl2] and fgi_ not in v[dl2] for v in f.verts)]
    dup_ = _bm2.ops.duplicate(bm2, geom=kf_)
    back_ = [g for g in dup_["geom"] if isinstance(g, _bm2.types.BMFace)]
    _bm2.ops.reverse_faces(bm2, faces=back_)
    bm2.normal_update()
    for v in {v for f in back_ for v in f.verts}:
        v.co += v.normal * 0.001
        v[dl2][kb_] = 1.0
    bm2.to_mesh(body.data)
    bm2.free()
    print("TEX1 kept sheets two-sided: %d faces got a back" % len(back_))

# ---- UV ----
bpy.ops.object.mode_set(mode="EDIT")
bpy.ops.mesh.select_all(action="SELECT")
bpy.ops.uv.smart_project(angle_limit=math.radians(60), island_margin=0.004, area_weight=0.0, scale_to_bounds=False)
BOOST = S.get("UVBoost")       # {"bone": k}: islands mostly on that bone k times larger before packing
if BOOST:
    import bmesh
    bm_uv = bmesh.from_edit_mesh(body.data)
    uv_l = bm_uv.loops.layers.uv.active
    dl = bm_uv.verts.layers.deform.active
    gidx = {g.name: g.index for g in body.vertex_groups}
    want_k = {gidx[b + s_]: k for b, k in BOOST.items() for s_ in (("L", "R") if b.endswith("_") else ("",))
              if b + s_ in gidx}
    bm_uv.faces.ensure_lookup_table()
    face_uv = [{l.vert.index: l[uv_l].uv.copy() for l in f.loops} for f in bm_uv.faces]
    seen, n_isl, n_up = set(), 0, 0
    for f0 in bm_uv.faces:
        if f0.index in seen:
            continue
        isl, stack = [], [f0]
        seen.add(f0.index)
        while stack:                                   # faces joined by edges whose UVs match on both sides
            f = stack.pop()
            isl.append(f)
            for e in f.edges:
                a_, b_ = e.verts[0].index, e.verts[1].index
                for f2 in e.link_faces:
                    if f2.index in seen:
                        continue
                    u1, u2 = face_uv[f.index], face_uv[f2.index]
                    if (u1[a_] - u2[a_]).length < 1e-6 and (u1[b_] - u2[b_]).length < 1e-6:
                        seen.add(f2.index)
                        stack.append(f2)
        n_isl += 1
        tot, per = 0.0, {}
        for v in {v for f in isl for v in f.verts}:
            for gi_, w in v[dl].items():
                tot += w
                if gi_ in want_k:
                    per[gi_] = per.get(gi_, 0.0) + w
        if not per or sum(per.values()) < 0.5 * tot:
            continue
        k = want_k[max(per, key=per.get)]
        loops = [l for f in isl for l in f.loops]
        c = sum((l[uv_l].uv for l in loops), Vector((0, 0))) / len(loops)
        for l in loops:
            l[uv_l].uv = c + (l[uv_l].uv - c) * k
        n_up += 1
    bmesh.update_edit_mesh(body.data)
    print("TEX1 UV boost: %d of %d islands scaled (%s)" % (n_up, n_isl, BOOST))
bpy.ops.uv.pack_islands(margin=0.004, rotate=True)
bpy.ops.object.mode_set(mode="OBJECT")

# ---- wing membranes (optional): a colour attribute from the weights of the listed bones ----
MEMB = S.get("Membrane")      # {"Bones": [...], "Color": "#..", "Share": 0.8, "Bump": 0.3, "Roughness": 0.5}
if MEMB:
    rig_bones = {b.name for b in bpy.data.objects[NAME + "Rig"].data.bones}
    want = {b + s_ if b.endswith("_") else b for b in MEMB["Bones"] for s_ in ("L", "R")} & rig_bones
    idx = {g.index for g in body.vertex_groups if g.name in want}
    att = body.data.color_attributes.new("membrane", "FLOAT_COLOR", "POINT")
    n_m = 0
    for v in body.data.vertices:
        w = min(1.0, sum(g.weight for g in v.groups if g.group in idx))
        w = max(0.0, min(1.0, (w - 0.35) / 0.4))            # bone weights fade into the body: keep a soft edge
        n_m += w > 0.5
        att.data[v.index].color = (w, w, w, 1)
    print("TEX1 membrane verts=%d of %d (bones %s)" % (n_m, len(body.data.vertices), sorted(want)))

# ---- glow (optional): which part of the body may glow, from the weights of the listed bones ----
GLOW = S.get("Glow")    # {"Color", "Bones", "CavityCm", "From", "To", "Strength", "Eye", "UEStrength"}
if GLOW:
    rig_bones = {b.name for b in bpy.data.objects[NAME + "Rig"].data.bones}
    want_g = {b + s_ if b.endswith("_") else b for b in GLOW["Bones"] for s_ in ("L", "R")} & rig_bones
    idx_g = {g.index for g in body.vertex_groups if g.name in want_g}
    att_g = body.data.color_attributes.new("glowzone", "FLOAT_COLOR", "POINT")
    n_g = 0
    for v in body.data.vertices:
        w = min(1.0, sum(g.weight for g in v.groups if g.group in idx_g))
        n_g += w > 0.5
        att_g.data[v.index].color = (w, w, w, 1)
    print("TEX1 glow zone verts=%d of %d (bones %s)" % (n_g, len(body.data.vertices), sorted(want_g)))

# ---- body frame (optional): the body's own up and the distance along it, from the bone chain ----
BF = S.get("BodyFrame")     # {"Chain": [head bone, neck .., spine .., tail .. tip], "NoPlates": ["head"]}
if BF:
    rb = bpy.data.objects[NAME + "Rig"].data.bones
    chain = BF["Chain"]
    segs, prev_end, s_acc = [], None, 0.0
    for i, bn in enumerate(chain):
        b = rb[bn]
        h_, t_ = b.head_local.copy(), b.tail_local.copy()
        if i == 0:      # the first bone starts at its end away from the next bone (the snout)
            nb = rb[chain[1]]
            shared = min((h_, t_), key=lambda p: min((p - nb.head_local).length, (p - nb.tail_local).length))
            a_, e_ = (t_, h_) if shared is h_ else (h_, t_)
        else:
            a_, e_ = (h_, t_) if (h_ - prev_end).length < (t_ - prev_end).length else (t_, h_)
        ab = e_ - a_
        up = (-ab.normalized()).cross(Vector((0, 1, 0))).normalized()     # forward x left = up, in the bone's own plane
        segs.append((bn, a_, ab, up, s_acc))
        s_acc += ab.length
        prev_end = e_
    gidx = {g.name: g.index for g in body.vertex_groups}
    seg_of = {gidx[s_[0]]: k for k, s_ in enumerate(segs) if s_[0] in gidx}
    noplate = {gidx[bn] for bn in BF.get("NoPlates", []) if bn in gidx}
    head_g = gidx.get("head")
    keep_g = gidx.get("Keep")      # solid_fill's mark, not a bone: counting it halved the kept neck's strip (a square)
    att_u = body.data.color_attributes.new("bodyup", "FLOAT_COLOR", "POINT")
    att_i = body.data.color_attributes.new("bodyinfo", "FLOAT_COLOR", "POINT")
    Zup = Vector((0, 0, 1))
    HS = S.get("HideStrip")
    hide = []        # per vertex: along (m), round-the-chain offset (up, left), chain weight without the head
    for v in body.data.vertices:
        upv, al, wc, wp, wh, wt = Vector((0, 0, 0)), 0.0, 0.0, 0.0, 0.0, 0.0
        ru, rl = 0.0, 0.0
        for g in v.groups:
            if g.group == keep_g:
                continue
            wt += g.weight
            wh += g.weight if g.group == head_g else 0.0
            k = seg_of.get(g.group)
            if k is None:                 # legs: the world's up
                upv += Zup * g.weight
                continue
            _, a_, ab, up, s0 = segs[k]
            t = max(0.0, min(1.0, (v.co - a_).dot(ab) / ab.length_squared))
            upv += up * g.weight
            al += (s0 + t * ab.length) * g.weight
            r_ = v.co - (a_ + t * ab)
            ru += r_.dot(up) * g.weight
            rl += r_.dot(up.cross(ab.normalized())) * g.weight       # up x tailward = the body's left
            wc += g.weight
            wp += g.weight if g.group not in noplate else 0.0
        upv = upv.normalized() if upv.length > 1e-6 else Zup.copy()
        wt = max(wt, 1e-6)
        att_u.data[v.index].color = (upv.x * 0.5 + 0.5, upv.y * 0.5 + 0.5, upv.z * 0.5 + 0.5, 1)
        att_i.data[v.index].color = (al / wc if wc > 0 else 0.0, wp / wt, wh / wt, 1)    # along (m), plates, head
        if HS:
            sw = (wc - wh) / wt
            if HS.get("AlongCm"):     # from the snout: no strip on the face, full strip from the neck on (no seam)
                a0, a1 = HS["AlongCm"][0] / 100.0, HS["AlongCm"][1] / 100.0
                sw = (wc / wt) * max(0.0, min(1.0, ((al / wc if wc > 0 else 0.0) - a0) / (a1 - a0)))
            hide.append((al / wc if wc > 0 else 0.0, ru / max(wc, 1e-6), rl / max(wc, 1e-6), sw))
    print("TEX1 body frame: %d bones, %.2f m from %s to %s" % (len(segs), s_acc, chain[0], chain[-1]))
    if HS:
        import numpy as np
        hd = np.array(hide)
        rad = np.hypot(hd[:, 1], hd[:, 2])
        core = hd[:, 3] > 0.9
        kg_h = body.vertex_groups.get("Keep")     # the kept mane sheets stand out from the neck: not its girth
        if kg_h:
            kgi = kg_h.index
            core &= ~np.array([any(g.group == kgi for g in v.groups) for v in body.data.vertices])
        step = 0.05
        edges = np.arange(0.0, s_acc + step, step)
        girth = np.full(len(edges), np.nan)
        for k, e in enumerate(edges):
            r_k = rad[core & (np.abs(hd[:, 0] - e) < step)]
            if len(r_k) > 20:
                girth[k] = 2 * math.pi * np.median(r_k)
        ok_ = ~np.isnan(girth)
        girth = np.interp(edges, edges[ok_], girth[ok_])
        girth = np.convolve(np.pad(girth, 3, mode="edge"), np.ones(7) / 7, mode="valid")
        girth = np.maximum(girth, HS.get("MinGirthCm", 15) / 100.0)
        img_s = bpy.data.images.load(os.path.join(os.path.dirname(os.path.normpath(tex_dir)), "skin", "T_Strip_Color.png"))
        aspect = img_s.size[0] / img_s.size[1]
        bpy.data.images.remove(img_s)
        # one picture = aspect x Girths girths long: integrate 1 / that length along the chain
        U = np.concatenate([[0.0], np.cumsum(step / (aspect * HS.get("Girths", 1.0) * 0.5 * (girth[1:] + girth[:-1])))])
        u_v = U[-1] - np.interp(hd[:, 0], edges, U)                  # head to the right of the picture (>= 0: colour
                                                                     # attributes keep no negative values)
        ang = np.arctan2(hd[:, 2], hd[:, 1])
        att_h = body.data.color_attributes.new("hidestrip", "FLOAT_COLOR", "POINT")
        for i, (uu, a, w) in enumerate(zip(u_v, ang, hd[:, 3])):
            att_h.data[i].color = (uu, math.cos(a) * 0.5 + 0.5, math.sin(a) * 0.5 + 0.5, w)   # cos / sin: no jump at the belly cut
        print("TEX1 hide strip: girth %.0f..%.0f cm, %.1f pictures from snout to tail tip" % (
            girth.min() * 100, girth.max() * 100, U[-1]))

# ---- thin parts (optional): how thick the body is under each vertex (median of 5 rays inward) ----
TP = S.get("Tips")          # {"Color", "ThickCm": [0 at, 1 at], "Share", "NotBones": [...]}
if TP:
    import statistics
    from mathutils.bvhtree import BVHTree
    bvh_t = BVHTree.FromObject(body, bpy.context.evaluated_depsgraph_get())
    t0, t1 = TP["ThickCm"][0] / 100.0, TP["ThickCm"][1] / 100.0
    rig_bones = {b.name for b in bpy.data.objects[NAME + "Rig"].data.bones}
    not_b = {b + s_ if b.endswith("_") else b for b in TP.get("NotBones", []) for s_ in ("L", "R")} & rig_bones
    idx_nb = {g.index for g in body.vertex_groups if g.name in not_b}
    kg_t = body.vertex_groups.get("Keep")     # solid_fill's kept sheets are thin everywhere: not tips (Locks finds horns)
    if kg_t:
        idx_nb.add(kg_t.index)
    att_t = body.data.color_attributes.new("tipthin", "FLOAT_COLOR", "POINT")
    n_t = 0
    for v in body.data.vertices:
        n_ = v.normal
        tg = n_.orthogonal().normalized()
        bt = n_.cross(tg)
        ds = []
        for d in [-n_] + [(-n_ * math.cos(0.45) + (tg * math.cos(a) + bt * math.sin(a)) * math.sin(0.45)).normalized()
                          for a in (0.0, 1.571, 3.142, 4.712)]:
            hit = bvh_t.ray_cast(v.co - n_ * 0.003, d, 2.0)
            ds.append(hit[3] if hit[0] is not None else 2.0)
        th = statistics.median(ds)
        w = max(0.0, min(1.0, (t0 - th) / (t0 - t1)))
        w = w * w * (3 - 2 * w)
        w *= 1.0 - min(1.0, sum(g.weight for g in v.groups if g.group in idx_nb))
        n_t += w > 0.5
        att_t.data[v.index].color = (w, w, w, 1)
    print("TEX1 thin parts verts=%d of %d (%.0f -> %.0f cm, not on %s)" % (n_t, len(body.data.vertices), t0 * 100, t1 * 100, sorted(not_b)))

# ---- parts (optional): colour by part; "Bones" become a colour attribute like the membranes ----
PARTS = S.get("Parts", [])
for P in PARTS:       # "Or" may also name a vertex group (fit_2's "Fang"): made into an attribute here
    for an in P.get("Or", []):
        vg_ = body.vertex_groups.get(an)
        if vg_ and an not in body.data.color_attributes:
            at_ = body.data.color_attributes.new(an, "FLOAT_COLOR", "POINT")
            for v in body.data.vertices:
                w_ = max((g.weight for g in v.groups if g.group == vg_.index), default=0.0)
                at_.data[v.index].color = (w_, w_, w_, 1)
for i, P in enumerate(PARTS):
    if not P.get("Bones"):
        continue
    rig_bones = {b.name for b in bpy.data.objects[NAME + "Rig"].data.bones}
    want_p = {b + s_ if b.endswith("_") else b for b in P["Bones"] for s_ in ("L", "R")} & rig_bones
    idx_p = {g.index for g in body.vertex_groups if g.name in want_p}
    e0, e1 = P.get("Edge", [0.35, 0.75])
    att_p = body.data.color_attributes.new("part%d" % i, "FLOAT_COLOR", "POINT")
    n_p = 0
    for v in body.data.vertices:
        w = min(1.0, sum(g.weight for g in v.groups if g.group in idx_p))
        w = max(0.0, min(1.0, (w - e0) / (e1 - e0)))
        n_p += w > 0.5
        att_p.data[v.index].color = (w, w, w, 1)
    print("TEX1 part%d verts=%d (bones %s)" % (i, n_p, sorted(want_p)))

# ---- locks and horns (optional), and the hair's direction (FurFlow) ----
LK, FF = S.get("Locks"), S.get("FurFlow")
if LK or FF:
    import bmesh as _bm
    import numpy as np
    from mathutils.bvhtree import BVHTree as _BVH
    me_ = body.data
    nv = len(me_.vertices)
    hdir = np.zeros((nv, 3))
    if BF:      # head to tail along the chain (legs: down)
        for v in me_.vertices:
            d_ = Vector((0, 0, 0))
            for g in v.groups:
                k = seg_of.get(g.group)
                d_ += (segs[k][2].normalized() if k is not None else Vector((0, 0, -1))) * g.weight
            hdir[v.index] = tuple(d_.normalized()) if d_.length > 1e-6 else (0, 0, -1)
    else:
        hdir[:] = (-1, 0, 0)
    lock = np.zeros(nv)
    horn = np.zeros(nv)
    corehair = np.zeros(nv)      # hair on the body's own surface (not the kept locks): fur_1_shells.py grows fur here
    kgi = body.vertex_groups.get("Keep")
    if LK and kgi:
        isk = np.zeros(nv, bool)
        for v in me_.vertices:
            isk[v.index] = any(g.group == kgi.index for g in v.groups)
        bm_ = _bm.new()
        bm_.from_mesh(me_)
        cb = _bm.new()
        vm_ = {}
        for f in bm_.faces:
            if not all(isk[v.index] for v in f.verts):
                try:
                    cb.faces.new([vm_.setdefault(v.index, cb.verts.new(v.co)) for v in f.verts])
                except ValueError:
                    pass
        core_bvh = _BVH.FromBMesh(cb)
        seen, n_l, n_h = set(), 0, 0
        for f0 in bm_.faces:
            if f0.index in seen or not all(isk[v.index] for v in f0.verts):
                continue
            st_, isl = [f0], []
            seen.add(f0.index)
            while st_:
                f = st_.pop()
                isl.append(f)
                for e in f.edges:
                    for g_ in e.link_faces:
                        if g_.index not in seen and all(isk[v.index] for v in g_.verts):
                            seen.add(g_.index)
                            st_.append(g_)
            area = sum(f.calc_area() for f in isl) * 1e4
            vs = list({v.index for f in isl for v in f.verts})
            co_ = np.array([tuple(me_.vertices[i].co) for i in vs])
            dist = np.array([core_bvh.find_nearest(Vector(c))[3] for c in co_]) * 100
            small = area < LK.get("MaxIslandCm2", 1200)
            if area > LK.get("SkinIslandCm2", 1e12):         # a big sheet is the neck's or the face's skin, not hair
                continue
            if dist.max() > LK.get("HornCm", 11) and small:
                horn[vs] = 1
                n_h += 1
            else:
                fc = LK.get("Face", {})
                face = (co_[:, 0] * 100 > fc.get("XFromCm", 1e9)) & (co_[:, 2] * 100 < fc.get("ZBelowCm", -1e9))
                on_head = co_[:, 0] * 100 > LK.get("HeadFromXCm", -1e9)
                hair_v = ~face & (on_head | small)
                lock[np.array(vs)[hair_v]] = 1
                n_l += int(hair_v.any())
                if len(vs) >= 3:        # along the lock's long axis, from the end nearest the body to the far end
                    c0 = co_ - co_.mean(0)
                    ax = np.linalg.svd(c0, full_matrices=False)[2][0]
                    if (co_[dist.argmax()] - co_[dist.argmin()]) @ ax < 0:
                        ax = -ax
                    hdir[vs] = ax
        ch = LK.get("CoreHair")      # the body's own surface under the locks is hair too (no scales between locks)
        if ch:
            fc = LK.get("Face", {})
            n_c = 0
            bup = me_.color_attributes.get("bodyup")
            binf = me_.color_attributes.get("bodyinfo")
            for v in me_.vertices:
                x_, z_ = v.co.x * 100, v.co.z * 100
                face_ = x_ > fc.get("XFromCm", 1e9) and z_ < fc.get("ZBelowCm", -1e9)
                hair_ = (not isk[v.index]) and x_ > LK.get("HeadFromXCm", -1e9) and z_ > ch["ZAboveCm"] and not face_
                if ch.get("NeckAlongCm") and bup and not face_:
                    # down the back of the neck: facing the body's up, closer to the snout than NeckAlongCm
                    u_ = Vector(bup.data[v.index].color[:3]) * 2 - Vector((1, 1, 1))
                    al_ = binf.data[v.index].color[0] * 100        # 0 on the legs (no chain weight): not the neck
                    if 0 < al_ < ch["NeckAlongCm"] and v.normal.dot(u_.normalized()) > ch.get("NeckUp", 0.2):
                        hair_ = True
                if hair_:
                    corehair[v.index] = 1
                    if not lock[v.index]:
                        lock[v.index] = 1
                        n_c += 1
            print("TEX1 core hair verts=%d (above %.0f cm)" % (n_c, ch["ZAboveCm"]))
        print("TEX1 locks %d, horns %d (from the kept image->3D surface)" % (n_l, n_h))
        body.vertex_groups.remove(kgi)
    att_d = me_.color_attributes.new("hairdir", "FLOAT_COLOR", "POINT")
    att_l = me_.color_attributes.new("lock", "FLOAT_COLOR", "POINT")
    att_hn = me_.color_attributes.new("horn", "FLOAT_COLOR", "POINT")
    att_ch = me_.color_attributes.new("corehair", "FLOAT_COLOR", "POINT")
    for i in range(nv):
        att_d.data[i].color = (*(hdir[i] * 0.5 + 0.5), 1)
        att_l.data[i].color = (lock[i], lock[i], lock[i], 1)
        att_hn.data[i].color = (horn[i], horn[i], horn[i], 1)
        att_ch.data[i].color = (corehair[i], corehair[i], corehair[i], 1)
elif body.vertex_groups.get("Keep"):
    body.vertex_groups.remove(body.vertex_groups["Keep"])

# ---- procedural skin ----
mat = bpy.data.materials.new("M_" + NAME + "Skin")
mat.use_nodes = True
nt = mat.node_tree
N, L = nt.nodes, nt.links
for n in list(N):
    N.remove(n)


def node(t, x, y, **kw):
    n = N.new(t)
    n.location = (x, y)
    for k, v in kw.items():
        setattr(n, k, v)
    return n


def math_node(op, a, b=None, x=0, y=0, clamp=False):
    n = node("ShaderNodeMath", x, y, operation=op, use_clamp=clamp)
    for i, v in enumerate((a, b)):
        if v is None:
            continue
        if isinstance(v, (int, float)):
            n.inputs[i].default_value = v
        else:
            L.new(v, n.inputs[i])
    return n.outputs[0]


def mix_col(fac, a, b, x, y):
    n = node("ShaderNodeMix", x, y, data_type="RGBA", blend_type="MIX")
    if isinstance(fac, (int, float)):
        n.inputs["Factor"].default_value = fac
    else:
        L.new(fac, n.inputs["Factor"])
    for sock, v in ((n.inputs[6], a), (n.inputs[7], b)):
        if isinstance(v, tuple):
            sock.default_value = v
        else:
            L.new(v, sock)
    return n.outputs[2]


def smooth(v, lo, hi, x, y):
    n = node("ShaderNodeMapRange", x, y, interpolation_type="SMOOTHSTEP")
    n.inputs[1].default_value, n.inputs[2].default_value = lo, hi
    L.new(v, n.inputs[0])
    return n.outputs[0]


def dist_to(point, x, y):
    n = node("ShaderNodeVectorMath", x, y, operation="DISTANCE")
    L.new(pos, n.inputs[0])
    n.inputs[1].default_value = tuple(point)
    return n.outputs["Value"]


tc = node("ShaderNodeTexCoord", -1600, 0)
geo = node("ShaderNodeNewGeometry", -1600, -300)
sep_n = node("ShaderNodeSeparateXYZ", -1400, -300)
L.new(geo.outputs["Normal"], sep_n.inputs[0])
nz = sep_n.outputs[2]
pos = tc.outputs["Object"]                                     # metres
sep_p = node("ShaderNodeSeparateXYZ", -1400, 100)
L.new(pos, sep_p.inputs[0])

# landmarks from the bones (rest pose; the skin's object space = the rig's space)
from mathutils import Vector
from mathutils.bvhtree import BVHTree
bones = bpy.data.objects[NAME + "Rig"].data.bones
head_x = bones["head"].head_local.x
GROUND_CLAWS = S.get("GroundClawBones", ["toe_"])     # claws at these bones' tips, near the ground
HAND_CLAWS = S.get("HandClawBones", ["hand_"])        # claws around these bones' tips (in the air)
ground_tips = [(s, bones[b + s].tail_local.copy()) for b in GROUND_CLAWS for s in ("L", "R")]
hand_tips = [bones[b + s].tail_local.copy() for b in HAND_CLAWS for s in ("L", "R")]
bvh = BVHTree.FromObject(body, bpy.context.evaluated_depsgraph_get())
ex, ez = S["EyeCm"][0] / 100.0, S["EyeCm"][1] / 100.0
cy = bones["head"].head_local.y
eyes = []
eye_normals = []
for side in (1, -1):
    hit = bvh.ray_cast(Vector((ex, cy + side * 0.5, ez)), Vector((0, -side, 0)))
    eyes.append(hit[0] if hit[0] is not None else Vector((ex, cy + side * 0.04, ez)))
    eye_normals.append(hit[1].normalized() if hit[0] is not None else Vector((0, side, 0)))
print("TEX1 eyes at", [tuple(round(c * 100, 1) for c in e) for e in eyes], "cm")
if BF:
    # facing measured against the body's own up (BodyFrame), so the belly follows the S-shaped neck and the tail
    bu = node("ShaderNodeAttribute", -1800, -500, attribute_name="bodyup")
    dec = node("ShaderNodeVectorMath", -1650, -500, operation="MULTIPLY_ADD")
    L.new(bu.outputs["Vector"], dec.inputs[0])
    dec.inputs[1].default_value = (2, 2, 2)
    dec.inputs[2].default_value = (-1, -1, -1)
    bun = node("ShaderNodeVectorMath", -1500, -500, operation="NORMALIZE")
    L.new(dec.outputs[0], bun.inputs[0])
    dot_ = node("ShaderNodeVectorMath", -1400, -450, operation="DOT_PRODUCT")
    L.new(geo.outputs["Normal"], dot_.inputs[0])
    L.new(bun.outputs[0], dot_.inputs[1])
    nz = dot_.outputs["Value"]
    bi = node("ShaderNodeAttribute", -1800, -650, attribute_name="bodyinfo")
    bi_s = node("ShaderNodeSeparateXYZ", -1650, -650)
    L.new(bi.outputs["Vector"], bi_s.inputs[0])
    b_along, b_plate, b_head = bi_s.outputs[0], bi_s.outputs[1], bi_s.outputs[2]

# zones by facing (on the head, only the underside of the jaw counts as belly)
side_body = smooth(nz, S["SideFrom"], S["SideTo"], -1350, -250)
side_head = smooth(nz, S["HeadBellyFrom"], S["HeadBellyFrom"] + 0.15, -1350, -380)
head_z = bones["head"].head_local.z                               # above this (lips, brow) never belly
side_head = math_node("MAXIMUM", side_head, smooth(sep_p.outputs[2], head_z - 0.01, head_z + 0.01, -1500, -420), -1250, -400)
head_m = smooth(sep_p.outputs[0], head_x - 0.03, head_x + 0.02, -1350, -500)
if BF:
    head_m = smooth(b_head, 0.3, 0.7, -1350, -500)        # a neck reaching forward of the skull is not head
side_mix = node("ShaderNodeMix", -1200, -300, data_type="FLOAT")
L.new(head_m, side_mix.inputs[0])
L.new(side_body, side_mix.inputs[2])
L.new(side_head, side_mix.inputs[3])
side_f = side_mix.outputs[0]                                     # 0 belly .. 1 side
back_f = smooth(nz, S["BackFrom"], S["BackTo"], -1200, -450)    # 0 side .. 1 back
PHOTOS = S.get("SkinPhotos")
skin_dir = os.path.join(os.path.dirname(os.path.normpath(tex_dir)), "skin")


def photo(zone, kind, x, y):
    """skin_1_prep.py's tileable picture, box-projected in object space (one picture = PhotoTileCm)"""
    sc = node("ShaderNodeVectorMath", x - 200, y, operation="SCALE")
    L.new(pos, sc.inputs[0])
    sc.inputs["Scale"].default_value = 100.0 / S["PhotoTileCm"][zone]
    img = bpy.data.images.load(os.path.join(skin_dir, "T_%s_%s.png" % (zone, kind)))
    if kind == "Height":
        img.colorspace_settings.name = "Non-Color"
    t = node("ShaderNodeTexImage", x, y, image=img, projection="BOX", projection_blend=0.3)
    L.new(sc.outputs[0], t.inputs["Vector"])
    return t.outputs["Color"] if kind == "Color" else t.outputs["Color"]


if PHOTOS:
    col = mix_col(side_f, photo("Belly", "Color", -1300, -1100), photo("Side", "Color", -1300, -1250), -1000, -300)
    col = mix_col(back_f, col, photo("Back", "Color", -1300, -1400), -850, -300)
else:
    col = mix_col(side_f, lin(S["Belly"]), lin(S["Side"]), -1000, -300)
    col = mix_col(back_f, col, lin(S["Back"]), -850, -300)
# throat: pale, under the neck/head (front, high, facing down)
soft = S["ThroatSoftness"]                                        # 1 = the old hard edge
throat = math_node("MULTIPLY", smooth(sep_p.outputs[0], 0.30 - 0.04 * (soft - 1), 0.45, -1200, 300),
                   smooth(nz, -0.1 + 0.1 * (soft - 1), -0.6, -1200, 150), -1000, 250)
throat = math_node("MULTIPLY", throat, smooth(sep_p.outputs[2], 0.80 - 0.04 * (soft - 1), 0.95, -1200, 450), -900, 300)
# a ragged edge instead of a painted line
tn = node("ShaderNodeTexNoise", -1300, 380, noise_dimensions="3D")
tn.inputs["Scale"].default_value = 40.0
tn.inputs["Detail"].default_value = 3
L.new(pos, tn.inputs["Vector"])
throat = math_node("MULTIPLY", throat, smooth(tn.outputs["Fac"], 0.3, 0.6, -1150, 380), -850, 330)
# on the head only under the jaw (above the head bone are the lips and brow ledges, which face down too)
not_face = math_node("MAXIMUM", math_node("SUBTRACT", 1.0, head_m, -1100, 520),
                     smooth(sep_p.outputs[2], head_z + 0.005, head_z - 0.01, -1100, 580), -950, 520)
throat = math_node("MULTIPLY", throat, not_face, -800, 350)
col = mix_col(throat, col, lin(S["Throat"]), -700, -200)

# mottling
mot = node("ShaderNodeTexNoise", -1200, 650, noise_dimensions="3D")
mot.inputs["Scale"].default_value = 100.0 / S["MottleCm"]
mot.inputs["Detail"].default_value = 4
L.new(pos, mot.inputs["Vector"])
mot_v = math_node("SUBTRACT", mot.outputs["Fac"], 0.5, -1000, 650)
mot_v = math_node("MULTIPLY", mot_v, S["MottleStrength"] * 2, -850, 650)
mot_v = math_node("ADD", mot_v, 1.0, -700, 650)

# stripes across the back and tail: bands along X, wobbled by noise
wob = node("ShaderNodeTexNoise", -1200, 900, noise_dimensions="3D")
wob.inputs["Scale"].default_value = 6.0
L.new(pos, wob.inputs["Vector"])
xw = math_node("ADD", sep_p.outputs[0], math_node("MULTIPLY", wob.outputs["Fac"], 0.06, -1050, 950), -900, 900)
band = math_node("SINE", math_node("MULTIPLY", xw, 2 * math.pi * 100.0 / S["StripeCm"], -800, 900), None, -650, 900)
band = smooth(band, 0.35, 0.85, -500, 900)
stripe = math_node("MULTIPLY", band, math_node("MULTIPLY", back_f, side_f, -500, 750), -350, 850)
# break the stripes into uneven blotches (real ones are never even bands)
brk = node("ShaderNodeTexNoise", -650, 1050, noise_dimensions="3D")
brk.inputs["Scale"].default_value = 100.0 / (S["StripeCm"] * 0.8)
brk.inputs["Detail"].default_value = 3
L.new(pos, brk.inputs["Vector"])
keep = smooth(brk.outputs["Fac"], 0.5 - S["StripeBreak"] * 0.35, 0.5 + S["StripeBreak"] * 0.1, -500, 1050)
stripe = math_node("MULTIPLY", stripe, keep, -300, 950)
stripe = math_node("MULTIPLY", stripe, S["StripeStrength"], -200, 850)
col = mix_col(stripe, col, lin(S["Stripe"]), -500, -150)

# scales: big on the back, medium on the sides, fine on the belly
def scale_groove(cm, x, y):
    v = node("ShaderNodeTexVoronoi", x, y, voronoi_dimensions="3D", feature="DISTANCE_TO_EDGE")
    v.inputs["Scale"].default_value = 100.0 / cm
    v.inputs["Randomness"].default_value = 0.85
    L.new(pos, v.inputs["Vector"])
    return smooth(v.outputs["Distance"], 0.0, 0.12, x + 200, y)        # 0 in the groove, 1 on the scale


g_mid = scale_groove(S["ScaleCm"], -1400, -800)
g_big = scale_groove(S["BigScaleCm"], -1400, -700)
g_fine = scale_groove(S["FineScaleCm"], -1400, -900)
gm1 = node("ShaderNodeMix", -1050, -850, data_type="FLOAT")
L.new(side_f, gm1.inputs[0]); L.new(g_fine, gm1.inputs[2]); L.new(g_mid, gm1.inputs[3])
gm2 = node("ShaderNodeMix", -950, -800, data_type="FLOAT")
L.new(back_f, gm2.inputs[0]); L.new(gm1.outputs[0], gm2.inputs[2]); L.new(g_big, gm2.inputs[3])
groove = gm2.outputs[0]
if PHOTOS:
    # the photos' own scales instead of the made-up ones
    def h(zone, x, y):
        sep = node("ShaderNodeSeparateColor", x + 150, y)
        L.new(photo(zone, "Height", x, y), sep.inputs[0])
        return sep.outputs[0]
    hm1 = node("ShaderNodeMix", -1050, -1150, data_type="FLOAT")
    L.new(side_f, hm1.inputs[0]); L.new(h("Belly", -1500, -1600), hm1.inputs[2]); L.new(h("Side", -1500, -1700), hm1.inputs[3])
    hm2 = node("ShaderNodeMix", -950, -1150, data_type="FLOAT")
    L.new(back_f, hm2.inputs[0]); L.new(hm1.outputs[0], hm2.inputs[2]); L.new(h("Back", -1500, -1800), hm2.inputs[3])
    groove = math_node("MULTIPLY", hm2.outputs[0], S["PhotoBump"] / max(S["ScaleBump"], 1e-3), -850, -1150)


# the hide laid as one strip along the body (HideStrip): its own colours and scales replace the photos
HS = S.get("HideStrip") if BF else None
if HS:
    ha = node("ShaderNodeAttribute", -2000, -2000, attribute_name="hidestrip")
    hs_ = node("ShaderNodeSeparateXYZ", -1850, -2000)
    L.new(ha.outputs["Vector"], hs_.inputs[0])
    hv = math_node("ARCTAN2", math_node("SUBTRACT", hs_.outputs[2], 0.5, -1750, -2000),
                   math_node("SUBTRACT", hs_.outputs[1], 0.5, -1750, -2100), -1700, -2050)   # angle from the back's centre line
    hv = math_node("ADD", math_node("MULTIPLY", hv, 1.0 / (2 * math.pi), -1600, -2050), 0.5, -1500, -2050)
    huv = node("ShaderNodeCombineXYZ", -1400, -2000)
    L.new(hs_.outputs[0], huv.inputs[0])
    L.new(hv, huv.inputs[1])

    def strip(kind, x, y):
        img = bpy.data.images.load(os.path.join(skin_dir, "T_Strip_%s.png" % kind))
        if kind == "Height":
            img.colorspace_settings.name = "Non-Color"
        t = node("ShaderNodeTexImage", x, y, image=img, extension="REPEAT")
        L.new(huv.outputs[0], t.inputs["Vector"])
        return t.outputs["Color"]

    e0, e1 = HS.get("Edge", [0.5, 0.85])
    hw = smooth(ha.outputs["Alpha"], e0, e1, -1400, -2150)
    col = mix_col(hw, col, strip("Color", -1250, -2000), -1050, -2000)
    hsep = node("ShaderNodeSeparateColor", -1100, -2150)
    L.new(strip("Height", -1250, -2150), hsep.inputs[0])
    strip_h = hsep.outputs[0]
    print("TEX1 hide strip laid along the body (blend at chain weight %.2f..%.2f)" % (e0, e1))


def mix_f(fac, a, b, x, y):
    n = node("ShaderNodeMix", x, y, data_type="FLOAT")
    L.new(fac, n.inputs[0])
    for sock, v in ((n.inputs[2], a), (n.inputs[3], b)):
        if isinstance(v, (int, float)):
            sock.default_value = v
        else:
            L.new(v, sock)
    return n.outputs[0]


def mul_mask(m, v, x, y):
    return v if m is None else math_node("MULTIPLY", m, v, x, y)


if HS:
    groove = mix_f(hw, groove, math_node("MULTIPLY", strip_h, HS.get("Bump", S["PhotoBump"] / max(S["ScaleBump"], 1e-3)),
                                         -950, -2150), -850, -2100)


# belly plates: bands across the body along the chain, on the belly side (BodyFrame)
PL = S.get("Plates")
if PL and BF:
    pw = node("ShaderNodeTexNoise", -1500, 2400, noise_dimensions="3D")
    pw.inputs["Scale"].default_value = 100.0 / (PL["Cm"] * 3)
    L.new(pos, pw.inputs["Vector"])
    alw = math_node("ADD", b_along, math_node("MULTIPLY", math_node("SUBTRACT", pw.outputs["Fac"], 0.5, -1350, 2400),
                                              PL["Cm"] / 100.0 * 0.3, -1250, 2400), -1150, 2400)   # seams not ruler-straight
    ph = math_node("FRACT", math_node("MULTIPLY", alw, 100.0 / PL["Cm"], -1050, 2400), None, -950, 2400)
    edge_ = math_node("MINIMUM", ph, math_node("SUBTRACT", 1.0, ph, -850, 2450), -750, 2400)
    pg = smooth(edge_, 0.0, PL["Edge"], -650, 2400)                    # 0 in the seam .. 1 on the plate
    pmask = math_node("MULTIPLY", math_node("SUBTRACT", 1.0, side_f, -650, 2550), smooth(b_plate, 0.3, 0.7, -650, 2650), -500, 2550)
    seam = math_node("MULTIPLY", math_node("MULTIPLY", math_node("SUBTRACT", 1.0, pg, -500, 2450), pmask, -400, 2450),
                     PL.get("Dark", 0.4), -300, 2450)
    col = mix_col(seam, col, lin(PL.get("Seam", "#000000")), -450, -100)
    groove = mix_f(pmask, groove, math_node("MULTIPLY", pg, PL.get("Bump", 1.0), -400, 2350), -300, 2350)
    print("TEX1 belly plates every %.0f cm" % PL["Cm"])

# thin parts (horns, spikes, fins): paler, smooth (the "tipthin" attribute, measured above)
if TP:
    ta = node("ShaderNodeAttribute", -900, 2700, attribute_name="tipthin")
    tip = math_node("MULTIPLY", ta.outputs["Fac"], TP.get("Share", 1.0), -650, 2700)
    col = mix_col(tip, col, lin(TP["Color"]), -400, -50)
    groove = mix_f(math_node("MULTIPLY", tip, 0.7, -550, 2750), groove, 0.6, -300, 2750)

# parts: mane, tufts, painted flames .. (masks multiplied: bone weights, near a joint, facing, a box, streaks)
part_rough = []
part_masks = []
for i, P in enumerate(PARTS):
    y0 = 3000 + 300 * i
    m = None
    if P.get("Bones"):
        pa = node("ShaderNodeAttribute", -1500, y0, attribute_name="part%d" % i)
        m = pa.outputs["Fac"]
    if P.get("Near"):
        nr, nmask = P["Near"], None
        for bn in nr["Bones"]:
            for s_ in (("L", "R") if bn.endswith("_") else ("",)):
                b = bones[bn + s_]
                pt = b.head_local if nr.get("End", "head") == "head" else b.tail_local
                d = smooth(dist_to(pt, -1500, y0 - 50), nr["Cm"] / 100.0, nr["Cm"] / 200.0, -1350, y0 - 50)
                nmask = d if nmask is None else math_node("MAXIMUM", nmask, d, -1250, y0 - 50)
        if not P.get("Streak"):
            m = mul_mask(m, nmask, -1150, y0)
    if P.get("Up"):         # facing up (body's up with BodyFrame): [from, to], or [a, b, c, d] = 0 at a, 1 from b to c, 0 at d
        up_ = P["Up"]
        m = mul_mask(m, smooth(nz, up_[0], up_[1], -1300, y0 - 100), -1100, y0 - 50)
        if len(up_) == 4:
            m = mul_mask(m, smooth(nz, up_[3], up_[2], -1300, y0 - 120), -1100, y0 - 70)
    for ax, rng in enumerate(P.get("Box") or []):
        if rng:
            lo, hi = rng[0] / 100.0, rng[1] / 100.0
            m = mul_mask(m, smooth(sep_p.outputs[ax], lo - 0.04, lo + 0.04, -1300, y0 - 150), -1050, y0 - 100)
            m = mul_mask(m, smooth(sep_p.outputs[ax], hi + 0.04, hi - 0.04, -1300, y0 - 200), -1000, y0 - 100)
    if P.get("Streak"):
        st = P["Streak"]
        sv = node("ShaderNodeVectorMath", -1400, y0 - 250, operation="MULTIPLY")
        L.new(pos, sv.inputs[0])
        sv.inputs[1].default_value = tuple(100.0 / c for c in st["Cm"])        # long noise along the long axis
        sn = node("ShaderNodeTexNoise", -1250, y0 - 250, noise_dimensions="3D")
        sn.inputs["Scale"].default_value = 1.0
        sn.inputs["Detail"].default_value = 4
        L.new(sv.outputs[0], sn.inputs["Vector"])
        sf = sn.outputs["Fac"]
        if P.get("Near"):
            # flame tongues: solid near the joint, only the noise's peaks further out, nothing past Near.Cm
            sf = math_node("ADD", sf, math_node("MULTIPLY", nmask, st.get("Boost", 0.15), -1150, y0 - 300), -1050, y0 - 300)
            m = mul_mask(m, smooth(nmask, 0.0, 0.2, -1100, y0 - 350), -950, y0 - 350)
        m = mul_mask(m, smooth(sf, st["From"], st["To"], -1100, y0 - 250), -950, y0 - 150)
    for an in P.get("Or", []):
        oa = node("ShaderNodeAttribute", -1150, y0 - 400, attribute_name=an)
        m = oa.outputs["Fac"] if m is None else math_node("MAXIMUM", m, oa.outputs["Fac"], -950, y0 - 400)
    m = math_node("MULTIPLY", m, P.get("Share", 1.0), -900, y0)
    part_masks.append(m)
    if P.get("Photo"):
        col = mix_col(m, col, photo(P["Photo"], "Color", -700, y0), -350, 0 + 20 * i)
        hs_ = node("ShaderNodeSeparateColor", -550, y0 - 100)
        L.new(photo(P["Photo"], "Height", -700, y0 - 100), hs_.inputs[0])
        groove = mix_f(m, groove, math_node("MULTIPLY", hs_.outputs[0], S["PhotoBump"] / max(S["ScaleBump"], 1e-3), -450, y0 - 100),
                       -300, y0)
    elif P.get("Tint"):
        # colour the skin under it (scales and their shading stay): multiply by Color / the Side colour
        tint = tuple(min(4.0, c / max(z, 1e-4)) for c, z in zip(lin(P["Color"])[:3], lin(S["Side"])[:3])) + (1,)
        tm_ = node("ShaderNodeMix", -450, y0 - 50, data_type="RGBA", blend_type="MULTIPLY")
        tm_.inputs["Factor"].default_value = 1.0
        L.new(col, tm_.inputs[6])
        tm_.inputs[7].default_value = tint
        col = mix_col(m, col, tm_.outputs[2], -350, 0 + 20 * i)
    else:
        col = mix_col(m, col, lin(P["Color"]), -350, 0 + 20 * i)
    if "Rough" in P:
        part_rough.append((m, P["Rough"]))
if FF:
    # strands: noise squeezed along the hair's direction (long along it, fine across it)
    hd_ = node("ShaderNodeAttribute", -1800, 4400, attribute_name="hairdir")
    hdv = node("ShaderNodeVectorMath", -1650, 4400, operation="MULTIPLY_ADD")
    L.new(hd_.outputs["Vector"], hdv.inputs[0])
    hdv.inputs[1].default_value = (2, 2, 2)
    hdv.inputs[2].default_value = (-1, -1, -1)
    hdn = node("ShaderNodeVectorMath", -1500, 4400, operation="NORMALIZE")
    L.new(hdv.outputs[0], hdn.inputs[0])
    pd = node("ShaderNodeVectorMath", -1400, 4450, operation="DOT_PRODUCT")
    L.new(pos, pd.inputs[0])
    L.new(hdn.outputs[0], pd.inputs[1])
    sq = node("ShaderNodeVectorMath", -1300, 4400, operation="SCALE")
    L.new(hdn.outputs[0], sq.inputs[0])
    L.new(math_node("MULTIPLY", pd.outputs["Value"], 1.0 - 1.0 / FF.get("Stretch", 10), -1350, 4500), sq.inputs["Scale"])
    psq = node("ShaderNodeVectorMath", -1200, 4400, operation="SUBTRACT")
    L.new(pos, psq.inputs[0])
    L.new(sq.outputs[0], psq.inputs[1])
    strand = node("ShaderNodeTexNoise", -1050, 4400, noise_dimensions="3D")
    strand.inputs["Scale"].default_value = 100.0 / FF.get("StrandCm", 0.5)
    strand.inputs["Detail"].default_value = 2
    L.new(psq.outputs[0], strand.inputs["Vector"])
    sv_ = smooth(strand.outputs["Fac"], 0.3, 0.7, -900, 4400)
    fm = None
    for k in FF.get("Parts", []):
        fm = part_masks[k] if fm is None else math_node("MAXIMUM", fm, part_masks[k], -900, 4300)
    if fm is None:
        fm = math_node("ADD", 1.0, 0.0, -900, 4300)
    groove = mix_f(fm, groove, math_node("MULTIPLY", sv_, FF.get("Bump", 0.4), -750, 4400), -650, 4400)
    cvar = FF.get("ColorVar", 0.2)
    stc = node("ShaderNodeMix", -600, 4300, data_type="RGBA", blend_type="MULTIPLY")
    stc.inputs["Factor"].default_value = 1.0
    L.new(col, stc.inputs[6])
    sval = math_node("ADD", math_node("MULTIPLY", sv_, 2 * cvar, -750, 4250), 1.0 - cvar, -650, 4250)
    scc = node("ShaderNodeCombineColor", -600, 4200)
    for i in range(3):
        L.new(sval, scc.inputs[i])
    L.new(scc.outputs[0], stc.inputs[7])
    col = mix_col(fm, col, stc.outputs[2], -450, 4300)
    print("TEX1 fur flow: strands %.2f cm x%d, on parts %s" % (FF.get("StrandCm", 0.5), FF.get("Stretch", 10), FF.get("Parts", "all")))
MO = S.get("Mouth")
if MO:
    ao_m = node("ShaderNodeAmbientOcclusion", -1500, 5000, samples=16, only_local=True)
    ao_m.inputs["Distance"].default_value = MO.get("AOCm", 12) / 100.0
    mm = smooth(ao_m.outputs["AO"], MO.get("AO", [0.75, 0.45])[0], MO.get("AO", [0.75, 0.45])[1], -1300, 5000)
    for ax, rng in enumerate(MO["Box"]):
        if rng:
            lo, hi = rng[0] / 100.0, rng[1] / 100.0
            mm = math_node("MULTIPLY", mm, smooth(sep_p.outputs[ax], lo - 0.02, lo + 0.02, -1300, 4950 - 50 * ax), -1150, 5000)
            mm = math_node("MULTIPLY", mm, smooth(sep_p.outputs[ax], hi + 0.02, hi - 0.02, -1300, 4900 - 50 * ax), -1050, 5000)
    col = mix_col(mm, col, lin(MO.get("Color", "#6a4442")), -900, 5000)
    groove = mix_f(mm, groove, 0.8, -900, 4950)
    print("TEX1 mouth: flesh where little light reaches, in %s cm" % MO["Box"])
vor_c = node("ShaderNodeTexVoronoi", -1200, -1050, voronoi_dimensions="3D", feature="F1")
vor_c.inputs["Scale"].default_value = 100.0 / S["BigScaleCm"]
L.new(pos, vor_c.inputs["Vector"])
cell = node("ShaderNodeSeparateColor", -1000, -1050)
L.new(vor_c.outputs["Color"], cell.inputs[0])
cell_v = math_node("ADD", math_node("MULTIPLY", cell.outputs[0], 0.0 if PHOTOS else 0.14, -850, -1050), 0.93, -700, -1050)
shade = math_node("MULTIPLY", math_node("ADD", math_node("MULTIPLY", groove, 0.25, -850, -900), 0.75, -700, -900),
                  cell_v, -550, -950)
shade = math_node("MULTIPLY", shade, mot_v, -400, -800)
shade = math_node("MULTIPLY", shade, S["Brightness"], -350, -700)
bright = node("ShaderNodeMix", -300, -300, data_type="RGBA", blend_type="MULTIPLY")
bright.inputs["Factor"].default_value = 1.0
L.new(col, bright.inputs[6])
cv = node("ShaderNodeCombineColor", -450, -650)
for i in range(3):
    L.new(shade, cv.inputs[i])
L.new(cv.outputs[0], bright.inputs[7])
base = bright.outputs[2]

# big soft light/dark patches across the body
pt = node("ShaderNodeTexNoise", -500, 1250, noise_dimensions="3D")
pt.inputs["Scale"].default_value = 100.0 / S["PatchCm"]
pt.inputs["Detail"].default_value = 2
L.new(pos, pt.inputs["Vector"])
patch = math_node("ADD", math_node("MULTIPLY", math_node("SUBTRACT", pt.outputs["Fac"], 0.5, -350, 1250),
                                   S["PatchStrength"] * 2, -250, 1250), 1.0, -150, 1250)
pm = node("ShaderNodeMix", -100, -250, data_type="RGBA", blend_type="MULTIPLY")
pm.inputs["Factor"].default_value = 1.0
L.new(base, pm.inputs[6])
pcv = node("ShaderNodeCombineColor", -200, 1100)
for i in range(3):
    L.new(patch, pcv.inputs[i])
L.new(pcv.outputs[0], pm.inputs[7])
base = pm.outputs[2]

# mud: on the lower legs and feet (patchy), a little on the belly
mn = node("ShaderNodeTexNoise", -500, 1450, noise_dimensions="3D")
mn.inputs["Scale"].default_value = 25.0
mn.inputs["Detail"].default_value = 5
L.new(pos, mn.inputs["Vector"])
mud_h = smooth(sep_p.outputs[2], S["MudHeightCm"] / 100.0, S["MudHeightCm"] / 300.0, -350, 1450)
mud_b = math_node("MULTIPLY", math_node("SUBTRACT", 1.0, side_f, -350, 1550), S["MudBelly"], -250, 1550)
mud = math_node("MAXIMUM", mud_h, mud_b, -150, 1500)
mud = math_node("MULTIPLY", mud, smooth(mn.outputs["Fac"], 0.35, 0.6, -250, 1650), -50, 1500)
mud = math_node("MULTIPLY", mud, S["MudStrength"], 50, 1500)
base = mix_col(mud, base, lin(S["Mud"]), 0, -250)

# cavities: creases between scales and folds go dark; under the body and between the legs a broad shade
ao_s = node("ShaderNodeAmbientOcclusion", -300, 1800, samples=16, only_local=True)
ao_s.inputs["Distance"].default_value = S["CavityCm"] / 100.0
ao_b = node("ShaderNodeAmbientOcclusion", -300, 1950, samples=16, only_local=True)
ao_b.inputs["Distance"].default_value = S["ShadeCm"] / 100.0
cav = math_node("ADD", math_node("MULTIPLY", ao_s.outputs["AO"], S["CavityStrength"], -150, 1800), 1 - S["CavityStrength"], -50, 1800)
shd = math_node("ADD", math_node("MULTIPLY", ao_b.outputs["AO"], S["ShadeStrength"], -150, 1950), 1 - S["ShadeStrength"], -50, 1950)
occ = math_node("MULTIPLY", cav, shd, 50, 1850)
om = node("ShaderNodeMix", 100, -250, data_type="RGBA", blend_type="MULTIPLY")
om.inputs["Factor"].default_value = 1.0
L.new(base, om.inputs[6])
ocv = node("ShaderNodeCombineColor", 100, 1700)
for i in range(3):
    L.new(occ, ocv.inputs[i])
L.new(ocv.outputs[0], om.inputs[7])
base = om.outputs[2]

# less saturated overall (painted colours read as cartoon)
hs = node("ShaderNodeHueSaturation", 200, -250)
hs.inputs["Saturation"].default_value = S["Saturation"]
L.new(base, hs.inputs["Color"])
base = hs.outputs["Color"]


# claws: toe tips near the ground, finger tips
claw = None
kz = max(v.co.z for v in body.data.vertices) / 1.2            # ground band was set for the 1.2 m raptor
for s, tip in ground_tips:
    toe = math_node("MULTIPLY", smooth(sep_p.outputs[0], tip.x - S["ClawCm"] / 100.0, tip.x - S["ClawCm"] / 200.0, -600, -1500),
                    smooth(sep_p.outputs[2], 0.06 * kz, 0.035 * kz, -600, -1600), -450, -1550)
    # keep each foot's claws to its own side, and near this foot (four-legged: hind and fore)
    yside = smooth(sep_p.outputs[1], cy - 0.005 * (1 if s == "L" else -1), cy + 0.01 * (1 if s == "L" else -1), -600, -1700)
    near_x = smooth(sep_p.outputs[0], tip.x - 3 * S["ClawCm"] / 100.0, tip.x - 2.5 * S["ClawCm"] / 100.0, -600, -1750)
    toe = math_node("MULTIPLY", math_node("MULTIPLY", toe, yside, -300, -1550), near_x, -250, -1550)
    claw = toe if claw is None else math_node("MAXIMUM", claw, toe, -100, -1650)
for tip in hand_tips:
    hand = smooth(dist_to(tip, -750, -1800), S["ClawCm"] / 100.0, S["ClawCm"] / 200.0, -600, -1800)
    claw = hand if claw is None else math_node("MAXIMUM", claw, hand, -100, -1650)
memb = None
if MEMB:
    ma = node("ShaderNodeAttribute", -700, -350, attribute_name="membrane")
    memb = math_node("MULTIPLY", ma.outputs["Fac"], MEMB.get("Share", 0.8), -550, -350)
    base = mix_col(memb, base, lin(MEMB["Color"]), -200, -380)
base = mix_col(claw, base, lin(S["Claw"]), -150, -400)

# eyes: lid ring, amber iris, dark pupil
R = S["EyeRadiusCm"] / 100.0
d_eye = math_node("MINIMUM", dist_to(eyes[0], -750, -2000), dist_to(eyes[1], -750, -2100), -600, -2050)
lid = smooth(d_eye, R * S["LidShare"], R * S["IrisShare"], -450, -2000)
iris = smooth(d_eye, R * S["IrisShare"], R * S["IrisShare"] - R * 0.08, -450, -2100)
pupil = smooth(d_eye, R * S["PupilShare"], R * S["PupilShare"] - R * 0.08, -450, -2200)
# a darker socket around the eye, so it sits in the head instead of being painted on
sock = smooth(d_eye, R * S["EyeSocketShare"], R * S["LidShare"], -450, -1900)
base = mix_col(math_node("MULTIPLY", sock, 1 - S["EyeSocketDark"], -300, -1900), base, lin(S["Lid"]), -150, -480)
glow = None
if GLOW:
    # deep hollows (between the ribs, inside the skull) light up from inside, and the eyes
    ao_g = node("ShaderNodeAmbientOcclusion", -300, 2100, samples=16, only_local=True)
    ao_g.inputs["Distance"].default_value = GLOW["CavityCm"] / 100.0
    gz = node("ShaderNodeAttribute", -450, 2250, attribute_name="glowzone")
    hollow = math_node("MULTIPLY", smooth(ao_g.outputs["AO"], GLOW["From"], GLOW["To"], -150, 2100), gz.outputs["Fac"], 0, 2150)
    hollow = math_node("MULTIPLY", hollow, GLOW.get("Strength", 1.0), 100, 2150)
    eye_g = math_node("MULTIPLY", smooth(d_eye, R * S["LidShare"], R * S["IrisShare"], -150, 2300), GLOW.get("Eye", 1.0), 0, 2300)
    glow = math_node("MINIMUM", math_node("MAXIMUM", hollow, eye_g, 200, 2200), 1.0, 300, 2200)
base = mix_col(lid, base, lin(S["Lid"]), -100, -500)
if S.get("EyeImage"):
    # a photo-like eye (FLUX close-up) projected sideways onto each eye's iris disc
    eye_img = bpy.data.images.load(os.path.join(os.path.dirname(os.path.normpath(tex_dir)), S["EyeImage"]))
    ir = R * S["IrisShare"]
    eye_cols = []
    for k, e in enumerate(eyes):
        off = node("ShaderNodeVectorMath", -900, -2300 - 150 * k, operation="SUBTRACT")
        L.new(pos, off.inputs[0])
        off.inputs[1].default_value = tuple(e)
        sp = node("ShaderNodeSeparateXYZ", -750, -2300 - 150 * k)
        L.new(off.outputs[0], sp.inputs[0])
        u = math_node("ADD", math_node("MULTIPLY", sp.outputs[0], (1 if k == 0 else -1) / (2 * ir), -600, -2300 - 150 * k), 0.5, -500, -2300 - 150 * k)
        v = math_node("ADD", math_node("MULTIPLY", sp.outputs[2], 1 / (2 * ir), -600, -2350 - 150 * k), 0.5, -500, -2350 - 150 * k)
        uv = node("ShaderNodeCombineXYZ", -400, -2300 - 150 * k)
        L.new(u, uv.inputs[0]); L.new(v, uv.inputs[1])
        t = node("ShaderNodeTexImage", -300, -2300 - 150 * k, image=eye_img, extension="EXTEND")
        L.new(uv.outputs[0], t.inputs["Vector"])
        eye_cols.append(t.outputs["Color"])
    which = smooth(sep_p.outputs[1], cy - 0.002, cy + 0.002, -300, -2600)   # 1 on eyes[0]'s side (+Y)
    eye_c = mix_col(which, eye_cols[1], eye_cols[0], -150, -2450)
    base = mix_col(iris, base, eye_c, -50, -550)
else:
    base = mix_col(iris, base, lin(S["Iris"]), -50, -550)
    base = mix_col(pupil, base, lin(S["Pupil"]), 0, -600)

bump = node("ShaderNodeBump", -300, -1200)
bump.inputs["Strength"].default_value = S["ScaleBump"]
bump.inputs["Distance"].default_value = 0.002
L.new(groove, bump.inputs["Height"])
# wrinkles: bands across the joints (legs bend about Y, so their bands run along Z; neck/tail/arms along X)
reach = S["WrinkleReachCm"] / 100.0


def near(bone_names, x, y):
    m = None
    for i, bn in enumerate(bone_names):
        for s_ in (("L", "R") if bn.endswith("_") else ("",)):
            b = bones[bn + s_]
            v = smooth(dist_to(b.head_local, x - 150, y - 40 * i), reach, reach * 0.3, x, y - 40 * i)
            m = v if m is None else math_node("MAXIMUM", m, v, x + 100, y - 40 * i)
    return m


def wave(direction, x, y):
    w = node("ShaderNodeTexWave", x, y, wave_type="BANDS", bands_direction=direction)
    w.inputs["Scale"].default_value = 2 * math.pi * 100.0 / (10.0 * S["WrinkleCm"])   # Blender bands: period = 2pi / (10 * scale)
    w.inputs["Distortion"].default_value = 6.0
    w.inputs["Detail"].default_value = 3.0
    L.new(pos, w.inputs["Vector"])
    return w.outputs["Fac"]


w_leg = near(["shin_", "foot_", "toe_"], -900, -2400)
w_body = near(["neck1", "neck2", "tail1", "forearm_", "hand_"], -900, -2700)
wr = math_node("ADD", math_node("MULTIPLY", w_leg, wave("Z", -700, -2400), -550, -2400),
               math_node("MULTIPLY", w_body, wave("X", -700, -2700), -550, -2700), -400, -2550)
w_mask = math_node("MINIMUM", math_node("ADD", w_leg, w_body, -500, -2850), 1.0, -400, -2850)

# roughness: dry back, softer belly, wet snout tip; creases a bit rougher
rb = node("ShaderNodeMix", -500, -1350, data_type="FLOAT")
L.new(back_f, rb.inputs[0]); rb.inputs[2].default_value = S["RoughBelly"]; rb.inputs[3].default_value = S["RoughBack"]
snout_x = bones["head"].tail_local.x
snout = smooth(sep_p.outputs[0], snout_x - S["SnoutCm"] / 100.0, snout_x - S["SnoutCm"] / 300.0, -650, -1450)
rs = node("ShaderNodeMix", -400, -1350, data_type="FLOAT")
L.new(snout, rs.inputs[0]); L.new(rb.outputs[0], rs.inputs[2]); rs.inputs[3].default_value = S["RoughSnout"]
rough = math_node("ADD", math_node("MULTIPLY", groove, -0.1, -450, -1300), rs.outputs[0], -300, -1350)
rough = math_node("ADD", rough, 0.05, -250, -1350)
# glossy eyes, slightly shiny claws; eyes and claws without scale bumps
rough = math_node("SUBTRACT", rough, math_node("MULTIPLY", iris, 0.6, -250, -1450), -150, -1400)
rough = math_node("SUBTRACT", rough, math_node("MULTIPLY", claw, 0.25, -250, -1500), -100, -1450)
for k_, (m_, r_) in enumerate(part_rough):       # a part's own roughness (gold a little less matte)
    rough = mix_f(m_, rough, r_, -50 + 30 * k_, -1450)
flat = math_node("SUBTRACT", 1.0, math_node("MAXIMUM", lid, claw, -450, -1250), -350, -1250)
# height = scales, giving way to wrinkles at the joints; eyes and claws stay smooth
sc_h = math_node("MULTIPLY", groove, math_node("SUBTRACT", 1.0, math_node("MULTIPLY", w_mask, 0.7, -450, -2950), -350, -2950), -300, -2900)
wr_h = math_node("MULTIPLY", wr, S["WrinkleBump"] / max(S["ScaleBump"], 1e-3), -300, -2550)
height = math_node("ADD", sc_h, wr_h, -200, -2700)
if memb is not None:     # thin skin: softer scales, smoother sheen
    flat = math_node("MULTIPLY", flat, math_node("SUBTRACT", 1.0, math_node("MULTIPLY", memb, 1 - MEMB.get("Bump", 0.3), -450, -1150), -400, -1150), -330, -1150)
    rm_ = node("ShaderNodeMix", -250, -1500, data_type="FLOAT")
    L.new(memb, rm_.inputs[0]); L.new(rough, rm_.inputs[2]); rm_.inputs[3].default_value = MEMB.get("Roughness", 0.5)
    rough = rm_.outputs[0]
L.new(math_node("MULTIPLY", height, flat, -320, -1200), bump.inputs["Height"])

bsdf = node("ShaderNodeBsdfPrincipled", 0, -300)
L.new(base, bsdf.inputs["Base Color"])
L.new(bump.outputs[0], bsdf.inputs["Normal"])
L.new(rough, bsdf.inputs["Roughness"])
outn = node("ShaderNodeOutputMaterial", 300, -300)
L.new(bsdf.outputs[0], outn.inputs["Surface"])
body.data.materials.clear()
body.data.materials.append(mat)

# ---- bake ----
scene.render.engine = "CYCLES"
try:
    prefs = bpy.context.preferences.addons["cycles"].preferences
    for dev_type in ("OPTIX", "CUDA"):
        try:
            prefs.compute_device_type = dev_type
            prefs.get_devices()
            if any(d.type == dev_type for d in prefs.devices):
                for d in prefs.devices:
                    d.use = d.type == dev_type
                scene.cycles.device = "GPU"
                print("TEX1 bake device", dev_type)
                break
        except TypeError:
            continue
except Exception as e:
    print("TEX1 GPU setup failed, CPU", e)
scene.cycles.samples = 8
scene.render.bake.margin = S["UVMarginPx"]


def bake(kind, name, colorspace, **kw):
    img = bpy.data.images.new(name, SIZE, SIZE, alpha=False, float_buffer=False)
    img.colorspace_settings.name = colorspace
    tnode = N.new("ShaderNodeTexImage")
    tnode.image = img
    N.active = tnode          # (changing node selection here makes the bake come out black in Blender 5.3)
    bpy.ops.object.bake(type=kind, **kw)
    px = img.pixels[:]
    mean = [sum(px[c::4 * 97]) / len(px[c::4 * 97]) for c in range(3)]
    print("TEX1 %s mean rgb=(%.3f,%.3f,%.3f)" % (name, *mean))
    if max(mean) < 1e-4:
        raise RuntimeError("bake of %s came out black" % name)
    img.filepath_raw = os.path.join(tex_dir, name + ".png")
    img.file_format = "PNG"
    img.save()
    N.remove(tnode)
    print("TEX1 baked", name)
    return img


high = bpy.data.objects.get(NAME + "High")
if high is not None:
    # surface detail of the untouched image->3D shape -> tangent normals on the thinned skin, then
    # fed into the bump node so the final normal map carries both (shape detail + scales)
    kk = max(v.co.z for v in body.data.vertices) / 1.2
    high.hide_render = False
    for o in scene.objects:
        o.select_set(o in (body, high))
    bpy.context.view_layer.objects.active = body
    img_d = bake("NORMAL", "T_" + NAME + "_Detail", "Non-Color", normal_space="TANGENT",
                 use_selected_to_active=True, cage_extrusion=0.015 * kk, max_ray_distance=0.03 * kk)
    td = node("ShaderNodeTexImage", -700, -1300, image=img_d)
    nm = node("ShaderNodeNormalMap", -500, -1300)
    nm.inputs["Strength"].default_value = S.get("DetailStrength", 1.0)
    L.new(td.outputs["Color"], nm.inputs["Color"])
    L.new(nm.outputs["Normal"], bump.inputs["Normal"])
    DAO = S.get("DetailAO")
    if DAO:
        # creases of the untouched shape go dark (as game animal assets do: a separate AO from the detailed sculpt). Only Local: the
        # detailed shape shades itself, the thinned skin around it does not count
        am = bpy.data.materials.new("M_AOOnly")
        am.use_nodes = True
        an, al_ = am.node_tree.nodes, am.node_tree.links
        for n_ in list(an):
            an.remove(n_)
        ao_d = an.new("ShaderNodeAmbientOcclusion")
        ao_d.samples, ao_d.only_local = 32, True
        ao_d.inputs["Distance"].default_value = DAO["Cm"] / 100.0
        em_d = an.new("ShaderNodeEmission")
        al_.new(ao_d.outputs["AO"], em_d.inputs["Color"])
        al_.new(em_d.outputs[0], an.new("ShaderNodeOutputMaterial").inputs["Surface"])
        high.data.materials.clear()
        high.data.materials.append(am)
        img_ao = bake("EMIT", "T_" + NAME + "_DetailAO", "Non-Color", use_selected_to_active=True,
                      cage_extrusion=0.015 * kk, max_ray_distance=0.03 * kk)
        # where the ray from the cage found nothing the bake leaves black: no detail there, so no shade
        import numpy as np
        px = np.empty(SIZE * SIZE * 4, np.float32)
        img_ao.pixels.foreach_get(px)
        px = px.reshape(-1, 4)
        miss = px[:, 0] < 0.004
        px[miss, :3] = 1.0
        img_ao.pixels.foreach_set(px.ravel())
        img_ao.save()
        print("TEX1 DetailAO: no hit -> no shade on %.1f%% of the picture (most of it outside the UV islands)" % (100 * miss.mean()))
        tao = node("ShaderNodeTexImage", 300, 1600, image=img_ao)
        aov = math_node("POWER", tao.outputs["Color"], DAO.get("Gamma", 1.0), 450, 1600)
        aof = math_node("ADD", math_node("MULTIPLY", aov, DAO["Strength"], 550, 1600), 1 - DAO["Strength"], 650, 1600)
        acv = node("ShaderNodeCombineColor", 750, 1600)
        for i in range(3):
            L.new(aof, acv.inputs[i])
        amx = node("ShaderNodeMix", 850, -250, data_type="RGBA", blend_type="MULTIPLY")
        amx.inputs["Factor"].default_value = 1.0
        L.new(base, amx.inputs[6])
        L.new(acv.outputs[0], amx.inputs[7])
        L.new(amx.outputs[2], bsdf.inputs["Base Color"])
    bpy.data.objects.remove(high)
    for o in scene.objects:
        o.select_set(o is body)
    bpy.context.view_layer.objects.active = body
img_c = bake("DIFFUSE", "T_" + NAME + "_BaseColor", "sRGB", pass_filter={"COLOR"})
img_n = bake("NORMAL", "T_" + NAME + "_Normal", "Non-Color", normal_space="TANGENT")
img_r = bake("ROUGHNESS", "T_" + NAME + "_Roughness", "Non-Color")
img_e = None
if glow is not None:
    ge = node("ShaderNodeMix", 300, 2200, data_type="RGBA")
    L.new(glow, ge.inputs[0])
    ge.inputs[6].default_value = (0, 0, 0, 1)
    ge.inputs[7].default_value = lin(GLOW["Color"])
    L.new(ge.outputs[2], bsdf.inputs["Emission Color"])
    bsdf.inputs["Emission Strength"].default_value = 1.0
    img_e = bake("EMIT", "T_" + NAME + "_Emissive", "sRGB")

# ---- swap to a material that uses the baked textures (what the game will see) ----
gm = bpy.data.materials.new("M_" + NAME)
gm.use_backface_culling = True      # like UE's one-sided material: the kept sheets' back sides do not fight
gm.use_nodes = True
g = gm.node_tree
bs = g.nodes["Principled BSDF"]
tc_ = g.nodes.new("ShaderNodeTexImage"); tc_.image = img_c
tn_ = g.nodes.new("ShaderNodeTexImage"); tn_.image = img_n
tr_ = g.nodes.new("ShaderNodeTexImage"); tr_.image = img_r
nm = g.nodes.new("ShaderNodeNormalMap")
g.links.new(tc_.outputs[0], bs.inputs["Base Color"])
g.links.new(tr_.outputs[0], bs.inputs["Roughness"])
g.links.new(tn_.outputs[0], nm.inputs["Color"])
g.links.new(nm.outputs[0], bs.inputs["Normal"])
if img_e is not None:
    te_ = g.nodes.new("ShaderNodeTexImage"); te_.image = img_e
    g.links.new(te_.outputs[0], bs.inputs["Emission Color"])
    bs.inputs["Emission Strength"].default_value = GLOW.get("PreviewStrength", 3.0)
body.data.materials.clear()
body.data.materials.append(gm)


# ---- eyeballs: a small glossy ball in each socket with the photo-like eye (own material slot) ----
if S.get("EyeImage"):
    em = bpy.data.materials.new("M_" + NAME + "Eye")
    em.use_nodes = True
    eb = em.node_tree.nodes["Principled BSDF"]
    et = em.node_tree.nodes.new("ShaderNodeTexImage")
    et.image = eye_img
    em.node_tree.links.new(et.outputs[0], eb.inputs["Base Color"])
    eb.inputs["Roughness"].default_value = S["EyeballRoughness"]
    ball_r = R * S["EyeballShare"]
    for k, (e, n_) in enumerate(zip(eyes, eye_normals)):
        centre = e - n_ * ball_r * S["EyeballInset"]
        bpy.ops.mesh.primitive_uv_sphere_add(segments=32, ring_count=16, radius=ball_r, location=centre)
        ball = bpy.context.active_object
        ball.name = NAME + "Eye%d" % k
        ball.data.materials.append(em)
        uvl = ball.data.uv_layers.active or ball.data.uv_layers.new()
        # project the picture along the way the eye looks (the surface normal), keeping its up = world up
        up = (Vector((0, 0, 1)) - n_ * n_.z).normalized()
        across = up.cross(n_)                                                       # head-forward on one side, back on the other
        for poly in ball.data.polygons:
            for li in poly.loop_indices:
                co = ball.data.vertices[ball.data.loops[li].vertex_index].co          # local, centred
                uvl.data[li].uv = (co.dot(across) / (2 * ball_r) + 0.5, co.dot(up) / (2 * ball_r) + 0.5)
        vg = ball.vertex_groups.new(name="head")
        vg.add(list(range(len(ball.data.vertices))), 1.0, "REPLACE")
        bpy.ops.object.shade_smooth()
    # join the balls into the body (body stays active, so it keeps its name, armature modifier and slot 0)
    for o in scene.objects:
        o.select_set(o.name.startswith(NAME + "Eye") or o is body)
    bpy.context.view_layer.objects.active = body
    bpy.ops.object.join()
    print("TEX1 eye normals", [tuple(round(c, 2) for c in n) for n in eye_normals])
    print("TEX1 eyeballs radius %.1f cm, inset %.0f%%, slots %s" % (ball_r * 100, S["EyeballInset"] * 100,
                                                                   [m.name for m in body.data.materials]))

# ---- teeth: image->3D leaves almost none, so curved cones hang from the upper lip line (own material slot) ----
TE = S.get("Teeth")
if TE:
    import bmesh
    tm = bpy.data.materials.new("M_" + NAME + "Tooth")
    tm.use_nodes = True
    tb = tm.node_tree.nodes["Principled BSDF"]
    tb.inputs["Base Color"].default_value = lin(TE["Color"])
    tb.inputs["Roughness"].default_value = TE["Roughness"]
    bm = bmesh.new()
    placed = 0
    lmin = lmax = 0.0

    def tooth_row(R, up):
        """one row of teeth along R["LineCm"]; up=True: on the lower jaw, pointing up"""
        global placed, lmin, lmax
        line = [Vector((p[0] / 100.0, 0, p[1] / 100.0)) for p in R["LineCm"]]     # side view, front -> back
        seg = [(line[i + 1] - line[i]).length for i in range(len(line) - 1)]
        total = sum(seg)

        def on_line(t):
            d = t * total
            for i, s_ in enumerate(seg):
                if d <= s_ or i == len(seg) - 1:
                    return line[i].lerp(line[i + 1], min(1.0, d / s_))
                d -= s_

        r0, root, n_t = R["RadiusCm"] / 100.0, R["RootCm"] / 100.0, R["Count"]
        lmin, lmax = R["LengthCm"][0] / 100.0, R["LengthCm"][1] / 100.0
        for side in (1, -1):
            for i in range(n_t):
                t = R["From"] + (R["To"] - R["From"]) * i / (n_t - 1)
                ln = max(lmin, lmax * (1 - abs(t - R["LongestAt"]) * 1.3))     # longest a little behind the snout
                p = on_line(t)
                hit = bvh.ray_cast(Vector((p.x, cy + side * 0.8, p.z)), Vector((0, -side, 0)))
                if hit[0] is None:
                    continue
                base = hit[0] - Vector((0, side * r0 * R["Inset"], 0))
                rings = []
                for k in range(7):                                    # from the root (inside the lip) to the tip
                    u = k / 6
                    z = root - (root + ln) * u
                    off = Vector((-R["CurveCm"] / 100.0 * u * u, -side * 0.15 * ln * u, z))   # curves back, a little in
                    off += Vector((0, -side * max(0.0, z) / root * r0 * R.get("RootIn", 1.5), 0))   # root leans into the head
                    if up:
                        off.z = -off.z
                    c = base + off
                    rad = r0 * (1 - u) ** R.get("Taper", 0.8) if k < 6 else 0.0
                    flat = 0.65                                       # blade-like across the jaw
                    ring = [bm.verts.new(c + Vector((rad * math.cos(a), rad * flat * math.sin(a), 0)))
                            for a in [2 * math.pi * j / 8 for j in range(8)]] if k < 6 else [bm.verts.new(c)]
                    rings.append(ring)
                for a_, b_ in zip(rings[:-2], rings[1:-1]):
                    for j in range(8):
                        bm.faces.new((a_[j], a_[(j + 1) % 8], b_[(j + 1) % 8], b_[j]))
                for j in range(8):
                    bm.faces.new((rings[-2][j], rings[-2][(j + 1) % 8], rings[-1][0]))
                bm.faces.new(list(reversed(rings[0])))
                placed += 1

    tooth_row(TE, False)
    if TE.get("Lower"):
        tooth_row(dict(TE, **TE["Lower"]), True)
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces[:])
    tme = bpy.data.meshes.new(NAME + "Teeth")
    bm.to_mesh(tme)
    bm.free()
    teeth = bpy.data.objects.new(NAME + "Teeth", tme)
    scene.collection.objects.link(teeth)
    tme.materials.append(tm)
    tme.uv_layers.new()
    vg = teeth.vertex_groups.new(name="head")
    vg.add(list(range(len(tme.vertices))), 1.0, "REPLACE")
    for poly in tme.polygons:
        poly.use_smooth = True
    for o in scene.objects:
        o.select_set(o is teeth or o is body)
    bpy.context.view_layer.objects.active = body
    bpy.ops.object.join()
    print("TEX1 teeth %d, length %.0f..%.0f cm, slots %s" % (placed, lmin * 100, lmax * 100,
                                                            [m.name for m in body.data.materials]))
bpy.ops.wm.save_as_mainfile(filepath=out)

# ---- lit preview ----
scene.render.engine = "BLENDER_EEVEE_NEXT" if "BLENDER_EEVEE_NEXT" in [e.identifier for e in bpy.types.RenderSettings.bl_rna.properties["engine"].enum_items] else "BLENDER_EEVEE"
scene.render.resolution_x, scene.render.resolution_y = 1600, 1000
w = scene.world or bpy.data.worlds.new("w")
scene.world = w
w.use_nodes = True
w.node_tree.nodes["Background"].inputs[0].default_value = (0.55, 0.6, 0.68, 1)
w.node_tree.nodes["Background"].inputs[1].default_value = 0.8
sun = bpy.data.objects.new("sun", bpy.data.lights.new("sun", "SUN"))
sun.data.energy = 3.5
sun.rotation_euler = (math.radians(50), 0, math.radians(-35))
scene.collection.objects.link(sun)
cam = bpy.data.objects.new("pcam", bpy.data.cameras.new("pcam"))
scene.collection.objects.link(cam)
scene.camera = cam
cam.data.lens = 50
from mathutils import Vector
k = max(v.co.z for v in body.data.vertices) / 1.2      # cameras were placed for the 1.2 m raptor
eye = Vector((ex, 0, ez))
for name, loc, look in (("side", Vector((0.0, -4.2, 0.75)) * k, Vector((-0.1, 0, 0.6)) * k),
                        ("front34", Vector((2.2, -2.2, 1.2)) * k, Vector((0.1, 0, 0.7)) * k),
                        ("head", eye + Vector((0.68, -0.75, 0.035)) * k, eye + Vector((-0.02, 0, -0.115)) * k)):
    cam.location = loc
    d = look - loc
    cam.rotation_euler = d.to_track_quat("-Z", "Y").to_euler()
    scene.render.filepath = os.path.join(tex_dir, "preview_%s.png" % name)
    bpy.ops.render.render(write_still=True)
print("TEX1 saved", out)
