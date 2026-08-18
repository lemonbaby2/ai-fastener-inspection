from __future__ import annotations

import hashlib
import html
import json
import shutil
import zipfile
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
SITE = ROOT / "dgx_backend" / "web" / "ginger_course"
ASSETS = SITE / "assets"
PACKAGES = ROOT / "docs" / "course" / "packages"


CHAPTERS = [
    {
        "title": "平台基线、设备身份与安全规范",
        "phase": "基础与安全",
        "hours": "3 学时",
        "goals": ["识别 PC、DGX、Jetson 与 Ginger 的职责边界", "完成只读健康检查和设备身份核验", "掌握急停优先、动作确认和全程留痕规则"],
        "theory": "App 只负责教学交互和请求编排，DGX 平台负责鉴权、审计与模型服务，Jetson 负责设备侧桥接。任何真实动作都必须绑定明确的 device_id，并同时满足身份、状态桥和运行时授权。停止类命令保持最高优先级。",
        "api": "GET /health、GET /api/robots、GET /api/system/integration-status",
        "lab": ["确认 App 当前设备与机身标签一致", "读取两个平台 Endpoint 的健康状态，不发送动作", "模拟离线、身份不一致和安全门关闭三种状态", "导出诊断结果并记录时间、设备 ID 与请求 ID"],
        "code": "from ginger_dgx_client import GingerDGX\n\nclient = GingerDGX('http://192.168.1.217:8877')\nprint(client.health())\nprint(client.robots())",
        "safety": "本章禁止真实运动；不得把密码、token、SSH 私钥写入代码、截图或日志。",
        "deliverable": "设备基线表、健康检查 JSON、三种异常状态截图和安全测验记录。",
        "quiz": ["为什么动作请求必须携带 device_id？", "安全门关闭时仍应允许哪类命令？", "日志中哪些凭据必须脱敏？"],
    },
    {
        "title": "状态读取、Endpoint 与弱网诊断",
        "phase": "基础与安全",
        "hours": "3 学时",
        "goals": ["理解服务器预设与平台 Endpoint 的选择链路", "区分 offline、pending、degraded 与 ready", "用请求 ID 串联 App、平台和设备侧日志"],
        "theory": "系统设置页保存设备预设，二次编程页根据当前 device_id 选择对应 Endpoint。ginger-01 使用 DGX 端点，ginger-02 使用 Jetson 端点；预留设备默认禁用。弱网判断必须结合 TCP 可达、HTTP 状态、桥接心跳与数据新鲜度，不能只看单次 ping。",
        "api": "GET /health、GET /api/system/health、GET /api/robots/{device_id}/state",
        "lab": ["分别选择 ginger-01 与 ginger-02 并核对 API 预览", "记录成功、超时、拒绝连接三类结果", "验证不可达设备不会回退到其他机器人", "按 request_id 检索对应审计条目"],
        "code": "import requests\n\nfor base in ('http://192.168.1.217:8877', 'http://192.168.1.203:8877'):\n    try:\n        r = requests.get(base + '/health', timeout=2)\n        print(base, r.status_code, r.json())\n    except requests.RequestException as exc:\n        print(base, 'offline', type(exc).__name__)",
        "safety": "端点不可达时保持失败，不允许静默切换设备；诊断脚本只调用只读接口。",
        "deliverable": "双端点连通性表、状态判定说明、请求 ID 追踪样例。",
        "quiz": ["单次 ping 成功为什么不能代表平台 ready？", "设备离线时为什么禁止自动换绑？", "超时和 HTTP 503 应如何分别记录？"],
    },
    {
        "title": "低速底盘脉冲与动作回读",
        "phase": "机器人动作",
        "hours": "4 学时",
        "goals": ["使用受限时长和速度的底盘脉冲", "执行先 dry-run、再确认、后回读的闭环", "识别拒绝、超时与完成状态"],
        "theory": "底盘教学使用短时脉冲而不是持续速度指令。平台先解析自然语言并返回命令 ID、参数和安全规则；学生确认后才提交真实动作。动作完成必须以设备回读和审计记录为准，不能仅以按钮点击成功为准。",
        "api": "POST /api/ai/text（execute=false/true）、GET /api/actions/{request_id}",
        "lab": ["在空旷区域完成现场安全确认", "依次 dry-run 前进、后退、左右平移和原地转向", "只选择一个方向执行低速短脉冲", "比较提交响应、动作反馈与最终审计状态"],
        "code": "payload = {'text': '向前移动一点', 'execute': False,\n           'source': 'secondary_programming'}\npreview = requests.post(base + '/api/ai/text', json=payload, timeout=5).json()\nprint(preview['command_id'], preview.get('safety'))",
        "safety": "每组必须有安全员；真实动作前清空 2 米范围，首次只执行最短脉冲；异常立即停止。",
        "deliverable": "六方向 dry-run 表、一条真实动作回读、异常停止记录。",
        "quiz": ["为什么使用短脉冲而不是持续速度？", "按钮返回成功是否等于动作完成？", "真实动作前需要核对哪些状态？"],
    },
    {
        "title": "头部、手臂与灵巧手高层动作",
        "phase": "机器人动作",
        "hours": "4 学时",
        "goals": ["调用白名单高层动作而非裸关节轨迹", "理解 Home、挥手、头部与手部模板", "记录动作边界、恢复路径和拒绝原因"],
        "theory": "课程只开放经过速度、幅度和超时约束的高层动作模板。头部、手臂和灵巧手动作共享控制授权，但风险边界不同。每次实验从 Home 开始，以 Home 或停止结束，避免上一动作残留姿态影响下一组。",
        "api": "POST /api/ai/text、POST /api/actions、GET /api/actions/{request_id}",
        "lab": ["对挥手、抬头、低头、左右看进行 dry-run", "对左右手打开与半握检查动作映射", "选取一个上半身动作在教师确认后执行", "调用恢复 Home 并核对最终姿态状态"],
        "code": "for text in ['挥手示意', '打开左手', '头部向右看', '恢复上半身 Home']:\n    result = requests.post(base + '/api/ai/text', json={\n        'text': text, 'execute': False, 'source': 'course-lab'\n    }, timeout=5).json()\n    print(text, result.get('command_id'), result.get('allowed'))",
        "safety": "不开放裸关节角度和任意轨迹；人员不得进入手臂运动包络；执行前确认周边无夹持物。",
        "deliverable": "动作模板矩阵、四类 dry-run JSON、一条 Home 恢复证据。",
        "quiz": ["为什么课程不直接开放裸关节轨迹？", "不同动作之间为什么要恢复 Home？", "手部动作的主要现场风险是什么？"],
    },
    {
        "title": "数字音频采集与样本质量",
        "phase": "语音与意图",
        "hours": "3 学时",
        "goals": ["使用 App 录音入口采集可复现语音样本", "理解采样率、通道、时长与信噪比", "建立音频文件与元数据清单"],
        "theory": "语音链路先保证采集质量，再讨论识别模型。每条样本需要记录说话语言、设备、采样率、时长、场景噪声和哈希。原始音频与转写分开保存，便于复查错误来自采集还是识别。",
        "api": "App 录音控件、POST /api/audio/transcribe、审计事件 secondary_programming",
        "lab": ["分别采集普通话、粤语和英文短命令", "制造一条低音量和一条背景噪声样本", "比较波形时长、文件大小与识别结果", "生成包含 SHA256 的音频 manifest"],
        "code": "from pathlib import Path\nimport hashlib\n\nfor wav in Path('samples').glob('*.wav'):\n    digest = hashlib.sha256(wav.read_bytes()).hexdigest()\n    print(wav.name, wav.stat().st_size, digest)",
        "safety": "音频中不得包含口令、个人敏感信息或未授权人员对话；采集前取得同意。",
        "deliverable": "三语音频样本包、manifest、质量对比表与脱敏说明。",
        "quiz": ["为什么原始音频与转写要分开保存？", "manifest 至少需要哪些字段？", "低信噪比会造成哪些识别偏差？"],
    },
    {
        "title": "SenseVoice 多语种识别与转写评测",
        "phase": "语音与意图",
        "hours": "4 学时",
        "goals": ["完成普通话、粤语和英文转写", "计算命令级准确率并分析错误类型", "区分语音转写与动作执行"],
        "theory": "ASR 输出文本和语言信息，不应直接驱动机器人。转写结果还要经过文本清洗、意图解析、白名单匹配和安全门。评测需保留参考文本、模型文本、语言、耗时和错误分类。",
        "api": "POST /api/audio/transcribe、POST /api/ai/text（execute=false）",
        "lab": ["对上一章样本执行批量转写", "按语言统计完全匹配率和关键词命中率", "将转写文本送入 dry-run 意图解析", "人工标注口音、噪声、漏词和同音错误"],
        "code": "def normalized(text):\n    return ''.join(text.lower().split()).replace('，', '').replace('。', '')\n\nscore = sum(normalized(a) == normalized(b) for a, b in pairs) / len(pairs)\nprint(f'exact_match={score:.2%}')",
        "safety": "ASR 置信度不足或文本歧义时只展示候选，不进入真实执行；停止词优先识别。",
        "deliverable": "三语转写表、准确率统计、错误分析和 dry-run 对照。",
        "quiz": ["ASR 文本为什么不能直接驱动机器人？", "完全匹配率与关键词命中率有何区别？", "低置信度结果应如何处理？"],
    },
    {
        "title": "文本清洗、JSON 意图与参数校验",
        "phase": "语音与意图",
        "hours": "4 学时",
        "goals": ["把自然语言稳定映射为结构化意图", "校验参数 JSON 与禁止字段", "处理歧义、未知命令和注入文本"],
        "theory": "二次编程页面只允许业务参数，不接受裸 path、body、token 或密码。平台解析后返回 command_id、slots、confirmation 和 safety。客户端不自行拼接设备 API，也不根据自由文本绕过白名单。",
        "api": "POST /api/ai/text，字段 text、execute、source、parameters",
        "lab": ["为同一动作编写三种自然语言表达", "输入合法与非法参数 JSON 并比较响应", "测试未知命令、混合命令和提示注入文本", "确认停止词不会被普通动作覆盖"],
        "code": "request = {\n  'text': '打开右手',\n  'execute': False,\n  'source': 'secondary_programming',\n  'parameters': {'lesson': 'ch07'}\n}\nprint(json.dumps(request, ensure_ascii=False, indent=2))",
        "safety": "任何未知、混合或越权意图均默认拒绝；客户端不得接受可执行 URL、脚本或凭据字段。",
        "deliverable": "意图同义句集、参数校验用例、拒绝样本和解析报告。",
        "quiz": ["为什么客户端不能自由拼接设备 API？", "哪些参数字段必须禁止？", "混合命令为什么应默认拒绝？"],
    },
    {
        "title": "24 条白名单命令与二次编程工作台",
        "phase": "语音与意图",
        "hours": "5 学时",
        "goals": ["掌握 24 条当前有效命令的动作映射", "使用独立大页面完成选择、预览、dry-run 与导出", "验证停止优先与普通动作安全门"],
        "theory": "工作台左侧固定显示 24 条命令，中间编辑目标设备、自然语言和参数 JSON，底部汇总请求 ID、模式与反馈。预览固定调用 /api/ai/text。停止命令在安全门关闭时仍可提交，其他真实动作必须通过身份、桥接和运行时授权。",
        "api": "POST /api/ai/text、动作反馈信号、CSV 测试结果导出",
        "lab": ["逐条选择 24 条命令并检查 API 预览", "对 24 条命令全部执行 dry-run", "验证普通动作在安全门关闭时被锁定", "验证停止命令始终可提交并导出 CSV"],
        "code": "for row in command_matrix:\n    response = client.parse_text(row['zh_example'], execute=False)\n    assert response['command_id'] == row['command_id']\n    assert response.get('execute') is False",
        "safety": "批量验收只能使用 dry-run；真实动作必须逐条人工确认。停止命令不得被普通动作状态锁禁用。",
        "deliverable": "24 条命令结果 CSV、动作映射 Excel、失败项说明和审计检索记录。",
        "quiz": ["二次编程页为什么要独立成大页面？", "24 条批量测试为什么只允许 dry-run？", "停止命令的优先级规则是什么？"],
    },
    {
        "title": "OpenCV 图像基础与相机标定证据",
        "phase": "视觉与多模态",
        "hours": "4 学时",
        "goals": ["读取图像尺寸、颜色空间与时间戳", "完成基础相机质量检查", "建立图像、标定结果与设备身份关联"],
        "theory": "视觉实验首先验证图像是否来自正确设备、正确相机和正确时间。课程使用 OpenCV 完成读取、颜色转换、清晰度估计和标定结果检查。所有图片都应进入 manifest，避免模型报告与原始证据脱节。",
        "api": "POST /api/ai/text（拍照/录像/同步采集）、媒体 manifest",
        "lab": ["通过拍照命令生成一帧审计图像", "读取尺寸、通道和 Laplacian 清晰度", "检查时间戳与 device_id", "整理原图、处理图和参数 manifest"],
        "code": "import cv2\n\nimage = cv2.imread('frame.jpg')\ngray = cv2.cvtColor(image, cv2.COLOR_BGR2GRAY)\nsharpness = cv2.Laplacian(gray, cv2.CV_64F).var()\nprint(image.shape, sharpness)",
        "safety": "不得采集无授权人脸或敏感屏幕；图像处理不能覆盖原始文件；证据必须保留哈希。",
        "deliverable": "原图、处理图、清晰度表、标定检查与媒体 manifest。",
        "quiz": ["为什么时间戳和 device_id 是视觉证据的一部分？", "清晰度指标低说明什么？", "为什么不能覆盖原始图片？"],
    },
    {
        "title": "YOLO 目标检测、数据集与模型证据",
        "phase": "视觉与多模态",
        "hours": "5 学时",
        "goals": ["理解检测框、类别和置信度", "运行 YOLO 叠加与 smoke test", "用模型报告而非口头结论说明效果"],
        "theory": "目标检测输出类别、置信度和边界框。验收要同时记录输入图像、模型版本、推理耗时、输出 JSON 和叠加图。课程包附带 V10 模型准确率与工件体积图，帮助区分模型能力、运行成本和输入质量问题。",
        "api": "vision_yolo_enable、vision_yolo_smoke、检测结果与模型健康状态",
        "lab": ["对标准样本运行 smoke test", "核对检测 JSON 与叠加框", "比较不同置信度阈值的误检和漏检", "阅读准确率与模型体积图并形成结论"],
        "code": "for det in detections:\n    if det['confidence'] >= 0.60:\n        x, y, w, h = det['bbox']\n        print(det['class_name'], round(det['confidence'], 3), x, y, w, h)",
        "safety": "模型输出只作为感知证据，不自动触发机器人动作；低置信度结果必须人工复核。",
        "deliverable": "检测 JSON、叠加图、阈值对比表和 V10 模型证据解读。",
        "quiz": ["误检与漏检分别如何定义？", "为什么要同时保存原图和输出 JSON？", "检测结果为什么不能直接触发动作？"],
        "visual": "model_accuracy_v10.png",
    },
    {
        "title": "VLM 场景理解、提示词与证据对齐",
        "phase": "视觉与多模态",
        "hours": "5 学时",
        "goals": ["构造可验证的场景理解问题", "把 VLM 描述与图像、检测框和时间戳对齐", "识别幻觉、不确定性和证据缺失"],
        "theory": "VLM 适合生成场景摘要与问答，但输出必须能回到具体图像和时间点。课程要求提示词包含观察范围和输出格式，不要求模型推断看不到的信息。VLM 结论与 YOLO 结果冲突时，以原始图像和人工复核为准。",
        "api": "VLM 模型健康、场景理解请求、模型调用日志",
        "lab": ["针对同一图像编写开放式与结构化提示词", "要求输出对象、位置、置信说明和证据限制", "比较 VLM 描述与 YOLO 检测结果", "标注幻觉、遗漏与无法判断三类结果"],
        "code": "prompt = '''只根据输入图像回答。输出 JSON：\nobjects、relative_positions、uncertainties、evidence_limits。\n看不清时写 unknown，不补充图像外信息。'''",
        "safety": "VLM 输出不得作为未经确认的动作参数；涉及人员、危险物或不确定场景时必须人工复核。",
        "deliverable": "提示词版本、VLM JSON、YOLO 对照和证据限制说明。",
        "quiz": ["什么是 VLM 幻觉？", "为什么提示词要要求 evidence_limits？", "VLM 与检测结果冲突时如何处理？"],
        "visual": "model_artifact_footprint_v10.png",
    },
    {
        "title": "综合课程设计：语音、视觉与动作闭环",
        "phase": "综合验收",
        "hours": "8 学时",
        "goals": ["设计一条可审计的多模态任务链", "完成异常注入、停止与恢复测试", "提交可复现的源码、日志、表格和校验文件"],
        "theory": "综合项目把音频采集、ASR、文本清洗、24 条命令解析、视觉证据和受控动作串成闭环。项目不以动作数量评分，而以安全边界、证据完整、异常处理和复现能力评分。所有阶段都使用同一 request_id 或可追溯关联 ID。",
        "api": "音频转写、/api/ai/text、模型服务、动作反馈、审计与导出接口",
        "lab": ["选择一个不依赖空间规划的机器人交互主题", "设计正常流、设备离线、低置信度和安全门关闭用例", "先完成全链路 dry-run，再由教师批准一个真实动作", "打包源码、配置模板、日志、Excel、媒体 manifest 与 SHA256"],
        "code": "result = pipeline.run(audio='command.wav', execute=False)\nassert result.device_id == expected_device\nassert result.command_id in allowed_24\nassert result.audit_request_id\nprint(result.evidence_manifest)",
        "safety": "综合项目不得增加新的运动意图，不得绕过安全门，不得提交凭据；真实动作只允许单条、低速、现场确认执行。",
        "deliverable": "课程设计 ZIP、演示视频、完整日志、24 条 Excel、SHA256SUMS 与答辩材料。",
        "quiz": ["综合项目的主要评分证据是什么？", "异常注入至少应覆盖哪些状态？", "交付 ZIP 为什么需要 SHA256？"],
    },
]


