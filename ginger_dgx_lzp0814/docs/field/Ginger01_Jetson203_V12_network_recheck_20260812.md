# Ginger01 / Jetson203 V12 network recheck

Date: 2026-08-12
Branch: `lzp/20260813-ginger01-usb-actions-validation`

## Scope

This is a continuation record after the previous run was interrupted. It records only observations made from the Windows PC; it does not claim that Jetson audio, LiDAR, SLAM, models, or physical actions were tested.

## PC network observation

- WLAN is up at `192.168.0.188` with a `/23` route covering `192.168.0.0` through `192.168.1.255`.
- The wired adapter named `Ethernet` is disconnected. Its previously configured address was `192.168.1.201`.
- Therefore a stale ARP entry must not be treated as proof that the Jetson is online.

## Port checks from this run

| Endpoint | Result | Meaning |
|---|---|---|
| `192.168.1.200:22` | PASS | Ginger01 SSH port responded during the recheck. |
| `192.168.0.203:22` | FAIL | Jetson203 was not reachable on the current route/interface. |
| `192.168.1.203:22` | FAIL | The alternate Jetson address was also not reachable. |
| `192.168.1.217:22` | PASS | DGX SSH port responded. |

## Recovery sequence

1. Connect the PC RJ45 cable to the Jetson or the Ginger01 network as intended; the Windows adapter must show `Up`.
2. If using the direct `192.168.1.x` cable, set the wired adapter to `192.168.1.201/24` with no gateway, then clear ARP and test ports 22 and 8890.
3. Log in interactively as `nvidia` on Jetson203. Do not put the password in scripts, logs, ZIP files, or Git.
4. Run `remote_inventory_jetson203.sh`, `verify_usb_headset.sh`, `verify_lidar_ros.sh`, and `verify_mapping_services.sh`.
5. Only after fresh `/scan`, `/odom`, and `/tf` are present may `slam_toolbox`/`slam_gmapping` be started. A failed or stale check keeps navigation read-only.

Example Windows checks after the cable is up:

```powershell
Test-NetConnection 192.168.0.203 -Port 22
Test-NetConnection 192.168.1.200 -Port 22
Test-NetConnection 192.168.0.203 -Port 8890
```

## Verification status

- Qt UI regression: PASS, 36 passed, 0 failed.
- GitHub branch push: PASS, remote commit `3b642042ca5dd9735154d7f9059acabc21753189`.
- Jetson USB headset: `not_tested` (Jetson SSH unavailable in this run).
- SenseVoice/Whisper inference: `not_tested`.
- Live RPLIDAR `/scan`: `not_tested`.
- RViz/2D SLAM: `not_tested`.
- Ginger physical action readback: `not_tested` in this run.

