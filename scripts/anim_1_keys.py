"""Step 5: control bones and six animations written as formulas, then an FBX for Unreal.
- adds a root bone at the origin (everything hangs from it), and per leg an IK target at the ball of
  the foot (ik_ball_*), with the ankle target (ik_ankle_*) as its child, plus a knee pole.
  shin: IK to the ankle; foot: aims at the ball; toe: copies the ball target's rotation.
  Moving/tilting ik_ball = foot placement and heel lift; the leg follows.
- Walk / Run: in place. Each foot goes back at the ground speed while on the ground (no sliding
  at SpeedMps) and swings forward on an arc. Hips bob and sway, tail and head counter-move.
- Idle (breathing, looking around), Attack (quick crouch, lunge-bite with a claw swipe, longer
  follow-through), Jump (tucked in-air loop), Death (stagger and fall onto the left side).
- Writes <out>.blend, <out>.fbx (deform bones only, all actions) and <out>_sheet.png (frames of each).
blender -b -P anim_1_keys.py -- <tex1.blend> <out base path> <raptor_fit.json>
"""
import bpy, sys, os, json, math
from mathutils import Vector, Matrix, Quaternion

args = sys.argv[sys.argv.index("--") + 1:]
src, out_base, cfg_path = args[:3]
A = json.load(open(cfg_path, encoding="utf-8"))["Anim"]
FPS = A["Fps"]
SZ = A.get("SizeScale", 1.0)   # fixed distances below were set for the 1.2 m raptor; x this for other sizes

bpy.ops.wm.open_mainfile(filepath=src)
scene = bpy.context.scene
scene.render.fps = FPS
NAME = json.load(open(cfg_path, encoding="utf-8")).get("Name", "Creature")
rig = bpy.data.objects[NAME + "Rig"]
body = bpy.data.objects[NAME]
arm = rig.data
X, Y, Z = Vector((1, 0, 0)), Vector((0, 1, 0)), Vector((0, 0, 1))

# ---------------- control bones ----------------
bpy.context.view_layer.objects.active = rig
for o in scene.objects:
    o.select_set(o is rig)
bpy.ops.object.mode_set(mode="EDIT")
eb = arm.edit_bones
root = eb.new("root")
root.head, root.tail = (0, 0, 0), (0, 0.15, 0)
eb["pelvis"].parent = root
for s in ("L", "R"):
    toe = eb["toe_" + s]
    ball = eb.new("ik_ball_" + s)
    ball.head, ball.tail, ball.roll = toe.head.copy(), toe.tail.copy(), toe.roll
    ball.parent = root
    ankle = eb.new("ik_ankle_" + s)
    a = eb["foot_" + s].head.copy()
    ankle.head, ankle.tail = a, a + Vector((0, 0, 0.05))
    ankle.parent = ball
    knee = eb["shin_" + s].head.copy()
    pole = eb.new("pole_" + s)
    pole.head, pole.tail = knee + Vector((0.45 * SZ, 0, 0)), knee + Vector((0.5 * SZ, 0, 0))
    pole.parent = root
    for b in (ball, ankle, pole):
        b.use_deform = False
bpy.ops.object.mode_set(mode="POSE")
pb = rig.pose.bones
for p in pb:
    p.rotation_mode = "QUATERNION"


def knee_pos(s):
    bpy.context.view_layer.update()
    return Vector(pb["shin_" + s].head)


for s in ("L", "R"):
    rest_knee = knee_pos(s)
    ik = pb["shin_" + s].constraints.new("IK")
    ik.target, ik.subtarget = rig, "ik_ankle_" + s
    ik.pole_target, ik.pole_subtarget = rig, "pole_" + s
    ik.chain_count = 2
    best = None
    for deg in range(-180, 180, 3):
        ik.pole_angle = math.radians(deg)
        err = (knee_pos(s) - rest_knee).length
        if best is None or err < best[0]:
            best = (err, deg)
    ik.pole_angle = math.radians(best[1])
    dt = pb["foot_" + s].constraints.new("DAMPED_TRACK")
    dt.target, dt.subtarget = rig, "ik_ball_" + s
    cr = pb["toe_" + s].constraints.new("COPY_ROTATION")
    cr.target, cr.subtarget = rig, "ik_ball_" + s
    print("ANIM1 leg %s pole_angle=%d knee drift=%.2fcm" % (s, best[1], best[0] * 100))

REST = {b.name: b.matrix_local.to_3x3() for b in arm.bones}


def q_world(bone, axis, deg):
    """rotation about a world axis, expressed in the bone's own rest frame"""
    la = (REST[bone].inverted() @ axis).normalized()
    return Quaternion(la, math.radians(deg))


def l_world(bone, offset):
    return REST[bone].inverted() @ offset


