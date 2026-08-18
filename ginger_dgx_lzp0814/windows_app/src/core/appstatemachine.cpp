#include "appstatemachine.h"

QString appRunStateText(AppRunState state)
{
    switch (state) {
    case AppRunState::Starting:
        return QStringLiteral("启动中");
    case AppRunState::Offline:
        return QStringLiteral("离线");
    case AppRunState::Observing:
        return QStringLiteral("观察态");
    case AppRunState::Controlling:
        return QStringLiteral("控制态");
    case AppRunState::Capturing:
        return QStringLiteral("采集态");
    case AppRunState::EmergencyStopped:
        return QStringLiteral("急停态");
    case AppRunState::Error:
        return QStringLiteral("错误态");
    }
    return QStringLiteral("未知");
}

QString controlModeText(ControlMode mode)
{
    switch (mode) {
    case ControlMode::None:
        return QStringLiteral("无控制会话");
    case ControlMode::Teacher:
        return QStringLiteral("教师控制");
    case ControlMode::StudentGrant:
        return QStringLiteral("学生授权窗口");
    case ControlMode::DeveloperDebug:
        return QStringLiteral("开发者调试控制");
    }
    return QStringLiteral("未知控制模式");
}

AppStateMachine::AppStateMachine(QObject *parent)
    : QObject(parent)
    , m_state(AppRunState::Starting)
    , m_controlMode(ControlMode::None)
{
}

AppRunState AppStateMachine::state() const
{
    return m_state;
}

ControlMode AppStateMachine::controlMode() const
{
    return m_controlMode;
}

bool AppStateMachine::transitionTo(AppRunState nextState)
{
    if (!canTransitionTo(nextState)) {
        return false;
    }

    const ControlMode nextMode = nextState == AppRunState::Controlling ? m_controlMode : ControlMode::None;
    setState(nextState, nextMode);
    return true;
}

bool AppStateMachine::startControl(ControlMode mode)
{
    if (mode == ControlMode::None || m_state == AppRunState::EmergencyStopped || m_state == AppRunState::Error) {
        return false;
    }

    if (m_state != AppRunState::Observing && m_state != AppRunState::Starting) {
        return false;
    }

    setState(AppRunState::Controlling, mode);
    return true;
}

bool AppStateMachine::stopControl()
{
    if (m_state != AppRunState::Controlling) {
        return false;
    }

    setState(AppRunState::Observing, ControlMode::None);
    return true;
}

bool AppStateMachine::startCapture()
{
    if (m_state == AppRunState::EmergencyStopped || m_state == AppRunState::Error || m_state == AppRunState::Offline) {
        return false;
    }

    setState(AppRunState::Capturing, m_controlMode);
    return true;
}

bool AppStateMachine::stopCapture()
{
    if (m_state != AppRunState::Capturing) {
        return false;
    }

    setState(m_controlMode == ControlMode::None ? AppRunState::Observing : AppRunState::Controlling, m_controlMode);
    return true;
}

bool AppStateMachine::triggerEmergencyStop()
{
    setState(AppRunState::EmergencyStopped, ControlMode::None);
    return true;
}

bool AppStateMachine::resetEmergencyStop()
{
    if (m_state != AppRunState::EmergencyStopped) {
        return false;
    }

    setState(AppRunState::Observing, ControlMode::None);
    return true;
}

bool AppStateMachine::setError(const QString &message)
{
    m_lastError = message;
    emit errorChanged(m_lastError);
    setState(AppRunState::Error, ControlMode::None);
    return true;
}

QString AppStateMachine::lastError() const
{
    return m_lastError;
}

bool AppStateMachine::canTransitionTo(AppRunState nextState) const
{
    if (m_state == AppRunState::EmergencyStopped && nextState != AppRunState::Observing) {
        return false;
    }

    if (m_state == AppRunState::Error && nextState != AppRunState::Starting && nextState != AppRunState::Offline) {
        return false;
    }

    if (nextState == AppRunState::Controlling && m_controlMode == ControlMode::None) {
        return false;
    }

    return true;
}

void AppStateMachine::setState(AppRunState nextState, ControlMode nextMode)
{
    if (m_state == nextState && m_controlMode == nextMode) {
        return;
    }

    m_state = nextState;
    m_controlMode = nextMode;
    emit stateChanged(m_state, m_controlMode);
}
