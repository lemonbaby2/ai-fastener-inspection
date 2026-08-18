# Ginger 学生应用层 SDK

`ginger_student_sdk.py` 是面向课程学生的第二层库。底层 `ginger_dgx_client.py` 负责 HTTP 传输，DGX 的 Task Orchestrator 和 Safety Controller 负责命令解析、状态机、近障/急停/状态过期检查和审计。学生代码只需要调用 `forward()`、`look_left()`、`photo()`、`lidar()` 等稳定方法，不需要知道 Ginger IP、HTTP 路径、ROS 话题或 `cmd_vel` 字段。

## 快速开始

```powershell
$env:GINGER_DGX_ENDPOINT = "http://192.168.1.217:8877"
python examples/student_week02_base_control.py
```

所有运动方法默认是预览模式。教师完成现场检查并在平台安全面板解锁后，学生作业才可以显式请求：

```python
from ginger_student_sdk import StudentGingerApp

ginger = StudentGingerApp()
result = ginger.forward(0.5, execute=True, confirm=True)
print(result)
```

`execute=True` 不等于绕过安全门：未解锁、近障、状态桥离线、雷达过期或地图/TF 不可用时，DGX 会拒绝动作并留下审计记录。`emergency_stop()` 和 `stop()` 可在锁定状态下使用。

## 课程建议

- 第 2 周：预览 `forward`、`look_left`，阅读规范化任务 JSON。
- 第 5-6 周：在教师监督下执行低风险动作，并比较请求、回读和拒绝原因。
- 第 9 周：`photo`、`objects`，将图片和 YOLO 结果写入实验报告。
- 第 13 周：先检查 `lidar()`、`pointcloud()` 的 `trusted` 和 `source_kind`，再讨论建图。

SDK 不承诺 FAST-LIVO2、3DGS、VLA 或导航已经完成实机验收；这些能力必须以平台返回的真实性字段和现场回归记录为准。
