#!/usr/bin/env python3
"""Generate evidence-labelled V10 model PNG, Markdown and HTML reports."""

from __future__ import annotations

import argparse
import html
import json
from pathlib import Path

import matplotlib.pyplot as plt


STATUS_LABELS = {
    "verified": "Verified now",
    "historical-small-sample": "Historical small sample",
    "service-online-unvalidated": "Service online, unvalidated",
    "file-only": "File only",
    "shadow-only": "Shadow only",
    "not-live-on-target": "Not live on target",
    "not-installed-validated": "Not installed/validated",
}


def accuracy_rows(data):
    rows = []
    for item in data["evaluations"]:
        value = item.get("value")
        metric = item.get("metric")
        if value is None:
            continue
        if metric == "CER":
            rows.append((item["name"] + " (1-CER)", 1.0 - value, item["status"]))
        else:
            rows.append((item["name"] + f" ({metric})", value, item["status"]))
    return rows


def save_accuracy_chart(data, output):
    rows = accuracy_rows(data)
    labels = [row[0] for row in rows]
    values = [row[1] * 100 for row in rows]
    colors = ["#16765f" if row[2] == "verified" else "#7c8b87" for row in rows]
    fig, ax = plt.subplots(figsize=(11, 5.8))
    bars = ax.barh(labels, values, color=colors)
    ax.set_xlim(0, 105)
    ax.set_xlabel("Score (%) - metric differs by row")
    ax.set_title("Ginger V10 model evidence: measured and historical small samples")
    ax.grid(axis="x", alpha=0.2)
    ax.invert_yaxis()
    for bar, value in zip(bars, values):
        ax.text(min(value + 1, 101), bar.get_y() + bar.get_height() / 2, f"{value:.1f}%", va="center")
    fig.tight_layout()
    fig.savefig(output, dpi=170, bbox_inches="tight")
    plt.close(fig)


def save_footprint_chart(data, output):
    items = data["artifacts"]
    labels = [item["name"] for item in items]
    values = [item["size_gb"] for item in items]
    fig, ax = plt.subplots(figsize=(11, 5.8))
    bars = ax.barh(labels, values, color="#2f7e70")
    ax.set_xscale("log")
    ax.set_xlabel("Artifact size on DGX (GB, log scale; not runtime RAM/VRAM)")
    ax.set_title("Observed model artifact footprint and Jetson staging candidates")
    ax.grid(axis="x", alpha=0.2)
    ax.invert_yaxis()
    for bar, value in zip(bars, values):
        ax.text(value * 1.08, bar.get_y() + bar.get_height() / 2, f"{value:.3g} GB", va="center")
    fig.tight_layout()
    fig.savefig(output, dpi=170, bbox_inches="tight")
    plt.close(fig)


def render_table_rows(data):
    rendered = []
    for item in data["evaluations"]:
        sample = "-" if item.get("sample_size") is None else str(item["sample_size"])
        value = item.get("value")
        metric_value = "Not measured" if value is None else f"{value:.4f}"
        latency = "-" if item.get("latency_ms") is None else f"{item['latency_ms']:.3f} ms"
        rendered.append(
            "<tr>"
            f"<td><strong>{html.escape(item['name'])}</strong><br><small>{html.escape(item['task'])}</small></td>"
            f"<td>{html.escape(item['host'])}</td>"
            f"<td>{html.escape(item['format'])}</td>"
            f"<td>{html.escape(item['metric'])}: {metric_value}<br><small>n={sample}; latency={latency}</small></td>"
            f"<td><span class='status'>{html.escape(STATUS_LABELS.get(item['status'], item['status']))}</span></td>"
            f"<td>{html.escape(item['note'])}</td>"
            "</tr>"
        )
    return "\n".join(rendered)


