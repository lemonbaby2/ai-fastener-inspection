# DGX 教学工业平台控制台重构设计

日期：2026-07-24

## 目标

把当前 DGX 统一控制台从“单页功能堆叠 + v32 iframe 嵌入”重构为一套教学中心优先、具备商业化/工业化质感的电脑端 App 控制台。

一期优先服务 Ginger 机器人，但后端和客户端结构要预留设备扩展接口。目标产品是电脑端桌面 App，不再以网页、浏览器、WebView 或 PWA 作为目标形态。DGX HTTP API 继续作为后端服务能力存在，旧 Web 控制台只是历史参考。重构以最终体验、实时性、稳定性和可维护性最佳为目标：旧接口和旧代码可以复用，但不作为约束。App 不直接拼接机器人原始控制 API，而是通过平台动作接口进入动作抽象层、权限层、设备适配器和现有 DGX safety gate。

## 本轮已确认选择

- 采用电脑端桌面 App 方案：客户端和后端分离，DGX 提供 API/视频/设备服务，电脑端 App 负责交互、控制和视频播放。
- 保留 DGX 平台化架构：DGX 继续承担认证、权限、设备注册、Action Layer、安全门、审计、课程任务、媒体服务和设备适配；客户端只做交互、实时显示、视频播放和动作请求，不直接控制机器人。
- 客户端技术路线收敛为零授权成本方案：C++17、Qt6 LGPL、GStreamer、WebSocket、OpenCV、SQLite。
- 产品主题改为电脑端 App：面向 Windows/桌面显示器、键鼠操作、固定侧边栏、状态栏和工作区，不按网页或移动端优先设计。
- 从新平台里直接剔除 v32，不再嵌入 `/original/` iframe，也不作为侧边栏入口。
- 导航采用教学中心优先。
- 角色包括：`developer`、`admin`、`teacher`、`student`、`guest/pending`。
- `developer` 权限最高，拥有开发者中心和调试控制模式。
- `developer` 和 `teacher` 能控制所有机器人运动。
- `student` 只能在课程任务授权窗口内控制指定设备。
- 不开放面向学生的注册界面：学生账号由管理员/教务导入或创建，账号默认为学号，初始密码为学号后 6 位；邀请码只用于班级/课程绑定。
- 学生控制采用教师手动授权 + 课程任务内授权。
- 开发者中心不直接操作数据库、不执行 shell、不重启服务、不部署/回滚。
- 开发者调试控制模式采用手动开/关，不按原旧 TTL 频繁过期。
- 开发者调试控制不绕过急停、离线、状态桥过期、近障和 safety gate。
- 数据库一期采用 SQLite，数据访问层隔离，后续可迁 PostgreSQL。
- 流量策略采用视图激活加载 + 任务/控制状态动态 QoS。
- 控制态优先保障控制动作和安全状态；非控制观察态可以提高相机优先级。
- 相机界面是一期核心模块，不能遗漏。
- 视频主画面优先改为真正适合桌面 App 实时播放的方案；不强制复用旧相机接口。客户端以 GStreamer 为唯一主视频引擎，优先 RTSP/RTP/H.264/H.265 低延迟硬解码链路；旧 `/api/camera/{camera_id}.mjpg` 和 JPEG sequence fetch 只作为过渡、缩略图或降级路径。
- “能复用就复用”不是硬约束。凡是旧实现影响清晰度、稳定性、延迟、资源占用或后续维护，都可以用更好的实现替换。
- 客户端不引入 FFmpeg/libVLC 作为一期依赖；如 DGX 或机器人侧已有 FFmpeg/硬件编码能力，可作为后端视频管线内部实现，但客户端统一通过 GStreamer 消费标准流。
- 按钮按下必须保留明确提示：发送中、完成、失败、拒绝原因、耗时。
- 小车等其它设备一期不做真实适配，先默认 Ginger，保留扩展接口。

## 现有功能迁移清单

新平台不能因为重构遗漏现有有价值功能。除 v32 iframe 明确剔除外，以下能力都需要保留或在新桌面 App 模块中等价呈现。

### 总览与状态

- DGX 统一入口 `:8877`。
- 连接状态、控制链路延迟、active robot/base url。
- 状态桥在线状态、轮询频率、数据年龄。
- 最近障碍距离和安全门摘要。
- 关节回读数量和数据年龄。
- DGX 本机服务状态列表。
- `/api/health`、`/api/snapshot`、`/api/events` 继续作为状态基础。

### 安全与控制边界

- 急停永远最高优先级。
- stop/estop 允许跨 owner/授权状态执行。
- 真实动作继续经过 DGX safety gate。
- 动作不做自动重试。
- 传感器 TTL、状态桥新鲜度、近障、地图/odom 等安全检查继续保留。
- 旧 runtime lock 的底层安全语义保留，但旧弹窗式 UI 不作为普通用户入口。
- 新平台展示控制会话、授权窗口、操作者、任务、剩余时间或开发者调试模式状态。

### 相机、视觉与媒体

- 六路相机：前置、场景、3D RGB、深度、IR、后置。
- 主相机实时画面。
- 多相机缩略图和状态。
- 相机在线/离线/缓存/帧序号/延迟/大小。
- `X-Frame-Sequence` 新帧判断。
- 主画面不再用高频 JPEG fetch/blob/object URL 作为首选。
- 主画面优先使用 GStreamer + H.264/H.265 硬解码、低延迟 RTSP/RTP 或自定义低延迟编码流；旧 MJPEG 和 JPEG 单帧接口继续作为缩略图、截图预览、兼容和失败降级路径。
- YOLO 开关、置信度挡位、检测框叠加、检测列表、推理延迟。
- 拍照。
- 录像开始/停止。
- 四路同步采集。
- 数据集采集记录 odom、scan summary、YOLO result、timestamp。
- 数据保存继续进入 DGX 数据目录。
- 相机错误需要明确提示：桥离线、无新帧、帧过期、接口超时。

