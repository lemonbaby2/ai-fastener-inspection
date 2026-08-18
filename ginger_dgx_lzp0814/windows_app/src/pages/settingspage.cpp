#include "settingspage.h"

#include <QAbstractItemView>
#include <QCheckBox>
#include <QComboBox>
#include <QFrame>
#include <QGridLayout>
#include <QGroupBox>
#include <QHBoxLayout>
#include <QInputDialog>
#include <QJsonArray>
#include <QJsonDocument>
#include <QJsonObject>
#include <QLabel>
#include <QLineEdit>
#include <QListWidget>
#include <QPushButton>
#include <QScrollArea>
#include <QSettings>
#include <QSlider>
#include <QSpinBox>
#include <QTableWidget>
#include <QTimer>
#include <QUrl>
#include <QVBoxLayout>

#include "services/actionclient.h"
#include "services/auditclient.h"
#include "services/platformgateway.h"
#include "services/sessionclient.h"
#include "ui/uifactory.h"

SettingsPage::SettingsPage(const PageContext &context, QWidget *parent)
    : BasePage(QStringLiteral("settings"), QStringLiteral("系统设置"), context, parent)
{
    auto *outer = new QVBoxLayout(this);
    outer->setContentsMargins(0, 0, 0, 0);
    outer->setSpacing(0);

    auto *scroll = new QScrollArea(this);
    scroll->setObjectName(QStringLiteral("settingsScrollArea"));
    scroll->setWidgetResizable(true);
    scroll->setFrameShape(QFrame::NoFrame);

    auto *content = new QWidget(scroll);
    auto *root = new QVBoxLayout(content);
    root->setContentsMargins(24, 20, 24, 20);
    root->setSpacing(16);

    root->addWidget(UiFactory::pageTitle(QStringLiteral("系统设置"), QStringLiteral("平台连接、视频链路、流量 QoS、本地缓存、安全存储和发布合规设置"), content));

    auto *statusPanel = UiFactory::panel(QStringLiteral("配置操作"), content);
    statusPanel->setObjectName(QStringLiteral("settingsActionPanel"));
    auto *statusLayout = new QHBoxLayout(statusPanel);
    statusLayout->setContentsMargins(14, 22, 14, 14);
    statusLayout->setSpacing(10);
    m_statusLabel = UiFactory::statusPill(QStringLiteral("设置状态: 待保存"), Severity::Info, statusPanel);
    m_statusLabel->setObjectName(QStringLiteral("settingsStatusLabel"));
    auto *testConnection = UiFactory::button(QStringLiteral("测试连接"), QStringLiteral("ghost"), statusPanel);
    testConnection->setObjectName(QStringLiteral("testConnectionButton"));
    auto *saveSettings = UiFactory::button(QStringLiteral("保存设置"), QStringLiteral("primary"), statusPanel);
    saveSettings->setObjectName(QStringLiteral("saveSettingsButton"));
    auto *restoreDefaults = UiFactory::button(QStringLiteral("恢复默认"), QStringLiteral("ghost"), statusPanel);
    restoreDefaults->setObjectName(QStringLiteral("restoreDefaultSettingsButton"));
    statusLayout->addWidget(m_statusLabel, 1);
    statusLayout->addWidget(testConnection);
    statusLayout->addWidget(restoreDefaults);
    statusLayout->addWidget(saveSettings);
    root->addWidget(statusPanel);

    auto *grid = new QGridLayout();
    grid->setHorizontalSpacing(16);
    grid->setVerticalSpacing(16);

    auto *connectionPanel = UiFactory::panel(QStringLiteral("平台连接"), content);
    connectionPanel->setObjectName(QStringLiteral("connectionSettingsPanel"));
    auto *connectionLayout = new QGridLayout(connectionPanel);
    connectionLayout->setContentsMargins(14, 22, 14, 14);
    connectionLayout->setHorizontalSpacing(10);
    connectionLayout->setVerticalSpacing(10);
    auto *serverPreset = new QComboBox(connectionPanel);
    serverPreset->setObjectName(QStringLiteral("serverPresetBox"));
    serverPreset->addItem(QStringLiteral("DGX Spark · 192.168.1.217"), QStringLiteral("http://192.168.1.217:8877"));
    serverPreset->addItem(QStringLiteral("Jetson Orin · 192.168.1.203（已配置，服务待上线）"), QStringLiteral("http://192.168.1.203:8877"));
    serverPreset->addItem(QStringLiteral("Jetson Orin Nano · USB"), QStringLiteral("http://192.168.55.1:8877"));
    serverPreset->addItem(QStringLiteral("Jetson Orin Nano · Wi-Fi/mDNS"), QStringLiteral("http://jetson-orin.local:8877"));
    serverPreset->addItem(QStringLiteral("自定义服务器"), QString());
    auto *endpoint = new QLineEdit(ctx().gateway->platformEndpoint(), connectionPanel);
    endpoint->setObjectName(QStringLiteral("platformEndpointInput"));
    auto *websocket = new QLineEdit(QStringLiteral("/api/platform/ws"), connectionPanel);
    websocket->setObjectName(QStringLiteral("websocketEndpointInput"));
    auto *timeout = new QSpinBox(connectionPanel);
    timeout->setObjectName(QStringLiteral("requestTimeoutSpinBox"));
    timeout->setRange(300, 30000);
    timeout->setValue(2500);
    timeout->setSuffix(QStringLiteral(" ms"));
    auto *pauseHidden = new QCheckBox(QStringLiteral("窗口不可见时暂停 P4/P5 刷新"), connectionPanel);
    pauseHidden->setObjectName(QStringLiteral("pauseHiddenRefreshCheckbox"));
    pauseHidden->setChecked(true);
    connectionLayout->addWidget(UiFactory::mutedLabel(QStringLiteral("服务器预设"), connectionPanel), 0, 0);
    connectionLayout->addWidget(serverPreset, 0, 1);
    connectionLayout->addWidget(UiFactory::mutedLabel(QStringLiteral("平台 Endpoint"), connectionPanel), 1, 0);
    connectionLayout->addWidget(endpoint, 1, 1);
    connectionLayout->addWidget(UiFactory::mutedLabel(QStringLiteral("WebSocket"), connectionPanel), 2, 0);
    connectionLayout->addWidget(websocket, 2, 1);
    connectionLayout->addWidget(UiFactory::mutedLabel(QStringLiteral("HTTP 超时"), connectionPanel), 3, 0);
    connectionLayout->addWidget(timeout, 3, 1);
    connectionLayout->addWidget(pauseHidden, 4, 0, 1, 2);
    auto *endpointList = new QListWidget(connectionPanel);
    endpointList->setObjectName(QStringLiteral("deviceEndpointList"));
    endpointList->setSelectionMode(QAbstractItemView::SingleSelection);
    endpointList->setMaximumHeight(150);
    for (const auto &entry : ctx().gateway->deviceEndpoints()) {
        endpointList->addItem(QStringLiteral("%1 | %2 | %3 | %4")
                                  .arg(entry.deviceId, entry.name, entry.baseUrl,
                                       entry.enabled ? QStringLiteral("启用") : QStringLiteral("预留")));
    }
    auto *endpointAdd = UiFactory::button(QStringLiteral("添加"), QStringLiteral("ghost"), connectionPanel);
    auto *endpointRemove = UiFactory::button(QStringLiteral("移除"), QStringLiteral("ghost"), connectionPanel);
    auto *endpointButtons = new QHBoxLayout();
    endpointButtons->addWidget(endpointAdd);
    endpointButtons->addWidget(endpointRemove);
    endpointButtons->addStretch(1);
    connectionLayout->addWidget(UiFactory::mutedLabel(QStringLiteral("六设备端点（DGX 按设备 ID 路由）"), connectionPanel), 5, 0);
    connectionLayout->addWidget(endpointList, 5, 1);
    connectionLayout->addLayout(endpointButtons, 6, 1);
    grid->addWidget(connectionPanel, 0, 0);

    auto *videoPanel = UiFactory::panel(QStringLiteral("视频管线"), content);
    videoPanel->setObjectName(QStringLiteral("videoPipelineSettingsPanel"));
    auto *videoLayout = new QGridLayout(videoPanel);
    videoLayout->setContentsMargins(14, 22, 14, 14);
    videoLayout->setHorizontalSpacing(10);
    videoLayout->setVerticalSpacing(10);
    auto *protocol = new QComboBox(videoPanel);
    protocol->setObjectName(QStringLiteral("videoProtocolBox"));
    protocol->addItems({QStringLiteral("RTSP/RTP · H.264 · GStreamer"),
                        QStringLiteral("RTSP/RTP · H.265 · GStreamer"),
                        QStringLiteral("MJPEG 降级"),
                        QStringLiteral("Snapshot 只读")});
    auto *fallback = new QComboBox(videoPanel);
    fallback->setObjectName(QStringLiteral("videoFallbackModeBox"));
    fallback->addItems({QStringLiteral("自动降级"), QStringLiteral("仅低码率子流"), QStringLiteral("仅快照")});
    auto *latency = new QSpinBox(videoPanel);
    latency->setObjectName(QStringLiteral("targetLatencySpinBox"));
    latency->setRange(50, 1200);
    latency->setValue(200);
    latency->setSuffix(QStringLiteral(" ms"));
    auto *hardwareDecode = new QCheckBox(QStringLiteral("优先系统硬解码"), videoPanel);
    hardwareDecode->setObjectName(QStringLiteral("hardwareDecodeCheckbox"));
    hardwareDecode->setChecked(true);
    videoLayout->addWidget(UiFactory::mutedLabel(QStringLiteral("主流协议"), videoPanel), 0, 0);
    videoLayout->addWidget(protocol, 0, 1);
    videoLayout->addWidget(UiFactory::mutedLabel(QStringLiteral("失败降级"), videoPanel), 1, 0);
    videoLayout->addWidget(fallback, 1, 1);
    videoLayout->addWidget(UiFactory::mutedLabel(QStringLiteral("目标延迟"), videoPanel), 2, 0);
    videoLayout->addWidget(latency, 2, 1);
    videoLayout->addWidget(hardwareDecode, 3, 0, 1, 2);
    videoLayout->addWidget(UiFactory::statusPill(QStringLiteral("客户端主播放仅走 GStreamer"), Severity::Success, videoPanel), 4, 0, 1, 2);
    grid->addWidget(videoPanel, 0, 1);

    auto *trafficPanel = UiFactory::panel(QStringLiteral("TrafficScheduler QoS"), content);
    trafficPanel->setObjectName(QStringLiteral("trafficSchedulerSettingsPanel"));
    auto *trafficLayout = new QGridLayout(trafficPanel);
    trafficLayout->setContentsMargins(14, 22, 14, 14);
    trafficLayout->setVerticalSpacing(10);
    auto *mode = new QComboBox(trafficPanel);
    mode->setObjectName(QStringLiteral("trafficModeBox"));
    mode->addItems({QStringLiteral("控制态优先"), QStringLiteral("观察态视频优先"), QStringLiteral("低带宽教学机")});
    auto *videoBudget = new QSlider(Qt::Horizontal, trafficPanel);
    videoBudget->setObjectName(QStringLiteral("controlStateVideoBudgetSlider"));
    videoBudget->setRange(1, 10);
    videoBudget->setValue(4);
    auto *historyBudget = new QSlider(Qt::Horizontal, trafficPanel);
    historyBudget->setObjectName(QStringLiteral("historyCacheBudgetSlider"));
    historyBudget->setRange(1, 10);
    historyBudget->setValue(3);
    trafficLayout->addWidget(UiFactory::mutedLabel(QStringLiteral("调度模式"), trafficPanel), 0, 0);
    trafficLayout->addWidget(mode, 0, 1);
    trafficLayout->addWidget(UiFactory::mutedLabel(QStringLiteral("控制态 P3 视频预算"), trafficPanel), 1, 0, 1, 2);
    trafficLayout->addWidget(videoBudget, 2, 0, 1, 2);
    trafficLayout->addWidget(UiFactory::mutedLabel(QStringLiteral("P5 历史与缓存预算"), trafficPanel), 3, 0, 1, 2);
    trafficLayout->addWidget(historyBudget, 4, 0, 1, 2);
    trafficLayout->addWidget(UiFactory::statusPill(QStringLiteral("P0/P1/P2 固定抢占"), Severity::Success, trafficPanel), 5, 0, 1, 2);
    grid->addWidget(trafficPanel, 1, 0);

    auto *cachePanel = UiFactory::panel(QStringLiteral("LocalCache"), content);
    cachePanel->setObjectName(QStringLiteral("localCacheSettingsPanel"));
    auto *cacheLayout = new QGridLayout(cachePanel);
    cacheLayout->setContentsMargins(14, 22, 14, 14);
    cacheLayout->setHorizontalSpacing(10);
    cacheLayout->setVerticalSpacing(10);
    auto *cacheEnabled = new QCheckBox(QStringLiteral("启用 SQLite 低敏缓存"), cachePanel);
    cacheEnabled->setObjectName(QStringLiteral("localCacheEnabledCheckbox"));
    cacheEnabled->setChecked(true);
    auto *retention = new QSpinBox(cachePanel);
    retention->setObjectName(QStringLiteral("cacheRetentionSpinBox"));
    retention->setRange(1, 180);
    retention->setValue(30);
    retention->setSuffix(QStringLiteral(" 天"));
    auto *clearCache = UiFactory::button(QStringLiteral("清理低敏缓存"), QStringLiteral("ghost"), cachePanel);
    clearCache->setObjectName(QStringLiteral("clearCacheButton"));
    cacheLayout->addWidget(cacheEnabled, 0, 0, 1, 2);
    cacheLayout->addWidget(UiFactory::mutedLabel(QStringLiteral("保留时间"), cachePanel), 1, 0);
    cacheLayout->addWidget(retention, 1, 1);
    cacheLayout->addWidget(UiFactory::keyValueRow(QStringLiteral("缓存内容"), QStringLiteral("设备快照 / UI 偏好 / 草稿"), cachePanel), 2, 0, 1, 2);
    cacheLayout->addWidget(clearCache, 3, 0, 1, 2);
    grid->addWidget(cachePanel, 1, 1);

    auto *securityPanel = UiFactory::panel(QStringLiteral("安全与 Session"), content);
    securityPanel->setObjectName(QStringLiteral("securitySettingsPanel"));
    auto *securityLayout = new QGridLayout(securityPanel);
    securityLayout->setContentsMargins(14, 22, 14, 14);
    securityLayout->setHorizontalSpacing(10);
    securityLayout->setVerticalSpacing(10);
    auto *tokenMode = new QComboBox(securityPanel);
    tokenMode->setObjectName(QStringLiteral("tokenStorageModeBox"));
    tokenMode->addItems({QStringLiteral("系统安全存储"), QStringLiteral("仅内存"), QStringLiteral("禁用自动登录")});
    auto *encryptRemember = new QCheckBox(QStringLiteral("自动登录仅保存加密令牌引用"), securityPanel);
    encryptRemember->setObjectName(QStringLiteral("encryptRememberMeCheckbox"));
    encryptRemember->setChecked(true);
    auto *remoteKick = new QCheckBox(QStringLiteral("管理员踢下线后立即失效"), securityPanel);
    remoteKick->setObjectName(QStringLiteral("remoteKickInvalidatesSessionCheckbox"));
    remoteKick->setChecked(true);
    securityLayout->addWidget(UiFactory::mutedLabel(QStringLiteral("Token 存储"), securityPanel), 0, 0);
    securityLayout->addWidget(tokenMode, 0, 1);
    securityLayout->addWidget(encryptRemember, 1, 0, 1, 2);
    securityLayout->addWidget(remoteKick, 2, 0, 1, 2);
    securityLayout->addWidget(UiFactory::statusPill(QStringLiteral("普通配置文件不写明文 token"), Severity::Warning, securityPanel), 3, 0, 1, 2);
    grid->addWidget(securityPanel, 2, 0);

    auto *licensePanel = UiFactory::panel(QStringLiteral("发布合规"), content);
    licensePanel->setObjectName(QStringLiteral("licenseCompliancePanel"));
    auto *licenseLayout = new QGridLayout(licensePanel);
    licenseLayout->setContentsMargins(14, 22, 14, 14);
    licenseLayout->setVerticalSpacing(8);
    auto *qtDynamic = new QCheckBox(QStringLiteral("Qt LGPL 动态链接"), licensePanel);
    qtDynamic->setObjectName(QStringLiteral("qtDynamicLinkCheckbox"));
    qtDynamic->setChecked(true);
    auto *gplBlock = new QCheckBox(QStringLiteral("禁止 GPL-only / 商业专属模块"), licensePanel);
    gplBlock->setObjectName(QStringLiteral("gplOnlyBlockCheckbox"));
    gplBlock->setChecked(true);
    auto *noWebEngine = new QCheckBox(QStringLiteral("一期不使用 WebEngine / Quick / QML"), licensePanel);
    noWebEngine->setObjectName(QStringLiteral("noWebEngineCheckbox"));
    noWebEngine->setChecked(true);
    auto *notice = new QCheckBox(QStringLiteral("安装包包含 licenses / NOTICE / relink 说明"), licensePanel);
    notice->setObjectName(QStringLiteral("packageNoticeCheckbox"));
    notice->setChecked(true);
    licenseLayout->addWidget(qtDynamic, 0, 0);
    licenseLayout->addWidget(gplBlock, 1, 0);
    licenseLayout->addWidget(noWebEngine, 2, 0);
    licenseLayout->addWidget(notice, 3, 0);
    grid->addWidget(licensePanel, 2, 1);

    root->addLayout(grid);

    auto *settingsPanel = UiFactory::panel(QStringLiteral("设置摘要"), content);
    settingsPanel->setObjectName(QStringLiteral("settingsSummaryPanel"));
    auto *settingsLayout = new QVBoxLayout(settingsPanel);
    settingsLayout->setContentsMargins(14, 22, 14, 14);
    m_settingsTable = UiFactory::table({QStringLiteral("键"), QStringLiteral("值"), QStringLiteral("范围")}, settingsPanel);
    m_settingsTable->setObjectName(QStringLiteral("settingsSummaryTable"));
    settingsLayout->addWidget(m_settingsTable);
    root->addWidget(settingsPanel, 2);

    connect(serverPreset, &QComboBox::currentIndexChanged, this, [serverPreset, endpoint](int index) {
        const QString presetEndpoint = serverPreset->itemData(index).toString();
        if (!presetEndpoint.isEmpty()) {
            endpoint->setText(presetEndpoint);
        }
    });

    connect(endpointAdd, &QPushButton::clicked, this, [this, endpointList]() {
        const QString deviceId = QInputDialog::getText(this, QStringLiteral("添加设备"), QStringLiteral("设备 ID（如 robot_02）")).trimmed();
        if (deviceId.isEmpty()) {
            return;
        }
        const QString name = QInputDialog::getText(this, QStringLiteral("添加设备"), QStringLiteral("设备名称（如 ginger-02）")).trimmed();
        const QString baseUrl = QInputDialog::getText(this, QStringLiteral("添加设备"), QStringLiteral("Jetson Endpoint（如 http://192.168.1.88:8877）")).trimmed();
        const QUrl url(baseUrl);
        if (!url.isValid() || url.scheme().isEmpty() || url.host().isEmpty()) {
            setStatus(QStringLiteral("设置状态: Endpoint 格式无效，未添加"), Severity::Danger);
            return;
        }
        endpointList->addItem(QStringLiteral("%1 | %2 | %3 | 启用").arg(deviceId, name, baseUrl));
        setStatus(QStringLiteral("设置状态: 已添加设备端点 %1（保存后生效）").arg(deviceId), Severity::Info);
        if (ctx().auditClient) {
            ctx().auditClient->recordEvent(QStringLiteral("settings"), Severity::Info,
                                           QStringLiteral("device"), deviceId,
                                           QStringLiteral("新增设备端点，等待保存"),
                                           {{QStringLiteral("device_id"), deviceId},
                                            {QStringLiteral("endpoint"), baseUrl}});
        }
    });
    connect(endpointRemove, &QPushButton::clicked, this, [this, endpointList]() {
        const int row = endpointList->currentRow();
        if (row >= 0) {
            const QString removed = endpointList->item(row)->text();
            delete endpointList->takeItem(row);
            if (ctx().auditClient) {
                ctx().auditClient->recordEvent(QStringLiteral("settings"), Severity::Warning,
                                               QStringLiteral("device"), QString(),
                                               QStringLiteral("移除设备端点，等待保存"),
                                               {{QStringLiteral("entry"), removed}});
            }
        }
    });

    connect(testConnection, &QPushButton::clicked, this, [this, endpoint, websocket]() {
        const QUrl url(endpoint->text().trimmed());
        if (!url.isValid() || url.scheme().isEmpty() || url.host().isEmpty()) {
            setStatus(QStringLiteral("设置状态: Endpoint 格式无效"), Severity::Danger);
            return;
        }
        ctx().gateway->setPlatformEndpoint(url.toString());
        if (ctx().actionClient) ctx().actionClient->setPlatformEndpoint(url.toString());
        if (ctx().sessionClient) ctx().sessionClient->setPlatformEndpoint(url);
        setStatus(QStringLiteral("设置状态: 连接测试进行中 %1 / %2").arg(url.toString(), websocket->text()), Severity::Info);
        if (ctx().auditClient) {
            ctx().auditClient->recordEvent(QStringLiteral("settings"), Severity::Info,
                                           QStringLiteral("platform"), url.toString(),
                                           QStringLiteral("发起平台连接测试"),
                                           {{QStringLiteral("endpoint"), url.toString()},
                                            {QStringLiteral("websocket"), websocket->text()}});
        }
        QTimer::singleShot(1600, this, [this, url]() {
            const bool online = ctx().gateway->platformOnline();
            setStatus(online
                          ? QStringLiteral("设置状态: %1 连接成功").arg(url.toString())
                          : QStringLiteral("设置状态: %1 暂未响应").arg(url.toString()),
                      online ? Severity::Success : Severity::Warning);
            if (ctx().auditClient) {
                ctx().auditClient->recordEvent(QStringLiteral("settings"),
                                               online ? Severity::Success : Severity::Warning,
                                               QStringLiteral("platform"), url.toString(),
                                               online ? QStringLiteral("平台连接测试成功") : QStringLiteral("平台连接测试未响应"),
                                               {{QStringLiteral("endpoint"), url.toString()},
                                                {QStringLiteral("online"), online}});
            }
        });
    });
    connect(saveSettings, &QPushButton::clicked, this, [this, endpoint, protocol, mode, retention, endpointList]() {
        const QUrl url(endpoint->text().trimmed());
        if (!url.isValid() || url.scheme().isEmpty() || url.host().isEmpty()) {
            setStatus(QStringLiteral("设置状态: Endpoint 格式无效，未保存"), Severity::Danger);
            return;
        }
        QJsonArray endpointsJson;
        for (int row = 0; row < endpointList->count(); ++row) {
            const QStringList parts = endpointList->item(row)->text().split(QStringLiteral(" | "));
            if (parts.size() >= 3) {
                endpointsJson.append(QJsonObject{{QStringLiteral("deviceId"), parts.at(0).trimmed()},
                                                  {QStringLiteral("name"), parts.at(1).trimmed()},
                                                  {QStringLiteral("baseUrl"), parts.at(2).trimmed()},
                                                  {QStringLiteral("enabled"), parts.size() < 4 || parts.at(3).trimmed() == QStringLiteral("启用")}});
            }
        }
        QVector<DeviceEndpoint> endpoints;
        for (const auto &value : endpointsJson) {
            const auto item = value.toObject();
            endpoints.push_back({item.value(QStringLiteral("deviceId")).toString(),
                                 item.value(QStringLiteral("name")).toString(),
                                 item.value(QStringLiteral("baseUrl")).toString(),
                                 item.value(QStringLiteral("enabled")).toBool(true)});
        }
        QSettings settings;
        settings.setValue(QStringLiteral("platform/endpoint"), url.toString());
        settings.setValue(QStringLiteral("platform/endpoints"),
                          QJsonDocument(endpointsJson).toJson(QJsonDocument::Compact));
        settings.setValue(QStringLiteral("platform/topologyVersion"), 3);
        settings.sync();
        ctx().gateway->setPlatformEndpoint(url.toString());
        ctx().gateway->setDeviceEndpoints(endpoints);
        if (ctx().actionClient) ctx().actionClient->setPlatformEndpoint(url.toString());
        if (ctx().actionClient) ctx().actionClient->setDeviceEndpoints(endpoints);
        if (ctx().sessionClient) ctx().sessionClient->setPlatformEndpoint(url);
        setStatus(QStringLiteral("设置状态: 已保存 主入口 %1 / 设备端点 %2 个 / %3 / 保留 %4 天")
                      .arg(url.toString()).arg(endpoints.size()).arg(protocol->currentText(), QString::number(retention->value())),
                  Severity::Success);
        if (ctx().auditClient) {
            ctx().auditClient->recordEvent(QStringLiteral("settings"), Severity::Success,
                                           QStringLiteral("platform"), url.toString(),
                                           QStringLiteral("平台与六设备端点设置已保存"),
                                           {{QStringLiteral("endpoint"), url.toString()},
                                            {QStringLiteral("device_count"), endpoints.size()},
                                            {QStringLiteral("retention_days"), retention->value()}});
        }
    });
    connect(restoreDefaults, &QPushButton::clicked, this, [this, serverPreset, endpoint, websocket, protocol, mode, retention, videoBudget, historyBudget, endpointList]() {
        serverPreset->setCurrentIndex(0);
        endpoint->setText(QStringLiteral("http://192.168.1.217:8877"));
        endpointList->clear();
        endpointList->addItem(QStringLiteral("robot_01 | ginger-01 | http://192.168.1.217:8877 | 启用"));
        endpointList->addItem(QStringLiteral("robot_02 | ginger-02 | http://192.168.1.203:8877 | 启用"));
        endpointList->addItem(QStringLiteral("robot_03 | ginger-03 | http://192.168.1.217:8877 | 预留"));
        endpointList->addItem(QStringLiteral("robot_04 | patrol-01 | http://192.168.1.217:8877 | 预留"));
        endpointList->addItem(QStringLiteral("robot_05 | patrol-02 | http://192.168.1.217:8877 | 预留"));
        endpointList->addItem(QStringLiteral("robot_06 | patrol-03 | http://192.168.1.217:8877 | 预留"));
        websocket->setText(QStringLiteral("/api/platform/ws"));
        protocol->setCurrentIndex(0);
        mode->setCurrentIndex(0);
        retention->setValue(30);
        videoBudget->setValue(4);
        historyBudget->setValue(3);
        setStatus(QStringLiteral("设置状态: 已恢复前端默认配置（设备端点需点保存生效）"), Severity::Info);
        if (ctx().auditClient) {
            ctx().auditClient->recordEvent(QStringLiteral("settings"), Severity::Warning,
                                           QStringLiteral("platform"), QStringLiteral("defaults"),
                                           QStringLiteral("恢复 DGX 与六设备默认预设，等待保存"));
        }
    });
    connect(clearCache, &QPushButton::clicked, this, [this]() {
        setStatus(QStringLiteral("设置状态: 清理低敏缓存请求已加入 Cache Thread 队列"), Severity::Warning);
        if (ctx().auditClient) {
            ctx().auditClient->recordEvent(QStringLiteral("cache"), Severity::Warning,
                                           QStringLiteral("local_cache"), QStringLiteral("low_sensitivity"),
                                           QStringLiteral("请求清理低敏本地缓存"));
        }
    });

    scroll->setWidget(content);
    outer->addWidget(scroll);
}

