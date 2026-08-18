# Ginger01 / Jetson203 现场动作验收

本文件是串行验收规程，不是自动驾驶脚本。每条命令必须由现场操作员在空旷区域、可触达物理急停、低速和单动作条件下执行；执行前后都要保存 `/api/ginger01/health`、状态桥、LiDAR、odom、TF 和急停回读。任何一项不满足，结果写为 `not_tested`，不得改成“成功”。

## 0. 现场前置门

1. `ssh nvidia@192.168.1.203` 交互登录成功。
2. `remote_inventory_jetson203.sh` 已生成内存、磁盘、USB 耳机和 ROS 话题日志。
3. `GET http://192.168.1.203:8890/api/ginger01/health` 返回 `ok=true`。
4. `GET /api/ginger01/capabilities` 确认命令集与 `upper_body=not_deployed` 的事实。
5. `/scan`、odom、`map->odom->base_link` TF 均实时，`use_sim_time` 不得为 true。
6. 物理急停可触达，区域清空，动作速度限制保持默认值。

## 1. 建议执行顺序

`emergency_stop` -> `stop` -> `lock` -> 读取状态 -> 解锁并二次确认 -> `move_forward_slow` -> `stop` -> `turn_left` -> `stop` -> `strafe_left` -> `stop` -> `move_backward_0_5m` -> `stop` -> `rotate_left_15` -> `stop` -> `start_mapping` -> RViz 观察 -> `save_map`。

每个运动动作只执行一次。记录 HTTP 响应、动作持续时间、执行前后 odom 位姿、最近障碍距离、急停状态和异常。上半身、抓取、命名航点和感知命令在发现真实桥与回读前仅能做 preview/read-only。

## 2. USB 耳机验收

`arecord -l` 必须出现 capture device，`aplay -l` 必须出现 playback device；录制 5 秒 WAV 文件大小大于 0，播放无削波。随后使用 SenseVoice/Whisper 得到转写文本，再调用确定性白名单解析器。解析器只输出 `command_id`，不直接发布 ROS 动作；动作仍经 DGX/Jetson 安全仲裁和人工确认。

## 3. 当前阻塞记录（2026-08-13）

- PC -> `192.168.1.203:22` 和 Ginger01 `192.168.1.200:22` 在当前复测中 TCP/ARP 不可达。
- DGX `192.168.1.217:22` 当前连接超时。
- 因此 USB 设备、Jetson 内存、ROS `/scan`、相机和动作回读均为 `not_tested`。
- 这些阻塞解除并取得日志后，才允许把 Excel 的“动作实测回读”逐行更新。
