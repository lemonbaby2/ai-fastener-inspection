#ifndef APPSTATEMACHINE_H
#define APPSTATEMACHINE_H

#include <QObject>

enum class AppRunState {
    Starting,
    Offline,
    Observing,
    Controlling,
    Capturing,
    EmergencyStopped,
    Error
};

enum class ControlMode {
    None,
    Teacher,
    StudentGrant,
    DeveloperDebug
};

QString appRunStateText(AppRunState state);
QString controlModeText(ControlMode mode);

class AppStateMachine : public QObject {
    Q_OBJECT

public:
    explicit AppStateMachine(QObject *parent = nullptr);

    AppRunState state() const;
    ControlMode controlMode() const;

    bool transitionTo(AppRunState nextState);
    bool startControl(ControlMode mode);
    bool stopControl();
    bool startCapture();
    bool stopCapture();
    bool triggerEmergencyStop();
    bool resetEmergencyStop();
    bool setError(const QString &message);

    QString lastError() const;

signals:
    void stateChanged(AppRunState state, ControlMode mode);
    void errorChanged(const QString &message);

private:
    bool canTransitionTo(AppRunState nextState) const;
    void setState(AppRunState nextState, ControlMode nextMode);

    AppRunState m_state;
    ControlMode m_controlMode;
    QString m_lastError;
};

#endif
