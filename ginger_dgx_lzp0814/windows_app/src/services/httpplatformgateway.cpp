#include "httpplatformgateway.h"

#include <algorithm>

#include <QDateTime>
#include <QJsonArray>
#include <QJsonDocument>
#include <QJsonValue>
#include <QNetworkReply>
#include <QNetworkRequest>
#include <QSettings>
#include <QUrl>

namespace {

QSettings appSettings()
{
    return QSettings(QStringLiteral("GingerDGX"), QStringLiteral("Ginger DGX Teaching Console"));
}

QString normalizedEndpoint(QString endpoint)
{
    while (endpoint.endsWith(QLatin1Char('/'))) {
        endpoint.chop(1);
    }
    return endpoint;
}

QJsonObject objectAt(const QJsonObject &object, const QString &key)
{
    return object.value(key).toObject();
}

QString isoTime(const QString &value)
{
    const QDateTime date = QDateTime::fromString(value, Qt::ISODate);
    return date.isValid() ? date.toLocalTime().toString(QStringLiteral("MM-dd HH:mm:ss")) : value;
}

QString compactJson(const QJsonObject &object, int maximum = 220)
{
    QString text = QString::fromUtf8(QJsonDocument(object).toJson(QJsonDocument::Compact));
    if (text.size() > maximum) {
        text = text.left(maximum) + QStringLiteral("...");
    }
    return text;
}

QString firstExample(const QJsonObject &command)
{
    for (const QString &key : {QStringLiteral("zh_examples"), QStringLiteral("yue_examples"), QStringLiteral("en_examples")}) {
        const auto examples = command.value(key).toArray();
        if (!examples.isEmpty()) {
            return examples.first().toString();
        }
    }
    return command.value(QStringLiteral("command_id")).toString();
}

} // namespace

HttpPlatformGateway::HttpPlatformGateway(const QString &endpoint, QObject *parent)
    : PlatformGateway(parent)
    , m_endpoint(normalizedEndpoint(endpoint))
{
    QSettings settings = appSettings();
    const QString savedRobot = settings.value(QStringLiteral("platform/activeRobot"),
                                               QStringLiteral("robot_01")).toString();
    m_activeDeviceId = qEnvironmentVariable("GINGER_ACTIVE_ROBOT", savedRobot).trimmed();
    if (m_activeDeviceId.isEmpty()) {
        m_activeDeviceId = QStringLiteral("robot_01");
    }
    m_endpoints.push_back({QStringLiteral("robot_01"), QStringLiteral("ginger-01"), m_endpoint, true});
    qRegisterMetaType<QVector<DeviceInfo>>("QVector<DeviceInfo>");
    qRegisterMetaType<QVector<CameraInfo>>("QVector<CameraInfo>");
    qRegisterMetaType<AuditEntry>("AuditEntry");

    m_pollTimer.setInterval(1000);
    connect(&m_pollTimer, &QTimer::timeout, this, &HttpPlatformGateway::pollSnapshot);

    m_courses = {
        {QStringLiteral("Ginger + DGX 18 周机器人多模态实训"), QStringLiteral("本科实训"), QStringLiteral("DGX-A1"), QStringLiteral("W1-W18"), QStringLiteral("逐周解锁"), QStringLiteral("课程组")},
        {QStringLiteral("课堂互动与工程实践"), QStringLiteral("混合教学"), QStringLiteral("DGX-A1"), QStringLiteral("每周 2 节"), QStringLiteral("签到/测验/实操"), QStringLiteral("教师")},
        {QStringLiteral("52 周强化学习与视觉模型科研进阶"), QStringLiteral("科研拓展"), QStringLiteral("DGX-R2"), QStringLiteral("选修"), QStringLiteral("场景理解"), QStringLiteral("科研导师")}
    };
    m_users = {
        {QStringLiteral("teacher"), QStringLiteral("teacher"), QStringLiteral("DGX-A1"), QStringLiteral("可登录"), QStringLiteral("本机")},
        {QStringLiteral("student"), QStringLiteral("student"), QStringLiteral("DGX-A1"), QStringLiteral("任务授权"), QStringLiteral("按课程")}
    };
}

void HttpPlatformGateway::start()
{
    pollSnapshot();
    scheduleCollections();
    m_pollTimer.start();
}

int HttpPlatformGateway::uptimeSeconds() const { return m_uptimeSeconds; }
QString HttpPlatformGateway::currentUserName() const { return m_currentUserName; }
QString HttpPlatformGateway::currentRole() const { return m_currentRole; }
QString HttpPlatformGateway::activeDeviceId() const { return m_activeDeviceId; }
void HttpPlatformGateway::setActiveDeviceId(const QString &deviceId)
{
    if (deviceId.isEmpty() || deviceId == m_activeDeviceId) return;
    ++m_snapshotGeneration;
    if (m_snapshotReply) {
        m_snapshotReply->abort();
        m_snapshotReply.clear();
    }
    if (!m_leaseDeviceId.isEmpty() && m_leaseDeviceId != deviceId) {
        releaseDeviceLease(m_leaseDeviceId, "device switch released lease");
    }
    m_keepRuntimeArmed = false;
    m_runtimeArmRequest = QJsonObject();
    m_activeDeviceId = deviceId;
    QSettings settings = appSettings();
    settings.setValue(QStringLiteral("platform/activeRobot"), m_activeDeviceId);
    settings.sync();
    m_bridgeOnline = false;
    m_runtimeArmed = false;
    m_runtimeRemainingSeconds = 0;
    m_cameras.clear();
    m_detections.clear();
    m_scanPoints.clear();
    m_jointRows.clear();
    m_lidarSourceKind = QStringLiteral("unknown");
    m_lidarStatusReason = QStringLiteral("等待所选设备状态桥");
    m_lidarSourceTopic.clear();
    m_lidarPointCount = 0;
    m_lidarNavigationAllowed = false;
    emit activeDeviceChanged(m_activeDeviceId);
    emit camerasUpdated(m_cameras);
    emit connectionStateChanged(m_platformOnline, false, false);
    pollSnapshot();
}
QString HttpPlatformGateway::platformEndpoint() const { return m_endpoint; }
bool HttpPlatformGateway::platformOnline() const { return m_platformOnline; }
bool HttpPlatformGateway::bridgeOnline() const { return m_bridgeOnline; }
bool HttpPlatformGateway::runtimeArmed() const { return m_runtimeArmed; }
int HttpPlatformGateway::runtimeRemainingSeconds() const { return m_runtimeRemainingSeconds; }
QString HttpPlatformGateway::gatewayMode() const { return QStringLiteral("DGX 实时"); }

