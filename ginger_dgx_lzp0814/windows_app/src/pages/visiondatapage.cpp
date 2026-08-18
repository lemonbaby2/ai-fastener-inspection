#include "visiondatapage.h"

#include <algorithm>

#include <QButtonGroup>
#include <QCheckBox>
#include <QComboBox>
#include <QDateTime>
#include <QGridLayout>
#include <QGroupBox>
#include <QHeaderView>
#include <QHBoxLayout>
#include <QLabel>
#include <QNetworkAccessManager>
#include <QNetworkReply>
#include <QNetworkRequest>
#include <QPainter>
#include <QPixmap>
#include <QPushButton>
#include <QScrollArea>
#include <QSizePolicy>
#include <QStyle>
#include <QTableWidget>
#include <QTimer>
#include <QVBoxLayout>
#include <QUrl>

#include "core/appstatemachine.h"
#include "services/actionclient.h"
#include "services/platformgateway.h"
#include "ui/uifactory.h"

namespace {

void tuneDataTable(QTableWidget *table, int minimumHeight, int minimumWidth)
{
    table->setMinimumHeight(minimumHeight);
    table->setMinimumWidth(minimumWidth);
    table->setSizePolicy(QSizePolicy::Expanding, QSizePolicy::Expanding);
    table->setHorizontalScrollBarPolicy(Qt::ScrollBarAsNeeded);
    table->setVerticalScrollBarPolicy(Qt::ScrollBarAsNeeded);
    table->setHorizontalScrollMode(QAbstractItemView::ScrollPerPixel);
    table->setVerticalScrollMode(QAbstractItemView::ScrollPerPixel);
    table->horizontalHeader()->setStretchLastSection(false);
    table->horizontalHeader()->setMinimumSectionSize(86);
    table->horizontalHeader()->setSectionResizeMode(QHeaderView::ResizeToContents);
    table->verticalHeader()->setDefaultSectionSize(30);
}

} // namespace

