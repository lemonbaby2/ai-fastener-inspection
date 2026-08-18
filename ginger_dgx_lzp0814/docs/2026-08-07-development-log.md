# Ginger DGX Development Log - 2026-08-07

## Summary

This snapshot records the Jetson/Ginger work completed on 2026-08-07 before the Jetson hardware failure. The focus was voice interaction, vision routing, cup grasp dry-run behavior, bridge persistence, and handoff preparation.

## Completed Work

### Voice Interaction

- Restored the App -> ASR -> LLM -> TTS -> Android playback flow.
- Confirmed the robot can speak responses through the Android playback path.
- Unified voice and text requests through the same language intent routing path.

### Vision And Perception

- Switched scene questions such as "what do you see in front of you" to a vision route.
- Kept YOLO TensorRT as the primary Jetson perception path.
- Stopped relying on a resident SmolVLM2 ONNX service for the current MVP.
- Kept visual scene answers as YOLO summaries when the standalone VLM service is not running.

### Cup Grasp MVP

- Added cup-specific language routing.
- Added dry-run behavior for cup detection and grasp requests.
- Kept `real_motion_sent=false`; no real arm, gripper, or base motion is sent by this flow.

Supported intent examples:

```text
hello -> chat
what do you see in front -> vision / scene
where is the cup -> perception / cup
is there a cup -> perception / cup
pick up the cup -> command / grasp_cup dry-run
move forward a bit -> command / robot safety-gated preview
```

### Robot Bridges

Robot-side read-only bridges were prepared as persistent services:

```text
ginger-camera-bridge-8766.service
ginger-state-bridge-8767.service
```

These are read-only camera/state services. They do not issue motion commands.

### Jetson Memory

The standalone SmolVLM2 ONNX service was disabled during the last known Jetson session to free memory for control and future VLA experiments.

Recommended MVP services:

```text
dashboard :8877
YOLO TensorRT :7861
SenseVoice ASR
Qwen local chat LLM
Piper TTS
look-and-speak service :18086
cup dry-run service :18087
```

## Known Blockers

### Jetson Hardware Failure

The active Jetson later suffered a hardware failure. Treat runtime-only changes on that device as non-authoritative. Use this repository snapshot and the handoff document for recovery.

### Robot Hardware Enable

The last known robot-side blocker was a left wrist actuator communication failure:

```text
left_wrist_l_actuator
SCA id: 17
joint: left_wrist_roll
```

Observed effects:

```text
GlobalEnableSwitchStatus=False
empty ECU/SCA enumeration
no fresh /ginger/joint_states
```

Do not proceed to real grasping until robot hardware enable and joint states are restored.

### Control Runtime

The read-only bridges were restored, but the full motion/control bridge was still missing:

```text
8765 control bridge: not restored
8768 action runtime: not restored
```

Do not fake the control bridge online state.

