#ifndef ACTIONCLIENT_H
#define ACTIONCLIENT_H

#include <QJsonObject>
#include <QObject>
#include <QHash>
#include <QNetworkAccessManager>
#include <QVariantMap>

#include "core/workerpool.h"
#include "state/appmodels.h"

struct PlatformActionRequest {
    QString requestId;
    QString label;
    QString deviceId;
    QString functionName;
    QVariantMap params;
    QString taskId;
    QString controlSessionId;
    ActionPriority priority = ActionPriority::P3;
    QString source = QStringLiteral("desktop-app");
};

class ActionClient : public QObject {
    Q_OBJECT

public:
    explicit ActionClient(WorkerPool *workerPool, QObject *parent = nullptr);

    void setPlatformEndpoint(const QString &endpoint);
    void setDeviceEndpoints(const QVector<DeviceEndpoint> &endpoints);
    void setNetworkExecutionEnabled(bool enabled);
    void setControlAuthorized(bool authorized);

    QString submitAction(const QString &label, const QString &functionName, ActionPriority priority);
    QString submitPlatformAction(const QString &label,
                                 const QString &functionName,
                                 const QVariantMap &params,
                                 ActionPriority priority,
                                 const QString &deviceId = QStringLiteral("ginger_01"),
                                 const QString &taskId = QString(),
                                 const QString &controlSessionId = QString());
    QString manualPulse(const QString &direction,
                        ActionPriority priority = ActionPriority::P1,
                        const QString &deviceId = QStringLiteral("ginger_01"),
                        const QString &taskId = QString(),
                        const QString &controlSessionId = QString());
    QString emergencyStop(const QString &deviceId = QStringLiteral("ginger_01"),
                          const QString &taskId = QString(),
                          const QString &controlSessionId = QString());
    QString bendFinger(const QString &side,
                       const QString &finger,
                       int degrees,
                       const QString &deviceId = QStringLiteral("ginger_01"),
                       const QString &taskId = QString(),
                       const QString &controlSessionId = QString());
    bool isBusy() const;
    PlatformActionRequest lastSubmittedRequest() const;
    QJsonObject lastSubmittedPayload() const;

signals:
    void feedbackAdded(const ActionFeedback &feedback);
    void busyChanged(bool busy);
    void platformActionQueued(const PlatformActionRequest &request);

private slots:
    void handleTaskFinished(const QString &taskId, const QVariant &result);
    void handleTaskFailed(const QString &taskId, const QString &message);

private:
    friend class TestActionClient;

    struct PendingAction {
        PlatformActionRequest request;
        qint64 startedMs = 0;
    };

    ActionFeedback makeFeedback(const QString &requestId, const PendingAction &pending, ActionStatus status) const;
    PlatformActionRequest makeRequest(const QString &label,
                                      const QString &functionName,
                                      const QVariantMap &params,
                                      ActionPriority priority,
                                      const QString &deviceId,
                                      const QString &taskId,
                                      const QString &controlSessionId) const;
    PlatformActionRequest normalizeLegacyAction(const PlatformActionRequest &request) const;
    QString submitRequest(const PlatformActionRequest &request);
    QString validateLocalIntent(const PlatformActionRequest &request) const;
    QJsonObject payloadForRequest(const PlatformActionRequest &request) const;
    bool isMotionAction(const PlatformActionRequest &request) const;
    QString platformEndpointForDevice(const QString &deviceId) const;
    QPair<QString, QJsonObject> endpointForRequest(const PlatformActionRequest &request) const;
    void submitNetworkRequest(const PendingAction &pending);
    void setBusy(bool busy);

    WorkerPool *m_workerPool;
    QHash<QString, PendingAction> m_pending;
    PlatformActionRequest m_lastSubmittedRequest;
    QJsonObject m_lastSubmittedPayload;
    QNetworkAccessManager m_network;
    QString m_platformEndpoint;
    QHash<QString, QString> m_deviceEndpoints;
    bool m_networkExecutionEnabled = false;
    bool m_controlAuthorized = false;
    bool m_busy = false;
};

Q_DECLARE_METATYPE(PlatformActionRequest)

#endif
