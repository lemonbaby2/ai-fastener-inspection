#ifndef APPMODELS_H
#define APPMODELS_H

#include <QDateTime>
#include <QMetaType>
#include <QString>
#include <QStringList>
#include <QVector>

enum class Severity {
    Info,
    Success,
    Warning,
    Danger
};

enum class ActionPriority {
    P0,
    P1,
    P2,
    P3,
    P4,
    P5
};

enum class ActionStatus {
    Idle,
    Sending,
    Completed,
    Rejected,
    Timeout
};

struct DeviceInfo {
    QString id;
    QString name;
    QString type;
    bool online = false;
    QString controlOwner;
    QString safetySummary;
    QString bridgeAge;
    QString latency;
    double nearestObstacleMeters = 0.0;
    int jointCount = 0;
    QString endpoint;
    QString expectedMac;
    QString reportedMac;
    QString hardwareIdentity;
    bool hardwareIdentityVerified = false;
    QString jetsonIp;
    QString expectedJetsonIp;
    QString jetsonIdentity;
    bool jetsonIdentityVerified = true;
    bool identityVerified = false;
    double bridgeFrequencyHz = 0.0;
    double jointAgeMs = -1.0;
    bool softEstop = false;
    bool obstacleStop = false;
    bool hardStop = false;
};

struct DeviceEndpoint {
    QString deviceId;
    QString name;
    QString baseUrl;
    bool enabled = true;
};

struct CameraInfo {
    QString id;
    QString name;
    bool online = false;
    QString protocol;
    QString resolution;
    int frameSeq = 0;
    int latencyMs = 0;
    QString status;
    bool live = false;
    bool cached = false;
    bool stale = false;
    double fps = 0.0;
    double unchangedSeconds = 0.0;
    QString transport;
    QString source;
    QString error;
};

struct CourseInfo {
    QString name;
    QString track;
    QString className;
    QString week;
    QString progress;
    QString owner;
};

struct TaskInfo {
    QString id;
    QString name;
    QString className;
    QString assignee;
    QString status;
    QString grantState;
    QString deviceId;
};

struct AuditEntry {
    QString time;
    QString actor;
    QString category;
    QString summary;
    Severity severity = Severity::Info;
    QDateTime timestamp;
};

struct UserInfo {
    QString name;
    QString role;
    QString className;
    QString state;
    QString lastSeen;
};

struct MetricItem {
    QString name;
    QString value;
    QString state;
    Severity severity = Severity::Info;
};

struct ServiceStatus {
    QString name;
    QString endpoint;
    QString status;
    QString latency;
};

struct CommandInfo {
    QString id;
    QString phrase;
    QString action;
    QString state;
};

struct DetectionInfo {
    QString label;
    double confidence = 0.0;
    QString cameraId;
    QString box;
};

struct SettingItem {
    QString key;
    QString value;
    QString scope;
};

struct ActionFeedback {
    QString requestId;
    QString label;
    QString functionName;
    ActionStatus status = ActionStatus::Idle;
    ActionPriority priority = ActionPriority::P3;
    QString message;
    QString rejectReason;
    int elapsedMs = 0;
    QDateTime timestamp;
};

Q_DECLARE_METATYPE(ActionFeedback)
Q_DECLARE_METATYPE(AuditEntry)

QString severityText(Severity severity);
QString actionStatusText(ActionStatus status);
QString actionPriorityText(ActionPriority priority);

#endif
