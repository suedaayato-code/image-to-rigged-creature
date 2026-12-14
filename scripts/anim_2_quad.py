"""Step 5 for four-legged, winged animals (the dragon): control bones and six animations as formulas,
then an FBX for Unreal. Same outputs as anim_1_keys.py (which is for two-legged animals).
- root bone at the origin; per leg (hind and fore, both sides) an IK target at the ball of the foot
  (ik_ball_*), the ankle target (ik_ankle_*) as its child, and a knee/elbow pole.
- Walk / Run: in place, each foot moves back at the ground speed while down and swings forward on an
  arc. The order of the four feet comes from Anim.<gait>.Phase (walk: one foot at a time; run: a
  bounding gallop). Body bobs, neck and tail counter-move, wings stay folded and bounce a little.
- Idle (breathing, looking round, wings settling), Attack (rear back with wings raised, lunge-bite
  with the wings flaring), Jump (in-air loop: full wing beats with the legs tucked; also used for
  flying), Death (stagger, fall onto the left side, wings collapse).
- Quad.Ground (optional, for an animal whose rest pose is in the air, such as the floating eastern
  dragon): the ground actions (Walk, Run, Idle, Attack, Death) first lower the body BodyDownM and
  put each foot on the floor at FootAtCm ({"hind": [x, y], "fore": [x, y]}, the left side; the right is
  mirrored) turned to point forward. Walking and running, the neck also reaches forward (NeckDeg: each
  neck bone's angle above level, HeadDeg the head's). Jump, Fly and FlyIdle keep the rest pose (in the air).
- Fly / FlyIdle (optional, Anim.Fly / Anim.FlyIdle): floating in place. A wave runs along the body from
  the head to the tail tip (VertDeg up and down, SideDeg sideways, Waves along the body), the body heaves
  HeaveM, the legs hang (FlyIdle) or tuck back (Fly, LegTuckM) and paddle a little. NeckDeg / HeadDeg
  (as in Quad.Ground) reach the neck forward.
blender -b -P anim_2_quad.py -- <tex1.blend> <out base path> <dragon_fit.json>
"""
import bpy, sys, os, json, math
from mathutils import Vector, Matrix, Quaternion

args = sys.argv[sys.argv.index("--") + 1:]
src, out_base, cfg_path = args[:3]
CFG = json.load(open(cfg_path, encoding="utf-8"))
A = CFG["Anim"]
FPS = A["Fps"]
SZ = A.get("SizeScale", 1.0)          # distances below were set for a 1.2 m animal; x this
NAME = CFG.get("Name", "Dragon")
Q = A["Quad"]                         # bone names of this body plan
LEGS = Q["Legs"]                      # {"hind": {"Bones": [4 names with _L], "PoleX": 1}, "fore": {...}}
NECK, TAIL, SPINE = Q["Neck"], Q["Tail"], Q["Spine"]
WING = Q.get("Wing")                  # {"Arm": [root, upper, fore], "Fingers": [[...], ...]} with _L

bpy.ops.wm.open_mainfile(filepath=src)
scene = bpy.context.scene
scene.render.fps = FPS
rig = bpy.data.objects[NAME + "Rig"]
body = bpy.data.objects[NAME]
arm = rig.data
X, Y, Z = Vector((1, 0, 0)), Vector((0, 1, 0)), Vector((0, 0, 1))


def sd(name, s):
    return name[:-2] + "_" + s if name.endswith("_L") else name


# ---------------- control bones ----------------
bpy.context.view_layer.objects.active = rig
for o in scene.objects:
    o.select_set(o is rig)
bpy.ops.object.mode_set(mode="EDIT")
eb = arm.edit_bones
root = eb.new("root")
root.head, root.tail = (0, 0, 0), (0, 0.15 * SZ, 0)
eb[SPINE[0]].parent = root
for leg, L in LEGS.items():
    thigh, shin, foot, toe = L["Bones"]
    for s in ("L", "R"):
        t = eb[sd(toe, s)]
        ball = eb.new("ik_ball_%s_%s" % (leg, s))
        ball.head, ball.tail, ball.roll = t.head.copy(), t.tail.copy(), t.roll
        ball.parent = root
        ankle = eb.new("ik_ankle_%s_%s" % (leg, s))
        a = eb[sd(foot, s)].head.copy()
        ankle.head, ankle.tail = a, a + Vector((0, 0, 0.05 * SZ))
        ankle.parent = ball
        knee = eb[sd(shin, s)].head.copy()
        pole = eb.new("pole_%s_%s" % (leg, s))
        d = 0.45 * SZ * L.get("PoleX", 1)
        pole.head, pole.tail = knee + Vector((d, 0, 0)), knee + Vector((d * 1.1, 0, 0))
        pole.parent = root
        for b in (ball, ankle, pole):
            b.use_deform = False
