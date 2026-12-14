# image-to-rigged-creature

[日本語](README.ja.md)

Turn an AI-generated picture into a **rigged, textured, animated creature** (FBX) with Blender scripts — on a
Windows PC with an **8 GB GPU**.

```
picture  ->  shape  ->  bones  ->  colour  ->  motion
FLUX.1      TripoSG    Blender    Blender     Blender
schnell     (MIT)      fit_1-3    tex_1_bake  anim_1 / anim_2
```

- Two-legged animals (a raptor) and four-legged animals with wings (a dragon) are covered by the two examples
  in [`examples/`](examples/).
- Every number for a creature (joints, leg ratios, skin colours, scale sizes, motion timing) lives in one
  JSON file, `<name>_fit.json`. A new creature is mostly a new JSON file, not new code.
- Everything runs locally. Model weights are **not** included: download each from its official page (see
  [THIRD_PARTY.md](THIRD_PARTY.md)).
- The output is one FBX (skeletal mesh + all actions) and PNG textures (BaseColor, Normal, Roughness, optional
  Emissive), ready for a game engine. Importing into Unreal Engine is described in
  [`optional/unreal/`](optional/unreal/README.md).

Status: v0.1.0, the first public cut of scripts used to build several creatures. Expect rough edges.

## Example results

_Pictures made on a local PC go here (clay views, textured views, the animation sheet) — to be added._

<!-- docs/images/raptor_clay.png, docs/images/raptor_tex.png, docs/images/dragon_anim_sheet.png -->

## Requirements

