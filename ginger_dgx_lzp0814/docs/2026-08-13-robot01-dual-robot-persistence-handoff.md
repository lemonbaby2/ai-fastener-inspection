# 2026-08-13 Robot-01 and dual-robot persistence handoff

## Completed

- DGX directly connects one Ginger robot at a time. Both robots use hardware IP `192.168.1.200`.
- Robot-01 wired MAC is `48:b0:2d:10:92:7e`; robot-02 wired MAC is `48:b0:2d:10:85:91`.
- MAC is the authoritative identity gate until each robot has its own commissioned Jetson.
- Robot-01 identity is persisted as `robot_01`; its state bridge remains on port `8767`.
- Robot-01 state and camera bridge services are enabled at boot.
- The active DGX dashboard is `/home/nvidia/ginger-dgx-dashboard-rplidar-v7`, managed by the enabled user service `ginger-dgx-dashboard.service`.
- DGX fleet routing uses ports `8765/8766/8767` for both robots and separates them by expected MAC.
- The Windows App includes robot-01 and robot-02 by default and persists the last selected robot.

## Field validation

- With robot-01 connected, DGX reported `hardware_identity=verified` and `read_only=false`.
- Robot-02 remained `hardware_identity=mismatch` and `read_only=true` while robot-01 was connected.
- Robot-01 front, scene, rear and 3D RGB cameras returned valid, changing JPEG frames.
- After clearing the area, nearest range was about `1.11 m` with `obstacle_stop=false` and `hard_stop=false`.
- The 33-command library remains present. Twelve calibrated upper-body templates passed no-motion routing checks for `robot_01`.
- The operator successfully tested an upper-body action from the App.

## Shutdown state

Robot-01 was powered off normally during final verification. DGX then reported `enP7s7 NO-CARRIER`; SSH and ports 8765/8766/8767 became unavailable. DGX automatically changed the robot to read-only, which is the expected safety behavior.

## Verification

- DGX backend: 65/65 tests passed.
- Windows Qt: 8/8 tests passed.
- Release executable: `windows_app/build-msvc-qt-v9-release/DGX_Platform_Console.exe` (ignored by Git).
- DGX final configuration backup timestamp: `20260813-174905`.

## Next startup

1. Connect and power on the target robot; verify carrier on DGX `enP7s7`.
2. Select the robot in the App and verify expected and observed MAC addresses match.
3. Verify cameras, fresh joint feedback, E-stop state and obstacle state.
4. After an operator safety check, unlock and start with the low-risk nod action.
5. Robot-01 still has historical actuator error 32. Do not use absolute homing, absolute-position motion or unattended automatic enable.

## Jetson boundary

When Jetsons are commissioned, identify each robot by its Jetson management IP and continue validating the robot wired MAC. Do not report a Jetson as online before commissioning is complete.

## Operator access

- DGX SSH endpoint: `nvidia@192.168.1.217`.
- Directly connected Ginger SSH endpoint: `ginger@192.168.1.200` (normally accessed from the DGX).
- Plaintext passwords are stored only in the Git-ignored local file `docs/local-operator-credentials.md`.
- Do not commit passwords, private keys, tokens, or copied SSH configuration to this repository.
