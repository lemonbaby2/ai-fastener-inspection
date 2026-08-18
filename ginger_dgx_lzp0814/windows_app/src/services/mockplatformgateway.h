#ifndef MOCKPLATFORMGATEWAY_H
#define MOCKPLATFORMGATEWAY_H

#include <QTimer>

#include "services/platformgateway.h"

class MockPlatformGateway : public PlatformGateway {
    Q_OBJECT

public:
    explicit MockPlatformGateway(QObject *parent = nullptr);

    void start() override;
    int uptimeSeconds() const override;

    QString currentUserName() const override;
    QString currentRole() const override;
    QString activeDeviceId() const override;
    void setActiveDeviceId(const QString &deviceId) override;
    QString platformEndpoint() const override;
    bool platformOnline() const override { return true; }
    bool bridgeOnline() const override { return true; }
    bool runtimeArmed() const override { return false; }
    QString gatewayMode() const override { return QStringLiteral("教学演示"); }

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

private slots:
    void tick();

private:
    int m_tick = 0;
    QString m_activeDeviceId = QStringLiteral("ginger_01");
    QTimer m_timer;
};

#endif