bpy.ops.object.mode_set(mode="POSE")
pb = rig.pose.bones
for p in pb:
    p.rotation_mode = "QUATERNION"

for leg, L in LEGS.items():
    thigh, shin, foot, toe = L["Bones"]
    for s in ("L", "R"):
        bpy.context.view_layer.update()
        rest_knee = Vector(pb[sd(shin, s)].head)
        ik = pb[sd(shin, s)].constraints.new("IK")
        ik.target, ik.subtarget = rig, "ik_ankle_%s_%s" % (leg, s)
        ik.pole_target, ik.pole_subtarget = rig, "pole_%s_%s" % (leg, s)
        ik.chain_count = 2
        best = None
        for deg in range(-180, 180, 3):
            ik.pole_angle = math.radians(deg)
            bpy.context.view_layer.update()
            err = (Vector(pb[sd(shin, s)].head) - rest_knee).length
            if best is None or err < best[0]:
                best = (err, deg)
        ik.pole_angle = math.radians(best[1])
        dt = pb[sd(foot, s)].constraints.new("DAMPED_TRACK")
        dt.target, dt.subtarget = rig, "ik_ball_%s_%s" % (leg, s)
        cr = pb[sd(toe, s)].constraints.new("COPY_ROTATION")
        cr.target, cr.subtarget = rig, "ik_ball_%s_%s" % (leg, s)
        print("ANIM2 leg %s_%s pole_angle=%d knee drift=%.2fcm" % (leg, s, best[1], best[0] * 100))

REST = {b.name: b.matrix_local.to_3x3() for b in arm.bones}
ALL = [p.name for p in pb]

GROUND = Q.get("Ground")
PLANT_LOC, PLANT_ROT = {}, {}
if GROUND:
    for leg, L in LEGS.items():
        toe = L["Bones"][3]
        fx, fy = [c / 100.0 for c in GROUND["FootAtCm"][leg]]
        for s, sg in (("L", 1), ("R", -1)):
            tb = arm.bones[sd(toe, s)]
            k = "%s_%s" % (leg, s)
            dir_ = tb.tail_local - tb.head_local
            yaw = math.degrees(math.atan2(dir_.y, dir_.x))          # turn the foot to point forward (+X)
            PLANT_ROT["ik_ball_" + k] = [(Z, -yaw)]
            PLANT_LOC["ik_ball_" + k] = Vector((fx, sg * fy, GROUND.get("BallZCm", 3) / 100.0)) - tb.head_local
            print("ANIM2 ground %s: foot moved %.0f cm, turned %.0f deg" % (k, PLANT_LOC["ik_ball_" + k].length * 100, -yaw))
    PLANT_LOC[SPINE[0]] = Vector((0, 0, -GROUND["BodyDownM"]))

def neck_reach(neck_deg, head_deg):
    """The neck reaching forward: each neck bone at neck_deg above level, the head at head_deg, instead of
    the rest pose's upright S. Angles add up down the chain, so each bone turns by its own change minus
    its parent's."""
    r, prev = {}, 0.0
    for bname, want in list(zip(NECK, neck_deg)) + [(Q["Head"], head_deg)]:
        bb = arm.bones[bname]
        d_ = bb.tail_local - bb.head_local
        delta = want - math.degrees(math.atan2(d_.z, d_.x))
        r[bname] = [(Y, -(delta - prev))]
        prev = delta
    return r


NECK_ROT = neck_reach(GROUND["NeckDeg"], GROUND.get("HeadDeg", -5)) if GROUND and GROUND.get("NeckDeg") else {}


