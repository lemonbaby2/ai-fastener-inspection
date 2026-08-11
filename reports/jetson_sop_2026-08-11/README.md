# Jetson Fastener SOP Report Pack

Generated for the Jetson Orin Nano 8GB deployment completed on 2026-08-11.

## Documents

- [System report](SYSTEM_REPORT.md): accuracy evidence, visualization design,
  SOP/MES architecture, deployment boundary, and chart interpretations.
- [Implementation log](IMPLEMENTATION_LOG.md): chronological engineering log,
  commands, failures, fixes, validation, and remaining work.

## Rebuild charts

From the repository root:

```bash
source .venv/bin/activate
python reports/generate_sop_report.py
```

The report intentionally separates four concepts:

1. Offline model accuracy from labeled clean-test data.
2. Per-box confidence shown during live inference.
3. Published Jetson benchmark speed from the upstream test protocol.
4. Local end-to-end SOP speed measured with the IMX219 pipeline.

These values are related but are not interchangeable.