VisionDataPage::VisionDataPage(const PageContext &context, QWidget *parent)
    : BasePage(QStringLiteral("vision-data"), QStringLiteral("视觉与数据"), context, parent)
{
    auto *root = new QVBoxLayout(this);
    root->setContentsMargins(18, 16, 18, 16);
    root->setSpacing(12);
    root->addWidget(UiFactory::pageTitle(QStringLiteral("视觉与数据"), QStringLiteral("六路相机入口全部开放、YOLO、拍照、录像和数据集采集；源错误会直接显示"), this));
    auto *deviceRow = new QHBoxLayout();
    deviceRow->addWidget(UiFactory::mutedLabel(QStringLiteral("相机设备"), this));
    m_deviceSelector = new QComboBox(this);
    m_deviceSelector->setMinimumWidth(260);
    deviceRow->addWidget(m_deviceSelector);
    deviceRow->addStretch();
    root->addLayout(deviceRow);
    connect(m_deviceSelector, qOverload<int>(&QComboBox::currentIndexChanged), this, [this](int index) {
        if (index >= 0) ctx().gateway->setActiveDeviceId(m_deviceSelector->itemData(index).toString());
    });
    connect(context.gateway, &PlatformGateway::devicesUpdated, this, [this](const QVector<DeviceInfo> &devices) {
        const QString selected = ctx().gateway->activeDeviceId();
        m_deviceSelector->blockSignals(true);
        m_deviceSelector->clear();
        for (const auto &device : devices) m_deviceSelector->addItem(QStringLiteral("%1 · %2").arg(device.id, device.name), device.id);
        const int selectedIndex = m_deviceSelector->findData(selected);
        if (selectedIndex >= 0) m_deviceSelector->setCurrentIndex(selectedIndex);
        m_deviceSelector->blockSignals(false);
    });

    auto *scroll = new QScrollArea(this);
    scroll->setObjectName(QStringLiteral("visionScrollArea"));
    scroll->setWidgetResizable(true);
    scroll->setHorizontalScrollBarPolicy(Qt::ScrollBarAsNeeded);
    scroll->setVerticalScrollBarPolicy(Qt::ScrollBarAsNeeded);

    auto *content = new QWidget(scroll);
    content->setObjectName(QStringLiteral("visionContent"));
    content->setMinimumWidth(1040);
    auto *contentLayout = new QVBoxLayout(content);
    contentLayout->setContentsMargins(6, 4, 6, 6);
    contentLayout->setSpacing(14);

    auto *topWorkspace = new QWidget(content);
    topWorkspace->setObjectName(QStringLiteral("visionTopWorkspace"));
    auto *body = new QHBoxLayout(topWorkspace);
    body->setContentsMargins(0, 0, 0, 0);
    body->setSpacing(16);

    auto *videoPanel = UiFactory::panel(QStringLiteral("主相机实时画面"), content);
    videoPanel->setMinimumWidth(620);
    auto *videoLayout = new QVBoxLayout(videoPanel);
    videoLayout->setContentsMargins(14, 22, 14, 14);
    auto *canvas = new QWidget(videoPanel);
    canvas->setObjectName(QStringLiteral("videoCanvas"));
    canvas->setMinimumSize(560, 360);
    canvas->setStyleSheet(QStringLiteral("background: #111827; border-radius: 6px; border: 1px solid #243043;"));
    auto *canvasLayout = new QVBoxLayout(canvas);
    canvasLayout->setContentsMargins(18, 18, 18, 18);

    auto *streamHeader = new QHBoxLayout();
    streamHeader->setSpacing(8);
    m_videoProtocolBadge = new QLabel(QStringLiteral("协议: --"), canvas);
    m_videoProtocolBadge->setObjectName(QStringLiteral("videoProtocolBadge"));
    m_videoFallbackBadge = new QLabel(QStringLiteral("降级: standby"), canvas);
    m_videoFallbackBadge->setObjectName(QStringLiteral("videoFallbackBadge"));
    m_videoFrameAgeLabel = new QLabel(QStringLiteral("帧龄: --"), canvas);
    m_videoFrameAgeLabel->setObjectName(QStringLiteral("videoFrameAgeLabel"));
    const QString badgeStyle = QStringLiteral("color:#CDE7DF;background:#203B35;border:1px solid #2B9D82;border-radius:4px;padding:5px 8px;font-weight:700;");
    m_videoProtocolBadge->setStyleSheet(badgeStyle);
    m_videoFallbackBadge->setStyleSheet(QStringLiteral("color:#F8E5BD;background:#3A2E1E;border:1px solid #C46A0A;border-radius:4px;padding:5px 8px;font-weight:700;"));
    m_videoFrameAgeLabel->setStyleSheet(QStringLiteral("color:#D7DEE8;background:#1D2736;border:1px solid #445166;border-radius:4px;padding:5px 8px;font-weight:700;"));
    streamHeader->addWidget(m_videoProtocolBadge);
    streamHeader->addWidget(m_videoFallbackBadge);
    streamHeader->addStretch();
    streamHeader->addWidget(m_videoFrameAgeLabel);
    canvasLayout->addLayout(streamHeader);

    m_videoFrame = new QLabel(canvas);
    m_videoFrame->setObjectName(QStringLiteral("liveCameraFrame"));
    m_videoFrame->setAlignment(Qt::AlignCenter);
    m_videoFrame->setMinimumHeight(360);
    m_videoFrame->setSizePolicy(QSizePolicy::Expanding, QSizePolicy::Expanding);
    m_videoFrame->setStyleSheet(QStringLiteral("background:#0B1220;border:1px solid #26354F;border-radius:6px;color:#8EA0B8;"));
    m_videoFrame->setText(QStringLiteral("正在连接 DGX 相机服务..."));
    canvasLayout->addWidget(m_videoFrame, 1);
    m_videoTitle = new QLabel(QStringLiteral("GStreamer 主视频流画布"), canvas);
    m_videoTitle->setAlignment(Qt::AlignCenter);
    m_videoTitle->setStyleSheet(QStringLiteral("color: #E5E7EB; font-size: 22px; font-weight: 700;"));
    m_videoStatus = new QLabel(QStringLiteral("等待相机流描述"), canvas);
    m_videoStatus->setAlignment(Qt::AlignCenter);
    m_videoStatus->setStyleSheet(QStringLiteral("color: #9CA3AF; font-size: 13px;"));
    canvasLayout->addWidget(m_videoTitle);
    canvasLayout->addWidget(m_videoStatus);

    auto *streamStats = new QWidget(canvas);
    streamStats->setObjectName(QStringLiteral("streamStatsPanel"));
    streamStats->setStyleSheet(QStringLiteral("QWidget#streamStatsPanel { background:#0F172A; border:1px solid #26354F; border-radius:5px; }"));
    auto *streamStatsLayout = new QHBoxLayout(streamStats);
    streamStatsLayout->setContentsMargins(10, 8, 10, 8);
    streamStatsLayout->setSpacing(10);
    streamStatsLayout->addWidget(new QLabel(QStringLiteral("pipeline: rtspsrc -> depay -> parse -> hwdecode -> Qt surface"), streamStats));
    streamStatsLayout->addStretch();
    streamStatsLayout->addWidget(new QLabel(QStringLiteral("target latency < 200 ms"), streamStats));
    streamStats->setStyleSheet(streamStats->styleSheet() + QStringLiteral("QLabel { color:#A9B7C7; font-size:11px; }"));
    canvasLayout->addWidget(streamStats);

    m_videoErrorBanner = new QLabel(QStringLiteral("流错误: 无，主链路待命"), canvas);
    m_videoErrorBanner->setObjectName(QStringLiteral("videoErrorBanner"));
    m_videoErrorBanner->setStyleSheet(QStringLiteral("color:#F8E5BD;background:#2D2518;border:1px solid #8B5E16;border-radius:4px;padding:7px 9px;font-weight:700;"));
    m_videoErrorBanner->setWordWrap(true);
    canvasLayout->addWidget(m_videoErrorBanner);

    videoLayout->addWidget(canvas, 1);
    body->addWidget(videoPanel, 3);

    auto *rightColumn = new QWidget(content);
    rightColumn->setObjectName(QStringLiteral("visionRightColumn"));
    rightColumn->setMinimumWidth(360);
    rightColumn->setMaximumWidth(420);
    auto *right = new QVBoxLayout(rightColumn);
    right->setContentsMargins(0, 0, 0, 0);
    right->setSpacing(12);

    auto *capturePanel = UiFactory::panel(QStringLiteral("采集控制"), rightColumn);
    auto *captureLayout = new QGridLayout(capturePanel);
    captureLayout->setContentsMargins(14, 22, 14, 14);
    captureLayout->setHorizontalSpacing(8);
    captureLayout->setVerticalSpacing(8);
    auto *yolo = new QCheckBox(QStringLiteral("YOLO 叠加"), capturePanel);
    yolo->setChecked(true);
    auto *cameraOpen = UiFactory::statusPill(QStringLiteral("相机权限: 全部入口开放"), Severity::Success, capturePanel);
    cameraOpen->setWordWrap(true);
    auto *snapshot = UiFactory::button(QStringLiteral("拍照"), QStringLiteral("ghost"), capturePanel);
    auto *record = UiFactory::button(QStringLiteral("开始录像"), QStringLiteral("ghost"), capturePanel);
    record->setObjectName(QStringLiteral("recordVideoButton"));
    auto *dataset = UiFactory::button(QStringLiteral("四路同步采集"), QStringLiteral("primary"), capturePanel);
    captureLayout->addWidget(cameraOpen, 0, 0, 1, 2);
    captureLayout->addWidget(yolo, 1, 0, 1, 2);
    captureLayout->addWidget(snapshot, 2, 0);
    captureLayout->addWidget(record, 2, 1);
    captureLayout->addWidget(dataset, 3, 0, 1, 2);
    right->addWidget(capturePanel);

    connect(snapshot, &QPushButton::clicked, this, [this]() { submitCapture(QStringLiteral("拍照"), QStringLiteral("snapshot")); });
    connect(record, &QPushButton::clicked, this, [this, record]() {
        m_recording = !m_recording;
        record->setText(m_recording ? QStringLiteral("停止录像") : QStringLiteral("开始录像"));
        submitCapture(m_recording ? QStringLiteral("录像开始") : QStringLiteral("录像停止"),
                      m_recording ? QStringLiteral("record_start") : QStringLiteral("record_stop"));
    });
    connect(dataset, &QPushButton::clicked, this, [this]() { submitCapture(QStringLiteral("四路同步采集"), QStringLiteral("dataset_capture_sync")); });

    auto *thumbPanel = UiFactory::panel(QStringLiteral("多相机切换"), rightColumn);
    auto *thumbLayout = new QGridLayout(thumbPanel);
    thumbLayout->setContentsMargins(14, 22, 14, 14);
    thumbLayout->setSpacing(8);
    m_cameraGroup = new QButtonGroup(this);
    m_cameraGroup->setExclusive(true);
    const QStringList names = {QStringLiteral("前置"), QStringLiteral("场景"), QStringLiteral("3D RGB"), QStringLiteral("深度"), QStringLiteral("IR"), QStringLiteral("后置")};
    for (int i = 0; i < names.size(); ++i) {
        auto *btn = new QPushButton(names[i], thumbPanel);
        btn->setObjectName(QStringLiteral("cameraThumbButton"));
        btn->setCheckable(true);
        btn->setMinimumHeight(52);
        btn->setMaximumHeight(66);
        btn->setStyleSheet(QStringLiteral("QPushButton { background: #F8FAFC; color: #334155; border: 1px solid #CBD5E1; border-radius: 5px; font-weight: 600; }"
                                          "QPushButton[cameraState=live] { background:#EAF7F2;color:#12644F;border-color:#8CCBB8; }"
                                          "QPushButton[cameraState=stale] { background:#FFF5DF;color:#9A5A00;border-color:#E9C779; }"
                                          "QPushButton[cameraState=offline] { background:#FDEEEE;color:#A72E36;border-color:#E9A7AC; }"
                                          "QPushButton:checked { background: #E8F0FE; color: #1F6FEB; border: 2px solid #1F6FEB; }"));
        m_cameraGroup->addButton(btn, i);
        thumbLayout->addWidget(btn, i / 2, i % 2);
    }
    connect(m_cameraGroup, &QButtonGroup::idClicked, this, &VisionDataPage::selectCamera);
    right->addWidget(thumbPanel);

    auto *cameraPanel = UiFactory::panel(QStringLiteral("相机状态"), rightColumn);
    auto *cameraLayout = new QVBoxLayout(cameraPanel);
    cameraLayout->setContentsMargins(14, 22, 14, 14);
    m_cameraTable = UiFactory::table({QStringLiteral("相机"), QStringLiteral("传输"), QStringLiteral("FPS"), QStringLiteral("延迟"), QStringLiteral("状态")}, cameraPanel);
    m_cameraTable->setObjectName(QStringLiteral("cameraStatusTable"));
    tuneDataTable(m_cameraTable, 190, 340);
    cameraLayout->addWidget(m_cameraTable);
    right->addWidget(cameraPanel, 1);

    body->addWidget(rightColumn, 2);
    contentLayout->addWidget(topWorkspace, 2);

    auto *bottomWorkspace = new QWidget(content);
    bottomWorkspace->setObjectName(QStringLiteral("visionDataTablesRow"));
    auto *bottom = new QHBoxLayout(bottomWorkspace);
    bottom->setContentsMargins(0, 0, 0, 0);
    bottom->setSpacing(16);

    auto *detectionPanel = UiFactory::panel(QStringLiteral("YOLO 检测列表"), bottomWorkspace);
    auto *detectionLayout = new QVBoxLayout(detectionPanel);
    detectionLayout->setContentsMargins(14, 22, 14, 14);
    m_detectionTable = UiFactory::table({QStringLiteral("类别"), QStringLiteral("置信度"), QStringLiteral("相机"), QStringLiteral("框")}, detectionPanel);
    m_detectionTable->setObjectName(QStringLiteral("detectionTable"));
    tuneDataTable(m_detectionTable, 170, 500);
    detectionLayout->addWidget(m_detectionTable);
    bottom->addWidget(detectionPanel, 1);

    auto *datasetPanel = UiFactory::panel(QStringLiteral("数据集采集记录"), bottomWorkspace);
    auto *datasetLayout = new QVBoxLayout(datasetPanel);
    datasetLayout->setContentsMargins(14, 22, 14, 14);
    m_datasetTable = UiFactory::table({QStringLiteral("时间"), QStringLiteral("设备"), QStringLiteral("任务"), QStringLiteral("相机"), QStringLiteral("内容")}, datasetPanel);
    m_datasetTable->setObjectName(QStringLiteral("datasetTable"));
    tuneDataTable(m_datasetTable, 170, 520);
    datasetLayout->addWidget(m_datasetTable);
    bottom->addWidget(datasetPanel, 1);
    contentLayout->addWidget(bottomWorkspace, 1);

    scroll->setWidget(content);
    root->addWidget(scroll, 1);

    connect(context.gateway, &PlatformGateway::camerasUpdated, this, [this](const QVector<CameraInfo> &cameras) {
        if (isMounted()) {
            refreshCameras(cameras);
        }
    });
    connect(context.gateway, &PlatformGateway::activeDeviceChanged, this, [this](const QString &deviceId) {
        ++m_frameGeneration;
        m_frameInFlight = false;
        m_cameras.clear();
        m_videoFrame->clear();
        m_videoFrame->setProperty("hasFrame", false);
        m_videoTitle->setText(QStringLiteral("%1 · 等待实时相机").arg(deviceId));
        m_videoStatus->setText(QStringLiteral("正在读取所选设备状态；不会显示上一台设备的缓存帧"));
        m_videoErrorBanner->setText(QStringLiteral("设备已切换到 %1，等待对应网关、状态桥和相机桥").arg(deviceId));
    });
    connect(yolo, &QCheckBox::toggled, this, [this](bool enabled) {
        m_yoloOverlay = enabled;
        requestCurrentFrame();
    });

    m_frameNetwork = new QNetworkAccessManager(this);
    m_frameTimer = new QTimer(this);
    m_frameTimer->setInterval(125);
    connect(m_frameTimer, &QTimer::timeout, this, &VisionDataPage::requestCurrentFrame);
}

