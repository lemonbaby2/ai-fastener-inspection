# 宁波双模型顺序拧紧与 MES 部署指南

## 1. 交付结构

| 文件 | 作用 |
|---|---|
| `run_ningbo_dual_inspection.py` | 新生产入口 |
| `models/dual_inspector.py` | 双模型与多帧 PASS/FAIL/HOLD |
| `sop/core.py` | 有序工步 FSM |
| `sop/tightening.py` | PSet/扭矩/角度/OK 复核 |
| `sop/reporting.py` | JSONL + SQLite MES outbox |
| `sop/interlock.py` | 可选 PLC 质量互锁 UDP |
| `configs/ningbo_station.example.json` | 三螺钉配方模板 |
| `weights/ningbo_model_manifest.json` | 模型版本与哈希 |
| `scripts/mock_station_acceptance.py` | 不接硬件的端到端验收 |

## 2. 安装与自检

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe -m unittest discover -s tests -v
.\.venv\Scripts\python.exe scripts\mock_station_acceptance.py
```

Jetson 请使用 JetPack 对应的 PyTorch/torchvision 和 TensorRT，避免直接安装与 CUDA 不匹配的通用 wheel。TensorRT engine 必须在目标 Jetson 上重新导出；`.engine` 不可跨 TensorRT/GPU 环境复制。

## 3. 配方配置

复制 `configs/ningbo_station.example.json` 为不提交 Git 的 `configs/ningbo_station.local.json`，修改工位、产品、ROI、PSet 和每工步扭矩/角度上下限。示例值只用于联调，不能替代工艺工程师签字参数。

现有两个权重无枪头类别，生产推荐 `controller` 模式：拧紧控制器/PLC 通过 UDP 发送实际工步结果，状态机只允许当前工步推进。报文示例：

```json
{"step":"S01","ok":true,"pset_id":"P001","torque_nm":2.01,"angle_deg":86.4,"controller_cycle_id":"TC-77819"}
```

只有工步、PSet、OK、扭矩和角度全部匹配才进入下一步。`mouse` 仅用于 ROI/UI 调试；`tool` 必须先训练含 `tool_tip` 的宁波模型。

## 4. 启动

```powershell
$env:MES_API_TOKEN = "从密钥系统注入，不要写入脚本"
.\.venv\Scripts\python.exe run_ningbo_dual_inspection.py `
  --config configs\ningbo_station.local.json `
  --primary-weights weights\yolov8s_best.pt `
  --secondary-weights weights\fastener_yolo_best.pt `
  --source imx219 --device 0 --mode controller `
  --torque-udp-port 9901 `
  --serial SN202608110001 --work-order WO20260811-01 --operator-id E1024 `
  --mes-url https://mes.example.local/api/v1/inspection-results `
  --plc-udp-host 192.168.10.20 --plc-udp-port 9902
```

第二模型默认每 2 帧运行一次。实际参数需在 Jetson TensorRT 下测量周期后决定。终检窗口默认 7 帧，至少需要两个模型各 5 帧。

## 5. 质量互锁

程序可向 PLC UDP 发布 `expected_step`、`enable_only_step`、`release_part`、`alarm`。只有 SOP 完成、双模型 PASS 且 MES 事件已成功落本地队列时，才请求 `release_part=true`。PLC 必须自行实现通信超时、序号/心跳和默认安全状态；正式量产建议用已批准的 OPC UA/Profinet/EtherNet/IP 网关替换示例 UDP。

该通道只做质量互锁，不得承担急停、门锁、光栅等人员安全功能。

## 6. MES 与断网

事件先写 `logs/ningbo_sop_events.jsonl`，再进入 `logs/mes_outbox.sqlite3`。HTTP 2xx 后标记 sent；超时、5xx、鉴权失败等都保留并指数退避。详细字段见 [MES 接口规范](MES_API_SPEC_ZH.md)。

## 7. 现场验收顺序

1. IO/时钟/相机/光源检查；
2. 空跑与 ROI 标定；
3. 乱序、重复、未知工步、NOK、扭矩/角度上下限测试；
4. MES 正常、断网、超时、500、重复 event_id、恢复补传；
5. 标注集离线精度和宁波两模型阈值冻结；
6. 试生产全部 HOLD 人工复核；
7. 72 小时后评审，达标再开自动释放；
8. 168 小时稳定性、备份恢复和模型回滚演练。

## 8. 回滚

模型、配置、代码 commit 三者作为一个版本包。更新前备份旧 manifest 和配方；失败时恢复旧权重/配置并重启服务。SQLite outbox 与 JSONL 不得随版本回滚或删除，确保尚未上传的事件继续补传。
