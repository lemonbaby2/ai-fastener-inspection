#include "mockplatformgateway.h"

#include <QTime>

MockPlatformGateway::MockPlatformGateway(QObject *parent)
    : PlatformGateway(parent)
{
    qRegisterMetaType<QVector<DeviceInfo>>("QVector<DeviceInfo>");
    qRegisterMetaType<QVector<CameraInfo>>("QVector<CameraInfo>");
    qRegisterMetaType<AuditEntry>("AuditEntry");

    m_timer.setInterval(1500);
    connect(&m_timer, &QTimer::timeout, this, &MockPlatformGateway::tick);
}

void MockPlatformGateway::start()
{
    emit platformReady();
    emit devicesUpdated(devices());
    emit camerasUpdated(cameras());
    m_timer.start();
}

int MockPlatformGateway::uptimeSeconds() const
{
    return m_tick * 2;
}

QString MockPlatformGateway::currentUserName() const
{
    return QStringLiteral("developer");
}

QString MockPlatformGateway::currentRole() const
{
    return QStringLiteral("developer");
}

QString MockPlatformGateway::activeDeviceId() const
{
    return m_activeDeviceId;
}

void MockPlatformGateway::setActiveDeviceId(const QString &deviceId)
{
    if (deviceId.isEmpty() || deviceId == m_activeDeviceId) {
        return;
    }
    m_activeDeviceId = deviceId;
    emit activeDeviceChanged(m_activeDeviceId);
    emit camerasUpdated(cameras());
}

QString MockPlatformGateway::platformEndpoint() const
{
    return QStringLiteral("http://192.168.1.217:8877");
}

QVector<DeviceInfo> MockPlatformGateway::devices() const
{
    const int latency = 18 + (m_tick % 7);
    return {
        {QStringLiteral("ginger_01"), QStringLiteral("Ginger 教学 01"), QStringLiteral("Ginger / ROS1"), true,
         QStringLiteral("none"), QStringLiteral("safety gate locked / bridge online"), QStringLiteral("fresh"),
         QStringLiteral("%1 ms").arg(latency), 0.63, 34},
        {QStringLiteral("robot_02"), QStringLiteral("六机扩展占位 02"), QStringLiteral("OfflineAdapter"), false,
         QStringLiteral("-"), QStringLiteral("disabled / no wifi ip"), QStringLiteral("stale"),
         QStringLiteral("-"), 0.0, 0},
        {QStringLiteral("robot_03-06"), QStringLiteral("六机扩展占位 03-06"), QStringLiteral("OfflineAdapter"), false,
         QStringLiteral("-"), QStringLiteral("disabled / independent ports reserved"), QStringLiteral("stale"),
         QStringLiteral("-"), 0.0, 0}
    };
}

QVector<CameraInfo> MockPlatformGateway::cameras() const
{
    const int baseSeq = 24121;
    return {
        {QStringLiteral("front"), QStringLiteral("前置 2D"), false, QStringLiteral("JPEG cache"), QStringLiteral("640x480"), baseSeq, 0, QStringLiteral("8766 refused / cached frame stale")},
        {QStringLiteral("sence"), QStringLiteral("场景 2D"), false, QStringLiteral("JPEG cache"), QStringLiteral("640x480"), 13984, 0, QStringLiteral("8766 refused / cached frame stale")},
        {QStringLiteral("back"), QStringLiteral("后置 2D"), false, QStringLiteral("JPEG cache"), QStringLiteral("640x480"), 5377, 0, QStringLiteral("8766 refused / cached frame stale")},
        {QStringLiteral("rgb"), QStringLiteral("3D RGB"), false, QStringLiteral("snapshot fallback"), QStringLiteral("--"), 0, 0, QStringLiteral("no cached frame")},
        {QStringLiteral("depth"), QStringLiteral("深度"), false, QStringLiteral("snapshot fallback"), QStringLiteral("--"), 0, 0, QStringLiteral("source driver offline")},
        {QStringLiteral("ir"), QStringLiteral("IR 红外"), false, QStringLiteral("snapshot fallback"), QStringLiteral("--"), 0, 0, QStringLiteral("source driver offline")}
    };
}

