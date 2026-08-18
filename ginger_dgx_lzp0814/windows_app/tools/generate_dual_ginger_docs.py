from pathlib import Path
from docx import Document
from docx.shared import Inches, Pt
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.enum.table import WD_TABLE_ALIGNMENT, WD_CELL_VERTICAL_ALIGNMENT
from openpyxl import Workbook
from openpyxl.styles import Font, PatternFill, Alignment

OUT = Path(r"E:\师兄的项目\app验收")
OUT.mkdir(parents=True, exist_ok=True)

def setup(doc):
    sec = doc.sections[0]
    sec.top_margin = Inches(0.65); sec.bottom_margin = Inches(0.65)
    sec.left_margin = Inches(0.75); sec.right_margin = Inches(0.75)
    style = doc.styles['Normal']; style.font.name = 'Microsoft YaHei'; style.font.size = Pt(10.5)

def title(doc, text, subtitle):
    p = doc.add_paragraph(); p.alignment = WD_ALIGN_PARAGRAPH.CENTER
    r = p.add_run(text); r.bold = True; r.font.size = Pt(20)
    p = doc.add_paragraph(); p.alignment = WD_ALIGN_PARAGRAPH.CENTER
    p.add_run(subtitle).italic = True

def table(doc, headers, rows):
    t = doc.add_table(rows=1, cols=len(headers)); t.alignment = WD_TABLE_ALIGNMENT.CENTER
    t.style = 'Table Grid'
    for cell, value in zip(t.rows[0].cells, headers):
        cell.text = value; cell.vertical_alignment = WD_CELL_VERTICAL_ALIGNMENT.CENTER
        for r in cell.paragraphs[0].runs: r.bold = True
    for row in rows:
        cells = t.add_row().cells
        for cell, value in zip(cells, row): cell.text = str(value)
    return t

def make_teacher():
    d = Document(); setup(d)
    title(d, 'Ginger 双机器人教学平台教师端使用说明书', 'DHCP / RJ45 / Turinglnno 接入版 · 2026-08-06')
    d.add_heading('1. 教师端定位', level=1)
    d.add_paragraph('教师端负责设备登记、课程发布、实训编排、网络诊断、模型与日志审计。它不会绕过运动安全门；设备未就绪、状态过期、近障或急停状态下，平台必须拒绝动作。')
    d.add_heading('2. 登录与设备分工', level=1)
    table(d, ['视图', '可见内容', '禁止事项'], [
        ('教师端', '课程、学生名单、robot_01/02健康、诊断、发布与审计', '不得在课件或源码内保存密码/token'),
        ('学生端', '被分配的机器人、任务、SDK示例、提交记录', '不能修改舰队地址、桥接端口或安全策略'),
        ('开发者端', '容器、ROS、模型、指标与回归测试', '真实运动须经过安全验收和教师确认'),
    ])
    d.add_heading('3. 新 Ginger 接入流程', level=1)
    for s in [
        '在 PC 管理员 PowerShell 运行 configure_second_ginger_provisioning.ps1 -Mode Plan，确认物理 Realtek RJ45 为 Up。',
        '运行 -Mode ApplyTemporary 只增加 192.168.88.1/24 和 192.168.88.2/32 路由，不改变 WLAN 默认网关。',
        '运行 discover_second_ginger_ip.ps1。结果必须来自 RJ45 源地址；192.168.1.240 的 WLAN 响应不能当作新机器人。',
        'SSH 进入新 Ginger 后运行 ginger2_turinglnno_setup.sh，默认 DHCP；在路由器按无线 MAC 建议保留 192.168.1.241。',
        '在 DGX 通过 /health、/api/state、相机帧、/api/lidar/pointcloud 验收，记录 MAC、序列号和主机指纹。',
        '复制 robots.dual-ginger.example.yaml 为受控配置，填入实测地址后才启用 robot_02。',
        '运行 verify_second_ginger_dual_links.ps1，只有有线 192.168.88.2 和无线 192.168.1.241 都 ping 成功，才进入桥接验收。',
        '完成后运行 -Mode Restore 清理 PC 的临时地址与路由。',
    ]: d.add_paragraph(s, style='List Number')
    d.add_paragraph('DHCP 说明：DHCP 必须有服务端。普通 Windows PC 不会自动提供 DHCP；长期方案是 Turinglnno 路由器 DHCP 保留，隔离直连方案才使用接口绑定的 dnsmasq/Open DHCP Server。')
    d.add_heading('4. 课堂控制与安全', level=1)
    table(d, ['检查项', '通过条件', '失败处理'], [
        ('急停', '急停输入可读且停止优先', '锁定运动，现场复位后重新验收'),
        ('状态新鲜度', 'state/joints/odom 在 TTL 内更新', '拒绝动作并提示链路问题'),
        ('近障', 'LiDAR有效点和TF坐标正常', '拒绝前进/转向，保留只读观测'),
        ('相机', 'RGB/深度/IR帧号递增', '不把缓存或模拟帧当实测，转诊断任务'),
        ('课程发布', '学生收到版本化课件和验收标准', '撤回错误版本，保留审计记录'),
    ])
    d.add_heading('5. 常见问题', level=1)
    d.add_paragraph('RJ45 显示 169.254.*：没有租约或对端未运行 DHCP；使用临时静态探测。扫描发现 192.168.1.240：大概率是旧 Ginger 的 WLAN 路径，必须使用源地址绑定扫描确认。robot_02 端口冲突：使用 DGX 代理的 8865/8866/8867 与独立数据目录。')
    d.add_heading('6. 教师验收记录', level=1)
    table(d, ['日期', '设备', 'MAC/序列号', '无线租约', '桥接/雷达/相机', '结论'], [['', 'robot_02', '', '', '', '待验收']])
    d.add_paragraph('相关文件：Ginger_双机器人_RJ45_DHCP_WiFi接入诊断_2026-08-06.md、second_ginger_discovery_20260806.json、robots.dual-ginger.example.yaml。')
    path = OUT / 'Ginger_Jetson_教师端使用说明书_双机器人分权版_2026-08-06.docx'; d.save(path); return path