def ground(rot, loc, neck=False):
    """Ground actions on an animal resting in the air: feet on the floor first (and, walking, the neck
    reaching forward), then the action's own motion."""
    if not GROUND:
        return rot, loc
    out_r = {k: list(v) for k, v in PLANT_ROT.items()}
    if neck:
        for k, v in NECK_ROT.items():
            out_r.setdefault(k, []).extend(v)
    for k, v in rot.items():
        out_r.setdefault(k, []).extend(v)
    out_l = dict(loc)
    for k, v in PLANT_LOC.items():
        out_l[k] = out_l.get(k, Vector()) + v
    return out_r, out_l


def q_world(bone, axis, deg):
    la = (REST[bone].inverted() @ axis).normalized()
    return Quaternion(la, math.radians(deg))


def key(frame, rot=None, loc=None):
    """rot: {bone: [(world_axis, deg), ...]}, loc: {bone: world offset}. Unlisted bones rest."""
    rot, loc = rot or {}, loc or {}
    for name in ALL:
        p = pb[name]
        q = Quaternion()
        for axis, deg in rot.get(name, []):
            q = q_world(name, axis, deg) @ q
        p.rotation_quaternion = q
        p.location = REST[name].inverted() @ loc.get(name, Vector())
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


def merge(*ds):
    out = {}
    for d in ds:
        for k, v in d.items():
            out.setdefault(k, []).extend(v)
    return out


def tail_wave(phase, sway_deg, pitch_deg=0.0, lag=0.1):
    r = {}
    for i, t in enumerate(TAIL):
        w = 0.5 + 0.5 * i / len(TAIL)
        r[t] = [(Z, sway_deg * w * math.sin(2 * math.pi * (phase - lag * i))), (Y, pitch_deg * w)]
    return r


def wings(spread=0.0, beat=0.0, fold=0.0, sweep=0.0):
    """spread: 0 = rest pose, 1 = fully out sideways; beat: + up / - down (deg, at the shoulder);
    fold: + tucks the forearm and fingers in; sweep: + swings the whole wing back (deg)."""
    if not WING:
        return {}
    r = {}
    root_b, up_b, fore_b = WING["Arm"]
    for s, sg in (("L", 1), ("R", -1)):
        r[sd(root_b, s)] = [(X, sg * (beat * 0.3)), (Z, -sg * sweep * 0.5)]
        r[sd(up_b, s)] = [(X, sg * (beat * 0.7 - 25 * fold + WING.get("SpreadDeg", 30) * spread * 0.3)),
                          (Z, -sg * (sweep * 0.5 + 30 * fold - WING.get("SpreadDeg", 30) * spread * 0.4))]
        r[sd(fore_b, s)] = [(Z, sg * (45 * fold - WING.get("SpreadDeg", 30) * spread * 0.6)),
                            (X, -sg * 0.25 * beat)]
        for i, chain in enumerate(WING["Fingers"]):
            for j, b in enumerate(chain):
                r[sd(b, s)] = [(Z, sg * (20 + 10 * i) * fold * (1 if j == 0 else 0.5)),
                               (X, -sg * 0.15 * beat * (j + 1))]
    return r


ACTIONS = []


# ---------------- Walk / Run ----------------
def foot_cycle(q, D, a, lift, toe_off):
    if q < D:
        x = a - 2 * a * q / D
        heel = smooth01((q / D - 0.7) / 0.3)
        return x, 0.0, toe_off * 0.5 * heel
    u = (q - D) / (1 - D)
    return -a + 2 * a * smooth01(u), lift * math.sin(math.pi * u), toe_off * (1 - smooth01(u / 0.6))