void VisionDataPage::mount()
{
    BasePage::mount();
    refreshCameras(ctx().gateway->cameras());
    if (auto *button = m_cameraGroup->button(m_currentCamera)) {
        button->setChecked(true);
    }
    selectCamera(m_currentCamera);
    m_frameTimer->start();
    requestCurrentFrame();
}

void VisionDataPage::unmount()
{
    BasePage::unmount();
    m_frameTimer->stop();
    m_videoStatus->setText(QStringLiteral("视图已切走，主流已释放"));
}

void VisionDataPage::refreshCameras(const QVector<CameraInfo> &cameras)
{
    m_cameras = cameras;
    QVector<QStringList> rows;
    for (int i = 0; i < cameras.size(); ++i) {
        const auto &camera = cameras[i];
        rows.push_back({camera.name,
                        camera.transport.isEmpty() ? QStringLiteral("--") : camera.transport,
                        QString::number(camera.fps, 'f', 1),
                        camera.live || camera.cached ? QStringLiteral("%1 ms").arg(camera.latencyMs) : QStringLiteral("--"),
                        camera.status});
        if (auto *button = m_cameraGroup->button(i)) {
            const QString state = camera.live && !camera.stale ? QStringLiteral("live")
                                                               : camera.cached ? QStringLiteral("stale") : QStringLiteral("offline");
            button->setProperty("cameraState", state);
            button->setText(camera.live && !camera.stale
                                ? QStringLiteral("%1\n%2 FPS").arg(camera.name).arg(camera.fps, 0, 'f', 1)
                                : QStringLiteral("%1\n%2").arg(camera.name, camera.status));
            button->setToolTip(camera.error.isEmpty() ? QStringLiteral("%1 · %2 · %3").arg(camera.protocol, camera.resolution, camera.transport)
                                                       : camera.error);
            button->style()->unpolish(button);
            button->style()->polish(button);
        }
    }
    UiFactory::setRows(m_cameraTable, rows);
    selectCamera(qBound(0, m_currentCamera, qMax(0, m_cameras.size() - 1)));
}

