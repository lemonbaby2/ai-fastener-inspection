# 宁波现场数据、训练与精度提升方案

## 1. 类别与任务拆分

不要用一个类别同时承担“枪头位置”和“螺钉质量”。建议两条标注任务：

- 零件/紧固件：`part_ok`、`nut_ok`、`missing`（由固定 ROI 计数或状态标签表达）、`wrong_size`、`inverted`、`loose_or_high`；
- 过程位置：`tool_tip`、每个螺钉 ROI、遮挡/手部；工步正确性由 FSM 判断，不训练成“乱序”静态类别。

如果零件轮廓稳定，先做部件分割/定位，再把紧固件检测限制在零件掩膜和每个螺钉 ROI 内。该层级方案参考 [Car-Parts-Segmentation](https://github.com/dsmlr/Car-Parts-Segmentation) 的汽车部件检测/分割任务，但宁波数据必须自采。

## 2. 采集矩阵

每个产品/工位至少覆盖：不同班次与操作员、开机冷态/热态、灯光老化、轻微位置漂移、正常/反光/油污、手与枪遮挡、空工装、相似零件、全部缺陷状态。正样本不能只从一段视频抽连续帧。

建议首轮每个关键状态 300–500 张独立场景图；稀缺真实缺陷用受控构造补齐，但冻结测试集必须尽量包含真实生产缺陷。数量只是起点，是否足够以每类召回置信区间和错误收敛为准。

## 3. 防数据泄漏划分

按 `工单/零件SN/拍摄会话/时间段` 分组后再划 train/val/test，例如 70/15/15。相邻视频帧、同一零件的多角度和同一连拍必须在同一组。测试集一旦冻结，不用于调阈值、挑模型或数据增强决策。

## 4. 两模型训练

1. 用现有 `yolov8s_best.pt` 迁移训练主模型；输入 640 或按最小螺钉像素尺寸提高到 960/1280。
2. 用 `fastener_yolo_best.pt` 迁移训练第二模型；保持轻量，独立随机种子和增强策略。
3. 小目标优先提高有效像素、稳定光学和 ROI 裁切；不要用更大的网络掩盖糟糕成像。
4. 增强只模拟真实变化：曝光、轻微模糊、遮挡、位置漂移；禁止会改变缺陷语义的翻转/强变形。
5. 分别做混淆矩阵、PR 曲线、每类 AP、按工位/班次切片；再评估最终 PASS/FAIL/HOLD 逻辑。

训练完成后将文件命名为 `weights/ningbo_yolov8s_best.pt` 与 `weights/ningbo_fastener_yolo_best.pt`，更新 manifest 和 SHA-256。不要覆盖本分支的原始基线权重。

## 5. 验收指标

除 mAP 外，产线应以业务错误计数为主：

- 缺陷漏放率（False PASS）；
- 正品误拦率（False FAIL + HOLD）；
- 乱序拦截率、拧紧 NOK 捕获率；
- SN/工步/扭矩/角度/模型哈希的数据完整率；
- 端到端 p95/p99 延迟、MES 最终送达率；
- 72 小时试运行和 168 小时稳定性。

置信阈值、滑窗长度和 defect ratio 必须在验证集确定一次，然后在冻结测试集只评一次。达到指标后生成带数据版本、代码 commit、权重 hash 和相机配方的验收包。

## 6. 二期行为识别

[IndustReal](https://github.com/TimSchoonbeek/IndustReal)、[Assembly101 mistake detection](https://github.com/assembly-101/assembly101-mistake-detection) 和 [MMAction2](https://github.com/open-mmlab/mmaction2)可用于设计 FS040 五步骤视频标注和动作模型。但一期建议继续由 PLC/控制器事件驱动 FSM，视觉行为网络只做告警/复核，直至有足够现场错误样本。