### LiDAR、安全门与底盘

- LiDAR 点云画布。
- 分区最近距离。
- 前进、后退、左移、右移、旋转方向门。
- 全向底盘方向按钮。
- 速度挡位、线速度、角速度、脉冲时长。
- 本地遥控开关。
- 停止按钮。
- 每个动作按钮保留独立结果提示。

### 上半身、手部与关节

- 头部 yaw/关节控制。
- 左右手抓握和张开。
- 手指弯曲/恢复能力通过 `control_functions` 暴露。
- 手臂/手腕动作。
- 恢复上半身 Home。
- 实时关节表：关节名、rad、角度、速度、力矩、位置。
- 关节筛选。

### 地图、SLAM 与巡航

- 地图显示 `/api/map.png`。
- 占用栅格、机器人位姿标记、路径预览。
- DGX A* 路径预览。
- 开始建图、导出地图、停止建图。
- 航点新增、航点列表、到点停留、循环。
- 巡航开始、暂停、恢复、取消。
- 当前导航真实执行阻断边界继续清楚显示，例如 map/codex_map 不一致时只允许预览。

### AI、语音与 VLA

- 30 条基础命令库。
- 自然语言控制输入。
- dry-run/申请执行开关。
- 任务确认/取消。
- Whisper 录音和音频文件上传。
- VLA shadow planning。
- VLA、YOLO、语音、命令模型不能绕过确定性动作白名单和 safety gate。
- VLA 继续标注为 shadow-only，不直接发布 ROS、`cmd_vel` 或关节命令。

### 课程、班级与教学

- 20 周工业实训课程。
- 52 周科研进阶课程。
- 周次详情、完成状态、本周验收。
- 学生 idea/课题提交。
- 新平台需要扩展为班级、成员、邀请码、任务发布、任务授权和学习进度。

### Fleet、任务与审计

- 设备/fleet 列表。
- 最近任务状态机。
- 安全审计。
- 新平台审计需要覆盖登录、账号导入/创建、密码修改/重置、审批、邀请码、授权、控制动作、安全拒绝、相机采集、模型任务。

## 信息架构

采用电脑端 App 式导航：左侧固定导航，顶部状态栏，主内容区按工作视图组织。目标体验是安装在电脑上的控制软件。

一级导航：

1. 工作台
2. 课程班级
3. 实训任务
4. 设备控制
5. 视觉与数据
6. 模型与智能
7. 审计日志
8. 用户权限
9. 开发者中心
10. 系统设置

`原版 v32` 不出现在导航中。

### 工作台

首页展示教学运营视角：

- 今日课程。
- 待审批用户。
- 当前实训任务。
- 当前设备在线状态。
- 控制授权状态。
- 最近告警。
- 最近控制/采集/安全拒绝记录。

### 课程班级

- 课程轨道。
- 班级列表。
- 学生名单。
- 邀请码。
- 课程进度。
- 任务模板。

### 实训任务

- 教师发布任务。
- 学生查看任务并申请控制。
- 教师授权控制窗口。
- 任务内动作、相机采集、模型结果统一归档。

### 设备控制

默认按 Ginger 能力渲染：

- 安全条：急停、停止、设备状态、安全门。
- 底盘控制。
- 头部/上半身。
- 手部/手指。
- 导航/地图。
- 最近动作反馈流。

未来按 `capabilities` 隐藏不支持的模块，但一期只真实支持 Ginger。

### 视觉与数据

相机页是核心模块，不作为附属内容。

- 主相机实时画面。
- 多相机缩略图。
- YOLO 叠加和结果列表。
- 相机状态。
- 拍照、录像、数据集采集。
- 采集记录绑定 `device_id + user_id + task_id + camera_id + timestamp`。

### 模型与智能

- 自然语言任务。
- Whisper。
- VLA shadow。
- YOLO 配置。
- 模型服务状态。
- 所有模型输出只作为建议、解析、识别或 shadow plan，不能直接绕过安全动作链。

### 审计日志

- 登录审计。
- 用户/邀请码/授权变更。
- 控制动作审计。
- 安全拒绝。
- 相机与数据集采集。
- AI/VLA/语音任务摘要。

### 用户权限

- 用户审批。
- 角色分配。
- 班级成员。
- 邀请码。
- session 管理和踢下线。

### 开发者中心

开发者中心只读诊断为主：

- 服务拓扑。
- API 延迟。
- 当前配置摘要。
- WebSocket/traffic 状态。
- 设备 bridge 状态。
- 最近错误摘要。
- 开发者调试控制模式手动开/关。

不提供数据库编辑、shell、服务重启、部署、回滚。

## 最佳效果目标架构

这次重构不是简单换皮，目标是形成一套真正可长期使用的电脑端控制 App。

优先级：

1. 控制安全和实时反馈。
2. 视频预览流畅稳定。
3. 教学任务和权限清晰。
4. 现有能力完整迁移。
5. 后续设备扩展和维护成本低。

实现选择原则：

