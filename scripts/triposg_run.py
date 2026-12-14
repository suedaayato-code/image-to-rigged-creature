"""Make a mesh (shape only) from one image with TripoSG (MIT, VAST-AI-Research/TripoSG).

Runs on ComfyUI's embedded Python (it has CUDA PyTorch). config.json "triposg_dir" holds code/ (a clone of the
TripoSG repository), weights/TripoSG/ (the model from Hugging Face) and site/ (packages ComfyUI lacks).
Avoids the two non-commercial parts TripoSG normally uses:
  - RMBG-1.4 (background removal): we cut the plain studio background ourselves and pass an RGBA image,
    so TripoSG's own alpha path is taken and RMBG is never loaded.
  - diso (CC BY-NC, used only by the "flash" decoder): a stub module stops the import, and we call the
    hierarchical decoder, which uses scikit-image marching cubes.

usage: python triposg_run.py <image.png> <out.glb> [seed] [steps] [guidance] [octree_depth]
"""
import os, sys, types, time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import itrc_config  # noqa: E402
TOOLS = itrc_config.triposg_dir()
sys.path.append(os.path.join(TOOLS, "site"))          # after ComfyUI's own packages
sys.path.insert(0, os.path.join(TOOLS, "code"))
sys.path.insert(0, os.path.join(TOOLS, "code", "scripts"))
sys.modules["diso"] = types.SimpleNamespace(DiffDMC=None)   # never used on the hierarchical path

import numpy as np
import cv2
import torch
import trimesh

# TripoSG was written for an older diffusers that still had its own LayerNorm (a fallback for old torch).
import diffusers.models.normalization as _dn
if not hasattr(_dn, "LayerNorm"):
    _dn.LayerNorm = torch.nn.LayerNorm