# ---------------- keying ----------------
ALL = [p.name for p in pb]


def key(frame, rot=None, loc=None):
    """rot: {bone: [(world_axis, deg), ...]}, loc: {bone: world offset Vector}. Unlisted bones rest."""
    rot, loc = rot or {}, loc or {}
    for name in ALL:
        p = pb[name]
        q = Quaternion()
        for axis, deg in rot.get(name, []):
            q = q_world(name, axis, deg) @ q
        p.rotation_quaternion = q
        p.location = l_world(name, loc.get(name, Vector()))
        p.keyframe_insert("rotation_quaternion", frame=frame)
        p.keyframe_insert("location", frame=frame)


def new_action(name):
    act = bpy.data.actions.new(NAME + "_" + name)
    act.use_fake_user = True
    rig.animation_data_create()
    rig.animation_data.action = act
    return act


def smooth01(t):
    t = max(0.0, min(1.0, t))
    return t * t * (3 - 2 * t)


TAIL = ["tail%d" % i for i in range(1, 8)]
SPINE = ["spine1", "chest"]
NECK = ["neck1", "neck2"]


def tail_wave(phase, sway_deg, pitch_deg=0.0, lag=0.12):
    r = {}
    for i, t in enumerate(TAIL):
        w = 0.6 + 0.4 * i / len(TAIL)
        r[t] = [(Z, sway_deg * w * math.sin(2 * math.pi * (phase - lag * i))), (Y, pitch_deg * w)]
    return r


def merge(*ds):
    out = {}
    for d in ds:
        for k, v in d.items():
            out.setdefault(k, []).extend(v)
    return out


ACTIONS = []


# ---------------- Walk / Run ----------------
def gait(name, g, run):
    act = new_action(name)
    T, v, D = g["Seconds"], g["SpeedMps"], g["Stance"]
    n = round(T * FPS)
    a = v * D * T / 2                                  # half the ground sweep of one foot
    for f in range(n + 1):
        p = f / n
        rot, loc = {}, {}
        for s, off in (("L", 0.0), ("R", 0.5)):
            q = (p + off) % 1.0
            if q < D:                                  # on the ground, moving back with the ground
                x, z, pitch = a - 2 * a * q / D, 0.0, 0.0
                heel = smooth01((q / D - 0.7) / 0.3)   # heel starts lifting at the end of the stance
                pitch = g["ToeOffDeg"] * 0.5 * heel
            else:                                      # swing forward on an arc
                u = (q - D) / (1 - D)
                x = -a + 2 * a * smooth01(u)
                z = g["LiftM"] * math.sin(math.pi * u)
                pitch = g["ToeOffDeg"] * (1 - smooth01(u / 0.6))
            loc["ik_ball_" + s] = Vector((x, 0, z))
            rot["ik_ball_" + s] = [(Y, pitch)]
        steps = 2 * math.pi * 2 * p                    # two footfalls per cycle
        bob = -g["BobM"] * math.cos(steps) - g.get("CrouchM", 0.0)
        sway = g["SwayM"] * math.sin(2 * math.pi * p)
        loc["pelvis"] = Vector((0, sway, bob))
        lean = g["LeanDeg"]
        rot["pelvis"] = [(Y, lean + 1.5 * math.sin(steps)), (X, 3 * math.sin(2 * math.pi * p)),
                         (Z, -4 * math.sin(2 * math.pi * p))]
        rot["chest"] = [(Z, 4 * math.sin(2 * math.pi * p)), (Y, -0.5 * lean)]
        rot["neck1"] = [(Y, -0.6 * lean - 2 * math.sin(steps))]
        rot["head"] = [(Y, -0.4 * lean + 2 * math.sin(steps)), (Z, 2 * math.sin(2 * math.pi * p))]
        arm_swing = 4 if not run else 2
        tuck = 25 if run else 8
        for s, sg in (("L", 1), ("R", -1)):
            rot["upperarm_" + s] = [(Y, -tuck + sg * arm_swing * math.sin(2 * math.pi * p))]
            rot["forearm_" + s] = [(Y, -tuck * 0.8)]
        rot = merge(rot, tail_wave(p, g["TailSwayDeg"], pitch_deg=-lean / len(TAIL) * 2))
        key(f, rot, loc)
    ACTIONS.append((act, n))
    return a


walk_a = gait("Walk", A["Walk"], False)
run_a = gait("Run", A["Run"], True)