- 旧接口可以作为兼容层，但新平台 API 应围绕产品语义设计。
- 旧界面文件可以参考，但客户端模块边界可以重写。
- `control_functions` 当前很有价值，应作为动作抽象基础；如果后续能力超过它的设计边界，可以扩展为 profile/action schema，而不是让客户端回到直接拼机器人原始 API。
- 视频链路以效果为准，优先实现 GStreamer + H.264/H.265 硬解码、RTSP/RTP 和低延迟桌面原生播放路径。
- DGX 后端、安全门、动作抽象和设备状态是核心；客户端技术选型服务于最佳实时体验。

## 客户端架构

客户端按桌面 App 模块设计。具体 UI 技术可以在实施计划中再选，但不再以网页为目标。

产品形态采用电脑端 App shell：

- 默认面向 Windows 桌面应用。
- 推荐最小窗口宽度 1280 px，优先适配 1920x1080 和 2K 显示器。
- 不做移动端优先；小屏仅提供只读降级或提示使用电脑端。
- 左侧导航、顶部设备/用户/安全状态栏、底部或右侧动作反馈区常驻。
- 关键控制区使用固定尺寸和稳定布局，避免视频、按钮 loading 或状态文案造成跳动。
- 支持键鼠操作和常用快捷键，但危险动作仍需要明确确认或实体急停优先。

客户端技术路线固定为：

- C++17：主业务、线程模型、网络、视频桥接和平台 SDK 均按 C++17 编写，不引入 Python/Node 作为客户端运行时依赖。
- Qt6 LGPL：使用 Qt Core、Gui、Widgets、Network、WebSockets、Sql 等 LGPL 可用模块做桌面 UI、事件循环、网络和本地轻量数据访问；不使用 GPL-only Qt 模块。
- GStreamer：作为唯一主视频播放和管线引擎，负责 RTSP/RTP/H.264/H.265/MJPEG 降级流、硬解码、低延迟参数、帧统计和显示交付。
- WebSocket：承载 DGX 平台事件、设备状态、控制反馈、任务状态、相机状态和审计增量；HTTP 只用于登录、修改密码/重置密码、配置拉取、动作提交和历史查询。
- OpenCV：只用于客户端轻量图像处理、截图标注、缩略图处理、帧格式转换和调试分析；YOLO/推理主链路仍优先在 DGX 服务端执行。
- SQLite：客户端仅用于本地缓存、最近连接、离线只读配置、UI 偏好、低敏状态缓存；平台主数据仍以 DGX 的 SQLite 为准。

零授权成本主线不采购 Qt Commercial、不引入收费 SDK、不把 GPL-only 组件编进客户端、不静态链接 LGPL Qt，不把专利风险高的编解码器作为随包内置能力。若后续进入对外商业销售，需要由法务复核最终安装包、第三方库清单、插件清单、许可证文本和源码/替换说明。

建议客户端模块：

- `AppShell`：窗口框架、侧边导航、顶部状态栏、主工作区。
- `SessionClient`：登录态、修改密码、退出、当前用户、角色判断。
- `ApiClient`：统一 HTTP/WebSocket 请求、超时、错误归一化；不在客户端直连机器人 8765。
- `DeviceStore`：当前设备、设备状态、capabilities、在线状态。
- `TrafficScheduler`：请求调度、QoS、事件订阅、视图/窗口可见性。
- `VideoEngine`：GStreamer 管线生命周期、硬解码适配、缩略图刷新、帧统计和错误状态。
- `ActionClient`：平台动作调用、按钮状态、结果提示。
- `AuditClient`：审计列表、过滤、导出。
- `Pages/Dashboard`
- `Pages/Classes`
- `Pages/Tasks`
- `Pages/DeviceControl`
- `Pages/VisionData`
- `Pages/Models`
- `Pages/Audit`
- `Pages/Users`
- `Pages/Developer`
- `Pages/Settings`

App 视图模块必须有生命周期：`mount(context)` 和 `unmount(context)`。切换视图时关闭旧视图相机流、地图刷新、日志订阅和非必要请求。

## 商业授权与零授权成本发布约束

本方案目标是零授权成本，同时保留未来商业销售空间。这里的“零授权成本”不是“无义务”，而是不购买商业授权的前提下严格遵守开源许可证。

授权依据需要在实施时复核官方页面：

- Qt：官方说明 Qt 同时提供商业授权和开源授权，Qt LGPLv3 可用于闭源应用，但必须满足 LGPL 条件；并且部分 Qt 模块在开源模式下只有 GPL，不可用于闭源零授权客户端。参考：`https://doc.qt.io/qt-6/licensing.html`、`https://www.qt.io/development/open-source-lgpl-obligations`、`https://www.qt.io/faq/qt-open-source-licensing`。
- Qt WebSockets：Qt WebSockets 自 Qt 5.4 起提供 LGPLv3/GPLv2 等自由软件许可，可作为客户端 WebSocket 模块。参考：`https://doc.qt.io/qt-6.8/qtwebsockets-index.html`。
- GStreamer：GStreamer 是 LGPL 插件式框架，应用可以按自己的许可证发布，但插件和外部库需要逐项检查；有专利风险的编解码插件不能随意随包分发。参考：`https://gstreamer.freedesktop.org/documentation/frequently-asked-questions/licensing.html`。
- OpenCV：OpenCV 4.5.0 及以上使用 Apache 2 License；4.4.0 及以下是 BSD 3-Clause。参考：`https://opencv.org/license/`。
- SQLite：SQLite 核心代码和文档已进入 public domain，可免费用于商业或非商业用途；若公司法务要求权属证明，可另行购买 Warranty of Title，但一期不作为技术依赖。参考：`https://www.sqlite.org/copyright.html`。

Qt LGPL 发布约束：

