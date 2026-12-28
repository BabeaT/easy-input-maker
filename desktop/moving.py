"""Take Studio to another computer in one file: settings, words, prompt
workflows, play mode and the sounds chosen for the keyboard. Not in it: API
keys, recordings, dictated text, and what belongs to one computer only."""
import json
import os
import re
import time
import zipfile
from pathlib import Path

import voice_core as core

FORMAT = 1
# Everything Studio itself uses except devices, autostart and what it has seen.
SETTINGS = ("trigger_mode", "default_flow", "triggers", "prompts", "knob_enter", "paste_mode", "auto_enter",
            "sounds", "max_minutes", "meeting_mute_on_dictation", "ai_url", "ai_model", "terms", "rules",
            "local_max_chars", "asr_language", "apps", "lights", "ble_keepalive", "meeting_ns", "meeting_agc",
            "auto_mic", "ns", "agc", "echo", "delay")
# Only these may be in the file, and nothing else is written on import.
FILES = re.compile(r"Beats/(?:setup\.json|samples\.json|[0-9a-z]{1,40}\.pcm|Sessions/[0-9A-Za-z_-]{1,60}/[0-9a-z]{1,20}\.(?:json|pcm))"
                   r"|Sounds/Keyboard/(?:kit\.json|[0-9a-z_]{1,20}\.eiad)")
WORKFLOW = re.compile(r"Workflows/([^/\\:*?\"<>|\x00-\x1f]{1,80})\.md")
MAX_BYTES, MAX_FILES = 800_000_000, 5000


class MoveError(ValueError):
    """The text is shown to the user."""


def export(path, root, cfg, steps, version):
    """``steps``: the workflow store. Returns what went in, for the user."""
    root, path = Path(root), Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    temp = path.with_name(path.name + ".tmp")
    view = steps.view()
    try:
        with zipfile.ZipFile(temp, "w", zipfile.ZIP_DEFLATED) as z:
            z.writestr("babeat.json", json.dumps(dict(format=FORMAT, version=version, made=time.strftime("%Y-%m-%d %H:%M")), ensure_ascii=False))
            z.writestr("settings.json", json.dumps({k: cfg[k] for k in SETTINGS if k in cfg}, ensure_ascii=False, indent=1))
            z.writestr("workflows.json", json.dumps(steps.places(), ensure_ascii=False, indent=1))
            for flow in view["flows"]:
                z.write(steps.path(flow["id"]), f"Workflows/{flow['id']}.md")
            for part in ("Beats", "Sounds/Keyboard"):
                for file in sorted((root / part).rglob("*")):
                    name = file.relative_to(root).as_posix()
                    if file.is_file() and FILES.fullmatch(name):
                        z.write(file, name)
        os.replace(temp, path)
    finally:
        temp.unlink(missing_ok=True)
    return dict(name=path.name, flows=len(view["flows"]))


def read(path):
    """Check the whole file before anything is changed."""
    try:
        z = zipfile.ZipFile(path)
    except (OSError, zipfile.BadZipFile):
        raise MoveError("这不是 Studio 导出的文件") from None
    try:
        with z:
            infos = [i for i in z.infolist() if not i.is_dir()]
            if len(infos) > MAX_FILES or sum(i.file_size for i in infos) > MAX_BYTES:
                raise MoveError("文件太大，不像是 Studio 导出的")
            names = {i.filename for i in infos}
            if "babeat.json" not in names or "settings.json" not in names:
                raise MoveError("这不是 Studio 导出的文件")

            def table(name):
                value = json.loads(z.read(name).decode("utf-8")) if name in names else {}
                if not isinstance(value, dict):
                    raise ValueError(name)
                return value
            head = table("babeat.json")
            if head.get("format") != FORMAT:
                raise MoveError("这个文件来自更新的 Studio，先更新这台电脑上的 Studio")
            out = dict(settings=table("settings.json"), places=table("workflows.json"), flows={}, files={})
            for name in sorted(names - {"babeat.json", "settings.json", "workflows.json"}):
                flow = WORKFLOW.fullmatch(name)
                if flow:
                    out["flows"][flow.group(1)] = z.read(name).decode("utf-8-sig")
                elif FILES.fullmatch(name):
                    out["files"][name] = z.read(name)
                    if name.endswith(".json"):
                        json.loads(out["files"][name].decode("utf-8"))
                else:
                    raise MoveError("文件里有不认识的内容，没有导入")
            return out
    except MoveError:
        raise
    except Exception:  # damaged archive, wrong encoding, broken JSON
        raise MoveError("文件损坏了，没有导入") from None


def good_settings(settings):
    """-> (usable ones, how many were left out)"""
    good = {k: v for k, v in settings.items() if k in SETTINGS and type(v) is type(core.DEFAULTS[k])}
    return good, len(settings) - len(good)


def write_files(root, files):
    """Own samples of this computer stay; everything else is replaced."""
    root = Path(root)
    files = dict(files)
    index = "Beats/samples.json"
    if index in files:
        try:
            here = json.loads((root / index).read_text("utf-8"))
        except (OSError, ValueError):
            here = {}
        files[index] = json.dumps((here if isinstance(here, dict) else {}) | json.loads(files[index]), ensure_ascii=False).encode("utf-8")
    for name, data in files.items():
        path = root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        temp = path.with_name(path.name + ".tmp")
        temp.write_bytes(data)
        os.replace(temp, path)
