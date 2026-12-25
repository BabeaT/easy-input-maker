"""What the video says and does. One function per chapter; t is the player in film.py.

say() starts a line and returns at once, so the hands can move while the voice
talks; done() waits for the voice. listen() leaves the music alone for a while.
The second argument of say() is what the voice reads where that differs from
the subtitle. show() is the short text beside the keyboard picture.
"""

def way(t, n):
    """Choose a way like a person does: press the knob twice, then a key."""
    t.show("双击旋钮"); t.knob(); t.knob(); t.pause(.9); t.show(f"按键 {n}"); t.key(n); t.pause(.5)

def c01_start(t):
    t.title("怎么进去", "开始之前")
    t.say("打开 Studio，点顶上的「娱乐」。", "打开 Studio，点顶上的，娱乐。"); t.pause(1.8); t.play_mode(); t.done()
    t.say("八个键和旋钮，就从打字变成了玩音乐。切回「工作」，原来的键位会还给你。", "八个键和旋钮，就从打字变成了玩音乐。切回，工作，原来的键位会还给你。"); t.point('[data-mode=work]', 2.6); t.done()
    t.say("一共五种玩法。想换，就双击旋钮。八个键上会写出五种玩法，想玩哪个按哪个。"); t.pause(2.4); t.show("双击旋钮"); t.knob(); t.knob(); t.done()
    t.say("还有一件事先记住：想让所有声音停下，点红色的「全部停止」，或者按电脑键盘上的 Esc。", "还有一件事先记住：想让所有声音停下，点红色的，全部停止，或者按电脑键盘左上角的退出键。"); t.show("按键 1"); t.key(1); t.pause(.7); t.key(1); t.pause(2.4); t.show("全部停止，或者 Esc"); t.pause(.8); t.click('#beatStop'); t.done()
    t.say("没插键盘也能玩：电脑键盘的 1234 和 QWER 是八个键，左右方向键是转旋钮，空格是按旋钮。", "没插键盘也能玩。电脑键盘上的，一二三四，和下面那排字母，就是八个键。左右方向键是转旋钮，空格是按旋钮。"); t.show("1 2 3 4　Q W E R\n← → 转　空格 按"); t.done()

def c02_easy(t):
    t.way('easy'); t.title("简单玩法", "一个键，一段音乐")
    t.say("第一种，简单玩法。一个键就是一段现成的音乐。先按键 1，鼓马上响。"); t.pause(4.2); t.show("键 1：鼓"); t.key(1); t.done(); t.listen(2.5)
    t.say("再按键 2，加低音。它会等到下一小节才进来，所以什么时候按都不会乱。"); t.pause(.8); t.show("键 2：低音"); t.key(2); t.done(); t.listen(1.5)
    t.say("键 3 是和弦，键 6 是旋律。"); t.pause(.4); t.show("键 3：和弦"); t.key(3); t.pause(1.2); t.show("键 6：旋律"); t.key(6); t.done(); t.listen(6.5)
    t.say("不想要哪段，就再按一次，它在下一小节退出。"); t.pause(1.6); t.show("再按键 1：鼓退出"); t.key(1); t.done(); t.listen(2.6); t.show("键 1：鼓回来"); t.key(1); t.listen(2.5)
    t.say("下面有六种风格。点一下，正在放的几段全部换过去。"); t.pause(1.8); t.show("换风格"); t.click('[data-style=house]'); t.done(); t.listen(6)
    t.say("转旋钮加效果。往左转，声音像隔着一堵墙。"); t.pause(1.5); t.show("旋钮左转：变闷"); t.turn(-10, 1.6); t.done(); t.listen(.8)
    t.say("往右转，只剩清脆的高音。"); t.show("旋钮右转：变薄"); t.turn(20, 2.2); t.done(); t.listen(.6); t.turn(-10, .8)
    t.say("按一下旋钮，换下一种效果。"); t.show("按旋钮：换效果"); t.pause(.5); t.knob(); t.pause(.3); t.done(); t.show("回声"); t.turn(8, 1); t.listen(2); t.turn(-8, .7)
    t.say("玩够了，按住任意一个键，一秒钟，全部停下。"); t.pause(1.2); t.show("按住一秒：全停"); t.key(4, 1.25); t.done()

