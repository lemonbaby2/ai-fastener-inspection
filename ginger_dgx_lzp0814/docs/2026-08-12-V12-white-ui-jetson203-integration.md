# Ginger Lab V12 白底前端与 Jetson203 建图整合清单

## 基线

- 后端基线：`origin/feature/fleet-3ginger-direct-20260810`，没有合并 `master`。
- Windows Qt：仓库 `windows_app/` 的 V12 源码，保留多设备、状态学习、安全门和设备路由。
- Web 前端：从用户上传的 `V11_白底前端改版副本(1).zip` 的 `source/dgx_dashboard/web` 吸收白底视觉、六路相机、LiDAR 点云、SLAM、语音、课程、角色、审计和模型报告页面。
- 新增 Jetson203：`dgx_backend/jetson/voice_nav/`，目标 `nvidia@192.168.0.203`、Ginger01、USB 耳机、语音命令、2D LiDAR。

## 已集成的页面与后端

| 页面 | 前端来源/能力 | 后端接口 |
|---|---|---|
| 快速测试/工作台 | 白底 V11 工作台、状态桥、相机、点云、运行时摘要 | `/api/fleet`、`/api/fleet/{id}/snapshot` |
| 状态查看 | 学生状态学习流程、安全边界和课堂核对表 | `/api/lidar/diagnostics`、snapshot |
| 视觉与相机 | front/sence/back/rgb/depth/ir、动态帧序号、YOLO 叠加 | `/api/fleet/{id}/camera/...`、`/api/vision/objects` |
| 实时建图 | 2D LiDAR、地图、航点、开始/停止/导出 | `/api/lidar/pointcloud`、`/api/map.png`、`/robot-api/api/slam/standard/*` |
| 语音与文本 | 浏览器录音、文件上传、命令预置、多语言命令 | `/api/ai/voice`、`/api/ai/text`、`/api/commands` |
| 课程与任务 | 20/52 周课程、教师/学生/开发者上下文、成果提交 | `/api/course/ideas`、`/api/tasks` |
| 连接与审计 | 多设备切换、网络/设备信息、任务和审计日志 | `/api/fleet`、`/api/runtime/audit` |

## Jetson 建图启动路径

```text
USB/RPLIDAR -> ROS /scan + odom + TF
       -> slam_toolbox (ROS2) 或 slam_gmapping (ROS1)
       -> /map + map->odom->base_footprint
       -> Jetson Dashboard 8877
       -> Windows Qt/Web 白底地图页
```

`start_mapping_edge.sh` 会在启动前检查 `/scan`；`verify_mapping_services.sh` 记录 ROS 节点、扫描频率、地图话题、RViz 和资源。没有实时 scan、TF 或硬件时钟时，不允许把缓存地图标为实时地图。

## 语音启动路径

```text
USB headset -> SenseVoice Small/Whisper Small ASR
            -> voice_command_router:18091 (whitelist JSON)
            -> Task Orchestrator / safety gate
            -> Ginger API (only after operator confirmation)
```

VLA 未部署、未启动、未进入动作链。DGX 模型只迁移 ONNX/配置，Jetson 本机重新构建 TensorRT engine；不复制 DGX engine 或 CUDA 驱动层。

## 现场验收顺序

1. `Test-NetConnection 192.168.0.203 -Port 22`，交互 SSH 登录。
2. `inventory_jetson.sh`、`verify_usb_headset.sh`、`verify_mapping_services.sh`。
3. 只读检查 `/api/health`、`/api/state`、`/api/safety/status`。
4. 启动 `launch_edge_services.sh` 和匹配的 ASR/ROS 容器。
5. `verify_voice_command_loop.sh`，确认中/粤/英白名单解析；未知文本必须拒识。
6. `start_mapping_edge.sh`，在 RViz 固定 `map`，确认 `/scan`、TF、地图持续变化。
7. Windows App/Web 选择 Ginger01，先预览再低速动作；急停优先。

## 交付边界

本次可以交付源码和 V11 portable 运行时参考；不能在未连接 Jetson/机器人时声称 ASR、USB 耳机、RPLIDAR、SLAM 或真实动作已现场通过。密码、私钥、token、模型权重和实际 rosbag 不进入 Git。
