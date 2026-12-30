"""What a new computer still needs: speech models and VB-CABLE.

Downloads continue where they stopped and are checked before use. Nothing here
runs by itself; the user presses a button. ``python prepare.py`` fetches the
models from a terminal.
"""
import hashlib
import os
import shutil
import tarfile
import time
import urllib.error
import urllib.request
import zipfile
from pathlib import Path

RELEASES = "https://github.com/k2-fsa/sherpa-onnx/releases/download/asr-models/"
FINAL = "sherpa-onnx-sense-voice-zh-en-ja-ko-yue-int8-2025-09-09"
LIVE = "sherpa-onnx-x-asr-160ms-streaming-zipformer-transducer-zh-en-punct-int8-2026-06-05"
# name, files that must be there, archive size, archive sha256
MODELS = (
    (FINAL, ("tokens.txt", "model.int8.onnx"), 165783878,
     "7305f7905bfcf77fa0b39388a313f3da35c68d971661a65475b56fb2162c8e63"),
    (LIVE, ("tokens.txt", "encoder.int8.onnx", "decoder.onnx", "joiner.int8.onnx"), 133898007,
     "8a6fca056e1a342546edd78be4d50274e2c01898e7b8ae8fc336f6410319c399"),
)
SPACE = 1_200_000_000          # archives and unpacked models side by side
SPARE = 500_000_000            # left free when copying models
CABLE_PAGE = "https://vb-audio.com/Cable/"
CABLE_ZIP = "https://download.vb-audio.com/Download_CABLE/VBCABLE_Driver_Pack46.zip"
CABLE_SETUP = "VBCABLE_Setup_x64.exe"
CABLE_SIGNER = "BUREL VINCENT"  # VB-Audio signs with its owner's name
CABLE_MAX = 20_000_000
TRIES = 5
BLOCK = 256 * 1024


class PrepareError(RuntimeError):
    """The text is shown to the user."""


class Stopped(Exception):
    pass


def complete(folder, files):
    try:
        return all((Path(folder) / f).stat().st_size for f in files)
    except OSError:
        return False


def find(name, root, others=()):
    """The folder this model can be loaded from; its proper place if there is none."""
    files = next(m[1] for m in MODELS if m[0] == name)
    return next((Path(r) / name for r in (root, *others) if complete(Path(r) / name, files)), Path(root) / name)


def missing(root, others=()):
    """Names of the models that are not complete anywhere."""
    return [name for name, files, _, _ in MODELS if not complete(find(name, root, others), files)]


def adopt(root, others):
    """Copy models that lie somewhere else to their proper place, because that
    other folder goes away with the app it belongs to. Returns their names."""
    root, done = Path(root), []
    for name in missing(root):
        source = find(name, root, others)
        if source == root / name:
            continue
        size = sum(f.stat().st_size for f in source.rglob("*") if f.is_file())
        root.mkdir(parents=True, exist_ok=True)
        if shutil.disk_usage(root).free < size + SPARE:
            continue
        fresh = root / f".{name}.new"
        shutil.rmtree(fresh, ignore_errors=True)
        try:
            shutil.copytree(source, fresh)
            shutil.rmtree(root / name, ignore_errors=True)  # only ever an incomplete one
            os.replace(fresh, root / name)
            done.append(name)
        finally:
            shutil.rmtree(fresh, ignore_errors=True)
    return done


def fetch(url, path, size=None, limit=None, progress=lambda n: None, stopped=lambda: False, pause=3.0):
    """Download to ``path``; an interrupted one goes on where it stopped."""
    part = path.with_name(path.name + ".part")
    path.parent.mkdir(parents=True, exist_ok=True)
    failed = 0
    while True:
        have = part.stat().st_size if part.exists() else 0
        if size and have > size:
            part.unlink()
            continue
        if size and have == size:
            break
        try:
            request = urllib.request.Request(url, headers={"Range": f"bytes={have}-"} if have else {})
            with urllib.request.urlopen(request, timeout=30) as answer:
                if have and answer.status != 206:
                    have = 0  # this server starts from the beginning
                with part.open("ab" if have else "wb") as out:
                    while True:
                        if stopped():
                            raise Stopped
                        block = answer.read(BLOCK)
                        if not block:
                            break
                        have += len(block)
                        if have > (size or limit or have):
                            raise PrepareError("下载到的文件大小不对，已停止")
                        out.write(block)
                        failed = 0
                        progress(have)
            if not size or have == size:
                break
            raise ConnectionError("ended early")
        except (urllib.error.URLError, OSError) as exc:  # includes time-outs
            if isinstance(exc, urllib.error.HTTPError) and exc.code in (404, 410):
                raise PrepareError("下载地址失效了，用旁边的按钮去官网下载") from None
            if getattr(exc, "errno", None) == 28:
                raise PrepareError("磁盘满了，腾出空间再点一次") from None
            failed += 1
            if failed >= TRIES:
                raise PrepareError("网络断了。下载好的部分还在，点一下接着下") from None
            for _ in range(int(pause * 10)):
                if stopped():
                    raise Stopped from None
                time.sleep(0.1)
    os.replace(part, path)