- 只动态链接 Qt，不静态链接 LGPL Qt。
- 安装包不得阻止用户替换 Qt 动态库；不能把 Qt 库加密、绑定、签名锁死到用户无法替换。
- 随包提供 LGPL/GPL 许可证文本、Qt 使用声明、第三方库清单和 Qt 源码获取方式；源码获取方式要在我方控制范围内，不能只贴 Qt 官网下载链接。
- 如修改 Qt 源码，必须提供对应修改源码。
- 不使用目标 Qt 版本中标为 GPL-only 或商业专属的模块；最终模块清单以目标 Qt 版本官方 licensing 页面为准。
- 不使用 Qt WebEngine、Qt Quick/QML、Qt Marketplace 商业组件作为一期依赖，减少 Chromium、QML 编译器、GPL-only 模块和商店组件带来的合规复杂度。
- 安装包保留 `licenses/`、`third_party/NOTICE`、`qt-source-offer/README`、`relink-instructions.md`。

零授权成本优化结论：

- 客户端闭源可行，但必须按 LGPL 合规发布。
- UI 选择 Qt Widgets，不选 QML/Quick，不选 WebEngine。
- 视频只走 GStreamer，避免 FFmpeg/libVLC 额外许可证和分发边界。
- H.264/H.265 优先使用系统已安装解码器、显卡驱动或现场可确认许可的插件；如果需要随包分发编解码插件，必须做专利和插件许可证复核。
- OpenCV 只做轻量辅助，不把训练模型、闭源推理 SDK 或 GPL 插件打进客户端。
- SQLite 只做本地低敏缓存；平台主数据仍在 DGX，避免客户端产生数据库管理职责。

## 客户端模块划分

客户端按“UI、平台通信、控制、视频、数据缓存、诊断”拆分，所有模块通过接口通信，避免视图层直接调用 DGX 原始 API。

- `AppShell`：主窗口、导航、顶部状态栏、全局命令、主题、快捷键、全局急停入口。
- `AuthModule`：登录、修改密码、管理员重置密码、token 安全存储、踢下线处理。
- `PlatformGateway`：HTTP REST、WebSocket、请求签名、超时、重连、错误码归一化。
- `StateStore`：设备状态、用户状态、课程任务状态、控制会话状态；只接受平台事件和 API 响应更新。
- `ActionLayerClient`：动作参数建模、按钮状态、动作队列、幂等 key、响应映射和审计回执展示。
- `VideoEngine`：GStreamer pipeline 创建、切换、销毁、低延迟配置、帧统计、降级播放。
- `VisionOverlay`：OpenCV 辅助绘制截图标注、YOLO 框叠加、缩略图处理；不做服务端推理替代。
- `LocalCache`：Qt SQL/SQLite 本地缓存最近登录用户、设备列表快照、UI 偏好、最近任务草稿和低敏日志索引。
- `DeviceViews`：Ginger 控制、相机、地图、SLAM、AI、课程、审计等工作视图。
- `DeveloperDiagnostics`：只读展示 WebSocket 延迟、GStreamer stats、DGX health、Action Layer 响应、线程队列积压。

客户端禁止模块：

- 禁止客户端直连机器人 8765 执行动作。
- 禁止客户端编辑 DGX 平台数据库。
- 禁止客户端执行 shell、重启服务、部署或回滚。
- 禁止视图层直接拼接 `/robot-api/*`、`/api/runtime/*` 等旧路径。

## 多线程模型

Qt 主线程只负责 UI、事件分发和轻量状态更新。所有阻塞 IO、视频解码、图像处理和写缓存都必须离开 UI 线程。

线程/队列建议：

- `UI Thread`：Qt Widgets、导航、按钮状态、状态栏、用户输入；禁止阻塞等待网络或视频。
- `Network Thread`：HTTP 请求、WebSocket 收发、重连、心跳、限流；通过 Qt queued signal 把事件投递给 `StateStore`。
- `Action Thread`：控制动作请求、P0/P1 优先队列、超时、取消、标准响应解析；急停/停止可抢占普通动作。
- `Video Thread Pool`：GStreamer bus、pipeline 控制、解码回调和帧统计；每个主播放 pipeline 有独立生命周期，缩略图使用共享低频管线或 snapshot worker。
- `Image Worker`：OpenCV 截图、缩略图、标注、格式转换；不参与控制链路。
- `Cache Thread`：SQLite 读写、日志索引、用户偏好保存；低优先级，失败不影响控制。
- `Diagnostics Thread`：性能指标聚合、线程队列长度、延迟采样；只读。

实时优先级：

1. P0：急停、停止、本地 UI 禁用危险按钮。
2. P1：控制动作 `/api/platform/control/action`。
3. P2：安全状态、控制反馈、设备在线、状态桥新鲜度。
4. P3：主相机视频。
5. P4：缩略图、YOLO 结果、地图刷新。
6. P5：课程、审计、历史、缓存写入。

控制态下 P3/P4/P5 必须主动让出 CPU、网络连接和事件队列预算；观察态下可提高 P3/P4 预算。

## 视频链路设计

客户端视频链路主线：

```text
Robot cameras / camera bridge
  -> DGX stream descriptor API
  -> RTSP/RTP or low-latency encoded stream
  -> Desktop App VideoEngine
  -> GStreamer pipeline
  -> Qt video surface / native window handle
  -> Overlay/status layer
```

DGX 负责提供每路相机的流描述，而不是让客户端猜地址：

