# Ginger Lab V12 构建与现场交接记录（2026-08-12）

## 已完成的 PC 侧工作

- Qt 6.8 MSVC 2022 Release 构建通过，产物为 `DGX_Platform_Console.exe`。
- Qt 页面测试在 Windows 平台插件下 `36 passed, 0 failed`。测试关闭网络和音频采集，避免把缓存或模拟设备当成实机证据。
- 修复 `Severity` 状态模型缺少头文件导致的编译错误。
- 修复语音页、SLAM 页和底盘/关节页的 Qt `QGroupBox` 完整类型依赖。
- 学生登录固定进入“课程与任务”，课程班级和 18 周实训任务使用独立导航入口。
- 设备页的链路、状态桥、最近障碍、关节数量和控制模式初始显示“等待实机”，只在网关快照刷新后显示数据。
- Jetson/Ginger01 统一使用当前有线拓扑：Jetson `192.168.1.203`，Ginger01 `192.168.1.200`，DGX Spark `192.168.1.217`。
- 新增 `record_slam_bag.sh`：要求实时 `/scan`、`/odom`、`/tf` 存在，录制 `/tf_static`、`/map`、`/cmd_vel` 并生成 SHA256 清单。
- 新增 `backup_rosbag_to_dgx.sh`：通过交互式 SSH/rsync 按设备和日期备份到 DGX `/home/nvidia/slam_bags`。

## 必须现场完成的步骤

1. 在 PC 上确认三台主机的 ping 和 TCP 22；Jetson、Ginger 的密码只在交互式 SSH 提示中输入。
2. 登录 Jetson，运行 `remote_inventory_jetson203.sh`、`verify_usb_headset.sh`、`verify_lidar_ros.sh` 和 `verify_mapping_services.sh`。
3. 只有 `/scan`、`/odom`、`/tf` 新鲜且 TF 对齐，才启动 `slam_toolbox`（ROS2）或 `slam_gmapping`（ROS1 fallback）。
4. 在无障碍区域先做停止、短脉冲和读回测试；语音转写必须经过确定性白名单和人工确认，不能直接执行下载或回放音频。
5. 建图完成后执行 `record_slam_bag.sh`，再使用 `backup_rosbag_to_dgx.sh` 归档；RViz/App 只标记真实新鲜数据为实时。
6. SenseVoice Small/Whisper Small INT8 和 YOLO nano ONNX/TensorRT 在 Jetson 上逐项部署；VLA 不部署，VLM 仅 advisory/shadow。

## 当前限制与证据口径

- PC 当前可用的是 DGX 的既有 SSH 身份；Jetson/Ginger SSH 尚未取得非交互公钥登录证据。
- 因此 USB 耳机、真实 `/scan`、SLAM 地图、相机帧和实体动作在现场验收表中保持 `not_tested`，不使用演示数值替代。
- 不提交密码、私钥、token、模型权重、原始 rosbag 或学校数据库凭据。
