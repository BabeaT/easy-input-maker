# T09 · Host Action v1 软件侧总验收

- **背景**：局部测试通过不等于完整固件可构建。
- **目标**：重新配置、发现并运行全部宿主测试，再用项目锁定的 ESP-IDF 5.5.5 完成 `v2`／`esp32s3` 默认构建。
- **输入**：T03、T04、T06、T08 的当前工作区和测试清单。
- **产出路径**：被忽略的 `build-host/`、`build-*/` 以及公开的脱敏验证记录。
- **验收标准**：发现数等于执行数等于通过数，0 失败；默认构建成功并记录镜像与分区余量；清楚区分逻辑通过、构建通过和尚未烧录／真机验证。
- **本次发现与执行**：重新运行 `cmake -S host_test -B build-host -DCMAKE_BUILD_TYPE=Debug`、`cmake --build build-host`、`ctest --test-dir build-host -N`、`ctest --test-dir build-host --output-on-failure`。CTest 发现 57、执行 57、通过 57、失败 0；与此前 57 项记录的数量一致，当前清单无名称增删。本轮没有代码修复。
- **当前 CTest 清单**（按本次 `ctest -N` 顺序）：

```text
 1 board_pins_tests
 2 board_pins_v2_tests
 3 audio_io_arbiter_tests
 4 audio_control_wire_tests
 5 audio_packet_wire_tests
 6 audio_session_tests
 7 agent_status_tests
 8 awake_wait_planner_tests
 9 boot_led_sequence_tests
10 cold_boot_feedback_tests
11 battery_estimator_tests
12 ble_advertising_state_tests
13 ble_connection_profile_tests
14 ble_management_gate_tests
15 ble_input_scheduler_tests
16 ble_fixed_text_stream_tests
17 ble_owner_recovery_tests
18 ble_persistence_policy_tests
19 ble_status_wire_tests
20 config_payload_tests
21 config_receiver_tests
22 config_state_tests
23 config_status_tests
24 debounce_tests
25 diagnostic_command_tests
26 encoder_tests
27 encoder_press_gesture_tests
28 firmware_source_contract_tests
29 held_keyboard_state_tests
30 hid_report_queue_tests
31 hid_keycode_tests
32 input_feedback_tests
33 input_test_tests
34 speaker_assets_wifi_policy_tests
35 ima_adpcm_decoder_tests
36 sound_asset_store_tests
37 sound_asset_reader_tests
38 speaker_assets_store_executor_tests
39 speaker_assets_flash_runner_tests
40 speaker_assets_protocol_tests
41 speaker_assets_wifi_wire_tests
42 speaker_assets_session_tests
43 speaker_assets_runtime_tests
44 gatt_status_snapshot_tests
45 keyboard_snapshot_delivery_tests
46 keymap_tests
47 platform_selection_tests
48 peripheral_power_lease_tests
49 power_cycle_tests
50 power_policy_tests
51 speaker_audio_contract_tests
52 speaker_probe_status_tests
53 speaker_playback_tests
54 speaker_service_startup_tests
55 status_hid_protocol_tests
56 transport_routing_tests
57 usb_hid_endpoint_arbiter_tests
```

- **关键覆盖证据**：`keymap_tests` 检查 `0x11`／`0x05`／`0/1/36`、无前缀 UUID、归零余量、按下／松开及 `0x04` 区分；`config_payload_tests` 检查规范 UUID、拒绝非规范值、KEY1—KEY8 的完整配置与动作，以及旧动作回归；`transport_routing_tests` 检查 Host Action 沿用 USB 优先路由，`firmware_source_contract_tests` 进一步核对固件分发与 USB／BLE 共用编码及单通道分支；`config_status_tests` 检查各能力状态的布尔声明和 BLE 最终 UTF-8 字节上限。
- **工程与环境**：`CMakeLists.txt` 强制 ESP-IDF `v5.5.5`、板型 `v2`、目标 `esp32s3`；`sdkconfig.defaults` 同样声明 `esp32s3`。实际 `idf.py --version` 为 `ESP-IDF v5.5.5`，构建元数据目标为 `esp32s3`；工具为 CMake 3.30.2、Ninja 1.12.1、Xtensa GCC 14.2.0、Python 3.13.7。使用已安装的匹配环境执行默认 `idf.py build` 成功。
- **构建产物与预算**：忽略目录 `build/` 中 `easy_input_keyboard.bin` 为 1,640,736 字节、`easy_input_keyboard.elf` 为 21,309,360 字节、`bootloader/bootloader.bin` 为 20,832 字节、`partition_table/partition-table.bin` 为 3,072 字节。factory app 分区 3,145,728 字节，镜像余量 1,504,992 字节（`0x16f6e0`，构建检查报 48%）；bootloader 余量 `0x2ea0` 字节（36%）。本次增量构建输出无 warning/error 行，构建成功；原始日志仅在被忽略的 `build/` 内。
- **环境问题与处理**：技能包装器在此机把命令名 `idf.py` 解析到同名可执行文件并误交 Python 解释，最初的版本探测产生语法错误。改为在已登记的同一 ESP-IDF 环境中调用安装内 `tools/idf.py`，真实版本探测、目标核对和构建均成功；未修改工程或技能源码。
- **证据边界**：宿主测试证明所测纯逻辑和源码合同通过；ESP-IDF 构建证明当前工程可生成目标固件镜像。没有烧录、运行 App、执行实板 USB／BLE 或观察真实功能，不能据此宣称硬件功能通过。
- **状态**：软件侧总验收完成；实板验证未执行
