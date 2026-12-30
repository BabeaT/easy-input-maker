"""Setting up a new computer: downloads that break off, the virtual sound card,
taking everything along in one file, and asking for a newer version."""
import hashlib
import http.server
import io
import json
import tarfile
import tempfile
import threading
import time
import unittest
import zipfile
from pathlib import Path

import test_services as base  # first: it moves the settings folder away from the real profile
import moving
import places
import prepare
import services
import voice_core as core

FILES = ("tokens.txt", "model.onnx")


def wait(check, seconds=5):
    end = time.monotonic() + seconds
    while time.monotonic() < end:
        if check():
            return True
        time.sleep(0.01)
    return False


def archive(name, evil=None):
    out = io.BytesIO()
    with tarfile.open(fileobj=out, mode="w:bz2") as tar:
        for file in (*(f"{name}/{f}" for f in FILES), f"{name}/test_wavs/0.wav", *([evil] if evil else [])):
            data = file.encode() * 3000
            info = tarfile.TarInfo(file)
            info.size = len(data)
            tar.addfile(info, io.BytesIO(data))
    return out.getvalue()


class Server(unittest.TestCase):
    """Breaks off every answer after ``cut`` bytes, as bad networks do."""
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.box = Path(tmp.name)
        self.body, self.cut, self.ranges, self.asked = {}, None, True, []
        test = self

        class Handler(http.server.BaseHTTPRequestHandler):
            def log_message(self, *a): pass

            def do_GET(self):
                data = test.body.get(self.path.lstrip("/"))
                asked = self.headers.get("Range")
                test.asked.append(asked)
                if data is None:
                    self.send_error(404)
                    return
                start = int(asked[6:-1]) if asked and test.ranges else 0
                self.send_response(206 if start else 200)
                self.send_header("Content-Length", str(len(data) - start))
                self.end_headers()
                self.wfile.write(data[start:start + test.cut] if test.cut else data[start:])
        self.server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        threading.Thread(target=self.server.serve_forever, daemon=True).start()
        self.addCleanup(self.server.server_close)
        self.addCleanup(self.server.shutdown)
        self.base = f"http://127.0.0.1:{self.server.server_port}/"


class Downloads(Server):
    def test_goes_on_where_it_broke_off(self):
        data = self.body["a"] = bytes(range(256)) * 4000
        self.cut = 400_000
        seen = []
        prepare.fetch(self.base + "a", self.box / "a", len(data), progress=seen.append, pause=0)
        self.assertEqual((self.box / "a").read_bytes(), data)
        self.assertEqual(self.asked[1:], ["bytes=400000-", "bytes=800000-"])
        self.assertEqual(seen, sorted(seen))

    def test_a_server_without_ranges_starts_again(self):
        data = self.body["a"] = b"x" * 5000
        self.ranges = False
        (self.box / "a.part").write_bytes(b"y" * 100)
        prepare.fetch(self.base + "a", self.box / "a", len(data), pause=0)
        self.assertEqual((self.box / "a").read_bytes(), data)

    def test_stop_keeps_what_is_there(self):
        self.body["a"] = b"x" * 2_000_000
        stop = []
        with self.assertRaises(prepare.Stopped):
            prepare.fetch(self.base + "a", self.box / "a", 2_000_000, progress=stop.append, stopped=lambda: bool(stop))
        self.assertGreater((self.box / "a.part").stat().st_size, 0)

    def test_gone_and_dead_servers_are_told_apart(self):
        with self.assertRaisesRegex(prepare.PrepareError, "失效"):
            prepare.fetch(self.base + "none", self.box / "a", 10, pause=0)
        with self.assertRaisesRegex(prepare.PrepareError, "接着下"):
            prepare.fetch("http://127.0.0.1:9/", self.box / "a", 10, pause=0)

    def model(self, name="m", data=None, sha=None):
        data = data or archive(name)
        self.body[f"{name}.tar.bz2"] = data
        return (name, FILES, len(data), sha or hashlib.sha256(data).hexdigest())

    def test_model_is_unpacked_without_its_samples(self):
        prepare.get_models(self.box, models=(self.model(),), base=self.base)
        self.assertEqual(sorted(p.name for p in (self.box / "m").iterdir()), sorted(FILES))
        self.assertEqual([p.name for p in self.box.iterdir()], ["m"])

    def test_wrong_content_is_thrown_away(self):
        with self.assertRaisesRegex(prepare.PrepareError, "不完整"):
            prepare.get_models(self.box, models=(self.model(sha="0" * 64),), base=self.base)
        self.assertEqual(list(self.box.iterdir()), [])

    def test_archive_cannot_write_elsewhere(self):
        with self.assertRaises(tarfile.TarError):
            prepare.get_models(self.box / "in", models=(self.model(data=archive("m", "../../out.txt")),), base=self.base)
        self.assertFalse((self.box / "out.txt").exists())
        self.assertFalse((self.box / "in" / "m").exists())

    def test_an_archive_brought_by_the_user_is_used(self):
        model = self.model()
        (self.box / "m.tar.bz2").write_bytes(self.body.pop("m.tar.bz2"))
        prepare.get_models(self.box, models=(model,), base=self.base)
        self.assertEqual(self.asked, [])

    def test_missing_names_incomplete_models(self):
        self.assertEqual(prepare.missing(self.box), [prepare.FINAL, prepare.LIVE])
        for name, files, _, _ in prepare.MODELS:
            (self.box / name).mkdir()
            for f in files:
                (self.box / name / f).write_bytes(b"x")
        self.assertEqual(prepare.missing(self.box), [])
        (self.box / prepare.LIVE / "tokens.txt").write_bytes(b"")
        self.assertEqual(prepare.missing(self.box), [prepare.LIVE])

    def cable(self, *names):
        out = io.BytesIO()
        with zipfile.ZipFile(out, "w") as z:
            for n in names:
                z.writestr(n, "setup")
        self.body["c.zip"] = out.getvalue()

    def test_cable_installer_is_unpacked(self):
        self.cable(prepare.CABLE_SETUP, "driver.inf")
        self.assertTrue(prepare.get_cable(self.box / "s", url=self.base + "c.zip").is_file())
        self.cable("other.exe")
        with self.assertRaisesRegex(prepare.PrepareError, "官网"):
            prepare.get_cable(self.box / "s", url=self.base + "c.zip")