```json
{
  "camera_id": "front",
  "preferred": {
    "protocol": "rtsp",
    "codec": "h264",
    "url": "rtsp://192.168.1.217:8554/front",
    "latency_ms_target": 200
  },
  "fallbacks": [
    {"protocol": "mjpeg", "url": "/api/camera/front.mjpg"},
    {"protocol": "snapshot", "url": "/api/camera/front.jpg"}
  ],
  "stats": {
    "bridge_online": true,
    "frame_seq": 10086,
    "last_frame_age_ms": 38
  }
}
```

GStreamer pipeline 原则：

- 主流优先 `rtspsrc latency=50` 或现场可稳定的低延迟参数，再接 depay、parse、硬解码、colorspace、sink。
- Windows 优先评估系统可用硬解码路径，例如 D3D11/DXVA 相关插件；不可用时才退到软件解码。
- 每次切换相机必须先销毁旧 pipeline，再创建新 pipeline，避免后台多路主流吃满带宽。
- 多相机缩略图不常开六路主码流；使用低频 snapshot、DGX 合成缩略图或低码率子流。
- YOLO 框叠加优先消费 DGX 结果事件，由客户端绘制 overlay；客户端不重复跑重模型。
- 录像和数据集采集由 DGX 媒体 API 执行，不依赖客户端当前播放状态。

降级策略：

- `rtsp/h264` 失败：尝试同相机低码率子流。
- 低码率子流失败：降级到 MJPEG 持久流。
- MJPEG 失败：降级到 snapshot/JPEG sequence，只保留低频观察。
- 任何降级都要显示原因、当前协议、估算延迟和最近恢复时间。

## 按钮交互标准

所有动作按钮必须有即时反馈。不能只依赖 toast。

状态文案：

- 待操作。
- 发送中。
- 完成，显示耗时。
- 未授权。
- 控制窗口已过期。
- 设备离线。
- 状态桥过期。
- 近障阻断。
- 接口超时。
- 安全门拒绝，显示具体原因。

危险动作需要二次确认，急停除外。急停应一键最高优先级执行。

## 认证、账号与数据库

一期使用 SQLite，数据库放在 DGX 数据目录，不放代码目录：

```text
/home/nvidia/ginger-dgx-data/platform/platform.db
```

数据访问层隔离，后续可迁 PostgreSQL。

核心表：

- `users`
- `roles`
- `classes`
- `class_members`
- `invitation_codes`
- `sessions`
- `control_sessions`
- `control_grants`
- `debug_control_grants`
- `task_audit`
- `login_audit`
- `device_registry`

### 密码和 session

- 密码不明文存储。
- 优先使用 DGX 环境可用的安全哈希库；无额外依赖时使用 PBKDF2-HMAC-SHA256、高迭代次数、每用户独立 salt。
- session token 明文只允许存在于桌面 App 运行内存和操作系统安全存储中，例如 Windows Credential Manager、DPAPI 加密本地存储或等价 keychain；不写入普通配置文件、日志或数据库。
- 数据库只存 session token hash。
- 客户端本地记住登录状态时必须加密存储，并支持管理员远程踢下线后立即失效。
- 登录失败限速。
- 登录/登出/失败登录进审计。
- 支持管理员踢下线。

### 账号发放、密码和邀请码

- 不开放学生自助注册界面。
- 学生账号由管理员/教务批量导入，或在用户权限页由管理员创建。
- 学生登录账号默认为学号。
- 学生初始密码默认为学号后 6 位，首次登录后提示修改密码。
- 登录页提供修改密码入口；忘记密码由教师或管理员重置为初始规则或临时密码。
- 邀请码可设置班级、课程、有效期和使用次数，只用于班级/课程绑定。
- 邀请码不创建账号、不建议角色、不直接赋予真实运动控制能力，控制仍由教师/任务授权决定。
- `guest/pending` 仅保留为导入待激活、异常待处理或临时访客受限状态，不作为开放注册入口。

## 权限模型

| 能力               | developer | teacher |  admin | student | guest/pending |
| ------------------ | --------: | ------: | -----: | ------: | ------------: |
| 查看课程/公开状态  |        是 |      是 |     是 |      是 |          限制 |
| 控制所有机器人运动 |        是 |      是 |     否 |      否 |            否 |
| 开启开发者调试控制 |        是 |      否 |     否 |      否 |            否 |
| 授权学生控制       |        是 |      是 | 可配置 |      否 |            否 |
| 管理用户/邀请码    |        是 |  可配置 |     是 |      否 |            否 |
| 查看全部审计       |        是 |      是 |     是 |  仅自己 |            否 |
| 只读开发者诊断     |        是 |      否 |     否 |      否 |            否 |

管理员偏运营管理，不默认拥有运动控制权限。需要控制时应赋予教师或开发者能力。

## 控制流程

控制流程分两层：

1. 平台授权层：谁能控制、控制哪台设备、在哪个任务、是否处于控制会话。
2. 设备安全层：急停、状态桥、障碍物、里程计、地图、设备离线、接口超时。

开发者和教师能通过第一层，但不能绕过第二层。

### 教师控制

- 教师选择设备。
- 点击进入控制。
- 平台创建控制会话。
- 控制页按 Ginger 能力显示动作。
- 教师可结束控制。
- 教师可授权学生在任务内控制指定设备。

### 学生控制

- 学生进入实训任务。
- 学生申请控制。
- 教师批准后，学生获得指定设备的控制窗口。
- 控制页只显示任务允许的动作。
- 所有动作绑定 `task_id + device_id + user_id`。

### 开发者调试控制

- 开发者选择设备。
- 手动开启调试控制模式。
- 不按旧 runtime TTL 频繁过期。
- 手动关闭。
- 退出登录、服务重启、急停、设备离线、状态桥过期、近障时真实动作不可执行。
- 所有动作和开关事件进审计。

