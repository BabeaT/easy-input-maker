"""FLOW 笔法: how text is rewritten after recognition.

RAW stays on this computer. Every other flow is sent to the user's own
OpenAI-compatible endpoint (DeepSeek by default) and streamed back. Only the
caller decides when a network request happens; nothing here logs user text.
"""
import json
import re
import time
import urllib.request
from urllib.parse import urlsplit

DEFAULT_URL = "https://api.deepseek.com/chat/completions"
DEFAULT_MODEL = "deepseek-flash"
RETIRED = ("deepseek-chat", "deepseek-reasoner")  # switched off by DeepSeek in July 2026; settings may still name them
STALL_S = 8          # no text for this long: give up and use the original words
MAX_TOKENS = 8192
SPLIT_CHARS = 3000   # longer dictations are rewritten in parts
LOCAL_FLOW = "clean"  # the only flow whose short results are fine without AI

FLOWS = {
    "raw": dict(tag="RAW", name="原话", desc="只划掉口头禅，全在本地，不上网", prompt=None),
    "clean": dict(tag="CLEAN", name="润色", desc="改错字、补标点，意思一个字不动；短句留在本机直接上屏",
                  prompt="修正下面口述里的错字、标点和口头禅。保留原意、语气和专有名词，"
                         "不要增删观点。只返回修改后的正文。\n{{voice}}"),
    "bars": dict(tag="BARS", name="口播稿", desc="按停顿分行，留住口语感",
                 prompt="把下面的口述整理成口播稿：\n"
                        "- 去掉口头禅和重复，保留我的语气和口语感\n"
                        "- 按说话的停顿分行，每行不超过 20 个字\n"
                        "- 不添加我没说过的观点、数据或承诺\n"
                        "只返回稿子正文，不要标题和解释。\n{{voice}}"),
    "remix": dict(tag="REMIX", name="翻译", desc="说中文，出英文",
                  prompt="Translate the following into natural, concise English. "
                         "Keep product names. Return only the translation.\n{{voice}}"),
    "dm": dict(tag="DM", name="微信回复", desc="短、自然、不乱许诺",
               prompt="把下面的话整理成一条自然、简短的微信回复，保持原意，不添加承诺。"
                      "只返回回复内容。\n{{voice}}"),
}
EDIT_PROMPT = ("按照我的口头指令修改下面这段文字。只返回修改后的完整文字，不要解释。\n"
               "指令：{{voice}}\n文字：\n{{selection}}")

_INTERJECTION = r"(?:嗯+|呃+|额+|唔+|啊(?=[，,。！？\s]))"
_LEAD = r"(?:那个|就是|然后呢|然后)"
_FILLER_RE = re.compile(
    rf"(?:(?<=^)|(?<=[，,。！？、\s]))(?:{_INTERJECTION}[，,、\s]*|{_LEAD}[，,、]\s*)+")
_MARK_RE = re.compile(rf"{_INTERJECTION}[，,、]?|(?:(?<=^)|(?<=[，,。！？、\s])){_LEAD}[，,、]")


def strip_fillers(text):
    """Conservative local cleanup: drop interjections and leading tics such as
    「嗯，」「那个，」 at clause starts. Words in the middle of a sentence
    (「那个人」「就是他」) are kept."""
    out = _FILLER_RE.sub("", text)
    out = re.sub(r"([，,])\s*([，,。！？])", r"\2", out)
    out = re.sub(r"^[，,、\s]+", "", out)
    return out.strip()


def mark_fillers(text):
    """Split text into (segment, is_filler) runs for the capsule preview."""
    runs, pos = [], 0
    for m in _MARK_RE.finditer(text):
        if m.start() > pos:
            runs.append((text[pos:m.start()], False))
        runs.append((m.group(), True))
        pos = m.end()
    if pos < len(text):
        runs.append((text[pos:], False))
    return runs


