#include "mainwindow.h"

#include <algorithm>

#include <QButtonGroup>
#include <QDateTime>
#include <QFrame>
#include <QHBoxLayout>
#include <QLabel>
#include <QMessageBox>
#include <QPushButton>
#include <QJsonArray>
#include <QJsonDocument>
#include <QJsonObject>
#include <QSettings>
#include <QStackedWidget>
#include <QVBoxLayout>

#include "core/workerpool.h"
#include "pages/auditpage.h"
#include "pages/authpage.h"
#include "pages/basepage.h"
#include "pages/classespage.h"
#include "pages/dashboardpage.h"
#include "pages/developerpage.h"
#include "pages/devicecontrolpage.h"
#include "pages/modelspage.h"
#include "pages/settingspage.h"
#include "pages/secondaryprogrammingpage.h"
#include "pages/speechtextpage.h"
#include "pages/chassisjointpage.h"
#include "pages/taskspage.h"
#include "pages/userspage.h"
#include "pages/visiondatapage.h"
#include "services/actionclient.h"
#include "services/auditclient.h"
#include "services/httpplatformgateway.h"
#include "services/mockplatformgateway.h"
#include "services/platformgateway.h"
#include "services/sessionclient.h"
#include "state/controlgrantmodel.h"
#include "ui/uifactory.h"