CSS = """
:root{--ink:#18211d;--muted:#5e6964;--line:#d9e0dc;--paper:#fff;--soft:#f3f6f4;--green:#167d63;--red:#b4232f;--amber:#a85d00;--blue:#25658f}*{box-sizing:border-box}body{margin:0;background:#edf1ef;color:var(--ink);font-family:"Microsoft YaHei",Arial,sans-serif;line-height:1.7;letter-spacing:0}.topbar{position:sticky;top:0;z-index:5;background:#fff;border-bottom:1px solid var(--line)}.topbar .inner{max-width:1240px;margin:auto;min-height:58px;display:flex;align-items:center;justify-content:space-between;padding:8px 24px;gap:18px}.brand{font-weight:800;color:var(--green)}.topbar a{color:#34443d;text-decoration:none;margin-left:12px;font-size:14px}.wrap{max-width:1240px;margin:auto;padding:28px 24px 54px}.cover{background:#17352e;color:#fff;padding:42px;border-radius:6px;min-height:330px;display:grid;align-content:end;background-image:linear-gradient(90deg,rgba(23,53,46,.96),rgba(23,53,46,.80)),url('model_accuracy_v10.png');background-size:cover;background-position:center}.cover h1{font-size:42px;line-height:1.2;margin:8px 0 12px;max-width:760px}.cover p{max-width:780px;color:#d6e5df}.eyebrow{font:700 12px Consolas,monospace;color:#75d4b7}.stats{display:grid;grid-template-columns:repeat(4,1fr);border:1px solid rgba(255,255,255,.22);margin-top:24px}.stats div{padding:12px;border-right:1px solid rgba(255,255,255,.22)}.stats div:last-child{border:0}.stats b,.stats span{display:block}.stats span{font-size:12px;color:#bed3cb}.intro,.chapter-grid,.section{margin-top:22px}.intro{display:grid;grid-template-columns:1.3fr .7fr;gap:18px}.panel,.chapter{background:#fff;border:1px solid var(--line);border-radius:6px;padding:22px}.panel h2,.section h2{margin-top:0}.notice{border-left:4px solid var(--red);background:#fff7f7}.chapter-grid{display:grid;grid-template-columns:repeat(3,1fr);gap:14px}.chapter{text-decoration:none;color:inherit;min-height:190px;display:flex;flex-direction:column}.chapter:hover{border-color:var(--green);box-shadow:0 6px 20px rgba(23,53,46,.08)}.chapter .num{font:700 12px Consolas,monospace;color:var(--green)}.chapter h3{font-size:18px;line-height:1.45;margin:10px 0}.chapter p{color:var(--muted);font-size:13px;margin:0}.chapter .meta{margin-top:auto;padding-top:14px;color:var(--blue);font-size:12px}.chapter-head{background:#17352e;color:#fff;padding:30px 34px;border-radius:6px}.chapter-head h1{font-size:32px;line-height:1.3;margin:8px 0}.chapter-head p{color:#d4e2dd}.section{background:#fff;border:1px solid var(--line);border-radius:6px;padding:26px}.section h2{font-size:21px;border-bottom:1px solid var(--line);padding-bottom:10px}.grid2{display:grid;grid-template-columns:1fr 1fr;gap:18px}.flow{display:grid;grid-template-columns:repeat(4,1fr);gap:8px;margin:18px 0}.flow div{background:var(--soft);border:1px solid var(--line);padding:14px;text-align:center;font-size:13px}.flow b{display:block;color:var(--green);font:700 12px Consolas,monospace}.api{font-family:Consolas,monospace;color:var(--blue);overflow-wrap:anywhere}.code{background:#101923;color:#dce8e3;padding:18px;border-radius:5px;overflow:auto;font:13px/1.65 Consolas,monospace;white-space:pre-wrap}.safety{border-left:4px solid var(--red);background:#fff7f7}.deliverable{border-left:4px solid var(--green);background:#f4fbf8}.visual{width:100%;max-height:420px;object-fit:contain;border:1px solid var(--line);background:#fff}.chapter-footer{display:flex;justify-content:space-between;gap:12px;margin-top:22px}.chapter-footer a{background:#fff;border:1px solid var(--line);border-radius:4px;padding:9px 13px;color:var(--green);text-decoration:none}.small{font-size:12px;color:var(--muted)}table{width:100%;border-collapse:collapse;background:#fff}th,td{border:1px solid var(--line);padding:10px;text-align:left;vertical-align:top}th{background:var(--soft)}@media(max-width:900px){.chapter-grid{grid-template-columns:1fr 1fr}.intro,.grid2{grid-template-columns:1fr}.flow{grid-template-columns:1fr 1fr}.cover h1{font-size:34px}.stats{grid-template-columns:1fr 1fr}}@media(max-width:620px){.wrap,.topbar .inner{padding-left:14px;padding-right:14px}.cover{padding:26px 20px}.cover h1{font-size:28px}.chapter-grid,.flow{grid-template-columns:1fr}.stats{grid-template-columns:1fr}.stats div{border-right:0;border-bottom:1px solid rgba(255,255,255,.22)}}@media print{.topbar{display:none}body{background:#fff}.wrap{max-width:none;padding:0}.section{break-inside:avoid}}
""".strip()


