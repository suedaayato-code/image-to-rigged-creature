# Changelog

All notable changes are written here. Versions follow [Semantic Versioning](https://semver.org/).

## [0.1.0] - 2026-12-14

First public version.

### Added
- Pipeline scripts: picture (`flux_generate`, `qwen_edit`, `img_sheet`), shape (`triposg_run`,
  optional `hunyuan_mv`), bones (`fit_1_orient`, `solid_fill`, `fit_2_rig`, `fit_3_lod`), colour
  (`skin_1_prep`, `tex_1_bake`, `fur_1_shells`), motion (`anim_1_keys` for two legs, `anim_2_quad` for four
  legs and wings), checks (`render_views`, `dm_views`).
- `run.py` and `config.example.json`: one place for the paths of Blender, ComfyUI and TripoSG.
- Examples: `examples/raptor_fit.json` (two legs), `examples/dragon_fit.json` (four legs + wings).
- README in English and Japanese, THIRD_PARTY.md, notes on importing into Unreal Engine.
