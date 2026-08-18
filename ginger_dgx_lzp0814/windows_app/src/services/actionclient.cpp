#include "actionclient.h"

#include <QDateTime>
#include <QJsonObject>
#include <QJsonArray>
#include <QJsonDocument>
#include <QJsonValue>
#include <QNetworkReply>
#include <QNetworkRequest>
#include <QSet>
#include <QThread>
#include <QUrl>
#include <QUuid>
#include <QVariantMap>

QString severityText(Severity severity)
{
    switch (severity) {
    case Severity::Info:
        return QStringLiteral("信息");
    case Severity::Success:
        return QStringLiteral("正常");
    case Severity::Warning:
        return QStringLiteral("警告");
    case Severity::Danger:
        return QStringLiteral("危险");
    }
    return QStringLiteral("未知");
}

QString actionStatusText(ActionStatus status)
{
    switch (status) {
    case ActionStatus::Idle:
        return QStringLiteral("待操作");
    case ActionStatus::Sending:
        return QStringLiteral("发送中");
    case ActionStatus::Completed:
        return QStringLiteral("完成");
    case ActionStatus::Rejected:
        return QStringLiteral("拒绝");
    case ActionStatus::Timeout:
        return QStringLiteral("超时");
    }
    return QStringLiteral("未知");
}

QString actionPriorityText(ActionPriority priority)
{
    switch (priority) {
    case ActionPriority::P0:
        return QStringLiteral("P0");
    case ActionPriority::P1:
        return QStringLiteral("P1");
    case ActionPriority::P2:
        return QStringLiteral("P2");
    case ActionPriority::P3:
        return QStringLiteral("P3");
    case ActionPriority::P4:
        return QStringLiteral("P4");
    case ActionPriority::P5:
        return QStringLiteral("P5");
    }
    return QStringLiteral("PX");
}

bool appRoleLoginRequired()
{
    const QByteArray explicitSetting = qgetenv("GINGER_REQUIRE_LOGIN").trimmed();
    if (!explicitSetting.isEmpty()) {
        return explicitSetting != QByteArrayLiteral("0");
    }
    return qEnvironmentVariableIntValue("GINGER_OPEN_LAB") != 1;
}

ActionClient::ActionClient(WorkerPool *workerPool, QObject *parent)
    : QObject(parent)
    , m_workerPool(workerPool)
{
    qRegisterMetaType<ActionFeedback>("ActionFeedback");
    qRegisterMetaType<PlatformActionRequest>("PlatformActionRequest");

    connect(m_workerPool, &WorkerPool::taskFinished, this, &ActionClient::handleTaskFinished);
    connect(m_workerPool, &WorkerPool::taskFailed, this, &ActionClient::handleTaskFailed);
}

void ActionClient::setPlatformEndpoint(const QString &endpoint)
{
    m_platformEndpoint = endpoint;
    while (m_platformEndpoint.endsWith(QLatin1Char('/'))) {
        m_platformEndpoint.chop(1);
    }
}

void ActionClient::setDeviceEndpoints(const QVector<DeviceEndpoint> &endpoints)
{
    m_deviceEndpoints.clear();
    for (const auto &entry : endpoints) {
        if (!entry.enabled || entry.baseUrl.isEmpty()) {
            continue;
        }
        QString base = entry.baseUrl;
        while (base.endsWith(QLatin1Char('/'))) {
            base.chop(1);
        }
        m_deviceEndpoints.insert(entry.deviceId, base);
    }
}

void ActionClient::setNetworkExecutionEnabled(bool enabled)
{
    m_networkExecutionEnabled = enabled;
}

void ActionClient::setControlAuthorized(bool authorized)
{
    m_controlAuthorized = authorized;
}

QString ActionClient::submitAction(const QString &label, const QString &functionName, ActionPriority priority)
{
    return submitRequest(normalizeLegacyAction(makeRequest(label,
                                                           functionName,
                                                           {},
                                                           priority,
                                                           QStringLiteral("ginger_01"),
                                                           {},
                                                           {})));
}

QString ActionClient::submitPlatformAction(const QString &label,
                                           const QString &functionName,
                                           const QVariantMap &params,
                                           ActionPriority priority,
                                           const QString &deviceId,
                                           const QString &taskId,
                                           const QString &controlSessionId)
{
    return submitRequest(normalizeLegacyAction(makeRequest(label, functionName, params, priority, deviceId, taskId, controlSessionId)));
}

