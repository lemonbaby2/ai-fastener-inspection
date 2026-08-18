# Jetson 203 / Ginger01 语音与 2D LiDAR 边缘包

目标设备：`nvidia@192.168.1.203`，Ginger01 通过本机 ROS/控制桥连接。密码只用于现场交互登录，不写入任何文件。

## 部署边界

- VLA 不部署、不启动，也不会进入动作执行链。
- 语音链路为 USB 麦克风 -> SenseVoice Small/Whisper Small（由现场安装的 ONNX/TensorRT 服务提供转写）-> `voice_command_router.py` -> 后端 Task Orchestrator -> 安全仲裁 -> Ginger 动作 API。
- 解析器只输出白名单 `command_id` JSON；它不会直接调用底盘或关节接口。
- 导航优先使用真实 2D LiDAR `/scan`、里程计和 TF，采用 GMapping 或 Cartographer；没有有效实时 scan 时拒绝启动/执行导航。
- DGX 负责训练和模型导出；TensorRT engine 必须在 Jetson 本机重建，不能复制 DGX engine。

## 文件

`model_manifest.json` 是无密钥模型清单；`runtime.env.example` 是配置模板。`docker-compose.voice-nav.yaml` 只启动轻量确定性解析器，ASR/SLAM 依赖 JetPack 和 ROS 版本，按现场镜像启用。

## 现场步骤

```bash
ssh nvidia@192.168.1.203

## SLAM rosbag 与 DGX 备份

只有 `/scan`、`/odom`、`/tf` 都存在时才开始录制，默认录制 300 秒：

```bash
./record_slam_bag.sh 300
```

完成后将指定 bag 按 `ginger01/日期` 备份到 DGX。SSH 密码或密钥只在交互终端处理：

```bash
./backup_rosbag_to_dgx.sh ~/ginger-edge-data/rosbags/ginger01/YYYYMMDD/<bag>
```

`rosbag`、模型权重、密码和 SSH 私钥均不进入 Git 或 Windows 安装包。
mkdir -p ~/ginger-v12/voice_nav
# 将本目录复制到 Jetson 后：
chmod +x verify_usb_headset.sh verify_voice_command_loop.sh verify_lidar_ros.sh
./verify_usb_headset.sh ~/ginger_usb_audio_report.txt
docker compose -f docker-compose.voice-nav.yaml up -d --build
./verify_voice_command_loop.sh
./verify_lidar_ros.sh ~/ginger_lidar_ros_report.txt
./verify_mapping_services.sh ~/ginger_mapping_services_report.txt
# 确认实时 /scan 后再启动建图；另一个终端可执行导图：
./start_mapping_edge.sh
# ./export_map_edge.sh ginger01_lab_01
```

配置 Ginger 控制桥时，在未提交的 `runtime.env` 中填写实际机器人端点，例如 `GINGER_ROBOT_BASE_URL=http://<ginger-host>:8765`。先对 `/api/health`、`/api/state`、`/api/safety/status` 做只读检查，再在 App 中选择 Ginger01、完成现场安全确认和低速动作验收。

## USB 耳机验收

`verify_usb_headset.sh` 会列出 ALSA/Pulse 设备并录制 5 秒 WAV。文件大小为 0、无 capture device、采样率不支持 16 kHz 或音频削波时，先修复音频设备权限和采样率，不能继续真实动作。解析器验收只发送 HTTP 解析请求，不会驱动机器人。

## 建图模型选择

Jetson 优先使用原生 ROS2 `slam_toolbox`（异步模式）或 Ginger 系统已有的 ROS1 `slam_gmapping`。`start_mapping_edge.sh` 会先确认实时 `/scan` 存在，再启动后端；没有 scan、只有回放/缓存或 `use_sim_time=true` 时拒绝启动。FAST-LIVO2、3DGS/4DGS 和 VLA 不作为 Jetson 实时建图依赖。

## 资源与精度记录

部署前运行仓库中的 `inventory_jetson.sh`，保存 `free -h`、`tegrastats`、磁盘和 Docker 状态。建议先单服务运行：ASR INT8/FP16 与 2D SLAM；YOLO 需要时再启用。记录模型大小、峰值内存、端到端延迟、WER/命令准确率、LiDAR 有效点数和地图闭环误差。没有实测日志时，报告必须标记为 `not_verified`。
