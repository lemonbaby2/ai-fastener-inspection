# datarobot_app

Ginger DGX / Jetson robot teaching and deployment source. The `lzp0814` branch extends the `diao_20260814` baseline with persistent audit logs, SenseVoice/Whisper voice integration, read-only VLM/text conversation, six-device settings, and a reproducible Windows release package.

## Integration policy

The DGX baseline remains the implementation and API authority. V12.2 material is used only for audit, SenseVoice, voice, and VLM behavior where it does not replace the baseline's routing, identity, or safety gates.

Navigation, localization, mapping, SLAM workspaces, waypoint patrol, and related teaching tasks are not part of the `lzp0814` user interface. LiDAR is retained only as a sensor diagnostic and safety input.

Application code has one canonical location per runtime:

- `dgx_backend/`: canonical feature-first DGX backend source.
- `windows_app/`: canonical feature-first Windows Qt source, including the later LZP desktop, SDK, installer, and dual-Ginger tooling additions.
- `release/`: V6/V9 deployment records, checksums, reports, and release metadata.

Advanced Installer project files are retained once under `windows_app/installer/advanced_installer/`. V10 Web reports are served from `dgx_backend/web/reports/`.

Development uses exactly two source roots: `dgx_backend/` for Python/Web/Jetson/fleet/model code and `windows_app/` for Qt/SDK/installer code.

## Language routing and handoff

The backend routes text and voice requests through one intent path:

```text
chat -> local LLM conversation
vision / scene -> YOLO/VLM scene summary
perception / cup -> cup detection dry-run
command / grasp_cup -> cup grasp dry-run
command / robot -> safety-gated preview or task system
```

Debug endpoint: `POST /api/ai/route`

Jetson recovery notes and validation steps:

- `docs/2026-08-07-development-log.md`
- `docs/2026-08-07-jetson-handoff.md`
- `release/V9/logs/`

## Fleet, LiDAR, and model evidence

The active platform includes robot-01/02 identity isolation, six device slots, fleet snapshot/camera/LiDAR diagnostics, model evaluation data, and generated evidence reports. Cached, simulated, stale, or offline data must not be treated as live device evidence.

Current server presets, Endpoint routing, MAC mismatch facts, and commissioning boundaries are documented in `docs/2026-08-14-lzp0814-integration-endpoints.md`.

## Safety boundary

Cup grasp remains dry-run only. Real movement requires all of the following:

```text
robot hardware enable restored
fresh /ginger/joint_states
real control/action bridge restored
IK dry-run passed
operator safety confirmation
```

Robot-02 motion remains blocked until it is commissioned and safety-verified. Do not fake bridge-online status.

## Quick start

Backend tests:

```bash
python3 -m pytest -q dgx_backend
```

Windows Qt client:

```powershell
cd windows_app
tools\build_windows_msvc_qt.bat
```

Release packaging after a successful Qt Release build:

```powershell
windows_app\tools\package_lzp0814_release.ps1 -Force
```

Canonical DGX/Jetson backend:

```bash
cd dgx_backend
python3 -m pip install -r requirements.txt
python3 app.py
```

All backend deployment assets are under `dgx_backend/`.

No passwords, private keys, tokens, host keys, model weights, or school database credentials belong in Git.