# ---------------- Idle ----------------
g = A["Idle"]
act = new_action("Idle")
n = round(g["Seconds"] * FPS)
for f in range(n + 1):
    p = f / n
    br = math.sin(2 * math.pi * p * 2)
    look = g["LookDeg"] * math.sin(2 * math.pi * p) * smooth01(abs(math.sin(2 * math.pi * p)) * 1.5)
    rot = {
        "spine1": [(Y, -g["BreathDeg"] * br * 0.5)],
        "chest": [(Y, g["BreathDeg"] * br)],
        "neck1": [(Z, look * 0.4), (Y, 1.5 * math.sin(2 * math.pi * p + 1))],
        "neck2": [(Z, look * 0.3)],
        "head": [(Z, look * 0.3), (X, 4 * math.sin(2 * math.pi * p))],
        "upperarm_L": [(Y, -8 + 2 * br)], "upperarm_R": [(Y, -8 + 2 * br)],
        "forearm_L": [(Y, -10)], "forearm_R": [(Y, -10)],
    }
    rot = merge(rot, tail_wave(p, g["TailSwayDeg"], lag=0.06))
    loc = {"pelvis": Vector((0, 0.01 * SZ * math.sin(2 * math.pi * p), -0.006 * SZ * br))}
    key(f, rot, loc)
ACTIONS.append((act, n))

# ---------------- Attack ----------------
g = A["Attack"]
act = new_action("Attack")
n = round(g["Seconds"] * FPS)
for f in range(n + 1):
    t = f / n * g["Seconds"]
    wind = smooth01(t / g["WindupEnd"])                                      # crouch, head back
    strike = smooth01((t - g["WindupEnd"]) / (g["StrikeEnd"] - g["WindupEnd"]))
    back = smooth01((t - g["HoldEnd"]) / (g["Seconds"] - g["HoldEnd"]))      # long follow-through
    k_wind = wind * (1 - strike)
    k_hit = strike * (1 - back)
    loc = {"pelvis": Vector((g["LungeM"] * k_hit - 0.03 * SZ * k_wind, 0, -g["CrouchM"] * (k_wind + 0.6 * k_hit)))}
    rot = {
        "pelvis": [(Y, 4 * k_wind + 10 * k_hit)],
        "chest": [(Y, -6 * k_wind + 6 * k_hit)],
        "neck1": [(Y, -22 * k_wind + 20 * k_hit)],
        "neck2": [(Y, -12 * k_wind + 14 * k_hit)],
        "head": [(Y, -10 * k_wind + 12 * k_hit)],
    }
    for s in ("L", "R"):
        rot["upperarm_" + s] = [(Y, 30 * k_wind - 70 * k_hit)]
        rot["forearm_" + s] = [(Y, 25 * k_wind - 30 * k_hit)]
        rot["hand_" + s] = [(Y, -20 * k_hit)]
    # feet stay planted: counter the pelvis move (targets hang from root, so they already stay)
    rot = merge(rot, tail_wave(0.25, 0, pitch_deg=4 * k_wind - 6 * k_hit))
    key(f, rot, loc)
ACTIONS.append((act, n))

# ---------------- Jump (in-air loop) ----------------
g = A["Jump"]
act = new_action("Jump")
n = round(g["Seconds"] * FPS)
for f in range(n + 1):
    p = f / n
    w = math.sin(2 * math.pi * p)
    loc = {"ik_ball_L": Vector((0.12 * SZ, 0, g["TuckM"] + 0.02 * SZ * w)), "ik_ball_R": Vector((0.05 * SZ, 0, g["TuckM"] - 0.02 * SZ * w)),
           "pelvis": Vector((0, 0, 0.0))}
    rot = {"ik_ball_L": [(Y, 50)], "ik_ball_R": [(Y, 45)],
           "pelvis": [(Y, -6)], "neck1": [(Y, 6)], "head": [(Y, 4)],
           "upperarm_L": [(Y, -45 + 3 * w)], "upperarm_R": [(Y, -45 - 3 * w)],
           "forearm_L": [(Y, -30)], "forearm_R": [(Y, -30)]}
    rot = merge(rot, tail_wave(p, 2, pitch_deg=-2))
    key(f, rot, loc)
ACTIONS.append((act, n))

