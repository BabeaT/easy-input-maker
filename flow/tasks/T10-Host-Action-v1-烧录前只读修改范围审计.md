# T10 · Host Action v1 烧录前只读修改范围审计

- **背景**：烧录前必须证明课程改动没有越过硬件、身份、分区、协议和隐私边界。
- **目标**：以 starter 固定标签到当前工作区的全部 staged、unstaged 和 untracked 内容为审计对象，逐文件读取差异并归类。
- **输入**：T02 冻结合同、T09 软件证据、EasyInput V2.0 硬件安全文档和完整 Git 状态。
- **产出路径**：`flow/` 中脱敏后的审计矩阵和结论。
- **验收标准**：GPIO、BOOT、GPIO8、分区、设备身份、HID／GATT 和隐私日志边界全部 PASS；每项变化可解释；`git diff --check` 通过。烧录仍需单独确认设备和授权。
- **状态**：只读审计完成；`SAFE_TO_REQUEST_FLASH=YES`，仍未取得烧录授权或设备身份确认

## 2026-10-03 · 当前工作区审计

- 范围：当前分支 `course/host-action-v1-starter` 的 HEAD 与 `course-host-action-v1-start-v1` 标签解引用后为同一提交。记录前 Git 状态为 staged 0、unstaged 已跟踪 22、untracked 1；以下逐项覆盖了完整真实 diff 和未跟踪协议头文件。本文为本轮新增的第 23 个 unstaged 已跟踪文件变化；`flow/plan.md` 和 `flow/进展.md` 也在本轮追加了 T10 结果。
- 差异来源：T02 为合同复核，T03 为纯逻辑与协议，T04 为八键回归，T06 为发送接入，T08 为能力状态，T09 为软件总验收；本次只记录审计，没有修改代码、配置或测试。

| 状态 | 路径 | 来源、用途及结论 |
| --- | --- | --- |
| unstaged | `components/keyboard/include/keyboard/config_status.h` | T08：固定状态回退加入布尔能力；PASS |
| unstaged | `components/keyboard/include/keyboard/keymap.h` | T03：增加 Host Action 动作值与事件种类；PASS |
| unstaged | `components/keyboard/src/config_payload.cpp` | T03：严格校验并保留完整配置值；PASS |
| unstaged | `components/keyboard/src/config_status.cpp` | T08：紧凑、完整和扬声器状态能力声明；PASS |
| unstaged | `components/keyboard/src/keymap.cpp` | T03：按下生成 Host Action，松开无事件；PASS |
| unstaged | `flow/plan.md` | T03—T09 节点状态；PASS |
| unstaged | `flow/tasks/T02-Host-Action-v1-固定兼容协议.md` | 冻结合同与课程起点复核；PASS |
| unstaged | `flow/tasks/T03-Host-Action-v1-纯逻辑实现.md` | 纯逻辑修改及测试交接；PASS |
| unstaged | `flow/tasks/T04-Host-Action-v1-八键配置覆盖.md` | 八键与旧动作回归证据；PASS |
| unstaged | `flow/tasks/T06-Host-Action-v1-Vendor-HID-发送接入.md` | USB／BLE 发送调用链交接；PASS |
| unstaged | `flow/tasks/T08-Host-Action-v1-能力声明与BLE状态预算.md` | 发布状态变体与 512 字节预算；PASS |
| unstaged | `flow/tasks/T09-Host-Action-v1-软件侧总验收.md` | 57 项清单、工具和构建证据；PASS |
| unstaged（本轮） | `flow/tasks/T10-Host-Action-v1-烧录前只读修改范围审计.md` | 本次逐文件矩阵与静态范围门记录；PASS |
| unstaged | `flow/进展.md` | T02—T09 顶部交接记录；PASS |
| unstaged | `host_test/config_payload_tests.cpp` | T03／T04：规范 UUID、八键完整配置和旧动作回归；PASS |
| unstaged | `host_test/config_status_tests.cpp` | T08：布尔能力和最终 BLE UTF-8 字节检查；PASS |
| unstaged | `host_test/firmware_source_contract_tests.cpp` | T03：Windows 下 Ogg 测试素材改二进制读取；T06／T08：发送与状态源码合同；PASS |
| unstaged | `host_test/keymap_tests.cpp` | T03：按下／松开和 `0x11`／`0x05`／`0/1/36` 精确编码；PASS |
| unstaged | `host_test/transport_routing_tests.cpp` | T06：Host Action 沿用 USB 优先路由；PASS |
| unstaged | `main/app_main.cpp` | T06：分发日志的事件类别增加固定 `host_action` 标签；PASS |
| unstaged | `main/platform/ble_hid.cpp` | T06：BLE 调用共享编码并沿用现有 App Command 队列；PASS |
| unstaged | `main/platform/usb_hid.cpp` | T06：USB 共用编码、原队列和 endpoint epoch 锁；PASS |
| unstaged | `main/platform/usb_hid.h` | T06：对应私有发送／入队声明；PASS |
| untracked | `components/keyboard/include/keyboard/host_action_protocol.h` | T03：规范 UUID 校验及共享 63 字节编码；参与 T09 构建但提交前仍需纳入版本控制；PASS |

