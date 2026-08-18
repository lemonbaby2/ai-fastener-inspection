#include "chassisjointpage.h"

#include <QHBoxLayout>
#include <QHeaderView>
#include <QGroupBox>
#include <QLabel>
#include <QPushButton>
#include <QTableWidget>
#include <QVBoxLayout>

#include "services/platformgateway.h"
#include "services/actionclient.h"
#include "ui/uifactory.h"

ChassisJointPage::ChassisJointPage(const PageContext &context, QWidget *parent)
    : BasePage(QStringLiteral("chassis_joint"), QStringLiteral("底盘与关节"), context, parent)
{
    auto *root = new QVBoxLayout(this);
    root->setContentsMargins(26, 20, 26, 22);
    root->setSpacing(12);
    root->addWidget(UiFactory::pageTitle(
        QStringLiteral("底盘与关节"),
        QStringLiteral("Mercury X1 全向底盘 · /cmd_vel 实测链路 · 运动租约互斥"), this));

    m_safetyBanner = new QLabel(this);
    m_safetyBanner->setObjectName(QStringLiteral("chassisSafetyBanner"));
    m_safetyBanner->setMinimumHeight(52);
    m_safetyBanner->setWordWrap(true);
    m_safetyBanner->setAlignment(Qt::AlignVCenter | Qt::AlignLeft);
    root->addWidget(m_safetyBanner);

    auto *badgeRow = new QHBoxLayout();
    badgeRow->setSpacing(10);
    m_chassisBadge = UiFactory::statusPill(QStringLiteral("底盘: 等待"), Severity::Info, this);
    m_motionLeaseBadge = UiFactory::statusPill(QStringLiteral("运动租约: 无"), Severity::Info, this);
    m_odomBadge = UiFactory::statusPill(QStringLiteral("odom: --"), Severity::Info, this);
    badgeRow->addWidget(m_chassisBadge);
    badgeRow->addWidget(m_motionLeaseBadge);
    badgeRow->addWidget(m_odomBadge);
    badgeRow->addStretch();
    root->addLayout(badgeRow);

    auto *body = new QHBoxLayout();
    body->setSpacing(16);

    auto *controlPanel = UiFactory::panel(QStringLiteral("底盘控制（低速脉冲 · 现场已实测）"), this);
    auto *controlLayout = new QVBoxLayout(controlPanel);
    auto *grid = new QGridLayout();
    grid->setSpacing(8);
    m_forwardButton = UiFactory::button(QStringLiteral("前进 ↑"), QStringLiteral("primary"), controlPanel);
    m_backwardButton = UiFactory::button(QStringLiteral("后退 ↓"), QStringLiteral("primary"), controlPanel);
    m_leftButton = UiFactory::button(QStringLiteral("左移 ←"), QStringLiteral("primary"), controlPanel);
    m_rightButton = UiFactory::button(QStringLiteral("右移 →"), QStringLiteral("primary"), controlPanel);
    m_rotateLeftButton = UiFactory::button(QStringLiteral("左转 ⟲"), QStringLiteral("warning"), controlPanel);
    m_rotateRightButton = UiFactory::button(QStringLiteral("右转 ⟳"), QStringLiteral("warning"), controlPanel);
    m_estopButton = UiFactory::button(QStringLiteral("急停 E-STOP"), QStringLiteral("danger"), controlPanel);
    m_motionButtons = {m_forwardButton, m_backwardButton, m_leftButton, m_rightButton, m_rotateLeftButton, m_rotateRightButton};
    m_estopButton->setMinimumHeight(44);
    grid->addWidget(m_forwardButton, 0, 1);
    grid->addWidget(m_leftButton, 1, 0);
    grid->addWidget(m_backwardButton, 1, 1);
    grid->addWidget(m_rightButton, 1, 2);
    grid->addWidget(m_rotateLeftButton, 2, 0);
    grid->addWidget(m_rotateRightButton, 2, 2);
    grid->addWidget(m_estopButton, 3, 0, 1, 3);
    controlLayout->addLayout(grid);

    m_actionResult = UiFactory::mutedLabel(QStringLiteral("未执行动作"), controlPanel);
    m_actionResult->setWordWrap(true);
    controlLayout->addWidget(m_actionResult);
    controlLayout->addStretch();
    body->addWidget(controlPanel, 1);

    auto *chassisPanel = UiFactory::panel(QStringLiteral("底盘与传感器"), this);
    auto *chassisLayout = new QVBoxLayout(chassisPanel);
    m_chassisTable = UiFactory::table(
        {QStringLiteral("指标"), QStringLiteral("当前值"), QStringLiteral("状态")}, chassisPanel);
    m_chassisTable->setMinimumHeight(150);
    chassisLayout->addWidget(m_chassisTable);

    m_jointTable = UiFactory::table(
        {QStringLiteral("关节"), QStringLiteral("角度 (rad)"), QStringLiteral("状态")}, chassisPanel);
    m_jointTable->setMinimumHeight(140);
    chassisLayout->addWidget(m_jointTable);

    m_motionLogTable = UiFactory::table(
        {QStringLiteral("时间"), QStringLiteral("动作"), QStringLiteral("结果")}, chassisPanel);
    m_motionLogTable->setMinimumHeight(120);
    chassisLayout->addWidget(m_motionLogTable);
    chassisLayout->addStretch();
    body->addWidget(chassisPanel, 2);

    root->addLayout(body, 1);

    connect(m_forwardButton, &QPushButton::clicked, this, [this]() { sendPulse(QStringLiteral("forward"), QStringLiteral("normal")); });
    connect(m_backwardButton, &QPushButton::clicked, this, [this]() { sendPulse(QStringLiteral("backward"), QStringLiteral("slow")); });
    connect(m_leftButton, &QPushButton::clicked, this, [this]() { sendPulse(QStringLiteral("left"), QStringLiteral("slow")); });
    connect(m_rightButton, &QPushButton::clicked, this, [this]() { sendPulse(QStringLiteral("right"), QStringLiteral("slow")); });
    connect(m_rotateLeftButton, &QPushButton::clicked, this, [this]() { sendPulse(QStringLiteral("rotate-left"), QStringLiteral("normal")); });
    connect(m_rotateRightButton, &QPushButton::clicked, this, [this]() { sendPulse(QStringLiteral("rotate-right"), QStringLiteral("normal")); });
    connect(m_estopButton, &QPushButton::clicked, this, &ChassisJointPage::sendEstop);
    connect(context.actionClient, &ActionClient::feedbackAdded, this, [this](const ActionFeedback &feedback) {
        if (!isMounted() || (feedback.functionName != QStringLiteral("manual_pulse")
                             && feedback.functionName != QStringLiteral("emergency_stop"))) {
            return;
        }
        const bool completed = feedback.status == ActionStatus::Completed;
        const bool failed = feedback.status == ActionStatus::Rejected || feedback.status == ActionStatus::Timeout;
        if (feedback.status == ActionStatus::Sending) {
            m_actionResult->setText(QStringLiteral("%1：发送中…").arg(feedback.label));
            return;
        }
        m_actionResult->setText(completed
                                    ? QStringLiteral("%1：DGX 已确认转发至机器人（%2 ms）").arg(feedback.label).arg(feedback.elapsedMs)
                                    : QStringLiteral("%1：未执行：%2").arg(feedback.label, feedback.message));
        if (!completed && !failed) return;
        m_motionLogTable->insertRow(0);
        m_motionLogTable->setItem(0, 0, new QTableWidgetItem(QStringLiteral("刚刚")));
        m_motionLogTable->setItem(0, 1, new QTableWidgetItem(feedback.label));
        m_motionLogTable->setItem(0, 2, new QTableWidgetItem(completed ? QStringLiteral("已转发") : QStringLiteral("拒绝")));
        while (m_motionLogTable->rowCount() > 10) {
            m_motionLogTable->removeRow(m_motionLogTable->rowCount() - 1);
        }
    });
}

