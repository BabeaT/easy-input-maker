# 决策日志（decisions）

> 这里只追加适合公开、对后续协作确有价值的过程决策。

## 2026-12-24 · 休眠时间字段与按键音效
- 背景：休眠固定 30 分钟；声音库早已能保存按键和旋钮的声音，但固件只播放开机声。
- 决定：配置顶层新增可选整数 `idle_sleep_minutes`，`0` 为不休眠，其余 5–240；缺失或无效时用 30，不拒绝整份配置。客户端用状态 JSON 里的固件版本（`-idf-v2-st…` 且不低于 0.4.54）判断是否支持，不增加状态字段。按键声音在开机和每次写入后整体复制到 PSRAM 播放，不长期占用声音存储的读租约；麦克风优先，新键切断旧声，旋钮不打断正在播放的声音。声音写入沿用既有 USB 协议，未作改动。
- 原因：状态 JSON 受 512 字节上限约束；长期占用读租约会挡住下一次声音更新。GPIO8 供电、分区和设备身份均未改变。

## 2026-12-24 · 无线语音命令 3 与旋钮按键模式
- 背景：蓝牙重连需要时间，按下后马上开口会丢开头；旋钮此前只能滚动或移动光标。
- 决定：语音控制特征新增命令 `3`（带预录开始），原有 `0`／`1`／`2` 含义不变，旧客户端不受影响，新客户端遇到旧固件时退回命令 `1`。预录只在按下语音类按键后开始，只存在内存，最多 3 秒，没有主机来取就丢弃；USB 已连接时不预录。编码器新增 `"mode":"keys"`，旧固件会拒绝这份配置并保持原样。灯光状态用原有标志字节的 `0x01` 位表示正在录音，旧固件会忽略。
- 原因：都是向后兼容的增量，不改变 GPIO、分区、设备身份和已冻结的 Host Action v1 协议。

## 2026-12-24 · 旧版桌面客户端暂时保留
- 决定：Studio 2 实机验收通过前，保留 `desktop/client.py` 和 `desktop/controls.py`。
- 原因：新版未验收时，需要一个可用的退路。

## 2026-08-25 · 完整基线、课程起点与产品专属能力分层
- 背景：完整公共固件已经具备 Host Action v1 和 BLE 配置持久化修复；课程需要让学员按节点实现 Host Action，同时又不能退回到缺少 BLE 修复的旧固件。产品固件另有 OTA、签名和发布流程，不属于本课程目标。
- 决定：Maker `main` 维护完整公共固件基线；`course/host-action-v1-starter` 从同一公共底座中只移除 Host Action 的实现与答案型测试，继续保留 BLE 修复和所有无关公共能力。两者分别用 `course-host-action-v1-complete-v1` 与 `course-host-action-v1-start-v1` 固定课程版本。产品专属 OTA、签名、发布和部署工具不进入 Maker 的任何分支。
- 同步原则：公共固件以行为合同和经过审计的文件差异同步，不做整仓覆盖。仓库专属文档、测试和课程差异可以不同；Maker 的公开隐私规则属于共同安全基线，不能为了机械一致恢复敏感日志。
- 原因：这样既让学员面对真实、最新的 USB／BLE 底座，又只实现一件明确的课程目标；同时把 OTA 的分区迁移、可信发布和恢复风险隔离为独立产品能力。

## 2026-08-22 · Host Action v1 能力只属于状态 JSON
- 背景：Host Action v1 的发送协议已经冻结并接入；第 08 步需要让 App 能从配置状态判断固件能力，同时维持 BLE 状态 512 字节硬上限。
- 决定：`"host_action_v1": true` 只作为各配置状态 `capabilities` 对象中的唯一布尔字段，由完整、紧凑、speaker probe、确认、battery 和共享 fallback 路径声明；不进入 Report ID `0x11` 的 Host Action payload。speaker probe 只把专用 firmware 内容预算收紧为 16 字节并保留全部指标；含 recent power-cycle 的状态超限时，先保留 current power 并只省略四个 cycle 字段。BLE 最终附加编码必须在完整 UTF-8 JSON 不超过 512 字节时才生效。
- 原因：能力发现与动作发送属于两个不同职责；共用状态构造和最终 BLE 编码可避免各发布路径漂移，同时让 0x04 状态响应、0x05 Host Action 和 512 字节上限继续各守原边界。

