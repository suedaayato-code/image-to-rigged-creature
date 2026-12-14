"""Shared settings for the scripts that run outside Blender (ComfyUI clients, TripoSG, solid_fill's fill step).

Reads config.json from the repository root, or the file named by the environment variable ITRC_CONFIG.
Start from config.example.json. Blender scripts take everything as arguments and do not read this file.
"""
import json
import os

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
_cache = None


def load():
    global _cache
    if _cache is None:
        path = os.environ.get("ITRC_CONFIG") or os.path.join(ROOT, "config.json")
        if not os.path.isfile(path):
            raise SystemExit("config not found: %s\nCopy config.example.json to config.json and edit the paths "
                             "(or set ITRC_CONFIG to another file)." % path)
        with open(path, encoding="utf-8") as f:
            _cache = json.load(f)
    return _cache


def get(key, default=None):
    v = load().get(key, default)
    if v is None:
        raise SystemExit("config.json has no '%s'" % key)
    return v


def comfyui_dir():
    """ComfyUI_windows_portable folder (the one with ComfyUI/ and python_embeded/ in it)"""
    return os.path.normpath(get("comfyui_dir"))


def comfyui_url():
    return get("comfyui_url", "http://127.0.0.1:8188").rstrip("/")


def triposg_dir():
    """folder with code/ (git clone of TripoSG), weights/TripoSG/ and site/ (extra packages)"""
    return os.path.normpath(get("triposg_dir"))