def page_shell(title: str, body: str) -> str:
    return f"""<!doctype html>
<html lang="zh-CN"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>{html.escape(title)}</title><link rel="stylesheet" href="assets/style.css"></head>
<body><header class="topbar"><div class="inner"><div class="brand">GINGER ROBOT · 工程实训课程</div><nav><a href="index.html">课程目录</a><a href="ch08.html">24 条命令</a><a href="ch12.html">课程设计</a></nav></div></header>
<main class="wrap">{body}</main></body></html>"""


def render_index() -> str:
    cards = []
    for number, chapter in enumerate(CHAPTERS, 1):
        cards.append(f"""<a class="chapter" href="ch{number:02d}.html"><div class="num">CH {number:02d} · {chapter['phase']} · {chapter['hours']}</div><h3>{html.escape(chapter['title'])}</h3><p>{html.escape('；'.join(chapter['goals']))}</p><div class="meta">实验 · 代码 · 安全 · 验收 · 测验 · PPT 提纲</div></a>""")
    body = f"""
<section class="cover"><div class="eyebrow">GINGER V10 · 12 CHAPTERS · OFFLINE HTML</div><h1>Ginger 机器人应用与二次编程工程实训</h1><p>参考 Patrol 课程的章节深度与验收结构，重新设计为 Ginger 专属课程。课程覆盖双端点、语音、24 条命令、受控动作、OpenCV、YOLO、VLM 与综合项目。</p><div class="stats"><div><b>12 章</b><span>课程网页</span></div><div><b>52 学时</b><span>理论与实践</span></div><div><b>24 条</b><span>动作白名单</span></div><div><b>2 个</b><span>当前平台端点</span></div></div></section>
<section class="intro"><div class="panel"><h2>课程使用方式</h2><p>每章依次完成学习目标、核心原理、接口链路、实验、代码、安全边界、验收证据和测验。第 8 章集中完成 24 条命令 dry-run；第 12 章提交综合课程设计 ZIP、Excel、日志与 SHA256。</p><div class="flow"><div><b>01</b>课前检查</div><div><b>02</b>接口预览</div><div><b>03</b>受控实验</div><div><b>04</b>证据归档</div></div></div><div class="panel notice"><h2>范围边界</h2><p>本课程不提供空间规划、环境地图、位置估计、航点或无人车巡检类教学功能。Patrol 压缩包仅用于参考课程组织方式，其机器人专属能力不进入 Ginger App 页面和 24 条命令。</p><p class="small">真实动作必须通过现场安全确认；所有批量验收默认使用 dry-run。</p></div></section>
<h2>章节目录</h2><section class="chapter-grid">{''.join(cards)}</section>
<section class="section"><h2>平台预设</h2><table><thead><tr><th>设备</th><th>Endpoint</th><th>状态策略</th></tr></thead><tbody><tr><td>ginger-01</td><td class="api">http://192.168.1.217:8877</td><td>DGX 主端点，真实动作仍需安全门</td></tr><tr><td>ginger-02</td><td class="api">http://192.168.1.203:8877</td><td>Jetson 端点，现场不可达时保持 offline/pending</td></tr><tr><td>ginger-03</td><td>未分配</td><td>预留、禁用</td></tr><tr><td>patrol-01..03</td><td>未分配</td><td>预留、禁用，不进入 Ginger 课程</td></tr></tbody></table></section>
"""
    return page_shell("Ginger 机器人 12 章工程实训课程", body)


