# 宁波零件监测落地部署第二模型——完整分析报告

日期：2026-08-11  
分支：`2026.8.11宁波零件监测落地部署第二个模型`

## 1. 结论

项目已具备可运行的“双模型 + 顺序防错 + 拧紧数据复核 + MES 可靠上传”工程骨架，并完成 Windows CPU 权重加载、宁波视频抽样推理、16 项单元测试以及端到端离线验收模拟。

当前结论是“工程链路可跑通，生产放行有条件”：现有公开权重可作为预训练起点和第二意见，但不能直接当作宁波现场验收模型。5 个宁波视频抽样帧中，两模型输出明显分歧；现有权重也不含枪头类别。自动放行前必须采集宁波相机、工装、光照和实际零件数据，完成按批次隔离的训练/冻结测试、72/168 小时稳定性和 MES 联调。

## 2. 原仓库审计

[上游项目](https://github.com/lemonbaby2/ai-fastener-inspection)已经包含 7 个权重、Fastener-YOLO 自定义层、Jetson 推理/基准脚本和一个单模型 ROI 顺序 SOP 示例。其公开结果中，Fastener-YOLO 在 586 张按采集组隔离的测试子集上达到 mAP50 0.9950、mAP50-95 0.9257，并报告 Jetson Orin Nano 15 W 下 59.2 FPS。

原顺序程序的生产缺口：

- 终检只看 SOP 完成当帧，容易受瞬时漏检影响；
- 只有一个模型，不处理模型分歧；
- 配置要求 `tool_tip`，但全部 7 个已交付权重均无该类别，`tool` 模式无法成立；
- MES 是一次 HTTP POST，断网后没有落盘队列、重试、幂等键和鉴权；
- 拧紧结果只读 `ok`，不复核工步、PSet、扭矩和角度窗口；
- 缺少工单、产品、配方、模型哈希等追溯字段。

本分支在不破坏旧入口的前提下新增 `run_ningbo_dual_inspection.py`，与原研究/演示代码明确区分。

## 3. 本地资料与视频分析

本地 V1.0 建设方案的目标链路是“视觉位置确认 + 智能拧紧控制器 OK/扭矩/角度 + 有序状态机 + MES 追溯”，验收目标包含乱序拦截、拧紧 NOK 捕获、关键数据完整率、MES 上传率和连续稳定性。

所给约 25.7 秒、1436×806、30 FPS 视频表现为 FS040 操作防错界面，能辨识的流程是：开始、左侧滑盖、右侧滑盖、左侧内扣板、右侧内扣板。它更接近“装配行为/部件步骤”而不是固定相机下的螺钉近景。因此本分支同时提供 `configs/fs040_behavior.example.json`，但没有将视频截图提交到公开仓库。

## 4. 双模型选择与证据

主模型选 YOLOv8s，第二模型选 Fastener-YOLO：

| 模型 | 角色 | clean mAP50 | clean mAP50-95 | 仓库 clean 平台 FPS |
|---|---|---:|---:|---:|
| YOLOv8s | 高精度主模型 | 0.9950 | 0.9576 | 91.60 |
| Fastener-YOLO | 轻量独立复核 | 0.9950 | 0.9257 | 79.37 |

数据来自 `leakage_analysis/comparison_clean_vs_leaky.csv`。YOLOv8s 的 mAP50-95 比 Fastener-YOLO 高 3.19 个百分点；Fastener-YOLO 权重仅约 5.76 MB，适合边缘复核。RT-DETR-L 的 clean mAP50-95 为 0.8776 且更重，不选作第二模型。

![双模型公开测试精度](figures/01_dual_model_clean_accuracy.png)

![精度吞吐权衡](figures/02_accuracy_throughput_tradeoff.png)

注意：这两个模型共用原始类别和数据来源，不能把“双模型一致”解释为统计独立，也不能直接宣称组合后的 mAP 更高。宁波方案提高的是“PASS 决策保守性”，代价是分歧时进入 HOLD/复判。

## 5. 宁波视频域偏移检查

脚本 `scripts/validate_media_domain.py` 均匀抽取 5 帧、阈值 0.25，不保存客户画面。YOLOv8s 在前两帧无检测、后三帧分别检出 2/1/1 个 Nut；Fastener-YOLO 每帧检出 1–4 个 Nut，并额外产生 4–6 个 Small/8R/XL 等检测。没有逐框真值，因此这不是精度测试，但足以证明模型对宁波场景存在明显域偏移和模型分歧。

![宁波视频模型分歧](figures/03_ningbo_video_model_disagreement.png)

原始结构化结果保存在 `site_media_validation.json`。生产策略如下：

![双模型放行策略](figures/04_dual_model_release_policy.png)

## 6. 已实现工程能力

- 双模型加载、逐帧/降频第二模型推理、滑窗中位数计数；
- 任一模型稳定检测缺陷为 FAIL；两者共同缺件为 FAIL；分歧/帧不足为 HOLD；共同满足数量才 PASS；
- `S01 → S02 → S03` 状态机，控制器上报乱序、未知工步、NOK 均不推进；
- 按工步校验 `pset_id`、`torque_nm`、`angle_deg` 和控制器 OK；
- JSONL 不可变审计日志 + SQLite MES outbox；先落盘后上传；指数退避；`Idempotency-Key`；Bearer Token 取环境变量；
- 追溯字段包括产线、工位、工序、产品、配方、SOP 版本、SN、工单、操作员、两模型文件和 SHA-256；
- 可选 UDP 质量互锁输出，仅 PASS 才请求 `release_part=true`；它不是人员安全回路；
- 现场数据评估、媒体域偏移、模型可视化和离线验收脚本。

## 7. GitHub 类似项目参考

- [Car-Parts-Segmentation](https://github.com/dsmlr/Car-Parts-Segmentation)：提供汽车部件检测/分割思路。适合增加“零件/安装区域先分割，再在 ROI 内检测螺钉”的层级约束，减少背景误检；不能直接替代宁波螺钉数据。
- [IndustReal](https://github.com/TimSchoonbeek/IndustReal)：包含工业式装配过程、步骤和错误执行标注。适合作为未来行为识别的数据组织参考；当前一期用确定性 FSM 和控制器事件更易验证。
- [Assembly101 mistake detection](https://github.com/assembly-101/assembly101-mistake-detection)：明确标注 wrong order、wrong position 等过程错误，但其数据为非商业 CC BY-NC，不能直接并入商业训练集。
- [MMAction2](https://github.com/open-mmlab/mmaction2)：可在二期加入短视频动作/步骤识别；不应用未验证的动作网络替代 PLC/拧紧控制器质量门。
- [PSAD](https://github.com/oopil/PSAD_logical_anomaly_detection) 与 [PUAD](https://github.com/LeapMind/PUAD)：可参考 MVTec LOCO 的逻辑异常思路，作为末端结构异常第三意见；一期不引入第三模型以控制计算量和验收复杂度。

没有发现一个开源仓库同时覆盖“宁波具体零件、枪头位置、按序拧紧、控制器扭矩/角度、MES 幂等追溯”。因此工程采用“相关视觉项目方法 + 确定性工业状态机 + 可靠消息 outbox”的组合，而不是直接复制某个 demo。

## 8. 验证结果

| 项目 | 结果 |
|---|---|
| 两个 `.pt` 权重 CPU 加载 | 通过 |
| 宁波视频双模型 5 帧推理 | 通过，确认域偏移 |
| 单元测试 | 16/16 通过 |
| 乱序阻断 | 模拟通过 |
| PSet/扭矩/角度校验 | 单元测试通过 |
| MES 首次 503、相同幂等键重试 | 模拟通过，最终 pending=0 |
| 新生产入口 + 宁波视频 + 实际 UDP S01/S02/S03 | 通过；按序完成后因紧固件数量不足而 FAIL，未误放 |
| 现场标注集精度 | 待采集/训练/验收 |
| Jetson 双模型 TensorRT 性能 | 待目标硬件实测 |
| 实际 PLC/拧紧枪/MES 联调 | 待接口点表和环境 |
| 72/168 小时稳定性 | 待现场 |

## 9. 生产上线门槛

1. 冻结相机、镜头、曝光、光源、工装和产品配方；禁止边运行边漂移阈值。
2. 按“工单/批次/采集会话”划分 train/val/test，严禁相邻视频帧跨集合。
3. 每个螺钉位覆盖 OK、漏装、错规格、反装、浮高/松动、遮挡、反光、空工装和相似背景；枪头类另标。
4. 在冻结测试集分别报告主/次模型及最终 PASS/FAIL/HOLD 的混淆矩阵、漏检率、误拦率和每工位结果。
5. 完成 PLC 点表、拧紧控制器时钟/工步映射、MES 2xx/4xx/5xx/超时/断网/重复报文测试。
6. 现场试生产采用 HOLD 人工复核；指标和稳定性达标后才允许自动 `release_part`。
7. 急停、光栅、门锁等人员安全必须使用安全 PLC/硬回路，本视觉软件只做质量防错。

## 10. 最终判断

“换两个模型并跑通工程链路”已经完成；“现场精度提高并自动放行”必须以宁波标注数据训练和现场验收为准。当前最合理的下一步不是继续堆第三个公开模型，而是完成数据采集、枪头/螺钉位标注、相机标定和 MES/PLC 接口确认。