def save_html(data, output):
    topology = data["topology"]
    doc = f"""<!doctype html>
<html lang="zh-CN"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>Ginger V10 模型与双机器人链路实测报告</title>
<style>
body{{margin:0;background:#f4f7f6;color:#17211e;font:14px/1.6 'Microsoft YaHei UI','Noto Sans CJK SC',sans-serif}}
header{{background:#17211e;color:#fff;padding:24px max(24px,5vw);border-bottom:4px solid #3bb38f}}
header h1{{margin:0 0 6px;font-size:25px}} header p{{margin:0;color:#bcd0ca}}
main{{max-width:1320px;margin:auto;padding:24px}} h2{{font-size:18px;margin:28px 0 10px}}
.metrics{{display:grid;grid-template-columns:repeat(auto-fit,minmax(220px,1fr));gap:12px}}
.metric{{background:#fff;border:1px solid #d6e0dc;border-radius:6px;padding:14px}}
.metric strong{{display:block;font-size:21px;color:#14755e}} .warning strong{{color:#b66108}}
.figures{{display:grid;grid-template-columns:1fr 1fr;gap:16px}} figure{{margin:0;background:#fff;border:1px solid #d6e0dc;padding:12px;border-radius:6px}}
figure img{{width:100%;height:auto}} figcaption{{color:#596762;margin-top:6px}}
table{{width:100%;border-collapse:collapse;background:#fff;font-size:12px}} th,td{{padding:9px;border-bottom:1px solid #e0e7e4;text-align:left;vertical-align:top}}
th{{background:#eef3f1;color:#43504c}} .status{{font-weight:700;color:#166b56}} small{{color:#64716d}}
.callout{{border-left:4px solid #c66b0a;background:#fff5df;padding:12px 14px;margin:12px 0}}
code{{font-family:Consolas,monospace}} @media(max-width:820px){{.figures{{grid-template-columns:1fr}} main{{padding:14px}} .table-wrap{{overflow:auto}}}}
</style></head><body>
<header><h1>Ginger V10 模型与双机器人链路实测报告</h1><p>{html.escape(data['generated_at'])} · {html.escape(data['scope'])}</p></header>
<main>
<section class="metrics">
<div class="metric"><small>方向命令回归</small><strong>8/8</strong>V10 小样本 exact match；不是通用语言准确率</div>
<div class="metric"><small>服务内解析延迟</small><strong>0.097 ms</strong>白名单路径均值；网络首包另计</div>
<div class="metric"><small>YOLO 球类历史结果</small><strong>mAP50 0.953</strong>n=180，仅红/蓝/黄球</div>
<div class="metric warning"><small>Jetson .87</small><strong>不可达</strong>没有迁移或精度完成声明</div>
</section>
<h2>链路事实</h2>
<div class="callout"><strong>DGX RJ45 当前无载波。</strong> {html.escape(topology['dgx'])}。Ginger02 的 192.168.1.200 可 ping/SSH，但 8765 与 8767 拒绝连接；Jetson .87 从 PC 和 DGX 均不可达。</div>
<div class="figures"><figure><img src="model_accuracy_v10.png" alt="模型准确率与历史小样本对比"><figcaption>不同任务的指标不能横向当成同一种准确率；图中只用于查看当前证据覆盖。</figcaption></figure>
<figure><img src="model_artifact_footprint_v10.png" alt="DGX 模型文件体积"><figcaption>文件大小不等于运行时 RAM/VRAM；TensorRT 引擎必须在目标 Jetson 上重建。</figcaption></figure></div>
<h2>模型证据矩阵</h2><div class="table-wrap"><table><thead><tr><th>模型/任务</th><th>主机</th><th>格式</th><th>指标</th><th>证据状态</th><th>结论</th></tr></thead><tbody>{render_table_rows(data)}</tbody></table></div>
<h2>Jetson 迁移门槛</h2>
<ol><li>恢复 <code>192.168.1.87:22</code>，记录 JetPack、TensorRT、CUDA、RAM、存储与功耗模式。</li>
<li>先部署命令白名单、YOLOv5n、SenseVoice/Whisper 候选；每个模型必须在 Jetson 本机重建 TensorRT 并跑回归。</li>
<li>VLM/LLM/VLA 先做 INT4/INT8 可行性和峰值内存测试；未通过时保留 DGX 推理，不强行复制。</li>
<li>SLAM 必须先恢复真实 <code>/scan</code>、TF、IMU/里程计和时间同步，再测 ATE、回环、CPU/GPU 与建图帧率。</li></ol>
</main></body></html>"""
    output.write_text(doc, encoding="utf-8")


def save_markdown(data, output):
    lines = [
        "# Ginger V10 模型精度、压缩与双机器人链路报告",
        "",
        f"生成时间：{data['generated_at']}",
        "",
        "## 关键结论",
        "",
        "- DGX 方向命令在修复前现场复测为 0/8；V10 三语确定性导航层复测 8/8，服务内均值 0.097 ms。该结果仅覆盖 8 条回归命令。",
        "- Jetson `.87` 当前从 PC 和 DGX 都不可达，不能声称模型已迁移、压缩或达到精度。",
        "- DGX RJ45 `enP7s7` 为 `NO-CARRIER`；Ginger02 `.200` 可 ping/SSH，但 `8765/8767` 拒绝连接。",
        "- YOLO、ASR 的已有数字属于历史小样本；VLM/VLA/SLAM/FAST-LIVO2/3DGS 没有本轮可复核精度。",
        "",
        "![模型证据](model_accuracy_v10.png)",
        "",
        "![模型文件体积](model_artifact_footprint_v10.png)",
        "",
        "## 证据矩阵",
        "",
        "| 模型 | 指标 | 样本 | 状态 | 结论 |",
        "|---|---:|---:|---|---|",
    ]
    for item in data["evaluations"]:
        value = "未测" if item.get("value") is None else f"{item['metric']}={item['value']:.4f}"
        sample = "-" if item.get("sample_size") is None else str(item["sample_size"])
        lines.append(f"| {item['name']} | {value} | {sample} | {STATUS_LABELS.get(item['status'], item['status'])} | {item['note']} |")
    lines.extend(["", "完整可视化请打开 `Ginger_V10_模型与链路实测报告.html`。", ""])
    output.write_text("\n".join(lines), encoding="utf-8")


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--manifest", type=Path, default=Path(__file__).parents[1] / "model" / "model_evaluation_v10.json")
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    data = json.loads(args.manifest.read_text(encoding="utf-8"))
    args.output.mkdir(parents=True, exist_ok=True)
    save_accuracy_chart(data, args.output / "model_accuracy_v10.png")
    save_footprint_chart(data, args.output / "model_artifact_footprint_v10.png")
    save_html(data, args.output / "Ginger_V10_模型与链路实测报告.html")
    save_markdown(data, args.output / "Ginger_V10_模型与链路实测报告.md")
    print(args.output)


if __name__ == "__main__":
    main()