## Platform Action Layer

App 不直接发送机器人原始动作 API，也不在 Qt 端拼接 `/api/upper_body/...`、`/api/manual/pulse`、`/api/navigation/goto` 等机器人底层路径。Qt 端只能通过平台动作函数表达意图；真实路径、body、参数夹取、角度/弧度转换、确认字段和安全 metadata 统一由 Spark/DGX 后端的 `control_functions` 生成。

客户端允许发送的动作请求只能是函数名 + 参数 + 上下文：

```json
{
  "device_id": "ginger_01",
  "function": "bend_finger",
  "params": {
    "side": "right",
    "finger": "index",
    "degrees": 45
  },
  "task_id": "task_xxx"
}
```

客户端禁止发送或透传以下形式的机器人原始 API 请求：

```json
{
  "path": "/api/upper_body/hand_finger",
  "body": {
    "side": "right",
    "finger": "index",
    "pose": "bend",
    "target_value": 0.35
  }
}
```

Qt 端可以在 `ActionClient` 内提供 `bendFinger()`、`manualPulse()`、`emergencyStop()` 这类本地方法，便于 UI 调用；但这些方法的网络输出仍必须统一转换为 `function + params` 请求，不能绕过平台动作接口。

后端处理：

```text
POST /api/platform/control/action
  -> 认证和角色检查
  -> 控制会话/任务授权检查
  -> 设备能力检查
  -> control_functions.build_action(function, **params)
  -> 得到 ActionRequest(path, body, label, metadata)
  -> GingerDeviceAdapter.execute_action()
  -> 现有 DGX safety gate
  -> Ginger 8765
  -> 审计和标准化响应
```

一期复用 `control_functions` 当前能力：

- `bend_finger`
- `restore_finger`
- `close_hand`
- `open_hand`
- `move_head_yaw`
- `move_head_joint`
- `move_arm`
- `move_arm_joint`
- `restore_home`
- `minimal_motion`
- `capture_upper_body_home`
- `manual_pulse`
- `set_navigation_velocity`
- `set_pose`
- `goto`
- `navigation_cmd`
- `enable_local_teleop`
- `teaching_prepare`
- `emergency_stop`
- `slam_snapshot`
- `stationary_slam_build`
- `slam_standard_start`
- `slam_standard_stop`
- `slam_standard_export`
- `vision_yolo_smoke`
- `stop`
- `command`
- `orchestrator/commands.json` 里的每个 command id

`control_functions` 继续负责参数校验、夹取、路径和 body 生成。真实执行必须继续进入 DGX safety gate。

### Action Layer 控制链路

客户端控制只表达“意图”，不表达底层路径。所有动作都封装为函数名 + 参数 + 上下文：

```text
Qt 控制按钮/快捷键
  -> ActionLayerClient.validate_local_intent()
  -> ActionQueue.enqueue(priority, action)
  -> POST /api/platform/control/action
  -> DGX Auth/RBAC
  -> ControlGrant / DebugGrant / TaskGrant
  -> CapabilityResolver
  -> control_functions registry
  -> DeviceAdapter
  -> DGX SafetyRuntime.guard()
  -> Robot bridge / Ginger 8765
  -> standardized result
  -> WebSocket action feedback + audit log
  -> Qt 按钮状态更新
```

控制请求统一字段：

- `request_id`：客户端生成 UUID，用于幂等和 UI 追踪。
- `device_id`：目标设备。
- `function`：平台动作函数名，例如 `bend_finger`、`manual_pulse`、`stop`。
- `params`：强类型参数对象；客户端和 DGX 都要校验。
- `task_id`：学生/课程任务上下文，可为空但必须符合角色策略。
- `control_session_id`：教师/开发者/学生当前控制会话。
- `priority`：`P0/P1/P2`，急停和停止固定为 P0。
- `source`：`desktop-app`，用于和历史 `dashboard/original-v32/control-functions` owner 隔离。

Action Layer 规则：

- P0 急停/停止不等待普通动作队列，允许抢占并跨 owner 生效。
- P1 普通动作不自动重试；超时后必须显示未知状态，要求用户重新确认。
- 同一设备同一时刻只允许一个运动 owner；教师和开发者拥有平台权限，但仍不能绕过设备安全层。
- 学生动作必须绑定任务授权窗口；授权过期后客户端立即禁用相关控件，DGX 后端仍二次拒绝。
- 开发者调试控制可长期手动打开，但不能绕过急停、离线、桥过期、近障、地图/odom 安全门。
- `/api/platform/control/action` 不接受客户端提交的机器人原始 `path`/`body` 作为执行输入；如请求中出现绕过 `function + params` 的直连意图，后端按 `raw_robot_api_forbidden` 拒绝并进入审计。
- 所有拒绝都要返回结构化原因：`unauthorized`、`grant_expired`、`owner_conflict`、`device_offline`、`stale_bridge`、`obstacle_blocked`、`safety_gate_rejected`、`adapter_error`、`robot_timeout`。
- 所有动作结果进入审计；审计记录函数名、参数摘要、用户、设备、任务、owner、耗时、结果和拒绝原因。

客户端本地参数封装示例：

```cpp
ActionRequest req;
req.deviceId = "ginger_01";
req.function = "bend_finger";
req.params = {
    {"side", "right"},
    {"finger", "index"},
    {"degrees", 45}
};
req.priority = ActionPriority::P1;
```

客户端只负责把结构化动作发给 DGX；真正的角度夹取、路径映射、安全门判断和机器人转发都在 DGX 平台侧完成。

## 设备抽象

一期默认设备是 Ginger。其它设备只保留接口，不做真实适配。

