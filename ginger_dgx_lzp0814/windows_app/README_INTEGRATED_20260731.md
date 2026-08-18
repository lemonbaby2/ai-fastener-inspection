# Ginger DGX 智能机器人雨课堂

Windows Qt6/C++17 教学平台，默认连接 DGX Spark `http://192.168.1.217:8877`。平台把课堂教学、18 周实训、机器人只读状态、视觉/语音/导航诊断、任务授权和审计放在一个桌面 App 中。

## 当前实现

- 默认使用 `HttpPlatformGateway`，实时读取 DGX `/api/health`、`/api/snapshot`、`/api/fleet`、`/api/commands`、`/api/tasks`、`/api/runtime/audit`、相机和地图接口。
- `GINGER_APP_MOCK=1` 时才使用离线 Mock，便于无机器人上课和自动化测试。
- 课程班级页提供 PPT 主屏、签到、随机点名、课堂弹幕、随堂测验和教学数据入口。
- 实训任务页提供 18 周渐进路线、周任务详情、学生二次开发 Idea、教师资料下发、学生成果回传、评分和限时控制授权。
- 教学文件真实归档到 `%LOCALAPPDATA%\GingerDGX\Ginger DGX Teaching Console\teaching_repository`，保存原文件、SHA256、`manifest.jsonl` 和 `ideas.jsonl`。
- 学生始终可以打开设备、视觉和模型实验页面进行学习和只读诊断；真实动作仍需“课程任务授权 + DGX 运行锁 + 安全仲裁”同时通过。
- 语音支持 Windows 本机录音并上传 `/api/ai/voice`；VLA 保持 shadow-only，不直接发布 `/cmd_vel` 或关节命令。
- 视觉页绘制全部 YOLO 检测框，并明确区分实时、过期缓存和源错误。无帧的 RGB/IR 不再高频重复请求 HTTP 500。
- 地图页对 `/api/map.png` 做像素有效性检查；全未知空图会阻断导航执行，不把 HTTP 200 误报成有效地图。

## 当前现场状态（2026-08-01 只读验证）

| 能力 | 状态 | 结论 |
|---|---|---|
| DGX 8877 | 在线 | Windows App 可连接 |
| Ginger 状态桥 | 在线 | 34 轴可读，部分接口延迟仍高 |
| DGX 运行锁 | `armed=false` | 观察可用，运动未解锁 |
| DGX 模型服务 | 4/4 在线 | 命令、SenseVoice、YOLO、VLA Gateway |
| 前置/场景/后置相机 | 实时 | 640×480，约 1.3/7.2/1.3 FPS |
| 3D RGB/IR | 源错误 | Ginger 相机接口 HTTP 500 |
| 深度 | 过期缓存 | 320×240，约 7.46 s 源延迟，已数小时未更新 |
| YOLO | 多目标在线 | 场景相机可同时识别键盘、鼠标、水杯等 |
| SLAM 服务 | 在线、未建图 | `mapping_started=false` |
| 地图图像 | 全未知 | 200×200、454 字节、近乎单色，禁止导航执行 |

## 构建与测试

已安装工具：

```text
Visual Studio 2022 Build Tools: E:\VS2022BuildTools
Qt 6.8.0 MSVC x64: E:\Qt\6.8.0\msvc2022_64
CMake/Ninja: Visual Studio bundled tools
```

一键构建并运行全部测试：

```bat
tools\build_windows_msvc_qt.bat
```

输出：

```text
build-msvc-qt-rainclassroom\DGX_Platform_Console.exe
```

当前回归结果：`8/8` 测试可执行程序通过，其中 UI 套件覆盖登录、角色导航、任务授权、课堂、视觉、语音、设置和教学仓库。

## 发行

生成便携版：

```powershell
powershell -ExecutionPolicy Bypass -File .\tools\package_rainclassroom_release.ps1
```

发行物位于 `release/`。`installer/advanced_installer/*.aip` 是 Advanced Installer 23.9 工程模板；当前机器未安装 Advanced Installer，因此最终一键 EXE 使用 Windows IExpress 封装便携版和 VC++ 运行库。两种打包方式共用同一套 Qt Release 文件。

## 安全边界

不要把“页面可打开”理解为“机器人运动已解锁”。停止/急停优先级最高；未授权、近障、状态过期、机器人离线、地图无效或 VLA 直接动作请求必须被拒绝。密码、token 和 SSH 凭据不写入源码、文档或 ZIP。
