"""Change part of a picture with Qwen-Image-Edit-2511 (GGUF) on a running ComfyUI, e.g.
"add two horns pointing down from the lower jaw" or "make the wings twice as big".
usage: qwen_edit.py <out_dir> <name> <seed> <source image> <instruction> [steps]
(ComfyUI must already be running; its folder and address come from config.json. Writes <out_dir>/<name>_s<seed>.png.)

Models (README, "Fix part of a picture"): models/unet/qwen-image-edit-2511-Q4_K_M.gguf,
models/text_encoders/Qwen2.5-VL-7B-Instruct-Q4_K_M.gguf and its mmproj (the file name must contain
"Qwen2.5-VL-7B-Instruct" and "mmproj", or the GGUF loader cannot find it), models/vae/qwen_image_vae.safetensors,
models/loras/Qwen-Image-Edit-2511-Lightning-4steps-V1.0-bf16.safetensors (4 steps instead of 20-40)."""
import json, sys, time, urllib.request, shutil, os
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import itrc_config  # noqa: E402

URL = itrc_config.comfyui_url()
comfy = itrc_config.comfyui_dir()
out_dir, name, seed, src, prompt = sys.argv[1], sys.argv[2], int(sys.argv[3]), sys.argv[4], sys.argv[5]
steps = int(sys.argv[6]) if len(sys.argv) > 6 else 4

in_dir = os.path.join(comfy, "ComfyUI", "input"); os.makedirs(in_dir, exist_ok=True)
in_name = "itrc_edit_" + os.path.basename(src)
shutil.copyfile(src, os.path.join(in_dir, in_name))

wf = {
    "1": {"class_type": "UnetLoaderGGUF", "inputs": {"unet_name": "qwen-image-edit-2511-Q4_K_M.gguf"}},
    "2": {"class_type": "LoraLoaderModelOnly", "inputs": {"model": ["1", 0], "strength_model": 1.0,
          "lora_name": "Qwen-Image-Edit-2511-Lightning-4steps-V1.0-bf16.safetensors"}},
    "3": {"class_type": "ModelSamplingAuraFlow", "inputs": {"model": ["2", 0], "shift": 3.0}},
    "4": {"class_type": "CFGNorm", "inputs": {"model": ["3", 0], "strength": 1.0}},
    "5": {"class_type": "CLIPLoaderGGUF", "inputs": {"clip_name": "Qwen2.5-VL-7B-Instruct-Q4_K_M.gguf", "type": "qwen_image"}},
    "6": {"class_type": "VAELoader", "inputs": {"vae_name": "qwen_image_vae.safetensors"}},
    "7": {"class_type": "LoadImage", "inputs": {"image": in_name}},
    "8": {"class_type": "ImageScaleToTotalPixels", "inputs": {"image": ["7", 0], "upscale_method": "lanczos", "megapixels": 1.0, "resolution_steps": 8}},
    "9": {"class_type": "TextEncodeQwenImageEditPlus", "inputs": {"clip": ["5", 0], "prompt": prompt, "vae": ["6", 0], "image1": ["8", 0]}},
    "10": {"class_type": "TextEncodeQwenImageEditPlus", "inputs": {"clip": ["5", 0], "prompt": "", "vae": ["6", 0], "image1": ["8", 0]}},
    "11": {"class_type": "VAEEncode", "inputs": {"pixels": ["8", 0], "vae": ["6", 0]}},
    "12": {"class_type": "KSampler", "inputs": {"model": ["4", 0], "seed": seed, "steps": steps, "cfg": 1.0,
           "sampler_name": "euler", "scheduler": "simple", "positive": ["9", 0], "negative": ["10", 0],
           "latent_image": ["11", 0], "denoise": 1.0}},
    "13": {"class_type": "VAEDecode", "inputs": {"samples": ["12", 0], "vae": ["6", 0]}},
    "14": {"class_type": "SaveImage", "inputs": {"images": ["13", 0], "filename_prefix": name}},
}

def call(path, data=None):
    req = urllib.request.Request(URL + path, data=json.dumps(data).encode() if data else None,
                                 headers={"Content-Type": "application/json"})
    return json.loads(urllib.request.urlopen(req, timeout=60).read())

t0 = time.time()
pid = call("/prompt", {"prompt": wf})["prompt_id"]
while True:
    hist = call("/history/" + pid)
    if pid in hist:
        st = hist[pid].get("status", {})
        if st.get("status_str") == "error":
            print("ERROR", json.dumps(st)[:2000]); sys.exit(1)
        imgs = hist[pid]["outputs"]["14"]["images"]
        break
    time.sleep(2)
os.makedirs(out_dir, exist_ok=True)
for im in imgs:
    dst = os.path.join(out_dir, "%s_s%d.png" % (name, seed))
    shutil.copyfile(os.path.join(comfy, "ComfyUI", "output", im.get("subfolder", ""), im["filename"]), dst)
    print("saved", dst, "%.1fs" % (time.time() - t0))