void HttpPlatformGateway::setPlatformEndpoint(const QString &endpoint)
{
    m_endpoint = normalizedEndpoint(endpoint);
    if (m_endpoints.isEmpty()) {
        m_endpoints.push_back({QStringLiteral("robot_01"), QStringLiteral("ginger-01"), m_endpoint, true});
    } else {
        m_endpoints.first().baseUrl = m_endpoint;
    }
    pollSnapshot();
}

QVector<DeviceEndpoint> HttpPlatformGateway::deviceEndpoints() const { return m_endpoints; }

void HttpPlatformGateway::setDeviceEndpoints(const QVector<DeviceEndpoint> &endpoints)
{
    m_endpoints = endpoints;
    if (m_endpoints.isEmpty()) {
        m_endpoints.push_back({QStringLiteral("robot_01"), QStringLiteral("ginger-01"), m_endpoint, true});
    }
    m_endpoint = normalizedEndpoint(m_endpoints.first().baseUrl);
    ++m_snapshotGeneration;
    if (m_snapshotReply) {
        m_snapshotReply->abort();
        m_snapshotReply.clear();
    }
    m_devices.clear();
    for (const auto &entry : m_endpoints) {
        if (!entry.enabled) {
            continue;
        }
        m_devices.push_back({entry.deviceId, entry.name, QStringLiteral("ginger"), false, QString(),
                             QStringLiteral("未连接"), QStringLiteral("-"), QStringLiteral("-"), 0.0, 0,
                             normalizedEndpoint(entry.baseUrl)});
    }
    emit devicesUpdated(m_devices);
    bool activeKnown = false;
    for (const auto &entry : m_endpoints) {
        if (entry.deviceId == m_activeDeviceId) {
            activeKnown = true;
            break;
        }
    }
    if (!activeKnown && !m_endpoints.isEmpty()) {
        setActiveDeviceId(m_endpoints.first().deviceId);
    }
    pollSnapshot();
    pollFleetEndpoints();
}

void HttpPlatformGateway::requestGlobalEstop()
{
    const QString now = QDateTime::currentDateTime().toString(QStringLiteral("MM-dd HH:mm:ss"));
    for (const auto &entry : m_endpoints) {
        if (!entry.enabled) {
            continue;
        }
        QNetworkRequest request(QUrl(normalizedEndpoint(entry.baseUrl) + QStringLiteral("/api/safety/estop")));
        request.setHeader(QNetworkRequest::ContentTypeHeader, QStringLiteral("application/json"));
        request.setRawHeader("X-Ginger-Robot-Id", entry.deviceId.toUtf8());
        request.setTransferTimeout(5000);
        auto *reply = m_network.post(request, QByteArrayLiteral("{}"));
        connect(reply, &QNetworkReply::finished, this, [this, reply, entry, now]() {
            reply->deleteLater();
            emit auditGenerated({now, QStringLiteral("teacher"), QStringLiteral("急停"),
                                 QStringLiteral("已向 %1 (%2) 广播全局急停").arg(entry.name, entry.baseUrl),
                                 Severity::Danger});
        });
    }
    if (!m_leaseDeviceId.isEmpty()) {
        m_leaseDeviceId.clear();
        emit motionLeaseChanged(QString());
    }
}

QString HttpPlatformGateway::endpointForDevice(const QString &deviceId) const
{
    for (const auto &entry : m_endpoints) {
        if (entry.deviceId == deviceId && entry.enabled) {
            return normalizedEndpoint(entry.baseUrl);
        }
    }
    return m_endpoint;
}

QString HttpPlatformGateway::motionLeaseDeviceId() const { return m_leaseDeviceId; }

void HttpPlatformGateway::releaseDeviceLease(const QString &deviceId, const QString &reason)
{
    if (deviceId.isEmpty()) {
        return;
    }
    m_keepRuntimeArmed = false;
    m_runtimeArmRequest = QJsonObject();
    QNetworkRequest request(QUrl(endpointForDevice(deviceId) + QStringLiteral("/api/runtime/disarm")));
    request.setHeader(QNetworkRequest::ContentTypeHeader, QStringLiteral("application/json"));
    request.setRawHeader("X-Ginger-Robot-Id", deviceId.toUtf8());
    request.setTransferTimeout(8000);
    auto *reply = m_network.post(request,
                                 QJsonDocument(QJsonObject{{QStringLiteral("reason"), reason}}).toJson(QJsonDocument::Compact));
    connect(reply, &QNetworkReply::finished, this, [this, reply, deviceId]() {
        reply->deleteLater();
        if (m_leaseDeviceId == deviceId) {
            m_leaseDeviceId.clear();
            emit motionLeaseChanged(QString());
        }
        pollSnapshot();
    });
}