void VisionDataPage::selectCamera(int index)
{
    if (m_cameras.isEmpty() || index < 0 || index >= m_cameras.size()) {
        return;
    }

    m_currentCamera = index;
    const auto camera = m_cameras[index];
    if (m_videoFrame->property("cameraId").toString() != camera.id) {
        m_videoFrame->setProperty("cameraId", camera.id);
        m_videoFrame->setProperty("hasFrame", false);
        m_videoFrame->clear();
        m_videoFrame->setText(QStringLiteral("正在切换到 %1...").arg(camera.name));
    }
    m_videoTitle->setText(QStringLiteral("%1 · DGX 视觉通道").arg(camera.name));
    m_videoStatus->setText(QStringLiteral("%1 | %2 | %3 FPS | latency %4 ms | %5 | %6")
                               .arg(camera.protocol, camera.resolution, QString::number(camera.fps, 'f', 1),
                                    QString::number(camera.latencyMs), camera.transport, camera.status));
    m_videoProtocolBadge->setText(QStringLiteral("协议: %1").arg(camera.protocol));
    if (camera.protocol.contains(QStringLiteral("RTSP"))) {
        m_videoFallbackBadge->setText(QStringLiteral("降级: MJPEG / snapshot standby"));
    } else if (camera.protocol.contains(QStringLiteral("MJPEG"))) {
        m_videoFallbackBadge->setText(QStringLiteral("降级: snapshot active"));
    } else {
        m_videoFallbackBadge->setText(QStringLiteral("降级: snapshot only"));
    }
    const QString age = camera.stale ? QStringLiteral("%1 s").arg(camera.unchangedSeconds, 0, 'f', 1)
                                     : camera.live ? QStringLiteral("%1 ms").arg(camera.latencyMs)
                                                   : QStringLiteral("无实时帧");
    m_videoFrameAgeLabel->setText(QStringLiteral("帧龄: %1").arg(age));
    if (!camera.live && !camera.cached) {
        m_videoErrorBanner->setText(QStringLiteral("源错误: %1 无可用帧。%2").arg(camera.name, camera.error));
    } else if (camera.stale) {
        m_videoErrorBanner->setText(QStringLiteral("过期缓存: %1 已 %2 秒未更新；仅用于故障证据，不标记为实时。%3")
                                        .arg(camera.name).arg(camera.unchangedSeconds, 0, 'f', 1).arg(camera.error));
    } else if (!camera.live || camera.latencyMs > 220) {
        m_videoErrorBanner->setText(QStringLiteral("流降级: 当前为 %1，数据源恢复后自动切回实时状态").arg(camera.protocol));
    } else {
        m_videoErrorBanner->setText(QStringLiteral("流状态: 主链路正常，帧序 #%1，硬解码监控中").arg(camera.frameSeq));
    }
    refreshDetections(camera.id);
    requestCurrentFrame();
}