QString ActionClient::manualPulse(const QString &direction,
                                  ActionPriority priority,
                                  const QString &deviceId,
                                  const QString &taskId,
                                  const QString &controlSessionId)
{
    QVariantMap params;
    params.insert(QStringLiteral("direction"), direction);
    return submitPlatformAction(QStringLiteral("底盘 %1").arg(direction),
                                QStringLiteral("manual_pulse"),
                                params,
                                priority,
                                deviceId,
                                taskId,
                                controlSessionId);
}

QString ActionClient::emergencyStop(const QString &deviceId, const QString &taskId, const QString &controlSessionId)
{
    QVariantMap params;
    params.insert(QStringLiteral("reason"), QStringLiteral("desktop_estop"));
    return submitPlatformAction(QStringLiteral("全局急停"),
                                QStringLiteral("emergency_stop"),
                                params,
                                ActionPriority::P0,
                                deviceId,
                                taskId,
                                controlSessionId);
}

QString ActionClient::bendFinger(const QString &side,
                                 const QString &finger,
                                 int degrees,
                                 const QString &deviceId,
                                 const QString &taskId,
                                 const QString &controlSessionId)
{
    QVariantMap params;
    params.insert(QStringLiteral("side"), side);
    params.insert(QStringLiteral("finger"), finger);
    params.insert(QStringLiteral("degrees"), degrees);
    return submitPlatformAction(QStringLiteral("%1 %2 弯曲 %3 deg").arg(side, finger, QString::number(degrees)),
                                QStringLiteral("bend_finger"),
                                params,
                                ActionPriority::P1,
                                deviceId,
                                taskId,
                                controlSessionId);
}

QString ActionClient::submitRequest(const PlatformActionRequest &request)
{
    const QString rejectionReason = validateLocalIntent(request);
    PendingAction pending;
    pending.request = request;
    pending.startedMs = QDateTime::currentMSecsSinceEpoch();

    if (!rejectionReason.isEmpty()) {
        auto rejected = makeFeedback(request.requestId, pending, ActionStatus::Rejected);
        rejected.message = QStringLiteral("动作被本地 Action Layer 拒绝，未进入平台队列");
        rejected.rejectReason = rejectionReason;
        emit feedbackAdded(rejected);
        return request.requestId;
    }

    if (endpointForRequest(request).first.isEmpty()) {
        auto rejected = makeFeedback(request.requestId, pending, ActionStatus::Rejected);
        rejected.message = QStringLiteral("动作没有经过验证的 DGX 映射，未发送到机器人");
        rejected.rejectReason = QStringLiteral("unsupported_action_mapping");
        emit feedbackAdded(rejected);
        return request.requestId;
    }

    m_pending.insert(request.requestId, pending);
    m_lastSubmittedRequest = request;
    m_lastSubmittedPayload = payloadForRequest(request);

    auto sending = makeFeedback(request.requestId, pending, ActionStatus::Sending);
    sending.message = QStringLiteral("动作已进入平台队列");
    emit feedbackAdded(sending);
    emit platformActionQueued(request);
    setBusy(true);

    if (m_networkExecutionEnabled) {
        submitNetworkRequest(pending);
        return request.requestId;
    }

    m_workerPool->run(QStringLiteral("action:%1").arg(request.requestId), [request]() {
        const int delayMs = request.priority == ActionPriority::P0 ? 60 : 180;
        QThread::msleep(delayMs);

        QVariantMap result;
        result.insert(QStringLiteral("requestId"), request.requestId);
        result.insert(QStringLiteral("status"), QStringLiteral("completed"));
        result.insert(QStringLiteral("message"), QStringLiteral("平台动作模拟完成"));

        if (request.functionName == QStringLiteral("manual_pulse")
                   && request.params.value(QStringLiteral("direction")).toString() == QStringLiteral("forward")) {
            result.insert(QStringLiteral("status"), QStringLiteral("rejected"));
            result.insert(QStringLiteral("reason"), QStringLiteral("near_obstacle"));
            result.insert(QStringLiteral("message"), QStringLiteral("前向近障阻断，动作未执行"));
        }

        return result;
    });

    return request.requestId;
}

