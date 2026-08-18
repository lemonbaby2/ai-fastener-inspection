# Ginger DGX 教学 App（Windows 10）

此桌面版是 DGX 统一网页的轻量外壳。它使用 Microsoft Edge 的应用窗口模式打开控制台，不复制机器人控制逻辑，不在 Windows 保存机器人密码。

## 安装

在 PowerShell 中运行：

```powershell
Set-ExecutionPolicy -Scope Process Bypass
.\install_windows_app.ps1 -ServerUrl "http://192.168.1.217:8877/"
```

安装后可从桌面或开始菜单打开 `Ginger DGX Teaching Lab`。Windows 电脑需要能访问 DGX 地址；首次使用麦克风时允许 Edge 的录音权限。

## 修改服务器地址

重新运行安装脚本并传入新的 `-ServerUrl`。地址写入当前用户的 `%LOCALAPPDATA%\Programs\GingerLab\server_url.txt`，其中不应包含用户名、密码或 token。

## 卸载

```powershell
.\uninstall_windows_app.ps1
```

## 工业化演进

当前壳层适合 Windows 10 教学机集中部署。后续需要离线资源、USB 设备访问、自动更新或企业签名时，可复用同一网页和 API，用 WebView2/MSIX 封装；Task Orchestrator 与安全仲裁仍只保留在 DGX 服务端。