设备字段：

- `device_id`
- `name`
- `device_type`
- `control_profile`
- `capabilities`
- `api_base_urls`
- `state_bridge_urls`
- `camera_bridge_urls`
- `safety_profile`
- `enabled`
- `online_status`

一期实现：

- `GingerDeviceAdapter`
- `OfflineAdapter`

预留但不实现：

- `MobileBaseAdapter`
- `CustomHttpRobotAdapter`
- `SimulatorAdapter`

能力声明默认 Ginger：

- `chassis`
- `upper_body`
- `hands`
- `navigation`
- `mapping`
- `cameras`
- `yolo`
- `voice_command`
- `dataset_capture`
- `slam`

## 后端 API

新增平台 API：

```text
GET  /api/platform/me
POST /api/platform/auth/login
POST /api/platform/auth/register
POST /api/platform/auth/logout

GET  /api/platform/devices
GET  /api/platform/devices/{device_id}
GET  /api/platform/devices/{device_id}/status
GET  /api/platform/devices/{device_id}/capabilities
GET  /api/platform/devices/{device_id}/streams

POST /api/platform/control/session/start
POST /api/platform/control/session/end
POST /api/platform/control/debug/start
POST /api/platform/control/debug/end
POST /api/platform/control/action

GET  /api/platform/classes
POST /api/platform/classes
GET  /api/platform/invitations
POST /api/platform/invitations
POST /api/platform/tasks
POST /api/platform/tasks/{task_id}/grant
GET  /api/platform/audit

WS   /api/platform/ws
```

`/api/platform/ws` 承载：

- `device.status.changed`
- `control.session.changed`
- `action.accepted`
- `action.rejected`
- `action.completed`
- `safety.changed`
- `camera.status.changed`
- `task.changed`
- `audit.appended`

旧 API 继续作为内部能力或兼容能力：

```text
/api/camera/*
/api/media/*
/api/vision/*
/api/runtime/*
/api/navigation/*
/api/ai/*
/api/vla/*
/api/course/*
/api/fleet
/api/tasks/*
/robot-api/*
```

桌面 App 优先调用 `/api/platform/...`。

## 流量调度和实时性

重构必须解决固定轮询导致的卡顿和控制请求排队问题。平台需要前后端联合调度。视频主画面不再以高频 JPEG fetch/blob 作为首选方案，而是选择最适合实时性和稳定性的播放链路。

采用：

- WebSocket 事件驱动优先。
- 视图可见性感知。
- 优先级队列。
- Token Bucket。
- 自适应退避。
- GStreamer 相机实时流播放适配器。
- 相机 `X-Frame-Sequence` 作为状态和降级路径。
- 视图生命周期停启请求。

视频流策略：

- P1 设计先做播放链路评估，不默认锁定旧接口。
- 优先级从高到低建议为：GStreamer + H.264/H.265 硬解码低延迟流、RTSP/RTP、低码率子流、MJPEG 持久流、JPEG sequence fetch。
- 客户端不直接依赖 FFmpeg/libVLC；如果 DGX 后端内部使用 FFmpeg、NVENC 或机器人侧硬件编码，必须通过 stream descriptor 暴露为客户端可消费的标准流。
- 如果机器人侧/camera bridge 能稳定输出 H.264，优先走硬件编码后的 H.264，减少 DGX 和客户端的 JPEG 解码/对象创建压力。
- 如果需要转码，优先评估硬件编码：DGX 侧 NVENC、Jetson 侧硬件编码器或机器人侧已有编码能力；避免用纯 CPU 转码把控制台主机打满。
- 如果短期改造 camera bridge 成本过高，MJPEG 可作为一期过渡主流，但代码结构必须允许后续替换为 RTSP/RTP、H.264/H.265 或其他更稳定的 GStreamer 可消费低延迟链路。
- 主相机切换时关闭旧流连接，再打开新连接，避免多路主流同时存在。
- 多相机缩略图不常开多路实时流，默认使用低频 JPEG snapshot 或服务端生成的缩略图。
- 实时流异常、客户端播放失败或链路离线时，降级到 MJPEG 或 JPEG sequence fetch，并继续使用 `X-Frame-Sequence` 避免重复下载旧帧。
- 录像和数据集采集继续由后端媒体 API 执行，不依赖客户端当前正在播放的流。

最佳视频链路验收目标：

- 控制态主相机端到端延迟目标小于 300 ms；如果现场网络或编码条件不满足，必须显示实际延迟和降级状态。
- 观察态主相机应优先保证流畅度和清晰度，允许占用更多视频预算。
- 控制态下视频不得阻塞 P0/P1/P2 请求。
- 切换相机后旧流连接必须关闭，避免后台继续消耗带宽。
- App 后台、视图切走、设备离线时必须释放实时流。
- 任何实时流方案都要提供明确状态：连接中、播放中、降级播放、流中断、桥离线、解码失败。

推荐实现路径：

1. 新增 `VideoEngine` 播放适配器，定义统一接口：`open(cameraId, mode)`、`close()`、`setPriority(state)`、`getStats()`。
2. 后端新增或扩展 camera bridge 的流描述接口，返回每路相机支持的协议、分辨率、帧率、编码、延迟统计和降级地址。
3. 新增或复用一个服务端视频管线：camera source -> hardware encoder 或 DGX stream gateway -> RTSP/RTP/低延迟编码流 -> App。
4. 优先验证 GStreamer H.264/H.265 硬解码、RTSP/RTP 在 Windows 桌面 App 中的稳定性和延迟。
5. 若最佳链路暂不可用，再用 MJPEG 作为过渡主流，但保留相同 `VideoEngine` 接口，后续替换不影响 App 视图。
6. JPEG sequence fetch 只用于缩略图、兼容降级和截图类场景，不作为最佳主流方案。