def cut_background(src, dst):
    """Plain studio background (smooth gradient / vignette) -> alpha. The background is modelled as a
    smooth cubic surface per colour channel, fitted to the pixels that are not the animal (two passes),
    then GrabCut refines the edge. Soft floor shadows mostly drop out."""
    img = cv2.imread(src, cv2.IMREAD_COLOR)
    h, w = img.shape[:2]
    f = img.astype(np.float32)
    s = 4                                                            # fit on a smaller copy
    small = cv2.resize(f, (w // s, h // s), interpolation=cv2.INTER_AREA)
    yy, xx = np.mgrid[0:h // s, 0:w // s].astype(np.float32)
    xn, yn = xx / (w // s) * 2 - 1, yy / (h // s) * 2 - 1
    terms = [xn ** i * yn ** j for i in range(4) for j in range(4 - i)]
    A = np.stack([t.ravel() for t in terms], 1)
    yyf, xxf = np.mgrid[0:h, 0:w].astype(np.float32)
    xf, yf = xxf / w * 2 - 1, yyf / h * 2 - 1
    Af = [xf ** i * yf ** j for i in range(4) for j in range(4 - i)]
    # first guess of "background": the outer frame of the image
    use = np.zeros((h // s, w // s), bool)
    m = max(4, (w // s) // 12)
    use[:m], use[-m:], use[:, :m], use[:, -m:] = True, True, True, True
    for _ in range(3):
        coef = [np.linalg.lstsq(A[use.ravel()], small[..., c].ravel()[use.ravel()], rcond=None)[0] for c in range(3)]
        bg_small = np.stack([(A @ coef[c]).reshape(h // s, w // s) for c in range(3)], -1)
        d_small = np.linalg.norm(small - bg_small, axis=2)
        use = cv2.erode((d_small < 14).astype(np.uint8), np.ones((5, 5), np.uint8)) > 0
    bg = np.stack([sum(c * t for c, t in zip(coef[k], Af)) for k in range(3)], -1)
    diff = np.linalg.norm(f - bg, axis=2)
    sure_fg = diff > 50
    maybe_fg = diff > 20
    mask = np.full((h, w), cv2.GC_BGD, np.uint8)
    mask[maybe_fg] = cv2.GC_PR_FGD
    mask[sure_fg] = cv2.GC_FGD
    bgd, fgd = np.zeros((1, 65), np.float64), np.zeros((1, 65), np.float64)
    cv2.grabCut(img, mask, None, bgd, fgd, 4, cv2.GC_INIT_WITH_MASK)
    alpha = np.where((mask == cv2.GC_FGD) | (mask == cv2.GC_PR_FGD), 255, 0).astype(np.uint8)
    # keep the biggest piece only
    n, lab, stats, _ = cv2.connectedComponentsWithStats(alpha, 8)
    if n > 1:
        big = 1 + int(np.argmax(stats[1:, cv2.CC_STAT_AREA]))
        alpha = np.where(lab == big, 255, 0).astype(np.uint8)
    # floor shadow: grey, same hue as the background, only somewhat darker, in the lowest part
    ratio = f / np.maximum(bg, 1)
    lum = ratio.mean(2)
    tint = np.abs(ratio - lum[..., None]).max(2)
    ys = np.where(alpha.any(1))[0]
    low = np.zeros((h, w), bool)
    if len(ys):
        low[ys[0] + int((ys[-1] - ys[0]) * 0.8):] = True
    shadow = low & (lum > 0.4) & (lum < 0.93) & (tint < 0.06)
    alpha[shadow] = 0
    alpha = cv2.morphologyEx(alpha, cv2.MORPH_OPEN, np.ones((3, 3), np.uint8))
    n, lab, stats, _ = cv2.connectedComponentsWithStats(alpha, 8)
    if n > 1:
        big = 1 + int(np.argmax(stats[1:, cv2.CC_STAT_AREA]))
        alpha = np.where(lab == big, 255, 0).astype(np.uint8)
    alpha = cv2.morphologyEx(alpha, cv2.MORPH_CLOSE, cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (11, 11)))
    cv2.imwrite(dst, np.dstack([img, alpha]))
    return float((alpha > 0).mean())


def main():
    if sys.argv[1] == "--mask-only":                  # triposg_run.py --mask-only <image> <out_rgba.png>
        print("TRIPOSG mask cover=%.3f" % cut_background(sys.argv[2], sys.argv[3]))
        return
    image, out = sys.argv[1], sys.argv[2]
    seed = int(sys.argv[3]) if len(sys.argv) > 3 else 42
    steps = int(sys.argv[4]) if len(sys.argv) > 4 else 50
    guidance = float(sys.argv[5]) if len(sys.argv) > 5 else 7.0
    depth = int(sys.argv[6]) if len(sys.argv) > 6 else 9

    from image_process import prepare_image
    from triposg.pipelines.pipeline_triposg import TripoSGPipeline
    # newer diffusers loads only modules that are already imported (model_index.json names these)
    import triposg.schedulers.scheduling_rectified_flow  # noqa: F401
    import triposg.models.transformers.triposg_transformer  # noqa: F401
    import triposg.models.autoencoders.autoencoder_kl_triposg  # noqa: F401

    t0 = time.time()
    rgba = os.path.splitext(out)[0] + "_rgba.png"
    cover = cut_background(image, rgba)
    print("TRIPOSG mask cover=%.3f -> %s" % (cover, rgba))

    pipe = TripoSGPipeline.from_pretrained(os.path.join(TOOLS, "weights", "TripoSG")).to("cuda", torch.float16)
    img = prepare_image(rgba, bg_color=np.array([1.0, 1.0, 1.0]), rmbg_net=None)
    img.save(os.path.splitext(out)[0] + "_input.png")
    with torch.no_grad():
        res = pipe(image=img, generator=torch.Generator(device="cuda").manual_seed(seed),
                   num_inference_steps=steps, guidance_scale=guidance,
                   use_flash_decoder=False, dense_octree_depth=8, hierarchical_octree_depth=depth).samples[0]
    mesh = trimesh.Trimesh(res[0].astype(np.float32), np.ascontiguousarray(res[1]))
    mesh.export(out)
    print("TRIPOSG done verts=%d faces=%d %.1fs peakVRAM=%.2fGB -> %s" % (
        len(mesh.vertices), len(mesh.faces), time.time() - t0,
        torch.cuda.max_memory_allocated() / 1e9, out))


if __name__ == "__main__":
    main()