namespace {

QVector<DeviceEndpoint> configuredDeviceEndpoints(const QString &defaultEndpoint)
{
    const QString jetsonEndpoint = QStringLiteral("http://192.168.1.203:8877");
    QSettings settings;
    const QByteArray saved = settings.value(QStringLiteral("platform/endpoints")).toByteArray();
    const QByteArray environmentOverride = qgetenv("GINGER_DGX_ENDPOINTS");
    const QString envValue = environmentOverride.isEmpty()
                                 ? QString::fromUtf8(saved)
                                 : QString::fromUtf8(environmentOverride);
    QVector<DeviceEndpoint> endpoints;
    if (envValue.isEmpty()) {
        endpoints.push_back({QStringLiteral("robot_01"), QStringLiteral("ginger-01"), defaultEndpoint, true});
        endpoints.push_back({QStringLiteral("robot_02"), QStringLiteral("ginger-02"), jetsonEndpoint, true});
        endpoints.push_back({QStringLiteral("robot_03"), QStringLiteral("ginger-03"), defaultEndpoint, false});
        endpoints.push_back({QStringLiteral("robot_04"), QStringLiteral("patrol-01"), defaultEndpoint, false});
        endpoints.push_back({QStringLiteral("robot_05"), QStringLiteral("patrol-02"), defaultEndpoint, false});
        endpoints.push_back({QStringLiteral("robot_06"), QStringLiteral("patrol-03"), defaultEndpoint, false});
        return endpoints;
    }
    const auto document = QJsonDocument::fromJson(envValue.toUtf8());
    if (!document.isArray()) {
        return endpoints;
    }
    const auto array = document.array();
    const bool migrateSavedTopology = environmentOverride.isEmpty()
                                       && settings.value(QStringLiteral("platform/topologyVersion"), 0).toInt() < 3;
    for (const auto &value : array) {
        const auto item = value.toObject();
        DeviceEndpoint configured{item.value(QStringLiteral("deviceId")).toString(),
                                  item.value(QStringLiteral("name")).toString(),
                                  item.value(QStringLiteral("baseUrl")).toString(),
                                  item.value(QStringLiteral("enabled")).toBool(true)};
        if (migrateSavedTopology
            && configured.deviceId == QStringLiteral("robot_02")
            && configured.baseUrl == defaultEndpoint) {
            configured.baseUrl = jetsonEndpoint;
        }
        endpoints.push_back(configured);
    }
    if (migrateSavedTopology && !endpoints.isEmpty()) {
        QJsonArray migrated;
        for (const auto &entry : endpoints) {
            migrated.append(QJsonObject{{QStringLiteral("deviceId"), entry.deviceId},
                                        {QStringLiteral("name"), entry.name},
                                        {QStringLiteral("baseUrl"), entry.baseUrl},
                                        {QStringLiteral("enabled"), entry.enabled}});
        }
        settings.setValue(QStringLiteral("platform/endpoints"),
                          QJsonDocument(migrated).toJson(QJsonDocument::Compact));
        settings.setValue(QStringLiteral("platform/topologyVersion"), 3);
    }
    return endpoints;
}

QString pillColor(Severity severity)
{
    switch (severity) {
    case Severity::Info:
        return QStringLiteral("#475569");
    case Severity::Success:
        return QStringLiteral("#188F5B");
    case Severity::Warning:
        return QStringLiteral("#B87503");
    case Severity::Danger:
        return QStringLiteral("#C83A3A");
    }
    return QStringLiteral("#475569");
}

QString pillBackground(Severity severity)
{
    switch (severity) {
    case Severity::Info:
        return QStringLiteral("#EEF2F7");
    case Severity::Success:
        return QStringLiteral("#E8F6EF");
    case Severity::Warning:
        return QStringLiteral("#FFF3D8");
    case Severity::Danger:
        return QStringLiteral("#FDECEC");
    }
    return QStringLiteral("#EEF2F7");
}

QLabel *topLabel(const QString &text, QWidget *parent)
{
    auto *label = new QLabel(text, parent);
    label->setObjectName(QStringLiteral("topStatusPill"));
    label->setAlignment(Qt::AlignCenter);
    label->setMinimumHeight(32);
    return label;
}

bool roleLoginRequired()
{
    const QByteArray explicitSetting = qgetenv("GINGER_REQUIRE_LOGIN").trimmed();
    if (!explicitSetting.isEmpty()) {
        return explicitSetting != QByteArrayLiteral("0");
    }
    return qEnvironmentVariableIntValue("GINGER_OPEN_LAB") != 1;
}

QVector<int> visibleNavigationIdsForRole(const QString &role, bool studentGrantActive)
{
    if (!roleLoginRequired()) {
        Q_UNUSED(role)
        Q_UNUSED(studentGrantActive)
        return {0, 1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 11, 12};
    }
    if (role == QStringLiteral("developer")) {
        return {0, 1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 11, 12};
    }
    if (role == QStringLiteral("teacher")) {
        return {0, 1, 2, 3, 4, 5, 6, 7, 8, 11, 12};
    }
    if (role == QStringLiteral("admin")) {
        return {0, 1, 2, 3, 5, 6, 7, 8, 10, 11, 12};
    }
    if (role == QStringLiteral("student")) {
        Q_UNUSED(studentGrantActive)
        return {0, 1, 2, 3, 4, 5, 6, 11, 12};
    }
    return {0};
}

QString controlBoundaryTextForRole(const QString &role)
{
    if (!roleLoginRequired()) {
        Q_UNUSED(role)
        return QStringLiteral("OPEN LAB: LEARNING + CAMERA + API");
    }
    if (role == QStringLiteral("developer")) {
        return QStringLiteral("CONTROL CAPABILITY: DEBUG + FULL");
    }
    if (role == QStringLiteral("teacher")) {
        return QStringLiteral("CONTROL CAPABILITY: TEACHER GRANT");
    }
    if (role == QStringLiteral("admin")) {
        return QStringLiteral("CONTROL LOCK: READ ONLY");
    }
    if (role == QStringLiteral("student")) {
        return QStringLiteral("CONTROL LOCK: TASK GRANT REQUIRED");
    }
    return QStringLiteral("CONTROL LOCK: PENDING APPROVAL");
}

PlatformGateway *createGateway(QObject *parent)
{
    if (qEnvironmentVariableIntValue("GINGER_APP_MOCK") == 1) {
        return new MockPlatformGateway(parent);
    }
    QSettings settings;
    const QString savedEndpoint = settings.value(QStringLiteral("platform/endpoint"),
                                                   QStringLiteral("http://192.168.1.217:8877")).toString();
    const QString endpoint = qEnvironmentVariable("GINGER_DGX_ENDPOINT", savedEndpoint);
    auto *gateway = new HttpPlatformGateway(endpoint, parent);
    const QVector<DeviceEndpoint> endpoints = configuredDeviceEndpoints(endpoint);
    if (!endpoints.isEmpty()) {
        gateway->setDeviceEndpoints(endpoints);
    }
    return gateway;
}

} // namespace

