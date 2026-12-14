"""Step 4a: turn photo-like skin images (made with flux_generate.py) into tileable textures for tex_1_bake.py.
For each zone in raptor_fit.json "SkinPhotos" (Back / Side / Belly):
  - remove the lighting falloff (divide by a heavy blur of the brightness)
  - make it tile (cross-fade with a half-offset copy, so the seams land where the original is kept)
  - move its average colour to the zone colour in "Skin" (Back / Side / Belly); the photo's own small
    colour and brightness changes stay
  - also write a height map (fine brightness detail) for the bumps
Writes <raptor>/skin/T_<Zone>_Color.png and T_<Zone>_Height.png (1024 px).
"HideStrip": {"Image", "Saturation"}: the hide laid flat as one long strip (belly at the top and bottom edges,
the back in the middle, head to the right; tex_1_bake.py wraps it round the body). Its colours are its own
(only less saturated); the width is cut where the picture repeats best and the seam is cross-faded so the
left and right edges join, the light is evened out along the strip only (across it, belly and back differ
on purpose). Writes T_Strip_Color.png / T_Strip_Height.png at the picture's own size.
python skin_1_prep.py <raptor folder> <raptor_fit.json>
"""
import json, os, sys

import numpy as np
from PIL import Image, ImageFilter

root, cfg_path = sys.argv[1], sys.argv[2]
cfg = json.load(open(cfg_path, encoding="utf-8"))
S = cfg["Skin"]
SIZE = 1024


def srgb_to_lin(c):
    return np.where(c > 0.04045, ((c + 0.055) / 1.055) ** 2.4, c / 12.92)


def lin_to_srgb(c):
    c = np.clip(c, 0, 1)
    return np.where(c > 0.0031308, 1.055 * c ** (1 / 2.4) - 0.055, c * 12.92)


def blur(a, radius):
    img = Image.fromarray(np.clip(a * 255, 0, 255).astype(np.uint8))
    return np.asarray(img.filter(ImageFilter.GaussianBlur(radius))).astype(np.float64) / 255


def tile(a):
    """cross-fade with the half-offset copy: weight 1 in the middle of the original, 0 at its edges"""
    h, w = a.shape[:2]
    y = np.minimum(np.arange(h), h - 1 - np.arange(h)) / (h / 2)
    x = np.minimum(np.arange(w), w - 1 - np.arange(w)) / (w / 2)
    wgt = np.clip(np.minimum.outer(y, x) * 2.5, 0, 1)
    wgt = wgt * wgt * (3 - 2 * wgt)
    if a.ndim == 3:
        wgt = wgt[..., None]
    shifted = np.roll(np.roll(a, h // 2, 0), w // 2, 1)
    return a * wgt + shifted * (1 - wgt)


for zone, rel in S["SkinPhotos"].items():
    src = Image.open(os.path.join(root, rel)).convert("RGB").resize((SIZE, SIZE), Image.LANCZOS)
    rgb = srgb_to_lin(np.asarray(src).astype(np.float64) / 255)
    lum = rgb @ np.array([0.2126, 0.7152, 0.0722])
    # lighting falloff out
    low = blur(lum, SIZE / 10)
    rgb = rgb / np.maximum(low, 1e-3)[..., None] * low.mean()
    rgb = tile(rgb)
    # average colour -> the zone colour (linear), keeping the photo's variation
    target = srgb_to_lin(np.array([int(S[zone].lstrip("#")[i:i + 2], 16) / 255 for i in (0, 2, 4)]))
    rgb = rgb * (target / rgb.reshape(-1, 3).mean(0))
    Image.fromarray((lin_to_srgb(rgb) * 255 + 0.5).astype(np.uint8)).save(os.path.join(root, "skin", "T_%s_Color.png" % zone))
    # height: fine detail of the brightness, 0..1
    lum = rgb @ np.array([0.2126, 0.7152, 0.0722])
    hp = lum - blur(lum / lum.max(), SIZE / 64) * lum.max()
    hp = (hp - np.percentile(hp, 2)) / (np.percentile(hp, 98) - np.percentile(hp, 2))
    Image.fromarray((np.clip(hp, 0, 1) * 255).astype(np.uint8)).save(os.path.join(root, "skin", "T_%s_Height.png" % zone))
    print("SKIN1 %s from %s -> mean %s" % (zone, rel, np.round(lin_to_srgb(rgb.reshape(-1, 3).mean(0)) * 255).astype(int)))


HSTRIP = S.get("HideStrip")
if HSTRIP and HSTRIP.get("Image"):
    src = np.asarray(Image.open(os.path.join(root, HSTRIP["Image"])).convert("RGB")).astype(np.float64) / 255
    rgb = srgb_to_lin(src)
    h, w = rgb.shape[:2]
    # where does the picture start over? compare a band at x with the band at the left edge
    band = 24
    best = min(range(int(w * 0.8), w - band), key=lambda x: np.abs(rgb[:, x:x + band] - rgb[:, :band]).mean())
    err = np.abs(rgb[:, best:best + band] - rgb[:, :band]).mean()
    rgb = rgb[:, :best]
    # the last band fades into the copy of the first band's neighbours (x = best.. continues as x = 0..)
    fade = np.linspace(0, 1, band)[None, :, None]
    tail = srgb_to_lin(src)[:, best - band:best]
    head = srgb_to_lin(src)[:, :band]
    nxt = srgb_to_lin(src)[:, best:best + band]        # what follows the cut = what the left edge should look like
    rgb[:, -band:] = tail * (1 - fade) + (tail - nxt + head) * fade
    w = rgb.shape[1]
    # light evened out along the strip: divide by a wide blur along X of each row's brightness (wrapping)
    lum = rgb @ np.array([0.2126, 0.7152, 0.0722])
    k = max(8, w // 6)
    pad = np.concatenate([lum[:, -k:], lum, lum[:, :k]], 1)
    cs = np.cumsum(np.pad(pad, ((0, 0), (1, 0))), 1)
    low = (cs[:, 2 * k + 1:] - cs[:, :-2 * k - 1])[:, :w] / (2 * k + 1)
    rgb = rgb / np.maximum(low, 1e-3)[..., None] * lum.mean(1, keepdims=True)[..., None]
    sat = HSTRIP.get("Saturation", 1.0)
    lum = rgb @ np.array([0.2126, 0.7152, 0.0722])
    rgb = lum[..., None] + (rgb - lum[..., None]) * sat
    Image.fromarray((lin_to_srgb(rgb) * 255 + 0.5).astype(np.uint8)).save(os.path.join(root, "skin", "T_Strip_Color.png"))
    lum = rgb @ np.array([0.2126, 0.7152, 0.0722])
    hp = lum - blur(lum / lum.max(), h / 32) * lum.max()
    hp = (hp - np.percentile(hp, 2)) / (np.percentile(hp, 98) - np.percentile(hp, 2))
    Image.fromarray((np.clip(hp, 0, 1) * 255).astype(np.uint8)).save(os.path.join(root, "skin", "T_Strip_Height.png"))
    print("SKIN1 strip from %s: %dx%d, repeats at x=%d (seam diff %.3f), saturation x%.2f" % (
        HSTRIP["Image"], w, h, best, err, sat))
