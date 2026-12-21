# T08 · Host Action v1 能力声明与 BLE 状态预算

- **背景**：App 需要从状态 JSON 发现能力，而 BLE 最终发布状态有 512 字节硬上限。
- **目标**：把唯一布尔能力值加入实际状态构造路径，并验证每个发布变体的最终 UTF-8 字节数。
- **输入**：T02 合同、T06 发送接入、现有完整／紧凑／诊断／battery／fallback 状态路径。
- **产出路径**：最小状态实现与宿主预算测试。
- **验收标准**：能力是布尔 `true`、只在 capabilities 中出现一次；`0x04`／`0x05` 职责不变；所有实际发布变体不超过 512 字节；不得提高上限或静默删除无关状态字段。
- **实际发布路径**：`main/app_main.cpp` 的 `publish_config_status` 对 `push`／`platform` 生成确认视图，`battery` 生成当前电源视图，`diag` 生成板级诊断视图，`spk_probe` 在探针存在时生成扬声器探针视图，其余 `boot`／`status` 生成完整或紧凑视图；超限先尝试确认视图，仍超限则不发布。`BleHidTransport::publish_status_json` 在超限时使用固定回退，并经 `status_json_for_publish` 给 `battery` 加简要 BLE 连接字段、其余状态加详细 BLE 字段；叠加超限时保留原有状态。
- **能力落点**：`append_sync_core` 覆盖紧凑、确认、电池与诊断状态；完整状态、扬声器探针状态及固定回退 JSON 各有自己的能力构造。上述路径均声明一次布尔 `host_action_v1: true`。状态响应 `0x04` 和 Host Action `0x05` 的职责未变。
- **最终 UTF-8 字节数**：`host_test/config_status_tests.cpp` 对实际构造路径分别输入最大值和静默 BLE 连接快照，检查 JSON 的 UTF-8、唯一布尔能力及最终长度。测试中 `diag` 509、带音频的紧凑 `status` 473、紧凑 `boot` 450、`push` 确认 447、`platform` 确认 451、`battery` 普通 463／计数边界 492／附扬声器 501、完整 `status` 387、最简 `status` 378、扬声器探针边界 512、固定回退 477 字节；最大值为 **512／512 字节**。BLE 附加字段不够空间时沿用已有的原状态回退行为，未提高上限或收缩字段。
- **验证**：定向宿主测试 `ble_status_wire_tests`、`config_status_tests`、`firmware_source_contract_tests`、`gatt_status_snapshot_tests`、`status_hid_protocol_tests` 为 5／5；全部宿主测试 57／57 通过。未执行 ESP-IDF 构建、烧录或实板 BLE 发布验证；这些分别留待 T09 和后续实板节点。
- **状态**：宿主验收完成
