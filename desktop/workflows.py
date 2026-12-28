"""Prompt workflows: one key pastes the prompt for the step you are at.

A workflow is one Markdown file, so people and AI agents can edit it with any
tool. ``# title``, then every ``## name`` starts a card and the text below it is
the prompt that gets pasted. Studio reads a changed file by itself. The guide
for AI agents is workflow_templates/README.md.

Run directly it is a small tool that needs nothing but Python 3:
    python workflows.py where | list | show ID [N] | check [FILE] | new TITLE
                        | versions ID | restore ID VERSION
"""
import hashlib
import json
import os
import re
import sys
import threading
import time
from pathlib import Path

TEMPLATES = Path(__file__).resolve().parent / "workflow_templates"
MAX_BYTES, MAX_CARDS, MAX_CHARS = 512_000, 60, 20_000
KEEP_VERSIONS = 40
SLOTS = ("step", "step_b", "step_c")   # the first follows the current workflow
_FENCE = re.compile(r"\s*(`{3,}|~{3,})")


class WorkflowError(ValueError):
    pass


def normal(text):
    return text.replace("\r\n", "\n").replace("\r", "\n").lstrip("\ufeff")


def digest(text):
    return hashlib.sha256(normal(text).encode("utf-8")).hexdigest()[:12]


def parse(text, name=""):
    """-> dict(title, note, cards=[dict(name, text)])"""
    title, note, cards, fence = "", [], [], ""
    body = note
    for line in normal(text).split("\n"):
        mark = _FENCE.match(line)
        if mark:
            if not fence:
                fence = mark.group(1)
            elif mark.group(1).startswith(fence) and not line.strip().strip(fence[0]):
                fence = ""
        elif not fence and line.startswith("## "):
            body = []
            cards.append(dict(name=line[3:].strip(), text=body))
            continue
        elif not fence and not cards and not title and line.startswith("# "):
            title = line[2:].strip()
            continue
        # "\## x" is how a card may contain a line that looks like a new card.
        body.append(line[1:] if not fence and line.startswith("\\## ") else line)
    for card in cards:
        card["text"] = "\n".join(card["text"]).strip("\n").rstrip()
    return dict(title=title or name, note="\n".join(note).strip(), cards=cards)


def render(flow):
    out = [f"# {flow['title']}", ""]
    if flow["note"]:
        out += [flow["note"], ""]
    for card in flow["cards"]:
        lines, fence = [], ""
        for line in card["text"].split("\n"):
            mark = _FENCE.match(line)
            if mark and not fence:
                fence = mark.group(1)
            elif mark and mark.group(1).startswith(fence) and not line.strip().strip(fence[0]):
                fence = ""
            elif not fence and line.startswith("## "):
                line = "\\" + line
            lines.append(line)
        out += [f"## {card['name']}", "", *lines, ""]
    return "\n".join(out).rstrip("\n") + "\n"


def problems(text):
    """What an author should fix, as sentences. Empty: fine."""
    flow, out = parse(text), []
    if not flow["title"]:
        out.append("第一行要写「# 流程名」")
    if not flow["cards"]:
        out.append("还没有卡片：每张卡以「## 步骤名」开头")
    if len(flow["cards"]) > MAX_CARDS:
        out.append(f"卡片太多：{len(flow['cards'])} 张，最多 {MAX_CARDS} 张")
    seen = set()
    for i, card in enumerate(flow["cards"]):
        where = f"第 {i} 张「{card['name']}」"
        if not card["name"]:
            out.append(f"第 {i} 张没有名字")
        elif card["name"] in seen:
            out.append(f"{where}和前面的重名")
        seen.add(card["name"])
        if not card["text"].strip():
            out.append(f"{where}是空的，按到它时贴不出东西")
        if len(card["text"]) > MAX_CHARS:
            out.append(f"{where}太长：{len(card['text'])} 字，最多 {MAX_CHARS} 字")
        if len(re.findall(r"^\s*(?:`{3,}|~{3,})", card["text"], re.M)) % 2:
            out.append(f"{where}里的代码块没有结尾，后面的卡片会被吞进去")
    return out