bool ActionClient::isBusy() const
{
    return m_busy;
}

PlatformActionRequest ActionClient::lastSubmittedRequest() const
{
    return m_lastSubmittedRequest;
}

QJsonObject ActionClient::lastSubmittedPayload() const
{
    return m_lastSubmittedPayload;
}

void ActionClient::handleTaskFinished(const QString &taskId, const QVariant &result)
{
    if (!taskId.startsWith(QStringLiteral("action:"))) {
        return;
    }

    const QVariantMap map = result.toMap();
    const QString requestId = map.value(QStringLiteral("requestId")).toString();
    if (!m_pending.contains(requestId)) {
        return;
    }

    const PendingAction pending = m_pending.take(requestId);
    const QString status = map.value(QStringLiteral("status")).toString();
    auto feedback = makeFeedback(requestId, pending, status == QStringLiteral("rejected") ? ActionStatus::Rejected : ActionStatus::Completed);
    feedback.message = map.value(QStringLiteral("message")).toString();
    feedback.rejectReason = map.value(QStringLiteral("reason")).toString();
    feedback.elapsedMs = static_cast<int>(QDateTime::currentMSecsSinceEpoch() - pending.startedMs);
    emit feedbackAdded(feedback);
    setBusy(!m_pending.isEmpty());
}

void ActionClient::handleTaskFailed(const QString &taskId, const QString &message)
{
    if (!taskId.startsWith(QStringLiteral("action:"))) {
        return;
    }

    const QString requestId = taskId.mid(QStringLiteral("action:").size());
    if (!m_pending.contains(requestId)) {
        return;
    }

    const PendingAction pending = m_pending.take(requestId);
    auto feedback = makeFeedback(requestId, pending, ActionStatus::Timeout);
    feedback.message = message;
    feedback.rejectReason = QStringLiteral("worker_error");
    feedback.elapsedMs = static_cast<int>(QDateTime::currentMSecsSinceEpoch() - pending.startedMs);
    emit feedbackAdded(feedback);
    setBusy(!m_pending.isEmpty());
}

ActionFeedback ActionClient::makeFeedback(const QString &requestId, const PendingAction &pending, ActionStatus status) const
{
    ActionFeedback feedback;
    feedback.requestId = requestId;
    feedback.label = pending.request.label;
    feedback.functionName = pending.request.functionName;
    feedback.priority = pending.request.priority;
    feedback.status = status;
    feedback.timestamp = QDateTime::currentDateTime();
    return feedback;
}

PlatformActionRequest ActionClient::makeRequest(const QString &label,
                                                const QString &functionName,
                                                const QVariantMap &params,
                                                ActionPriority priority,
                                                const QString &deviceId,
                                                const QString &taskId,
                                                const QString &controlSessionId) const
{
    PlatformActionRequest request;
    request.requestId = QUuid::createUuid().toString(QUuid::WithoutBraces);
    request.label = label;
    request.deviceId = deviceId.isEmpty() ? QStringLiteral("ginger_01") : deviceId;
    request.functionName = functionName.trimmed();
    request.params = params;
    request.taskId = taskId;
    request.controlSessionId = controlSessionId;
    request.priority = (request.functionName == QStringLiteral("stop") || request.functionName == QStringLiteral("emergency_stop"))
                           ? ActionPriority::P0
                           : priority;
    request.source = QStringLiteral("desktop-app");
    return request;
}