## 2026-08-22 · 冻结 Host Action v1 兼容协议
- 背景：已经准备好的 EasyInput App 0.1.26 按既有合同向固件同步带真实 UUID 的按键配置；当前 Maker 公开基线尚未实现 Host Action，也没有 App Command kind `0x05`。缺少实现是后续节点要补的能力，不是合同冲突。
- 决定：配置层保存完整的 `host_action:<canonical-lowercase-uuid>`；运行传输层固定使用 Report ID `0x11`、kind `0x05`、chunk index `0`、total chunks `1`、data length `36`，数据区只放去掉 `host_action:` 前缀后的 36 字节 UUID ASCII。63 字节是既有 App Command 消息容器，4 字节头与 36 字节数据占用 payload `[0..39]`，`[40..62]` 仅为容器余量；kind `0x04` 继续专用于状态响应。
- 约束：UUID 只接受规范小写形式；大写、长度错误、连字符位置错误或非法字符必须直接拒绝并 fail closed，不自动转小写，也不增加 UUID version 或 nil UUID 限制。按下发送一次、松开不发送；USB 与 BLE 内容相同并沿用现有单通道选择，不得双发。固件不保存应用路径、名称或 Bundle ID；真实“UUID → 本机应用”映射只存在 EasyInput App 本地，固定示例 UUID 只可用于宿主测试。
- 演进：完整实现必须覆盖配置解析与持久化、Keymap 与事件、共享协议编码、USB／BLE 适配和宿主测试；`"host_action_v1": true` 能力声明及 BLE 状态不超过 512 字节的检查留到第 08 步。v1 字段已冻结，未来不兼容变化必须使用新版本与新能力声明，不能静默改写 v1。
- 原因：现有 App Command kind `0x01`—`0x04`、Report ID `0x11`、63 字节容器及 USB 优先的单通道路由能够容纳这份固定合同，没有实际编号、容量或项目边界冲突。

## 2026-08-22 · README 公众号二维码保留来源仓库独立许可
- 背景：Maker README 缺少 `project-flow-cy` 已公开的公众号二维码，且两个仓库的根许可证不同。
- 决定：从 `project-flow-cy` 提交 `7d3ad181f65e034b7b45cff916f15cfd8fc7db74` 原样复制二维码到 `assets/readme/wechat-qr.jpg`，并保留 GPL-3.0-or-later 许可证文本、固定来源和文件 SHA-256；Maker 其他材料的许可证保持不变。
- 原因：避免外部视觉资产被 Maker 根许可证静默覆盖，让公开分发时的来源、版权和再分发要求可追溯。

## 2026-08-22 · 编码器文字选择使用原生键盘语义
- 背景：EasyInput App 已使用 `cursor + text_caret_select` 配置编码器文字选择；旧 Maker 固件缺少该动作，导致整份配置以 `unknown_action` 被拒绝。
- 决定：规范动作名固定为 `text_caret_select`，旧名称 `mouse_drag_select` 解析为同一动作；该动作只允许位于编码器按压位并配合 `cursor` 模式。短按切换选择状态，旋转发送完整的标准键盘 `Shift+ArrowRight/Left`，3 秒长按继续进入既有系统配置。默认仍为 `scroll_axis_toggle`。
- 原因：复用标准键盘报告可以兼容现有 USB/BLE 输入通道和真实按键状态，不需要新增鼠标拖拽、App Command 或宿主权限协议；严格槽位和模式校验可以继续保持配置 fail-closed。

<!-- 新记录模板：
## YYYY-MM-DD · <决策标题>
- 背景：
- 决定：
- 原因：
-->