def gait(name, g):
    act = new_action(name)
    T, v, D = g["Seconds"], g["SpeedMps"], g["Stance"]
    n = round(T * FPS)
    a = v * D * T / 2
    ph = g["Phase"]                    # {"hind_L": 0, "fore_L": 0.25, ...}
    for f in range(n + 1):
        p = f / n
        rot, loc = {}, {}
        for leg in LEGS:
            for s in ("L", "R"):
                k = "%s_%s" % (leg, s)
                x, z, pitch = foot_cycle((p + ph[k]) % 1.0, D, a, g["LiftM"] * (1.0 if leg == "hind" else g.get("ForeLift", 1.0)), g["ToeOffDeg"])
                loc["ik_ball_" + k] = Vector((x, 0, z))
                rot["ik_ball_" + k] = [(Y, pitch)]
        beats = g.get("BobPerCycle", 2)
        st = 2 * math.pi * beats * p
        bob = -g["BobM"] * math.cos(st) - g.get("CrouchM", 0.0)
        sway = g["SwayM"] * math.sin(2 * math.pi * p)
        loc[SPINE[0]] = Vector((0, sway, bob))
        rock = g.get("RockDeg", 1.5)    # the gallop rocks the body nose-up / nose-down
        rot[SPINE[0]] = [(Y, g["LeanDeg"] + rock * math.sin(st + g.get("RockPhase", 0.0))),
                         (X, 2 * math.sin(2 * math.pi * p)), (Z, -3 * math.sin(2 * math.pi * p))]
        rot[SPINE[1]] = [(Z, 3 * math.sin(2 * math.pi * p)), (Y, -rock * 0.6 * math.sin(st + g.get("RockPhase", 0.0)))]
        rot[SPINE[-1]] = [(Z, 3 * math.sin(2 * math.pi * p + 0.5))]
        for i, nb in enumerate(NECK):
            rot[nb] = [(Y, (-g["LeanDeg"] * 0.6 - 2 * math.sin(st - 0.6 * i)) / len(NECK) * 2),
                       (Z, -2 * math.sin(2 * math.pi * p - 0.3 * i))]
        rot[Q["Head"]] = [(Y, -0.3 * g["LeanDeg"] + 2 * math.sin(st)), (Z, 2 * math.sin(2 * math.pi * p))]
        rot = merge(rot, tail_wave(p, g["TailSwayDeg"], pitch_deg=-g["LeanDeg"] / len(TAIL) * 2),
                    wings(fold=g.get("WingFold", 0.3), beat=g.get("WingBounceDeg", 3) * math.sin(st - 0.8)))
        key(f, *ground(rot, loc, neck=True))
    ACTIONS.append((act, n))
    return a


walk_a = gait("Walk", A["Walk"])
run_a = gait("Run", A["Run"])

# ---------------- Idle ----------------
g = A["Idle"]
act = new_action("Idle")
n = round(g["Seconds"] * FPS)
for f in range(n + 1):
    p = f / n
    br = math.sin(2 * math.pi * p * 2)
    look = g["LookDeg"] * math.sin(2 * math.pi * p) * smooth01(abs(math.sin(2 * math.pi * p)) * 1.5)
    rot = {SPINE[1]: [(Y, -g["BreathDeg"] * br * 0.5)], SPINE[-1]: [(Y, g["BreathDeg"] * br)],
           Q["Head"]: [(Z, look * 0.25), (X, 4 * math.sin(2 * math.pi * p))]}
    for i, nb in enumerate(NECK):
        rot[nb] = [(Z, look * 0.75 / len(NECK)), (Y, 1.5 * math.sin(2 * math.pi * p + 1 + 0.4 * i))]
    settle = smooth01((math.sin(2 * math.pi * p) - 0.6) / 0.4)      # once per loop the wings resettle
    rot = merge(rot, tail_wave(p, g["TailSwayDeg"], lag=0.06),
                wings(fold=g.get("WingFold", 0.3) - 0.2 * settle, beat=1.5 * br + 8 * settle))
    loc = {SPINE[0]: Vector((0, 0.01 * SZ * math.sin(2 * math.pi * p), -0.006 * SZ * br))}
    key(f, *ground(rot, loc))
ACTIONS.append((act, n))

# ---------------- Attack ----------------
g = A["Attack"]
act = new_action("Attack")
n = round(g["Seconds"] * FPS)
for f in range(n + 1):
    t = f / n * g["Seconds"]
    wind = smooth01(t / g["WindupEnd"])
    strike = smooth01((t - g["WindupEnd"]) / (g["StrikeEnd"] - g["WindupEnd"]))
    back = smooth01((t - g["HoldEnd"]) / (g["Seconds"] - g["HoldEnd"]))
    kw = wind * (1 - strike)
    kh = strike * (1 - back)
    loc = {SPINE[0]: Vector((g["LungeM"] * kh - 0.04 * SZ * kw, 0, -g["CrouchM"] * (0.3 * kw + 0.6 * kh)))}
    rot = {SPINE[0]: [(Y, -g.get("RearDeg", 8) * kw + 6 * kh)],
           SPINE[-1]: [(Y, -6 * kw + 6 * kh)],
           Q["Head"]: [(Y, -10 * kw + 14 * kh)]}
    for i, nb in enumerate(NECK):
        rot[nb] = [(Y, (-30 * kw + 34 * kh) / len(NECK) * (1.4 - 0.4 * i / max(1, len(NECK) - 1)))]
    rot = merge(rot, tail_wave(0.25, 0, pitch_deg=5 * kw - 6 * kh),
                wings(spread=0.7 * kw + 0.9 * kh, beat=25 * kw - 10 * kh, fold=0.3 * (1 - wind) + 0.3 * back))
    key(f, *ground(rot, loc))
