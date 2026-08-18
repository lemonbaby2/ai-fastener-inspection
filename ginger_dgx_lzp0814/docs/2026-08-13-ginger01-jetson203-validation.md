# 2026-08-13 Ginger01 / Jetson203 交付与诊断记录

## 目标

将 V11 白底前端作为界面基线，接入 V12 的真实后端、多设备路由、命令库、语音解析和 2D LiDAR 建图入口；从 DGX Spark 选择适合 8GB Jetson 的轻量模型。VLA 不部署，VLM 只作为候选的只读建议服务。

## 代码变更

- `dgx_backend/app.py`: 新增 `GET /api/edge/models`，向白底页面公布 Jetson 8GB 预算、ASR/VLM 候选、slam_toolbox 优先级和 VLA 禁用状态。
- `dgx_backend/web/index.html` / `app.js`: 模型页展示真实部署证据级别与 Jetson 模型预算，不再显示“VLA 在线”假状态。
- `dgx_backend/fleet/ginger01_ros2_action_bridge.py`: 增加 `/api/health`、`/api/capabilities` 兼容入口；`/api/manual/pulse` 接受 Excel 使用的 `linear_x/linear_y/angular_z/duration_sec`，保留限速、LiDAR 安全门和急停。
- `dgx_backend/tests/test_app.py`: fleet 断言从固定 6 台改为“6 台传统配置 + 明确的 robot_07 Ginger01 ROS2 边缘设备”。测试不再因新增设备而失真。
- `dgx_backend/jetson/voice_nav/model_manifest.json`: 固化 8GB 预算。优先 slam_toolbox，第二 SenseVoice Small INT8，第三 SmolVLM-256M 候选；VLA disabled。
- `dgx_backend/jetson/voice_nav/prepare_edge_model_bundle.sh`: DGX 只导出可迁移元数据/权重，禁止复制 DGX TensorRT engine；目标 Jetson 必须按 JetPack/L4T 重建。
- `dgx_backend/jetson/voice_nav/remote_inventory_jetson203.sh`: 现场登录后采集 `free/df/lsusb/arecord/aplay/tegrastats/ros2 topic list/ros2 topic hz /scan`。
- `tools/build_action_validation_workbook.py`: 根据命令库生成新的 Excel，保留原始工作表并追加 V12 实际命令映射、Jetson203 现场验收、USB 音频验收、动作实测回读、Jetson8GB模型预算。

## 模型选择

| 组件 | Jetson 8GB策略 | 证据 |
|---|---|---|
| 2D SLAM | 原生 ROS2 `slam_toolbox`；ROS1 时用 `slam_gmapping` | 必须有实时 `/scan`、odom、TF；缓存/仿真拒绝建图 |
| 语音 | SenseVoice Small INT8（或 Whisper Small INT8）+ 白名单解析 | 估计权重约 380MB，实际需现场清单确认 |
| VLM | SmolVLM-256M INT4/FP16 候选，只读/建议 | 估计权重约 900MB，未取得 DGX 权重，状态 candidate_not_verified |
| VLA | 不部署 | 不进入 `cmd_vel` 或关节执行链 |

## 网络与现场证据

当前拓扑：Jetson `192.168.1.203`，Ginger01 原厂主机 `192.168.1.200`，PC 有线地址 `192.168.1.201`。2026-08-13 复测中两台目标的 TCP/ARP 均不可达，尚未读取 Jetson 的 USB 耳机、内存、磁盘、GPU 或 ROS 话题，因此不声称语音或动作已现场通过。

PC 网络证据：`以太网`（192.168.1.201）当前为 `Disconnected`，WLAN（192.168.1.40）为 `Connected`；同一网段同时存在两个接口会造成路径选择歧义。重新插入 RJ45 后应确认以太网为 `Connected`，临时关闭 WLAN 或提高有线接口优先级，再清理 ARP 缓存并重测 `.203` 和 `.200`。

## 验证命令

```bash
ssh nvidia@192.168.1.203
chmod +x remote_inventory_jetson203.sh verify_usb_headset.sh verify_voice_command_loop.sh verify_lidar_ros.sh verify_mapping_services.sh
./remote_inventory_jetson203.sh ~/ginger-v12/jetson203-inventory.txt
curl -fsS http://127.0.0.1:8890/api/ginger01/health
curl -fsS http://127.0.0.1:8890/api/ginger01/capabilities
```

完成前置门后，按 `FIELD_ACTION_VALIDATION.md` 串行验收动作；每行结果写入 `Ginger01_V12_命令与Jetson203现场验收_2026-08-13.xlsx`。

## 交付边界

源码包、V11 白底前端、API 和脚本可以在没有现场 SSH 的情况下交付；模型权重、USB 音频和实机动作回读不能从 PC 端伪造。所有密码仅供交互登录，不进入 Git、Excel、日志或压缩包。