PlatformActionRequest ActionClient::normalizeLegacyAction(const PlatformActionRequest &request) const
{
    static const QSet<QString> platformFunctions = {
        QStringLiteral("bend_finger"),
        QStringLiteral("restore_finger"),
        QStringLiteral("close_hand"),
        QStringLiteral("open_hand"),
        QStringLiteral("precision_hand_open"),
        QStringLiteral("precision_hand_close"),
        QStringLiteral("move_head_yaw"),
        QStringLiteral("move_head_joint"),
        QStringLiteral("move_hand_finger"),
        QStringLiteral("move_arm"),
        QStringLiteral("move_arm_joint"),
        QStringLiteral("restore_home"),
        QStringLiteral("minimal_motion"),
        QStringLiteral("capture_upper_body_home"),
        QStringLiteral("manual_pulse"),
        QStringLiteral("enable_local_teleop"),
        QStringLiteral("teaching_prepare"),
        QStringLiteral("emergency_stop"),
        QStringLiteral("vision_yolo_smoke"),
        QStringLiteral("snapshot"),
        QStringLiteral("record_start"),
        QStringLiteral("record_stop"),
        QStringLiteral("dataset_capture_sync"),
        QStringLiteral("command_parse_dry_run"),
        QStringLiteral("stop"),
        QStringLiteral("command")
    };

    PlatformActionRequest normalized = request;
    const QString originalFunction = request.functionName;
    if (platformFunctions.contains(originalFunction) || originalFunction.startsWith(QLatin1Char('/'))) {
        return normalized;
    }

    if (originalFunction.startsWith(QStringLiteral("manual_pulse_"))) {
        normalized.functionName = QStringLiteral("manual_pulse");
        normalized.params.insert(QStringLiteral("direction"), originalFunction.mid(QStringLiteral("manual_pulse_").size()));
        return normalized;
    }

    if (originalFunction.startsWith(QStringLiteral("manual_rotate_"))) {
        normalized.functionName = QStringLiteral("manual_pulse");
        normalized.params.insert(QStringLiteral("direction"),
                                 QStringLiteral("rotate_%1").arg(originalFunction.mid(QStringLiteral("manual_rotate_").size())));
        return normalized;
    }

    // Unknown action names must not become natural-language commands. That
    // path can return a successful parse without forwarding robot motion.
    return normalized;
}

QString ActionClient::validateLocalIntent(const PlatformActionRequest &request) const
{
    if (request.functionName.isEmpty()) {
        return QStringLiteral("empty_function");
    }

    const QString lowerFunction = request.functionName.toLower();
    if (request.functionName.startsWith(QLatin1Char('/'))
        || lowerFunction.startsWith(QStringLiteral("http://"))
        || lowerFunction.startsWith(QStringLiteral("https://"))
        || lowerFunction.contains(QStringLiteral("/api/"))) {
        return QStringLiteral("raw_robot_api_forbidden");
    }

    if (request.params.contains(QStringLiteral("path")) || request.params.contains(QStringLiteral("body"))) {
        return QStringLiteral("raw_robot_api_forbidden");
    }

    if (appRoleLoginRequired()
        && m_networkExecutionEnabled && isMotionAction(request) && !m_controlAuthorized
        && request.functionName != QStringLiteral("stop")
        && request.functionName != QStringLiteral("emergency_stop")) {
        return QStringLiteral("app_control_session_required");
    }

    return {};
}

QJsonObject ActionClient::payloadForRequest(const PlatformActionRequest &request) const
{
    QJsonObject payload;
    payload.insert(QStringLiteral("request_id"), request.requestId);
    payload.insert(QStringLiteral("device_id"), request.deviceId);
    payload.insert(QStringLiteral("function"), request.functionName);
    payload.insert(QStringLiteral("params"), QJsonObject::fromVariantMap(request.params));
    payload.insert(QStringLiteral("task_id"), request.taskId);
    payload.insert(QStringLiteral("control_session_id"), request.controlSessionId);
    payload.insert(QStringLiteral("priority"), actionPriorityText(request.priority));
    payload.insert(QStringLiteral("source"), request.source);
    return payload;
}

bool ActionClient::isMotionAction(const PlatformActionRequest &request) const
{
    const QString function = request.functionName;
    return function == QStringLiteral("manual_pulse")
           || function.contains(QStringLiteral("hand"))
           || function.contains(QStringLiteral("finger"))
           || function.contains(QStringLiteral("arm"))
           || function.contains(QStringLiteral("head"))
           || function.contains(QStringLiteral("cartesian"))
           || function == QStringLiteral("restore_home")
           || function == QStringLiteral("command");
}

QString ActionClient::platformEndpointForDevice(const QString &deviceId) const
{
    const QString normalizedId = deviceId == QStringLiteral("ginger_01")
                                     ? QStringLiteral("robot_01")
                                     : deviceId;
    return m_deviceEndpoints.value(normalizedId, m_platformEndpoint);
}

