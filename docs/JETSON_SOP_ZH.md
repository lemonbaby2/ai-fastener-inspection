# Jetson Orin Nano 8GB 螺钉 SOP 部署

本文档对应本机已验证的环境：Jetson Orin Nano 8GB、L4T R36.4.7、CUDA
12.6、TensorRT 10.7、IMX219 和带 GStreamer 的 OpenCV 4.5.4。

## 已验证结果

- `fastener_yolo_best.pt` 可通过项目内 DSConv 注册加载，不修改
  `/usr/local/lib/python3.10/dist-packages/ultralytics`。
- IMX219 sensor 0 的 Argus/GStreamer 1280x720 数据链验证通过。
- PyTorch CUDA 在 `imgsz=320` 下完成现场图片和 CSI 实时推理。
- `fastener_yolo_best.onnx` 已在 CPU 阶段导出成功。
- TensorRT 10.7 FP16 engine 构建成功，原生网络平均 GPU 时间约 3.39 ms。
- IMX219 + TensorRT + YOLO + SOP 主循环连续 30 帧约 30.9 FPS。

上述 FPS 是本机当时桌面、Firefox 和远程控制软件同时运行时的实测值，
不等同于只测网络的 `trtexec` 吞吐。

## 直接运行

```bash
cd ~/ai-fastener-inspection
source .venv/bin/activate

python run_sop_inspection.py \
  --weights weights/fastener_yolo_best.engine \
  --source imx219 \
  --sensor 0 \
  --mode mouse \
  --serial DEMO-001
```

`mouse` 是工位调试模式。按 S01、S02、S03 顺序点击 ROI；跨步点击会触发
红色错序报警。按 `r` 复位，按 `q` 退出。事件写入
`logs/sop_events.jsonl`。

## ROI 标定

先固定相机、夹具、焦距和照明，再执行：

```bash
python run_sop_inspection.py \
  --source imx219 \
  --config configs/sop_station.json \
  --calibrate
```

依次框选 S01、S02、S03，按 Enter 保存。ROI 使用归一化坐标，因此
1280x720 显示和 320x320 模型输入不会混淆。

## TensorRT 重建

engine 只能在目标 Jetson/TensorRT 版本上构建。导出器把 PyTorch/ONNX 和
TensorRT Builder 放在不同进程，避免两者同时占用 8GB 统一内存：

```bash
python scripts/export_jetson_engine.py \
  --weights weights/fastener_yolo_best.pt \
  --imgsz 320 \
  --workspace-mib 512 \
  --force-onnx
```

输出文件：

- `fastener_yolo_best.engine`：带 Ultralytics 类别元数据，应用使用。
- `fastener_yolo_best.raw.engine`：原生 TensorRT，供 `trtexec` 使用。
- `fastener_yolo_best.onnx`：静态 1x3x320x320 ONNX。

不要对带元数据的 `.engine` 直接执行 `trtexec --loadEngine`。基准测试用：

```bash
/usr/src/tensorrt/bin/trtexec \
  --loadEngine=weights/fastener_yolo_best.raw.engine \
  --warmUp=500 \
  --duration=10 \
  --useCudaGraph
```

当前桌面进程占用较高时，PyTorch 640 输入会 OOM；320 已实测稳定。若要重建
640 engine，应先关闭浏览器和非必要桌面程序，再使用 `--imgsz 640` 全流程
重建，不能把 320 engine 以 640 输入运行。

## 自动 SOP 与电批信号

当前仓库预训练模型只有 8 类支架和 4 类螺母状态，不包含 `tool_tip` 或
`screwdriver_tip`。因此它可以完成紧固件检测和最终数量/异常 QC，但不能仅靠
现有权重证明某颗螺钉刚刚被拧紧。

生产自动模式需要用现场数据增加 `tool_tip` 类并重新训练，然后执行：

```bash
python run_sop_inspection.py \
  --weights weights/site_tool_tip.engine \
  --source imx219 \
  --mode tool \
  --dwell-frames 5 \
  --torque-udp-port 9900 \
  --serial PRODUCT-0001
```

电批或 PLC 向 Jetson UDP 9900 发送 JSON，例如：

```json
{"step":"S01","ok":true,"torque_nm":2.4,"angle_deg":126}
```

只有工具尖端位于当前 ROI、步骤顺序正确且 `ok=true` 时，FSM 才进入下一步。
工具在错误 ROI 会报警；扭矩步骤与视觉 ROI 不一致也会报警。

## MES 上报

加入 `--mes-url http://MES_HOST/api/fastener/events` 后，每个 SOP 事件以
HTTP POST JSON 上报，同时始终保留本地 JSONL。主要字段包括：

- `station_id`、`operation_id`、`serial`
- `event`、`step_id`、`expected_step`
- `result`、`qc_reason`、检测数量
- 电批接入时的 `torque` 原始数据

MES 地址不可用不会阻止本地追溯文件写入。正式投产前仍应补充鉴权、离线重传、
工单校验和 MES 返回码映射，这些取决于现场 MES API 契约。

## 算法链路

1. `nvarguscamerasrc` 获取 IMX219 帧，appsink 丢弃积压帧。
2. Fastener-YOLO 使用 DSConv 降低计算量，CBAM 抑制反光背景。
3. YOLO 检测紧固件状态；工具模型输出 `tool_tip` 坐标。
4. Point-in-ROI 和连续帧 dwell 去抖确定工具所在工位。
5. 有序有限状态机执行 S01 -> S02 -> S03，并锁定已完成步骤。
6. 电批 Torque/Angle 结果确认实际拧紧，视觉只确认位置和异常。
7. 最终数量/错误类别 QC 后写本地追溯并上报 MES。

## 故障定位

- `PermissionError ... ultralytics/...conv.py.bak`：不要运行 legacy patch；当前入口
  已使用 `models/runtime_modules.py`。
- `Can't get attribute 'DSConv'`：必须通过本仓库入口加载，不要直接裸调用
  `YOLO("fastener_yolo_best.pt")`。
- `CUDA error: out of memory`：先用 `--imgsz 320`，关闭 Firefox/IDE，再确认没有
  暂停的 Python 或 `trtexec` 进程。
- `Output window was closed`：是显示窗口被关闭，不代表 CSI 相机失败。
- `model has no configured tool class`：现有权重不能运行自动 tool 模式，需训练
  `tool_tip` 后再导出。
