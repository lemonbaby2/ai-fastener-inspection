# 宁波双模型权重说明

本分支直接交付两个真实、可加载的 `.pt` 权重，没有伪造“宁波训练模型”。

| 角色 | 文件 | 无泄漏测试 mAP50-95 | 用途 |
|---|---|---:|---|
| 主模型 | `yolov8s_best.pt` | 0.9576 | 优先保证检测精度 |
| 第二模型 | `fastener_yolo_best.pt` | 0.9257 | 独立复核、边缘部署 |

指标来源为 `leakage_analysis/comparison_clean_vs_leaky.csv`，不是宁波现场实测。文件大小、SHA-256、类别与限制见 `ningbo_model_manifest.json`。

两个权重都只有 12 个原项目类别，不含 `tool_tip` / `screwdriver_tip`。因此生产默认采用拧紧控制器上报工步 ID 的 `controller` 模式；若要由视觉自动判定枪头位置，必须按 `docs/NINGBO_DATA_TRAINING_ZH.md` 补采和训练宁波位置模型。

双模型不是简单“投票提高 mAP”。本工程采用质量放行策略：两者稳定确认才 PASS；任一模型稳定发现缺陷即 FAIL；数量分歧或帧数不足即 HOLD。这样提高的是放行决策的保守性，现场精度仍须用冻结验收集测量。