Git 忽略内容只涉及可能影响测试、构建或提交的顶层路径：`build-host/` 为宿主测试生成物，`build/` 为固件构建与有效 `sdkconfig`、镜像、分区表及本地日志，`managed_components/` 为组件管理器按锁文件生成的依赖。三者均被 Git 忽略，没有清理或回退。`managed_components/` 内 `esp_tinyusb 1.7.6~2`、`tinyusb 0.21.0~1` 的 `.component_hash` 均与受控 `dependencies.lock` 相同，构建元数据组件路径指向这两个目录，结论 PASS。

| 审计门 | 只读证据与结论 |
| --- | --- |
| 板型、引脚、BOOT、GPIO8 共享电源 | PASS：`board_pins.h`、硬件安全文档、GPIO／电源适配均无差异；当前编译命令实际选中 `EASY_INPUT_BOARD_V2=1`，其 S1—S8、编码器、GPIO0／8／19／20 与 `easyinput-board-cy` 事实相符。Skill 静态扫描为 1 PASS／2 WARN／0 FAIL；WARN 仅因扫描器不选择条件编译分支，不能单独证明引脚，已由有效编译分支与未改源码交叉核对。实物电气行为未测。 |
| 目标、分区、有效配置 | PASS：受控 `CMakeLists.txt` 强制 `v2`／`esp32s3`／ESP-IDF v5.5.5，并限制分区内容；受控 `sdkconfig.defaults` 定义目标、16 MB Flash 与自定义分区。`build/CMakeCache.txt` 指向受控 defaults 和构建目录内有效 `sdkconfig`，后者与目标、分区关键项一致；解码生成的分区二进制与受控 `partitions.csv` 的五项一致。 |
| USB／BLE 身份、HID／GATT | PASS：差异仅增加 Host Action 分支、静态断言和 USB 入队 helper；原有 `EasyInput AI` 名称、Report ID `0x11`／63 字节描述符、GATT 定义及相关身份常量均未改。 |
| Host Action 固定合同和路由 | PASS：共享编码固定 kind `0x05`、chunk `0/1`、length `36`，只复制无前缀小写 UUID 到 `[4..39]`，余量归零；Report ID 复用 `0x11`，状态 `0x04` 未改。USB 与 BLE 调用同一编码；`dispatch_firmware_event` 在有效 USB epoch 后直接返回，不因 USB 失败再转 BLE。 |
| 应用信息、UUID 与隐私日志 | PASS：生产配置仅保存完整动作值，未新增应用路径、应用名称或映射；示例动作 UUID 只在宿主测试。源码原有的 GATT 服务 UUID 属设备协议标识，不是应用映射，且未修改。新增两处日志只打印 `input_name` 生成的固定输入标签和 `host_action` 类别，不输出 UUID、用户文本、网络信息或设备唯一标识。 |
| 无关功能与依赖 | PASS：生产差异限于 Host Action 与能力状态；唯一旁支是 Windows 宿主测试的 Ogg 素材二进制读取。其他 GPIO、音频、电源、默认 Keymap、设备身份、分区和依赖锁文件无差异；托管依赖与锁文件／构建元数据吻合。 |
| Git 差异完整性 | PASS：审计输入 staged 0、unstaged 22、untracked 1 均已归类；本轮 T10 记录使最终 unstaged 为 23；`git diff --check` 退出码 0。 |

**审计结论：`SAFE_TO_REQUEST_FLASH=YES`。** 这是允许进入“请求烧录授权与目标设备确认”的静态范围门，不表示已获烧录许可、已访问设备、已运行 App 或真机功能通过。烧录、设备身份及实际 USB／BLE 行为仍为 UNKNOWN，本次未执行。
