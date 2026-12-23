"""Local-only recognition and user-initiated text processing."""
import json
import os
import re
import urllib.request
from pathlib import Path
from urllib.parse import urlsplit
import numpy as np
RATE = 16000  # same as recognizer.RATE; kept local so this module needs no ASR runtime

DATA = (Path(os.environ["BABEAT_DATA_DIR"]) if os.environ.get("BABEAT_DATA_DIR")
        else Path(os.environ.get("LOCALAPPDATA") or Path.home() / ".local" / "share") / "BabeaVoice")
DEFAULTS = dict(keys=["听写", "润色", "翻译", "自定义", "未绑定", "未绑定", "未绑定", "结束"],
                rules="", prompt="整理以下口述，保留原意，只返回正文。\n{{voice}}",
                url="", model="", device="", ids=[], ns=2, agc=True, echo=False,
                delay=100, cable="", workflow="词库纠错\n去首尾空白\n复制",
                # BabeaT Studio 2 (studio_app.py)
                trigger_mode="smart", default_flow="clean", triggers={}, prompts={},
                paste_mode="paste", auto_enter=False, sounds=True, autostart=False,
                max_minutes=30, meeting_mute_on_dictation=True, ai_url="", ai_model="",
                onboarded=False)
PRESETS = {"润色": "修正错字、标点和口头禅。保留原意及技术名词，只返回正文。\n{{voice}}",
           "翻译": "将以下内容翻译成英文，仅返回译文。\n{{voice}}"}
PRESETS.update({name: instruction + "\n{{voice}}" for name,instruction in [
    ("口述转开发任务","将口述需求整理为开发任务，列出目标、边界、验收条件和待确认问题。不要补造需求。"),
    ("会议纪要","按讨论主题、决定、待办和未决事项整理，负责人和日期仅使用原文已有信息。"),
    ("微信回复","将下文整理为自然简短的微信回复，保持原意，不添加承诺。"),
    ("文章摘要","概括下文最重要的事实和结论，保留数字与限定条件。"),
    ("小红书标题","给出五个具体且真实的标题，不编造数据或经历。"),
    ("口播稿","保留说话者的语气，去除重复和口头禅，按停顿分行。"),
    ("产品需求","整理为用户场景、功能、限制和可验证的验收条件。"),
    ("中译文","翻译成简体中文，保留品牌和技术名词。"),
    ("列出行动项","只列出原文明确提出的行动项，缺失的信息标为待确认。"),
    ("标点纠错","只修改明显错别字和标点，保留原文措辞。")
]})


def settings():
    path = DATA / "settings.json"
    try:
        saved = json.loads(path.read_text(encoding="utf-8")) if path.exists() else {}
    except (OSError, ValueError):
        saved = {}
    return DEFAULTS | (saved if isinstance(saved, dict) else {})


def save(config):
    DATA.mkdir(parents=True, exist_ok=True)
    tmp = DATA / "settings.tmp"
    tmp.write_text(json.dumps({k: config.get(k, DEFAULTS[k]) for k in DEFAULTS}, ensure_ascii=False),
                   encoding="utf-8")
    tmp.replace(DATA / "settings.json")


def correct(text, rules):
    mapping = {}
    for line in rules.splitlines():
        if not line.strip():
            continue
        src, sep, dst = line.partition("=>")
        if not sep or not src.strip():
            raise ValueError("词库格式应为 原词 => 新词")
        mapping[src.strip()] = dst.strip()
    if not mapping:
        return text
    return re.sub("|".join(map(re.escape, sorted(mapping, key=len, reverse=True))),
                  lambda match: mapping[match.group()], text)


def endpoint(url):
    parts = urlsplit(url)
    if (parts.scheme != "https" or not parts.hostname or parts.username is not None
            or parts.query or parts.fragment or not parts.path.endswith("/chat/completions")):
        raise ValueError("请输入完整 HTTPS Chat Completions 地址")
    return "BabeaVoice/" + parts.netloc.lower()


class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        return None


def polish(text, config, action):
    import win32cred
    target = endpoint(config["url"])
    template = PRESETS.get(action, config["prompt"])
    if not text.strip() or "{{voice}}" not in template or not config["model"].strip():
        raise ValueError("请检查原文、模型和提示词")
    key = win32cred.CredRead(target, win32cred.CRED_TYPE_GENERIC)["CredentialBlob"].decode("utf-16-le")
    body = json.dumps(dict(model=config["model"], messages=[
        dict(role="user", content=template.replace("{{voice}}", text))])).encode()
    req = urllib.request.Request(config["url"], data=body, headers={
        "Authorization": "Bearer " + key, "Content-Type": "application/json"})
    with urllib.request.build_opener(NoRedirect()).open(req, timeout=25) as res:
        output = json.loads(res.read(1048576))["choices"][0]["message"]["content"]
    if not isinstance(output, str) or not output.strip():
        raise ValueError("Empty response")
    return output.strip()


def transcribe(engine, chunks, update):
    # Bound each recognition window and keep the original audio in RAM only.
    results, frames, n = [], [], 0
    stream = engine.live.create_stream() if engine.live is not None else None
    partial = ""
    for chunk in chunks:
        frames.append(chunk)
        n += len(chunk)
        if stream is not None:
            partial = engine.preview(stream, chunk)
            update("".join(results) + partial)
        if n >= 24 * RATE or (n >= 13 * RATE and np.max(np.abs(chunk)) < 0.008):
            results.append(engine.sentence(np.concatenate(frames)) or partial)
            update("".join(results))
            stream = engine.live.create_stream() if engine.live is not None else None
            frames, n = [], 0
    if frames:
        results.append(engine.sentence(np.concatenate(frames)) or partial)
    return "".join(results).strip()
