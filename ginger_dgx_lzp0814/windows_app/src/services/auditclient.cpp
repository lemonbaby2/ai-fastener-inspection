#include "auditclient.h"

#include <QDir>
#include <QFile>
#include <QFileInfo>
#include <QJsonArray>
#include <QJsonDocument>
#include <QJsonObject>
#include <QStandardPaths>
#include <QTextStream>
#include <QtGlobal>

#include "services/actionclient.h"
#include "services/platformgateway.h"
#include "services/sessionclient.h"

namespace {

Severity severityForFeedback(ActionStatus status)
{
    if (status == ActionStatus::Completed) {
        return Severity::Success;
    }
    if (status == ActionStatus::Rejected) {
        return Severity::Warning;
    }
    if (status == ActionStatus::Timeout) {
        return Severity::Danger;
    }
    return Severity::Info;
}

QString safeActor(const QString &actor)
{
    return actor.trimmed().isEmpty() ? QStringLiteral("anonymous") : actor.trimmed();
}

bool sensitiveKey(const QString &key)
{
    const QString value = key.toLower();
    return value.contains(QStringLiteral("password"))
           || value.contains(QStringLiteral("token"))
           || value.contains(QStringLiteral("secret"))
           || value.contains(QStringLiteral("authorization"))
           || value.contains(QStringLiteral("credential"));
}

QJsonValue redactedValue(const QString &key, const QJsonValue &value)
{
    if (sensitiveKey(key)) {
        return QStringLiteral("[REDACTED]");
    }
    if (value.isObject()) {
        QJsonObject output;
        const auto input = value.toObject();
        for (auto it = input.constBegin(); it != input.constEnd(); ++it) {
            output.insert(it.key(), redactedValue(it.key(), it.value()));
        }
        return output;
    }
    if (value.isArray()) {
        QJsonArray output;
        for (const auto &item : value.toArray()) {
            output.append(redactedValue(QString(), item));
        }
        return output;
    }
    return value;
}

QJsonObject redactedObject(const QJsonObject &input)
{
    QJsonObject output;
    for (auto it = input.constBegin(); it != input.constEnd(); ++it) {
        output.insert(it.key(), redactedValue(it.key(), it.value()));
    }
    return output;
}

QString csvCell(QString value)
{
    value.replace(QLatin1Char('"'), QStringLiteral("\"\""));
    return QStringLiteral("\"%1\"").arg(value);
}

QString severityName(Severity severity)
{
    switch (severity) {
    case Severity::Success: return QStringLiteral("success");
    case Severity::Warning: return QStringLiteral("warning");
    case Severity::Danger: return QStringLiteral("danger");
    case Severity::Info: return QStringLiteral("info");
    }
    return QStringLiteral("info");
}

Severity severityFromName(const QString &value)
{
    if (value == QStringLiteral("success")) return Severity::Success;
    if (value == QStringLiteral("warning")) return Severity::Warning;
    if (value == QStringLiteral("danger")) return Severity::Danger;
    return Severity::Info;
}

QJsonObject recordJson(const AuditRecord &record)
{
    return {{QStringLiteral("id"), record.id},
            {QStringLiteral("at"), record.timestamp.toUTC().toString(Qt::ISODateWithMs)},
            {QStringLiteral("actor"), record.actor},
            {QStringLiteral("category"), record.category},
            {QStringLiteral("severity"), severityName(record.severity)},
            {QStringLiteral("object_type"), record.objectType},
            {QStringLiteral("object_id"), record.objectId},
            {QStringLiteral("summary"), record.summary},
            {QStringLiteral("request_id"), record.requestId},
            {QStringLiteral("metadata"), redactedObject(record.metadata)}};
}

AuditRecord recordFromJson(const QJsonObject &value)
{
    AuditRecord record;
    record.id = value.value(QStringLiteral("id")).toString();
    record.timestamp = QDateTime::fromString(value.value(QStringLiteral("at")).toString(), Qt::ISODateWithMs);
    record.actor = value.value(QStringLiteral("actor")).toString();
    record.category = value.value(QStringLiteral("category")).toString();
    record.severity = severityFromName(value.value(QStringLiteral("severity")).toString());
    record.objectType = value.value(QStringLiteral("object_type")).toString();
    record.objectId = value.value(QStringLiteral("object_id")).toString();
    record.summary = value.value(QStringLiteral("summary")).toString();
    record.requestId = value.value(QStringLiteral("request_id")).toString();
    record.metadata = redactedObject(value.value(QStringLiteral("metadata")).toObject());
    return record;
}

} // namespace

