import unittest
import tempfile
from pathlib import Path
from unittest.mock import patch
import numpy as np
import voice_core as core
from recognizer import FINAL, Recognizer, read_pcm
import client


class Tests(unittest.TestCase):
    def test_partial_models(self):
        import recognizer
        sample = read_pcm(next(FINAL.rglob("zh.wav")))
        for stage in ("load_live","load_final"):
            with patch.object(Recognizer,stage,side_effect=PermissionError()):
                engine = Recognizer()
                self.assertIn("无读取权限",engine.notice)
                self.assertTrue(core.transcribe(engine,[sample],lambda _:None))
        with patch.object(recognizer,"_load",side_effect=RuntimeError("private")):
            with self.assertRaises(recognizer.ModelError) as caught:
                Recognizer()
            self.assertIn("实时预览",str(caught.exception))
            self.assertIn("整句识别",str(caught.exception))
            self.assertNotIn("private",str(caught.exception))

    def test_dictionary(self):
        self.assertEqual(core.correct("人工智能", "人工=>A\n人工智能=>AI\nAI=>B"), "AI")
        with self.assertRaises(ValueError):
            core.correct("x", "bad")

    def test_endpoint(self):
        for bad in ("http://a/chat/completions", "https://u:p@a/chat/completions", "https://a/chat/completions?k=x"):
            with self.assertRaises(ValueError):
                core.endpoint(bad)

    def test_settings(self):
        with tempfile.TemporaryDirectory() as temp, patch.object(core, "DATA", Path(temp)):
            core.save(core.DEFAULTS | {"secret":"not-for-disk"})
            self.assertEqual(core.settings(), core.DEFAULTS)

    def test_keys(self):
        root = client.tk.Tk()
        root.withdraw()
        try:
            with patch.object(core, "settings", return_value=dict(core.DEFAULTS, device="Babea Voice · 蓝牙键盘麦克风")):
                app = client.Client(root)
            self.assertIn("BabeaT Studio",root.title())
            self.assertEqual(app.source.get(),"BabeaT Studio · 蓝牙键盘麦克风")
            tabs = next(w for w in root.winfo_children() if isinstance(w,client.ttk.Notebook))
            self.assertEqual(len(app.bindings),8)
            for i,key in enumerate(app.key_cells):
                key.invoke()
                self.assertEqual(app.selected_key,i)
                self.assertIn(f"KEY{i+1}",app.key_selection.get())
                self.assertTrue(app.sync_button.instate(("disabled",)))
            for var in app.bindings:
                var.set("翻译")
            for i in range(8):
                app.mode.set("润色")
                app.simulate(i,tabs)
                self.assertEqual(app.mode.get(),"翻译")
            app.raw.insert("1.0","local")
            app.send()
            self.assertEqual(app.raw.get("1.0","end-1c"),"local")
        finally:
            root.destroy()

    def test_sessions(self):
        class Fake:
            def create_stream(self): return object()
            def preview(self,stream,chunk): return "preview"
            def sentence(self,audio): return "ok"
        engine=Fake()
        engine.live=engine
        for _ in range(100):
            self.assertEqual(core.transcribe(engine,[np.ones(1600)],lambda x:None),"ok")
        self.assertEqual(core.transcribe(engine,[],lambda x:None),"")

    def test_real_audio(self):
        engine = Recognizer()
        for name in ("zh.wav","en.wav"):
            pcm=read_pcm(next(FINAL.rglob(name)))
            previews=[]
            result=core.transcribe(engine,(pcm[i:i+1600] for i in range(0,len(pcm),1600)),previews.append)
            self.assertTrue(any(previews))
            self.assertTrue(result)


if __name__ == "__main__":
    unittest.main()
