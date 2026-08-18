# V12 整合版 — Ginger01 ROS2 实机动作 + 前后端整合

**分支**: `lzp/20260811-app-v12-frontend-backend-integration`（独立分支，不合并 master）
**日期**: 2026-08-12
**整合人**: 李梓鹏

---

## 一、本版本做什么

以 `feature/fleet-3ginger-direct-20260810` 为基线，把 V11 的教学状态流程（七步状态链）、
参考界面（白底 Ginger Lab 8 大导航）与 **ginger01 实机 ROS2 动作能力**整合到统一目录：

- Web 前端（`dgx_backend/web`）：8 大业务导航 + 3 个新视图（底盘与关节 / 视觉与相机 / 语音与文本）
- Windows Qt App（`windows_app`）：8 大导航 + 3 个新页面（SpeechText / SlamMap / ChassisJoint）
- 后端（`dgx_backend`）：新增 `fleet/ginger01_ros2_action_bridge.py` 实机桥接服务，
  `fleet/robots.yaml` 新增 `robot_07`（ginger01-ros2 → 192.168.0.203:8890）
- 保留急停、离线、状态过期、运动租约互斥、scan 新鲜度等安全门

## 二、ginger01 实机动作探索结论（2026-08-12 现场实测）

| 能力 | 实测结果 |
|---|---|
| 底盘 | SLAMTEC Mercury X1 全向轮（ROS2 Humble） |
| /cmd_vel 前进 | ✅ 实测位移 +0.097 m（2s @ 0.15 m/s） |
| /cmd_vel 旋转 | ✅ odom yaw 变化（链路生效） |
| /cmd_vel 平移 | ✅ 链路可用（全向轮，velocity_smoother 限速） |
| 雷达 /scan | ✅ 18.7 Hz 实时 |
| odom | ✅ /mercury/chassis/odom, /odom 实时 |
| AMCL 定位 | ✅ /amcl_pose 有输出 |
| Nav2 actions | ✅ navigate_to_pose / spin / backup / drive_on_heading / follow_waypoints |
| 上半身/头部/手势模板 | ❌ 本 Jetson 无 upper_body 节点，未部署（不伪装） |

详细记录见：
- `Ginger01_实机动作测试记录_2026-08-12.xlsx`（30 条命令逐一标注实测结果）
- `ginger01_action_report.md`

## 三、实机桥接服务（部署在 Jetson 192.168.0.203）

```bash
# 上传（凭据仅在交互提示输入）
scp dgx_backend/fleet/ginger01_ros2_action_bridge.py nvidia@192.168.0.203:/tmp/

# 启动（systemd 用户级，SSH 退出后仍存活）
ssh nvidia@192.168.0.203
systemd-run --user --unit=ginger01-bridge --collect \
  python3 /tmp/ginger01_ros2_action_bridge.py --port 8890

# 验证
curl http://127.0.0.1:8890/api/ginger01/health
```

### 桥接 API（与 Excel 命令集一致）

| 端点 | 说明 |
|---|---|
| `POST /api/manual/pulse` | 前进/后退/平移/旋转脉冲（带 scan 安全门） |
| `POST /api/navigation/cmd` | Nav2 action：spin / navigate_to_pose |
| `POST /api/navigation/velocity` | 连续速度 |
| `POST /api/safety/estop` | 零速急停 |
| `POST /api/slam/standard/start\|stop\|export` | 建图委托 slam_toolbox |
| `/api/upper_body/*` | 返回 501 未部署（不伪装执行） |

## 四、App 接入链路

```
Web/Qt App → DGX 后端 /api/manual/pulse
           → forward_action(robot_id)
           → transport_for("robot_07") → http://192.168.0.203:8890
           → ginger01_ros2_action_bridge → /cmd_vel / Nav2 action
```

- `robots.yaml` 已新增 `robot_07`，`enabled: true`
- Web 端设备切换列表会自动出现 ginger01-ros2
- Qt App 顶部设备下拉选择 robot_07 后，底盘/导航动作转发到实机桥

## 五、目录结构

```
dgx_backend/
  fleet/ginger01_ros2_action_bridge.py   # 新增：Jetson 实机桥
  fleet/robots.yaml                      # 新增 robot_07
  web/index.html, app.js, styles.css     # 8 大导航 + 3 新视图
windows_app/
  src/pages/speechtextpage.{h,cpp}       # 新增：语音与文本
  src/pages/slammappage.{h,cpp}          # 新增：SLAM 与地图
  src/pages/chassisjointpage.{h,cpp}     # 新增：底盘与关节
  src/appshell/mainwindow.{h,cpp}        # 8 大导航 + 新页注册
  src/pages/basepage.{h,cpp}             # 新增 setPill 辅助
  src/ui/uifactory.cpp                   # kvValueLabel objectName
  tests/test_pages_ui.cpp                # 适配新导航名
docs/
  build-artifacts-reference/             # 历史构建产物快照（不入库）
```

## 六、安全边界（保留）

- 急停优先级最高（/api/safety/estop 零速 3 次）
- 每次运动前检查 /scan 新鲜度；近障 < 0.22 m 硬停，< 0.60 m 方向拦截
- 运动租约互斥（同一时刻仅一台设备可解锁）
- 离线 / 状态过期不开放控制
- upper_body 未部署的接口返回 501，不伪造执行
- 图片中的示例数值不伪装为实机数据（实机数据以本次测试记录为准）

## 七、构建与测试

```bash
# Qt App（需 VS + Qt 6.8 + OpenCV）
cd windows_app
cmake -B build -DVSROOT=D:/OPENCV -DQTDIR=D:/Qt/6.8.0/msvc2022_64
cmake --build build --config Release
ctest --test-dir build -C Release

# 后端
python dgx_backend/app.py
```

## 八、Git 推送（独立分支，不合并 master）

```bash
git add -A
git commit -m "V12: Ginger01 ROS2 实机动作整合 + 8大导航前后端"
git push origin lzp/20260811-app-v12-frontend-backend-integration
```