def render_chapter(number: int, chapter: dict[str, object]) -> str:
    previous_link = "index.html" if number == 1 else f"ch{number - 1:02d}.html"
    next_link = "index.html" if number == len(CHAPTERS) else f"ch{number + 1:02d}.html"
    list_items = lambda values: "".join(f"<li>{html.escape(str(value))}</li>" for value in values)
    visual = ""
    if chapter.get("visual"):
        visual = f"<section class='section'><h2>项目模型证据</h2><img class='visual' src='assets/{chapter['visual']}' alt='V10 模型评估图'><p class='small'>图表来自当前 V10 项目模型评估产物，随课程包离线分发。</p></section>"
    body = f"""
<header class="chapter-head"><div class="eyebrow">CH {number:02d} · {chapter['phase']} · {chapter['hours']}</div><h1>{html.escape(str(chapter['title']))}</h1><p>Ginger V10 机器人应用与二次编程工程实训</p></header>
<section class="section"><h2>1. 学习目标</h2><ol>{list_items(chapter['goals'])}</ol></section>
<section class="section"><h2>2. 核心原理</h2><p>{html.escape(str(chapter['theory']))}</p><div class="flow"><div><b>INPUT</b>设备与数据</div><div><b>PARSE</b>白名单解析</div><div><b>GATE</b>安全校验</div><div><b>EVIDENCE</b>反馈与审计</div></div></section>
<section class="section"><h2>3. 接口与数据链路</h2><p class="api">{html.escape(str(chapter['api']))}</p><p>实验记录至少包含时间、device_id、Endpoint、command_id、request_id、执行模式、响应状态和证据文件哈希。真实动作与 dry-run 必须清楚区分。</p></section>
<section class="section"><h2>4. 工程实验</h2><ol>{list_items(chapter['lab'])}</ol></section>
<section class="section"><h2>5. 编程实践</h2><pre class="code">{html.escape(str(chapter['code']))}</pre><p class="small">示例仅展示课程调用结构；地址、超时和凭据应通过安全配置管理，不能硬编码秘密信息。</p></section>
<section class="grid2"><div class="section safety"><h2>6. 安全边界</h2><p>{html.escape(str(chapter['safety']))}</p></div><div class="section deliverable"><h2>7. 验收产物</h2><p>{html.escape(str(chapter['deliverable']))}</p></div></section>
{visual}
<section class="section"><h2>8. 随堂测验</h2><ol>{list_items(chapter['quiz'])}</ol></section>
<section class="section"><h2>9. 课件制作提纲</h2><table><thead><tr><th>页次</th><th>标题</th><th>讲授重点</th></tr></thead><tbody><tr><td>1</td><td>问题与目标</td><td>场景、学习目标、预期证据</td></tr><tr><td>2-3</td><td>系统与原理</td><td>输入、解析、安全门、反馈链路</td></tr><tr><td>4</td><td>接口示例</td><td>请求字段、响应字段、错误处理</td></tr><tr><td>5-7</td><td>实验演示</td><td>准备、dry-run、执行或分析、回读</td></tr><tr><td>8</td><td>安全与异常</td><td>拒绝条件、停止策略、脱敏</td></tr><tr><td>9</td><td>验收</td><td>日志、表格、媒体与 SHA256</td></tr><tr><td>10</td><td>测验与复盘</td><td>三道问题和改进方向</td></tr></tbody></table></section>
<footer class="chapter-footer"><a href="{previous_link}">上一章</a><a href="index.html">返回目录</a><a href="{next_link}">下一章</a></footer>
"""
    return page_shell(f"第 {number} 章 · {chapter['title']}", body)


