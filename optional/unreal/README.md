# Importing into Unreal Engine (optional)

The pipeline ends with files any engine can read: `anim\SK_<Name>.fbx` (skeletal mesh, skeleton and every
action) and `tex\T_<Name>_*.png`. This folder only **describes** the Unreal Engine import; it ships no script.
The import script the creatures were first built with was tied to one game's materials and folders, so it was
left out rather than half-generalized. A generic import script is welcome as a contribution.

Tested with Unreal Engine 5.x and its Python editor scripting (PythonScriptPlugin, EditorScriptingUtilities).

## By hand

1. **FBX**: drag `SK_<Name>.fbx` into the Content Browser. Import as Skeletal Mesh, with Animations on,
   Import Materials and Import Textures off. Every action becomes an Animation Sequence on the new Skeleton.
   In Blender the creature faces +X; check the facing after import and turn the mesh if needed.
2. **Textures**: import `T_<Name>_BaseColor.png` (sRGB), `T_<Name>_Roughness.png` (sRGB off,
   compression Masks) and `T_<Name>_Normal.png` (compression Normal map, sRGB off and **Flip Green Channel
   on** — Blender bakes OpenGL normals, Unreal expects DirectX). `T_<Name>_Emissive.png` exists only for a
   creature with `Skin.Glow`.
3. **Material**: a Surface material with BaseColor, Normal and Roughness texture parameters (and Emissive x
   a scalar if you use Glow). Tick *Used with Skeletal Mesh*. Make an instance per creature and assign it to
   the body slot `M_<Name>`.
4. **Other slots** made by `tex_1_bake.py`: `M_<Name>Eye` (the eyeball: a glossy material with
   `eye\eye_iris.png`, roughness about 0.06) and, if `Skin.Teeth` is set, `M_<Name>Tooth` (a plain colour,
   `Skin.Teeth.Color`, roughness `Skin.Teeth.Roughness`). `fur_1_shells.py` adds `M_<Name>Fur` (Masked,
   BaseColor alpha as the opacity mask, two-sided).
5. **Speed**: the walk and run loops are in place. Set your character's walk / run speed to
   `Anim.Walk.SpeedMps` / `Anim.Run.SpeedMps` x 100 (cm/s) so the feet do not slide.

## Scripted (outline)

The same steps in an editor Python script run headless:

```
UnrealEditor-Cmd.exe <project>.uproject -run=pythonscript -script=<your script> -EnablePlugins=PythonScriptPlugin,EditorScriptingUtilities -unattended -nullrhi
```

- `unreal.AssetImportTask` with `automated=True`, `replace_existing=True`, `save=True` for the FBX and each PNG.
- For the FBX use the Interchange skeletal pipeline with `import_materials=False`, textures off,
  `force_all_mesh_as_type=IFMT_SKELETAL_MESH`, `import_animations=True`.
- For the normal map set `compression_settings=TC_NORMALMAP`, `srgb=False`, `flip_green_channel=True`.
- Build the material with `unreal.MaterialEditingLibrary` and set `used_with_skeletal_mesh=True` (and
  `used_with_nanite=True` if you turn Nanite on, or the mesh draws grey).
- LODs: Unreal's skeletal mesh reduction works well for these meshes. Measured on 7 dragons, three LODs cost
  less than Nanite on a skinned mesh, so LODs are the better default for moving creatures. Enabling
  `EditorScriptingUtilities` is needed for scripted LODs.