def make_student():
    d = Document(); setup(d)
    title(d, 'Ginger 双机器人教学平台学生端使用说明书', '学生实训版 · 2026-08-06')
    d.add_heading('1. 学生端能做什么', level=1)
    d.add_paragraph('学生端用于学习课件、查看教师下发任务、选择被分配的 robot_01/robot_02、运行 Python SDK 示例、观察相机和雷达证据并提交报告。IP、token、容器和安全参数由平台管理，学生不直接改网络。')
    d.add_heading('2. 一次实训流程', level=1)
    for s in [
        '打开教师发布的课程和任务，确认目标机器人在线及任务版本。',
        '先运行只读健康检查，确认状态时间戳、关节角、相机帧和 LiDAR 有效点。',
        '在模拟或 dry-run 环境编写应用层 Python；底层 SDK 负责命令白名单、限速、状态TTL和急停检查。',
        '通过教师允许的低风险动作进行验收，动作前后读取状态，异常立即停止。',
        '上传代码、日志、截图和点云/识别证据，等待教师评分。',
    ]: d.add_paragraph(s, style='List Number')
    d.add_heading('3. DHCP 与网络提示', level=1)
    d.add_paragraph('学生无需手工设置新 Ginger IP。教师完成 Turinglnno DHCP 保留后，学生只在平台设备选择器中选择 robot_02；有线 192.168.88.2 与无线 192.168.1.241 未同时通过 ping 时，提交诊断而不是反复执行运动命令。')
    d.add_heading('4. 学生代码边界', level=1)
    table(d, ['允许', '不允许'], [
        ('调用 ginger_student_sdk 的标准动作、观测和课程接口', '修改机器人 IP、桥端口、ROS参数或安全门'),
        ('在 dry-run 中组合动作并写测试', '绕过急停、近障、状态过期检查'),
        ('提交代码、rosbag索引、识别/点云证据', '把密码、token、私钥上传到作业'),
    ])
    d.add_heading('5. 失败时如何处理', level=1)
    d.add_paragraph('看到“机器人离线/状态过期/雷达不可用/未解锁”时，停止动作，截图页面状态和时间戳，提交诊断任务。平台拒绝动作是安全功能，不是编程失败。')
    d.add_heading('6. 作业提交清单', level=1)
    table(d, ['项目', '要求', '完成'], [('应用层源码', '可复现、无密钥', '□'), ('测试日志', '包含时间戳和机器人ID', '□'), ('传感器证据', '相机帧号、LiDAR点数/坐标', '□'), ('报告', '说明算法、延迟和失败案例', '□')])
    path = OUT / 'Ginger_Jetson_学生端使用说明书_双机器人分权版_2026-08-06.docx'; d.save(path); return path

def make_xlsx():
    wb = Workbook(); ws = wb.active; ws.title = '接入验收'
    headers = ['阶段','命令/动作','预期结果','证据文件','负责人','状态']
    ws.append(headers)
    rows = [
        ['PC发现','discover_second_ginger_ip.ps1','仅出现RJ45源地址的服务','second_ginger_discovery_20260806.json','教师/网络','待执行'],
        ['临时配网','configure... -Mode ApplyTemporary','新增192.168.1.159与/32路由','网络适配器截图','网络','待执行'],
        ['Wi-Fi','ginger2_turinglnno_setup.sh','获得DHCP租约/保留192.168.1.241','nmcli与路由器租约','机器人','待执行'],
        ['桥接','/health /api/state','状态持续更新','HTTP响应与日志','开发者','待执行'],
        ['传感器','/api/lidar/pointcloud + 相机','点数、坐标、帧号真实递增','rosbag/截图','视觉/SLAM','待执行'],
        ['回滚','-Mode Restore','PC临时配置删除','命令输出','网络','待执行'],
    ]
    for row in rows: ws.append(row)
    ws.freeze_panes = 'A2'; ws.auto_filter.ref = ws.dimensions
    for cell in ws[1]: cell.font = Font(bold=True, color='FFFFFF'); cell.fill = PatternFill('solid', fgColor='2F75B5'); cell.alignment = Alignment(horizontal='center')
    for col, width in {'A':14,'B':42,'C':42,'D':38,'E':14,'F':12}.items(): ws.column_dimensions[col].width = width
    path = OUT / 'Ginger_双机器人_DHCP_WiFi接入验收表_2026-08-06.xlsx'; wb.save(path); return path

if __name__ == '__main__':
    print(make_teacher()); print(make_student()); print(make_xlsx())
