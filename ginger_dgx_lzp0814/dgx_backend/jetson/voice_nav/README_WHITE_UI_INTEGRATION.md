# V11 白底前端整合说明

本版本将上传 ZIP 中可验证的 `source/dgx_dashboard/web` 页面资源整合到仓库 `dgx_backend/web`：

- 白底 Ginger Lab / RoboStudio 信息架构和页面布局保留。
- fleet 分支的 `/api/fleet`、设备切换、相机、LiDAR、地图、任务、审计和安全接口继续作为后端唯一数据来源。
- 当前活动设备由 `X-Ginger-Robot-Id` 传递；页面显示实时、缓存、离线和模拟状态的区别。
- Jetson203 状态条显示语音解析和 2D LiDAR 建图是否已现场验证，VLA 明确不进入执行链。
- 旧 portable `.exe` 仅作为 V11 参考运行时；V12 Qt 必须从仓库 `windows_app` 源码重新构建。

启动后端：

```bash
cd dgx_backend
python3 app.py --host 0.0.0.0 --port 8877
```

浏览器访问 `http://<DGX-or-Jetson>:8877/`。点击“地图管理 / 实时建图与航点巡航 / 开始建图”前，必须先在 Jetson 运行 `verify_mapping_services.sh` 并确认真实 `/scan`、odom、TF 和物理急停均正常。
