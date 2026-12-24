"""Glossary: names the user wants spelled one way. Runs locally.

- Latin terms match regardless of case, spaces, dots and hyphens
  ("deep seek", "Deep-Seek" -> "DeepSeek").
- Chinese terms match any run of characters with the same toneless
  pronunciation ("张珊" -> "张姗"). Needs pypinyin; without it only the Latin
  rule applies.
"""
import re
from functools import lru_cache

try:
    from pypinyin import lazy_pinyin
except ImportError:
    lazy_pinyin = None

_HAN = re.compile(r"[\u4e00-\u9fff]")
_HAN_RUN = re.compile(r"[\u4e00-\u9fff]+")


def parse(text):
    """One term per line; blank lines and duplicates are ignored."""
    seen = {}
    for line in (text or "").splitlines():
        term = line.strip()
        if term:
            seen.setdefault(term, None)
    return list(seen)


@lru_cache(maxsize=4096)
def _sound(text):
    # Common mix-ups in Mandarin speech recognition are folded together.
    out = []
    for s in lazy_pinyin(text):
        s = re.sub(r"^(z|c|s)h", r"\1", s)
        out.append(re.sub(r"(an|en|in)g$", r"\1", s))
    return tuple(out)


def _latin_pattern(term):
    units = re.findall(r"[A-Za-z]+|\d+|[^\sA-Za-z\d._-]", term)
    letters = [ch for unit in units for ch in unit]
    if len(letters) < 2:
        return None
    body = r"[\s._-]?".join(re.escape(ch) for ch in letters)
    return re.compile(rf"(?<![A-Za-z0-9]){body}(?![A-Za-z0-9])", re.IGNORECASE)


def apply(text, terms):
    """Return text with near-matches of each term replaced by the term."""
    chinese = []
    for term in sorted(terms, key=len, reverse=True):
        if _HAN_RUN.fullmatch(term):
            if len(term) >= 2:
                chinese.append(term)
        elif not _HAN.search(term):
            pattern = _latin_pattern(term)
            if pattern:
                text = pattern.sub(lambda _m, t=term: t, text)
    if not chinese or lazy_pinyin is None:
        return text
    exact = set(chinese)

    def fix(match):
        run, out, i = match.group(), [], 0
        while i < len(run):
            for term in chinese:
                part = run[i:i + len(term)]
                if len(part) == len(term) and (part in exact or _sound(part) == _sound(term)):
                    out.append(part if part in exact else term)
                    i += len(term)
                    break
            else:
                out.append(run[i])
                i += 1
        return "".join(out)
    return _HAN_RUN.sub(fix, text)


def prompt_note(terms, limit=80):
    if not terms:
        return ""
    return "\n\n以下专有名词必须按这里的写法，听错的同音词也改成它：" + "、".join(terms[:limit])