MainWindow::MainWindow(QWidget *parent)
    : QMainWindow(parent)
    , m_stateMachine(new AppStateMachine(this))
    , m_workerPool(new WorkerPool(this))
    , m_gateway(createGateway(this))
    , m_actionClient(new ActionClient(m_workerPool, this))
    , m_sessionClient(new SessionClient(this))
    , m_auditClient(new AuditClient(this))
    , m_grantModel(new ControlGrantModel(this))
{
    setWindowTitle(QStringLiteral("Ginger Lab V10 · 六设备智能机器人教学平台 · DGX / Jetson"));
    setMinimumSize(1180, 740);
    resize(1560, 940);

    m_actionClient->setPlatformEndpoint(m_gateway->platformEndpoint());
    m_actionClient->setDeviceEndpoints(m_gateway->deviceEndpoints());
    m_sessionClient->setPlatformEndpoint(QUrl(m_gateway->platformEndpoint()));
    m_actionClient->setNetworkExecutionEnabled(m_gateway->gatewayMode() == QStringLiteral("DGX 实时"));

    setupUi();

    connect(m_stateMachine, &AppStateMachine::stateChanged, this, &MainWindow::updateRunState);
    connect(m_stateMachine, &AppStateMachine::stateChanged, this, [this](AppRunState state, ControlMode mode) {
        m_actionClient->setControlAuthorized(state == AppRunState::Controlling && mode != ControlMode::None);
    });
    connect(m_gateway, &PlatformGateway::platformReady, this, [this]() {
        m_stateMachine->transitionTo(AppRunState::Observing);
    });
    connect(m_gateway, &PlatformGateway::ticked, this, &MainWindow::updateTelemetry);
    connect(m_gateway, &PlatformGateway::activeDeviceChanged, this, [this](const QString &) {
        refreshActiveDeviceShell();
    });
    connect(m_actionClient, &ActionClient::feedbackAdded, this, &MainWindow::showActionFeedback);
    connect(m_grantModel, &ControlGrantModel::grantChanged, this, [this]() {
        refreshGrantShell();
    });
    connect(m_gateway, &PlatformGateway::connectionStateChanged, this, [this](bool online, bool bridge, bool armed) {
        Q_UNUSED(bridge)
        Q_UNUSED(armed)
        if (!online) {
            m_stateMachine->transitionTo(AppRunState::Offline);
        } else if (m_stateMachine->state() == AppRunState::Offline || m_stateMachine->state() == AppRunState::Starting) {
            m_stateMachine->transitionTo(AppRunState::Observing);
        }
        updateGatewayShell();
    });
    connect(m_gateway, &PlatformGateway::runtimeAuthorizationFinished, this, [this](bool ok, const QString &message) {
        if (!ok) {
            QMessageBox::warning(this, QStringLiteral("授权未完成"), message);
        } else if (m_gateway->runtimeArmed()) {
            m_stateMachine->stopControl();
        } else if (m_currentRole == QStringLiteral("teacher")) {
            m_stateMachine->startControl(ControlMode::Teacher);
        } else if (m_currentRole == QStringLiteral("developer")) {
            m_stateMachine->startControl(ControlMode::DeveloperDebug);
        } else if (m_currentRole == QStringLiteral("student") && m_grantModel->hasActiveGrant()) {
            m_stateMachine->startControl(ControlMode::StudentGrant);
        }
        updateGatewayShell();
    });
    m_auditClient->attachSessionClient(m_sessionClient);
    m_auditClient->attachActionClient(m_actionClient);
    m_auditClient->attachPlatformGateway(m_gateway);

    m_gateway->start();
    if (roleLoginRequired()) {
        enterAuthGate();
    } else {
        handleAuthenticationSucceeded(QStringLiteral("open-lab"), QStringLiteral("student"), QStringLiteral("dashboard"));
        if (m_passwordEntryButton) m_passwordEntryButton->hide();
        if (m_logoutButton) m_logoutButton->hide();
    }
}

MainWindow::~MainWindow() = default;

