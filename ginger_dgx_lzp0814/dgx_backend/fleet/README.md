# DGX six-robot isolation

Each robot owns `/home/nvidia/ginger-fleet/robotNN/{rosbags,maps,media,datasets,reconstructions,logs,cache,config}`. Shared models are mounted read-only. ROS 2 robots use domain IDs 41-46 and one Compose profile per robot.

Ginger remains ROS 1 Melodic and uses the existing host-network state/camera bridges. Do not put Ginger into a ROS 2 domain container until a tested `ros1_bridge` boundary is available. The other five profiles are disabled until their IP, sensor frames, emergency-stop behavior, and storage policy are verified.

Provision storage:

```bash
sudo FLEET_OWNER=nvidia:nvidia ./provision_robot.sh
```

Start one verified ROS 2 workspace later:

```bash
docker compose --profile robot02 up -d robot02-core
```

The retention script deliberately stops when disk free space is already below the emergency threshold. Low-space cleanup must be reviewed before deleting the newest evidence bags.
