#ifndef AUDITCLIENT_H
#define AUDITCLIENT_H

#include <QDateTime>
#include <QJsonObject>
#include <QObject>
#include <QVector>

#include "state/appmodels.h"

class ActionClient;
class PlatformGateway;
class SessionClient;

struct AuditRecord {
    QString id;
    QDateTime timestamp;
    QString actor;
    QString category;
    Severity severity = Severity::Info;
    QString objectType;
    QString objectId;
    QString summary;
    QString requestId;
    QJsonObject metadata;
};

class AuditClient : public QObject {
    Q_OBJECT

public:
    explicit AuditClient(QObject *parent = nullptr, const QString &storagePath = QString());

    void attachSessionClient(SessionClient *sessionClient);
    void attachActionClient(ActionClient *actionClient);
    void attachPlatformGateway(PlatformGateway *gateway);
    bool recordEvent(const QString &category,
                     Severity severity,
                     const QString &objectType,
                     const QString &objectId,
                     const QString &summary,
                     const QJsonObject &metadata = {});
    bool write(AuditRecord record);
    bool exportCsv(const QString &path, const QVector<AuditRecord> &records = {}) const;
    QVector<AuditRecord> records(int limit = 200) const;
    QVector<AuditEntry> entries(int limit = 200) const;
    QString lastError() const;

signals:
    void auditWritten(const AuditEntry &entry);
    void auditWriteFailed(const QString &message);

private:
    void loadPersistedRecords();
    bool appendPersistedRecord(const AuditRecord &record);
    QString currentActor() const;
    AuditEntry entryFromRecord(const AuditRecord &record) const;

    QVector<AuditRecord> m_records;
    SessionClient *m_sessionClient = nullptr;
    QString m_storagePath;
    QString m_lastError;
    int m_lastConnectionState = -1;
};

Q_DECLARE_METATYPE(AuditRecord)

#endif
