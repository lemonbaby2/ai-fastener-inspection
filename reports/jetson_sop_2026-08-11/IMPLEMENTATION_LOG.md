# Jetson SOP 系统化实施日志

**日期：** 2026-08-11

**工作目录：** `/home/nvidia/ai-fastener-inspection`

**发布目标：** `https://github.com/lemonbaby2/ai-fastener-inspection`

## 1. 初始环境

| 组件 | 状态 |
|---|---|
| Jetson | Orin Nano 8GB |
| L4T | R36.4.7 |
| Ubuntu | 22.04.5 |
| CUDA | 12.6 |
| TensorRT | 10.7.0 |
| Torch | 2.5.0a0 NVIDIA Jetson build |
| OpenCV | 4.5.4，GStreamer=YES |
| Camera | IMX219 sensor 0/1 |
| Ultralytics system package | 8.3.159 |
| Virtual environment | `.venv --system-site-packages` |

## 2. 问题：DSConv 权限与权重加载

### 现象

```text
PermissionError: /usr/local/lib/python3.10/dist-packages/ultralytics/...
AttributeError: Can't get attribute 'DSConv'
```

原 patch 脚本需要修改 root 所有的 `/usr/local`，不适合生产设备。

### 修复

新增 `models/runtime_modules.py`，在进程内把 DSConv 注册到 checkpoint 保存的
`ultralytics.nn.modules.conv.DSConv` 路径。所有推理/导出入口改用运行时注册，
不再修改系统 site-packages。

### 验证

- `fastener_yolo_best.pt` 加载成功。
- 12 类名称加载正确。
- 参数量 2,749,817（加载会话输出）。

## 3. 问题：TensorRT Builder 内存不足

### 现象

640 ONNX 构建时出现：

```text
NvMapMemAllocInternalTagged ... error 12
```

首次 Builder 使用默认 `avgTiming=8`，在 8GB 统一内存和桌面负载下长时间
profiling，并重复跳过 Cask GEMM tactic。

### 修复

新增 `scripts/export_jetson_engine.py`：

1. PT -> ONNX 在独立 CPU 进程执行。
2. 退出 PyTorch 进程后再启动 `trtexec`。
3. 使用 320 静态输入和 512 MiB workspace。
4. 使用 `avgTiming=1`、builder level 0、maxAuxStreams 0。
5. 保留 `.raw.engine` 供 `trtexec`。
6. 给应用 `.engine` 添加 Ultralytics 类别元数据头。

### 验证

- ONNX：10.6 MB，导出成功。
- raw engine：约 9.8 MB，44.75 秒完成构建。
- TensorRT 原生 throughput：293.863 qps。
- 平均 GPU Compute Time：3.394 ms。
- engine 与 PT 均恢复相同 12 类名称。

## 4. IMX219 与实时推理

### 相机验证

`nvarguscamerasrc sensor-id=0` 使用 30 帧 `fakesink` 测试，正常 EOS 并释放
Argus。OpenCV 构建确认 `GStreamer: YES`。

### PyTorch 验证

- 640 输入在 Firefox/桌面高内存占用下 CUDA OOM。
- 320 输入现场图片 CUDA 推理成功。
- IMX219 + PT + SOP 320 输入连续 10 帧成功。

### TensorRT 验证

- 带元数据 engine 完成现场图片推理。
- IMX219 + TensorRT + SOP 连续 30 帧成功。
- 端到端平滑 FPS：约 30.9。

## 5. SOP 功能实现

新增模块：

- `sop/core.py`：归一化 ROI、有序 FSM、dwell 去抖和异常事件。
- `sop/reporting.py`：本地 JSONL 与可选 MES HTTP POST。
- `sop/torque_udp.py`：非阻塞电批 Torque/Angle JSON UDP 输入。
- `run_sop_inspection.py`：IMX219、YOLO、ROI overlay、SOP 和 QC 主程序。
- `configs/sop_station.json`：S01/S02/S03、类别和终检配置。

状态机支持：

- `step_complete`
- `sop_complete`
- `wrong_order`
- `tightening_failed`
- `torque_position_mismatch`
- `reset`

## 6. 测试

`python -m unittest discover -s tests -v`：5/5 通过。

覆盖：

- S01 -> S02 -> S03 正常路径。
- 跨步不推进状态。
- Torque NG 不推进状态。
- 等待外部扭矩结果。
- JSON 配置加载与 ROI 像素转换。

全部改动脚本通过 `py_compile`，`git diff --check` 无空白错误。

## 7. 可视化服务运行记录

GUI 首次使用 1280×720 时 Argus 因统一内存紧张失败。改为 640×360 后可启动，
但 user systemd 最初优先加载 `.venv` 内 Ultralytics 8.4.0，造成 Torch/NumPy
ABI 错误：

```text
TypeError: expected np.ndarray (got numpy.ndarray)
```

向 service 显式传入 Jetson 系统 `PYTHONPATH` 和 CUDA `LD_LIBRARY_PATH` 后，
系统 Ultralytics 8.3.159、NumPy 1.23.5 和 NVIDIA Torch 组合加载成功。

服务持续运行后仍记录 Argus `InsufficientMemory`。根因是 Firefox 多进程、
GNOME、远程桌面等与 CSI/TensorRT 共享 8GB 内存。报告生成前已停止服务，避免
相机处于错误状态。

生产结论：不要把带完整浏览器的桌面会话作为长期运行环境，应使用最小化
systemd 服务、内存阈值和 Argus 重启策略。

## 8. 精度与可信度说明

- clean mAP@0.5:0.95 = 0.9257 ± 0.0036 来自上游 clean test。
- 实时框的 confidence 不是 mAP。
- 当前工件的现场精度尚未验证，因为没有现场标注测试集。
- `8R` 在 clean subset 中为 0 个实例，不能声称其 clean-test 精度。
- 现有模型没有 `tool_tip`，不能自动证明拧紧动作完成。

## 9. GitHub 发布记录

- GitHub CLI 2.97.0 安装在用户目录。
- 授权账号：`lemonbaby2`。
- 发布方式：fork `hafizradzi8901/ai-fastener-inspection`。
- 上游 remote：`origin`。
- 用户 fork remote：`lemonbaby2`。
- 仓库：`https://github.com/lemonbaby2/ai-fastener-inspection`。

发布不包含 `.venv`、TensorRT engine、ONNX、运行日志、设备凭据或本机临时
文件。engine 必须在目标 Jetson/TensorRT 版本上重新生成。

## 10. 后续任务

1. 现场采集并标注 `tool_tip`、手部遮挡和三颗螺钉数据。
2. 建立按工件/批次分组的 clean test，避免相邻视频帧泄漏。
3. 对接真实电批协议和 MES API 契约。
4. 实现 MES 离线队列重传和幂等键。
5. 增加 Argus watchdog、内存保护与自动恢复。
6. 进行现场节拍、漏检率、误拦截率和 GR&R 验收。