def c03_teach(t):
    t.way('teach'); t.title("跟我打", "哪个键亮，就按哪个")
    t.say("第二种，跟我打。哪个键亮，你就按哪个。你不按，它就一直等你。"); t.pause(3.6); t.lit(); t.pause(.5); t.lit(); t.done()
    t.say("按错了也没事，它会告诉你该按哪个。"); t.pause(.8); t.show("故意按错"); t.key(3); t.done(); t.show("亮哪个按哪个"); t.pause(.6)
    for _ in range(8): t.lit(); t.pause(.32)
    t.say("对完两遍，就可以跟音乐了。按一下旋钮，先听四下，再跟着打。"); t.pause(2.6); t.show("按旋钮：开始"); t.lesson("打中七成，就加快一档。一共三档：慢、中、原速。"); t.show("慢 → 中 → 原速"); t.done(); t.listen(1)
    t.say("一共九节课，转旋钮换课。"); t.pause(.8); t.show("转旋钮：换课"); t.turn(1, .1); t.pause(.8); t.turn(1, .1); t.done()
    t.say("学会了，点「变成循环」。它会放进五轨自己循环，你可以接着往上叠。", "学会了，点，变成循环。它会放进五轨自己循环，你可以接着往上叠。"); t.pause(1.2); t.show("变成循环"); t.click('#lessonKeep'); t.done(); t.listen(4)

def c04_deck(t):
    t.way('deck'); t.title("打碟", "放你自己的歌")
    t.say("第三种，打碟，放你自己的歌。点「加歌」，或者把歌直接拖进窗口。", "第三种，打碟，放你自己的歌。点，加歌，或者把歌直接拖进窗口。"); t.pause(3); t.show("加歌"); t.point('#dkAdd', 0); t.done(); t.songs(0, 1); t.ready()
    t.say("第一次放，它会花几秒，自己找出这首歌的拍子。"); t.done()
    t.say("按键 1 播放。红线是现在的位置，白线是每一小节的开头。"); t.pause(.5); t.show("键 1：播放"); t.key(1); t.pause(1); t.box('#deckView', 3.6); t.done(); t.listen(1.5)
    t.say("键 2，跳到高潮。"); t.pause(.4); t.show("键 2：跳到高潮"); t.key(2); t.done(); t.listen(3)
    t.say("按住键 2 再转旋钮，可以换成开头、起来，或者结尾。"); t.show("按住 2 ＋ 转旋钮"); t.hold(2); t.pause(.5); t.turn(-1, .1); t.pause(.9); t.turn(1, .1); t.pause(.5); t.free(2); t.done()
    t.say("键 3，循环。这一小节会一直重复。再按一次，继续往下放。"); t.pause(.5); t.show("键 3：循环"); t.key(3); t.done(); t.listen(1.5); t.key(3)
    t.say("键 4，切片。按住不放，声音会碎成一小段一小段。"); t.pause(1.2); t.show("按住键 4：切片"); t.hold(4); t.done(); t.show("按住 4 ＋ 转：更碎"); t.turn(1, .1); t.listen(1); t.turn(1, .1); t.listen(1); t.free(4); t.listen(.8)
    t.say("键 5，回声。按住就加，松手慢慢散掉。"); t.pause(1); t.show("按住键 5：回声"); t.hold(5); t.done(); t.free(5); t.listen(1.5)
    t.say("键 6，刹车，像用手按住唱片。再按一次，又转起来。"); t.pause(.8); t.show("键 6：刹车"); t.key(6); t.pause(2.2); t.show("再按：转起来"); t.key(6); t.done(); t.listen(1.5)
    t.say("键 7，搓碟。按住它，来回转旋钮。"); t.done(); t.show("按住 7 ＋ 来回转"); t.hold(7)
    for n in (4, -4, 3, -3, 5, -5, 3, -3): t.turn(n, .2)
    t.free(7); t.listen(1.2); t.say("松手以后，拍子不会乱。"); t.done()
    t.say("键 8，抽掉低音。按住，声音变薄；松手，低音砸回来。"); t.pause(1.6); t.show("按住键 8：抽低音"); t.hold(8); t.pause(2.6); t.show("松手"); t.free(8); t.done(); t.listen(1)
    t.show("键 2：回到高潮"); t.key(2); t.pause(.5); t.say("教你一招最常用的：低音抽掉，加上回声，然后一起松手。"); t.done(); t.show("按住 8，再按住 5"); t.hold(8); t.listen(2); t.hold(5); t.listen(1.8); t.show("一起松手！"); t.free(5); t.free(8); t.listen(3.5)
    t.say("要是觉得拍子没对上，就跟着歌，点八下「跟着点」。快慢差了一倍，点除以二，或者乘以二。", "要是觉得拍子没对上，就跟着歌，点八下，跟着点。快慢差了一倍，点除以二，或者乘以二。"); t.show("拍子不对时"); t.box('#dkTap', 3.8); t.box('#dkHalf', 3); t.done()
    t.say("下面这排是「气氛」，气笛、欢呼，随时可以来一下。", "下面这排是气氛，气笛、欢呼，随时可以来一下。"); t.pause(2.2); t.show("气氛"); t.click('[data-fun=airhorn]'); t.done(); t.listen(1.5)