def write_site() -> None:
    ASSETS.mkdir(parents=True, exist_ok=True)
    PACKAGES.mkdir(parents=True, exist_ok=True)
    (ASSETS / "style.css").write_text(CSS, encoding="utf-8")
    for image in ("model_accuracy_v10.png", "model_artifact_footprint_v10.png"):
        shutil.copy2(ROOT / "dgx_backend" / "web" / "reports" / image, ASSETS / image)
    (SITE / "index.html").write_text(render_index(), encoding="utf-8")
    for number, chapter in enumerate(CHAPTERS, 1):
        (SITE / f"ch{number:02d}.html").write_text(render_chapter(number, chapter), encoding="utf-8")
    manifest = {
        "course_id": "ginger-v10-html-course-20260819",
        "title": "Ginger 机器人应用与二次编程工程实训",
        "chapters": len(CHAPTERS),
        "hours": 52,
        "command_count": 24,
        "endpoints": ["http://192.168.1.217:8877", "http://192.168.1.203:8877"],
        "excluded": ["spatial_planning", "environment_maps", "position_estimation", "waypoints", "vehicle_inspection"],
        "files": ["index.html", *[f"ch{i:02d}.html" for i in range(1, 13)], "assets/style.css"],
    }
    (SITE / "course_manifest.json").write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8")