void ChassisJointPage::mount()
{
    BasePage::mount();
    refresh();
}

void ChassisJointPage::unmount()
{
    BasePage::unmount();
}

void ChassisJointPage::refresh()
{
    refreshChassis();
    refreshJoints();
}

void ChassisJointPage::refreshChassis()
{
    const auto devices = ctx().gateway ? ctx().gateway->devices() : QVector<DeviceInfo>{};
    DeviceInfo primary;
    const QString activeId = ctx().gateway ? ctx().gateway->activeDeviceId() : QString();
    if (!devices.isEmpty()) {
        primary = devices.first();
        for (const auto &device : devices) {
            if (device.id == activeId) {
                primary = device;
                break;
            }
        }
    } else {
        primary.id = activeId.isEmpty() ? QStringLiteral("robot_01") : activeId;
        primary.online = false;
        primary.endpoint = ctx().gateway ? ctx().gateway->endpointForDevice(primary.id) : QString();
    }
    const bool online = primary.online && ctx().gateway && ctx().gateway->bridgeOnline();
    QString motionReason;
    const bool controlsEnabled = motionAllowed(&motionReason);
    for (auto *button : m_motionButtons) {
        button->setEnabled(controlsEnabled);
    }

    setPill(m_chassisBadge,
            online ? QStringLiteral("底盘: Mercury X1 在线") : QStringLiteral("底盘: 待命（未探测）"),
            online ? Severity::Success : Severity::Info);

    const QString leaseId = ctx().gateway ? ctx().gateway->motionLeaseDeviceId() : QString();
    setPill(m_motionLeaseBadge,
            leaseId.isEmpty() ? QStringLiteral("运动租约: 无（已释放）") : QStringLiteral("运动租约: %1").arg(leaseId),
            leaseId.isEmpty() ? Severity::Success : Severity::Warning);

    const QString odomText = primary.online
                                 ? QStringLiteral("odom: 在线 · %1").arg(primary.latency)
                                 : QStringLiteral("odom: 等待状态桥");
    setPill(m_odomBadge, odomText, online ? Severity::Success : Severity::Info);

    const QString safety = controlsEnabled
                               ? QStringLiteral("动作已满足运行时授权、设备身份验证和状态桥在线门槛；DGX 仍会校验近障与运动租约。")
                               : QStringLiteral("底盘动作锁定：%1。急停仍可用。").arg(motionReason);
    m_safetyBanner->setText(safety);

    UiFactory::setRows(m_chassisTable, {
        {QStringLiteral("底盘型号"), QStringLiteral("SLAMTEC Mercury X1"), online ? QStringLiteral("在线") : QStringLiteral("--")},
        {QStringLiteral("运动模式"), QStringLiteral("全向轮 (linear.x/y + angular.z)"), QStringLiteral("--")},
        {QStringLiteral("cmd_vel 链路"), QStringLiteral("/cmd_vel_nav → smoother → /cmd_vel → x1_chassis_controller"), online ? QStringLiteral("接通") : QStringLiteral("--")},
        {QStringLiteral("最近障碍"), QStringLiteral("%1 m").arg(primary.nearestObstacleMeters, 0, 'f', 2), QStringLiteral("雷达实时")},
        {QStringLiteral("关节回读"), QStringLiteral("%1 个").arg(primary.jointCount), online ? QStringLiteral("在线") : QStringLiteral("--")},
    });
}