ACTIONS.append((act, n))

# ---------------- Jump (in-air loop, wing beats) ----------------
g = A["Jump"]
act = new_action("Jump")
n = round(g["Seconds"] * FPS)
for f in range(n + 1):
    p = f / n
    w = math.sin(2 * math.pi * p)                       # + = upstroke half
    beat = g["BeatDeg"] * w
    fold = g.get("UpFold", 0.35) * smooth01(w)          # tuck a little on the way up
    loc = {SPINE[0]: Vector((0, 0, -g.get("HeaveM", 0.06) * SZ * w))}
    rot = {SPINE[0]: [(Y, -4)], Q["Head"]: [(Y, 6)]}
    for i, nb in enumerate(NECK):
        rot[nb] = [(Y, 3 + 2 * math.sin(2 * math.pi * p - 0.5 - 0.3 * i))]
    for leg in LEGS:
        for s, sg in (("L", 1), ("R", -1)):
            k = "%s_%s" % (leg, s)
            back = -0.25 * SZ if leg == "hind" else 0.1 * SZ
            loc["ik_ball_" + k] = Vector((back, 0, g["TuckM"] + 0.02 * SZ * w * sg))
            rot["ik_ball_" + k] = [(Y, 55 if leg == "hind" else -30)]
    rot = merge(rot, tail_wave(p, 3, pitch_deg=-1), wings(spread=1.0, beat=beat, fold=fold))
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
    loc = {"root": Vector((-0.06 * SZ * stag, 0, g.get("SideM", 0.3) * SZ * fall)),
           SPINE[0]: Vector((0, 0, -0.06 * SZ * stag * (1 - fall)))}
    rot = {"root": [(X, -80 * fall)], SPINE[0]: [(Y, -6 * stag * (1 - fall))],
           Q["Head"]: [(Y, 10 * fall + 8 * settle), (Z, -10 * fall)]}
    for i, nb in enumerate(NECK):
        rot[nb] = [(Y, (-20 * stag * (1 - fall) + 14 * fall) / len(NECK) * 2), (Z, -30 * fall / len(NECK))]
    for leg in LEGS:
        for s, dx in (("L", 0.05 * SZ), ("R", -0.08 * SZ)):
            k = "%s_%s" % (leg, s)
            loc["ik_ball_" + k] = Vector((dx * fall + 0.03 * SZ * stag, 0, 0.15 * SZ * fall))
            rot["ik_ball_" + k] = [(Y, 20 * stag * (1 - fall) + 50 * fall)]
    rot = merge(rot, tail_wave(0, 0, pitch_deg=-3 * fall),
                wings(spread=0.3 * stag * (1 - fall), beat=20 * stag * (1 - fall) - 15 * fall, fold=0.3 + 0.2 * settle))
    for i, tb in enumerate(TAIL):
        rot[tb].append((Z, -4 * fall * (i + 1) / len(TAIL)))
    key(f, *ground(rot, loc))
ACTIONS.append((act, n))

# ---------------- FlyIdle / Fly (floating, a wave from the head to the tail tip) ----------------
BODY = [Q["Head"]] + list(reversed(NECK)) + list(reversed(SPINE[1:])) + [SPINE[0]] + list(TAIL)
FRONT = set([Q["Head"]] + list(NECK) + list(SPINE[1:]))     # these bend the part towards the head


def body_wave(p, g):
    """Curvature wave: each bone bends a little, later the further from the head; bones on the head side
    bend the other way round (they carry the head end), so the whole body makes one travelling wave."""
    r = {}
    nb = len(BODY)
    for i, b in enumerate(BODY):
        sg = -1.0 if b in FRONT else 1.0
        ph = 2 * math.pi * (p * g.get("Cycles", 1) - g["Waves"] * i / nb)
        fade = g.get("HeadCalm", 0.4) if b == Q["Head"] else (g.get("NeckCalm", 1.0) if b in NECK else 1.0)
        r[b] = [(Y, sg * g["VertDeg"] * fade * math.sin(ph)), (Z, sg * g.get("SideDeg", 0.0) * fade * math.sin(ph + 1.2))]
    return r