# ---------------- Death ----------------
g = A["Death"]
act = new_action("Death")
n = round(g["Seconds"] * FPS)
for f in range(n + 1):
    t = f / n * g["Seconds"]
    stag = smooth01(t / g["FallStart"])
    fall = smooth01((t - g["FallStart"]) / (g["FallEnd"] - g["FallStart"]))
    settle = smooth01((t - g["FallEnd"]) / (g["Seconds"] - g["FallEnd"]))
    # stagger back, legs buckle, then roll onto the left side
    loc = {"root": Vector((-0.08 * SZ * stag, 0, 0.18 * SZ * fall)),
           "pelvis": Vector((0, 0, -0.08 * SZ * stag * (1 - fall)))}
    rot = {"root": [(X, -84 * fall)],
           "pelvis": [(Y, -8 * stag * (1 - fall))],
           "neck1": [(Y, -25 * stag * (1 - fall) + 10 * fall), (Z, -20 * fall)],
           "neck2": [(Y, 15 * fall + 5 * settle), (Z, -15 * fall)],
           "head": [(Y, 10 * fall + 8 * settle), (Z, -10 * fall)],
           "upperarm_L": [(Y, 30 * fall)], "upperarm_R": [(Y, -20 * fall), (X, 20 * fall)],
           "forearm_L": [(Y, -40 * fall)], "forearm_R": [(Y, -40 * fall)]}
    for s, dx in (("L", 0.05 * SZ), ("R", -0.1 * SZ)):
        loc["ik_ball_" + s] = Vector((dx * fall + 0.04 * SZ * stag, 0, 0.18 * SZ * fall))
        rot["ik_ball_" + s] = [(Y, 20 * stag * (1 - fall) + 60 * fall)]
    rot = merge(rot, tail_wave(0, 0, pitch_deg=-3 * fall))
    for i, tb in enumerate(TAIL):
        rot[tb].append((Z, -4 * fall * (i + 1) / len(TAIL)))
    key(f, rot, loc)
ACTIONS.append((act, n))

for act, n in ACTIONS:
    act.frame_range = (0, n)
    print("ANIM1 action %s frames=0..%d (%.2fs)" % (act.name, n, n / FPS))
print("ANIM1 walk sweep=%.2fm run sweep=%.2fm  -> AnimWalkSpeed=%d AnimRunSpeed=%d" % (
    2 * walk_a, 2 * run_a, round(A["Walk"]["SpeedMps"] * 100), round(A["Run"]["SpeedMps"] * 100)))

bpy.ops.object.mode_set(mode="OBJECT")
rig.animation_data.action = ACTIONS[0][0]
bpy.ops.wm.save_as_mainfile(filepath=out_base + ".blend")

# ---------------- contact sheet: 6 frames of each action, side view ----------------
scene.render.engine = "BLENDER_WORKBENCH"
scene.display.shading.light = "STUDIO"
scene.display.shading.color_type = "TEXTURE"
scene.display.shading.background_type = "VIEWPORT"
scene.display.shading.background_color = (0.62, 0.64, 0.68)
scene.render.film_transparent = False
scene.render.resolution_x, scene.render.resolution_y = 420, 300
cam = bpy.data.objects.new("scam", bpy.data.cameras.new("scam"))
scene.collection.objects.link(cam)
scene.camera = cam
cam.data.type = "ORTHO"
k = max((body.matrix_world @ v.co).z for v in body.data.vertices) / 1.2   # framed for the 1.2 m raptor
cam.data.ortho_scale = 2.4 * k
cam.location = (0.0, -5 * k, 0.6 * k)
cam.rotation_euler = (math.pi / 2, 0, 0)
tiles = []
for act, n in ACTIONS:
    rig.animation_data.action = act
    row = []
    for i in range(6):
        f = round(i * n / 6)
        scene.frame_set(f)
        scene.render.filepath = out_base + "_tmp_%s_%d.png" % (act.name, i)
        bpy.ops.render.render(write_still=True)
        row.append(scene.render.filepath)
    tiles.append(row)
W, H = 420, 300
sheet = bpy.data.images.new("sheet", W * 6, H * len(tiles))
px = [0.0] * (W * 6 * H * len(tiles) * 4)
for r, row in enumerate(tiles):
    for c, fpath in enumerate(row):
        im = bpy.data.images.load(fpath)
        p = list(im.pixels)
        oy = (len(tiles) - 1 - r) * H
        for y in range(H):
            s0 = ((oy + y) * W * 6 + c * W) * 4
            px[s0:s0 + W * 4] = p[y * W * 4:(y + 1) * W * 4]
        bpy.data.images.remove(im)
        os.remove(fpath)
sheet.pixels = px
sheet.filepath_raw = out_base + "_sheet.png"
sheet.file_format = "PNG"
sheet.save()
print("ANIM1 sheet rows:", [a.name for a, _ in ACTIONS])

# ---------------- FBX ----------------
rig.animation_data.action = None
for o in scene.objects:
    o.select_set(o in (rig, body))
bpy.context.view_layer.objects.active = rig
bpy.ops.export_scene.fbx(filepath=out_base + ".fbx", use_selection=True, object_types={"ARMATURE", "MESH"},
                         use_armature_deform_only=True, add_leaf_bones=False, bake_anim=True,
                         bake_anim_use_all_actions=True, bake_anim_use_nla_strips=False,
                         bake_anim_force_startend_keying=True, bake_anim_simplify_factor=0.0,
                         mesh_smooth_type="FACE", path_mode="COPY", embed_textures=False)
print("ANIM1 saved", out_base + ".fbx")
