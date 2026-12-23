# BabeaT Studio

![BabeaT Studio](ui/brand/studio.png)

Windows x64 便携包解压后启动 BabeaTStudio.exe。首次使用运行包内的 setup-models.ps1 准备本地模型，已有完整模型可继续沿用。键盘固件和客户端分开更新。

从源码打包，在 Python 环境安装 requirements.txt 和 PyInstaller 6.22.3，再运行 build-windows.ps1。产物在仓库根目录的 build-studio。备份、录音、密钥和模型权重均在本机数据目录管理。

Windows 本地 AI 语音输入法、八键配置、USB／BLE 麦克风与会议音频转发实验客户端。研发状态与已知故障见根目录 HANDOFF.md。

## Studio 2（studio_app.py，默认启动）

托盘常驻的语音输入：按住键盘 KEY1 说话，松开后文字进入光标所在窗口；点按一次可连续口述，再按一次结束，Esc 作废。主窗口是 BLACKBOOK 风格的本子（TODAY / TAPES / FLOW / PADS / WORDS / LIVE / RULES）。

- 触发：系统键盘钩子接管右 Win（出厂 KEY1）、右 Alt（出厂 KEY3 与电脑键盘）以及 F13–F17（新固件同步后的 PAD）。被接管的键不会传给其他程序。可在 RULES 页改。
- 识别：启动时后台并行加载并预热本地模型；按下即开始收音，模型未就绪时音频先缓存。
- 笔法：RAW 本地去口头禅；CLEAN / BARS / REMIX / DM / AI 改选中走用户自带的 OpenAI 兼容接口（默认 DeepSeek），流式返回，20 秒无结果退回原话。密钥只存在 Windows 凭据管理器。
- 上屏：剪贴板粘贴后还原原剪贴板，并标记不进入 Win+V 历史；目标窗口变化时只复制不粘贴。
- 记录：文字长期保存在本机 SQLite；录音保留 24 小时后自动删除。
- 会议：会议转发与听写共用一路采集；听写期间会议端自动送静音（可关），F17 / PAD 8 切换会议静音。
- 日志：`%LOCALAPPDATA%\BabeaVoice\logs\studio.log`，只记录代码位置，不记录用户文本。

安装：在 `setup.ps1`、`setup-models.ps1` 之后运行 `setup-fonts.ps1` 下载界面字体（OFL / Apache 2.0，不入库）。回家测试步骤见 `docs/studio/02-P0-回家测试清单.md`。旧版 Tkinter 界面仍可用 `.venv/Scripts/python.exe client.py` 启动。

纯逻辑测试可在任意系统运行：

```powershell
& .venv/Scripts/python.exe -m unittest test_machine test_flows test_history test_padmap test_services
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

测试使用模型内附样例，实际麦克风和会议端仍需单独验证。备份校验测试单独运行，使用 ESP-IDF 的 Python 执行 test_backup.py 并传入 IDF 根目录。backup_flash.py 是人工确认下载模式与完整身份后的只读备份工具，禁止自动用于正常运行的设备。

## 许可和数据

保留根目录 LICENSE、THIRD_PARTY_NOTICES.md 与所有第三方许可证。第三方 Python 包、模型、驱动各遵循自身许可。仓库不附带虚拟声卡驱动、模型、原厂整片备份、账户信息、私有录音或 API key。
