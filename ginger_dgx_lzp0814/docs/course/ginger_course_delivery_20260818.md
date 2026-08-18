# Ginger V10 课程包交付说明

## 包含内容

- 现有 V10 Qt App 源码和 DGX 后端源码
- Windows 便携版 EXE、Installer EXE 与 Portable ZIP
- Patrol 静态课程资料的原始参考副本
- Ginger 课程页面集成说明、资料分析日志和 24 条命令验收日志
- `Ginger_24条命令二次编程动作映射.xlsx`
- BUILD_INFO、组件 SHA256 和课程包 SHA256

## 设备预设

| 设备 | 端点 | 当前策略 |
|---|---|---|
| ginger-01 | `http://192.168.1.217:8877` | 主端点，按现场状态决定是否可控 |
| ginger-02 | `http://192.168.1.203:8877` | 已配置；不可达时显示 offline/pending |
| ginger-03 | 预留 | disabled |
| patrol-01..03 | 预留 | disabled，仅保留设备槽位 |

交付物不包含任何密码、token、SSH 私钥或明文凭据。

## 不在本包启用

导航、定位、建图、SLAM、航点和巡逻教学任务不加入导航栏，也不加入 24 条动作命令。Patrol 资料中与这些主题有关的章节仅作为历史参考，不能视为当前功能。