def add_to_zip(archive: zipfile.ZipFile, source: Path, arcname: str) -> None:
    archive.write(source, arcname)


def package_course() -> list[Path]:
    outputs: list[Path] = []
    common_assets = [ASSETS / "style.css", ASSETS / "model_accuracy_v10.png", ASSETS / "model_artifact_footprint_v10.png"]
    for number, chapter in enumerate(CHAPTERS, 1):
        path = PACKAGES / f"Ginger课程_CH{number:02d}_{chapter['title']}.zip"
        with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED, compresslevel=9) as archive:
            add_to_zip(archive, SITE / f"ch{number:02d}.html", "index.html")
            for asset in common_assets:
                add_to_zip(archive, asset, f"assets/{asset.name}")
            readme = f"第 {number} 章：{chapter['title']}\n离线打开 index.html。\n真实动作遵循现场安全确认，批量验收仅使用 dry-run。\n"
            archive.writestr("README.txt", readme.encode("utf-8"))
        outputs.append(path)
    full = PACKAGES / "Ginger机器人12章HTML课程_20260819.zip"
    with zipfile.ZipFile(full, "w", zipfile.ZIP_DEFLATED, compresslevel=9) as archive:
        for source in sorted(SITE.rglob("*")):
            if source.is_file():
                add_to_zip(archive, source, source.relative_to(SITE).as_posix())
    outputs.append(full)
    return outputs


def write_checksums(outputs: list[Path]) -> None:
    lines = []
    for path in outputs:
        digest = hashlib.sha256(path.read_bytes()).hexdigest()
        lines.append(f"{digest}  {path.name}")
    (PACKAGES / "SHA256SUMS_Ginger_HTML_Course_20260819.txt").write_text("\n".join(lines) + "\n", encoding="utf-8")


if __name__ == "__main__":
    write_site()
    archives = package_course()
    write_checksums(archives)
    print(f"Generated {len(CHAPTERS)} chapters and {len(archives)} archives in {PACKAGES}")