| What | Version / note | Used in |
|---|---|---|
| Windows 10/11 | the commands below are PowerShell | all |
| NVIDIA GPU, 8 GB VRAM | tested on an RTX 3070 (8 GB) | 1, 2, 4a |
| [Blender](https://www.blender.org/download/) | 5.3 (the portable zip is fine) | 3–5 |
| [ComfyUI portable for Windows](https://github.com/comfyanonymous/ComfyUI/releases) | with the [ComfyUI-GGUF](https://github.com/city96/ComfyUI-GGUF) custom node | 1, 4a, (1'), (2') |
| [TripoSG](https://github.com/VAST-AI-Research/TripoSG) | code + weights, run with ComfyUI's Python | 2 |
| Python 3.10+ with numpy and Pillow | any Python; for `img_sheet` / `skin_1_prep` | 1, 4a |

Rough times on an 8 GB GPU: a FLUX picture ~10 s, a TripoSG shape ~1 min (octree depth 9), baking a 2K
texture set a few minutes, the animations under a minute.

### Models to download (each from its official page, under its own license)

Put the FLUX files where ComfyUI looks for them:

| File | Folder under `ComfyUI/models/` | Source |
|---|---|---|
| `flux1-schnell-Q4_K_S.gguf` | `unet/` | a GGUF conversion of [FLUX.1 schnell](https://huggingface.co/black-forest-labs/FLUX.1-schnell) |
| `t5-v1_1-xxl-encoder-Q4_K_M.gguf`, `clip_l.safetensors` | `text_encoders/` (older ComfyUI: `clip/`) | GGUF T5 encoder and CLIP-L for FLUX |
| `ae.safetensors` | `vae/` | the FLUX.1 schnell repository |

TripoSG: clone the repository to `<triposg_dir>/code`, put the
[VAST-AI/TripoSG](https://huggingface.co/VAST-AI/TripoSG) weights in `<triposg_dir>/weights/TripoSG`, and
install the packages ComfyUI's Python lacks into `<triposg_dir>/site`:

```powershell
$CPY = "D:\tools\ComfyUI_windows_portable\python_embeded\python.exe"
& $CPY -m pip install --target D:\tools\TripoSG\site --no-deps diffusers accelerate peft omegaconf opencv-python trimesh scikit-image scipy jaxtyping typeguard wadler-lindig lazy-loader imageio tifffile pyyaml
```

These are TripoSG's `requirements.txt` minus what ComfyUI's Python already has (torch, transformers,
numpy …). `--no-deps` keeps pip from putting a second PyTorch there; if an import still fails, add that
package the same way. Do **not** install `diso` and do not download RMBG-1.4 — see
[THIRD_PARTY.md](THIRD_PARTY.md). `pymeshlab` is not needed.

Optional: Qwen-Image-Edit-2511 (fix part of a picture, step 1') and Hunyuan3D-2mv (shape from several views,
step 2'). File names are at the top of `scripts/qwen_edit.py` and `scripts/hunyuan_mv.py`.
**Hunyuan3D-2mv's license does not allow use in the EU, the UK or South Korea.**

## Setup

```powershell
git clone https://github.com/suedaayato-code/image-to-rigged-creature
cd image-to-rigged-creature
Copy-Item config.example.json config.json
notepad config.json      # set blender, comfyui_dir, comfyui_python, triposg_dir
```

`config.json` (git-ignored):

| Key | What |
|---|---|
| `blender` | `blender.exe` |
| `comfyui_dir` | the `ComfyUI_windows_portable` folder |
| `comfyui_python` | `ComfyUI_windows_portable\python_embeded\python.exe` (has CUDA PyTorch) |
| `comfyui_url` | where ComfyUI listens, default `http://127.0.0.1:8188` |
| `triposg_dir` | folder with `code/`, `weights/TripoSG/`, `site/` |
| `python` | Python for the light steps (`img_sheet`, `skin_1_prep`) |
| `work_dir` | where your creatures go (only used by you, in the commands below) |

Every step is started with `run.py`, which picks Blender, ComfyUI's Python or plain Python from `config.json`:

```powershell
python run.py <step> <arguments>          # run it
python run.py --dry-run <step> <arguments> # only print the full command
```

The commands below use these PowerShell variables:

```powershell
$W  = "D:\creatures\raptor"                 # one folder per creature (work_dir\<name>)
$FIT = "examples\raptor_fit.json"           # copy it next to your work and edit it for your creature
```

Each creature's folder ends up as `images\ mesh\ fit\ skin\ eye\ tex\ anim\`.

## The steps

| Step | Script | What it does | Writes |
|---|---|---|---|
| 1 | `flux_generate` → `img_sheet` | 8 grey clay-look candidates from one prompt, as a numbered sheet. **You pick one.** | `images\<name>_s1..8.png` |
| 1' | `flux_generate` (from a picture) | redraw the picked one (denoise 0.45), pick again | `images\<name>_redo_s*.png` |
| 1'' | `qwen_edit` (optional) | change one or two things in words ("Add two horns …") | `images\<name>_s*.png` |
| 2 | `triposg_run` | cut the plain background out, make the shape (no colour) | `mesh\<name>.glb` |
| 2' | `hunyuan_mv` (optional, license limits) | shape from front / side / back views | `mesh\<name>_mv.glb` |
| 3a | `fit_1_orient` | head to +X, feet on Z=0, 1.2 m tall; side and top pictures with a 5 cm grid to read joints from | `fit\<name>_fit1.*` |
| 3a' | `solid_fill` (only if hollow) | fill a hollow shape so automatic weights work | `fit\<name>_fit1s.blend` |
| 3b | `fit_2_rig` | one closed skin, bones from your joints, straight tail, leg ratios, new rest pose | `fit\<name>_fit2.*` |
| 3c | `fit_3_lod` | thin to a triangle budget, weights kept | `fit\<name>_fit3.blend` |
| 4a | `flux_generate` → `skin_1_prep` | photo-like skin patches made tileable and moved to your colours | `skin\T_*_Color/Height.png` |
| 4 | `tex_1_bake` | UV unwrap, scales / stripes / eyes / claws / teeth in a material, baked to textures | `tex\T_<Name>_*.png`, `fit\<name>_tex1.blend` |
| 4b | `fur_1_shells` (optional) | fur shells for furry animals | `fit\<name>_fur1.blend` |
| 5 | `anim_1_keys` (two legs) / `anim_2_quad` (four legs, wings) | foot IK, Walk / Run / Idle / Attack / Jump / Death from formulas, FBX | `anim\SK_<Name>.fbx`, `_sheet.png` |
| check | `render_views` | clay views of any mesh from four sides | |

### 1. The picture

Start ComfyUI first (it keeps running in its own window):

```powershell
$CFY = "D:\tools\ComfyUI_windows_portable"
& "$CFY\python_embeded\python.exe" -s "$CFY\ComfyUI\main.py" --windows-standalone-build --disable-auto-launch --listen 127.0.0.1 --port 8188
```

```powershell
$P = "grayscale clay render of a small feathered raptor dinosaur standing, long stiff tail, matte, no texture, plain background, three-quarter front view"
1..8 | ForEach-Object { python run.py flux_generate "$W\images" raptor $_ 1024 1024 $P }
python run.py img_sheet "$W\images\candidates.png" (Get-ChildItem "$W\images\raptor_s*.png" | Sort-Object Name).FullName
# you liked number 2: redraw it (width/height 0 = keep its size)
11..14 | ForEach-Object { python run.py flux_generate "$W\images" raptor_redo $_ 0 0 $P "$W\images\raptor_s2.png" 0.45 }
# optional: fix one thing
python run.py qwen_edit "$W\images" raptor_edit 1 "$W\images\raptor_redo_s12.png" "Make the tail longer. Keep everything else the same."
```

**Pick, then redraw.** The picture decides the whole shape; nothing later can fix a wrong picture. Draw grey
clay renders (no colour, pattern or strong light — the image-to-3D model misreads those), look at the sheet,
pick, redraw the pick at denoise 0.35–0.5 (keeps pose and shape) or 0.6–0.75 (keeps only the mood), pick again.
Write which one you picked in `_Source` in your fit JSON.

**Fix part of a picture.** FLUX schnell (Q4) is fast but drops detailed requests ("two horns up and two
down"). `qwen_edit` changes one or two things per call ("Add …", "Make … bigger"). Its model does not fit in
8 GB and spills into system memory; run nothing else heavy at the same time.

### 2. The shape

Stop ComfyUI first (TripoSG and ComfyUI fight over VRAM).

```powershell
python run.py triposg_run "$W\images\raptor_redo_s12.png" "$W\mesh\raptor.glb" 42 50 7.0 9
python run.py render_views "$W\mesh\raptor.glb" "$W\mesh\raptor_views.png"
```

Arguments: seed, steps, guidance, octree depth. Depth 9 takes about a minute; depth 10 took 15+ minutes on
8 GB for no visible gain after thinning. Try 2–4 seeds and compare the clay views.

Optional, several views (needs ComfyUI running, and see the license note): make front / left / back views of
the picked picture with `qwen_edit` ("Rotate the camera to show this dragon exactly from its left side …"),
mirror the left view for the right one, then

```powershell
python run.py hunyuan_mv "$W\mesh\dragon_mv.glb" front="$W\images\front.png" left="$W\images\left.png" back="$W\images\back.png" right="$W\images\right.png"
```

### 3. The bones

```powershell
python run.py fit_1_orient "$W\mesh\raptor.glb" "$W\fit\raptor_fit1.blend" 1.2 Raptor
```

Open `fit\raptor_fit1_side.png` and `_top.png`, read each joint (cm on the grid) and write them into
`Joints` of your fit JSON (left side only; the right is mirrored). The last argument (`Raptor`) must equal
`"Name"` in the JSON. If the head does not end up at +X, add a fifth argument: an extra turn in degrees.

```powershell
python run.py fit_2_rig "$W\fit\raptor_fit1.blend" "$W\fit\raptor_fit2.blend" $FIT
python run.py fit_3_lod "$W\fit\raptor_fit2.blend" "$W\fit\raptor_fit3.blend" 25000
```

Hollow shape (fit_2 reports `unweighted verts` close to all of them): fill it between fit_1 and fit_2.

```powershell
python run.py solid_fill export "$W\fit\raptor_fit1.blend" Raptor "$W\fit\solid_in.npz"
python run.py solid_fill fill "$W\fit\solid_in.npz" "$W\fit\solid_out.npz" 0.3 0.9 0.05 1.5
python run.py solid_fill import "$W\fit\raptor_fit1.blend" Raptor "$W\fit\solid_out.npz" "$W\fit\raptor_fit1s.blend"
# then fit_2 reads raptor_fit1s.blend; give raptor_fit1.blend as its 4th argument to bake detail from the original
```

The arguments of `fill` (pitch, close, min volume, hole size, a box where the generated triangles are kept,
…) are explained at the top of `scripts/solid_fill.py`.

### 4. The colour

Skin patches: draw them with FLUX at **2048×1024** and crop the left 1024 px (square skin pictures always got
a line down the middle), save them as the files named in `Skin.SkinPhotos`, then:

```powershell
python run.py flux_generate "$W\skin" back 3 2048 1024 "close-up of a small patch of rough reptile hide, irregular bumpy granular scales, the pattern continues evenly across the whole frame with no centre line and no edges, flat top-down view, even soft overcast light"
python run.py skin_1_prep $W $FIT
python run.py tex_1_bake "$W\fit\raptor_fit3.blend" "$W\fit\raptor_tex1.blend" $FIT "$W\tex"
```

The eye picture (`Skin.EyeImage`, e.g. `eye\eye_iris.png`) is a FLUX close-up of a reptile eye, cropped by
hand to a square around the iris. Paths in the JSON are relative to the creature's folder (`$W`).

Furry animals: add `Skin.Fur` (`Shells`, `LengthCm`, `Coverage`, `ClumpCm`, `LengthByBone` …, listed at the
top of `scripts/fur_1_shells.py`) and run after every `tex_1_bake`:

```powershell
python run.py fur_1_shells "$W\fit\wolf_tex1.blend" "$W\fit\wolf_fur1.blend" $FIT "$W\tex"
```

### 5. The motion

```powershell
python run.py anim_1_keys "$W\fit\raptor_tex1.blend" "$W\anim\SK_Raptor" $FIT                       # two legs
python run.py anim_2_quad "$W\fit\dragon_tex1.blend" "$W\anim\SK_Dragon" examples\dragon_fit.json    # four legs, wings
```

Writes `SK_<Name>.fbx` (deform bones only, every action), `.blend` and a sheet of frames. The loops run in
place; `Anim.Walk.SpeedMps` / `Anim.Run.SpeedMps` is the ground speed at which the feet do not slide — use it
as your game's movement speed.

## Rules and pitfalls

Learned while building a raptor, a T-rex, three dragons and a long floating dragon.

**Before you start**
- Creatures with thin or complex parts (mane, open mouth, whiskers, wings): do not decide on a single-picture
  shape alone. Single-image 3D turns thin parts into open sheets (random facing, holes from behind) and can
  break the jaw. Also try several views (2') and pick the one closer to the picture.
- Compare the shape with the picture **before colouring**: side, front and 3/4 clay views next to the
  picture; match head, mouth, jaw, eye position. Fixing the shape later means redoing bones, weights and bakes.
- Looks first: do not cut triangles too hard. Lower the budget only when the game gets slow; give the head,
  face and hands more. If shapes or thin sheets break, raise the count first.
- Check pictures like the game draws them: one-sided materials (drawing back faces hides holes), from many
  sides, the head up close. After a change, shoot the same views again.
- When something looks wrong, find the cause before turning numbers: read the faces' attributes, weights and
  facing (e.g. vertex colours of an attribute in a render) rather than guessing.

**Picture and shape**
- Grey clay pictures: no colour, pattern or lighting for the 3D model to misread.
- A pure side view gives a flat body (width 12 % of length); a 3/4 front view gave 43 %. Exception: a coiled
  body seen 3/4 came out as a flat plate; there the side view was thicker.
- Even clay pictures sometimes have three legs. Count the legs in fit_1's top view before going on.
- Fangs barely come out of TripoSG: add them with `Skin.Teeth` (curved cones along the lip line).
- Fine hair (mane, tail tuft) comes out as jagged lumps; whiskers are lost in the cut-out. Add them later.
- Do not run TripoSG or Cycles baking while ComfyUI is running (VRAM).

**Bones**
- Joint positions are read by eye from fit_1's grid pictures. Remake the shape → read them again.
- Run fit_1 at 1.2 m even for big animals, so the grid numbers are readable; `Fit.HeightM` sets the final size.
- A shape made from a 3/4 view can have its head turned (9 cm at the snout). `Fit.CenterLine: true` slides
  slices to Y=0 first; then `Fit.Symmetrize: "+Y"` copies the cleaner left side over the right. Without the
  centre line, symmetrizing gave two snouts.
- Wide parts (wings) make the centre line measure at the wing tip: limit it with `Fit.CenterLineHalfWidthCm`.
  A neck or tail that drifts sideways: `Fit.CenterLineTrack`. Left and right really different: set
  `Symmetrize` to null and write the `_R` chains too.
- A hollow shape (inner wall inside the outer one) makes Blender's automatic weights fail on every vertex.
  Fill it with `solid_fill` (see step 3). Filling also closes gaps between mane locks and an open mouth: use
  its `keep` box to keep the generated triangles there.
- Thin kept sheets (`solid_fill`'s `keep`): turn them to face out of the closed body (fit_2 does), make them
  two-sided after thinning (`Skin.KeepTwoSided`), drop floating bits (`Fit.Reshape.DropKeep`), and leave them
  out of the thin-part colour (`Tips`).
- Paper leg ratios (`Paper`: femur, tibia, metatarsus) are optional; without them the legs keep the shape's
  own lengths. Only the ratios are used.

**Colour**
- Blender 5.3: changing the selected node before a bake gives a black texture (`tex_1_bake` only changes the
  active node).
- The normal map is OpenGL (+Y). In Unreal, flip the green channel.
- Skin pictures: describe "the pattern continues evenly across the whole frame with no centre line and no
  edges, flat top-down view, even soft overcast light", or a spine line appears in the middle.
- Fine detail (neck folds, nostrils, muscles) is baked to the normal map from the untouched TripoSG shape
  that fit_2 keeps as `<Name>High`; strength `Skin.DetailStrength`.
- `fur_1_shells` writes the BaseColor alpha: run it again after every `tex_1_bake`.

**Motion**
- `anim_1_keys` is for two legs; four legs and wings use `anim_2_quad` with bone names in `Anim.Quad` and leg
  order in `Anim.Walk/Run.Phase`.
- `Anim.SizeScale` multiplies the small fixed distances in the scripts (set for a 1.2 m animal).

## Repository layout

```
run.py                 start any step with the right program
config.example.json    copy to config.json
scripts/               the pipeline (Blender scripts take all paths as arguments)
examples/              raptor_fit.json (two legs), dragon_fit.json (four legs + wings)
optional/unreal/       how to bring the FBX and textures into Unreal Engine
docs/images/           example result pictures (to be added)
```

## License

MIT — see [LICENSE](LICENSE). The tools and models this pipeline calls have their own licenses; see
[THIRD_PARTY.md](THIRD_PARTY.md). Nothing from them is included in this repository.
