# MobaXterm SSH Sessions - Ginger DGX Jetson v6

Date: 2026-08-05

The local MobaXterm config was updated at:

`C:\Users\lzp\AppData\Roaming\MobaXterm\MobaXterm.ini`

A backup was saved as:

`C:\Users\lzp\AppData\Roaming\MobaXterm\MobaXterm.ini.bak-20260805-v6`

## Configured Sessions

| Session name | Remote host | Username | Port | Current use |
|---|---:|---|---:|---|
| `DGX_Spark_Server_20260805_v6_192.168.1.217` | `192.168.1.217` | `nvidia` | 22 | Main DGX Spark server, model inference, Docker, web backend |
| `Ginger_Robot_Control_20260805_v6_192.168.1.240` | `192.168.1.240` | `ginger` | 22 | Ginger robot SSH, original control web/API bridge |
| `Jetson_Orin16GB_Edge_20260805_v6_192.168.1.87` | `192.168.1.87` | `nvidia` | 22 | Jetson Orin Nano 16GB edge deployment target |
| `Jetson_USB_Maintenance_OFFLINE_192.168.55.1` | `192.168.55.1` | `nvidia` | 22 | USB maintenance placeholder; current PC USB route is not active |

Legacy sessions were kept:

| Session name | Remote host | Username |
|---|---:|---|
| `DGX_Spark_WiFi_192.168.1.217` | `192.168.1.217` | `nvidia` |
| `Jetson_WiFi_192.168.1.87` | `192.168.1.87` | `nvidia` |
| `Jetson_USB_192.168.55.1` | `192.168.55.1` | `nvidia` |
| `Ginger_SSH_192.168.1.240` | `192.168.1.240` | `ginger` |

## Manual Setup Path

If MobaXterm does not refresh the sidebar immediately, restart MobaXterm and create a session manually:

1. Click `Session`.
2. Choose `SSH`.
3. Fill `Remote host`.
4. Enable `Specify username`.
5. Fill `Username`.
6. Keep `Port` as `22`.
7. Click `OK`.

Do not save passwords in MobaXterm, Git, scripts, `.env` examples, release archives, or logs. Use SSH keys after the first verified login.

## Web URLs

| Service | URL |
|---|---|
| DGX integrated dashboard | `http://192.168.1.217:8877/` |
| Ginger original web | `http://192.168.1.240:8765/` |
| Ginger state/camera bridge | `http://192.168.1.240:8767/` |
