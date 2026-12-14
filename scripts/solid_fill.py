"""Step 3a': fill a hollow image->3D shape before rigging (after fit_1, before fit_2).

TripoSG can make a thin, drawn-from-the-side body as a hollow tube: an inner wall inside the outer one,
with small holes between them. Then fit_2's voxel remesh keeps the holes and Blender's automatic weights
fail for every vertex. This puts the shape in a grid of small boxes, closes holes smaller than CLOSE_CM,
fills everything that cannot be reached from outside, and makes a new closed skin. Joints read from
fit_1's pictures stay valid: the shape does not move.

Three steps (Blender has no scipy/scikit-image; ComfyUI's Python has them through <triposg_dir>/site):
  blender -b --factory-startup -P solid_fill.py -- export <fit1.blend> <name> <tmp_in.npz>
  python -s solid_fill.py fill <tmp_in.npz> <tmp_out.npz> [pitch_cm=0.3] [close_cm=0.9] [min_cm3=0.05] [hole_cm=0]
                                [keep=x0,x1,y0,y1,z0,z1 (cm)] [keep_depth_cm=1.0] [drop_cm=0.6] [ramp_cm=3]
  blender -b --factory-startup -P solid_fill.py -- import <fit1.blend> <name> <tmp_out.npz> <fit1s.blend>
Units are fit_1's (metres, the animal 1.2 m tall), so pitch 0.3 cm is about 1 cm on a 3-4 m animal.
hole_cm: holes wider than 2 x close_cm let the outside reach the hollow inside, and the body stays a shell
(the dragon's torso and neck had 3 cm walls). With hole_cm > 0 the outside is flooded from the border only
through space at least hole_cm away from the skin (holes narrower than 2 x hole_cm stop it), then grown back
by hole_cm, so the outer surface stays where it was. Narrow pockets deeper than hole_cm fill up too.
keep: a box (fit_1 cm) where the image->3D triangles themselves are kept (the mane's separate locks, the
open mouth and teeth): the boxes glued the locks into one crust and shut the mouth, because their gaps are
finer than the pitch. In the box the filled shape only stays as a core, keep_depth_cm under its surface
(solid inside, for the weights and the thickness); the kept triangles more than drop_cm inside the filled
shape (the hollow tube's inner wall) are dropped. Hollows shut in anywhere are filled.
Near the box's walls the core grows back to the whole filled shape over ramp_cm (no step on the neck).
The kept triangles and the filled shape are written apart (import makes <name>Keep beside <name>): fit_2
remeshes only the filled shape and joins the kept triangles after it (vertex group "Keep"), fit_3 thins
them with their own budget.
"""
import os, sys

try:
    import bpy
except ImportError:
    bpy = None


