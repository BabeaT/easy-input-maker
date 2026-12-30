# BabeaT Studio

![BabeaT Studio](ui/brand/studio.png)

到 [GitHub Releases](https://github.com/BabeaT/easy-input-maker/releases) 下载安装包，双击安装。第一次打开会进入 RULES 的「装机」页，按提示下载模型、安装虚拟声卡；已有完整模型会沿用。也可以下载便携包，解压后启动 BabeaTStudio.exe。键盘固件和客户端分开更新。

从源码打包，在 Python 环境安装 requirements.txt 和 PyInstaller 6.22.3，再运行 build-windows.ps1。产物在仓库根目录的 build-studio。装了 Inno Setup 6 时会同时生成安装程序（installer.iss，按用户安装，不需要管理员权限，卸载不删数据）。备份、录音、密钥和模型权重均在本机数据目录管理。

Windows 本地 AI 语音输入法、八键配置、USB／BLE 麦克风与会议音频转发实验客户端。研发状态与已知故障见根目录 HANDOFF.md。

## Studio 2（studio_app.py，默认启动）

托盘常驻的语音输入：按住键盘 KEY1 说话，松开后文字进入光标所在窗口；点按一次可连续口述，再按一次结束，Esc 作废。主窗口是 BLACKBOOK 风格的本子（TODAY / TAPES / FLOW / PADS / WORDS / LIVE / RULES）。

- 触发：系统键盘钩子接管右 Win（出厂 KEY1）、右 Alt（出厂 KEY3 与电脑键盘）以及 F13–F24（新固件同步后的 PAD 和旋钮）。被接管的键不会传给其他程序。可在 RULES 页改。
- 识别：启动时后台并行加载并预热本地模型；按下即开始收音，模型未就绪时音频先缓存。长口述在停顿处断句，边说边识别（segmenter.py）。字取自整句模型，标点和大小写取自实时模型（marks.py）。
- 麦克风：键盘 USB → 键盘蓝牙 → Windows 默认麦克风。插拔 USB 后在后台更新设备列表，开始录音时不查。蓝牙连接常驻，中断后接着录（ble_link.py）；断了而 USB 插着时改走 USB。录音条下面写明走的是哪一路。
- 打开：先出启动画面，页面画好后再显示窗口，然后加载识别模型。开机自启时先加载模型，空闲后在后台备好窗口，点托盘立刻显示；关窗只是隐藏。空闲内存不足 1.5 GB 时不预备，关窗 60 秒后释放。各步用时记在日志的 `startup` 行，`window visible` 是从点击到画面出现。
- 单实例：再次双击只叫出已经在运行的窗口；如果后台是旧版，会问要不要换成这一版（wake.py）。
- 按键监听在单独的小进程里（keyhelper.py），主程序忙的时候不会拖慢电脑上的打字；它退出会自动重启，起不来就退回主程序内监听。
- 模型位置：先找正常目录，再找其他位置，包括商店应用的私人文件夹（从 Codex、商店版 Python 里启动或下载时会写到那里）；找到就先用，再复制回正常目录（places.py、prepare.py）。
- 旋钮（PADS 里选「听写旋钮」，需要新固件）：录音时按下暂停、转动换笔法；上屏后 1 分钟内转动换另一版；其他时候按下是回车（RULES 可关），转动照常滚动。
- 流程：一组按顺序用的提示词。按一下流程键贴出当前一步，下次自动到下一步；按住转旋钮选步骤，松手贴出；按住时按旋钮换流程；Esc 取消；不会自动发送。键在 PADS 里配（默认 F21，另有两个可固定流程的 F22、F24）。在 FLOW 页的「流程」里编辑，或让 AI 直接改 Markdown 文件：格式、命令和规则见 workflow_templates/README.md（workflows.py）。使用者的流程在本机 `Workflows`，每个版本都留底；仓库里只有自带的初始版。
- 词库：WORDS 里的专有名词按读音和写法在本机纠正；使用 AI 笔法时，最多 80 个词会随提示词发给接口。
- 笔法：RAW 和 30 字以内的 CLEAN 在本地处理；其余 CLEAN / BARS / REMIX / DM / AI 改选中走用户自带的 OpenAI 兼容接口（默认 DeepSeek），流式返回，8 秒没有新内容或按 Esc 时退回原话。改选中失败时不动原文。密钥只存在 Windows 凭据管理器。
- 上屏：剪贴板粘贴后还原原剪贴板，并标记不进入 Win+V 历史；目标窗口变化或以管理员身份运行时只复制不粘贴。终端用 Shift+Insert，换行改成空格。每个软件可以单独设笔法和上屏方式。
- 记录：文字长期保存在本机 SQLite；录音边录边写盘，保留 24 小时后自动删除；意外退出后下次启动会找回。可按天导出 Markdown / Word。
- 会议：会议转发与听写共用一路采集；听写期间会议端自动送静音（可关），F17 / PAD 8 切换会议静音。会议有单独的降噪和增益设置，开会时不播放提示音。
- 自动接通：有软件从 CABLE Output 取声音时自动开播，停用约 10 秒后停；手动关掉后这一次不再自动打开；键盘没连上时每 6 秒再试（mic_watch.py，只查音频会话状态）。LIVE 页可以关。
- 装机（RULES 页，prepare.py）：检查模型、虚拟声卡、键盘和开机启动，缺什么在旁边装。模型断点续传并核对 SHA-256；VB-CABLE 从作者官网下载，核对签名后打开它自己的安装程序。
- 换电脑（moving.py）：导出一个 zip，含设置、词库、流程、娱乐模式和键盘声音；不含密钥、录音、文字记录和本机设备。导入前先核对整个文件并备份现状。
- 发布：改 studio_app.py 里的 `VERSION` 并推到 `studio/p0-closed-loop`，CI 全部通过后会打包、试装、试启动，再发布到 Releases；同一版本号只发一次。软件里的「检查更新」只在点击时查询。
- 状态：键盘灯显示录音、改稿、完成、出错；顶栏和托盘显示键盘电量，低于 15% 提醒一次。
- 休眠：PADS 里选多久没用就休眠（5、15、30 分钟，1、2 小时，不休眠），随 SYNC 写入，需要新固件。
- 键盘的声音：PADS 的「声音」里给开机、八个键和旋钮选 MP3 / WAV / OGG / FLAC，剪一段（开机最多 8 秒，其余 2 秒），经 USB 写入（sound_kit.py）。每次写入替换整套；键盘里的声音读不出来，所选片段留在本机 `Sounds/Keyboard`。开机声不需要新固件，按键和旋钮的声音需要。
- 娱乐模式：顶栏切换「工作 / 娱乐」，双击旋钮再按一个键换玩法。五种玩法：简单玩法（ui/grooves.js 的乐句）、跟我打（同一文件的谱子）、打碟（ui/deck.js 播放与找拍，ui/ways-deck.js 界面）、鼓机（ui/beats.js，ui/sounds.js 合成音色）、五轨循环（ui/looper.js，可录麦克风）。进入时借用键盘键位，退出时还原（beats.py、services.py）；旋钮需要新固件，八键不需要。设置、歌单、存下的局和自选音频在本机 `Beats`，歌曲文件只记位置。用法见 docs/studio/06-使用教程.html，规则见 docs/studio/05-娱乐模式3.0.md 和 04-鼓机与效果器方案.md。
- 日志：`%LOCALAPPDATA%\BabeaVoice\logs\studio.log`，只记录代码位置，不记录用户文本。托盘或 RULES 页的「导出排查日志」把它和键盘自己的连接记录（link_trace.py，需要 USB 和 0.4.55 固件）合成一个文本文件。

安装：在 `setup.ps1`、`setup-models.ps1` 之后运行 `setup-fonts.ps1` 下载界面字体（OFL / Apache 2.0，不入库）。测试步骤见 `docs/studio/03-第二轮回家测试清单.md`。旧版 Tkinter 界面仍可用 `.venv/Scripts/python.exe client.py` 启动。

纯逻辑测试可在任意系统运行：

```powershell
& .venv/Scripts/python.exe -m unittest test_segmenter test_marks test_machine test_flows test_history test_padmap test_services test_studio_extra test_ble_link test_sound_kit test_beats test_link_tools test_workflows test_mic_watch test_new_computer test_keyhelper
node test_sounds.js; node test_looper.js   # 合成音色与循环录音，需要 Node
```

## 新电脑安装

安装 Python 3.13 x64，在本目录运行 PowerShell。

```powershell
.\setup.ps1
.\setup-models.ps1
& .venv/Scripts/python.exe client.py
```

之后可以双击生成的 BabeaT Studio.lnk。启动不会自动录音。现有配置继续保存在 LOCALAPPDATA/BabeaVoice，密钥在 Windows 凭据管理器中。换电脑需要重新填写自己的密钥。本地听写不需要 API key。

模型为 sherpa-onnx 的 SenseVoice 整句识别与 Zipformer 流式预览。下载后应直接有对应模型目录，内含 tokens.txt 与 ONNX 文件。下载脚本尚未在新电脑执行，若链接失效，在官方 sherpa-onnx Releases 中按 recognizer.py 的完整模型名称查找。不要提交权重或本机数据。

## 会议输入

从 VB-Audio 官网获取 VB-CABLE，验签后以管理员安装。按安装器要求重启。确认系统默认播放与通话输出仍是原音箱。不要把 CABLE Input 设为系统默认音箱。

客户端选择 USB 麦克风或 BabeaT Studio 蓝牙键盘麦克风，选择 CABLE Input，开启会议转发。在腾讯会议中只把麦克风设为 CABLE Output，扬声器保持原设置。转发需要客户端持续运行，停止或退出后虚拟输入没有人声。无需云端识别即可会议收音。

检测时先等 BabeaT Studio 显示「正在向虚拟声卡转发」，再在腾讯会议点「检测麦克风」并讲话。USB 路径已证实腾讯会议能在检测中打开虚拟麦克风并收到信号。腾讯会议的检测可能回放声音。日常使用可直接在腾讯会议选择 EasyInput AI Microphone 使用 USB 原始收音。

无线模式需要本分支固件与唯一已配对 EasyInput AI，要求加密、MTU 至少 92。Windows 优先读取缓存服务，缺少服务或特征时重新查询。已有实测成功，也有长时间中断与启动失败记录，尚未达到稳定发布标准。

## 验证

安装 MinGW g++ 后，在本目录构建跨端协议探针。

```powershell
g++ -std=c++17 -I../components/keyboard/include voice_probe.cpp -o .venv/voice_probe.exe
g++ -std=c++17 -I../components/keyboard/include protocol_probe.cpp ../components/keyboard/src/config_receiver.cpp ../components/keyboard/src/config_payload.cpp ../components/keyboard/src/keymap.cpp -o .venv/protocol_probe.exe
& .venv/Scripts/python.exe -m unittest test_client test_integration test_wireless
```

`build-sound-probe.sh`（在 Git Bash 里运行）把固件的声音存储代码编译成一个模拟键盘，`test_sound_kit` 用它检查写入、丢包、拔线和取消。没有编译时这部分测试会跳过。

`test_window.py` 用真实的网页引擎检查窗口的打开、隐藏、崩溃恢复和退出，要单独运行：`python test_window.py`。

长时间收音用 `soak_test.py` 检查，只输出计数。`test_windows` 检查 Windows 接口，不需要麦克风和键盘。

测试使用模型内附样例，实际麦克风和会议端仍需单独验证。备份校验测试单独运行，使用 ESP-IDF 的 Python 执行 test_backup.py 并传入 IDF 根目录。backup_flash.py 是人工确认下载模式与完整身份后的只读备份工具，禁止自动用于正常运行的设备。

## 许可和数据

保留根目录 LICENSE、THIRD_PARTY_NOTICES.md 与所有第三方许可证。第三方 Python 包、模型、驱动各遵循自身许可。仓库不附带虚拟声卡驱动、模型、原厂整片备份、账户信息、私有录音或 API key。