void MainWindow::setupUi()
{
    setStyleSheet(UiFactory::globalStyleSheet());

    m_centralWidget = new QWidget(this);
    m_centralWidget->setObjectName(QStringLiteral("appRoot"));
    setCentralWidget(m_centralWidget);

    auto *mainLayout = new QHBoxLayout(m_centralWidget);
    mainLayout->setContentsMargins(0, 0, 0, 0);
    mainLayout->setSpacing(0);

    m_sideBar = new QWidget(m_centralWidget);
    m_sideBar->setObjectName(QStringLiteral("sideBar"));
    m_sideBar->setMinimumWidth(196);
    m_sideBar->setMaximumWidth(216);
    auto *sideLayout = new QVBoxLayout(m_sideBar);
    sideLayout->setContentsMargins(12, 16, 12, 16);
    sideLayout->setSpacing(5);

    auto *brandRow = new QWidget(m_sideBar);
    auto *brandLayout = new QHBoxLayout(brandRow);
    brandLayout->setContentsMargins(0, 0, 0, 10);
    brandLayout->setSpacing(10);
    auto *brandMark = new QLabel(QStringLiteral("G"), brandRow);
    brandMark->setObjectName(QStringLiteral("brandMark"));
    brandMark->setAlignment(Qt::AlignCenter);
    brandMark->setFixedSize(38, 38);
    auto *brandTextBox = new QWidget(brandRow);
    auto *brandTextLayout = new QVBoxLayout(brandTextBox);
    brandTextLayout->setContentsMargins(0, 0, 0, 0);
    brandTextLayout->setSpacing(0);
    auto *brandText = new QLabel(QStringLiteral("GINGER"), brandTextBox);
    brandText->setObjectName(QStringLiteral("brandText"));
    auto *brandSub = new QLabel(QStringLiteral("DGX ROBOT OPS"), brandTextBox);
    brandSub->setObjectName(QStringLiteral("brandSub"));
    brandTextLayout->addWidget(brandText);
    brandTextLayout->addWidget(brandSub);
    brandLayout->addWidget(brandMark);
    brandLayout->addWidget(brandTextBox, 1);
    sideLayout->addWidget(brandRow);

    m_sideMetaLabel = new QLabel(QStringLiteral("ACTIVE DEVICE\nGINGER_01 · 未登录\nCONTROL LOCK: PENDING APPROVAL"), m_sideBar);
    m_sideMetaLabel->setObjectName(QStringLiteral("sideMeta"));
    m_sideMetaLabel->setMinimumHeight(70);
    sideLayout->addWidget(m_sideMetaLabel);
    sideLayout->addSpacing(8);

    m_navGroup = new QButtonGroup(this);
    m_navGroup->setExclusive(true);
    const QStringList navItems = {
        QStringLiteral("工作台"),
        QStringLiteral("课程班级"),
        QStringLiteral("实训任务"),
        QStringLiteral("二次编程"),
        QStringLiteral("设备控制"),
        QStringLiteral("视觉与数据"),
        QStringLiteral("模型与智能"),
        QStringLiteral("审计日志"),
        QStringLiteral("用户权限"),
        QStringLiteral("开发者中心"),
        QStringLiteral("系统设置"),
        QStringLiteral("语音与文本"),
        QStringLiteral("底盘与关节")
    };
    const QHash<int, QString> sectionLabels = {
        {0, QStringLiteral("教学空间")},
        {4, QStringLiteral("机器人实验室")},
        {7, QStringLiteral("平台管理")}
    };
    for (int i = 0; i < navItems.size(); ++i) {
        if (sectionLabels.contains(i)) {
            auto *section = new QLabel(sectionLabels.value(i), m_sideBar);
            section->setObjectName(QStringLiteral("navSectionLabel"));
            sideLayout->addWidget(section);
        }
        auto *button = new QPushButton(navItems[i], m_sideBar);
        button->setObjectName(QStringLiteral("navButton"));
        button->setCheckable(true);
        m_navGroup->addButton(button, i);
        sideLayout->addWidget(button);
    }
    sideLayout->addStretch();

    auto *sideFooter = new QLabel(QStringLiteral("DGX 实时服务 · 开放实训模式\n页面/相机/语音/二开默认可用"), m_sideBar);
    sideFooter->setObjectName(QStringLiteral("sideMeta"));
    sideFooter->setMinimumHeight(58);
    sideLayout->addWidget(sideFooter);
    connect(m_navGroup, &QButtonGroup::idClicked, this, &MainWindow::switchPage);

    auto *rightContainer = new QWidget(m_centralWidget);
    auto *rightLayout = new QVBoxLayout(rightContainer);
    rightLayout->setContentsMargins(0, 0, 0, 0);
    rightLayout->setSpacing(0);

    m_topStatusBar = new QWidget(rightContainer);
    m_topStatusBar->setObjectName(QStringLiteral("topBar"));
    m_topStatusBar->setFixedHeight(58);
    auto *topLayout = new QHBoxLayout(m_topStatusBar);
    topLayout->setContentsMargins(18, 0, 18, 0);
    topLayout->setSpacing(8);

    m_stateLabel = topLabel(QStringLiteral("启动中"), m_topStatusBar);
    m_deviceLabel = topLabel(QStringLiteral("设备: ginger_01"), m_topStatusBar);
    m_latencyLabel = topLabel(QStringLiteral("延迟: --"), m_topStatusBar);
    m_controlLabel = topLabel(QStringLiteral("无控制会话"), m_topStatusBar);
    m_activeGrantStatusLabel = topLabel(QStringLiteral("授权: 未授权"), m_topStatusBar);
    m_activeGrantStatusLabel->setObjectName(QStringLiteral("activeGrantStatusLabel"));
    m_lastActionLabel = topLabel(QStringLiteral("动作: 待操作"), m_topStatusBar);
    m_userLabel = topLabel(QStringLiteral("用户: developer"), m_topStatusBar);
    m_loginEntryButton = UiFactory::button(QStringLiteral("登录"), QStringLiteral("ghost"), m_topStatusBar);
    m_loginEntryButton->setObjectName(QStringLiteral("loginEntryButton"));
    m_passwordEntryButton = UiFactory::button(QStringLiteral("修改密码"), QStringLiteral("ghost"), m_topStatusBar);
    m_passwordEntryButton->setObjectName(QStringLiteral("passwordEntryButton"));
    m_logoutButton = UiFactory::button(QStringLiteral("退出"), QStringLiteral("ghost"), m_topStatusBar);
    m_logoutButton->setObjectName(QStringLiteral("logoutButton"));
    m_logoutButton->hide();
    m_controlSessionButton = UiFactory::button(QStringLiteral("一键解锁"), QStringLiteral("warning"), m_topStatusBar);
    m_controlSessionButton->setObjectName(QStringLiteral("controlAuthorizationButton"));
    m_controlSessionButton->setMinimumWidth(108);
    m_estopButton = UiFactory::button(QStringLiteral("急停 E-STOP"), QStringLiteral("danger"), m_topStatusBar);
    m_estopButton->setMinimumWidth(120);
    m_stateLabel->setMaximumWidth(120);
    m_deviceLabel->setMaximumWidth(170);
    m_latencyLabel->setMaximumWidth(120);
    m_activeGrantStatusLabel->setMaximumWidth(270);
    m_userLabel->setMaximumWidth(230);

    topLayout->addWidget(m_stateLabel);
    topLayout->addWidget(m_deviceLabel);
    topLayout->addWidget(m_latencyLabel);
    topLayout->addWidget(m_activeGrantStatusLabel);
    topLayout->addStretch();
    topLayout->addWidget(m_userLabel);
    topLayout->addWidget(m_passwordEntryButton);
    topLayout->addWidget(m_controlSessionButton);
    topLayout->addWidget(m_logoutButton);
    topLayout->addWidget(m_estopButton);
    m_controlLabel->hide();
    m_lastActionLabel->hide();
    m_loginEntryButton->hide();
    m_passwordEntryButton->hide();
    connect(m_estopButton, &QPushButton::clicked, this, &MainWindow::handleEmergencyStop);
    connect(m_controlSessionButton, &QPushButton::clicked, this, &MainWindow::showControlAuthorizationDialog);
    connect(m_loginEntryButton, &QPushButton::clicked, this, [this]() {
        if (m_authPage) {
            m_authPage->showLogin();
            switchPage(m_authPageIndex);
        }
        setPill(m_userLabel, QStringLiteral("用户: 登录预览"), Severity::Info);
    });
    connect(m_passwordEntryButton, &QPushButton::clicked, this, [this]() {
        if (m_authPage) {
            m_authPage->showPasswordChange();
            switchPage(m_authPageIndex);
        }
        setPill(m_userLabel, QStringLiteral("用户: 修改密码"), Severity::Info);
    });
    connect(m_logoutButton, &QPushButton::clicked, this, &MainWindow::enterAuthGate);

    m_mainContent = new QStackedWidget(rightContainer);
    rightLayout->addWidget(m_topStatusBar);
    rightLayout->addWidget(m_mainContent, 1);

    mainLayout->addWidget(m_sideBar);
    mainLayout->addWidget(rightContainer, 1);

    createPages();
    updateRunState(m_stateMachine->state(), m_stateMachine->controlMode());
    updateTelemetry(0);
}

