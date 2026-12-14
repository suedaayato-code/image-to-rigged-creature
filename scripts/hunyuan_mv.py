"""Make a shape (no colour) from up to four views with Hunyuan3D-2mv on a running ComfyUI.
usage: hunyuan_mv.py <out.glb> front=<img> [left=<img>] [back=<img>] [right=<img>]
       [steps=30] [cfg=7.5] [octree=384] [seed=42]
(ComfyUI must already be running; its folder and address come from config.json.)
OPTIONAL STEP: Hunyuan3D-2mv is under the Tencent Hunyuan 3D 2.0 Community License, which does not allow use
in the European Union, the United Kingdom or South Korea. Read THIRD_PARTY.md before you download it.

The pictures are cut out with triposg_run.cut_background (plain coloured background, the same rule as TripoSG)
and put on white, then each view goes to the matching input of Hunyuan3Dv2ConditioningMultiView.
"left"/"right" are the creature's own left and right, seen from the side.
Model: models/checkpoints/hunyuan3d-dit-v2-mv.safetensors (tencent/Hunyuan3D-2mv, hunyuan3d-dit-v2-mv/model.fp16.safetensors).
Settings follow ComfyUI's own template 3d_hunyuan3d_multiview_to_model (shift 1.0, euler normal, resolution 3072,
VoxelToMesh surface net 0.6)."""
import json, sys, time, urllib.request, shutil, os, glob

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import itrc_config  # noqa: E402
URL = itrc_config.comfyui_url()
comfy = itrc_config.comfyui_dir()
out = sys.argv[1]
opt = dict(a.split("=", 1) for a in sys.argv[2:])
views = [v for v in ("front", "left", "back", "right") if v in opt]
steps, cfg = int(opt.get("steps", 30)), float(opt.get("cfg", 7.5))
octree, seed = int(opt.get("octree", 384)), int(opt.get("seed", 42))


def on_white(src, dst):
    """cut the plain background away and flatten on white"""
    sys.path.insert(0, HERE)
    from triposg_run import cut_background      # also puts <triposg_dir>/site (OpenCV etc.) on the path
    import cv2, numpy as np
    tmp = dst + ".rgba.png"
    cut_background(src, tmp)
    im = cv2.imread(tmp, cv2.IMREAD_UNCHANGED).astype(np.float32)
    a = im[:, :, 3:4] / 255.0
    rgb = im[:, :, :3] * a + 255.0 * (1 - a)
    cv2.imwrite(dst, rgb.astype(np.uint8))
    os.remove(tmp)


in_dir = os.path.join(comfy, "ComfyUI", "input"); os.makedirs(in_dir, exist_ok=True)
wf = {
    "1": {"class_type": "ImageOnlyCheckpointLoader", "inputs": {"ckpt_name": "hunyuan3d-dit-v2-mv.safetensors"}},
    "2": {"class_type": "ModelSamplingAuraFlow", "inputs": {"model": ["1", 0], "shift": 1.0}},
    "3": {"class_type": "Hunyuan3Dv2ConditioningMultiView", "inputs": {}},
    "4": {"class_type": "EmptyLatentHunyuan3Dv2", "inputs": {"resolution": 3072, "batch_size": 1}},
    "5": {"class_type": "KSampler", "inputs": {"model": ["2", 0], "seed": seed, "steps": steps, "cfg": cfg,
          "sampler_name": "euler", "scheduler": "normal", "positive": ["3", 0], "negative": ["3", 1],
          "latent_image": ["4", 0], "denoise": 1.0}},
    "6": {"class_type": "VAEDecodeHunyuan3D", "inputs": {"samples": ["5", 0], "vae": ["1", 2],
          "num_chunks": 8000, "octree_resolution": octree}},
    "7": {"class_type": "VoxelToMesh", "inputs": {"voxel": ["6", 0], "algorithm": "surface net", "threshold": 0.6}},
    "8": {"class_type": "SaveGLB", "inputs": {"mesh": ["7", 0], "filename_prefix": "mesh/itrc_mv"}},
}
for i, v in enumerate(views):
    name = "itrc_mv_%s.png" % v
    on_white(opt[v], os.path.join(in_dir, name))
    li, ce = str(20 + 2 * i), str(21 + 2 * i)
    wf[li] = {"class_type": "LoadImage", "inputs": {"image": name}}
    wf[ce] = {"class_type": "CLIPVisionEncode", "inputs": {"clip_vision": ["1", 1], "image": [li, 0], "crop": "none"}}
    wf["3"]["inputs"][v] = [ce, 0]


def call(path, data=None):
    req = urllib.request.Request(URL + path, data=json.dumps(data).encode() if data else None,
                                 headers={"Content-Type": "application/json"})
    return json.loads(urllib.request.urlopen(req, timeout=60).read())


t0 = time.time()
before = set(glob.glob(os.path.join(comfy, "ComfyUI", "output", "mesh", "itrc_mv*.glb")))
pid = call("/prompt", {"prompt": wf})["prompt_id"]
while True:
    hist = call("/history/" + pid)
    if pid in hist:
        st = hist[pid].get("status", {})
        if st.get("status_str") == "error":
            print("ERROR", json.dumps(st)[:2000]); sys.exit(1)
        break
    time.sleep(2)
new = sorted(set(glob.glob(os.path.join(comfy, "ComfyUI", "output", "mesh", "itrc_mv*.glb"))) - before, key=os.path.getmtime)
if not new:
    print("ERROR no glb written"); sys.exit(1)
os.makedirs(os.path.dirname(os.path.abspath(out)), exist_ok=True)
shutil.copyfile(new[-1], out)
print("MV saved", out, "views=%s steps=%d cfg=%.1f octree=%d %.1fs" % (",".join(views), steps, cfg, octree, time.time() - t0))
