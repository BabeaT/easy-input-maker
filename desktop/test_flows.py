import io
import json
import unittest

import flows


class FillerTests(unittest.TestCase):
    def test_strips_leading_interjections_and_tics(self):
        spoken = "嗯那个，大家好，今天我们来聊一下。呃，其实原因很简单，然后，说出来更自然。"
        self.assertEqual(flows.strip_fillers(spoken),
                         "大家好，今天我们来聊一下。其实原因很简单，说出来更自然。")

    def test_keeps_meaningful_words(self):
        self.assertEqual(flows.strip_fillers("那个人就是他。"), "那个人就是他。")
        self.assertEqual(flows.strip_fillers("好啊，没问题"), "好啊，没问题")

    def test_mark_fillers_runs_cover_whole_text(self):
        text = "嗯，大家好，那个，我们开始"
        runs = flows.mark_fillers(text)
        self.assertEqual("".join(s for s, _ in runs), text)
        self.assertIn(("嗯，", True), runs)
        self.assertIn(("那个，", True), runs)


class PromptTests(unittest.TestCase):
    def test_render_and_override(self):
        self.assertIn("口述", flows.render_prompt("bars", "你好"))
        self.assertTrue(flows.render_prompt("bars", "你好").endswith("你好"))
        self.assertEqual(flows.render_prompt("clean", "x", {"clean": "A{{voice}}B"}), "AxB")
        with self.assertRaises(ValueError):
            flows.render_prompt("clean", "x", {"clean": "no placeholder"})

    def test_edit_prompt_includes_selection(self):
        p = flows.render_prompt("edit", "改短一点", selection="原来的一段话")
        self.assertIn("改短一点", p)
        self.assertIn("原来的一段话", p)


def sse(*chunks):
    lines = [b": keep-alive\n"]
    for c in chunks:
        lines.append(b"data: " + json.dumps({"choices": [{"delta": {"content": c}}]}).encode() + b"\n")
        lines.append(b"\n")
    lines.append(b"data: [DONE]\n")
    return lines


class FakeResponse(io.BytesIO):
    def __enter__(self): return self
    def __exit__(self, *a): self.close()


class FakeOpener:
    def __init__(self, body):
        self.body, self.request = body, None
    def open(self, req, timeout):
        self.request = req
        return FakeResponse(self.body)


class StreamTests(unittest.TestCase):
    def test_parse_sse(self):
        self.assertEqual(list(flows.parse_sse(sse("大家", "好"))), ["大家", "好"])
        self.assertEqual(list(flows.parse_sse([b"data: {broken\n", b"data: [DONE]\n", b"data: x\n"])), [])

    def test_stream_chat_collects_and_reports_progress(self):
        opener = FakeOpener(b"".join(sse("大家", "好，", "今天")))
        seen = []
        out = flows.stream_chat("https://api.deepseek.com/chat/completions", "k", "deepseek-chat",
                                "p", on_delta=seen.append, opener=opener)
        self.assertEqual(out, "大家好，今天")
        self.assertEqual(seen[-1], "大家好，今天")
        body = json.loads(opener.request.data)
        self.assertTrue(body["stream"])
        self.assertEqual(body["model"], "deepseek-chat")
        self.assertEqual(opener.request.get_header("Authorization"), "Bearer k")

    def test_empty_stream_raises(self):
        with self.assertRaises(ValueError):
            flows.stream_chat("u", "k", "m", "p", opener=FakeOpener(b"data: [DONE]\n"))


if __name__ == "__main__":
    unittest.main()