void HttpPlatformGateway::setSessionPreview(const QString &userName, const QString &role, const QString &deviceId)
{
    m_currentUserName = userName;
    m_currentRole = role;
    if (!deviceId.isEmpty()) setActiveDeviceId(deviceId);
}

QVector<DeviceInfo> HttpPlatformGateway::devices() const { return m_devices; }
QVector<CameraInfo> HttpPlatformGateway::cameras() const { return m_cameras; }
QVector<CourseInfo> HttpPlatformGateway::courses() const { return m_courses; }
QVector<TaskInfo> HttpPlatformGateway::tasks() const { return m_tasks; }
QVector<AuditEntry> HttpPlatformGateway::audits() const { return m_audits; }
QVector<UserInfo> HttpPlatformGateway::users() const { return m_users; }
QVector<MetricItem> HttpPlatformGateway::developerMetrics() const { return m_metrics; }
QVector<ServiceStatus> HttpPlatformGateway::services() const { return m_services; }
QVector<CommandInfo> HttpPlatformGateway::commandLibrary() const { return m_commands; }
QVector<DetectionInfo> HttpPlatformGateway::detections(const QString &cameraId) const { return m_detections.value(cameraId); }
QVector<SettingItem> HttpPlatformGateway::settings() const { return m_settings; }
QVector<QPointF> HttpPlatformGateway::scanPoints() const { return m_scanPoints; }
QVector<QStringList> HttpPlatformGateway::jointRows() const { return m_jointRows; }
QString HttpPlatformGateway::lidarSourceKind() const { return m_lidarSourceKind; }
QString HttpPlatformGateway::lidarStatusReason() const { return m_lidarStatusReason; }
QString HttpPlatformGateway::lidarSourceTopic() const { return m_lidarSourceTopic; }
int HttpPlatformGateway::lidarPointCount() const { return m_lidarPointCount; }
bool HttpPlatformGateway::lidarNavigationAllowed() const { return m_lidarNavigationAllowed; }

void HttpPlatformGateway::requestRuntimeArm(int ttlSeconds,
                                            bool physicalEstopReady,
                                            bool areaClear,
                                            bool operatorPresent,
                                            const QString &confirmation)
{
    if (!m_leaseDeviceId.isEmpty() && m_leaseDeviceId != m_activeDeviceId) {
        emit runtimeAuthorizationFinished(false,
                                          QStringLiteral("另一台设备 %1 已持有运动租约，请先停用该设备再解锁")
                                              .arg(m_leaseDeviceId));
        return;
    }
    m_runtimeArmRequest = {{QStringLiteral("ttl_s"), ttlSeconds},
                           {QStringLiteral("physical_estop_ready"), physicalEstopReady},
                           {QStringLiteral("area_clear"), areaClear},
                           {QStringLiteral("operator_present"), operatorPresent},
                           {QStringLiteral("confirmation"), confirmation}};
    postRuntimeAuthorization(QStringLiteral("/api/runtime/arm"), m_runtimeArmRequest);
}

void HttpPlatformGateway::requestRuntimeDisarm()
{
    m_keepRuntimeArmed = false;
    postRuntimeAuthorization(QStringLiteral("/api/runtime/disarm"),
                             {{QStringLiteral("reason"), QStringLiteral("desktop operator locked")}});
}

void HttpPlatformGateway::postRuntimeAuthorization(const QString &path, const QJsonObject &body, bool silent)
{
    if (m_runtimeAuthorizationInFlight) {
        return;
    }
    m_runtimeAuthorizationInFlight = true;
    QNetworkRequest request(QUrl(endpointForDevice(m_activeDeviceId) + path));
    request.setHeader(QNetworkRequest::ContentTypeHeader, QStringLiteral("application/json"));
    request.setRawHeader("X-Ginger-Robot-Id", m_activeDeviceId.toUtf8());
    request.setTransferTimeout(15000);
    auto *reply = m_network.post(request, QJsonDocument(body).toJson(QJsonDocument::Compact));
    connect(reply, &QNetworkReply::finished, this, [this, reply, path, silent]() {
        m_runtimeAuthorizationInFlight = false;
        const auto document = QJsonDocument::fromJson(reply->readAll());
        const auto root = document.object();
        const bool ok = reply->error() == QNetworkReply::NoError && root.value(QStringLiteral("ok")).toBool(false);
        if (path.endsWith(QStringLiteral("/arm"))) {
            m_keepRuntimeArmed = ok;
            if (ok) {
                m_leaseDeviceId = m_activeDeviceId;
                emit motionLeaseChanged(m_leaseDeviceId);
            }
        } else if (ok) {
            m_keepRuntimeArmed = false;
            if (m_leaseDeviceId == m_activeDeviceId) {
                m_leaseDeviceId.clear();
                emit motionLeaseChanged(QString());
            }
        }
        const QString message = ok ? QStringLiteral("DGX 控制状态已更新")
                                   : root.value(QStringLiteral("error")).toString(root.value(QStringLiteral("message")).toString(reply->errorString()));
        reply->deleteLater();
        if (!silent || !ok) {
            emit runtimeAuthorizationFinished(ok, message);
        }
        pollSnapshot();
    });
}