void MainWindow::createPages()
{
    const PageContext context{m_stateMachine, m_gateway, m_actionClient, m_sessionClient, m_workerPool, m_grantModel, m_auditClient};
    m_authPage = new AuthPage(context, m_mainContent);
    m_pages = {
        new DashboardPage(context, m_mainContent),
        new ClassesPage(context, m_mainContent),
        new TasksPage(context, m_mainContent),
        new SecondaryProgrammingPage(context, m_mainContent),
        new DeviceControlPage(context, m_mainContent),
        new VisionDataPage(context, m_mainContent),
        new ModelsPage(context, m_mainContent),
        new AuditPage(context, m_mainContent),
        new UsersPage(context, m_mainContent),
        new DeveloperPage(context, m_mainContent),
        new SettingsPage(context, m_mainContent),
        new SpeechTextPage(context, m_mainContent),
        new ChassisJointPage(context, m_mainContent),
        m_authPage
    };
    m_authPageIndex = m_pages.size() - 1;
    connect(m_authPage, &AuthPage::authenticationSucceeded, this, &MainWindow::handleAuthenticationSucceeded);

    for (auto *page : m_pages) {
        m_mainContent->addWidget(page);
    }

    if (auto *first = m_navGroup->button(0)) {
        first->setChecked(true);
    }
    applyRoleNavigation(m_currentRole);
}

