# Ginger Edge on Jetson Orin Nano / Orin Nano Super

## Deployment boundary

The DGX Spark and Jetson are both ARM64, but their NVIDIA user-space stacks are not interchangeable. Do not copy the DGX CUDA 13 / Ubuntu 24.04 GPU images directly to Jetson. The Jetson image must match its installed JetPack/L4T release.

Use this split:

| Layer | DGX Spark | Jetson 8GB/16GB |
|---|---|---|
| Dashboard/API | Primary | Local replica |
| Robot safety gate | Primary and audited | Local replica, same rules |
| YOLO | Training, TensorRT export | TensorRT FP16, optional INT8 |
| ASR | Full SenseVoice/Whisper service | SenseVoice Small or Whisper Small FP16/INT8 |
| Command LLM | Large teacher and LoRA training | 0.5B-1.5B 4-bit student |
| VLA | Training/evaluation | Shadow-only 0.5B adapter |
| 3DGS/4DGS | Training and full reconstruction | Capture, preview, sparse inference only |

Distillation is optional for the first deployment. Start with TensorRT FP16/INT8 and 4-bit quantization. Distill only after collecting at least 10,000 reviewed Ginger command/vision samples; otherwise the student model will imitate unverified errors.

## Network

- PC to Jetson USB: PC `192.168.55.100`, Jetson `192.168.55.1`.
- The 16GB target previously used Wi-Fi `192.168.1.87/23` and USB IPv4 `192.168.55.1`. On 2026-08-05 its USB link-local IPv6 was `fe80::3cc7:e7ff:fe79:f387%24`; reserve a stable Wi-Fi address after reconnecting it.
- `192.168.1.110` is a different 8GB Jetson with the same hostname. Verify the SSH host key and memory before deployment.
- PC App Jetson USB endpoint: `http://192.168.55.1:8877`.
- Jetson Wi-Fi should join the same SSID as Ginger and receive a DHCP reservation.
- Ginger Wi-Fi services: `192.168.1.240:8765/8766/8767`.
- Keep DGX endpoint `http://192.168.1.217:8877` as the fallback and teacher/training server.

## Procedure

1. On Jetson run `bash jetson/inventory_jetson.sh` and save the report.
2. On DGX run `bash jetson/prepare_dgx_export.sh` to create a secret-free transfer bundle.
3. Copy the bundle to Jetson over SSH or USB storage.
4. On Jetson run `bash jetson/install_edge_stack.sh`.
5. Open the Windows App, choose `Jetson Orin Nano · USB`, test the connection, then save.
6. Run `powershell -ExecutionPolicy Bypass -File jetson/diagnose_pc_jetson.ps1` on the PC.

The installer never copies `.env`, SSH keys, tokens, passwords, rosbag data, or raw course submissions.

The base control images use the Jetson-local `ros:humble-ros-base-jammy` ARM64 image. Export this CPU/ROS base from DGX with `docker save` when Docker Hub is unavailable; do not export CUDA 13 GPU images. OpenCV/NumPy/TensorRT remain in the optional Jetson-native vision profile.

## Acceptance

- `/api/health`, `/api/snapshot`, and `/api/commands` return HTTP 200.
- Camera endpoints change sequence numbers instead of repeating one cached JPEG.
- Stop remains available while locked; motion remains rejected until the runtime safety gate is armed.
- Disconnecting DGX does not stop the Jetson dashboard.
- Reconnecting DGX does not start duplicate containers or duplicate ROS publishers.
- On an 8GB device, keep peak memory below 6.5GB and start at most one heavy AI service. On a 16GB device, keep peak memory below 13.5GB.