void VisionDataPage::refreshDetections(const QString &cameraId)
{
    QVector<QStringList> rows;
    for (const auto &detection : ctx().gateway->detections(cameraId)) {
        rows.push_back({detection.label, QStringLiteral("%1%").arg(qRound(detection.confidence * 100.0)), detection.cameraId, detection.box});
    }
    UiFactory::setRows(m_detectionTable, rows);

    UiFactory::setRows(m_datasetTable, {
        {QStringLiteral("14:30:18"), QStringLiteral("ginger_01"), QStringLiteral("task-0721"), QStringLiteral("front"), QStringLiteral("snapshot + odom + scan")},
        {QStringLiteral("14:29:42"), QStringLiteral("ginger_01"), QStringLiteral("task-0721"), QStringLiteral("scene/rgb3d/depth/ir"), QStringLiteral("sync capture")},
        {QStringLiteral("14:22:09"), QStringLiteral("ginger_lab"), QStringLiteral("task-0718"), QStringLiteral("rear"), QStringLiteral("record clip")}
    });
}

void VisionDataPage::submitCapture(const QString &label, const QString &functionName)
{
    ctx().stateMachine->startCapture();
    QVariantMap params;
    if (!m_cameras.isEmpty() && m_currentCamera >= 0 && m_currentCamera < m_cameras.size()) {
        params.insert(QStringLiteral("camera_id"), m_cameras[m_currentCamera].id);
    }
    ctx().actionClient->submitPlatformAction(label, functionName, params, ActionPriority::P3, ctx().gateway->activeDeviceId());
    QTimer::singleShot(550, this, [this]() {
        ctx().stateMachine->stopCapture();
    });
}

