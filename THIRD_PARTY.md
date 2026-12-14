# Third-party tools and models

This repository contains only its own scripts (MIT). It does **not** include, bundle or redistribute any of the
tools or model weights below. The scripts call them on your PC; you download each one yourself from its
official page and accept its license there. Check each license yourself before you use the results,
especially commercially — the table is a summary, not legal advice.

| Name | License | Role | Required? |
|---|---|---|---|
| [FLUX.1 schnell](https://huggingface.co/black-forest-labs/FLUX.1-schnell) (Black Forest Labs) | Apache-2.0 | draws the source picture and the skin / eye pictures (a GGUF conversion, loaded with ComfyUI-GGUF) | yes |
| [TripoSG](https://github.com/VAST-AI-Research/TripoSG) (VAST) | MIT | picture → 3D shape | yes |
| [DINOv2](https://github.com/facebookresearch/dinov2) (Meta) | Apache-2.0 | image encoder inside TripoSG | yes (comes with TripoSG's weights) |
| [ComfyUI](https://github.com/comfyanonymous/ComfyUI) | GPL-3.0 | runs FLUX / Qwen / Hunyuan3D; the scripts only talk to it over its local HTTP API | yes |
| [ComfyUI-GGUF](https://github.com/city96/ComfyUI-GGUF) | Apache-2.0 | loads the GGUF models in ComfyUI | yes |
| [Blender](https://www.blender.org/) | GPL-3.0 | rigging, baking, animation, FBX export; the scripts are run by Blender (`blender -b -P`) | yes |
| [Qwen-Image-Edit-2511](https://huggingface.co/Qwen/Qwen-Image-Edit-2511) (Alibaba Qwen), [Qwen2.5-VL-7B-Instruct](https://huggingface.co/Qwen/Qwen2.5-VL-7B-Instruct), [Lightning LoRA](https://huggingface.co/lightx2v/Qwen-Image-Edit-2511-Lightning) (lightx2v) | Apache-2.0 | change part of a picture in words (`qwen_edit.py`) | optional |
| [Hunyuan3D-2mv](https://huggingface.co/tencent/Hunyuan3D-2mv) (Tencent) | Tencent Hunyuan 3D 2.0 Community License | shape from several views (`hunyuan_mv.py`) | **optional — see below** |

## Hunyuan3D-2mv: not usable in the EU, the UK or South Korea

The Tencent Hunyuan 3D 2.0 Community License does not grant rights in the European Union, the United Kingdom
or South Korea, and it has further conditions (for example for large user numbers). That is why step 2'
(`hunyuan_mv.py`) is optional and nothing else depends on it: the pipeline works with TripoSG alone. Read the
license on the model's page before you download it, and do not use it where it does not apply.

## TripoSG without its non-commercial parts

TripoSG itself is MIT, but its default pipeline uses two parts under non-commercial licenses:

- **RMBG-1.4** (BRIA, background removal, non-commercial license). `triposg_run.py` cuts the plain studio
  background out itself (a smooth background model plus OpenCV GrabCut) and hands TripoSG an RGBA picture,
  so TripoSG takes its alpha path and RMBG-1.4 is never loaded or downloaded.
- **diso** (CC BY-NC, used only by TripoSG's "flash" decoder). `triposg_run.py` puts a stub module in its
  place and calls the hierarchical decoder (`use_flash_decoder=False`), which uses scikit-image's marching
  cubes.

Keeping both out keeps every required part of the pipeline under permissive licenses (MIT / Apache-2.0),
plus GPL-3.0 programs that are only run, not linked or copied. Please keep it that way in contributions:
do not add a dependency on RMBG-1.4 or diso.

## Model weights

Download each model from its official page (links above). The file names the scripts expect are written at
the top of `scripts/flux_generate.py`, `scripts/qwen_edit.py`, `scripts/hunyuan_mv.py` and in the README.
Converted files (GGUF) come from third parties; check that the converter kept the original license.

## Body proportions

The raptor example's leg ratios (`Paper` in `examples/raptor_fit.json`) are three numbers — the femur, tibia
and metatarsal III lengths of *Velociraptor mongoliensis* IGM 100/986 — taken from a published paper
([PMC4728391](https://pmc.ncbi.nlm.nih.gov/articles/PMC4728391/)). Only their ratios are used. No text or
figure of the paper is included.

## Python packages

The scripts also import numpy, Pillow, OpenCV, trimesh, scikit-image, SciPy, diffusers and PyTorch through the
Python environments above (each under its own open-source license). They are installed by you, not shipped
here.
