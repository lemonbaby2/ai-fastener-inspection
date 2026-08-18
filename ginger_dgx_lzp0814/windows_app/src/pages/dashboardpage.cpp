#include "dashboardpage.h"

#include <QGridLayout>
#include <QGroupBox>
#include <QHBoxLayout>
#include <QLabel>
#include <QTableWidget>
#include <QVBoxLayout>

#include "services/platformgateway.h"
#include "ui/uifactory.h"

DashboardPage::DashboardPage(const PageContext &context, QWidget *parent)
    : BasePage(QStringLiteral("dashboard"), QStringLiteral("工作台"), context, parent)
{
    auto *root = new QVBoxLayout(this);
    root->setContentsMargins(24, 20, 24, 20);
    root->setSpacing(16);
    root->addWidget(UiFactory::pageTitle(QStringLiteral("工作台"), QStringLiteral("教学运营、控制授权、设备安全和最近审计总览"), this));

    auto *metrics = new QGridLayout();
    metrics->setSpacing(12);
    metrics->addWidget(UiFactory::metricTile(QStringLiteral("今日课程"), QStringLiteral("W01"), QStringLiteral("设备基线、App 与安全规范"), Severity::Info, this), 0, 0);
    metrics->addWidget(UiFactory::metricTile(QStringLiteral("课堂闭环"), QStringLiteral("5 步"), QStringLiteral("签到/测验/实操/回传/验收"), Severity::Success, this), 0, 1);
    metrics->addWidget(UiFactory::metricTile(QStringLiteral("设备池"), QStringLiteral("1 / 6"), QStringLiteral("状态以 DGX 实时表为准"), Severity::Info, this), 0, 2);
    metrics->addWidget(UiFactory::metricTile(QStringLiteral("安全策略"), QStringLiteral("双重授权"), QStringLiteral("App 会话 + DGX Safety Gate"), Severity::Warning, this), 0, 3);
    root->addLayout(metrics);

    auto *tables = new QHBoxLayout();
    tables->setSpacing(16);

    auto *devicePanel = UiFactory::panel(QStringLiteral("设备在线状态"), this);
    auto *deviceLayout = new QVBoxLayout(devicePanel);
    deviceLayout->setContentsMargins(14, 22, 14, 14);
    m_deviceTable = UiFactory::table({QStringLiteral("设备"), QStringLiteral("状态"), QStringLiteral("安全门"), QStringLiteral("延迟")}, devicePanel);
    deviceLayout->addWidget(m_deviceTable);
    tables->addWidget(devicePanel, 1);

    auto *taskPanel = UiFactory::panel(QStringLiteral("当前实训任务"), this);
    auto *taskLayout = new QVBoxLayout(taskPanel);
    taskLayout->setContentsMargins(14, 22, 14, 14);
    m_taskTable = UiFactory::table({QStringLiteral("任务"), QStringLiteral("班级"), QStringLiteral("状态"), QStringLiteral("授权")}, taskPanel);
    taskLayout->addWidget(m_taskTable);
    tables->addWidget(taskPanel, 1);
    root->addLayout(tables, 1);

    auto *auditPanel = UiFactory::panel(QStringLiteral("最近控制 / 采集 / 安全拒绝"), this);
    auto *auditLayout = new QVBoxLayout(auditPanel);
    auditLayout->setContentsMargins(14, 22, 14, 14);
    m_auditTable = UiFactory::table({QStringLiteral("时间"), QStringLiteral("操作者"), QStringLiteral("类别"), QStringLiteral("摘要")}, auditPanel);
    auditLayout->addWidget(m_auditTable);
    root->addWidget(auditPanel, 1);

    connect(context.gateway, &PlatformGateway::devicesUpdated, this, [this]() {
        if (isMounted()) {
            refresh();
        }
    });
    connect(context.gateway, &PlatformGateway::auditGenerated, this, [this]() {
        if (isMounted()) {
            refresh();
        }
    });
}

void DashboardPage::mount()
{
    BasePage::mount();
    refresh();
}

void DashboardPage::refresh()
{
    QVector<QStringList> deviceRows;
    for (const auto &device : ctx().gateway->devices()) {
        deviceRows.push_back({device.name,
                              device.online ? QStringLiteral("在线") : QStringLiteral("离线"),
                              device.safetySummary,
                              device.latency});
    }
    UiFactory::setRows(m_deviceTable, deviceRows);

    QVector<QStringList> taskRows;
    for (const auto &task : ctx().gateway->tasks()) {
        taskRows.push_back({task.name, task.className, task.status, task.grantState});
    }
    UiFactory::setRows(m_taskTable, taskRows);

    QVector<QStringList> auditRows;
    for (const auto &entry : ctx().gateway->audits()) {
        auditRows.push_back({entry.time, entry.actor, entry.category, entry.summary});
    }
    UiFactory::setRows(m_auditTable, auditRows);
}
