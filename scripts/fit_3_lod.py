"""Step 3c: thin the fitted skin to the game's triangle budget (bone weights are kept) and export
clay views + an FBX for a first look.
blender -b -P fit_3_lod.py -- <fit2.blend> <out.blend> [tris=25000] [keep_tris]
keep_tris: of tris, how many go to the image->3D triangles fit_2 kept as they were (vertex group "Keep":
the mane's locks and the open mouth); thinned evenly with the rest, they would get a few hundred.
"""
import bpy, sys, os
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

args = sys.argv[sys.argv.index("--") + 1:]
src, out = args[:2]
TRIS = int(args[2]) if len(args) > 2 else 25000
KEEP_TRIS = int(args[3]) if len(args) > 3 else 0

bpy.ops.wm.open_mainfile(filepath=src)
body = next(o for o in bpy.data.objects if o.type == "MESH" and not o.name.endswith("High"))   # <name>High: detail copy, kept as is
bpy.context.view_layer.objects.active = body
for o in bpy.context.selected_objects:
    o.select_set(False)
body.select_set(True)
tri = body.modifiers.new("tri", "TRIANGULATE")
bpy.ops.object.modifier_apply(modifier=tri.name)
n = len(body.data.polygons)


def thin(ob, tris):
    bpy.context.view_layer.objects.active = ob
    m = ob.modifiers.new("dec", "DECIMATE")
    m.ratio = min(1.0, tris / max(len(ob.data.polygons), 1))
    m.use_symmetry = False
    bpy.ops.object.modifier_apply(modifier=m.name)


kg = body.vertex_groups.get("Keep")
if kg and KEEP_TRIS:
    bpy.ops.object.mode_set(mode="EDIT")
    bpy.ops.mesh.select_all(action="DESELECT")
    body.vertex_groups.active_index = kg.index
    bpy.ops.object.vertex_group_select()
    bpy.ops.mesh.separate(type="SELECTED")
    bpy.ops.object.mode_set(mode="OBJECT")
    part = next(o for o in bpy.context.selected_objects if o is not body)
    nk = len(part.data.polygons)
    thin(part, KEEP_TRIS)
    thin(body, TRIS - KEEP_TRIS)
    bpy.ops.object.select_all(action="DESELECT")
    part.select_set(True)
    body.select_set(True)
    bpy.context.view_layer.objects.active = body
    bpy.ops.object.join()
    print("FIT3 kept surface %d -> %d tris" % (nk, KEEP_TRIS))
else:
    thin(body, TRIS)
# the vertex group "Keep" stays: tex_1_bake.py tells hair (locks standing off the body) from it, then removes it
# keep the armature modifier last
for m in body.modifiers:
    if m.type == "ARMATURE":
        body.modifiers.move(body.modifiers.find(m.name), len(body.modifiers) - 1)
bpy.ops.object.shade_smooth()
print("FIT3 tris %d -> %d" % (n, len(body.data.polygons)))
bpy.ops.wm.save_as_mainfile(filepath=out)
