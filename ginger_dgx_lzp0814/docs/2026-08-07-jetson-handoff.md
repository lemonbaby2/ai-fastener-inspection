# Jetson Recovery Handoff - 2026-08-07

## Purpose

This document describes what must be restored on a replacement Jetson after the previous unit failed. It intentionally omits site passwords, host keys, and private deployment secrets.

## Last Known Architecture

```text
Windows App
  -> Jetson dashboard :8877
  -> ASR
  -> Qwen local chat LLM
  -> YOLO TensorRT perception
  -> Piper TTS
  -> look-and-speak service :18086
  -> cup dry-run service :18087
  -> Ginger robot read-only bridges :8766 / :8767
```

## Restore Priority

1. Dashboard backend on `:8877`.
2. YOLO TensorRT perception on `:7861`.
3. ASR service.
4. Local chat LLM.
5. Piper TTS.
6. Look-and-speak service on `:18086`.
7. Cup dry-run service on `:18087`.

The standalone SmolVLM2 service is optional and should remain disabled for the current cup grasp MVP unless enough memory is available.

## Required Environment

The dashboard can capture a one-shot robot RGB frame by SSH. Configure credentials through environment variables only:

```text
GINGER_DEFAULT_ROBOT_HOST
GINGER_ROBOT_SSH_USER
GINGER_ROBOT_SSH_PASSWORD
GINGER_GRASP_CUP_URL
```

Do not commit real passwords, host keys, or local operator SSH config.

## Language Routing

The backend now contains a single language router used by text and voice entry points:

```text
chat -> local LLM
vision / scene -> YOLO/VLM speak summary
perception / cup -> cup dry-run detection
command / grasp_cup -> cup dry-run task response
command / robot -> safety-gated command preview or task system
```

Debug endpoint:

```http
POST /api/ai/route
```

Example requests:

```json
{"text":"hello"}
{"text":"what do you see in front"}
{"text":"where is the cup"}
{"text":"pick up the cup"}
```

## Safety Rules

The cup grasp flow remains dry-run only.

Before any real robot motion:

1. Robot hardware enable must be restored.
2. `/ginger/joint_states` must publish fresh data.
3. The real control/action bridge must be restored.
4. IK dry-run must pass.
5. A local operator must explicitly confirm safety.

Known robot-side blocker from the last session:

```text
left_wrist_l_actuator / SCA id 17 / left_wrist_roll
```

## Validation Checklist

After restoring a replacement Jetson:

```bash
curl http://127.0.0.1:8877/api/health
curl http://127.0.0.1:7861/health
curl http://127.0.0.1:18086/health
curl http://127.0.0.1:18087/health
```

Then test routing:

```bash
curl -X POST http://127.0.0.1:8877/api/ai/route \
  -H 'Content-Type: application/json' \
  -d '{"text":"where is the cup"}'
```

Only run dry-run grasp checks until the robot hardware and control chain are fully restored.
