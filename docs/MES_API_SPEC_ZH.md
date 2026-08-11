# MES 接口规范（宁波示例）

## 1. 传输与可靠性

- 方法：`POST`，`Content-Type: application/json; charset=utf-8`。
- 鉴权：`Authorization: Bearer <token>`，token 只从 `MES_API_TOKEN` 环境变量读取，不写配置或 Git。
- 幂等：请求头 `Idempotency-Key` 等于消息 `event_id`。MES 必须按该键去重并返回原处理结果。
- 成功：任意 2xx；失败/超时先保存在 SQLite `mes_outbox`，指数退避重传。
- 顺序：每条消息先写 JSONL 审计日志和 SQLite，再尝试网络发送。网络恢复后自动补传。
- 时间：UTC ISO-8601；MES/边缘机/拧紧控制器统一 NTP。

## 2. 最终结果请求示例

```json
{
  "event_id": "31c92b9a-9f71-41dd-8cb0-f294d4d24be0",
  "timestamp": "2026-08-11T13:10:05.812345+00:00",
  "station_id": "NB-LINE01-ST10",
  "line_id": "NB-LINE01",
  "operation_id": "SCREW-TIGHTENING",
  "product_model": "ABC-001",
  "recipe_id": "NB-FASTENER-001",
  "sop_version": "2026.08.11",
  "serial": "SN202608110001",
  "work_order": "WO20260811-01",
  "operator_id": "E1024",
  "event": "sop_complete",
  "step_id": "S03",
  "result": "PASS",
  "tightening": {
    "step": "S03",
    "ok": true,
    "pset_id": "P001",
    "torque_nm": 2.01,
    "angle_deg": 87.2,
    "controller_cycle_id": "TC-77821"
  },
  "qc": {
    "status": "PASS",
    "reason": "Both models confirmed at least 3 normal fasteners",
    "primary_counts": {"Nut": 3},
    "secondary_counts": {"Nut": 3},
    "primary_frames": 7,
    "secondary_frames": 7
  },
  "models": {
    "primary": {"path": "weights/yolov8s_best.pt", "sha256": "..."},
    "secondary": {"path": "weights/fastener_yolo_best.pt", "sha256": "..."}
  }
}
```

## 3. MES 响应约定

推荐成功响应：

```json
{"accepted": true, "event_id": "31c92b9a-9f71-41dd-8cb0-f294d4d24be0", "duplicate": false}
```

| 状态 | 边缘端行为 | MES 行为 |
|---|---|---|
| 2xx | 标记 sent | 保存或返回幂等的既有结果 |
| 400/422 | 保留并重试；运维告警 | 返回字段级错误信息 |
| 401/403 | 保留并重试；鉴权告警 | 不得泄露 token |
| 409 | 若表示幂等重复，应改用 200/201；否则保留 | 返回原 `event_id` 状态 |
| 429/5xx/超时 | 保留并指数退避 | 恢复后接收同一幂等键 |

当前代码对所有非 2xx 都重试。正式上线可按 MES 错误码增加死信队列和告警，但不得丢弃记录。

## 4. 运维查询

```powershell
python -c "from sop.reporting import EventReporter; r=EventReporter('logs/audit.jsonl', outbox='logs/mes_outbox.sqlite3', auto_start=False); print(r.pending_count()); r.close(0)"
```

SQLite 中保留已发送状态，审计 JSONL 按班次/日期轮转并纳入备份。正式环境需限制目录 ACL，仅服务账户可写。