void MainWindow::addNavigationButton(const QString &title, int id)
{
    auto *button = new QPushButton(title, m_sideBar);
    button->setObjectName(QStringLiteral("navButton"));
    button->setCheckable(true);
    m_navGroup->addButton(button, id);
}

void MainWindow::switchPage(int index)
{
    if (index < 0 || index >= m_pages.size() || index == m_currentPageIndex) {
        return;
    }

    if (m_authenticated && index != m_authPageIndex) {
        if (auto *button = m_navGroup->button(index); button && !button->isEnabled()) {
            return;
        }
    }

    if (m_currentPageIndex >= 0 && m_currentPageIndex < m_pages.size()) {
        m_pages[m_currentPageIndex]->unmount();
    }

    m_currentPageIndex = index;
    m_mainContent->setCurrentIndex(index);
    m_pages[index]->mount();

    if (auto *button = m_navGroup->button(index)) {
        button->setChecked(true);
    }
}

void MainWindow::enterAuthGate()
{
    if (m_sessionClient && m_sessionClient->hasActiveSession()) {
        m_sessionClient->logout();
    }
    m_authenticated = false;
    m_currentAccount.clear();
    m_currentRole = QStringLiteral("guest/pending");
    if (m_grantModel && m_grantModel->hasActiveGrant()) {
        m_grantModel->endGrant();
    }
    applyRoleNavigation(m_currentRole);
    if (m_sideBar) {
        m_sideBar->hide();
    }
    if (m_topStatusBar) {
        m_topStatusBar->hide();
    }
    if (m_authPage) {
        m_authPage->showLogin();
    }
    if (m_loginEntryButton) {
        m_loginEntryButton->show();
    }
    if (m_passwordEntryButton) {
        m_passwordEntryButton->show();
    }
    if (m_logoutButton) {
        m_logoutButton->hide();
    }
    if (m_userLabel) {
        setPill(m_userLabel, QStringLiteral("用户: 未登录"), Severity::Info);
    }
    refreshGrantShell();
    switchPage(m_authPageIndex);
}

void MainWindow::showAuthenticatedShell()
{
    m_authenticated = true;
    if (m_sideBar) {
        m_sideBar->show();
    }
    if (m_topStatusBar) {
        m_topStatusBar->show();
    }
    if (m_loginEntryButton) {
        m_loginEntryButton->hide();
    }
    if (m_passwordEntryButton) {
        m_passwordEntryButton->show();
    }
    if (m_logoutButton) {
        m_logoutButton->show();
    }
}

void MainWindow::applyRoleNavigation(const QString &role)
{
    const bool studentGrantActive = m_grantModel && m_grantModel->hasActiveGrant();
    const auto visibleIds = visibleNavigationIdsForRole(role, studentGrantActive);
    for (int id = 0; id < 13; ++id) {
        auto *button = m_navGroup ? m_navGroup->button(id) : nullptr;
        if (!button) {
            continue;
        }
        const bool allowed = visibleIds.contains(id);
        button->setVisible(allowed);
        button->setEnabled(allowed);
    }

    if (m_sideMetaLabel) {
        const QString account = m_currentAccount.isEmpty() ? QStringLiteral("未登录") : m_currentAccount;
        const QString boundary = role == QStringLiteral("student") && studentGrantActive
                                     ? QStringLiteral("CONTROL CAPABILITY: STUDENT TASK GRANT")
                                     : controlBoundaryTextForRole(role);
        m_sideMetaLabel->setText(QStringLiteral("ACTIVE DEVICE\n%1 · %2 / %3\n%4")
                                     .arg(m_gateway ? m_gateway->activeDeviceId() : QStringLiteral("ginger_01"),
                                          account,
                                          role,
                                          boundary));
    }
}