QVector<CourseInfo> MockPlatformGateway::courses() const
{
    return {
        {QStringLiteral("Ginger + DGX 16 周平台实训"), QStringLiteral("本科实训"), QStringLiteral("DGX-A1"), QStringLiteral("第 1-16 周"), QStringLiteral("课程设计版"), QStringLiteral("课程组")},
        {QStringLiteral("2 周综合大作业"), QStringLiteral("课程设计"), QStringLiteral("DGX-A1"), QStringLiteral("第 17-18 周"), QStringLiteral("答辩验收"), QStringLiteral("教师/企业导师")},
        {QStringLiteral("52 周科研进阶路线"), QStringLiteral("科研拓展"), QStringLiteral("DGX-R2"), QStringLiteral("选修"), QStringLiteral("前沿参考"), QStringLiteral("developer")}
    };
}

QVector<TaskInfo> MockPlatformGateway::tasks() const
{
    return {
        {QStringLiteral("task-0718"), QStringLiteral("全向底盘安全门验证"), QStringLiteral("DGX-A1"), QStringLiteral("第 3 小组"), QStringLiteral("进行中"), QStringLiteral("本次实训已开放"), QStringLiteral("ginger_01")},
        {QStringLiteral("task-0721"), QStringLiteral("六路相机同步采集"), QStringLiteral("DGX-Vision"), QStringLiteral("全班"), QStringLiteral("待验收"), QStringLiteral("采集已开放"), QStringLiteral("ginger_lab")}
    };
}

QVector<AuditEntry> MockPlatformGateway::audits() const
{
    return {
        {QStringLiteral("13:43:22"), QStringLiteral("teacher.lin"), QStringLiteral("login"), QStringLiteral("教师端登录成功，课堂会话已建立"), Severity::Success},
        {QStringLiteral("13:43:21"), QStringLiteral("teacher.lin"), QStringLiteral("account"), QStringLiteral("导入 32 名学生账号，2 条记录等待复核"), Severity::Info},
        {QStringLiteral("13:43:20"), QStringLiteral("teacher.lin"), QStringLiteral("invite"), QStringLiteral("生成 W01 课堂邀请码，有效期 30 分钟"), Severity::Info},
        {QStringLiteral("13:43:19"), QStringLiteral("teacher.lin"), QStringLiteral("approval"), QStringLiteral("批准第 3 小组进入只读诊断任务"), Severity::Success},
        {QStringLiteral("13:43:18"), QStringLiteral("teacher.lin"), QStringLiteral("grant"), QStringLiteral("学生控制授权绑定 W03-LAB，本次 App 使用期间有效"), Severity::Warning},
        {QStringLiteral("13:43:17"), QStringLiteral("safety-gate"), QStringLiteral("safety"), QStringLiteral("后向近障，底盘后退动作被安全门拒绝"), Severity::Danger},
        {QStringLiteral("13:43:16"), QStringLiteral("codex"), QStringLiteral("integration"), QStringLiteral("读取 8877 /api/health：spark-server 在线，bridge_online=true，控制未解锁"), Severity::Success},
        {QStringLiteral("13:43:15"), QStringLiteral("codex"), QStringLiteral("fleet"), QStringLiteral("robot_01 ginger 在线；robot_02-06 disabled，端口和存储边界预留"), Severity::Info},
        {QStringLiteral("13:43:14"), QStringLiteral("codex"), QStringLiteral("camera"), QStringLiteral("8766 camera bridge connection refused；前置/场景/后置仅有过期缓存帧"), Severity::Warning},
        {QStringLiteral("13:43:13"), QStringLiteral("codex"), QStringLiteral("vision"), QStringLiteral("YOLOv5 服务在线，但当前识别结果随相机缓存一起过期，App 显示为历史证据"), Severity::Warning},
        {QStringLiteral("13:43:12"), QStringLiteral("codex"), QStringLiteral("commands"), QStringLiteral("读取 24 条三语基础命令，stop/estop 可锁定态执行，其它运动需授权确认"), Severity::Success},
        {QStringLiteral("13:43:11"), QStringLiteral("codex"), QStringLiteral("middleware"), QStringLiteral("新 App 统一走 /api/platform/control/action，不允许 path/body/url 直达机器人"), Severity::Info},
        {QStringLiteral("13:43:10"), QStringLiteral("codex"), QStringLiteral("course"), QStringLiteral("已整理 16 周实训 + 2 周大作业课程设计交付结构"), Severity::Success}
    };
}

QVector<UserInfo> MockPlatformGateway::users() const
{
    return {
        {QStringLiteral("developer"), QStringLiteral("developer"), QStringLiteral("平台"), QStringLiteral("在线"), QStringLiteral("刚刚")},
        {QStringLiteral("teacher.lin"), QStringLiteral("teacher"), QStringLiteral("DGX-A1"), QStringLiteral("在线"), QStringLiteral("2 分钟前")},
        {QStringLiteral("2026071801"), QStringLiteral("student"), QStringLiteral("DGX-A1"), QStringLiteral("已授权"), QStringLiteral("5 分钟前")},
        {QStringLiteral("2026071802"), QStringLiteral("guest/pending"), QStringLiteral("-"), QStringLiteral("待激活"), QStringLiteral("12 分钟前")}
    };
}