class Store:
    """The user's workflows in ``folder``. Every version seen is kept in
    ``.history``, whoever wrote it, so a bad edit can always be undone."""

    def __init__(self, folder, templates=TEMPLATES):
        self.folder, self.templates = Path(folder), Path(templates)
        self.lock = threading.RLock()
        self.seen = None
        self.flows = {}

    # ---------- files ----------
    def path(self, wid):
        if not wid or wid != Path(wid).name or wid.startswith((".", "_")) or wid.lower() == "readme":
            raise WorkflowError("流程不存在")
        return self.folder / f"{wid}.md"

    def _write(self, path, text):
        path.parent.mkdir(parents=True, exist_ok=True)
        tmp = path.with_name(f".{path.name}.{os.getpid()}.tmp")
        tmp.write_text(text, encoding="utf-8", newline="\n")
        os.replace(tmp, path)

    def _state(self):
        try:
            data = json.loads((self.folder / ".studio.json").read_text("utf-8"))
            return data if isinstance(data, dict) else {}
        except (OSError, ValueError):
            return {}

    def _save_state(self, **fields):
        self._write(self.folder / ".studio.json", json.dumps(self._state() | fields, ensure_ascii=False, indent=1))

    def _template(self, wid):
        try:
            return normal((self.templates / f"{wid}.md").read_text("utf-8-sig"))
        except OSError:
            return None

    def _keep(self, wid, text):
        """Remember this version unless it is the newest one already."""
        folder, mark = self.folder / ".history" / wid, digest(text)
        old = sorted(folder.glob("*.md")) if folder.is_dir() else []
        if old and old[-1].stem.endswith(mark):
            return
        stamp = time.strftime("%Y%m%d-%H%M%S")
        n = sum(p.name.startswith(stamp) for p in old)
        self._write(folder / f"{stamp}-{n:02d}-{mark}.md", text)
        for path in old[:max(0, len(old) + 1 - KEEP_VERSIONS)]:
            path.unlink(missing_ok=True)

    def seed(self):
        """Put the built-in workflows there once. A newer built-in version
        replaces the user's copy only while that copy is untouched."""
        with self.lock:
            state = self._state()
            given = dict(state.get("given") or {})
            for source in sorted(self.templates.glob("*.md")):
                wid = source.stem
                if wid.lower() == "readme":
                    continue
                text, path = self._template(wid), self.path(wid)
                if wid not in given and path.exists():
                    given[wid] = ""       # the user's own file of that name
                elif wid not in given or (path.exists() and given[wid] != digest(text)
                                          and digest(path.read_text("utf-8-sig")) == given[wid]):
                    self._write(path, text)
                    given[wid] = digest(text)
            if given != state.get("given"):
                self._save_state(given=given)

    def _look(self):
        out = []
        for p in sorted(self.folder.glob("*.md"), key=lambda p: p.name.casefold()):
            if p.name.startswith((".", "_")) or p.stem.lower() == "readme":
                continue
            try:
                st = p.stat()
            except OSError:
                continue  # an editor is replacing it right now
            if st.st_size <= MAX_BYTES:
                out.append((p.stem, st.st_mtime_ns, st.st_size))
        return out

    def refresh(self):
        """Read what changed on disk. True if anything did."""
        with self.lock:
            now = self._look()
            if now == self.seen:
                return False
            before = {wid: (m, s) for wid, m, s in self.seen or []}
            flows, complete = {}, True
            for wid, mtime, size in now:
                if before.get(wid) == (mtime, size) and wid in self.flows:
                    flows[wid] = self.flows[wid]
                    continue
                try:
                    text = normal(self.path(wid).read_text("utf-8-sig"))
                    self._keep(wid, text)
                except (OSError, UnicodeError):
                    complete = False  # half written or not UTF-8: keep the last good one
                    if wid in self.flows:
                        flows[wid] = self.flows[wid]
                    continue
                flows[wid] = parse(text, wid) | dict(id=wid, version=digest(text))
            self.flows = flows
            self.seen = now if complete else None
            return True

    # ---------- reading ----------
    def get(self, wid):
        self.refresh()
        flow = self.flows.get(wid)
        if not flow:
            raise WorkflowError("流程不存在，可能已经被删掉或改名")
        return flow

    def current(self):
        self.refresh()
        wid = self._state().get("current")
        return wid if wid in self.flows else next(iter(self.flows), None)

    def at(self, wid):
        """Which card is next. Follows the card when others are added or moved."""
        cards = self.get(wid)["cards"]
        index, name = (self._state().get("at") or {}).get(wid) or (0, "")
        names = [c["name"] for c in cards]
        if name in names:
            return names.index(name)
        return index if isinstance(index, int) and 0 <= index < len(cards) else 0

    def go(self, wid, index, switch=None):
        """Card ``index`` is next. ``switch``: the first key moves to this
        workflow too; by default unless the workflow has a key of its own."""
        with self.lock:
            cards = self.get(wid)["cards"]
            state = self._state()
            if switch is None:
                switch = wid not in (state.get("keys") or {}).values()
            index = index % len(cards) if cards else 0
            at = dict(state.get("at") or {})
            at[wid] = [index, cards[index]["name"] if cards else ""]
            self._save_state(current=wid if switch else self.current(), at=at)

    def slot(self, slot):
        """The workflow a key pastes from."""
        self.refresh()
        wid = (self._state().get("keys") or {}).get(slot) if slot != SLOTS[0] else None
        return wid if wid in self.flows else self.current()

    def view(self):
        with self.lock:
            self.refresh()
            state = self._state()
            return dict(folder=str(self.folder), current=self.current(), keys=state.get("keys") or {},
                        flows=[f | dict(at=self.at(wid), builtin=self._template(wid) is not None,
                                        problems=problems(render(f))) for wid, f in self.flows.items()])

    # ---------- changing ----------
    def _change(self, wid, version, edit):
        with self.lock:
            self.seen = None      # look at the file itself, not at what we remember
            flow = self.get(wid)
            if version and flow["version"] != version:
                raise WorkflowError("这个流程刚被别的程序改过，已换成最新内容，请再改一次")
            fresh = dict(title=flow["title"], note=flow["note"], cards=[dict(c) for c in flow["cards"]])
            edit(fresh)
            self._write(self.path(wid), render(fresh))
            self.seen = None
            self.refresh()

    @staticmethod
    def _name(name):
        name = " ".join(str(name or "").split())
        if not name or len(name) > 40:
            raise WorkflowError("名字要有 1 到 40 个字")
        return name

    @staticmethod
    def _index(flow, index):
        if not isinstance(index, int) or not 0 <= index < len(flow["cards"]):
            raise WorkflowError("这张卡已经不在了")
        return index

    def save_card(self, wid, version, index, name, text):
        name, text = self._name(name), normal(str(text)).strip("\n").rstrip()
        if len(text) > MAX_CHARS:
            raise WorkflowError(f"一张卡最多 {MAX_CHARS} 字")

        def edit(flow):
            i = self._index(flow, index)
            if any(c["name"] == name for j, c in enumerate(flow["cards"]) if j != i):
                raise WorkflowError("这个流程里已经有同名的卡片")
            flow["cards"][i] = dict(name=name, text=text)
        self._change(wid, version, edit)

    def add_card(self, wid, version, after):
        def edit(flow):
            if len(flow["cards"]) >= MAX_CARDS:
                raise WorkflowError(f"一个流程最多 {MAX_CARDS} 张卡")
            names, n = {c["name"] for c in flow["cards"]}, 1
            while f"新步骤 {n}" in names:
                n += 1
            flow["cards"].insert(after + 1, dict(name=f"新步骤 {n}", text=""))
        self._change(wid, version, edit)

    def delete_card(self, wid, version, index):
        self._change(wid, version, lambda f: f["cards"].pop(self._index(f, index)))

    def move_card(self, wid, version, index, to):
        self._change(wid, version, lambda f: f["cards"].insert(self._index(f, to), f["cards"].pop(self._index(f, index))))

    def rename(self, wid, version, title):
        title = self._name(title)
        self._change(wid, version, lambda f: f.update(title=title))

    def create(self, title, copy_of=None):
        title = self._name(title)
        with self.lock:
            flow = dict(self.get(copy_of)) if copy_of else dict(note="", cards=[dict(name="开场", text="")])
            stem = re.sub(r'[\\/:*?"<>|.\s]+', "-", title).strip("-_") or "flow"
            if stem.lower() == "readme" or re.fullmatch(r"(?i)con|prn|aux|nul|(?:com|lpt)\d", stem):
                stem += "-1"
            taken = {w.casefold() for w in self.flows} | {p.stem.casefold() for p in self.folder.glob("*.md")}
            wid, n = stem, 2
            while wid.casefold() in taken:
                wid, n = f"{stem}-{n}", n + 1
            self._write(self.path(wid), render(flow | dict(title=title)))
            self.refresh()
            return wid

    def delete(self, wid):
        """The text stays in .history, so ``restore`` can bring it back."""
        with self.lock:
            self.seen = None
            self.get(wid)
            self.path(wid).unlink(missing_ok=True)
            self.refresh()

    def versions(self, wid):
        """Newest first; the first one is what is live now."""
        self.path(wid)
        self.refresh()
        out = []
        for p in sorted((self.folder / ".history" / wid).glob("*.md"), reverse=True):
            t = p.name[:15]
            out.append(dict(name=p.stem, time=f"{t[4:6]}-{t[6:8]} {t[9:11]}:{t[11:13]}:{t[13:15]}"))
        return out

    def restore(self, wid, name):
        if name not in [v["name"] for v in self.versions(wid)]:
            raise WorkflowError("这个版本已经不在了")
        text = (self.folder / ".history" / wid / f"{name}.md").read_text("utf-8")
        with self.lock:
            self._write(self.path(wid), text)
            self.seen = None
            self.refresh()

    def reset(self, wid):
        text = self._template(wid)
        if text is None:
            raise WorkflowError("这是你自己建的流程，没有初始版")
        with self.lock:
            self._write(self.path(wid), text)
            self._save_state(given=dict(self._state().get("given") or {}) | {wid: digest(text)})
            self.seen = None
            self.refresh()

    def places(self):
        """Current workflow, next cards and keys, for another computer."""
        state = self._state()
        return {k: state[k] for k in ("current", "at", "keys", "given") if k in state}

    def bring(self, flows, places):
        """Workflows from another computer. Same name: replaced, the old text
        stays in .history. Others are left alone."""
        with self.lock:
            for wid, text in flows.items():
                self.path(wid)
                if len(text.encode("utf-8")) > MAX_BYTES:
                    raise WorkflowError(f"流程「{wid}」太大")
            for wid, text in flows.items():
                self._write(self.path(wid), normal(text))
            state = self._state()
            fields = {}
            for key in ("at", "keys", "given"):
                new = places.get(key)
                new = {k: v for k, v in new.items() if (v if key == "keys" else k) in flows} if isinstance(new, dict) else {}
                fields[key] = dict(state.get(key) or {}) | new
            if places.get("current") in flows:
                fields["current"] = places["current"]
            self._save_state(**fields)
            self.seen = None
            self.refresh()

    def assign(self, slot, wid):
        if slot not in SLOTS[1:]:
            raise WorkflowError("没有这个按键")
        keys = dict(self._state().get("keys") or {})
        if wid:
            self.get(wid)
            keys[slot] = wid
        else:
            keys.pop(slot, None)
        self._save_state(keys=keys)

    def brief(self, wid):
        """What to hand an AI agent so that it can edit this workflow."""
        flow = self.get(wid)
        steps = "、".join(f"{i} {c['name']}" for i, c in enumerate(flow["cards"]))
        tool = Path(__file__).resolve()
        check = f"\n- 改完运行 `python \"{tool}\" check`，有问题就修好。" if tool.is_file() else ""
        return (f"请帮我优化一个提示词流程，直接改这个文件：\n{self.path(wid)}\n\n"
                f"流程「{flow['title']}」现有步骤：{steps}\n\n"
                "规则：\n"
                "- 第一行「# 」是流程名；每个「## 步骤名」是一张卡，下面的正文会原样贴给 AI。正文里的小标题用「### 」。\n"
                "- 只改我说的那几张，其他卡片一个字都不要动；步骤名没要求就别改。\n"
                "- 每张卡写清：接着哪一步的结果做、这一步做什么、只交付什么、做完停下来等我确认。\n"
                "- 不要删掉我的固定用语、受众和真实经历的要求；拿不准先问我。\n"
                "- 用 UTF-8 保存。Studio 会自动读到新内容，旧版本自动留底。"
                f"{check}\n\n我想改的是：")