void MainWindow::refreshGrantShell()
{
    const ControlGrant grant = m_grantModel ? m_grantModel->activeGrant() : ControlGrant{};
    if (m_activeGrantStatusLabel) {
        if (grant.active) {
            setPill(m_activeGrantStatusLabel,
                    QStringLiteral("授权: %1").arg(grant.summary),
                    Severity::Success);
        } else {
            setPill(m_activeGrantStatusLabel, QStringLiteral("授权: 未授权"), Severity::Info);
        }
    }

    applyRoleNavigation(m_currentRole);
    updateGatewayShell();
    if (m_currentRole == QStringLiteral("student") && grant.active) {
        if (m_stateMachine && m_stateMachine->controlMode() == ControlMode::None) {
            m_stateMachine->startControl(ControlMode::StudentGrant);
        }
    }
}

void MainWindow::showControlAuthorizationDialog()
{
    if (!m_gateway->platformOnline() || !m_gateway->bridgeOnline()) {
        QMessageBox::warning(this,
                             QStringLiteral("链路未就绪"),
                             QStringLiteral("DGX 或 Ginger 状态桥离线。请先恢复链路，App 不会在状态过期时开启控制。"));
        return;
    }
    const QString activeDeviceId = m_gateway->activeDeviceId();
    const auto devices = m_gateway->devices();
    const auto activeDevice = std::find_if(devices.cbegin(), devices.cend(), [&activeDeviceId](const DeviceInfo &device) {
        return device.id == activeDeviceId;
    });
    if (activeDevice == devices.cend() || !activeDevice->identityVerified) {
        QMessageBox::warning(this,
                             QStringLiteral("设备身份未验证"),
                             QStringLiteral("当前机器人身份尚未验证，App 不会开启运行时控制授权。"));
        return;
    }
    if (m_gateway->runtimeArmed()) {
        m_gateway->requestRuntimeDisarm();
        return;
    }
    const auto choice = QMessageBox::question(
        this,
        QStringLiteral("解锁机器人控制"),
        QStringLiteral("请确认：物理急停可触达，机器人运动范围内无人和障碍物，并有操作人员现场监护。\n\n"
                       "解锁后在本次 App 使用期间持续有效，直到主动点击“锁定控制”；DGX 仍会检查近障、离线、状态过期和动作白名单。"),
        QMessageBox::Yes | QMessageBox::Cancel,
        QMessageBox::Cancel);
    if (choice != QMessageBox::Yes) {
        return;
    }
    // A short DGX lease is renewed transparently while this App stays connected.
    m_gateway->requestRuntimeArm(120, true, true, true, QStringLiteral("现场安全已确认"));
}

void MainWindow::updateGatewayShell()
{
    if (!m_controlSessionButton || !m_gateway) {
        return;
    }
    const bool armed = m_gateway->runtimeArmed();
    const ControlGrant grant = m_grantModel ? m_grantModel->activeGrant() : ControlGrant{};
    const bool openLabMode = !roleLoginRequired();
    m_controlSessionButton->setText(armed ? QStringLiteral("锁定控制") : QStringLiteral("一键解锁"));
    m_controlSessionButton->setToolTip(armed
                                           ? QStringLiteral("立即结束 DGX 运行时授权")
                                           : QStringLiteral("一次确认后在本次 App 使用期间保持解锁"));
    if (m_activeGrantStatusLabel) {
        if (armed) {
            setPill(m_activeGrantStatusLabel, QStringLiteral("控制已解锁 · 本次使用期间有效"), Severity::Warning);
        } else if (openLabMode) {
            setPill(m_activeGrantStatusLabel,
                    m_gateway->bridgeOnline() ? QStringLiteral("开放实训 · 安全门在线")
                                              : QStringLiteral("开放实训 · 状态桥离线"),
                    m_gateway->bridgeOnline() ? Severity::Success : Severity::Danger);
        } else if (grant.active) {
            setPill(m_activeGrantStatusLabel,
                    m_gateway->bridgeOnline() ? QStringLiteral("学生授权 · DGX 锁定")
                                              : QStringLiteral("学生授权 · 状态桥离线"),
                    m_gateway->bridgeOnline() ? Severity::Success : Severity::Danger);
        } else if (m_currentRole == QStringLiteral("student")) {
            setPill(m_activeGrantStatusLabel,
                    m_gateway->bridgeOnline() ? QStringLiteral("任务未授权 · 控制锁定")
                                              : QStringLiteral("任务未授权 · 状态桥离线"),
                    m_gateway->bridgeOnline() ? Severity::Info : Severity::Danger);
        } else if (!m_gateway->bridgeOnline()) {
            setPill(m_activeGrantStatusLabel, QStringLiteral("状态桥离线"), Severity::Danger);
        } else {
            setPill(m_activeGrantStatusLabel, QStringLiteral("DGX 控制锁定"), Severity::Info);
        }
    }
}