AuditClient::AuditClient(QObject *parent, const QString &storagePath)
    : QObject(parent)
    , m_storagePath(storagePath)
{
    qRegisterMetaType<AuditEntry>("AuditEntry");
    qRegisterMetaType<AuditRecord>("AuditRecord");
    if (m_storagePath.isEmpty()) {
        const QString root = QStandardPaths::writableLocation(QStandardPaths::AppLocalDataLocation);
        m_storagePath = QDir(root).filePath(QStringLiteral("audit/events.jsonl"));
    }
    loadPersistedRecords();
}

void AuditClient::attachSessionClient(SessionClient *sessionClient)
{
    if (!sessionClient) {
        return;
    }

    m_sessionClient = sessionClient;
    connect(sessionClient, &SessionClient::loginSucceeded, this, [this](const SessionInfo &session) {
        AuditRecord record;
        record.actor = session.account;
        record.category = QStringLiteral("login");
        record.severity = Severity::Success;
        record.objectType = QStringLiteral("session");
        record.objectId = session.sessionId;
        record.summary = QStringLiteral("%1 登录成功 / %2").arg(session.account, session.role);
        record.metadata.insert(QStringLiteral("session_id"), session.sessionId);
        record.metadata.insert(QStringLiteral("role"), session.role);
        record.metadata.insert(QStringLiteral("requires_password_change"), session.requiresPasswordChange);
        write(record);
    });
    connect(sessionClient, &SessionClient::loginFailed, this, [this](const QString &account, const QString &reason) {
        AuditRecord record;
        record.actor = safeActor(account);
        record.category = QStringLiteral("login");
        record.severity = Severity::Warning;
        record.objectType = QStringLiteral("session");
        record.summary = QStringLiteral("%1 登录失败 / %2").arg(safeActor(account), reason);
        record.metadata.insert(QStringLiteral("reason"), reason);
        write(record);
    });
    connect(sessionClient, &SessionClient::passwordChanged, this, [this](const QString &account) {
        AuditRecord record;
        record.actor = safeActor(account);
        record.category = QStringLiteral("account");
        record.severity = Severity::Success;
        record.objectType = QStringLiteral("user");
        record.objectId = safeActor(account);
        record.summary = QStringLiteral("%1 修改密码成功").arg(safeActor(account));
        write(record);
    });
    connect(sessionClient, &SessionClient::loggedOut, this, [this](const SessionInfo &previousSession) {
        AuditRecord record;
        record.actor = previousSession.account;
        record.category = QStringLiteral("login");
        record.severity = Severity::Info;
        record.objectType = QStringLiteral("session");
        record.objectId = previousSession.sessionId;
        record.summary = QStringLiteral("%1 退出登录").arg(previousSession.account);
        record.metadata.insert(QStringLiteral("session_id"), previousSession.sessionId);
        record.metadata.insert(QStringLiteral("role"), previousSession.role);
        write(record);
    });
}

void AuditClient::attachActionClient(ActionClient *actionClient)
{
    if (!actionClient) {
        return;
    }

    connect(actionClient, &ActionClient::platformActionQueued, this, [this](const PlatformActionRequest &request) {
        AuditRecord record;
        record.actor = currentActor();
        record.category = QStringLiteral("control");
        record.severity = Severity::Info;
        record.objectType = QStringLiteral("device");
        record.objectId = request.deviceId;
        record.requestId = request.requestId;
        record.summary = QStringLiteral("%1 已入队 / device=%2 / %3")
                             .arg(request.functionName, request.deviceId, actionPriorityText(request.priority));
        record.metadata.insert(QStringLiteral("request_id"), request.requestId);
        record.metadata.insert(QStringLiteral("device_id"), request.deviceId);
        record.metadata.insert(QStringLiteral("function"), request.functionName);
        record.metadata.insert(QStringLiteral("task_id"), request.taskId);
        record.metadata.insert(QStringLiteral("control_session_id"), request.controlSessionId);
        record.metadata.insert(QStringLiteral("priority"), actionPriorityText(request.priority));
        record.metadata.insert(QStringLiteral("source"), request.source);
        record.metadata.insert(QStringLiteral("params"), QJsonObject::fromVariantMap(request.params));
        write(record);
    });
    connect(actionClient, &ActionClient::feedbackAdded, this, [this](const ActionFeedback &feedback) {
        AuditRecord record;
        record.actor = currentActor();
        record.category = QStringLiteral("control");
        record.severity = severityForFeedback(feedback.status);
        record.objectType = QStringLiteral("action");
        record.objectId = feedback.functionName;
        record.requestId = feedback.requestId;
        record.summary = QStringLiteral("%1 回执 / %2 / %3%4")
                             .arg(feedback.functionName,
                                  actionStatusText(feedback.status),
                                  feedback.message,
                                  feedback.rejectReason.isEmpty() ? QString() : QStringLiteral(" / %1").arg(feedback.rejectReason));
        record.metadata.insert(QStringLiteral("request_id"), feedback.requestId);
        record.metadata.insert(QStringLiteral("function"), feedback.functionName);
        record.metadata.insert(QStringLiteral("status"), actionStatusText(feedback.status));
        record.metadata.insert(QStringLiteral("priority"), actionPriorityText(feedback.priority));
        record.metadata.insert(QStringLiteral("elapsed_ms"), feedback.elapsedMs);
        record.metadata.insert(QStringLiteral("reject_reason"), feedback.rejectReason);
        write(record);
    });
}