void SettingsPage::mount()
{
    BasePage::mount();
    refresh();
}

void SettingsPage::refresh()
{
    QVector<QStringList> rows;
    for (const auto &setting : ctx().gateway->settings()) {
        rows.push_back({setting.key, setting.value, setting.scope});
    }
    rows.push_back({QStringLiteral("Session 存储"), QStringLiteral("系统安全存储 / token hash"), QStringLiteral("security")});
    rows.push_back({QStringLiteral("视频管线"), QStringLiteral("GStreamer 主链路 / MJPEG 降级"), QStringLiteral("video")});
    rows.push_back({QStringLiteral("发布合规"), QStringLiteral("licenses + NOTICE + relink 说明"), QStringLiteral("release")});
    UiFactory::setRows(m_settingsTable, rows);
}

void SettingsPage::setStatus(const QString &text, Severity severity)
{
    if (!m_statusLabel) {
        return;
    }

    const QString color = severity == Severity::Success ? QStringLiteral("#188F5B") :
                          severity == Severity::Warning ? QStringLiteral("#B87503") :
                          severity == Severity::Danger ? QStringLiteral("#C83A3A") : QStringLiteral("#5B667A");
    const QString background = severity == Severity::Success ? QStringLiteral("#E8F6EF") :
                               severity == Severity::Warning ? QStringLiteral("#FFF3D8") :
                               severity == Severity::Danger ? QStringLiteral("#FDECEC") : QStringLiteral("#EEF2F7");
    m_statusLabel->setText(text);
    m_statusLabel->setStyleSheet(QStringLiteral("QLabel { color:%1; background:%2; border:1px solid %1; border-radius:4px; padding:4px 8px; font-weight:600; }")
                                     .arg(color, background));
}
