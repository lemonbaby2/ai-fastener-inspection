# Ginger DGX Backend

本目录是唯一的 DGX/Jetson 后端源码根，包含 API、编排器、Web UI、配置、测试、fleet、模型、Jetson、SLAM、机器人边车和诊断工具。唯一的 Windows Qt 源码根是 `windows_app/`。

正式服务入口：<http://192.168.1.217:8877/>

> **V10（2026-08-07 夜）**：双机器人（ginger-01 / ginger-02）设备路由重做、前端改为「深绿侧栏 + 设备切换卡 + 浅色工作台」、新增「模型报告」页、fleet 相机流增加帧序号头防旧帧串台。今日/明日进度见 `docs/2026-08-07-V10-部署与进度.md`。

当前部署使用 `/codex_slam/map`、DGX A* 路径预览、确定性命令模型、Whisper 和 YOLO。VLA 服务及 18082 端口已移除。六台机器人隔离存储位于 `/data/fleet/robot_01` 至 `/data/fleet/robot_06`。

导航执行目前被坐标系门控阻断：SLAM 使用 `codex_map`，厂商 `move_base` 仍配置为不存在的 `map`。现场重载并验证前只能显示路径，不会发送航点。完整分析见 `docs/无RTK实时SLAM_VLA_六机部署方案_2026-07-23.md`。

系统由 DGX Spark 承担网页、媒体保存、Whisper、命令蒸馏模型和 YOLO 推理；Ginger 保留原 v32 控制服务，并运行状态与相机边车。

## V10 设备拓扑（期望 vs 实测）

```text
PC / 浏览器
   `-> DGX Spark 192.168.1.217:8877（本机侧车 = ginger-01 主链路）
         |-> [期望] DGX RJ45 enP7s7 -> Ginger-01（robot_host_hint 192.168.1.240）
         |-> [期望] Jetson Orin 192.168.1.87:8877（RJ45 -> Ginger-02 192.168.1.200）
         |-> DGX :18081 command model（V10 白名单 8/8 回归）
         |-> DGX :7860 Whisper
         `-> DGX :7861 YOLO API
```

- `fleet/robots.yaml` 中每个机器人带 `expected_topology` 与 `address_note`；App 界面同时显示「期望拓扑」和「实测在线/只读/离线」，不再把只读状态误标为可控。
- robot_01 无 `gateway_dashboard_url`，走 DGX 本机侧车传输（直连 ginger-01）。
- robot_02 网关指向 Jetson `.87:8877`，`enabled=false`：**只读全天可读，control_ready 需在 .87 上通过相机桥、实时雷达、关节新鲜度和低风险动作自检后开启**（验收后把 `enabled` 翻为 true）。
- V10 实测（2026-08-07 23:00）：DGX .217 在线、Jetson .78 SSH 在线；Jetson .87 与机器人 .200/.240 全部离线（深夜断电），App 如实显示离线与探测错误，不做伪在线。

## 已部署链路

```text
Browser -> DGX 192.168.1.217:8877
             |-> Ginger RJ45 192.168.1.200:8765/8766/8767
             |-> Ginger Wi-Fi 192.168.1.240:8765/8766/8767
             |-> DGX :18081 command model
             |-> DGX :7860 Whisper
             `-> DGX :7861 YOLO API
```

- RJ45 正常时优先使用 `.200`，Wi-Fi `.240` 作为回退。
- 拔掉 RJ45 后自动尝试 `.240`；实测 Wi-Fi RTT 为 7–363 ms（早期峰值 806 ms），状态桥请求约 3.57 秒。无线用于维护、数据回传和只读展示，不承诺运动级实时性。
- Turinglnno 使用 `/23` 地址；两端已增加 `/32` 对端 Wi-Fi 路由，避免重叠的有线 `/24` 抢路由。
- 两端 Wi-Fi 省电均已关闭；选中相机优先刷新，后台相机自适应降采样。
- Wi-Fi 预览采用最大 512px/质量 68，移动采集采用 512px/质量 65 并发抓取；RJ45 下保持原始 JPEG。页面按链路使用 5–8 秒超时和 8–12 秒内容过期阈值，但运动安全 TTL 始终为 0.8 秒。

## 功能

- 原版 v32 页面通过 `/original/` 完整集成，动作 API 统一经过 DGX 安全门。
- 34 关节、2D 雷达、超声、里程计和地图采用最新值缓存。
- 三路 2D 相机透传 UVC 原生 MJPEG，3D RGB/IR/Depth 使用 ROS 常驻订阅。最终实测 RGB 为 `640x720@5.1 FPS`；Depth 源在启动后停更，IR 无首帧，网页会明确显示过期/离线。
- 网页支持拍照、MP4/AVI 录像、四路数据集采集、YOLO 检测框和中文类别。
- 照片、录像、语音和数据集保存到 `/home/nvidia/ginger-dgx-data`。
- 语音先经 Whisper 转写和命令模型解析；只有“执行”开关开启、控制已解锁且传感器安全门通过时才会转发运动。
- 教学实训页同时提供 20 周工业实训和 52 周/780 h 科研进阶路线，覆盖世界模型、不确定性、MPC、PPO/SAC/TD3、模仿学习、VLM 与 Sim2Real，并分别保存学习进度与 Idea。
- Windows 10 教学机可通过 `desktop/install_windows_app.ps1` 安装独立应用窗口。

## 安全约束

- 启动时默认锁定，解锁要求急停、现场、人员三项确认。
- 雷达或关节状态超过 TTL 时自动阻断。
- 动作 POST 不重试，急停始终优先并允许在锁定状态执行。
- YOLO、语音模型和自然语言文本不能绕过确定性动作白名单。
- 未集成摄像头手势识别，最终交付包不包含 MediaPipe 运行资源。

## 开机自启

```bash
# DGX 用户服务
systemctl --user status ginger-dgx-dashboard.service

# Ginger 系统服务
sudo systemctl status ginger-camera-bridge.service ginger-state-bridge.service
```

## 关键接口

```text
GET  /api/health
GET  /api/snapshot
GET  /api/camera/<id>.jpg
GET  /api/camera/<id>.mjpg
POST /api/camera/select
POST /api/media/photo
POST /api/media/record/start
POST /api/media/record/stop
POST /api/media/dataset/capture
POST /api/ai/text
POST /api/ai/voice
GET  /api/commands
GET  /api/tasks
POST /api/tasks/<task_id>/confirm
GET  /api/fleet
POST /api/course/ideas
```

## 验证

```bash
# 从仓库根目录运行
python3 -m unittest discover -s dgx_backend/tests -v
node --check dgx_backend/web/app.js
bash dgx_backend/network/check_turinglnno_link.sh dgx
bash dgx_backend/slam/fast_livo2_preflight.sh
```

FAST-LIVO2 与 3DGS 的实测前置条件和限制见 `docs/FAST_LIVO2与3DGS落地状态_2026-07-23.md`。