class Picker:
    """Which card the held key will paste. No I/O except through the store."""

    def __init__(self, store, slot):
        self.store, self.slot = store, slot
        self.wid = store.slot(slot)
        if not self.wid:
            raise WorkflowError("还没有流程，先在 FLOW 页新建一个")
        self.index = store.at(self.wid)

    def flow(self):
        return self.store.get(self.wid)

    def turn(self, step):
        cards = self.flow()["cards"]
        if cards:
            self.index = (self.index + step) % len(cards)

    def next_flow(self):
        ids = list(self.store.flows)
        self.wid = ids[(ids.index(self.wid) + 1) % len(ids)] if self.wid in ids else ids[0]
        self.index = self.store.at(self.wid)

    def state(self):
        flow = self.flow()
        return dict(title=flow["title"], index=self.index, names=[c["name"] for c in flow["cards"]])


def main(argv):
    import voice_core
    store = Store(voice_core.DATA / "Workflows")
    command, rest = (argv or ["help"])[0], argv[1:]
    if command == "where":
        store.seed()
        print(store.folder)
        return 0
    if command == "check" and rest:
        found = {p: problems(Path(p).read_text("utf-8-sig")) for p in rest}
    elif command in ("list", "show", "check", "new", "versions", "restore"):
        store.seed()
        store.refresh()
        found = None
    else:
        print(__doc__)
        return 0 if command == "help" else 2
    if command == "list":
        for wid, f in store.flows.items():
            print(f"{wid}\t{f['title']}\t{store.path(wid)}")
            for i, c in enumerate(f["cards"]):
                print(f"  {i} {c['name']}（{len(c['text'])} 字）")
    elif command == "show":
        flow = store.get(rest[0])
        print(flow["cards"][int(rest[1])]["text"] if len(rest) > 1 else render(flow), end="\n")
    elif command == "new":
        print(store.path(store.create(" ".join(rest))))
    elif command == "versions":
        for v in store.versions(rest[0]):
            print(v["name"], v["time"], sep="\t")
    elif command == "restore":
        store.restore(rest[0], rest[1])
        print("已恢复")
    else:
        if found is None:
            found = {str(store.path(w)): problems(render(f)) for w, f in store.flows.items()}
        for path, bad in found.items():
            print(f"{'有问题' if bad else '通过'}  {path}")
            for line in bad:
                print("  - " + line)
        return 1 if any(found.values()) else 0
    return 0


if __name__ == "__main__":
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8")
    try:
        sys.exit(main(sys.argv[1:]))
    except (WorkflowError, OSError, IndexError, ValueError) as exc:
        print(f"没做成：{exc}", file=sys.stderr)
        sys.exit(1)