def _sha256(path):
    with path.open("rb") as f:
        return hashlib.file_digest(f, "sha256").hexdigest()


def _unpack(archive, name, root, stopped):
    """Into a folder of its own first, so that a model is there or not."""
    fresh = root / f".{name}.new"
    shutil.rmtree(fresh, ignore_errors=True)
    try:
        with tarfile.open(archive, "r:bz2") as tar:
            for member in tar:
                if stopped():
                    raise Stopped
                if "/test_wavs" not in member.name:
                    tar.extract(member, fresh, filter="data")
        shutil.rmtree(root / name, ignore_errors=True)  # only ever an incomplete one
        os.replace(fresh / name, root / name)
    finally:
        shutil.rmtree(fresh, ignore_errors=True)


def get_models(root, progress=lambda done, total, what: None, stopped=lambda: False, models=MODELS, base=RELEASES):
    """Whatever is missing. An archive the user put into the folder is used."""
    root = Path(root)
    root.mkdir(parents=True, exist_ok=True)
    gone = missing(root) if models is MODELS else [m[0] for m in models]
    todo = [m for m in models if m[0] in gone]
    if todo and shutil.disk_usage(root).free < SPACE:
        raise PrepareError("磁盘空间不够，至少要空出 1.2 GB")
    total, before = sum(m[2] for m in todo), 0
    for name, files, size, sha in todo:
        archive = root / f"{name}.tar.bz2"
        if not (archive.exists() and archive.stat().st_size == size):
            fetch(base + archive.name, archive, size, progress=lambda n: progress(before + n, total, "下载"), stopped=stopped)
        before += size
        progress(before, total, "检查")
        if _sha256(archive) != sha:
            archive.unlink()
            raise PrepareError("下载的模型不完整，已删掉，再点一次重新下载")
        progress(before, total, "解压")
        _unpack(archive, name, root, stopped)
        archive.unlink()


def get_cable(folder, progress=lambda done, total, what: None, stopped=lambda: False, url=CABLE_ZIP):
    """The maker's own installer, unpacked. The caller checks its signature."""
    folder = Path(folder)
    shutil.rmtree(folder, ignore_errors=True)
    archive = folder / "vbcable.zip"
    fetch(url, archive, limit=CABLE_MAX, progress=lambda n: progress(n, 0, "下载"), stopped=stopped)
    try:
        with zipfile.ZipFile(archive) as z:
            if sum(i.file_size for i in z.infolist()) > 5 * CABLE_MAX:
                raise PrepareError("虚拟声卡的安装包不对，已停止")
            z.extractall(folder)
    except zipfile.BadZipFile:
        raise PrepareError("虚拟声卡的安装包没下完整，再点一次") from None
    setup = folder / CABLE_SETUP
    if not setup.is_file():
        raise PrepareError("官网的安装包换了样子，点「去官网」自己下载安装")
    return setup


if __name__ == "__main__":
    import sys
    from recognizer import ROOT
    shown = [-1]

    def show(done, total, what):
        percent = done * 100 // total
        if (percent // 5, what) != shown[0]:
            shown[0] = (percent // 5, what)
            print(f"{what} {percent}%", flush=True)
    for stream in (sys.stdout, sys.stderr):
        stream.reconfigure(encoding="utf-8")
    try:
        get_models(ROOT, show)
        print(f"models are in {ROOT}")
    except PrepareError as exc:
        sys.exit(str(exc))
