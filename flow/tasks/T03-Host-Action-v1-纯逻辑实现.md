# T03 · Host Action v1 纯逻辑实现

- **背景**：T02 已冻结协议；当前 starter 尚未实现 Host Action。
- **目标**：先用宿主测试固定规范小写 UUID 校验、完整配置值解析、Keymap 按下／松开语义和共享报告编码，再做最小纯逻辑实现。
- **输入**：`flow/tasks/T02-Host-Action-v1-固定兼容协议.md`、现有配置／Keymap／App Command 容器。
- **产出路径**：由学员根据现有分层选择 `components/keyboard/` 与 `host_test/` 中的最小文件范围。
- **验收标准**：合法 UUID 接受；大写、长度、连字符或字符错误 fail closed；不增加 version／nil 限制；按下一个事件、松开无事件；固定 wire 字段通过测试；本节点不接 USB／BLE。
- **状态**：纯逻辑已完成；USB／BLE 接入、能力声明和设备验证仍属后续节点。

## 2026-10-03 · 本节点结果

- 配置解析接受完整 `host_action:<canonical-lowercase-uuid>`，Keymap 与 `ConfigState` 保存原值；大小写、长度、连字符和字符错误返回 `UnknownAction`，既有有效状态不被无效配置覆盖。nil UUID 仅作为格式合法的宿主测试样本。
- Keymap 按下生成一个 Host Action 事件，松开不生成；共享编码在既有 63 字节 App Command 容器中固定 Report ID `0x11`、kind `0x05`、chunk `0/1`、长度 `36`，线上只放 UUID，余量归零；kind `0x04` 继续归状态响应所有。
- 代码与测试：`components/keyboard/include/keyboard/host_action_protocol.h`、`components/keyboard/include/keyboard/keymap.h`、`components/keyboard/src/config_payload.cpp`、`components/keyboard/src/keymap.cpp`、`host_test/config_payload_tests.cpp`、`host_test/keymap_tests.cpp`、`host_test/firmware_source_contract_tests.cpp`。最后一个文件同时将 Ogg 测试素材按二进制读取，使 Windows 宿主测试不受文本模式的 `0x1A` 截断影响。
- 验证：新增测试先因缺少动作和编码头文件而编译失败；实现后 `config_payload_tests`、`keymap_tests`、`firmware_source_contract_tests` 定向 3/3 通过，全部宿主测试 57/57 通过。
- 未验证：本节点未接 USB／BLE，未声明 `host_action_v1`，未验证 BLE 状态 512 字节预算；未运行 ESP-IDF 构建，也未烧录或进行实板测试。