QPair<QString, QJsonObject> ActionClient::endpointForRequest(const PlatformActionRequest &request) const
{
    const QString function = request.functionName;
    QJsonObject body = QJsonObject::fromVariantMap(request.params);
    if (function == QStringLiteral("emergency_stop") || function == QStringLiteral("stop")) {
        return {QStringLiteral("/robot-api/safety/estop"), {}};
    }
    if (function == QStringLiteral("manual_pulse")) {
        const QString direction = request.params.value(QStringLiteral("direction")).toString();
        const double speed = qBound(0.01, request.params.value(QStringLiteral("speed"), 0.05).toDouble(), 0.20);
        const double angularSpeed = qBound(0.05, request.params.value(QStringLiteral("angular_speed"), 0.15).toDouble(), 0.50);
        const double duration = qBound(0.05, request.params.value(QStringLiteral("duration_sec"), 0.20).toDouble(), 1.0);
        body = {{QStringLiteral("linear_x"), 0.0}, {QStringLiteral("linear_y"), 0.0},
                {QStringLiteral("angular_z"), 0.0}, {QStringLiteral("duration_sec"), duration},
                {QStringLiteral("auto_enable"), true}};
        if (direction == QStringLiteral("forward")) body.insert(QStringLiteral("linear_x"), speed);
        else if (direction == QStringLiteral("backward")) body.insert(QStringLiteral("linear_x"), -speed);
        else if (direction == QStringLiteral("left")) body.insert(QStringLiteral("linear_y"), speed);
        else if (direction == QStringLiteral("right")) body.insert(QStringLiteral("linear_y"), -speed);
        else if (direction == QStringLiteral("rotate_left")) body.insert(QStringLiteral("angular_z"), angularSpeed);
        else if (direction == QStringLiteral("rotate_right")) body.insert(QStringLiteral("angular_z"), -angularSpeed);
        return {QStringLiteral("/robot-api/manual/pulse"), body};
    }
    if (function == QStringLiteral("snapshot")) return {QStringLiteral("/api/media/photo"), {{QStringLiteral("camera_id"), request.params.value(QStringLiteral("camera_id"), QStringLiteral("front")).toString()}}};
    if (function == QStringLiteral("record_start")) return {QStringLiteral("/api/media/record/start"), {{QStringLiteral("camera_id"), request.params.value(QStringLiteral("camera_id"), QStringLiteral("front")).toString()}}};
    if (function == QStringLiteral("record_stop")) return {QStringLiteral("/api/media/record/stop"), {}};
    if (function == QStringLiteral("dataset_capture_sync")) {
        return {QStringLiteral("/api/media/dataset/capture"),
                {{QStringLiteral("session_id"), QStringLiteral("qt_%1").arg(QDateTime::currentDateTime().toString(QStringLiteral("yyyyMMddHHmmss")))},
                 {QStringLiteral("camera_ids"), QJsonArray{QStringLiteral("front"), QStringLiteral("sence"), QStringLiteral("back"), QStringLiteral("rgb")}}}};
    }
    if (function == QStringLiteral("command_parse_dry_run") || function == QStringLiteral("command")) {
        QJsonObject commandBody{{QStringLiteral("text"), request.params.value(QStringLiteral("text"), request.label).toString()},
                                {QStringLiteral("execute"), function == QStringLiteral("command")},
                                {QStringLiteral("source"), QStringLiteral("desktop-app")}};
        if (request.params.value(QStringLiteral("confirmed"), false).toBool()) {
            commandBody.insert(QStringLiteral("confirmation"), QStringLiteral("确认执行任务"));
        }
        return {QStringLiteral("/api/ai/text"), commandBody};
    }
    if (function == QStringLiteral("vision_yolo_smoke")) return {QStringLiteral("/api/vision/config"), {{QStringLiteral("confidence"), 0.45}, {QStringLiteral("low_light"), QStringLiteral("off")}}};
    if (function == QStringLiteral("restore_home")) return {QStringLiteral("/robot-api/upper_body/reset_home"), {{QStringLiteral("confirm"), QStringLiteral("RESET_HOME_OK")}, {QStringLiteral("duration_sec"), 3.0}, {QStringLiteral("dry_run"), false}}};
    if (function == QStringLiteral("move_head_yaw")) {
        return {QStringLiteral("/robot-api/upper_body/head_yaw"), {{QStringLiteral("target_rad"), request.params.value(QStringLiteral("target_rad")).toDouble()},
                                                                      {QStringLiteral("duration_sec"), 3.0},
                                                                      {QStringLiteral("confirm"), QStringLiteral("HEAD_ABS_OK")}}};
    }
    if (function == QStringLiteral("move_head_joint")) {
        const QString jointKey = request.params.value(QStringLiteral("joint_key")).toString();
        if (jointKey != QStringLiteral("neck_pitch") && jointKey != QStringLiteral("neck_roll")) return {QString(), {}};
        const double limit = jointKey == QStringLiteral("neck_pitch") ? 0.35 : 0.25;
        return {QStringLiteral("/robot-api/upper_body/head_joint"),
                {{QStringLiteral("joint_key"), jointKey},
                 {QStringLiteral("target_rad"), qBound(-limit, request.params.value(QStringLiteral("target_rad")).toDouble(), limit)},
                 {QStringLiteral("duration_sec"), 4.0}, {QStringLiteral("confirm"), QStringLiteral("HEAD_JOINT_OK")}}};
    }
    if (function == QStringLiteral("move_arm_joint")) {
        const QString side = request.params.value(QStringLiteral("side")).toString();
        const QString jointKey = request.params.value(QStringLiteral("joint_key")).toString();
        const QSet<QString> allowedJoints = {QStringLiteral("elbow_pitch"), QStringLiteral("elbow_yaw"),
                                             QStringLiteral("wrist_pitch"), QStringLiteral("wrist_roll"), QStringLiteral("wrist_yaw")};
        if ((side != QStringLiteral("left") && side != QStringLiteral("right"))
            || !allowedJoints.contains(jointKey)) {
            return {QString(), {}};
        }
        const double maxDelta = jointKey.startsWith(QStringLiteral("wrist_")) ? 0.20 : 0.35;
        const double deltaRad = qBound(-maxDelta, request.params.value(QStringLiteral("delta_rad")).toDouble(), maxDelta);
        return {QStringLiteral("/robot-api/upper_body/arm_joint"),
                {{QStringLiteral("side"), side}, {QStringLiteral("joint_key"), jointKey},
                 {QStringLiteral("pose"), QStringLiteral("bend")}, {QStringLiteral("delta_rad"), deltaRad},
                 {QStringLiteral("duration_sec"), 3.0},
                 {QStringLiteral("confirm"), jointKey == QStringLiteral("elbow_pitch") ? QStringLiteral("ARM_ELBOW_OK") : QStringLiteral("ARM_JOINT_OK")}}};
    }
    if (function == QStringLiteral("move_hand_finger")) {
        const QString side = request.params.value(QStringLiteral("side")).toString();
        const QString finger = request.params.value(QStringLiteral("finger")).toString();
        const QSet<QString> allowedFingers = {QStringLiteral("thumb"), QStringLiteral("index"), QStringLiteral("middle"),
                                              QStringLiteral("ring"), QStringLiteral("pinky")};
        if ((side != QStringLiteral("left") && side != QStringLiteral("right")) || !allowedFingers.contains(finger)) {
            return {QString(), {}};
        }
        return {QStringLiteral("/robot-api/upper_body/hand_finger"),
                {{QStringLiteral("side"), side}, {QStringLiteral("finger"), finger},
                 {QStringLiteral("pose"), request.params.value(QStringLiteral("pose")).toString()},
                 {QStringLiteral("target_value"), qBound(0.0, request.params.value(QStringLiteral("target_value")).toDouble(), 0.85)},
                 {QStringLiteral("duration_sec"), 2.0}, {QStringLiteral("confirm"), QStringLiteral("HAND_FINGER_OK")}}};
    }
    if (function == QStringLiteral("precision_hand_open") || function == QStringLiteral("open_hand")) {
        const QString side = request.label.contains(QStringLiteral("右")) ? QStringLiteral("right") : QStringLiteral("left");
        return {QStringLiteral("/robot-api/upper_body/%1_hand").arg(side), {{QStringLiteral("pose"), QStringLiteral("restore")}, {QStringLiteral("duration_sec"), 2.0},
                                                                         {QStringLiteral("confirm"), side == QStringLiteral("left") ? QStringLiteral("LEFT_HAND_OK") : QStringLiteral("RIGHT_HAND_OK")}}};
    }
    if (function == QStringLiteral("precision_hand_close") || function == QStringLiteral("close_hand")) {
        const QString side = request.label.contains(QStringLiteral("右")) ? QStringLiteral("right") : QStringLiteral("left");
        return {QStringLiteral("/robot-api/upper_body/%1_hand").arg(side), {{QStringLiteral("pose"), QStringLiteral("close")}, {QStringLiteral("duration_sec"), 2.0},
                                                                         {QStringLiteral("confirm"), side == QStringLiteral("left") ? QStringLiteral("LEFT_HAND_OK") : QStringLiteral("RIGHT_HAND_OK")}}};
    }
    return {QString(), {}};
}