void MainWindow::refreshActiveDeviceShell()
{
    if (!m_gateway) return;
    setPill(m_deviceLabel, QStringLiteral("设备: %1").arg(m_gateway->activeDeviceId()), Severity::Success);
    applyRoleNavigation(m_currentRole);
}

int MainWindow::pageIndexForId(const QString &pageId) const
{
    for (int i = 0; i < m_pages.size(); ++i) {
        if (m_pages[i] && m_pages[i]->pageId() == pageId) {
            return i;
        }
    }
    return 0;
}

void MainWindow::handleAuthenticationSucceeded(const QString &account, const QString &role, const QString &landingPageId)
{
    m_currentAccount = account;
    m_currentRole = role;
    showAuthenticatedShell();
    setPill(m_userLabel, QStringLiteral("用户: %1 / %2").arg(account, role), Severity::Success);
    refreshGrantShell();
    const int landingIndex = pageIndexForId(landingPageId);
    switchPage(landingIndex);
}

void MainWindow::handleEmergencyStop()
{
    m_stateMachine->triggerEmergencyStop();
    m_gateway->requestGlobalEstop();
    m_actionClient->emergencyStop(m_gateway->activeDeviceId(), QString(), QString());
}

void MainWindow::updateRunState(AppRunState state, ControlMode mode)
{
    Severity severity = Severity::Info;
    if (state == AppRunState::Observing || state == AppRunState::Controlling || state == AppRunState::Capturing) {
        severity = Severity::Success;
    } else if (state == AppRunState::EmergencyStopped || state == AppRunState::Error) {
        severity = Severity::Danger;
    } else if (state == AppRunState::Offline) {
        severity = Severity::Warning;
    }

    setPill(m_stateLabel, appRunStateText(state), severity);
    setPill(m_controlLabel, controlModeText(mode), mode == ControlMode::None ? Severity::Info : Severity::Warning);
    setPill(m_deviceLabel, QStringLiteral("设备: %1").arg(m_gateway->activeDeviceId()), Severity::Success);
    const QString userText = m_authenticated && !m_currentAccount.isEmpty()
                                 ? QStringLiteral("用户: %1 / %2").arg(m_currentAccount, m_currentRole)
                                 : QStringLiteral("用户: 未登录");
    setPill(m_userLabel, userText, m_authenticated ? Severity::Success : Severity::Info);
}

void MainWindow::updateTelemetry(int uptimeSeconds)
{
    Q_UNUSED(uptimeSeconds)
    const auto devices = m_gateway->devices();
    QString latency = QStringLiteral("--");
    const QString activeId = m_gateway->activeDeviceId();
    for (const auto &device : devices) {
        if (device.id == activeId) {
            latency = device.latency;
            break;
        }
    }
    setPill(m_latencyLabel,
            QStringLiteral("延迟 %1").arg(latency),
            m_gateway->bridgeOnline() ? Severity::Success : Severity::Danger);
    updateGatewayShell();
}

void MainWindow::showActionFeedback(const ActionFeedback &feedback)
{
    Severity severity = Severity::Info;
    if (feedback.status == ActionStatus::Completed) {
        severity = Severity::Success;
    } else if (feedback.status == ActionStatus::Rejected || feedback.status == ActionStatus::Timeout) {
        severity = Severity::Warning;
    }

    setPill(m_lastActionLabel,
            QStringLiteral("动作: %1 / %2").arg(feedback.label, actionStatusText(feedback.status)),
            severity);
}

void MainWindow::setPill(QLabel *label, const QString &text, Severity severity)
{
    label->setText(text);
    label->setStyleSheet(QStringLiteral("QLabel { color: %1; background: %2; border: 1px solid %1; border-radius: 4px; padding: 4px 8px; font-weight: 600; }")
                             .arg(pillColor(severity), pillBackground(severity)));
}