def split_text(text, limit=SPLIT_CHARS):
    """Split at sentence ends so each part fits one AI answer."""
    parts, rest = [], text.strip()
    while len(rest) > limit:
        window = rest[:limit]
        at = max(window.rfind(c) for c in "。！？!?\n")
        if at < limit // 3:
            at = max(at, max(window.rfind(c) for c in "，,；; "))
        if at < limit // 3:
            at = limit - 1
        parts.append(rest[:at + 1].strip())
        rest = rest[at + 1:].strip()
    return parts + [rest] if rest else parts


def render_prompt(flow, voice, overrides=None, selection=None):
    if flow == "edit":
        template = (overrides or {}).get("edit") or EDIT_PROMPT
        return template.replace("{{voice}}", voice).replace("{{selection}}", selection or "")
    template = (overrides or {}).get(flow) or FLOWS[flow]["prompt"]
    if not template or "{{voice}}" not in template:
        raise ValueError("提示词必须包含 {{voice}}")
    return template.replace("{{voice}}", voice)


class Truncated(ValueError):
    """The provider stopped at its length limit; the text is incomplete."""


def parse_sse(lines, tick=None):
    """Yield content deltas from OpenAI-style server-sent event lines.
    ``tick`` runs for every line, including keep-alive comments."""
    for raw in lines:
        if tick:
            tick()
        line = raw.decode("utf-8", "replace") if isinstance(raw, bytes) else raw
        line = line.strip()
        if not line.startswith("data:"):
            continue
        data = line[5:].strip()
        if data == "[DONE]":
            return
        try:
            choice = json.loads(data)["choices"][0]
        except (ValueError, KeyError, IndexError, TypeError):
            continue
        delta = (choice.get("delta") or {}).get("content")
        if isinstance(delta, str) and delta:
            yield delta
        if choice.get("finish_reason") == "length":
            raise Truncated("AI 输出超过长度上限")


class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        return None


def deepseek(url):
    return urlsplit(url).hostname == "api.deepseek.com"


def current_model(url, model):
    return DEFAULT_MODEL if not model or (deepseek(url) and model in RETIRED) else model


def stream_chat(url, key, model, prompt, on_delta=None, stall=STALL_S, opener=None, clock=time.monotonic):
    """Stream one chat completion.

    There is no limit on total time: a long script may take a minute to write.
    TimeoutError is raised only when no text arrives for ``stall`` seconds.
    Keep-alive lines do not count as text.
    """
    ask = dict(model=model, stream=True, temperature=0.3, max_tokens=MAX_TOKENS,
               messages=[dict(role="user", content=prompt)])
    if deepseek(url):  # it thinks first unless told not to, and sends no text meanwhile
        ask["thinking"] = dict(type="disabled")
    body = json.dumps(ask).encode()
    req = urllib.request.Request(url, data=body, headers={
        "Authorization": "Bearer " + key, "Content-Type": "application/json",
        "Accept": "text/event-stream"})
    opener = opener or urllib.request.build_opener(NoRedirect())
    parts = []
    last = clock()

    def tick():
        if clock() - last > stall:
            raise TimeoutError("AI 响应超时")
    # The socket timeout covers a silent connection; tick() covers a provider
    # that only sends keep-alives.
    with opener.open(req, timeout=stall) as res:
        for delta in parse_sse(iter(res.readline, b""), tick):
            parts.append(delta)
            last = clock()
            if on_delta:
                on_delta("".join(parts))
    text = "".join(parts).strip()
    if not text:
        raise ValueError("AI 没有返回内容")
    return text


def credential_target(url):
    from voice_core import endpoint
    return endpoint(url)


def read_key(url):
    import win32cred
    try:
        blob = win32cred.CredRead(credential_target(url), win32cred.CRED_TYPE_GENERIC)["CredentialBlob"]
    except Exception:
        return None
    if isinstance(blob,str):
        return blob or None
    return blob.decode("utf-16-le") or None


def write_key(url, secret):
    import pywintypes
    import win32cred
    try:
        win32cred.CredWrite(dict(Type=1, TargetName=credential_target(url), UserName="BabeaVoice",
                                 CredentialBlob=secret, Persist=2), 0)
    except pywintypes.error as exc:
        raise ValueError(f"Windows 凭据管理器无法保存 Key（错误 {exc.winerror}）") from None
