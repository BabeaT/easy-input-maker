"""Punctuation and letter case for the sentence model.

The sentence model hears words better but writes no punctuation and all
English in capitals. The live preview model writes both. This keeps the words
of the first and borrows the marks of the second. Pure text, runs locally.
"""
import re
from difflib import SequenceMatcher

_TOKEN = re.compile(r"[A-Za-z0-9]+(?:['’.-][A-Za-z0-9]+)*|[^\W_]", re.UNICODE)
_MARK = re.compile(r"[，。！？、；：,.!?;:]")
_FULL = {",": "，", ".": "。", "!": "！", "?": "？", ";": "；", ":": "："}
_HALF = {v: k for k, v in _FULL.items()} | {"、": ","}
MIN_MATCH = 0.4  # below this the two models heard different things


def _split(text):
    """[(word, text up to the next word)]"""
    found = list(_TOKEN.finditer(text))
    return [(m.group(), text[m.end():found[i + 1].start() if i + 1 < len(found) else len(text)])
            for i, m in enumerate(found)]


def _latin(word):
    return word[0].isascii()


def _case(word):
    # Short capitals are usually abbreviations (AI, USB); longer ones are words.
    return word.lower() if len(word) > 3 and word.isupper() and word.isalpha() else word


def tidy(text, preview=""):
    """Words of ``text`` with punctuation and case taken from ``preview``."""
    words = _split(text)
    if not words or _MARK.search(text):
        return text  # this model already punctuates
    other = _split(preview)
    a, b = [w.lower() for w, _ in words], [w.lower() for w, _ in other]
    match = SequenceMatcher(None, a, b, autojunk=False)
    marks, cased = {}, {}
    if other and match.ratio() >= MIN_MATCH:
        for kind, i1, i2, j1, j2 in match.get_opcodes():
            for j in range(j1, j2):
                if kind == "equal" or i2 - i1 == j2 - j1:
                    i = i1 + j - j1
                elif j == j2 - 1:
                    i = i2 - 1  # the end of a differing stretch
                else:
                    continue
                if kind == "equal":
                    cased[i] = other[j][0]
                mark = _MARK.search(other[j][1])
                if mark and i >= 0:
                    marks.setdefault(i, mark.group())
    out = []
    for i, (word, gap) in enumerate(words):
        word = cased.get(i) or _case(word)
        space = " " if gap.strip(" \u3000") == "" and gap else gap
        mark, last = marks.get(i), i == len(words) - 1
        if last:
            space = ""
            if mark and _FULL.get(mark, mark) in "，、；：":
                mark = None  # the preview was cut off in the middle of a sentence
        if mark:
            english = _latin(word) and (last or _latin(words[i + 1][0]))
            mark = _HALF.get(mark, mark) if english else _FULL.get(mark, mark)
            space = " " if english and not last else ""
        out.append(word + (mark or "") + space)
    return "".join(out).strip()