QVector<MetricItem> MockPlatformGateway::developerMetrics() const
{
    return {
        {QStringLiteral("8877 health"), QStringLiteral("HTTP 200"), QStringLiteral("spark-server online"), Severity::Success},
        {QStringLiteral("Runtime Lock"), QStringLiteral("armed=false"), QStringLiteral("control locked"), Severity::Warning},
        {QStringLiteral("Action Queue"), QStringLiteral("P0:0 / P1:0"), QStringLiteral("front-end mock only"), Severity::Info},
        {QStringLiteral("Camera Bridge"), QStringLiteral("8766 refused"), QStringLiteral("backend/source offline"), Severity::Warning},
        {QStringLiteral("Vision Snapshot"), QStringLiteral("stale history"), QStringLiteral("cached YOLO evidence"), Severity::Warning},
        {QStringLiteral("Qt Gateway"), QStringLiteral("MockPlatformGateway"), QStringLiteral("awaiting real HTTP/WS adapter"), Severity::Info}
    };
}

QVector<ServiceStatus> MockPlatformGateway::services() const
{
    return {
        {QStringLiteral("DGX dashboard"), QStringLiteral("http://192.168.1.217:8877"), QStringLiteral("online"), QStringLiteral("HTTP 200")},
        {QStringLiteral("命令蒸馏模型"), QStringLiteral("127.0.0.1:18081/health"), QStringLiteral("online"), QStringLiteral("0.1 ms")},
        {QStringLiteral("SenseVoice 语音"), QStringLiteral("127.0.0.1:7863/health"), QStringLiteral("online"), QStringLiteral("0.0 ms")},
        {QStringLiteral("YOLOv5 视觉"), QStringLiteral("127.0.0.1:7861/health"), QStringLiteral("online / stale input"), QStringLiteral("~9 ms infer")},
        {QStringLiteral("Camera bridge"), QStringLiteral("ginger:8766"), QStringLiteral("connection refused"), QStringLiteral("-")}
    };
}

QVector<CommandInfo> MockPlatformGateway::commandLibrary() const
{
    return {
        {QStringLiteral("cmd_stop"), QStringLiteral("停止所有动作"), QStringLiteral("stop"), QStringLiteral("P0 白名单")},
        {QStringLiteral("cmd_forward"), QStringLiteral("向前移动一点"), QStringLiteral("manual_pulse_forward"), QStringLiteral("需安全门")},
        {QStringLiteral("cmd_backward"), QStringLiteral("向后退一点"), QStringLiteral("manual_pulse_backward"), QStringLiteral("需安全门")},
        {QStringLiteral("cmd_left"), QStringLiteral("向左平移一点"), QStringLiteral("manual_pulse_left"), QStringLiteral("需安全门")},
        {QStringLiteral("cmd_right"), QStringLiteral("向右平移一点"), QStringLiteral("manual_pulse_right"), QStringLiteral("需安全门")},
        {QStringLiteral("cmd_rotate_left"), QStringLiteral("原地向左转一点"), QStringLiteral("manual_rotate_left"), QStringLiteral("需安全门")},
        {QStringLiteral("cmd_rotate_right"), QStringLiteral("原地向右转一点"), QStringLiteral("manual_rotate_right"), QStringLiteral("需安全门")},
        {QStringLiteral("cmd_wave"), QStringLiteral("挥手示意"), QStringLiteral("move_arm_wave"), QStringLiteral("需控制授权")},
        {QStringLiteral("cmd_left_hand_open"), QStringLiteral("打开左手"), QStringLiteral("precision_hand_open_left"), QStringLiteral("需控制授权")},
        {QStringLiteral("cmd_left_hand_close"), QStringLiteral("左手半握"), QStringLiteral("precision_hand_close_left_half"), QStringLiteral("需控制授权")},
        {QStringLiteral("cmd_right_hand_open"), QStringLiteral("打开右手"), QStringLiteral("precision_hand_open_right"), QStringLiteral("需控制授权")},
        {QStringLiteral("cmd_right_hand_close"), QStringLiteral("右手半握"), QStringLiteral("precision_hand_close_right_half"), QStringLiteral("需控制授权")},
        {QStringLiteral("cmd_restore_home"), QStringLiteral("恢复上半身 Home"), QStringLiteral("restore_home"), QStringLiteral("需控制授权")},
        {QStringLiteral("cmd_head_left"), QStringLiteral("头部向左看"), QStringLiteral("move_head_yaw_left"), QStringLiteral("需控制授权")},
        {QStringLiteral("cmd_head_right"), QStringLiteral("头部向右看"), QStringLiteral("move_head_yaw_right"), QStringLiteral("需控制授权")},
        {QStringLiteral("cmd_head_up"), QStringLiteral("抬头"), QStringLiteral("move_head_pitch_up"), QStringLiteral("需控制授权")},
        {QStringLiteral("cmd_head_down"), QStringLiteral("低头"), QStringLiteral("move_head_pitch_down"), QStringLiteral("需控制授权")},
        {QStringLiteral("cmd_photo"), QStringLiteral("拍摄当前画面"), QStringLiteral("snapshot"), QStringLiteral("采集审计")},
        {QStringLiteral("cmd_record_start"), QStringLiteral("开始录像"), QStringLiteral("record_start"), QStringLiteral("采集审计")},
        {QStringLiteral("cmd_record_stop"), QStringLiteral("停止录像"), QStringLiteral("record_stop"), QStringLiteral("采集审计")},
        {QStringLiteral("cmd_sync_capture"), QStringLiteral("四路同步采集"), QStringLiteral("dataset_capture_sync"), QStringLiteral("采集审计")},
        {QStringLiteral("cmd_yolo_on"), QStringLiteral("开启 YOLO 叠加"), QStringLiteral("vision_yolo_enable"), QStringLiteral("只影响识别显示")},
        {QStringLiteral("cmd_yolo_smoke"), QStringLiteral("运行 YOLO smoke test"), QStringLiteral("vision_yolo_smoke"), QStringLiteral("模型诊断")},
        {QStringLiteral("cmd_voice_parse"), QStringLiteral("解析语音命令"), QStringLiteral("voice_command_parse"), QStringLiteral("dry-run 白名单")}
    };
}

