"""Per-application behaviour. Pure logic, no Windows imports."""
PASTE_MODES = ("paste", "shift_insert", "type")
TERMINALS = {"windowsterminal.exe", "conhost.exe", "openconsole.exe", "mintty.exe", "putty.exe", "wezterm-gui.exe",
             "alacritty.exe", "tabby.exe", "cmd.exe", "powershell.exe", "pwsh.exe"}
# These copy the whole line when nothing is selected and leave no marker.
LINE_COPIERS = {"idea64.exe", "pycharm64.exe", "webstorm64.exe", "goland64.exe", "clion64.exe", "rider64.exe",
                "studio64.exe", "phpstorm64.exe", "rustrover64.exe", "datagrip64.exe", "sublime_text.exe"}
# Clipboard formats that say "this is a whole line, nothing was selected".
LINE_FORMATS = ("VisualStudioEditorOperationsLineCutCopyClipboardTag", "MSDEVLineSelect")
CHROMIUM_FORMAT = "Chromium Web Custom MIME Data Format"
RECENT_LIMIT = 12


def rule(cfg, exe):
    """dict(flow, paste) for an exe; missing values mean "use the default"."""
    exe = (exe or "").lower()
    own = (cfg.get("apps") or {}).get(exe) or {}
    paste = own.get("paste") or ("shift_insert" if exe in TERMINALS else cfg.get("paste_mode") or "paste")
    return dict(flow=own.get("flow") or None, paste=paste if paste in PASTE_MODES else "paste")


def fit(text, exe):
    """In a terminal a pasted newline runs the command; send one line instead."""
    if (exe or "").lower() in TERMINALS:
        return " ".join(line.strip() for line in text.splitlines() if line.strip())
    return text


def remember(recent, exe):
    exe = (exe or "").lower()
    if not exe or exe in recent[:1]:
        return recent
    return ([exe] + [x for x in recent if x != exe])[:RECENT_LIMIT]


def copied_whole_line(exe, text, formats=(), chromium=b""):
    """True when Ctrl+C copied the current line because nothing was selected."""
    if any(f in LINE_FORMATS for f in formats):
        return True
    if chromium:
        for encoding in ("utf-16-le", "utf-8"):
            for skip in (0, 1):  # pickled strings are not always aligned
                if '"isFromEmptySelection":true' in chromium[skip:].decode(encoding, "ignore").replace(" ", ""):
                    return True
    if (exe or "").lower() in LINE_COPIERS and text:
        return text.endswith("\n") and text.count("\n") == 1
    return False