void HttpPlatformGateway::maybeRenewRuntimeLease()
{
    if (!m_keepRuntimeArmed || !m_runtimeArmed || m_runtimeRemainingSeconds > 60
        || m_runtimeAuthorizationInFlight || m_runtimeArmRequest.isEmpty()) {
        return;
    }
    postRuntimeAuthorization(QStringLiteral("/api/runtime/arm"), m_runtimeArmRequest, true);
}

void HttpPlatformGateway::pollSnapshot()
{
    ++m_uptimeSeconds;
    emit ticked(m_uptimeSeconds);
    const QString activeEndpoint = endpointForDevice(m_activeDeviceId);
    if (m_snapshotReply || activeEndpoint.isEmpty()) {
        return;
    }

    const quint64 generation = m_snapshotGeneration;
    const QString requestedDevice = m_activeDeviceId;
    const qint64 started = QDateTime::currentMSecsSinceEpoch();
    const QString snapshotPath = QStringLiteral("/api/fleet/%1/snapshot").arg(requestedDevice);
    QNetworkRequest request(QUrl(activeEndpoint + snapshotPath));
    request.setRawHeader("Cache-Control", "no-cache");
    auto *reply = m_network.get(request);
    m_snapshotReply = reply;
    connect(reply, &QNetworkReply::finished, this, [this, reply, started, generation, requestedDevice, snapshotPath, activeEndpoint]() {
        if (m_snapshotReply == reply) m_snapshotReply.clear();
        if (generation != m_snapshotGeneration || requestedDevice != m_activeDeviceId) {
            reply->deleteLater();
            return;
        }
        const bool ok = reply->error() == QNetworkReply::NoError;
        const int httpStatus = reply->attribute(QNetworkRequest::HttpStatusCodeAttribute).toInt();
        const auto document = QJsonDocument::fromJson(reply->readAll());
        reply->deleteLater();
        if (!ok || !document.isObject()) {
            const bool previousPlatform = m_platformOnline;
            const bool previousBridge = m_bridgeOnline;
            const bool previousArmed = m_runtimeArmed;
            m_platformOnline = httpStatus > 0;
            m_bridgeOnline = false;
            m_runtimeArmed = false;
            m_runtimeRemainingSeconds = 0;
            m_cameras.clear();
            m_detections.clear();
            m_scanPoints.clear();
            m_jointRows.clear();
            m_metrics = {
                {QStringLiteral("设备入口"), m_platformOnline ? QStringLiteral("在线") : QStringLiteral("离线"), activeEndpoint, m_platformOnline ? Severity::Success : Severity::Danger},
                {QStringLiteral("所选设备"), QStringLiteral("离线"), QStringLiteral("%1 -> %2 (HTTP %3)").arg(requestedDevice, snapshotPath).arg(httpStatus), Severity::Danger},
                {QStringLiteral("数据模式"), QStringLiteral("无实时数据"), QStringLiteral("已清除上一台设备的相机、雷达和关节缓存"), Severity::Warning}
            };
            emit camerasUpdated(m_cameras);
            if (previousPlatform != m_platformOnline || previousBridge || previousArmed)
                emit connectionStateChanged(m_platformOnline, false, false);
            return;
        }
        handleSnapshot(document.object(), QDateTime::currentMSecsSinceEpoch() - started);
        if (++m_collectionTick % 5 == 0) {
            scheduleCollections();
        }
    });
}

