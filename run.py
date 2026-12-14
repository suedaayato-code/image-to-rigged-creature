"""Run one step of the pipeline with the right program (Blender, ComfyUI's Python or plain Python).

usage: python run.py [--dry-run] <step> [arguments of that step ...]

<step> is a script name in scripts/ without ".py" (fit_1_orient, triposg_run, ...). The programs come from
config.json (copy config.example.json), or the file named by ITRC_CONFIG. --dry-run prints the command only.

  Blender steps   -> <blender> -b --factory-startup -P scripts/<step>.py -- <arguments>
  GPU steps       -> <comfyui_python> -s scripts/<step>.py <arguments>   (ComfyUI's Python has CUDA PyTorch)
  plain steps     -> <python> scripts/<step>.py <arguments>
solid_fill runs in Blender for "export" / "import" and in ComfyUI's Python for "fill".
"""
import os
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
SCRIPTS = os.path.join(HERE, "scripts")
sys.path.insert(0, SCRIPTS)
import itrc_config  # noqa: E402

BLENDER = {"fit_1_orient", "fit_2_rig", "fit_3_lod", "tex_1_bake", "anim_1_keys", "anim_2_quad",
           "fur_1_shells", "render_views"}
GPU = {"flux_generate", "qwen_edit", "triposg_run", "hunyuan_mv"}
PLAIN = {"img_sheet", "skin_1_prep"}
STEPS = BLENDER | GPU | PLAIN | {"solid_fill"}


def command(step, args):
    script = os.path.join(SCRIPTS, step + ".py")
    if step in BLENDER or (step == "solid_fill" and args[:1] != ["fill"]):
        return [itrc_config.get("blender"), "-b", "--factory-startup", "-P", script, "--"] + args
    if step in GPU or step == "solid_fill":
        return [itrc_config.get("comfyui_python"), "-s", script] + args
    return [itrc_config.get("python", sys.executable), script] + args


def main():
    argv = sys.argv[1:]
    dry = "--dry-run" in argv[:1]
    if dry:
        argv = argv[1:]
    if not argv or argv[0] not in STEPS:
        print(__doc__)
        print("steps:", ", ".join(sorted(STEPS)))
        sys.exit(2)
    cmd = command(argv[0], argv[1:])
    print(subprocess.list2cmdline(cmd))
    if dry:
        return
    env = dict(os.environ)
    env.setdefault("ITRC_CONFIG", os.environ.get("ITRC_CONFIG") or os.path.join(HERE, "config.json"))
    sys.exit(subprocess.call(cmd, env=env))


if __name__ == "__main__":
    main()
