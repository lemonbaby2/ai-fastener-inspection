# Jetson 工业螺钉 SOP 检测系统报告

**报告日期：** 2026-08-11

**目标硬件：** Jetson Orin Nano 8GB + IMX219

**模型：** Fastener-YOLO（YOLOv8n + DSConv + CBAM）

**目标流程：** S01 -> S02 -> S03 顺序防错、紧固件终检、MES 追溯

## 1. 结论摘要

本次已打通以下可运行链路：

```text
IMX219 -> Argus/GStreamer -> OpenCV -> TensorRT FP16
       -> Fastener-YOLO -> ROI/SOP FSM -> 本地日志/MES 接口
```

已验证 Fastener-YOLO PT 权重加载、CPU ONNX 导出、Orin 本机 FP16 engine
构建、IMX219 数据链、TensorRT 实时推理、S01/S02/S03 状态机、错序报警、
MES JSON 上报接口及电批 UDP 数据入口。

当前预训练权重没有 `tool_tip` 类，因此现阶段可用于紧固件类别/状态检测和
鼠标调试 SOP；生产自动判定还需要现场工具尖端数据和电批 Torque/Angle 信号。

## 2. 精度证据

### 2.1 核心指标

| 指标 | 数值 | 数据范围 |
|---|---:|---|
| clean mAP@0.5 | 0.9950 | 586 张 group-disjoint clean test |
| clean mAP@0.5:0.95 | 0.9257 ± 0.0036 | 3 个训练种子 |
| 原 image-split mAP@0.5:0.95 | 0.9099 | 存在 capture-session leakage |
| 参数量 | 2.75 M | Fastener-YOLO |
| GFLOPs | 3.66 | 640 基准配置 |
| 15 W FP16 TensorRT | 59.2 ± 0.4 FPS | 上游 Jetson 基准 |
| MAXN FP16 TensorRT | 73.8 ± 0.2 FPS | 上游 Jetson 基准 |
| 本次本机 raw engine GPU mean | 3.39 ms | 320×320，`trtexec` |
| 本次 IMX219 + TRT + SOP | 30.9 FPS | 30 帧端到端冒烟验证 |

精度来源为 `leakage_analysis/comparison_clean_vs_leaky.csv` 和
`docs/RESULTS.md`。Jetson 三功耗档来源为 `results/jetson_trt_fp16_*.csv`。

![Accuracy comparison](figures/01_model_accuracy_comparison.png)

### 2.2 精度与模型规模

Fastener-YOLO 的定位不是最高精度模型，而是适合边缘部署的折中方案：相对
YOLOv8n 少 8.6% 参数、少 10.7% GFLOPs，clean mAP@0.5:0.95 低 0.45 个百分点。
YOLOv8s 精度更高，但模型规模和计算量明显更大。

![Efficiency tradeoff](figures/02_accuracy_efficiency_tradeoff.png)

### 2.3 数据覆盖限制

clean test 中 `8R` 类实例为 0，因此不能从该 clean subset 声称 `8R` 的现场
精度。类别数量图只表示测试覆盖，不是 per-class AP。

![Class coverage](figures/04_clean_test_class_coverage.png)

### 2.4 置信度不等于精度

实时框上的 `0.xx` 是单次预测置信度，不是 mAP，也不是工位合格率。置信度
分布可以用于选择阈值；真实现场精度必须使用现场相机、产品、光照下的标注数据
重新计算 Precision、Recall、mAP 和漏检率。

![Confidence distribution](figures/source_figure_4_3_confidence_distribution.png)

## 3. Jetson 性能

![Power performance](figures/03_jetson_power_performance.png)

本次生成的 320 静态 engine 是为当前 8GB 桌面负载准备的本机制品。发布的
59.2/73.8 FPS 来自上游固定基准，不能与本次 30.9 FPS 直接等同，因为本次还
包含 CSI 获取、颜色转换、OpenCV、NMS、绘制和 SOP 逻辑。

当前 Firefox、GNOME、远程控制工具占用大量统一内存。640 PT 推理和长时间
Argus GUI 运行都出现过 OOM。生产部署应使用最小化系统服务、关闭浏览器，并
增加 watchdog 和相机恢复策略。

## 4. SOP 算法

