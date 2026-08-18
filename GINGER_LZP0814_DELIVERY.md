# Ginger DGX V10 / lzp0814 交付

完整源码位于 `ginger_dgx_lzp0814/`，Windows App、安装器、便携版、源码 ZIP、当前总包和历史压缩包位于：

https://github.com/lemonbaby2/ai-fastener-inspection/releases/tag/lzp0814-20260819

## 本次内容

- 独立大尺寸 `二次编程` App 页面
- 24 条白名单命令、Endpoint 预览、dry-run、安全门、动作反馈、审计与 CSV 导出
- Ginger 12 章离线 HTML 课程与 13 个课程 ZIP
- 24 条命令动作映射 Excel、课程日志与 SHA256
- DGX `http://192.168.1.217:8877` 与 Jetson `http://192.168.1.203:8877` 预设
- 原始 Patrol 资料仅作课程结构参考

空间规划、环境地图、位置估计、航点和无人车巡检类功能不进入 Ginger App 页面或 24 条命令。

## 验证

- Qt CTest：8/8 passed
- Python 后端：73 passed, 5 subtests passed
- Windows 便携版 EXE：冒烟启动通过
- HTML：12 章、桌面/移动端和图片资源通过
- 当前总包 SHA256：`facd5d5e7094f6aaf80edf2cb9ad517957a3b3fa95cb5ec166920af7d3935ed8`