def c05_mix(t):
    t.way('deck'); t.songs(0, 1); t.ready(); t.cue(2); t.title("接歌", "一首滑进下一首")
    t.say("放两首歌，还能接起来。歌单里点另一首，它就是下一首。"); t.pause(3); t.show("点另一首"); t.click('.song:nth-child(2) [data-song]'); t.done(); t.ready2()
    t.say("点「接过去」。八小节里，它会慢慢滑到下一首。拍子对好，低音也不打架。", "点，接过去。八小节里，它会慢慢滑到下一首。拍子对好，低音也不打架。"); t.pause(.7); t.show("接过去"); t.click('#dkGo'); t.done(); t.show("八小节，自己滑过去"); t.arrived(); t.show("接好了"); t.listen(3)
    t.say("想自己控制，按旋钮换到「接歌」，慢慢往右转。打开「自动接歌」，它会一首接一首地放。", "想自己控制，按旋钮换到，接歌，慢慢往右转。打开，自动接歌，它会一首接一首地放。"); t.pause(4.6); t.show("自动接歌"); t.box('#dkAuto', 3); t.done()
    t.say("两首歌速度差太多，拍子对不上，它就直接滑过去。"); t.done()

def c06_pads(t):
    t.way('pads'); t.title("鼓机", "八个键，八个鼓")
    t.say("第四种，鼓机。八个键是八个鼓，想怎么打就怎么打。"); t.done(); t.show("随便打"); t.pattern([(0, 5), (.5, 7), (1, 6), (1.5, 7), (1.75, 5), (2.5, 5), (2.5, 7), (3, 6), (3.5, 8), (4, 5), (4, 1), (4.5, 7), (5, 6), (5.5, 7), (5.75, 5), (6.5, 5), (7, 6), (7, 4), (7.5, 8)], 92)
    t.say("不知道打什么，就点「放一段节奏」，跟着它往上加。", "不知道打什么，就点，放一段节奏，跟着它往上加。"); t.pause(1.6); t.show("放一段节奏"); t.click('#beatDemo'); t.done(); t.listen(4); t.click('#beatDemo')
    t.say("在 SOUND 页换音色。一共六套，点一下就整套换掉。", "在音色页换声音。一共六套，点一下就整套换掉。"); t.pause(.6); t.show("SOUND 页：换音色"); t.click('#playTabs [data-b=sounds]'); t.pause(1.4); t.click('[data-kit=trap]'); t.done(); t.pattern([(0, 5), (.75, 5), (1, 6), (1.5, 7), (2, 5), (2, 7), (2.5, 5), (3, 6), (3.25, 7), (3.5, 7)], 84)
    t.say("每个键也能单独换声音、调音高，还可以放进你自己的录音。"); t.show("每个键单独改"); t.key(6); t.pause(.6); t.box('.lib', 3); t.done()
    t.click('#playTabs [data-b=pads]'); t.say("打的时候，按住一个键再转旋钮，是调它的音高。按住一个键再按旋钮，效果全关。"); t.pause(1.6); t.show("按住键 ＋ 转：音高"); t.hold(2); t.pause(.3); t.turn(4, .8); t.free(2); t.key(2); t.pause(.6); t.hold(2); t.turn(-4, .5); t.free(2); t.done()

def c07_tracks(t):
    t.tempo(92); t.way('tracks'); t.title("五轨", "录一段，叠一段")
    t.say("第五种，五轨。录一段，它自己循环，再一层一层往上叠。"); t.done()
    t.say("按键 1，开始录。八个键变回鼓，先数四下，然后你就打。"); t.pause(.6); t.show("键 1：录第一轨"); t.key(1)
    t.record([(0, 5), (.5, 7), (1, 6), (1.5, 7), (1.75, 5), (2.5, 5), (2.5, 7), (3, 6), (3.5, 7), (4, 5), (4.5, 7), (5, 6), (5.5, 7), (5.75, 5), (6.5, 5), (6.5, 7), (7, 6), (7.5, 8)], 8, "开始打！")
    t.say("打完按一下旋钮。看，它马上接上，自己循环了。"); t.done(); t.listen(1)
    t.say("再按键 2，录第二层。"); t.pause(.3); t.show("键 2：录第二轨"); t.key(2); t.done(); t.overdub([(0, 1), (1.5, 2), (2.5, 2), (4, 1), (5.5, 2), (6.5, 2)], 8); t.listen(5)
    t.say("录砸了，按键 6 撤销。再按一次，又回来了。"); t.pause(1); t.show("键 6：撤销"); t.key(6); t.pause(2.2); t.show("再按：回来"); t.key(6); t.done(); t.listen(1)
    t.say("按住轨道键再转旋钮，调这一轨的音量。按住轨道键再按旋钮，清空这一轨。"); t.pause(.5); t.show("按住 2 ＋ 转：音量"); t.hold(2); t.turn(-6, .9); t.pause(.3); t.turn(6, .9); t.free(2); t.show("按住 2 ＋ 按旋钮：清空"); t.done()
    t.say("键 7 是节拍器，键 8 是全停和全播。"); t.pause(2); t.show("键 8：全停 / 全播"); t.key(8); t.done(); t.pause(.6); t.key(8); t.listen(1.2)
    t.say("直接转旋钮，效果只加在粉色框的那一轨上。"); t.show("旋钮：只改这一轨"); t.key_select(0); t.turn(-9, 1.6); t.done(); t.listen(1.5); t.turn(9, .8); t.listen(1)

