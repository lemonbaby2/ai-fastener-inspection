# lzp0814 集成、服务器预设与 Endpoint 说明

更新时间：2026-08-14（Asia/Shanghai）

## 交付边界

- 代码基线为 `dgx_ginger.zip` 对应的 `diao_20260814`，其祖先包含 GitHub `master` 提交 `6e14abf5724ca4de804e7b96b779e8c21aa89e16`。
- 已集成审计日志、CSV 导出、SenseVoice 优先/Whisper 回退、语音文本只读问答、VLM 只读问答、六设备端点和系统设置链路。
- 导航栏不显示地图、导航、SLAM、定位建图入口；课程和后端命令目录不发布建图、保存地图、巡航、航点或导航到点任务；文本与语音解析均拒绝这些意图。
- LiDAR 仅作为传感器诊断和安全输入，不作为本次交付的导航或建图功能。
- 凭据、Token、私钥和明文密码不进入源码、日志、配置或交付文档。

## 系统设置链路

```text
系统设置
  -> 服务器预设 / 平台 Endpoint / WebSocket / HTTP 超时
  -> HttpPlatformGateway + ActionClient + SessionClient
  -> robot_01: DGX 平台 http://192.168.1.217:8877
  -> robot_02: Jetson 平台 http://192.168.1.203:8877
  -> 两个平台均通过 /api/fleet 按 robot_id 返回对应设备状态
  -> /api/fleet/{robot_id}/snapshot 获取所选设备只读快照
  -> 动作请求仍经过设备身份、状态桥、授权、急停和安全门
```

保存设置时，App 将 Endpoint、六设备列表和活动设备写入当前 Windows 用户的 `QSettings`。切换设备会中止旧快照请求、释放旧设备租约、清空相机/关节/雷达缓存，并重新获取所选设备状态。测试连接、保存、恢复默认、增删端点和清理缓存均写入本地 JSONL 审计。

首次启动本版本时，App 会把旧拓扑中与主平台同为 `.217` 的 `robot_02` 保存项一次性迁移到 `.203`，并写入 `platform/topologyVersion=3`。显式设置的 `GINGER_DGX_ENDPOINTS` 环境变量不参与迁移，之后在系统设置中保存的自定义地址也不会被覆盖。

## 服务器预设

| 预设 | Endpoint | 当前结论 |
| --- | --- | --- |
| DGX Spark | `http://192.168.1.217:8877` | 主平台；2026-08-14 探测 SSH 22、HTTP 8877 可达，`/api/health` 正常 |
| Jetson Orin | `http://192.168.1.203:8877` | 预设和 robot_02 路由已集成；2026-08-14 从工作站探测 22/8877/7863/18086 均不可达，必须显示待上线或离线 |
| Jetson USB | `http://192.168.55.1:8877` | 现场 USB 网络备用 |
| Jetson mDNS | `http://jetson-orin.local:8877` | 现场 Wi-Fi/mDNS 备用 |
| 自定义 | 用户输入 | 必须为包含 scheme 和 host 的合法 URL |

WebSocket 路径为 `/api/platform/ws`，默认 HTTP 超时为 `2500 ms`。当前后端的主要只读接口包括：

- `GET /api/health`
- `GET /api/fleet`
- `GET /api/fleet/{robot_id}/snapshot`
- `GET /api/lidar/diagnostics`
- `GET /api/vision/objects`
- `POST /api/conversation/text`（App 固定 `execute=false`）
- `POST /api/ai/voice`
- `GET /api/runtime/audit`

## 六设备槽位

| ID | 名称 | 平台入口 | 当前状态 |
| --- | --- | --- | --- |
| `robot_01` | `ginger-01` | `http://192.168.1.217:8877` | DGX 入口已配置；Ginger 独立链路，未通过身份/安全门前只读 |
| `robot_02` | `ginger-02` | `http://192.168.1.203:8877` | Jetson 入口已配置；当前服务不可达，显示离线并拒绝控制 |
| `robot_03` | `ginger-03` | `http://192.168.1.217:8877` | 预留，禁用 |
| `robot_04` | `patrol-01` | `http://192.168.1.217:8877` | 预留，禁用 |
| `robot_05` | `patrol-02` | `http://192.168.1.217:8877` | 预留，禁用 |
| `robot_06` | `patrol-03` | `http://192.168.1.217:8877` | 预留，禁用 |

App 按 `robot_id` 选择独立平台入口，DGX 和 Jetson 后端使用相同 API 契约。后续接入设备 03-06 时，必须逐台填写独立管理地址、平台 Endpoint、硬件地址、MAC、桥接端口和 Token 环境变量；未完成身份确认的槽位保持 `enabled=false`。

## 两台 Ginger 与硬件身份

- `robot_01` 走 DGX `192.168.1.217`，连接 Ginger-01；Ginger 本地链路地址为 `192.168.1.200`。
- `robot_02` 走 Jetson `192.168.1.203`，连接另一台 Ginger-02；它在 Jetson 独立网段内也可使用本地地址 `192.168.1.200`，不会与 DGX 链路混为同一设备。
- DGX 侧 Ginger-01 期望 MAC 为 `48:b0:2d:10:92:7e`；Jetson 侧 Ginger-02 期望 MAC 为 `48:b0:2d:10:85:91`。
- Jetson 后端必须在快照中上报 `robot_id=robot_02` 和 Ginger-02 的硬件 MAC。App/后端同时校验 Jetson 管理 IP、机器人 ID、MAC、状态桥和安全状态，任一未通过即保持 `read_only=true`、`control_ready=false`。
- 2026-08-14 尚未完成 DGX 到 `.203` 的跳板探测：现有本地 SSH 私钥因 ACL 过宽被 OpenSSH 拒绝加载；未改密钥权限，也未使用或持久化明文密码。

## 审计与日志

- Windows App 审计默认保存至当前用户 `AppLocalDataLocation/audit/events.jsonl`。
- CSV 导出包含时间、操作者、类别、级别、对象、摘要和请求 ID。
- `password`、`token`、`secret`、`authorization`、`credential` 等字段递归脱敏为 `[REDACTED]`。
- 覆盖登录、退出、密码修改、动作入队/回执、设备切换、平台连接、运行授权、设置修改、缓存清理、语音、VLM、相机、数据采集、录像和后端 API 失败。

## 验证结果

- Qt 6.8.0 + MSVC 2022 Release 编译通过。
- Qt CTest：8/8 通过。
- Python 后端：73 passed，另有 5 subtests 通过。
- 浏览器冒烟：页面成功渲染；不存在“地图管理”“导航管理”“SLAM 与地图”侧栏入口。
- 现场状态只做只读探测；未执行机器人运动、远端部署或控制解锁。