QVector<DetectionInfo> MockPlatformGateway::detections(const QString &cameraId) const
{
    return {
        {QStringLiteral("person / 人"), 0.90, cameraId, QStringLiteral("历史框: front x=160 y=332 w=152 h=148")},
        {QStringLiteral("bottle / 瓶子"), 0.61, cameraId, QStringLiteral("历史框: front x=124 y=424 w=25 h=54")},
        {QStringLiteral("laptop / 笔记本电脑"), 0.55, cameraId, QStringLiteral("历史框: front x=1 y=419 w=67 h=61")},
        {QStringLiteral("cup / 水杯"), 0.79, cameraId, QStringLiteral("历史框: back x=91 y=191 w=61 h=87")},
        {QStringLiteral("chair / 椅子"), 0.71, cameraId, QStringLiteral("历史框: back x=232 y=48 w=250 h=398")}
    };
}

QVector<SettingItem> MockPlatformGateway::settings() const
{
    return {
        {QStringLiteral("平台入口"), platformEndpoint(), QStringLiteral("network")},
        {QStringLiteral("当前接入状态"), QStringLiteral("前端 mock 已集成 8877 分析，真实 HTTP/WS adapter 待实现"), QStringLiteral("integration")},
        {QStringLiteral("主相机协议"), QStringLiteral("目标 RTSP/H.264；现状 8766 离线，JPEG 缓存过期"), QStringLiteral("video")},
        {QStringLiteral("控制态 QoS"), QStringLiteral("P0/P1/P2 优先，视频/日志不得阻塞安全状态"), QStringLiteral("traffic")},
        {QStringLiteral("本地缓存"), QStringLiteral("SQLite 低敏缓存启用"), QStringLiteral("cache")},
        {QStringLiteral("许可证策略"), QStringLiteral("Qt6 LGPL 动态链接；GStreamer/OpenCV/SQLite 逐项合规"), QStringLiteral("release")}
    };
}

void MockPlatformGateway::tick()
{
    ++m_tick;
    emit ticked(uptimeSeconds());
    emit devicesUpdated(devices());
    emit camerasUpdated(cameras());

    if (m_tick % 5 == 0) {
        emit auditGenerated({QTime::currentTime().toString(QStringLiteral("HH:mm:ss")),
                             QStringLiteral("system"),
                             QStringLiteral("diagnostics"),
                             QStringLiteral("线程池和状态订阅采样正常"),
                             Severity::Info});
    }
}