void ActionClient::submitNetworkRequest(const PendingAction &pending)
{
    const auto mapping = endpointForRequest(pending.request);
    const QString requestEndpoint = platformEndpointForDevice(pending.request.deviceId);
    if (mapping.first.isEmpty() || requestEndpoint.isEmpty()) {
        const PendingAction removed = m_pending.take(pending.request.requestId);
        auto feedback = makeFeedback(pending.request.requestId, removed, ActionStatus::Rejected);
        feedback.message = QStringLiteral("该动作尚未配置 DGX API 映射");
        feedback.rejectReason = QStringLiteral("unsupported_action_mapping");
        emit feedbackAdded(feedback);
        setBusy(!m_pending.isEmpty());
        return;
    }

    QNetworkRequest networkRequest(QUrl(requestEndpoint + mapping.first));
    networkRequest.setHeader(QNetworkRequest::ContentTypeHeader, QStringLiteral("application/json"));
    networkRequest.setRawHeader("X-Ginger-Robot-Id", pending.request.deviceId.toUtf8());
    networkRequest.setTransferTimeout(90000);
    auto *reply = m_network.post(networkRequest, QJsonDocument(mapping.second).toJson(QJsonDocument::Compact));
    const bool robotApiRequest = mapping.first.startsWith(QStringLiteral("/robot-api/"));
    connect(reply, &QNetworkReply::finished, this, [this, reply, requestId = pending.request.requestId, robotApiRequest]() {
        if (!m_pending.contains(requestId)) {
            reply->deleteLater();
            return;
        }
        const PendingAction pendingAction = m_pending.take(requestId);
        const auto document = QJsonDocument::fromJson(reply->readAll());
        const QJsonObject root = document.object();
        const bool serverOk = reply->error() == QNetworkReply::NoError && (!root.contains(QStringLiteral("ok")) || root.value(QStringLiteral("ok")).toBool());
        const bool executionRequired = robotApiRequest
                                       || (pendingAction.request.functionName == QStringLiteral("command")
                                           && pendingAction.request.params.value(QStringLiteral("confirmed"), false).toBool());
        QJsonObject execution = root.value(QStringLiteral("execution")).toObject();
        if (execution.isEmpty()) execution = root.value(QStringLiteral("task")).toObject().value(QStringLiteral("execution")).toObject();
        const bool executed = execution.value(QStringLiteral("executed")).toBool(false);
        // Direct robot routes always return a task state.  Treat a succeeded
        // task as the same execution confirmation as executed=true so an
        // older/proxied response that omits the nested object cannot turn a
        // completed robot action into a false rejection in the desktop UI.
        const bool taskSucceeded = root.value(QStringLiteral("task_state")).toString() == QStringLiteral("succeeded");
        const bool success = serverOk && (!executionRequired || executed || (robotApiRequest && taskSucceeded));
        auto feedback = makeFeedback(requestId, pendingAction, success ? ActionStatus::Completed : ActionStatus::Rejected);
        feedback.elapsedMs = static_cast<int>(QDateTime::currentMSecsSinceEpoch() - pendingAction.startedMs);
        const QString executionReason = execution.value(QStringLiteral("reason")).toString();
        feedback.message = success ? QStringLiteral("DGX 已转发至机器人并通过安全仲裁")
                                   : root.value(QStringLiteral("error")).toString(
                                         root.value(QStringLiteral("message")).toString(
                                             executionReason.isEmpty() ? reply->errorString() : executionReason));
        feedback.rejectReason = success ? QString() : QStringLiteral("dgx_safety_or_api_rejected");
        reply->deleteLater();
        emit feedbackAdded(feedback);
        setBusy(!m_pending.isEmpty());
    });
}

void ActionClient::setBusy(bool busy)
{
    if (m_busy == busy) {
        return;
    }

    m_busy = busy;
    emit busyChanged(m_busy);
}