void HttpPlatformGateway::handleSnapshot(const QJsonObject &root, qint64 latencyMs)
{
    const bool previousPlatform = m_platformOnline;
    const bool previousBridge = m_bridgeOnline;
    const bool previousArmed = m_runtimeArmed;
    m_platformOnline = root.value(QStringLiteral("ok")).toBool(true);
    const auto runtime = root.value(QStringLiteral("runtime")).toObject();
    m_runtimeArmed = runtime.value(QStringLiteral("armed")).toBool(false);
    m_runtimeRemainingSeconds = qRound(runtime.value(QStringLiteral("remaining_s")).toDouble());

    const auto data = root.value(QStringLiteral("data")).toObject();
    const auto bridgeEntry = data.value(QStringLiteral("bridge")).toObject();
    m_bridgeOnline = bridgeEntry.value(QStringLiteral("ok")).toBool(false)
                     && !bridgeEntry.value(QStringLiteral("stale")).toBool(false);
    maybeRenewRuntimeLease();
    const auto bridge = bridgeEntry.value(QStringLiteral("data")).toObject();
    const auto scan = bridge.value(QStringLiteral("scan")).toObject();
    const auto joints = bridge.value(QStringLiteral("joints")).toObject();
    const auto link = data.value(QStringLiteral("link")).toObject();
    const auto lidarDiagnostics = data.value(QStringLiteral("lidar_diagnostics")).toObject().value(QStringLiteral("data")).toObject();
    const auto schoolIntegration = data.value(QStringLiteral("school_integration")).toObject().value(QStringLiteral("data")).toObject();
    const double nearest = scan.value(QStringLiteral("nearest_m")).toDouble(-1.0);
    const auto lidarScan = lidarDiagnostics.value(QStringLiteral("scan")).toObject();
    m_lidarSourceKind = lidarDiagnostics.value(QStringLiteral("source_kind")).toString(QStringLiteral("unknown"));
    m_lidarStatusReason = lidarDiagnostics.value(QStringLiteral("reason")).toString(QStringLiteral("等待 DGX 雷达诊断"));
    m_lidarSourceTopic = lidarScan.value(QStringLiteral("source_topic")).toString();
    m_lidarPointCount = lidarScan.value(QStringLiteral("points_count")).toInt();
    m_lidarNavigationAllowed = lidarDiagnostics.value(QStringLiteral("navigation_allowed")).toBool(false);
    m_jointRows.clear();
    const auto jointValues = joints.value(QStringLiteral("values")).toObject();
    QStringList jointNames = jointValues.keys();
    jointNames.sort();
    for (const QString &name : jointNames) {
        const QJsonValue raw = jointValues.value(name);
        const QJsonObject values = raw.toObject();
        const double position = raw.isDouble() ? raw.toDouble() : values.value(QStringLiteral("position")).toDouble();
        const double velocity = values.value(QStringLiteral("velocity")).toDouble();
        const double effort = values.value(QStringLiteral("effort")).toDouble();
        m_jointRows.push_back({name,
                              QString::number(position, 'f', 5),
                              QStringLiteral("%1 deg").arg(position * 57.29577951308232, 0, 'f', 2),
                              QString::number(velocity, 'f', 4),
                              QString::number(effort, 'f', 3)});
    }
    m_scanPoints.clear();
    const auto scanValues = scan.value(QStringLiteral("points")).toArray();
    for (const auto &value : scanValues) {
        const auto pair = value.toArray();
        if (pair.size() >= 2) {
            m_scanPoints.push_back(QPointF(pair.at(0).toDouble(), pair.at(1).toDouble()));
        }
    }
    const bool obstacleStop = bridge.value(QStringLiteral("safety")).toObject().value(QStringLiteral("obstacle_stop")).toBool(false);
    QString safety = !m_bridgeOnline ? QStringLiteral("状态桥离线")
                                    : obstacleStop ? QStringLiteral("近障阻断")
                                                   : m_runtimeArmed ? QStringLiteral("已解锁 / 安全门在线")
                                                                    : QStringLiteral("控制锁定 / 观察可用");
    const QString latency = link.value(QStringLiteral("latency_ms")).isDouble()
                                ? QStringLiteral("%1 ms").arg(link.value(QStringLiteral("latency_ms")).toDouble(), 0, 'f', 1)
                                : QStringLiteral("%1 ms").arg(latencyMs);
    const QString selectedId = m_activeDeviceId == QStringLiteral("ginger_01") ? QStringLiteral("robot_01") : m_activeDeviceId;
    QString selectedName = selectedId == QStringLiteral("robot_01") ? QStringLiteral("ginger-01") : selectedId;
    QString selectedModel = QStringLiteral("Ginger / ROS1");
    for (const auto &device : m_devices) {
        if (device.id == selectedId) {
            selectedName = device.name;
            selectedModel = device.type;
            break;
        }
    }
    DeviceInfo selectedDevice{selectedId, selectedName, selectedModel, m_bridgeOnline,
                              runtime.value(QStringLiteral("owner")).toString(), safety,
                              QStringLiteral("%1 s").arg(bridgeEntry.value(QStringLiteral("age_s")).toDouble(), 0, 'f', 2), latency,
                              nearest, joints.value(QStringLiteral("count")).toInt(),
                              endpointForDevice(selectedId)};
    selectedDevice.expectedMac = root.value(QStringLiteral("expected_mac")).toString();
    selectedDevice.reportedMac = root.value(QStringLiteral("neighbor_mac")).toString();
    selectedDevice.hardwareIdentity = root.value(QStringLiteral("hardware_identity")).toString();
    selectedDevice.hardwareIdentityVerified = root.value(QStringLiteral("hardware_identity_verified")).toBool(false);
    selectedDevice.jetsonIp = root.value(QStringLiteral("jetson_ip")).toString();
    selectedDevice.expectedJetsonIp = root.value(QStringLiteral("expected_jetson_ip")).toString();
    selectedDevice.jetsonIdentity = root.value(QStringLiteral("jetson_identity")).toString();
    selectedDevice.jetsonIdentityVerified = root.value(QStringLiteral("jetson_identity_verified")).toBool(true);
    selectedDevice.identityVerified = root.value(QStringLiteral("identity_verified")).toBool(selectedDevice.hardwareIdentityVerified);
    selectedDevice.bridgeFrequencyHz = bridgeEntry.value(QStringLiteral("poll_hz")).toDouble();
    selectedDevice.jointAgeMs = joints.value(QStringLiteral("age_ms")).toDouble(-1.0);
    const auto bridgeSafety = bridge.value(QStringLiteral("safety")).toObject();
    selectedDevice.softEstop = bridgeSafety.value(QStringLiteral("soft_estop")).toBool(false);
    selectedDevice.obstacleStop = bridgeSafety.value(QStringLiteral("obstacle_stop")).toBool(false);
    selectedDevice.hardStop = bridgeSafety.value(QStringLiteral("hard_stop")).toBool(false);
    bool replaced = false;
    for (auto &device : m_devices) {
        if (device.id == selectedId) {
            device = selectedDevice;
            replaced = true;
            break;
        }
    }
    if (!replaced) m_devices.push_back(selectedDevice);

    m_cameras.clear();
    const auto cameraItems = data.value(QStringLiteral("cameras")).toObject().value(QStringLiteral("items")).toObject();
    const QStringList cameraOrder = {QStringLiteral("front"), QStringLiteral("sence"), QStringLiteral("rgb"), QStringLiteral("depth"), QStringLiteral("ir"), QStringLiteral("back")};
    const QHash<QString, QString> cameraNames = {
        {QStringLiteral("front"), QStringLiteral("前置 2D")}, {QStringLiteral("sence"), QStringLiteral("场景 2D")},
        {QStringLiteral("rgb"), QStringLiteral("3D RGB")}, {QStringLiteral("depth"), QStringLiteral("深度")},
        {QStringLiteral("ir"), QStringLiteral("IR 红外")}, {QStringLiteral("back"), QStringLiteral("后置 2D")}
    };
    for (const QString &id : cameraOrder) {
        const auto item = cameraItems.value(id).toObject();
        const bool live = item.value(QStringLiteral("ok")).toBool(false);
        const bool cached = item.value(QStringLiteral("has_cached_frame")).toBool(false);
        const int width = item.value(QStringLiteral("width")).toInt();
        const int height = item.value(QStringLiteral("height")).toInt();
        const bool stale = item.value(QStringLiteral("stale")).toBool(false);
        const QString transport = item.value(QStringLiteral("transport")).toString(QStringLiteral("--"));
        const QString protocol = live ? QStringLiteral("JPEG 实时拉流") : cached ? QStringLiteral("JPEG 缓存") : QStringLiteral("等待数据源");
        const QString resolution = width > 0 && height > 0 ? QStringLiteral("%1x%2").arg(width).arg(height) : QStringLiteral("--");
        const QString error = item.value(QStringLiteral("error")).toString();
        const QString status = live && !stale ? QStringLiteral("实时")
                                               : stale ? QStringLiteral("过期缓存")
                                                       : cached ? QStringLiteral("缓存帧")
                                                                : error.isEmpty() ? QStringLiteral("离线") : QStringLiteral("源错误");
        m_cameras.push_back({id, item.value(QStringLiteral("label")).toString(cameraNames.value(id)), live || cached,
                             protocol, resolution, item.value(QStringLiteral("sequence")).toInt(),
                             qRound(item.value(QStringLiteral("latency_ms")).toDouble()), status,
                             live, cached, stale, item.value(QStringLiteral("fps")).toDouble(),
                             item.value(QStringLiteral("unchanged_for_s")).toDouble(), transport,
                             item.value(QStringLiteral("source")).toString(), error});
    }

    m_detections.clear();
    const auto vision = data.value(QStringLiteral("vision")).toObject().value(QStringLiteral("items")).toObject();
    for (const QString &cameraId : cameraOrder) {
        QVector<DetectionInfo> detections;
        const auto items = vision.value(cameraId).toObject().value(QStringLiteral("detections")).toArray();
        for (const auto &value : items) {
            const auto item = value.toObject();
            const auto box = item.value(QStringLiteral("box")).toArray();
            QStringList coords;
            for (const auto &coordinate : box) {
                coords.push_back(QString::number(coordinate.toDouble(), 'f', 0));
            }
            detections.push_back({item.value(QStringLiteral("label_zh")).toString(item.value(QStringLiteral("label")).toString()),
                                  item.value(QStringLiteral("confidence")).toDouble(), cameraId, coords.join(QLatin1Char(','))});
        }
        m_detections.insert(cameraId, detections);
    }

    m_services.clear();
    const auto serviceItems = data.value(QStringLiteral("dgx_services")).toObject().value(QStringLiteral("items")).toArray();
    int onlineServices = 0;
    for (const auto &value : serviceItems) {
        const auto item = value.toObject();
        const bool online = item.value(QStringLiteral("online")).toBool(false);
        onlineServices += online ? 1 : 0;
        m_services.push_back({item.value(QStringLiteral("name")).toString(), item.value(QStringLiteral("url")).toString(),
                              online ? QStringLiteral("在线") : QStringLiteral("离线"),
                              QStringLiteral("%1 ms").arg(item.value(QStringLiteral("latency_ms")).toDouble(), 0, 'f', 1)});
    }
    m_metrics = {
        {QStringLiteral("RPLIDAR /scan"), lidarDiagnostics.value(QStringLiteral("source_kind")).toString(QStringLiteral("unknown")),
         lidarDiagnostics.value(QStringLiteral("reason")).toString(QStringLiteral("waiting for /api/lidar/diagnostics")),
         lidarDiagnostics.value(QStringLiteral("navigation_allowed")).toBool(false) ? Severity::Success : Severity::Warning},
        {QStringLiteral("School Adapter"), schoolIntegration.value(QStringLiteral("ok")).toBool(false) ? QStringLiteral("ready") : QStringLiteral("pending"),
         schoolIntegration.value(QStringLiteral("recommended_flow")).toString(QStringLiteral("Qt App -> DGX API -> School Adapter -> School Server")),
         schoolIntegration.value(QStringLiteral("ok")).toBool(false) ? Severity::Success : Severity::Info},
        {QStringLiteral("DGX 8877"), m_platformOnline ? QStringLiteral("在线") : QStringLiteral("离线"), m_endpoint, m_platformOnline ? Severity::Success : Severity::Danger},
        {QStringLiteral("Ginger 状态桥"), m_bridgeOnline ? QStringLiteral("在线") : QStringLiteral("离线"), QStringLiteral("%1 Hz").arg(bridgeEntry.value(QStringLiteral("poll_hz")).toDouble(), 0, 'f', 1), m_bridgeOnline ? Severity::Success : Severity::Danger},
        {QStringLiteral("控制授权"), m_runtimeArmed ? QStringLiteral("已解锁") : QStringLiteral("已锁定"), m_runtimeArmed ? QStringLiteral("App 使用期间自动保持") : QStringLiteral("点击顶部一键解锁"), m_runtimeArmed ? Severity::Warning : Severity::Info},
        {QStringLiteral("运动租约"), m_leaseDeviceId.isEmpty() ? QStringLiteral("空闲") : m_leaseDeviceId, m_leaseDeviceId.isEmpty() ? QStringLiteral("任一设备可解锁") : QStringLiteral("仅该设备可解锁"), m_leaseDeviceId.isEmpty() ? Severity::Info : Severity::Warning},
        {QStringLiteral("DGX 模型"), QStringLiteral("%1/%2").arg(onlineServices).arg(m_services.size()), QStringLiteral("命令/语音/YOLO/VLM"), onlineServices == m_services.size() && !m_services.isEmpty() ? Severity::Success : Severity::Warning}
    };
    m_settings = {
        {QStringLiteral("RPLIDAR Source"), lidarDiagnostics.value(QStringLiteral("source_kind")).toString(QStringLiteral("unknown")), QStringLiteral("slam")},
        {QStringLiteral("School DB"), schoolIntegration.value(QStringLiteral("client_policy")).toString(QStringLiteral("server-side adapter only")), QStringLiteral("school")},
        {QStringLiteral("平台入口"), m_endpoint, QStringLiteral("network")},
        {QStringLiteral("数据源"), QStringLiteral("DGX /api/snapshot 实时轮询"), QStringLiteral("integration")},
        {QStringLiteral("运行时"), m_runtimeArmed ? QStringLiteral("armed") : QStringLiteral("locked"), QStringLiteral("safety")},
        {QStringLiteral("相机读取"), QStringLiteral("/api/camera/{id}.jpg，单请求背压"), QStringLiteral("video")}
    };

    emit devicesUpdated(m_devices);
    emit camerasUpdated(m_cameras);
    if (!previousPlatform && m_platformOnline) {
        emit platformReady();
    }
    if (previousPlatform != m_platformOnline || previousBridge != m_bridgeOnline || previousArmed != m_runtimeArmed) {
        emit connectionStateChanged(m_platformOnline, m_bridgeOnline, m_runtimeArmed);
    }
}