void AuditClient::attachPlatformGateway(PlatformGateway *gateway)
{
    if (!gateway) {
        return;
    }
    connect(gateway, &PlatformGateway::auditGenerated, this, [this](const AuditEntry &entry) {
        recordEvent(entry.category, entry.severity, QStringLiteral("platform"), QString(), entry.summary,
                    {{QStringLiteral("source"), QStringLiteral("gateway")}});
    });
    connect(gateway, &PlatformGateway::activeDeviceChanged, this, [this](const QString &deviceId) {
        recordEvent(QStringLiteral("device"), Severity::Info, QStringLiteral("device"), deviceId,
                    QStringLiteral("切换活动设备至 %1").arg(deviceId),
                    {{QStringLiteral("device_id"), deviceId}});
    });
    connect(gateway, &PlatformGateway::connectionStateChanged, this,
            [this, gateway](bool online, bool bridge, bool armed) {
        const int state = (online ? 4 : 0) | (bridge ? 2 : 0) | (armed ? 1 : 0);
        if (state == m_lastConnectionState) {
            return;
        }
        m_lastConnectionState = state;
        recordEvent(QStringLiteral("connection"), online ? Severity::Success : Severity::Warning,
                    QStringLiteral("platform"), gateway->activeDeviceId(),
                    QStringLiteral("平台连接=%1 / 状态桥=%2 / 控制授权=%3")
                        .arg(online ? QStringLiteral("在线") : QStringLiteral("离线"),
                             bridge ? QStringLiteral("在线") : QStringLiteral("离线"),
                             armed ? QStringLiteral("有效") : QStringLiteral("未授权")),
                    {{QStringLiteral("device_id"), gateway->activeDeviceId()},
                     {QStringLiteral("platform_online"), online},
                     {QStringLiteral("bridge_online"), bridge},
                     {QStringLiteral("runtime_armed"), armed}});
    });
    connect(gateway, &PlatformGateway::runtimeAuthorizationFinished, this,
            [this, gateway](bool ok, const QString &message) {
        recordEvent(QStringLiteral("authorization"), ok ? Severity::Success : Severity::Warning,
                    QStringLiteral("device"), gateway->activeDeviceId(), message,
                    {{QStringLiteral("device_id"), gateway->activeDeviceId()},
                     {QStringLiteral("accepted"), ok}});
    });
}

bool AuditClient::recordEvent(const QString &category,
                              Severity severity,
                              const QString &objectType,
                              const QString &objectId,
                              const QString &summary,
                              const QJsonObject &metadata)
{
    AuditRecord record;
    record.actor = currentActor();
    record.category = category;
    record.severity = severity;
    record.objectType = objectType;
    record.objectId = objectId;
    record.summary = summary;
    record.metadata = metadata;
    return write(record);
}

bool AuditClient::write(AuditRecord record)
{
    if (!record.timestamp.isValid()) {
        record.timestamp = QDateTime::currentDateTimeUtc();
    }
    if (record.id.isEmpty()) {
        record.id = QString::number(record.timestamp.toMSecsSinceEpoch());
    }

    record.actor = safeActor(record.actor);
    record.metadata = redactedObject(record.metadata);
    if (!appendPersistedRecord(record)) {
        emit auditWriteFailed(m_lastError);
        return false;
    }
    m_records.prepend(record);
    if (m_records.size() > 1000) {
        m_records.removeLast();
    }
    m_lastError.clear();

    emit auditWritten(entryFromRecord(record));
    return true;
}