def c08_mouth(t):
    t.tempo(92); t.way('tracks'); t.title("录嘴", "用嘴打鼓，也能循环")
    t.say("不想打鼓，也可以用嘴。先戴上耳机，打开 MIC 页，点「打开麦克风」。", "不想打鼓，也可以用嘴。先戴上耳机，打开麦克风页，点，打开麦克风。"); t.pause(3); t.show("MIC 页"); t.click('#playTabs [data-b=mic]'); t.pause(1.4); t.show("打开麦克风"); t.click('#micGo'); t.done(); t.mic()
    t.say("第一次要对一下延迟。把耳机贴近麦克风，点「对一下」，它会响五声，自己算好。", "第一次要对一下延迟。把耳机贴近麦克风，点，对一下。它会响五声，自己算好。"); t.done(); t.show("对一下"); t.click('#micMeasure'); t.measured()
    t.say("然后按一个空的轨道键，数完拍就开口。"); t.pause(.8); t.show("键 1：开始录"); t.key(1); t.sing("演示用合成声音代替人声"); 
    t.say("录满自动接上，不用按任何键。"); t.done(); t.listen(2.5)
    t.say("录完的声音，一样能加效果。"); t.show("转旋钮加回声"); t.knob(); t.turn(7, 1.2); t.done(); t.listen(4)

def c09_together(t):
    t.way('deck'); t.songs(0); t.ready(); t.cue(1); t.title("合在一起玩", "歌、鼓、循环，一起响")
    t.say("最好玩的是，这些可以一起响。先放着一首歌，再双击旋钮，去五轨。"); t.pause(5); way(t, 5); t.done()
    t.say("按键 1 录一段鼓，它会自动跟上歌的小节。"); t.pause(.3); t.show("键 1：录"); t.key(1); t.record([(0, 5), (1, 8), (1.5, 7), (2, 5), (2.75, 7), (3, 8), (3.5, 7)], 4, "开始打！"); t.listen(5)
    t.say("听到喜欢的一小节，回到打碟，点「抓进五轨」，它就变成一条循环。", "听到喜欢的一小节，回到打碟，点，抓进五轨，它就变成一条循环。"); t.way('deck'); t.pause(3.2); t.show("抓进五轨"); t.click('#dkGrab'); t.done(); t.pause(.6)
    t.say("做好了，在 LOOP 页点「保存这一局」，下次打开还在。", "做好了，在循环页点，保存这一局，下次打开还在。"); t.way('tracks'); t.pause(.6); t.click('#playTabs [data-b=loop]'); t.pause(1.2); t.show("保存这一局"); t.click('#sessSave'); t.done()
    t.say("想发给朋友，就点「录现场」，存成一个音频文件。", "想发给朋友，就点，录现场，存成一个音频文件。"); t.show("录现场"); t.box('#outLive', 3.4); t.done(); t.listen(1.5)

CHAPTERS = [c01_start, c02_easy, c03_teach, c04_deck, c05_mix, c06_pads, c07_tracks, c08_mouth, c09_together]

# The first and the last picture are drawn, not filmed: (subtitle, what the voice reads).
OPEN = [("嗨，这是 BabeaT 娱乐模式的使用教程。", "嗨，这是娱乐模式的使用教程。"), ("八个键，一个旋钮，五种玩法。", ""), ("不会打鼓也没关系，第一种玩法，按下去就好听。", "")]
CLOSE = [("最后三个提醒。", ""), ("第一，用有线耳机或者电脑喇叭，蓝牙会慢半拍。", ""), ("第二，键盘要插着 USB。旋钮没反应，就先烧新固件，或者用鼠标转。", "第二，键盘要插着线。旋钮没反应，就先烧新固件，或者用鼠标转。"), ("第三，不知道怎么停，就点红色的「全部停止」。", "第三，不知道怎么停，就点红色的，全部停止。"), ("今天就先试这个：进简单玩法，按键 1、2、3、6，听四小节，再换一种风格。", "今天就先试这个：进简单玩法，按键一、二、三、六，听四小节，再换一种风格。"), ("玩得开心！", "")]