void ChassisJointPage::refreshJoints()
{
    const QVector<QStringList> joints = ctx().gateway ? ctx().gateway->jointRows() : QVector<QStringList>{};
    if (joints.isEmpty()) {
        UiFactory::setRows(m_jointTable, {
            {QStringLiteral("neck_yaw"), QStringLiteral("--"), QStringLiteral("本机无上半身节点")},
            {QStringLiteral("arm_*"), QStringLiteral("--"), QStringLiteral("本机无上半身节点")},
            {QStringLiteral("hand_*"), QStringLiteral("--"), QStringLiteral("本机无上半身节点")},
        });
    } else {
        UiFactory::setRows(m_jointTable, joints);
    }
}

void ChassisJointPage::sendPulse(const QString &direction, const QString &speed)
{
    QString reason;
    if (!motionAllowed(&reason)) {
        setPill(m_chassisBadge, QStringLiteral("底盘: 前端门槛拦截"), Severity::Danger);
        m_actionResult->setText(QStringLiteral("动作未发送：%1。").arg(reason));
        return;
    }
    QString normalizedDirection = direction;
    normalizedDirection.replace(QLatin1Char('-'), QLatin1Char('_'));
    const double velocity = speed == QStringLiteral("slow") ? 0.09 : speed == QStringLiteral("fast") ? 0.28 : 0.16;
    ctx().actionClient->submitPlatformAction(QStringLiteral("底盘 %1").arg(direction),
                                             QStringLiteral("manual_pulse"),
                                             {{QStringLiteral("direction"), normalizedDirection}, {QStringLiteral("speed"), velocity}},
                                             ActionPriority::P1,
                                             ctx().gateway->activeDeviceId());
}

bool ChassisJointPage::motionAllowed(QString *reason) const
{
    if (!ctx().gateway || !ctx().gateway->runtimeArmed()) {
        if (reason) *reason = QStringLiteral("未完成运行时授权");
        return false;
    }
    if (!ctx().gateway->bridgeOnline()) {
        if (reason) *reason = QStringLiteral("状态桥离线");
        return false;
    }
    const QString activeId = ctx().gateway->activeDeviceId();
    for (const auto &device : ctx().gateway->devices()) {
        if (device.id == activeId && device.identityVerified) return true;
    }
    if (reason) *reason = QStringLiteral("当前设备身份未验证");
    return false;
}

void ChassisJointPage::sendEstop()
{
    ctx().actionClient->emergencyStop(ctx().gateway ? ctx().gateway->activeDeviceId() : QStringLiteral("robot_01"));
}