bool AuditClient::exportCsv(const QString &path, const QVector<AuditRecord> &selectedRecords) const
{
    QFile file(path);
    if (!file.open(QIODevice::WriteOnly | QIODevice::Text | QIODevice::Truncate)) {
        return false;
    }
    QTextStream stream(&file);
    stream.setEncoding(QStringConverter::Utf8);
    stream << QChar(0xFEFF);
    stream << "time,actor,category,severity,object_type,object_id,summary,request_id,metadata\n";
    const QVector<AuditRecord> values = selectedRecords.isEmpty() ? m_records : selectedRecords;
    for (const auto &record : values) {
        stream << csvCell(record.timestamp.toLocalTime().toString(Qt::ISODateWithMs)) << ','
               << csvCell(record.actor) << ',' << csvCell(record.category) << ','
               << csvCell(severityName(record.severity)) << ',' << csvCell(record.objectType) << ','
               << csvCell(record.objectId) << ',' << csvCell(record.summary) << ','
               << csvCell(record.requestId) << ','
               << csvCell(QString::fromUtf8(QJsonDocument(redactedObject(record.metadata)).toJson(QJsonDocument::Compact)))
               << '\n';
    }
    return stream.status() == QTextStream::Ok;
}

QVector<AuditRecord> AuditClient::records(int limit) const
{
    QVector<AuditRecord> records;
    const int count = qBound(0, limit, m_records.size());
    for (int i = 0; i < count; ++i) {
        records.push_back(m_records.at(i));
    }
    return records;
}

QVector<AuditEntry> AuditClient::entries(int limit) const
{
    QVector<AuditEntry> entries;
    for (const auto &record : records(limit)) {
        entries.push_back(entryFromRecord(record));
    }
    return entries;
}

QString AuditClient::lastError() const
{
    return m_lastError;
}

void AuditClient::loadPersistedRecords()
{
    QFile file(m_storagePath);
    if (!file.exists()) {
        return;
    }
    if (!file.open(QIODevice::ReadOnly | QIODevice::Text)) {
        m_lastError = QStringLiteral("无法读取审计日志: %1").arg(m_storagePath);
        return;
    }
    QVector<AuditRecord> loaded;
    while (!file.atEnd()) {
        const auto document = QJsonDocument::fromJson(file.readLine());
        if (!document.isObject()) {
            continue;
        }
        AuditRecord record = recordFromJson(document.object());
        if (record.timestamp.isValid() && !record.category.isEmpty()) {
            loaded.push_back(record);
        }
    }
    const int first = qMax(0, loaded.size() - 1000);
    for (int i = loaded.size() - 1; i >= first; --i) {
        m_records.push_back(loaded.at(i));
    }
}

bool AuditClient::appendPersistedRecord(const AuditRecord &record)
{
    const QFileInfo info(m_storagePath);
    if (!QDir().mkpath(info.absolutePath())) {
        m_lastError = QStringLiteral("无法创建审计目录: %1").arg(info.absolutePath());
        return false;
    }
    QFile file(m_storagePath);
    if (!file.open(QIODevice::WriteOnly | QIODevice::Text | QIODevice::Append)) {
        m_lastError = QStringLiteral("无法写入审计日志: %1").arg(m_storagePath);
        return false;
    }
    file.write(QJsonDocument(recordJson(record)).toJson(QJsonDocument::Compact));
    file.write("\n");
    file.flush();
    m_lastError.clear();
    return file.error() == QFileDevice::NoError;
}

QString AuditClient::currentActor() const
{
    if (m_sessionClient && m_sessionClient->hasActiveSession()) {
        return m_sessionClient->currentSession().account;
    }
    return QStringLiteral("system");
}

AuditEntry AuditClient::entryFromRecord(const AuditRecord &record) const
{
    AuditEntry entry;
    entry.time = record.timestamp.toLocalTime().time().toString(QStringLiteral("HH:mm:ss"));
    entry.actor = record.actor;
    entry.category = record.category;
    entry.summary = record.summary;
    entry.severity = record.severity;
    entry.timestamp = record.timestamp;
    return entry;
}