![SOP state machine](figures/05_sop_state_machine.png)

SOP 核心由以下算法组成：

1. Fastener-YOLO 检测支架与紧固件状态。
2. 工具模型输出 `tool_tip` 坐标。
3. Point-in-ROI 判断工具属于 S01、S02 或 S03。
4. 连续帧 dwell 去抖，避免闪烁检测触发步骤。
5. 有序有限状态机只允许当前步骤前进。
6. 未来 ROI 触发 `wrong_order`；电批 NG 触发 `tightening_failed`。
7. 最终用正常紧固件数量和错误/倒装类别执行 QC。
8. 所有事件写 JSONL，并可通过 HTTP POST 上报 MES。

视觉只证明工具位置和可见状态。实际拧紧必须由电批 Torque/Angle 或 PLC
结果确认，不能用 Nut 检测框替代拧紧结果。

## 5. 工业部署架构

![Deployment architecture](figures/06_deployment_architecture.png)

推荐生产接口：

- 相机：IMX219 或工业全局快门相机，固定曝光、焦距和光源。
- 推理：Jetson 本机 TensorRT FP16 engine。
- 电批：UDP/OPC UA/Modbus TCP 输入步骤、Torque、Angle 和 OK/NG。
- MES：HTTP JSON，包含 station、operation、serial、step、result 和时间戳。
- 追溯：本地 JSONL 队列，MES 离线时可重传。
- 安全：视觉结果只作为工艺防错输入，电气互锁由 PLC/安全控制器实现。

## 6. 可视化方案

### 6.1 工人界面

实时画面应显示：

- 当前要求步骤：黄色 ROI。
- 已完成步骤：绿色 ROI。
- 未到步骤：灰色 ROI。
- 错序/扭矩失败：红色 ROI 和状态横幅。
- YOLO 框：类别与置信度。
- 工位状态：READY、S01、S02、S03、FINAL QC、PASS/FAIL。
- 性能：FPS；诊断页再显示温度、内存和相机状态。

界面不应把 mAP 固定写成实时“精度”。mAP 属于离线验证；实时只显示检测
置信度和当前工件流程结果。

### 6.2 工程看板

建议 MES/Andon 看板显示：

- 当班产量、PASS/FAIL、错序次数、Torque NG 次数。
- 每颗螺钉 Torque/Angle 趋势及上下限。
- 每类缺陷数量、漏检复核量和人工返修量。
- FPS、p95 延迟、GPU 温度、内存和相机重连次数。
- 模型版本、engine SHA256、ROI 配置版本和工单号。

## 7. 验证矩阵

![Validation matrix](figures/07_runtime_validation_matrix.png)

`PASS` 表示本次会话直接运行验证；`PENDING` 表示必须取得现场数据或接口契约。

## 8. 原项目可视化图集

### 数据样例

![Dataset samples](figures/source_figure_3_2_dataset_samples.png)

### 模型结构

![Backbone](figures/source_figure_3_5_fastener_yolo_backbone.png)

### 缺陷分类

![Defect taxonomy](figures/source_figure_3_x_defect_taxonomy.png)

### Pareto 前沿

![Pareto](figures/source_figure_4_1_pareto_master.png)

### 训练收敛

![Training](figures/source_figure_4_2_training_convergence.png)

### 定性检测结果

![Qualitative](figures/source_figure_4_4_qualitative.png)

## 9. 投产前必须完成

1. 采集实际工件、工具、手部遮挡、反光、不同班次照明数据。
2. 增加 `tool_tip` 类并做 group-disjoint train/val/test。
3. 以螺钉级统计漏检、误触发、错序拦截率和 Torque NG 一致率。
4. 固化 ROI 与产品型号映射，增加工装偏移或基准点配准。
5. 对接真实 MES API、鉴权、幂等键、离线重传和返回码。
6. 用 systemd 部署无桌面服务，加入内存阈值、watchdog 和 Argus 恢复。
7. 完成节拍、GR&R、误判复核、旁路权限和安全风险评估。

## 10. 开源与许可

原项目版权及 MIT License 保持不变。Ultralytics 相关代码/模型 YAML 受
AGPL-3.0 条款约束。公开派生仓库保留完整上游提交历史和作者归属。