for fname in ("FlyIdle", "Fly"):
    g = A.get(fname)
    if not g:
        continue
    act = new_action(fname)
    n = round(g["Seconds"] * FPS)
    for f in range(n + 1):
        p = f / n
        rot = body_wave(p, g)
        if g.get("NeckDeg"):                    # flying forward: the neck reaches out like swimming
            rot = merge(neck_reach(g["NeckDeg"], g.get("HeadDeg", -5)), rot)
        loc = {SPINE[0]: Vector((0, 0, g.get("HeaveM", 0.05) * math.sin(2 * math.pi * p * g.get("Cycles", 1))))}
        for leg in LEGS:
            for s, sg in (("L", 1), ("R", -1)):
                k = "%s_%s" % (leg, s)
                pad = math.sin(2 * math.pi * (p * g.get("Cycles", 1) + (0.0 if s == "L" else 0.5) + (0.25 if leg == "fore" else 0.0)))
                tuck = g.get("LegTuckM", 0.0)
                loc["ik_ball_" + k] = Vector((-tuck + g.get("PaddleM", 0.04) * pad, 0, 0.4 * tuck + 0.3 * g.get("PaddleM", 0.04) * pad))
                rot["ik_ball_" + k] = [(Y, g.get("LegTuckDeg", 0.0))]
        key(f, rot, loc)
    ACTIONS.append((act, n))

for act, n in ACTIONS:
    act.frame_range = (0, n)
    print("ANIM2 action %s frames=0..%d (%.2fs)" % (act.name, n, n / FPS))
print("ANIM2 walk sweep=%.2fm run sweep=%.2fm  -> AnimWalkSpeed=%d AnimRunSpeed=%d" % (
    2 * walk_a, 2 * run_a, round(A["Walk"]["SpeedMps"] * 100), round(A["Run"]["SpeedMps"] * 100)))

bpy.ops.object.mode_set(mode="OBJECT")
rig.animation_data.action = ACTIONS[0][0]
bpy.ops.wm.save_as_mainfile(filepath=out_base + ".blend")

# ---------------- contact sheet: 6 frames of each action, side and front-three-quarter ----------------
scene.render.engine = "BLENDER_WORKBENCH"
scene.display.shading.light = "STUDIO"
scene.display.shading.color_type = "TEXTURE"
scene.display.shading.background_type = "VIEWPORT"
scene.display.shading.background_color = (0.62, 0.64, 0.68)
scene.display.shading.show_backface_culling = True     # like UE: an open sheet seen from behind is a hole
scene.render.film_transparent = False
W, H = 420, 300
scene.render.resolution_x, scene.render.resolution_y = W, H
cam = bpy.data.objects.new("scam", bpy.data.cameras.new("scam"))
scene.collection.objects.link(cam)
scene.camera = cam
cam.data.type = "ORTHO"
vs = [body.matrix_world @ v.co for v in body.data.vertices]
L = max(v.x for v in vs) - min(v.x for v in vs)
Hh = max(v.z for v in vs)
cam.data.ortho_scale = max(L * 1.5, Hh * 2.4)
VIEWS = [("side", (0.0, -5 * L, 0.5 * Hh), (math.pi / 2, 0, 0)),
         ("34", (4 * L, -3.5 * L, 1.6 * Hh), None)]
tiles = []
for vname, loc, er in VIEWS:
    cam.location = loc
    if er:
        cam.rotation_euler = er
    else:
        d = Vector((0, 0, 0.45 * Hh)) - Vector(loc)
        cam.rotation_euler = d.to_track_quat("-Z", "Y").to_euler()
    for act, n in ACTIONS:
        rig.animation_data.action = act
        row = []
        for i in range(6):
            scene.frame_set(round(i * n / 6))
            scene.render.filepath = out_base + "_tmp_%s_%s_%d.png" % (vname, act.name, i)
            bpy.ops.render.render(write_still=True)
            row.append(scene.render.filepath)
        tiles.append(row)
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
print("ANIM2 sheet rows (side, then 3/4):", [a.name for a, _ in ACTIONS])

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
print("ANIM2 saved", out_base + ".fbx")
