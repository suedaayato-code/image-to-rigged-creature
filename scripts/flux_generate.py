"""Queue one FLUX schnell image on a running ComfyUI and copy the result.
usage: flux_generate.py <out_dir> <name> <seed> <width> <height> <prompt> [<from image> <denoise>]
(ComfyUI must already be running; its folder and address come from config.json)
With <from image>, the picture is redrawn from that image (image-to-image) instead of from noise:
Give width and height 0 to keep the source picture's size. denoise 0.35-0.5 keeps the pose and shape and cleans the details, 0.6-0.75 keeps only the overall look.
Used to redo the candidate you liked best (README, "Pick, then redraw")."""
import json, sys, time, urllib.request, shutil, os
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import itrc_config  # noqa: E402
from_img = sys.argv[7] if len(sys.argv) > 7 else ""
denoise = float(sys.argv[8]) if len(sys.argv) > 8 else 0.5

URL = itrc_config.comfyui_url()
COMFY = itrc_config.comfyui_dir()
out_dir, name, seed, w, h, prompt = sys.argv[1], sys.argv[2], int(sys.argv[3]), int(sys.argv[4]), int(sys.argv[5]), sys.argv[6]

wf = {
    "1": {"class_type": "UnetLoaderGGUF", "inputs": {"unet_name": "flux1-schnell-Q4_K_S.gguf"}},
    "2": {"class_type": "DualCLIPLoaderGGUF", "inputs": {"clip_name1": "clip_l.safetensors",
          "clip_name2": "t5-v1_1-xxl-encoder-Q4_K_M.gguf", "type": "flux"}},
    "3": {"class_type": "VAELoader", "inputs": {"vae_name": "ae.safetensors"}},
    "4": {"class_type": "CLIPTextEncode", "inputs": {"text": prompt, "clip": ["2", 0]}},
    "7": {"class_type": "CLIPTextEncode", "inputs": {"text": "", "clip": ["2", 0]}},
    "5": {"class_type": "EmptySD3LatentImage", "inputs": {"width": w, "height": h, "batch_size": 1}},
    "6": {"class_type": "KSampler", "inputs": {"model": ["1", 0], "seed": seed, "steps": 4, "cfg": 1.0,
          "sampler_name": "euler", "scheduler": "simple", "positive": ["4", 0], "negative": ["7", 0],
          "latent_image": ["5", 0], "denoise": 1.0}},
    "8": {"class_type": "VAEDecode", "inputs": {"samples": ["6", 0], "vae": ["3", 0]}},
    "9": {"class_type": "SaveImage", "inputs": {"images": ["8", 0], "filename_prefix": name}},
}
if from_img and (w <= 0 or h <= 0):
    # width/height 0: keep the source picture's size (rounded to 64), so the redraw does not crop wings or tail
    from PIL import Image
    sw, sh = Image.open(from_img).size
    w, h = max(64, round(sw / 64) * 64), max(64, round(sh / 64) * 64)
    wf["5"]["inputs"].update(width=w, height=h)
if from_img:
    # ComfyUI reads input pictures from its own input folder
    in_dir = os.path.join(COMFY, "ComfyUI", "input"); os.makedirs(in_dir, exist_ok=True)
    in_name = "itrc_from_" + os.path.basename(from_img)
    shutil.copyfile(from_img, os.path.join(in_dir, in_name))
    wf["10"] = {"class_type": "LoadImage", "inputs": {"image": in_name}}
    wf["11"] = {"class_type": "ImageScale", "inputs": {"image": ["10", 0], "upscale_method": "lanczos",
                "width": w, "height": h, "crop": "center"}}
    wf["12"] = {"class_type": "VAEEncode", "inputs": {"pixels": ["11", 0], "vae": ["3", 0]}}
    wf["6"]["inputs"]["latent_image"] = ["12", 0]
    wf["6"]["inputs"]["denoise"] = denoise
    del wf["5"]

def call(path, data=None):
    req = urllib.request.Request(URL + path, data=json.dumps(data).encode() if data else None,
                                 headers={"Content-Type": "application/json"})
    return json.loads(urllib.request.urlopen(req, timeout=30).read())

t0 = time.time()
pid = call("/prompt", {"prompt": wf})["prompt_id"]
while True:
    hist = call("/history/" + pid)
    if pid in hist:
        st = hist[pid].get("status", {})
        if st.get("status_str") == "error":
            print("ERROR", json.dumps(st)[:2000]); sys.exit(1)
        imgs = hist[pid]["outputs"]["9"]["images"]
        break
    time.sleep(1)
comfy_out = os.path.join(COMFY, "ComfyUI", "output")
os.makedirs(out_dir, exist_ok=True)
for im in imgs:
    src = os.path.join(comfy_out, im.get("subfolder", ""), im["filename"])
    dst = os.path.join(out_dir, "%s_s%d.png" % (name, seed))
    shutil.copyfile(src, dst)
    print("saved", dst, "%.1fs" % (time.time() - t0))