后端转码/封装边界：

- DGX 或机器人侧可以使用现场已有的硬件编码、GStreamer、FFmpeg 或厂商能力做拉流、转码、缩放、限帧、码率控制、封装和录制。
- 客户端不使用 FFmpeg.wasm、FFmpeg CLI 或 libVLC 作为实时主播放。
- 客户端统一使用 GStreamer pipeline 作为本地播放器。
- 后端视频进程必须受平台监控：启动参数、输入源、输出协议、CPU/GPU 占用、帧率、延迟、重启次数和错误日志都要能在开发者中心只读展示。

运行态：

### 观察态

没有控制会话。

- 相机主流优先级提高。
- 视觉页激活时主相机使用当前最佳实时流，多相机缩略图中低频。
- 状态依赖 WebSocket，低频 HTTP fallback。
- 日志和历史按需加载。

### 控制态

教师、学生或开发者正在控制。

- P0：急停/停止。
- P1：控制动作。
- P2：安全状态、关节、odom、控制反馈。
- P3：主相机实时流。
- P4：当前任务记录。
- P5：日志、课程、历史。

控制态下相机不能挤占 P0/P1/P2。

### 采集态

拍照、录像、数据集采集。

- 采集请求使用独立预算。
- 不允许挤占急停/控制动作。
- 进入控制态时采集自动降频或暂停。
- 切换视图或 App 后台时关闭非必要相机流和 blob 拉取。

## 相机与视觉中心细节

视觉与数据视图需要独立实现，不放在总览角落。

### 实时观察区

- 主相机大画面，优先最佳实时流。
- 相机名称、帧号、延迟、大小、缓存状态。
- YOLO 识别框。
- 相机切换。
- 桥离线、流中断、帧过期、无新帧、接口超时提示。

### 多相机状态区

- 六路相机缩略图。
- 每路在线状态、帧号、更新时间、延迟。
- 缩略图默认低频 JPEG snapshot 或服务端缩略图，不常开六路实时流。
- 控制态自动降频。
- 观察态可提高刷新。

### 数据采集区

- 拍照。
- 录像开始/停止。
- 数据集采集。
- 采集记录绑定任务、用户、设备、相机和时间。
- 教师/开发者可查看班级或全部采集记录。
- 学生只能查看自己任务内采集。

## 电脑端 App UI 风格

风格参考云控制台和工业桌面软件：克制、清晰、密度适中、适合长期操作。它不是营销型界面，也不是手机端界面。

- 左侧深色侧边栏。
- 顶部状态栏。
- 类桌面 App 的窗口感：设备选择、用户、网络、安全、控制会话常驻。
- 工作视图内使用工具栏、分栏、标签页、表格和状态面板，减少长滚动。
- 主内容区使用表格、状态条、控制面板、任务详情。
- 不做营销式 hero。
- 不用 v32 iframe。
- 不做花哨大屏。
- 控制按钮用图标 + 明确 tooltip。
- 固定尺寸控制区，避免按钮 loading 时布局跳动。
- 卡片只用于重复项、面板或工具，不做卡片套卡片。

## 审计

审计必须能追溯：

- 账号导入/创建。
- 密码修改和管理员重置。
- 登录/登出/失败登录。
- 审批。
- 邀请码创建、使用、失效。
- 教师授权学生控制。
- 开发者调试控制开/关。
- 控制动作函数名、参数、设备、用户、任务、结果、耗时。
- 安全拒绝。
- 相机采集、录像、数据集采集。
- AI/VLA/语音任务输入输出摘要。

不记录明文密码、session token、加密本地凭据或任何可恢复登录态。敏感字段需要脱敏。

## 不做范围

一期不做：

- v32 iframe 入口。
- 小车真实适配器。
- 多设备广播控制。
- React/Vue。
- 客户端数据库编辑。
- 客户端 shell。
- 客户端服务重启。
- 客户端部署/回滚。
- 完全开放的忘记密码在线自助找回流程。
- VLA 闭环真实执行。
- 绕过 safety gate 的开发者特权。

## 成功标准

- 新平台入口不再出现 v32。
- 主界面按电脑端 App 体验设计，适合 Windows/桌面显示器和键鼠操作。
- 重构以最佳效果为目标，允许替换旧接口和旧播放实现，不被“必须复用”限制。
- 主要既有功能都在新导航中有明确归属。
- 登录、修改密码、账号导入/重置、邀请码和审批可交互。
- developer/teacher/student 权限行为符合矩阵。
- 教师和开发者可控制所有 Ginger 设备。
- 学生只能在任务授权窗口内控制指定设备。
- App 动作统一走 `/api/platform/control/action`，再进入动作抽象层；`control_functions` 可作为基础实现，但后续可扩展或替换。
- 动作按钮有明确状态反馈和拒绝原因。
- 控制态下相机/日志不会挤占急停、停止、控制动作和安全状态。
- 观察态下相机体验优先，主画面优先使用 GStreamer + H.264/H.265 硬解码、RTSP/RTP 或现场最稳定的低延迟编码流，而不是高频 JPEG fetch。
- 控制态主相机实时流目标延迟小于 300 ms；不满足时必须显示实际延迟和降级状态。
- 相机与数据中心覆盖六路相机、YOLO、拍照、录像、数据集采集。
- 所有关键动作进入审计。
- SQLite 数据库位于 DGX 数据目录，密码和 session 不明文存储。