void VisionDataPage::requestCurrentFrame()
{
    if (!isMounted() || m_frameInFlight || m_cameras.isEmpty() || m_currentCamera < 0 || m_currentCamera >= m_cameras.size()) {
        return;
    }
    const auto camera = m_cameras[m_currentCamera];
    const QString cameraId = camera.id;
    if (!camera.live && !camera.cached) {
        m_videoFrame->clear();
        m_videoFrame->setProperty("hasFrame", false);
        m_videoFrame->setText(QStringLiteral("%1 暂无图像\nGinger 数据源返回错误，DGX 不重复拉取 500 响应").arg(camera.name));
        return;
    }
    if (camera.stale && m_videoFrame->property("hasFrame").toBool()) {
        return;
    }
    const QString activeDevice = ctx().gateway->activeDeviceId();
    const QString endpoint = ctx().gateway->endpointForDevice(activeDevice);
    if (endpoint.isEmpty()) {
        return;
    }
    m_frameInFlight = true;
    const quint64 generation = m_frameGeneration;
    const QString cameraPath = QStringLiteral("/api/fleet/%1/camera/%2.jpg").arg(activeDevice, cameraId);
    QNetworkRequest request(QUrl(QStringLiteral("%1%2?t=%3")
                                     .arg(endpoint, cameraPath, QString::number(QDateTime::currentMSecsSinceEpoch()))));
    request.setRawHeader("Cache-Control", "no-cache");
    request.setTransferTimeout(2500);
    auto *reply = m_frameNetwork->get(request);
    connect(reply, &QNetworkReply::finished, this, [this, reply, cameraId, activeDevice, cameraPath, generation]() {
        m_frameInFlight = false;
        const QByteArray bytes = reply->readAll();
        const bool ok = reply->error() == QNetworkReply::NoError;
        reply->deleteLater();
        if (generation != m_frameGeneration || activeDevice != ctx().gateway->activeDeviceId()) return;
        QImage image;
        if (!ok || !image.loadFromData(bytes)) {
            if (!m_videoFrame->property("hasFrame").toBool()) {
                m_videoFrame->setText(QStringLiteral("%1 相机帧不可用\nDGX 路由: %2").arg(activeDevice, cameraPath));
            }
            return;
        }

        if (m_yoloOverlay) {
            QPainter painter(&image);
            painter.setRenderHint(QPainter::Antialiasing);
            QPen pen(QColor(QStringLiteral("#35D3A4")));
            pen.setWidth(qMax(2, image.width() / 320));
            painter.setPen(pen);
            QFont font(QStringLiteral("Microsoft YaHei UI"));
            font.setPixelSize(qMax(13, image.width() / 45));
            font.setBold(true);
            painter.setFont(font);
            for (const auto &detection : ctx().gateway->detections(cameraId)) {
                const QStringList coords = detection.box.split(QLatin1Char(','));
                if (coords.size() != 4) continue;
                const QRect rect(QPoint(qRound(coords[0].toDouble()), qRound(coords[1].toDouble())),
                                 QPoint(qRound(coords[2].toDouble()), qRound(coords[3].toDouble())));
                painter.drawRect(rect.normalized());
                const QString label = QStringLiteral("%1 %2%").arg(detection.label).arg(qRound(detection.confidence * 100.0));
                const QRect textRect(rect.left(), qMax(0, rect.top() - 30), qMax(160, rect.width()), 30);
                painter.fillRect(textRect, QColor(12, 37, 30, 210));
                painter.setPen(Qt::white);
                painter.drawText(textRect.adjusted(6, 0, -4, 0), Qt::AlignVCenter | Qt::AlignLeft, label);
                painter.setPen(pen);
            }
        }
        const QPixmap pixmap = QPixmap::fromImage(image);
        m_videoFrame->setPixmap(pixmap.scaled(m_videoFrame->size(), Qt::KeepAspectRatio, Qt::SmoothTransformation));
        m_videoFrame->setProperty("hasFrame", true);
        const auto cameraIt = std::find_if(m_cameras.cbegin(), m_cameras.cend(), [cameraId](const CameraInfo &item) { return item.id == cameraId; });
        const bool stale = cameraIt != m_cameras.cend() && cameraIt->stale;
        m_videoTitle->setText(stale ? QStringLiteral("%1 · DGX 过期缓存证据").arg(cameraId)
                                    : QStringLiteral("%1 · DGX 实时帧").arg(cameraId));
        m_videoErrorBanner->setText(stale ? QStringLiteral("过期缓存仅显示一次，等待 Ginger 数据源恢复后再继续拉流")
                                          : QStringLiteral("流状态: DGX JPEG 拉流正常，单请求背压防止缓存堆积"));
    });
}
