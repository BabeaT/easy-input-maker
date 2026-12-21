# BabeaT Studio

Windows 本地听写、八键配置、USB／BLE 麦克风与会议音频转发实验客户端。界面版本 1.1。研发状态与已知故障见根目录 HANDOFF.md。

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