class NewComputer(Server):
    make = base.StudioLoopTests.make
    tearDown = base.StudioLoopTests.tearDown

    def setUp(self):
        super().setUp()
        self.studio = self.make()
        self.before = dict(self.studio.cfg)
        self.deps.models, self.deps.signed, self.deps.docs = self.box / "Models", "", self.box / "Documents"

    def job(self, op):
        self.studio.setup(op)
        self.assertTrue(wait(lambda: self.studio.job is None))
        return self.studio.setup_state()["notes"][op]

    def swap(self, name, value):
        old = getattr(prepare, name)
        setattr(prepare, name, value)
        self.addCleanup(setattr, prepare, name, old)

    def test_cable_runs_only_with_the_makers_signature(self):
        out = io.BytesIO()
        with zipfile.ZipFile(out, "w") as z:
            z.writestr(prepare.CABLE_SETUP, "setup")
        self.body["c.zip"] = out.getvalue()
        real = prepare.get_cable
        self.swap("get_cable", lambda *a: real(*a, url=self.base + "c.zip"))
        self.assertIn("签名不对", self.job("cable"))
        self.assertFalse(hasattr(self.deps, "ran"))
        self.deps.signed = "CN=BUREL VINCENT Entrepreneur individuel, C=FR"
        self.studio.closed.set()   # nobody reads the sound devices in this test
        self.assertIn("重启", self.job("cable"))
        self.assertEqual(self.deps.ran.name, prepare.CABLE_SETUP)
        self.assertFalse(self.deps.ran.exists())

    def test_models_then_the_engine_loads(self):
        self.studio.start_engine()
        self.assertTrue(self.studio.engine_ready.wait(5))
        self.swap("get_models", lambda root, progress, stopped: progress(1, 2, "下载"))
        self.assertIn("正在加载", self.job("models"))
        self.assertTrue(wait(lambda: self.studio.engine_ready.is_set() and self.studio.engine is not None))
        self.assertTrue(any(k == "setup" and p and p["total"] == 2 for k, p in self.rec.events))

    def home(self, who, models=(prepare.FINAL, prepare.LIVE)):
        folder = self.box / "Packages" / who / "LocalCache" / "Local" / places.HOME
        for name, files, _, _ in prepare.MODELS:
            if name in models:
                (folder / "Models" / name).mkdir(parents=True)
                for f in files:
                    (folder / "Models" / name / f).write_bytes(name.encode())
        folder.mkdir(parents=True, exist_ok=True)
        return folder

    def test_models_in_another_apps_folder_are_used_and_brought_home(self):
        self.home("OpenAI.Codex_2p2nqsd0c76g0", [prepare.FINAL])
        self.home("PythonSoftwareFoundation.Python.3.13_qbz5n2kfra8p0", [prepare.LIVE])
        (self.box / "Packages" / "Other_1").mkdir()
        self.deps.homes = places.homes(self.box)
        self.assertEqual([who for _, who in self.deps.homes], ["Codex", "Python（微软商店版）"])
        self.assertTrue(self.studio.setup_state()["models"])
        self.assertEqual(prepare.find(prepare.FINAL, self.deps.models, self.deps.other_models()),
                         self.deps.homes[0][0] / "Models" / prepare.FINAL)
        self.studio.start_engine()
        self.assertTrue(wait(lambda: prepare.missing(self.deps.models) == []))
        self.assertTrue(wait(lambda: "搬到" in self.studio.job_note.get("models", "")))
        self.assertEqual(sorted(p.name for p in self.deps.models.iterdir()), sorted([prepare.FINAL, prepare.LIVE]))

    def test_models_stay_where_they_are_on_a_full_disk(self):
        self.home("OpenAI.Codex_1")
        self.deps.homes = places.homes(self.box)
        self.swap("SPARE", 1 << 60)
        self.assertEqual(prepare.adopt(self.deps.models, self.deps.other_models()), [])
        self.assertEqual(prepare.missing(self.deps.models, self.deps.other_models()), [])

    def test_no_error_is_shown_while_another_try_is_coming(self):
        def broken(language="auto"):
            raise OSError("busy")
        self.deps.recognizer = broken
        old, services.LOAD_RETRY_S = services.LOAD_RETRY_S, (0.05, 0.05)
        try:
            self.home("OpenAI.Codex_1")
            for homes, kind in (([], "missing"), (places.homes(self.box), "failed")):
                self.deps.homes, self.rec.events[:] = homes, []
                self.studio._start_engine()
                seen = set()
                while not self.studio.engine_ready.is_set():
                    seen.add(self.studio.engine_status()["state"])
                self.assertEqual(seen - {"error"}, {"loading"})
                self.assertTrue(wait(lambda: len([1 for k, _ in self.rec.events if k == "engine"]) == 2))
                self.assertEqual([p["state"] for k, p in self.rec.events if k == "engine"], ["loading", "error"])
                self.assertEqual(self.studio.engine_status()["kind"], kind)
        finally:
            services.LOAD_RETRY_S = old

    def test_settings_saved_inside_another_app_can_be_taken_over(self):
        self.assertIsNone(self.studio.setup_state()["other"])
        with self.assertRaises(services.StudioError):
            self.studio.take_over("3.4.0")
        folder = self.home("OpenAI.Codex_1", ())
        (folder / "settings.json").write_text(json.dumps(dict(terms="DeepSeek", autostart=True)), "utf-8")
        (folder / "Workflows").mkdir()
        (folder / "Workflows" / "新流程.md").write_text("# 新流程\n\n## 一\n\n写提纲\n", "utf-8")
        self.deps.homes = places.homes(self.box)
        self.assertEqual(self.studio.setup_state()["other"]["who"], "Codex")
        done = self.studio.take_over("3.4.0")
        self.assertEqual(self.studio.cfg["terms"], "DeepSeek")
        self.assertFalse(self.studio.cfg["autostart"])
        self.assertIn("新流程", [f["id"] for f in self.studio.steps.view()["flows"]])
        self.assertTrue((self.studio.root / "Backups" / done["backup"]).is_file())

    def test_autostart_set_by_the_installer_shows_up(self):
        self.studio.cfg["autostart"] = False
        self.deps.autostart = True
        self.assertTrue(self.studio.setup_state()["autostart"])
        self.assertTrue(self.studio.public_settings()["autostart"])

    def test_everything_moves_and_can_be_taken_back(self):
        s = self.studio
        s.set_setting("terms", "贝比特\nCodex")
        s.set_setting("knob_enter", False)
        s.cfg["device"] = "只有这台电脑有"
        wid = s.steps.create("我的流程")
        s.steps.save_card(wid, None, 0, "开场", "我的提示词")
        s.steps.assign("step_b", wid)
        for name, data in {"Beats/setup.json": b'{"kit": 1}', "Beats/samples.json": b'{"a1": {"name": "x", "ms": 5}}',
                           "Beats/a1.pcm": b"12", "Beats/songs.json": b'{"p": "C:/secret.mp3"}',
                           "Beats/Sessions/ab12/meta.json": b'{"name": "j"}', "Beats/Sessions/ab12/0.pcm": b"1234"}.items():
            path = s.root / name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(data)
        out = Path(s.export_all("9.9")["path"])
        with zipfile.ZipFile(out) as z:
            names, everything = z.namelist(), b"".join(z.read(n) for n in z.namelist())
        self.assertNotIn("Beats/songs.json", names)
        self.assertNotIn("只有这台电脑有".encode(), everything)

        other = self.make()        # the second computer
        self.addCleanup(lambda: None)
        other.set_setting("terms", "旧的")
        other.set_setting("knob_enter", True)
        other.cfg["device"] = "新电脑的麦克风"
        other.steps.create("我的流程")
        mine = other.steps.create("本来就有")
        done = other.import_all(out, "9.9")
        self.assertEqual((done["left"], other.cfg["terms"], other.cfg["knob_enter"], other.cfg["device"]),
                         (0, "贝比特\nCodex", False, "新电脑的麦克风"))
        self.assertEqual(other.steps.get(wid)["cards"][0]["text"], "我的提示词")
        self.assertEqual(other.steps.slot("step_b"), wid)
        self.assertEqual(other.steps.get(mine)["title"], "本来就有")
        self.assertEqual(other.beats.state()["setup"], {"kit": 1})
        self.assertEqual([x["id"] for x in other.sessions.list()], ["ab12"])
        other.import_all(other.root / "Backups" / done["backup"], "9.9")
        self.assertEqual(other.cfg["terms"], "旧的")
        s.close()
        self.studio = other
        for k, v in self.before.items():
            other.cfg[k] = v
        core.save(other.cfg)

    def bad(self, **files):
        path = self.box / "bad.zip"
        with zipfile.ZipFile(path, "w") as z:
            for name, data in ({"babeat.json": '{"format": 1}', "settings.json": "{}"} | files).items():
                if data is not None:
                    z.writestr(name, data)
        return path

    def test_strange_files_change_nothing(self):
        s = self.studio
        for files in ({"babeat.json": None}, {"babeat.json": '{"format": 2}'}, {"settings.json": "[]"}, {"settings.json": "{"},
                      {"../../x.txt": "x"}, {"Beats/../../x.pcm": "x"}, {"Workflows/../x.md": "x"}, {"run.exe": "x"},
                      {"Workflows/README.md": "x"}, {"Beats/setup.json": "{"}):
            with self.assertRaises(ValueError, msg=str(files)):
                s.import_all(self.bad(**files), "1")
        text = self.box / "t.zip"
        text.write_text("hello")
        with self.assertRaises(moving.MoveError):
            s.import_all(text, "1")
        self.assertFalse((s.root / "Backups").exists())

    def test_wrong_settings_are_left_out(self):
        good, left = moving.good_settings({"terms": "a", "knob_enter": "yes", "device": "x", "max_minutes": True, "ns": 1})
        self.assertEqual((good, left), ({"terms": "a", "ns": 1}, 3))

    def test_newer_version(self):
        self.deps.releases = [dict(tag_name="v0.4.53"), dict(tag_name="studio-v3.10.0"), dict(tag_name="studio-v3.9.1"),
                              dict(tag_name="studio-v4.0.0", draft=True)]
        self.assertEqual(self.studio.check_update("3.9.1"), dict(new=True, version="3.10.0"))
        self.assertFalse(self.studio.check_update("3.10.0")["new"])
        self.deps.releases = None
        with self.assertRaises(services.StudioError):
            self.studio.check_update("1")
        self.studio.open_downloads()
        self.assertTrue(self.deps.links[0].startswith("https://github.com/BabeaT/"))


class Names(unittest.TestCase):
    def test_either_name_of_the_virtual_sound_card(self):
        import mic_watch as mw
        for name in ("CABLE Input (VB-Audio Virtual Cable)", "Speakers (VB-Audio Virtual Cable)", "扬声器 (VB-Audio Virtual Cable)"):
            self.assertTrue(mw.is_cable(name), name)
            self.assertEqual(mw.output_name(name), "cable output (vb-audio virtual cable)")
        for name in ("CABLE In 16 Ch (VB-Audio Virtual Cable)", "Speakers (Realtek(R) Audio)", "Voicemeeter Input (VB-Audio Voicemeeter VAIO)"):
            self.assertFalse(mw.is_cable(name), name)

    def test_moved_settings_exist(self):
        self.assertEqual([k for k in moving.SETTINGS if k not in core.DEFAULTS], [])


if __name__ == "__main__":
    unittest.main()