def blender_main(args):
    import numpy as np
    mode = args[0]
    bpy.ops.wm.open_mainfile(filepath=args[1])
    ob = bpy.data.objects[args[2]]
    me = ob.data
    if mode == "export":
        v = np.zeros(len(me.vertices) * 3, np.float32); me.vertices.foreach_get("co", v)
        me.calc_loop_triangles()
        f = np.zeros(len(me.loop_triangles) * 3, np.int32); me.loop_triangles.foreach_get("vertices", f)
        np.savez(args[3], verts=v.reshape(-1, 3), faces=f.reshape(-1, 3))
        print("SOLID export verts=%d tris=%d -> %s" % (len(me.vertices), len(f) // 3, args[3]))
    else:
        d = np.load(args[3])
        new = bpy.data.meshes.new(me.name + "_solid")
        new.from_pydata(d["verts"].tolist(), [], d["faces"].tolist())
        new.update()
        ob.data = new
        bpy.data.meshes.remove(me)
        if "kverts" in d:
            km = bpy.data.meshes.new(args[2] + "Keep")
            km.from_pydata(d["kverts"].tolist(), [], d["kfaces"].tolist())
            km.update()
            keep = bpy.data.objects.new(args[2] + "Keep", km)
            keep.matrix_world = ob.matrix_world.copy()
            for c in ob.users_collection:
                c.objects.link(keep)
            print("SOLID import kept surface %s faces=%d" % (keep.name, len(km.polygons)))
        bpy.ops.wm.save_as_mainfile(filepath=args[4])
        print("SOLID import verts=%d faces=%d -> %s" % (len(new.vertices), len(new.polygons), args[4]))


def fill_main(args):
    sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
    import itrc_config
    sys.path.append(os.path.join(itrc_config.triposg_dir(), "site"))
    import numpy as np, trimesh
    from scipy import ndimage
    from skimage import measure
    src, dst = args[0], args[1]
    d = np.load(src)
    m = trimesh.Trimesh(d["verts"], d["faces"], process=False)
    pitch = (float(args[2]) if len(args) > 2 else 0.3) / 100
    close = (float(args[3]) if len(args) > 3 else 0.9) / 100
    min_vox = (float(args[4]) if len(args) > 4 else 0.05) / 1e6 / pitch ** 3
    hole = (float(args[5]) if len(args) > 5 else 0.0) / 100
    keep_box = [float(c) / 100 for c in args[6].split(",")] if len(args) > 6 and args[6] not in ("", "-") else None
    keep_depth = (float(args[7]) if len(args) > 7 else 1.0) / 100
    drop = (float(args[8]) if len(args) > 8 else 0.6) / 100
    ramp = (float(args[9]) if len(args) > 9 else 3.0) / 100
    r = int(round(close / pitch))
    pad = (r + 3) * pitch
    lo = m.bounds[0] - pad
    dims = np.ceil((m.bounds[1] + pad - lo) / pitch).astype(int) + 1
    # surface voxels from points spread over every triangle (about 6 per voxel face)
    n = int(6 * m.area / pitch ** 2)
    pts = np.vstack([trimesh.sample.sample_surface(m, n, seed=1)[0], m.vertices])
    idx = np.floor((pts - lo) / pitch).astype(int)
    shell = np.zeros(dims, bool)
    shell[idx[:, 0], idx[:, 1], idx[:, 2]] = True
    # close small holes: grow the shell by r, fill what the outside cannot reach, shrink back by r
    grown = ndimage.distance_transform_edt(~shell) <= r + 0.5

    def from_border(mask):
        lab, _ = ndimage.label(mask)
        border = np.unique(np.concatenate([lab[0].ravel(), lab[-1].ravel(), lab[:, 0].ravel(),
                                           lab[:, -1].ravel(), lab[:, :, 0].ravel(), lab[:, :, -1].ravel()]))
        return np.isin(lab, border[border > 0])

    outside = from_border(~grown)
    hv = int(round(hole / pitch))
    if hv > 0:
        # flood only through space far from the skin (big holes stop it), then grow back to the skin
        far = outside & (ndimage.distance_transform_edt(~shell) > hv + 0.5)
        ext = from_border(far)
        ext = (ndimage.distance_transform_edt(~ext) <= hv + 0.5) & outside
        print("SOLID hole=%.2fcm: hollow inside reached through holes, now filled: %d vox" % (hole * 100, int((outside & ~ext).sum())))
        outside = ext
        del far, ext
    solid = ndimage.distance_transform_edt(~outside) > r + 0.5
    solid |= shell                                   # thin parts (whiskers of the mane) are kept as they were
    solid = ~from_border(~solid)                     # hollows shut in anywhere
    lab, k = ndimage.label(solid)
    sizes = ndimage.sum(solid, lab, range(1, k + 1))
    keep = np.isin(lab, 1 + np.where(sizes >= min_vox)[0])
    print("SOLID grid=%s pitch=%.2fcm close=%.2fcm parts=%d kept=%d filled_vox=%d shell_vox=%d" % (
        tuple(dims), pitch * 100, close * 100, k, int((sizes >= min_vox).sum()), int(keep.sum()), int(shell.sum())))
    src_vol = keep
    if keep_box:
        def wall(p, a):       # how far inside the box along axis a (negative outside), 0..1 over ramp
            return np.clip(np.minimum(p - keep_box[2 * a], keep_box[2 * a + 1] - p) / ramp, 0, 1)
        g = [wall(np.arange(dims[a]) * pitch + lo[a], a) for a in range(3)]
        inner = np.minimum(np.minimum(g[0][:, None, None], g[1][None, :, None]), g[2][None, None, :])
        depth = ndimage.distance_transform_edt(keep)                  # voxels under the filled surface
        src_vol = depth > (keep_depth / pitch) * inner
        del inner
    vol = ndimage.gaussian_filter(src_vol.astype(np.float32), 0.8)
    v, f, _, _ = measure.marching_cubes(vol, 0.5, spacing=(pitch, pitch, pitch))
    v = v + lo
    out = trimesh.Trimesh(v, f[:, ::-1], process=True)    # skimage faces point inward for this volume
    if out.volume < 0:
        out.invert()
    if keep_box:
        tri = m.vertices[m.faces]
        c = tri.mean(1)
        inside = np.min([wall(c[:, a], a) for a in range(3)], axis=0) > 0.5
        ci = np.clip(np.floor((tri.mean(1) - lo) / pitch).astype(int), 0, np.array(dims) - 1)
        deep = depth[ci[:, 0], ci[:, 1], ci[:, 2]] > drop / pitch
        sel = inside & ~deep
        part = trimesh.Trimesh(m.vertices, m.faces[sel], process=True)
        print("SOLID keep box %s cm: core %.1f cm under the surface; image->3D triangles kept %d, dropped inside %d" % (
            [round(c * 100, 1) for c in keep_box], keep_depth * 100, int(sel.sum()), int((inside & deep).sum())))
        np.savez(dst, verts=out.vertices.astype(np.float32), faces=out.faces.astype(np.int32),
                 kverts=part.vertices.astype(np.float32), kfaces=part.faces.astype(np.int32))
        print("SOLID out core verts=%d faces=%d watertight=%s, kept verts=%d faces=%d" % (
            len(out.vertices), len(out.faces), out.is_watertight, len(part.vertices), len(part.faces)))
        return
    print("SOLID out verts=%d faces=%d watertight=%s (in %.4f m3)" % (
        len(out.vertices), len(out.faces), out.is_watertight, abs(m.volume)))
    np.savez(dst, verts=out.vertices.astype(np.float32), faces=out.faces.astype(np.int32))


if bpy is not None:
    blender_main(sys.argv[sys.argv.index("--") + 1:])
elif __name__ == "__main__":
    if sys.argv[1] != "fill":
        sys.exit("usage: python solid_fill.py fill <in.npz> <out.npz> [pitch_cm] [close_cm] [min_cm3] [hole_cm] [keep box] [keep_depth_cm] [drop_cm] [ramp_cm]")
    fill_main(sys.argv[2:])