void HttpPlatformGateway::scheduleCollections()
{
    pollFleetEndpoints();
    pollCollection(QStringLiteral("/api/commands"), QStringLiteral("commands"));
    pollCollection(QStringLiteral("/api/tasks?limit=40"), QStringLiteral("tasks"));
    pollCollection(QStringLiteral("/api/runtime/audit"), QStringLiteral("audit"));
}

void HttpPlatformGateway::pollCollection(const QString &path, const QString &kind)
{
    const QString base = endpointForDevice(m_activeDeviceId);
    QNetworkRequest request(QUrl(base + path));
    request.setRawHeader("Cache-Control", "no-cache");
    auto *reply = m_network.get(request);
    connect(reply, &QNetworkReply::finished, this, [this, reply, kind]() {
        const auto document = QJsonDocument::fromJson(reply->readAll());
        const bool ok = reply->error() == QNetworkReply::NoError && document.isObject();
        reply->deleteLater();
        if (ok) {
            handleCollection(kind, document.object());
        }
    });
}

void HttpPlatformGateway::pollFleetEndpoints()
{
    if (m_fleetPollInFlight > 0) {
        return;
    }
    QVector<DeviceEndpoint> enabledEndpoints;
    for (const auto &entry : m_endpoints) {
        if (entry.enabled) {
            enabledEndpoints.push_back(entry);
        }
    }
    if (enabledEndpoints.isEmpty()) {
        return;
    }
    m_fleetPollInFlight = enabledEndpoints.size();
    m_fleetCombinedItems = QJsonArray();
    for (const auto &entry : enabledEndpoints) {
        QNetworkRequest request(QUrl(normalizedEndpoint(entry.baseUrl) + QStringLiteral("/api/fleet")));
        request.setRawHeader("Cache-Control", "no-cache");
        auto *reply = m_network.get(request);
        connect(reply, &QNetworkReply::finished, this, [this, reply, entry]() {
            const auto document = QJsonDocument::fromJson(reply->readAll());
            const bool ok = reply->error() == QNetworkReply::NoError && document.isObject();
            reply->deleteLater();
            if (ok) {
                const auto items = document.object().value(QStringLiteral("items")).toArray();
                for (const auto &value : items) {
                    const auto item = value.toObject();
                    const QString robotId = item.value(QStringLiteral("robot_id")).toString();
                    if (robotId == entry.deviceId) {
                        m_fleetCombinedItems.append(item);
                        break;
                    }
                }
            }
            --m_fleetPollInFlight;
            if (m_fleetPollInFlight == 0) {
                handleCollection(QStringLiteral("fleet"),
                                 QJsonObject{{QStringLiteral("items"), m_fleetCombinedItems}});
            }
        });
    }
}

