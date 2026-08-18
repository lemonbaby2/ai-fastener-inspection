# 2026-08-12 Jetson203 / Ginger01 部署记录

## 目标

将 V12 Ginger Lab 的可迁移部分部署到 `nvidia@192.168.0.203`（Jetson，Ginger01 直连），优先启用轻量语音交互、确定性多语言命令解析和 2D LiDAR 定位/导航；VLA 不部署、不启动。USB 耳机作为 Jetson 的采集设备，解析结果仍必须经过 App/后端 Task Orchestrator 与安全仲裁。

## 源码分析结论

V11 交付包 `Ginger_DGX_OpenLab_V11_StatusLearning_RoboStudio_LZP_20260810_Full_Deliverables.zip` 含 Windows portable/installer、Qt 运行库、文档、模型报告和 source 快照。DGX TensorRT engine、CUDA 驱动层不能直接复制到 Jetson；只迁移 ONNX/配置/词表/容器源码，在 Jetson 的 JetPack/L4T 环境重新构建 engine。当前 V12 分支基于 `origin/feature/fleet-3ginger-direct-20260810`，未合并 `master`。

仓库原有 `dgx_backend/jetson` 已提供 Dashboard、网络配置和模型迁移骨架。本次新增 `dgx_backend/jetson/voice_nav`：

- `model_manifest.json`：Ginger01、Jetson203、VLA 明确关闭、SenseVoice/Whisper、2D LiDAR 候选话题。
- `voice_command_router.py`：中/粤/英白名单转写解析，只输出 `command_id`，不直接发送动作。
- `verify_usb_headset.sh`：ALSA/Pulse/USB 检查与 16 kHz 单声道 5 秒录音。
- `verify_voice_command_loop.sh`：多语言解析回归检查，不触发机器人动作。
- `verify_lidar_ros.sh`：检查 `/scan`、`/scan_filtered`、`/lidar/scan`、odom、TF、map 和 RViz2。
- `docker-compose.voice-nav.yaml` / `Dockerfile.voice-router`：启动轻量命令路由器，ASR/SLAM 镜像按 JetPack/ROS 版本另行启用。

## 现场部署顺序

1. 在 PC 上执行 `Test-NetConnection 192.168.0.203 -Port 22`。本次自动探测超时，未声称 Jetson 已在线；需确认网线/Wi-Fi、PC 路由和 Jetson 地址后再登录。
2. 交互式登录：`ssh nvidia@192.168.0.203`。密码只在终端输入，不写日志。
3. 运行仓库 `inventory_jetson.sh`，保存内存、磁盘、L4T、Docker、USB、音频、ROS 话题报告。
4. 将 `voice_nav` 目录复制到 Jetson，执行 `install_voice_nav_edge.sh`；首次运行会生成本地 `runtime.env`，填写实际 Ginger 控制桥地址，不提交该文件。
5. 执行 `verify_usb_headset.sh`，确认 capture device、WAV 文件非空、16 kHz 可录音；没有麦克风或权限异常时停止，不进入真实动作。
6. 启动匹配的 SenseVoice Small/Whisper Small ONNX 服务，把转写 POST 到 `http://127.0.0.1:18091/api/command/parse`。未知语句返回 422，不能转成动作。
7. 执行 `verify_voice_command_loop.sh`，确认停止、左右转、直行、建图、视觉命令的 JSON 映射；该脚本不调用机器人。
8. 执行 `verify_lidar_ros.sh`，确认真实 scan 有消息、时间戳持续变化、TF/odom 可用、`rviz2` 可启动。无有效点云或地图时，导航应被安全门拒绝。
9. 在 Windows App 选择 Ginger01/Jetson203，先查看 `/api/health`、`/api/state`、`/api/safety/status`，完成现场安全确认后只做低速、短时动作验收；急停始终优先。

## 精度与资源记录要求

首次部署不得填写估算精度。应记录：ASR WER/CER、20 条中/粤/英命令准确率与拒识率、端到端语音延迟、模型磁盘大小、`tegrastats` 峰值内存、LiDAR 有效点数/频率、SLAM 回环误差和导航成功率。建议单服务启动，ASR INT8/FP16 与 2D SLAM 优先；YOLO 按需启用。DGX 负责训练、导出和评测，Jetson 负责重建 TensorRT engine 与边缘推理。

## 未完成/阻塞项

- `192.168.0.203:22` 在本次 PC 自动探测中超时，尚未取得现场硬件日志。
- USB 耳机、ASR 模型文件、Ginger01 ROS 话题和实际控制桥地址尚未现场验证。
- Qt Release 重新生成阶段失败，需在安装了 Qt 6.8 MSVC x64、VS2022 和 Ninja 的终端重新配置后编译；现有 V11 installer/portable 不能冒充本次 V12 构建产物。
- VLA、FAST-LIVO2、3DGS/4DGS 仍是 DGX 训练/预览范围，不标记为 Jetson 实时完成。

## 安全边界

密码、私钥、token、学校数据库凭据、实际 rosbag 和模型权重不进入 Git 或交付压缩包。停止/急停在锁定时可用；离线、状态过期、近障、无有效 scan、未解锁和控制桥异常时拒绝运动。
