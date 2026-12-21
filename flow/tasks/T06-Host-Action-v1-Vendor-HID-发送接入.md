# T06 · Host Action v1 Vendor HID 发送接入

- **背景**：T03 的共享编码需要接入现有 App Command 发送路径，不能在 USB 与 BLE 各写一套协议。
- **目标**：USB／BLE 复用同一编码结果，并沿用现有单通道选择和连接 owner／epoch 保护。
- **输入**：T02 固定 wire 合同、T03 共享编码、现有 Vendor HID App Command 路径。
- **产出路径**：必要的最小平台适配与宿主源码合同测试。
- **验收标准**：Report ID、kind、单 chunk 和 36 字节数据不变；状态 kind 继续为 `0x04`；USB 优先否则 BLE且不双发；不改 HID 描述符、BLE GATT 或设备身份。
- **状态**：源码接入与宿主测试完成；ESP-IDF 构建和实板发送仍未验证。

## 2026-10-03 · 本节点结果

- 调用链：`parse_config_payload` 将完整 `host_action:<UUID>` 保存到 Keymap；`event_for_action` 在按下产生 Host Action 事件、松开不产生事件；`dispatch_firmware_event` 沿用 `route_for_firmware_event` 的 USB 优先选择。有有效 USB endpoint epoch 时只调用 USB 并返回，入队失败也不转送 BLE；无 USB owner 时才调用 BLE。
- USB：`UsbHidTransport::send_firmware_event_for_epoch` 调用 `send_host_action_command`；后者只调用共享 `encode_host_action_v1`，把完整 63 字节报告在当前 endpoint epoch 锁内放入既有 App Command FIFO，并保留两槽释放预留；既有 `try_send_app_command_report` 负责实际提交。
- BLE：`BleHidTransport::send_firmware_event_for_owner` 调用同一共享编码，把完整 63 字节报告交给既有 `send_input_report`；原有连接 owner 校验、`AppCommand` 队列类别与发送调度继续生效。
- 固定字段：Report ID `0x11`；payload kind `0x05`、chunk `0/1`、data length `36`；`[4..39]` 为无前缀 UUID ASCII，`[40..62]` 为零。`0x04` 仍属于状态响应。两侧调用同一编码函数，不各自拼装 Host Action 头字段。
- 修改位置：`main/app_main.cpp`、`main/platform/usb_hid.h`、`main/platform/usb_hid.cpp`、`main/platform/ble_hid.cpp`；证据在 `host_test/firmware_source_contract_tests.cpp`、`host_test/transport_routing_tests.cpp`，并复用 T03 的 `host_test/keymap_tests.cpp` 编码测试。
- 验证：新源码合同测试先因发送分支缺失而失败；接入后定向宿主测试 5/5、全部宿主测试 57/57 通过。宿主测试可验证纯逻辑与静态调用关系，不能证明平台文件已经由 ESP-IDF 编译或真机实际送达。
- 未验证：ESP-IDF 默认构建、USB／BLE 实际通知、双连接真机行为、能力声明、BLE 状态 512 字节预算、烧录及实板功能。未改 HID／GATT 描述符、设备身份、硬件或分区；未增加能力声明。