void HttpPlatformGateway::handleCollection(const QString &kind, const QJsonObject &root)
{
    const auto items = root.value(QStringLiteral("items")).toArray();
    if (kind == QStringLiteral("fleet")) {
        QVector<DeviceInfo> fleet;
        for (const auto &value : items) {
            const auto item = value.toObject();
            const QString robotId = item.value(QStringLiteral("robot_id")).toString();
            DeviceInfo info{robotId, item.value(QStringLiteral("name")).toString(),
                            item.value(QStringLiteral("model_profile")).toString(), item.value(QStringLiteral("online")).toBool(false),
                            QString(), item.value(QStringLiteral("enabled")).toBool(false) ? QStringLiteral("已启用") : QStringLiteral("未启用"),
                            QStringLiteral("-"), QStringLiteral("%1/%2").arg(item.value(QStringLiteral("native_port")).toInt()).arg(item.value(QStringLiteral("state_bridge_port")).toInt()), 0.0, 0,
                            endpointForDevice(robotId)};
            info.expectedMac = item.value(QStringLiteral("expected_mac")).toString();
            info.reportedMac = item.value(QStringLiteral("neighbor_mac")).toString();
            info.hardwareIdentity = item.value(QStringLiteral("hardware_identity")).toString();
            info.hardwareIdentityVerified = item.value(QStringLiteral("hardware_identity_verified")).toBool(false);
            info.jetsonIp = item.value(QStringLiteral("jetson_ip")).toString();
            info.expectedJetsonIp = item.value(QStringLiteral("expected_jetson_ip")).toString();
            info.jetsonIdentity = item.value(QStringLiteral("jetson_identity")).toString();
            info.jetsonIdentityVerified = item.value(QStringLiteral("jetson_identity_verified")).toBool(true);
            info.identityVerified = item.value(QStringLiteral("identity_verified")).toBool(info.hardwareIdentityVerified);
            fleet.push_back(info);
        }
        if (!fleet.isEmpty()) {
            const QString selectedId = m_activeDeviceId == QStringLiteral("ginger_01") ? QStringLiteral("robot_01") : m_activeDeviceId;
            const auto liveIt = std::find_if(m_devices.cbegin(), m_devices.cend(), [&selectedId](const DeviceInfo &item) { return item.id == selectedId; });
            const auto fleetIt = std::find_if(fleet.begin(), fleet.end(), [&selectedId](const DeviceInfo &item) { return item.id == selectedId; });
            if (liveIt != m_devices.cend() && fleetIt != fleet.end()) {
                fleetIt->online = liveIt->online;
                fleetIt->latency = liveIt->latency;
                fleetIt->bridgeAge = liveIt->bridgeAge;
                fleetIt->safetySummary = liveIt->safetySummary;
                fleetIt->nearestObstacleMeters = liveIt->nearestObstacleMeters;
                fleetIt->jointCount = liveIt->jointCount;
                fleetIt->bridgeFrequencyHz = liveIt->bridgeFrequencyHz;
                fleetIt->jointAgeMs = liveIt->jointAgeMs;
                fleetIt->softEstop = liveIt->softEstop;
                fleetIt->obstacleStop = liveIt->obstacleStop;
                fleetIt->hardStop = liveIt->hardStop;
            }
            m_devices = fleet;
            emit devicesUpdated(m_devices);
        }
    } else if (kind == QStringLiteral("commands")) {
        m_commands.clear();
        for (const auto &value : items) {
            const auto item = value.toObject();
            m_commands.push_back({item.value(QStringLiteral("command_id")).toString(), firstExample(item),
                                  item.value(QStringLiteral("robot_api_mapping")).toObject().value(QStringLiteral("kind")).toString(item.value(QStringLiteral("intent")).toString()),
                                  item.value(QStringLiteral("requires_unlock")).toBool(false) ? QStringLiteral("需授权") : QStringLiteral("可预览")});
        }
    } else if (kind == QStringLiteral("tasks")) {
        m_tasks.clear();
        for (const auto &value : items) {
            const auto item = value.toObject();
            const QString taskDeviceId = item.value(QStringLiteral("robot_id")).toString(
                item.value(QStringLiteral("device_id")).toString(m_activeDeviceId));
            const auto parse = item.value(QStringLiteral("parse")).toObject();
            const auto command = parse.value(QStringLiteral("command")).toObject();
            m_tasks.push_back({item.value(QStringLiteral("task_id")).toString(),
                               command.value(QStringLiteral("command_id")).toString(item.value(QStringLiteral("raw_text")).toString()),
                               QStringLiteral("DGX-A1"), item.value(QStringLiteral("source")).toString(),
                               item.value(QStringLiteral("state")).toString(),
                               item.value(QStringLiteral("confirmed")).toBool(false) ? QStringLiteral("已确认") : QStringLiteral("安全门管理"),
                               taskDeviceId});
        }
    } else if (kind == QStringLiteral("audit")) {
        m_audits.clear();
        const int start = qMax(0, items.size() - 80);
        for (int index = items.size() - 1; index >= start; --index) {
            const auto item = items.at(index).toObject();
            const QString event = item.value(QStringLiteral("event")).toString(QStringLiteral("event"));
            Severity severity = event.contains(QStringLiteral("reject"), Qt::CaseInsensitive) ? Severity::Warning
                                                                                               : event.contains(QStringLiteral("estop"), Qt::CaseInsensitive) ? Severity::Danger : Severity::Info;
            m_audits.push_back({isoTime(item.value(QStringLiteral("at")).toString()), item.value(QStringLiteral("source")).toString(QStringLiteral("DGX")),
                                event, compactJson(item), severity});
        }
        if (!m_audits.isEmpty()) {
            emit auditGenerated(m_audits.first());
        }
    }
}
