#ifndef PLATFORMGATEWAY_H
#define PLATFORMGATEWAY_H

#include <QObject>
#include <QPointF>

#include "state/appmodels.h"

class PlatformGateway : public QObject {
    Q_OBJECT

public:
    explicit PlatformGateway(QObject *parent = nullptr)
        : QObject(parent)
    {
    }
    ~PlatformGateway() override = default;

    virtual void start() = 0;
    virtual int uptimeSeconds() const = 0;

    virtual QString currentUserName() const = 0;
    virtual QString currentRole() const = 0;
    virtual QString activeDeviceId() const = 0;
    virtual void setActiveDeviceId(const QString &deviceId) { Q_UNUSED(deviceId) }
    virtual QString platformEndpoint() const = 0;
    virtual void setPlatformEndpoint(const QString &endpoint) { Q_UNUSED(endpoint) }
    virtual QString endpointForDevice(const QString &deviceId) const
    {
        Q_UNUSED(deviceId)
        return platformEndpoint();
    }
    virtual QVector<DeviceEndpoint> deviceEndpoints() const { return {}; }
    virtual void setDeviceEndpoints(const QVector<DeviceEndpoint> &endpoints) { Q_UNUSED(endpoints) }
    virtual void requestGlobalEstop() {}
    virtual QString motionLeaseDeviceId() const { return QString(); }

    virtual bool platformOnline() const { return false; }
    virtual bool bridgeOnline() const { return false; }
    virtual bool runtimeArmed() const { return false; }
    virtual int runtimeRemainingSeconds() const { return 0; }
    virtual QString gatewayMode() const { return QStringLiteral("offline"); }

    virtual QVector<DeviceInfo> devices() const = 0;
    virtual QVector<CameraInfo> cameras() const = 0;
    virtual QVector<CourseInfo> courses() const = 0;
    virtual QVector<TaskInfo> tasks() const = 0;
    virtual QVector<AuditEntry> audits() const = 0;
    virtual QVector<UserInfo> users() const = 0;
    virtual QVector<MetricItem> developerMetrics() const = 0;
    virtual QVector<ServiceStatus> services() const = 0;
    virtual QVector<CommandInfo> commandLibrary() const = 0;
    virtual QVector<DetectionInfo> detections(const QString &cameraId) const = 0;
    virtual QVector<SettingItem> settings() const = 0;
    virtual QVector<QPointF> scanPoints() const { return {}; }
    virtual QVector<QStringList> jointRows() const { return {}; }
    virtual QString lidarSourceKind() const { return QStringLiteral("unknown"); }
    virtual QString lidarStatusReason() const { return QStringLiteral("等待 DGX 雷达诊断"); }
    virtual QString lidarSourceTopic() const { return QString(); }
    virtual int lidarPointCount() const { return 0; }
    virtual bool lidarNavigationAllowed() const { return false; }

    virtual void requestRuntimeArm(int ttlSeconds,
                                   bool physicalEstopReady,
                                   bool areaClear,
                                   bool operatorPresent,
                                   const QString &confirmation)
    {
        Q_UNUSED(ttlSeconds)
        Q_UNUSED(physicalEstopReady)
        Q_UNUSED(areaClear)
        Q_UNUSED(operatorPresent)
        Q_UNUSED(confirmation)
        emit runtimeAuthorizationFinished(false, QStringLiteral("当前网关不支持运行时授权"));
    }
    virtual void requestRuntimeDisarm()
    {
        emit runtimeAuthorizationFinished(false, QStringLiteral("当前网关不支持运行时锁定"));
    }

signals:
    void platformReady();
    void activeDeviceChanged(const QString &deviceId);
    void ticked(int uptimeSeconds);
    void devicesUpdated(const QVector<DeviceInfo> &devices);
    void camerasUpdated(const QVector<CameraInfo> &cameras);
    void auditGenerated(const AuditEntry &entry);
    void motionLeaseChanged(const QString &deviceId);
    void connectionStateChanged(bool platformOnline, bool bridgeOnline, bool runtimeArmed);
    void runtimeAuthorizationFinished(bool ok, const QString &message);

private:
    Q_DISABLE_COPY(PlatformGateway)
};

#endif
