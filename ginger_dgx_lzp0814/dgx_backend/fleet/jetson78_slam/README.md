# Jetson 192.168.1.78 lightweight SLAM

This package runs ROS 1 GMapping locally on the Jetson while using the Ginger ROS master over the direct RJ45 link.

## Network contract

- Jetson Wi-Fi/management: `192.168.1.78/23`
- Jetson robot-facing RJ45: `192.168.1.88/24`
- Ginger robot-facing address: `192.168.1.200/24`
- Ginger ROS master: `http://192.168.1.200:11311`

Do not assign `192.168.1.200` to another Ginger on the same Layer-2 network.

## Start

```bash
mkdir -p /home/nvidia/ginger-edge-data/robot_02/{maps,logs}
cd /home/nvidia/ginger-edge-v9/jetson78_slam
docker compose build
docker compose up -d
docker compose logs -f --tail=100
```

Before enabling motion, verify `/scan`, `/odom`, TF from `odom` to the configured base frame, and a non-empty `/codex_slam/map`. If the robot uses `base_link` instead of `base_footprint`, set `BASE_FRAME=base_link` in `.env` and restart.

RViz2 is optional for desktop inspection. The App reads `/api/fleet/robot_02/map.png`, so a GUI is not required on the Jetson.

TensorRT `.engine` files from DGX are not portable to Jetson. Rebuild from ONNX on the Jetson and compare against the DGX validation set before replacing a production binding.
