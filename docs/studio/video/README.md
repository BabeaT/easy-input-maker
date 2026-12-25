# 视频教程是怎么做的

视频完全由这里的代码生成：没有录屏软件，没有剪辑软件，也没有真人配音。改一句话或一个按键，重新跑一遍就行。

| 文件 | 做什么 |
|---|---|
| `story.py` | 脚本。每句旁白和它对应的按键写在一起 |
| `songs.js` | 用 Studio 自己的乐句拼出两首示例歌，不用别人的音乐 |
| `voice.py` | 用 [edge-tts](https://github.com/rany2/edge-tts)（开源、免费、不用密钥）念旁白，音色是微软在线语音的晓晓。只上传旁白文字 |
| `film.py` | 不开屏幕地运行真正的 Studio，照脚本按键，录下画面、声音和手的动作 |
| `compose.py` | 画上键盘、字幕和标题，混好配音和音乐，渲染成视频 |

图文教程 `../06-使用教程.html` 由 `../tutorial/build.py` 生成，截图取自同一次录制。

## 重新生成

准备一个工作目录 `WORK`，里面建 `songs`、`voice`、`fonts`。`fonts` 放 Noto Sans SC 的 Regular、Bold 和霞鹜文楷屏幕版（都是 OFL）。需要 ffmpeg、Node，以及客户端的 Python 环境；配音要联网，先 `pip install edge-tts`。

```bash
node songs.js WORK/songs
python voice.py WORK/voice                 # 念过的句子会跳过，只补改动的
for c in c01 c02 c03 c04 c05 c06 c07 c08 c09; do python film.py $c WORK; done
for p in open c01 c02 c03 c04 c05 c06 c07 c08 c09 close; do python compose.py WORK part $p; done
python compose.py WORK join ../../../output/BabeaT-娱乐模式视频教程.mp4
python ../tutorial/build.py WORK
```

录制时电脑别太忙，否则音频时钟会落后，程序会提示重录。成品在 `output`，不进版本库。

## 视频里哪些是假的

- 键盘是画出来的，按键由脚本发出，没有接真键盘。
- 「录嘴」用合成声音代替人声，延迟也是模拟的。
- 其余画面和声音都是 Studio 当场产生的。
