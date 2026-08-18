#include "developerpage.h"

#include <QGroupBox>
#include <QHBoxLayout>
#include <QLabel>
#include <QPushButton>
#include <QTableWidget>
#include <QVBoxLayout>

#include "core/appstatemachine.h"
#include "services/actionclient.h"
#include "services/platformgateway.h"
#include "ui/uifactory.h"

DeveloperPage::DeveloperPage(const PageContext &context, QWidget *parent)
    : BasePage(QStringLiteral("developer"), QStringLiteral("开发者中心"), context, parent)
{
    auto *root = new QVBoxLayout(this);
    root->setContentsMargins(24, 20, 24, 20);
    root->setSpacing(16);
    root->addWidget(UiFactory::pageTitle(QStringLiteral("开发者中心"), QStringLiteral("只读诊断、服务拓扑、队列状态和开发者调试控制模式"), this));

    auto *top = new QHBoxLayout();
    top->setSpacing(16);
    top->addWidget(UiFactory::metricTile(QStringLiteral("平台入口"), ctx().gateway->platformEndpoint(), QStringLiteral("DGX 统一入口"), Severity::Info, this), 1);
    top->addWidget(UiFactory::metricTile(QStringLiteral("当前设备"), ctx().gateway->activeDeviceId(), QStringLiteral("Ginger 默认 profile"), Severity::Success, this), 1);
    top->addWidget(UiFactory::metricTile(QStringLiteral("权限边界"), QStringLiteral("只读诊断"), QStringLiteral("不提供 DB/shell/重启/部署"), Severity::Warning, this), 1);
    root->addLayout(top);

    auto *debugPanel = UiFactory::panel(QStringLiteral("开发者调试控制模式"), this);
    auto *debugLayout = new QHBoxLayout(debugPanel);
    debugLayout->setContentsMargins(14, 22, 14, 14);
    m_debugModeLabel = UiFactory::statusPill(QStringLiteral("未开启"), Severity::Info, debugPanel);
    auto *startDebug = UiFactory::button(QStringLiteral("开启调试控制"), QStringLiteral("primary"), debugPanel);
    auto *stopDebug = UiFactory::button(QStringLiteral("关闭调试控制"), QStringLiteral("ghost"), debugPanel);
    debugLayout->addWidget(m_debugModeLabel);
    debugLayout->addWidget(startDebug);
    debugLayout->addWidget(stopDebug);
    debugLayout->addStretch();
    root->addWidget(debugPanel);

    connect(startDebug, &QPushButton::clicked, this, [this]() {
        if (ctx().stateMachine->startControl(ControlMode::DeveloperDebug)) {
            m_debugModeLabel->setText(QStringLiteral("已开启 / 不绕过 safety gate"));
            ctx().actionClient->submitAction(QStringLiteral("开启调试控制"), QStringLiteral("debug_control_start"), ActionPriority::P2);
        }
    });
    connect(stopDebug, &QPushButton::clicked, this, [this]() {
        if (ctx().stateMachine->stopControl()) {
            m_debugModeLabel->setText(QStringLiteral("未开启"));
            ctx().actionClient->submitAction(QStringLiteral("关闭调试控制"), QStringLiteral("debug_control_end"), ActionPriority::P2);
        }
    });

    auto *tables = new QHBoxLayout();
    tables->setSpacing(16);
    auto *metricsPanel = UiFactory::panel(QStringLiteral("线程 / 流量 / 视频指标"), this);
    auto *metricsLayout = new QVBoxLayout(metricsPanel);
    metricsLayout->setContentsMargins(14, 22, 14, 14);
    m_metricsTable = UiFactory::table({QStringLiteral("指标"), QStringLiteral("值"), QStringLiteral("状态"), QStringLiteral("级别")}, metricsPanel);
    metricsLayout->addWidget(m_metricsTable);
    tables->addWidget(metricsPanel, 1);

    auto *servicesPanel = UiFactory::panel(QStringLiteral("服务拓扑"), this);
    auto *servicesLayout = new QVBoxLayout(servicesPanel);
    servicesLayout->setContentsMargins(14, 22, 14, 14);
    m_servicesTable = UiFactory::table({QStringLiteral("服务"), QStringLiteral("端点"), QStringLiteral("状态"), QStringLiteral("延迟")}, servicesPanel);
    servicesLayout->addWidget(m_servicesTable);
    tables->addWidget(servicesPanel, 1);
    root->addLayout(tables, 1);

    connect(context.gateway, &PlatformGateway::ticked, this, [this]() {
        if (isMounted()) {
            refresh();
        }
    });
}

void DeveloperPage::mount()
{
    BasePage::mount();
    refresh();
}

void DeveloperPage::refresh()
{
    QVector<QStringList> metrics;
    for (const auto &item : ctx().gateway->developerMetrics()) {
        metrics.push_back({item.name, item.value, item.state, severityText(item.severity)});
    }
    UiFactory::setRows(m_metricsTable, metrics);

    QVector<QStringList> services;
    for (const auto &service : ctx().gateway->services()) {
        services.push_back({service.name, service.endpoint, service.status, service.latency});
    }
    UiFactory::setRows(m_servicesTable, services);
}
