#include "controlgrantmodel.h"

#include <QMetaType>

ControlGrantModel::ControlGrantModel(QObject *parent)
    : QObject(parent)
{
    qRegisterMetaType<ControlGrant>("ControlGrant");
}

bool ControlGrantModel::hasActiveGrant() const
{
    return m_grant.active;
}

ControlGrant ControlGrantModel::activeGrant() const
{
    return m_grant;
}

void ControlGrantModel::activateStudentGrant(const QString &taskId,
                                             const QString &assignee,
                                             const QString &deviceId,
                                             int remainingMinutes,
                                             const QString &grantedBy)
{
    m_grant.active = true;
    m_grant.taskId = taskId;
    m_grant.assignee = assignee;
    m_grant.deviceId = deviceId;
    m_grant.grantedBy = grantedBy;
    m_grant.remainingText = remainingMinutes > 0
                                ? QStringLiteral("%1 min").arg(remainingMinutes)
                                : QStringLiteral("本次使用期间");
    m_grant.summary = QStringLiteral("学生授权: %1 -> %2 / %3")
                          .arg(assignee, deviceId, m_grant.remainingText);
    emit grantChanged(m_grant);
}

void ControlGrantModel::endGrant()
{
    m_grant = {};
    m_grant.summary = QStringLiteral("未授权");
    emit grantChanged(m_grant);
}
