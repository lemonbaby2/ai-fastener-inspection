#ifndef HTTPPLATFORMGATEWAY_H
#define HTTPPLATFORMGATEWAY_H

#include "services/platformgateway.h"

#include <QJsonArray>
#include <QJsonObject>
#include <QHash>
#include <QNetworkAccessManager>
#include <QPointer>
#include <QTimer>

class QNetworkReply;

class HttpPlatformGateway : public PlatformGateway {
    Q_OBJECT

public:
    explicit HttpPlatformGateway(const QString &endpoint = QStringLiteral("http://192.168.1.217:8877"),
                                 QObject *parent = nullptr);

    void start() override;
    int uptimeSeconds() const override;

    QString currentUserName() const override;
    QString currentRole() const override;
    QString activeDeviceId() const override;
    void setActiveDeviceId(const QString &deviceId) override;
    QString platformEndpoint() const override;
    bool platformOnline() const override;
    bool bridgeOnline() const override;
    bool runtimeArmed() const override;
    int runtimeRemainingSeconds() const override;
    QString gatewayMode() const override;
    void setPlatformEndpoint(const QString &endpoint) override;
    QVector<DeviceEndpoint> deviceEndpoints() const override;
    void setDeviceEndpoints(const QVector<DeviceEndpoint> &endpoints) override;
    void requestGlobalEstop() override;
    QString endpointForDevice(const QString &deviceId) const override;
    QString motionLeaseDeviceId() const override;
    void setSessionPreview(const QString &userName, const QString &role, const QString &deviceId);

    QVector<DeviceInfo> devices() const override;
    QVector<CameraInfo> cameras() const override;
    QVector<CourseInfo> courses() const override;
    QVector<TaskInfo> tasks() const override;
    QVector<AuditEntry> audits() const override;
    QVector<UserInfo> users() const override;
    QVector<MetricItem> developerMetrics() const override;
    QVector<ServiceStatus> services() const override;
    QVector<CommandInfo> commandLibrary() const override;
    QVector<DetectionInfo> detections(const QString &cameraId) const override;
    QVector<SettingItem> settings() const override;
    QVector<QPointF> scanPoints() const override;
    QVector<QStringList> jointRows() const override;
    QString lidarSourceKind() const override;
    QString lidarStatusReason() const override;
    QString lidarSourceTopic() const override;
    int lidarPointCount() const override;
    bool lidarNavigationAllowed() const override;
    void requestRuntimeArm(int ttlSeconds,
                           bool physicalEstopReady,
                           bool areaClear,
                           bool operatorPresent,
                           const QString &confirmation) override;
    void requestRuntimeDisarm() override;

private:
    void pollSnapshot();
    void pollCollection(const QString &path, const QString &kind);
    void pollFleetEndpoints();
    void handleSnapshot(const QJsonObject &root, qint64 latencyMs);
    void handleCollection(const QString &kind, const QJsonObject &root);
    void scheduleCollections();
    void postRuntimeAuthorization(const QString &path, const QJsonObject &body, bool silent = false);
    void maybeRenewRuntimeLease();
    void releaseDeviceLease(const QString &deviceId, const QString &reason);

    int m_uptimeSeconds = 0;
    QString m_endpoint;
    QVector<DeviceEndpoint> m_endpoints;
    QString m_currentUserName = QStringLiteral("guest");
    QString m_currentRole = QStringLiteral("guest/pending");
    QString m_activeDeviceId = QStringLiteral("robot_01");
    QString m_leaseDeviceId;
    int m_fleetPollInFlight = 0;
    QJsonArray m_fleetCombinedItems;
    QNetworkAccessManager m_network;
    QTimer m_pollTimer;
    QPointer<QNetworkReply> m_snapshotReply;
    quint64 m_snapshotGeneration = 0;
    bool m_platformOnline = false;
    bool m_bridgeOnline = false;
    bool m_runtimeArmed = false;
    bool m_keepRuntimeArmed = false;
    bool m_runtimeAuthorizationInFlight = false;
    int m_runtimeRemainingSeconds = 0;
    QJsonObject m_runtimeArmRequest;
    int m_collectionTick = 0;
    QVector<DeviceInfo> m_devices;
    QVector<CameraInfo> m_cameras;
    QVector<CourseInfo> m_courses;
    QVector<TaskInfo> m_tasks;
    QVector<AuditEntry> m_audits;
    QVector<UserInfo> m_users;
    QVector<MetricItem> m_metrics;
    QVector<ServiceStatus> m_services;
    QVector<CommandInfo> m_commands;
    QHash<QString, QVector<DetectionInfo>> m_detections;
    QVector<SettingItem> m_settings;
    QVector<QPointF> m_scanPoints;
    QVector<QStringList> m_jointRows;
    QString m_lidarSourceKind = QStringLiteral("unknown");
    QString m_lidarStatusReason = QStringLiteral("等待 DGX 雷达诊断");
    QString m_lidarSourceTopic;
    int m_lidarPointCount = 0;
    bool m_lidarNavigationAllowed = false;
};

#endif
