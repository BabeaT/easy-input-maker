# T04 · Host Action v1 八键配置覆盖

- **背景**：八个实体主按键应复用同一配置解析链路，不能复制八套实现。
- **目标**：补参数化宿主测试，逐项证明 KEY1—KEY8 都能保存完整配置值，并产生正确的按下／松开事件。
- **输入**：T02 固定合同、T03 纯逻辑实现、现有八键配置循环。
- **产出路径**：`host_test/` 中的最小覆盖测试；只有测试证明存在真实缺口时才修改生产逻辑。
- **验收标准**：八键逐项通过；每次 press 恰好一个事件，release 无事件；复制、粘贴、快捷键和固定文字回归；示例 UUID 只存在宿主测试。
- **状态**：宿主测试覆盖完成；现有生产配置链路无需修改。

## 2026-10-03 · 验证结果

- `components/keyboard/src/config_payload.cpp` 已通过同一个 `key_inputs` 循环将 KEY1—KEY8 分别交给 `parse_binding`，再写入同一份 Keymap；本节点未发现八键缺口。
- `host_test/config_payload_tests.cpp` 的参数化测试逐次将完整 `host_action:<UUID>` 放在 KEY1—KEY8 的一个键位，交替使用字符串与现有 `hotkey` 对象格式；逐项检查解析成功、`ConfigState` 保留原始 JSON、目标键保留完整值、其他键不串位、按下产生一个 Host Action 事件、松开无事件。示例 UUID 只在宿主测试中构造。
- 同文件混合配置回归 `copy`、`paste`、自定义热键和固定文字：复制／粘贴在 macOS 与 Windows 分别得到对应语义热键及按下／松开事件，自定义热键保留原值和按下／松开事件，固定文字按下产生文字事件而松开无事件。
- 验证：`config_payload_tests` 定向 1/1 通过；与 `keymap_tests` 合跑 2/2 通过；全部宿主测试 57/57 通过。未修改生产代码、默认 Keymap、USB／BLE、能力声明、硬件配置、分区或设备身份。
- 未验证：ESP-IDF 构建、USB／BLE 实际发送、能力声明及 BLE 状态预算、烧录和实板行为。
