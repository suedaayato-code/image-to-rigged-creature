"""Shared by the fit_*.py Blender scripts: side and top orthographic views with a 5 cm grid and
labelled 10 cm lines (cm), x-ray clay shading, optional red dots at joints."""
import bpy, bmesh, math
import numpy as np
from mathutils import Vector


def _label(scene, text, loc, rot, size=0.035):
    cu = bpy.data.curves.new("t", "FONT")
    cu.body = text
    cu.size = size
    ob = bpy.data.objects.new("t", cu)
    ob.location = loc
    ob.rotation_euler = rot
    scene.collection.objects.link(ob)
    return ob


def _grid(scene, lo, hi, plane):
    mesh = bpy.data.meshes.new("grid")
    bm = bmesh.new()
    x0, x1 = math.floor(lo[0] * 20) / 20 - 0.1, math.ceil(hi[0] * 20) / 20 + 0.1
    if plane == "XZ":
        a0, a1 = -0.05, math.ceil(hi[2] * 20) / 20 + 0.1
    else:
        a0, a1 = math.floor(lo[1] * 20) / 20 - 0.1, math.ceil(hi[1] * 20) / 20 + 0.1

    def P(a, b):
        return Vector((a, 0.6, b)) if plane == "XZ" else Vector((a, b, -0.01))

    def bar(p0, p1, t):
        d = (p1 - p0).normalized()
        n = (Vector((-d.y, d.x, 0)) if plane == "XY" else Vector((-d.z, 0, d.x))) * t
        bm.faces.new([bm.verts.new(p) for p in (p0 - n, p1 - n, p1 + n, p0 + n)])

    def thick(v):
        c = round(v * 100)
        return 0.0025 if c % 50 == 0 else (0.0012 if c % 10 == 0 else 0.0005)

    x = x0
    while x <= x1 + 1e-6:
        bar(P(x, a0), P(x, a1), thick(x)); x += 0.05
    a = a0
    while a <= a1 + 1e-6:
        bar(P(x0, a), P(x1, a), thick(a)); a += 0.05
    bm.to_mesh(mesh)
    ob = bpy.data.objects.new("grid", mesh)
    scene.collection.objects.link(ob)
    return ob, (x0, x1, a0, a1)


def render(base, objs, joints=None, res=1800):
    """base: output path without extension (writes base_side.png and base_top.png).
    objs: mesh objects to frame. joints: list of (x, y, z) in metres to mark with dots."""
    scene = bpy.context.scene
    scene.render.engine = "BLENDER_WORKBENCH"
    sh = scene.display.shading
    sh.light = "STUDIO"
    sh.color_type = "OBJECT"
    sh.show_xray = True
    sh.xray_alpha = 0.6
    if scene.world is None:
        scene.world = bpy.data.worlds.new("w")
    pts = np.array([tuple(o.matrix_world @ v.co) for o in objs for v in o.data.vertices])
    lo, hi = pts.min(0), pts.max(0)
    for o in objs:
        o.color = (0.62, 0.6, 0.56, 1)
    temp = []
    for j in joints or []:
        bpy.ops.mesh.primitive_uv_sphere_add(radius=0.012, location=j, segments=12, ring_count=6)
        s = bpy.context.active_object
        s.color = (0.9, 0.05, 0.05, 1)
        temp.append(s)
    cam = scene.camera
    if cam is None:
        cam = bpy.data.objects.new("cam", bpy.data.cameras.new("cam"))
        scene.collection.objects.link(cam)
        scene.camera = cam
    cam.data.type = "ORTHO"
    for plane in ("XZ", "XY"):
        g, (x0, x1, a0, a1) = _grid(scene, lo, hi, plane)
        g.color = (0.3, 0.3, 0.3, 1)
        labels = []
        rot = (math.pi / 2, 0, 0) if plane == "XZ" else (0, 0, 0)
        for x in np.arange(math.ceil(x0 * 10) / 10, x1, 0.1):
            loc = (x - 0.015, 0.6, a0 - 0.05) if plane == "XZ" else (x - 0.015, a0 - 0.05, -0.01)
            labels.append(_label(scene, "%d" % round(x * 100), loc, rot))
        for a in np.arange(math.ceil(a0 * 10) / 10, a1, 0.1):
            loc = (x0 - 0.09, 0.6, a - 0.012) if plane == "XZ" else (x0 - 0.09, a - 0.012, -0.01)
            labels.append(_label(scene, "%d" % round(a * 100), loc, rot))
        for l in labels:
            l.color = (0.2, 0.2, 0.2, 1)
        wx, wa = (x1 - x0) + 0.25, (a1 - a0) + 0.2
        cam.data.ortho_scale = max(wx, wa)
        scene.render.resolution_x = res if wx >= wa else int(res * wx / wa)
        scene.render.resolution_y = int(res * wa / wx) if wx >= wa else res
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
    for s in temp:
        bpy.data.objects.remove(s)
