# 宁波 2026-08-11 交付索引

- `ANALYSIS_REPORT_ZH.md`：仓库、本地资料、视频、模型、类似 GitHub 项目、风险与上线门槛的完整报告。
- `site_media_validation.json`：宁波视频 5 帧双模型域偏移烟测，不含客户画面和绝对路径。
- `verification_summary.json`：本次可复核的测试/端到端验证摘要。
- `figures/01_dual_model_clean_accuracy.png`：两个交付权重的公开 clean 指标。
- `figures/02_accuracy_throughput_tradeoff.png`：精度—吞吐选择依据。
- `figures/03_ningbo_video_model_disagreement.png`：宁波视频模型分歧。
- `figures/04_dual_model_release_policy.png`：PASS/FAIL/HOLD 策略。

重新生成图：

```powershell
.\.venv\Scripts\python.exe reports\generate_ningbo_report.py
```

现场标注数据到位后运行：

```powershell
.\.venv\Scripts\python.exe scripts\evaluate_dual_models.py --data configs\ningbo_data.yaml --device 0
```
