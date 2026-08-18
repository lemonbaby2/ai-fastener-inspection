#include "modelspage.h"

#include <QAbstractItemView>
#include <QCheckBox>
#include <QComboBox>
#include <QDoubleSpinBox>
#include <QFile>
#include <QFileDialog>
#include <QFileInfo>
#include <QGridLayout>
#include <QGroupBox>
#include <QHeaderView>
#include <QHBoxLayout>
#include <QLabel>
#include <QLineEdit>
#include <QHttpMultiPart>
#include <QJsonDocument>
#include <QJsonObject>
#include <QMessageBox>
#include <QNetworkAccessManager>
#include <QNetworkReply>
#include <QNetworkRequest>
#include <QPushButton>
#include <QScrollArea>
#include <QSizePolicy>
#include <QTableWidget>
#include <QTextEdit>
#include <QVBoxLayout>

#include "services/actionclient.h"
#include "services/auditclient.h"
#include "services/platformgateway.h"
#include "ui/uifactory.h"

namespace {

bool motionGateOpen(const PageContext &context)
{
    if (!context.gateway || !context.gateway->runtimeArmed() || !context.gateway->bridgeOnline()) return false;
    const QString activeId = context.gateway->activeDeviceId();
    for (const auto &device : context.gateway->devices()) {
        if (device.id == activeId) return device.identityVerified;
    }
    return false;
}

void tuneModelTable(QTableWidget *table, int minimumHeight, int minimumWidth)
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

struct VoiceActionTemplate {
    QString phrase;
    QString action;
    QString api;
};

QVector<VoiceActionTemplate> fieldVoiceActions()
{
    return {
        {QStringLiteral("停止"), QStringLiteral("stop"), QStringLiteral("ginger.stop()")},
        {QStringLiteral("急停"), QStringLiteral("emergency_stop"), QStringLiteral("ginger.emergency_stop()")},
        {QStringLiteral("解锁"), QStringLiteral("unlock"), QStringLiteral("ginger.execute('解锁')")},
        {QStringLiteral("锁定"), QStringLiteral("lock"), QStringLiteral("ginger.execute('锁定')")},
        {QStringLiteral("向左转"), QStringLiteral("turn_left"), QStringLiteral("ginger.execute('向左转')")},
        {QStringLiteral("向右转"), QStringLiteral("turn_right"), QStringLiteral("ginger.execute('向右转')")},
        {QStringLiteral("原地左转15度"), QStringLiteral("rotate_left_15"), QStringLiteral("ginger.turn_left(15)")},
        {QStringLiteral("原地右转15度"), QStringLiteral("rotate_right_15"), QStringLiteral("ginger.turn_right(15)")},
        {QStringLiteral("向左平移"), QStringLiteral("strafe_left"), QStringLiteral("ginger.strafe_left()")},
        {QStringLiteral("向右平移"), QStringLiteral("strafe_right"), QStringLiteral("ginger.strafe_right()")},
        {QStringLiteral("低速前进"), QStringLiteral("move_forward_slow"), QStringLiteral("ginger.execute('低速前进')")},
        {QStringLiteral("中速前进"), QStringLiteral("move_forward_normal"), QStringLiteral("ginger.execute('中速前进')")},
        {QStringLiteral("点头"), QStringLiteral("nod"), QStringLiteral("ginger.nod()")},
        {QStringLiteral("向右点头"), QStringLiteral("nodright"), QStringLiteral("ginger.execute('向右点头')")},
        {QStringLiteral("向左点头"), QStringLiteral("nodleft"), QStringLiteral("ginger.execute('向左点头')")},
        {QStringLiteral("弯腰"), QStringLiteral("bend"), QStringLiteral("ginger.execute('弯腰')")},
        {QStringLiteral("摇头"), QStringLiteral("shake"), QStringLiteral("ginger.execute('摇头')")},
        {QStringLiteral("鞠躬"), QStringLiteral("bow"), QStringLiteral("ginger.execute('鞠躬')")},
        {QStringLiteral("打招呼"), QStringLiteral("greet"), QStringLiteral("ginger.wave()")},
        {QStringLiteral("握手"), QStringLiteral("handshake"), QStringLiteral("ginger.handshake()")},
        {QStringLiteral("欢迎"), QStringLiteral("welcome"), QStringLiteral("ginger.execute('欢迎')")},
        {QStringLiteral("再见"), QStringLiteral("bye"), QStringLiteral("ginger.execute('再见')")},
        {QStringLiteral("举手"), QStringLiteral("handsup"), QStringLiteral("ginger.execute('举手')")},
        {QStringLiteral("拥抱"), QStringLiteral("hug"), QStringLiteral("ginger.execute('拥抱')")}
    };
}

bool isRemovedNavigationCommand(const CommandInfo &command)
{
    const QString value = QStringLiteral("%1 %2 %3").arg(command.id, command.phrase, command.action).toLower();
    const QStringList markers = {QStringLiteral("navigation"), QStringLiteral("navigate"), QStringLiteral("slam"),
                                 QStringLiteral("mapping"), QStringLiteral("waypoint"), QStringLiteral("patrol"),
                                 QStringLiteral("return_home"), QStringLiteral("建图"), QStringLiteral("导航"),
                                 QStringLiteral("定位"), QStringLiteral("巡航"), QStringLiteral("航点")};
    for (const auto &marker : markers) {
        if (value.contains(marker)) return true;
    }
    return false;
}

} // namespace

ModelsPage::ModelsPage(const PageContext &context, QWidget *parent)
    : BasePage(QStringLiteral("models"), QStringLiteral("模型与智能"), context, parent)
{
    auto *root = new QVBoxLayout(this);
    root->setContentsMargins(18, 16, 18, 16);
    root->setSpacing(12);
    root->addWidget(UiFactory::pageTitle(QStringLiteral("模型与智能"), QStringLiteral("自然语音动作、SenseVoice/Whisper、学生二次编程 SDK 和 YOLO 配置"), this));

    auto *scroll = new QScrollArea(this);
    scroll->setObjectName(QStringLiteral("modelsScrollArea"));
    scroll->setWidgetResizable(true);
    scroll->setHorizontalScrollBarPolicy(Qt::ScrollBarAsNeeded);
    scroll->setVerticalScrollBarPolicy(Qt::ScrollBarAsNeeded);

    auto *content = new QWidget(scroll);
    content->setObjectName(QStringLiteral("modelsContent"));
    content->setMinimumWidth(1120);
    auto *contentLayout = new QVBoxLayout(content);
    contentLayout->setContentsMargins(6, 4, 6, 6);
    contentLayout->setSpacing(14);

    auto *evidenceStrip = new QWidget(content);
    evidenceStrip->setObjectName(QStringLiteral("modelEvidenceStrip"));
    auto *evidenceLayout = new QHBoxLayout(evidenceStrip);
    evidenceLayout->setContentsMargins(0, 0, 0, 0);
    evidenceLayout->setSpacing(12);
    evidenceLayout->addWidget(UiFactory::metricTile(QStringLiteral("DGX 语音方向"),
                                                    QStringLiteral("8/8"),
                                                    QStringLiteral("V10 小样本回归，不代表通用准确率"),
                                                    Severity::Success,
                                                    evidenceStrip));
    evidenceLayout->addWidget(UiFactory::metricTile(QStringLiteral("Jetson .203"),
                                                    QStringLiteral("离线"),
                                                    QStringLiteral("本轮未连通，TensorRT 需本机重建"),
                                                    Severity::Warning,
                                                    evidenceStrip));
    evidenceLayout->addWidget(UiFactory::metricTile(QStringLiteral("YOLO 视觉"),
                                                    QStringLiteral("在线"),
                                                    QStringLiteral("COCO 80 类，等待实时相机复测"),
                                                    Severity::Info,
                                                    evidenceStrip));
    evidenceLayout->addWidget(UiFactory::metricTile(QStringLiteral("命令模型"),
                                                    QStringLiteral("在线"),
                                                    QStringLiteral("确定性动作白名单与安全仲裁"),
                                                    Severity::Success,
                                                    evidenceStrip));
    contentLayout->addWidget(evidenceStrip);

    auto *top = new QWidget(content);
    auto *topLayout = new QHBoxLayout(top);
    topLayout->setContentsMargins(0, 0, 0, 0);
    topLayout->setSpacing(16);

    auto *nlPanel = UiFactory::panel(QStringLiteral("自然语言任务"), top);
    nlPanel->setObjectName(QStringLiteral("naturalLanguageTaskPanel"));
    auto *nlLayout = new QVBoxLayout(nlPanel);
    nlLayout->setContentsMargins(14, 22, 14, 14);
    auto *input = new QLineEdit(nlPanel);
    input->setObjectName(QStringLiteral("naturalLanguageInput"));
    input->setPlaceholderText(QStringLiteral("例如：让 Ginger 观察前方并生成视觉摘要"));
    auto *commandBox = new QComboBox(nlPanel);
    commandBox->setObjectName(QStringLiteral("liveCommandComboBox"));
    commandBox->setMinimumHeight(38);
    const auto voiceActions = fieldVoiceActions();
    for (int i = 0; i < voiceActions.size(); ++i) {
        const auto &item = voiceActions[i];
        commandBox->addItem(QStringLiteral("%1  %2  ·  %3")
                                .arg(i + 1, 2, 10, QLatin1Char('0'))
                                .arg(item.phrase, item.action),
                            i);
    }
    auto *dryRun = new QCheckBox(QStringLiteral("现场执行：选中后由 DGX 安全门仲裁并发送给 Ginger"), nlPanel);
    dryRun->setObjectName(QStringLiteral("dryRunSwitch"));
    dryRun->setChecked(true);
    auto *buttons = new QHBoxLayout();
    auto *parseButton = UiFactory::button(QStringLiteral("解析命令"), QStringLiteral("primary"), nlPanel);
    auto *confirmButton = UiFactory::button(QStringLiteral("执行选中动作"), QStringLiteral("warning"), nlPanel);
    auto *cancelButton = UiFactory::button(QStringLiteral("取消任务"), QStringLiteral("ghost"), nlPanel);
    parseButton->setObjectName(QStringLiteral("parseModelTaskButton"));
    confirmButton->setObjectName(QStringLiteral("confirmModelTaskButton"));
    cancelButton->setObjectName(QStringLiteral("cancelModelTaskButton"));
    buttons->addWidget(parseButton);
    buttons->addWidget(confirmButton);
    buttons->addWidget(cancelButton);
    buttons->addStretch();
    auto *taskStatus = UiFactory::statusPill(QStringLiteral("现场动作: 请选择命令"), Severity::Info, nlPanel);
    taskStatus->setObjectName(QStringLiteral("modelTaskStatusLabel"));
    auto *preview = new QTextEdit(nlPanel);
    preview->setObjectName(QStringLiteral("modelParsePreview"));
    preview->setReadOnly(true);
    preview->setMinimumHeight(140);
    preview->setPlainText(QStringLiteral("解析结果会进入确定性动作白名单，并由 DGX 安全门决定是否执行。"));
    nlLayout->addWidget(UiFactory::mutedLabel(QStringLiteral("内置 %1 条现场命令").arg(voiceActions.size()), nlPanel));
    nlLayout->addWidget(commandBox);
    nlLayout->addWidget(input);
    nlLayout->addWidget(dryRun);
    nlLayout->addLayout(buttons);
    nlLayout->addWidget(taskStatus);
    nlLayout->addWidget(preview, 1);
    topLayout->addWidget(nlPanel, 3);

    connect(commandBox, qOverload<int>(&QComboBox::currentIndexChanged), this, [this, input, preview, taskStatus, voiceActions, confirmButton](int index) {
        if (index < 0 || index >= voiceActions.size()) return;
        const auto item = voiceActions[index];
        const bool isStop = item.action == QStringLiteral("stop") || item.action == QStringLiteral("emergency_stop");
        confirmButton->setEnabled(isStop || motionGateOpen(ctx()));
        input->setText(item.phrase);
        preview->setPlainText(QStringLiteral("现场命令: %1\n确定性动作: %2\n学生 Python: %3\n执行链路: App -> Task Orchestrator -> DGX Safety Gate -> Ginger\n点击“执行选中动作”后真实提交；若链路或安全条件不满足会明确拒绝。")
                                  .arg(item.phrase, item.action, item.api));
        taskStatus->setText(QStringLiteral("现场动作: 已选择“%1”，等待执行").arg(item.phrase));
    });
    commandBox->setCurrentIndex(0);

    connect(parseButton, &QPushButton::clicked, this, [this, input, preview, taskStatus]() {
        const QString text = input->text().trimmed().isEmpty()
                                 ? QStringLiteral("观察前方并生成视觉摘要")
                                 : input->text().trimmed();
        preview->setPlainText(QStringLiteral("输入摘要: %1\n解析结果: command_parse_dry_run\n动作边界: 白名单 + safety gate\n执行状态: 仅生成建议，等待教师/开发者确认。").arg(text));
        taskStatus->setText(QStringLiteral("命令预览: 已解析，不执行"));
        ctx().actionClient->submitPlatformAction(QStringLiteral("自然语言解析"),
                                                 QStringLiteral("command_parse_dry_run"),
                                                 {{QStringLiteral("text"), text}},
                                                 ActionPriority::P4,
                                                 ctx().gateway->activeDeviceId());
    });
    connect(confirmButton, &QPushButton::clicked, this, [this, commandBox, input, dryRun, preview, taskStatus, voiceActions]() {
        const int index = commandBox->currentIndex();
        if (index < 0 || index >= voiceActions.size()) return;
        const auto item = voiceActions[index];
        if (item.action != QStringLiteral("stop") && item.action != QStringLiteral("emergency_stop") && !motionGateOpen(ctx())) {
            taskStatus->setText(QStringLiteral("现场动作：未发送，缺少运行时授权、身份验证或状态桥在线条件"));
            return;
        }
        const QString text = input->text().trimmed().isEmpty() ? item.phrase : input->text().trimmed();
        if (!dryRun->isChecked()) {
            taskStatus->setText(QStringLiteral("命令预览: 未勾选现场执行，动作未发送"));
            return;
        }
        taskStatus->setText(QStringLiteral("现场动作: 正在提交“%1”到 DGX 安全执行链").arg(text));
        preview->append(QStringLiteral("\n执行请求: 已附带人工确认，等待 DGX 返回 executed=true 或拒绝原因。"));
        m_lastLiveActionRequestId = ctx().actionClient->submitPlatformAction(
            text,
            QStringLiteral("command"),
            {{QStringLiteral("text"), text}, {QStringLiteral("confirmed"), true}},
            item.action == QStringLiteral("stop") || item.action == QStringLiteral("emergency_stop") ? ActionPriority::P0 : ActionPriority::P1,
            ctx().gateway->activeDeviceId());
    });
    connect(cancelButton, &QPushButton::clicked, this, [this, taskStatus]() {
        taskStatus->setText(QStringLiteral("模型任务: 已取消"));
        ctx().actionClient->submitAction(QStringLiteral("取消模型任务"), QStringLiteral("command_cancel"), ActionPriority::P2);
    });

    auto *rightStack = new QWidget(top);
    rightStack->setMinimumWidth(420);
    rightStack->setMaximumWidth(480);
    auto *rightLayout = new QVBoxLayout(rightStack);
    rightLayout->setContentsMargins(0, 0, 0, 0);
    rightLayout->setSpacing(14);

    auto *voicePanel = UiFactory::panel(QStringLiteral("SenseVoice / Whisper 语音任务"), rightStack);
    auto *voiceLayout = new QVBoxLayout(voicePanel);
    voiceLayout->setContentsMargins(14, 22, 14, 14);
    voiceLayout->addWidget(UiFactory::keyValueRow(QStringLiteral("ASR"), QStringLiteral("SenseVoice 优先 · Whisper 回退"), voicePanel));
    m_voiceStatus = UiFactory::statusPill(QStringLiteral("录音: 待命"), Severity::Info, voicePanel);
    m_voiceStatus->setObjectName(QStringLiteral("voiceStatusLabel"));
    auto *voiceButtons = new QHBoxLayout();
    auto *recordButton = UiFactory::button(QStringLiteral("开始录音"), QStringLiteral("danger"), voicePanel);
    recordButton->setObjectName(QStringLiteral("voiceRecordButton"));
    recordButton->setCheckable(true);
    recordButton->setToolTip(QStringLiteral("本机麦克风权限状态入口；当前 Release 优先使用音频文件上传到 DGX SenseVoice"));
    auto *uploadButton = UiFactory::button(QStringLiteral("上传音频"), QStringLiteral("ghost"), voicePanel);
    uploadButton->setObjectName(QStringLiteral("uploadAudioButton"));
    voiceButtons->addWidget(recordButton);
    voiceButtons->addWidget(uploadButton);
    voiceButtons->addStretch();
    voiceLayout->addWidget(m_voiceStatus);
    voiceLayout->addLayout(voiceButtons);
    m_voiceExecute = new QCheckBox(QStringLiteral("语音指令执行模式（识别后需确认；解锁状态下才可执行）"), voicePanel);
    m_voiceExecute->setObjectName(QStringLiteral("voiceExecuteCheckBox"));
    voiceLayout->addWidget(m_voiceExecute);
    rightLayout->addWidget(voicePanel);

    m_modelPreview = preview;
    m_liveActionStatus = taskStatus;
    connect(ctx().actionClient, &ActionClient::feedbackAdded, this, [this](const ActionFeedback &feedback) {
        if (!m_liveActionStatus || feedback.requestId != m_lastLiveActionRequestId) return;
        if (feedback.status == ActionStatus::Sending) {
            m_liveActionStatus->setText(QStringLiteral("现场动作: %1 已进入 DGX 队列").arg(feedback.label));
        } else if (feedback.status == ActionStatus::Completed) {
            m_liveActionStatus->setText(QStringLiteral("现场动作: %1 · 已执行 · %2 ms").arg(feedback.label).arg(feedback.elapsedMs));
        } else {
            m_liveActionStatus->setText(QStringLiteral("现场动作: %1 · 已拒绝：%2").arg(feedback.label, feedback.message));
        }
    });
    m_voiceNetwork = new QNetworkAccessManager(this);
    connect(recordButton, &QPushButton::toggled, this, [this, recordButton](bool recording) {
        recordButton->setText(recording ? QStringLiteral("停止录音") : QStringLiteral("开始录音"));
        if (qEnvironmentVariableIntValue("GINGER_DISABLE_AUDIO_CAPTURE") == 1) {
            m_voiceStatus->setText(recording ? QStringLiteral("录音测试模式: 已验证按钮和权限入口")
                                             : QStringLiteral("录音测试模式: 已停止"));
            return;
        }
        if (recording) {
            QString error;
            if (!m_voiceRecorder.start(&error)) {
                m_voiceStatus->setText(QStringLiteral("麦克风启动失败: %1").arg(error));
                recordButton->setChecked(false);
                return;
            }
            m_voiceStatus->setText(QStringLiteral("正在录音 · 16 kHz 单声道 WAV · 再次点击后上传 DGX"));
            return;
        }
        if (!m_voiceRecorder.isRecording()) return;
        QString error;
        const QString path = m_voiceRecorder.stop(&error);
        if (path.isEmpty()) {
            m_voiceStatus->setText(QStringLiteral("录音保存失败: %1").arg(error));
            return;
        }
        m_voiceStatus->setText(QStringLiteral("录音已保存，正在上传 DGX SenseVoice"));
        uploadVoiceFile(path);
    });
    connect(uploadButton, &QPushButton::clicked, this, [this]() {
        const QString path = QFileDialog::getOpenFileName(this, QStringLiteral("选择普通话、粤语或英语音频"), QString(), QStringLiteral("音频文件 (*.wav *.mp3 *.m4a *.webm *.ogg);;所有文件 (*)"));
        if (path.isEmpty()) return;
        uploadVoiceFile(path);
    });
    auto *safetyPanel = UiFactory::panel(QStringLiteral("模型安全边界"), rightStack);
    safetyPanel->setObjectName(QStringLiteral("modelSafetyBoundaryPanel"));
    auto *safetyLayout = new QVBoxLayout(safetyPanel);
    safetyLayout->setContentsMargins(14, 22, 14, 14);
    safetyLayout->setSpacing(8);
    safetyLayout->addWidget(UiFactory::statusPill(QStringLiteral("模型输出必须经过确定性动作白名单和安全门"), Severity::Info, safetyPanel));
    safetyLayout->addWidget(UiFactory::keyValueRow(QStringLiteral("动作链"), QStringLiteral("确定性白名单 + safety gate"), safetyPanel));
    safetyLayout->addWidget(UiFactory::keyValueRow(QStringLiteral("审计"), QStringLiteral("记录输入/输出摘要，不记录敏感 token"), safetyPanel));
    rightLayout->addWidget(safetyPanel);

    auto *yoloPanel = UiFactory::panel(QStringLiteral("YOLO 配置"), rightStack);
    yoloPanel->setObjectName(QStringLiteral("yoloConfigPanel"));
    auto *yoloLayout = new QGridLayout(yoloPanel);
    yoloLayout->setContentsMargins(14, 22, 14, 14);
    yoloLayout->setHorizontalSpacing(10);
    yoloLayout->setVerticalSpacing(10);
    auto *confidence = new QDoubleSpinBox(yoloPanel);
    confidence->setObjectName(QStringLiteral("yoloConfidenceSpinBox"));
    confidence->setDecimals(2);
    confidence->setRange(0.10, 0.95);
    confidence->setSingleStep(0.05);
    confidence->setValue(0.45);
    auto *overlay = new QCheckBox(QStringLiteral("叠加检测框"), yoloPanel);
    overlay->setObjectName(QStringLiteral("yoloOverlayCheckbox"));
    overlay->setChecked(true);
    yoloLayout->addWidget(UiFactory::mutedLabel(QStringLiteral("置信度"), yoloPanel), 0, 0);
    yoloLayout->addWidget(confidence, 0, 1);
    yoloLayout->addWidget(overlay, 1, 0, 1, 2);
    yoloLayout->addWidget(UiFactory::statusPill(QStringLiteral("YOLO 结果仅用于视觉叠加和审计摘要"), Severity::Info, yoloPanel), 2, 0, 1, 2);
    rightLayout->addWidget(yoloPanel);
    topLayout->addWidget(rightStack, 2);
    contentLayout->addWidget(top, 1);

    auto *middle = new QWidget(content);
    auto *middleLayout = new QHBoxLayout(middle);
    middleLayout->setContentsMargins(0, 0, 0, 0);
    middleLayout->setSpacing(16);

    auto *summaryPanel = UiFactory::panel(QStringLiteral("模型任务摘要 / 审计预览"), middle);
    auto *summaryLayout = new QVBoxLayout(summaryPanel);
    summaryLayout->setContentsMargins(14, 22, 14, 14);
    m_taskSummaryTable = UiFactory::table({QStringLiteral("任务"), QStringLiteral("输入"), QStringLiteral("输出摘要"), QStringLiteral("审计类别")}, summaryPanel);
    m_taskSummaryTable->setObjectName(QStringLiteral("modelTaskSummaryTable"));
    tuneModelTable(m_taskSummaryTable, 170, 520);
    summaryLayout->addWidget(m_taskSummaryTable);
    middleLayout->addWidget(summaryPanel, 1);
    contentLayout->addWidget(middle, 1);

    auto *bottom = new QWidget(content);
    auto *bottomLayout = new QHBoxLayout(bottom);
    bottomLayout->setContentsMargins(0, 0, 0, 0);
    bottomLayout->setSpacing(16);
    auto *commandPanel = UiFactory::panel(QStringLiteral("%1 条现场语音动作库").arg(voiceActions.size()), bottom);
    auto *commandLayout = new QVBoxLayout(commandPanel);
    commandLayout->setContentsMargins(14, 22, 14, 14);
    auto *voiceGrid = new QGridLayout();
    voiceGrid->setHorizontalSpacing(8);
    voiceGrid->setVerticalSpacing(8);
    for (int i = 0; i < voiceActions.size(); ++i) {
        const auto item = voiceActions[i];
        auto *button = UiFactory::button(QStringLiteral("%1\n%2").arg(item.phrase, item.api), QStringLiteral("ghost"), commandPanel);
        button->setObjectName(QStringLiteral("fieldVoiceActionButton"));
        button->setMinimumHeight(46);
        button->setToolTip(QStringLiteral("调用底层封装动作 %1；不是裸 API，真实执行由 DGX 安全层最终决定").arg(item.action));
        const bool isStop = item.action == QStringLiteral("stop") || item.action == QStringLiteral("emergency_stop");
        button->setProperty("requiresMotionGate", !isStop);
        button->setEnabled(isStop || motionGateOpen(ctx()));
        voiceGrid->addWidget(button, i / 4, i % 4);
        connect(button, &QPushButton::clicked, this, [this, input, preview, taskStatus, item]() {
            if (item.action != QStringLiteral("stop") && item.action != QStringLiteral("emergency_stop") && !motionGateOpen(ctx())) {
                taskStatus->setText(QStringLiteral("语音动作：未发送，缺少运行时授权、身份验证或状态桥在线条件"));
                return;
            }
            input->setText(item.phrase);
            preview->setPlainText(QStringLiteral("自然语音模板: %1\n底层动作: %2\n学生 SDK: %3\n执行链路: App -> DGX command model -> Task Orchestrator -> Safety Gate -> Ginger\n状态: 已提交封装动作请求，等待 DGX 返回仲裁结果。")
                                      .arg(item.phrase, item.action, item.api));
            taskStatus->setText(QStringLiteral("语音动作: %1 / 已进入封装动作链").arg(item.phrase));
            m_lastLiveActionRequestId = ctx().actionClient->submitPlatformAction(
                item.phrase,
                QStringLiteral("command"),
                {{QStringLiteral("text"), item.phrase}, {QStringLiteral("confirmed"), true}},
                item.action == QStringLiteral("stop") || item.action == QStringLiteral("emergency_stop") ? ActionPriority::P0 : ActionPriority::P1,
                ctx().gateway->activeDeviceId());
        });
    }
    commandLayout->addLayout(voiceGrid);
    m_commandTable = UiFactory::table({QStringLiteral("ID"), QStringLiteral("短语"), QStringLiteral("动作"), QStringLiteral("边界")}, commandPanel);
    m_commandTable->setObjectName(QStringLiteral("commandLibraryTable"));
    tuneModelTable(m_commandTable, 220, 620);
    commandLayout->addWidget(m_commandTable);
    bottomLayout->addWidget(commandPanel, 1);

    auto *servicePanel = UiFactory::panel(QStringLiteral("学生二次编程 SDK 与模型服务状态"), bottom);
    auto *serviceLayout = new QVBoxLayout(servicePanel);
    serviceLayout->setContentsMargins(14, 22, 14, 14);
    auto *sdkSnippet = new QTextEdit(servicePanel);
    sdkSnippet->setObjectName(QStringLiteral("studentPythonSdkSnippet"));
    sdkSnippet->setReadOnly(true);
    sdkSnippet->setMaximumHeight(150);
    sdkSnippet->setStyleSheet(QStringLiteral("background:#0F172A;color:#DDE8F0;border:1px solid #26354F;border-radius:6px;font-family:Consolas,monospace;font-size:12px;padding:8px;"));
    sdkSnippet->setPlainText(QStringLiteral(
        "from ginger_dgx_client import GingerDGX\n"
        "ginger = GingerDGX('%1')\n"
        "result = ginger.execute('向左转')\n"
        "print(result['execution'])  # executed=true 才表示真实执行\n"
        "ginger.handshake()          # 调用封装动作，不拼裸 API\n"
        "ginger.snapshot(camera='front')\n"
        "print(ginger.detect(camera='sence'))").arg(ctx().gateway->platformEndpoint()));
    serviceLayout->addWidget(sdkSnippet);
    m_serviceTable = UiFactory::table({QStringLiteral("服务"), QStringLiteral("端点"), QStringLiteral("状态"), QStringLiteral("延迟")}, servicePanel);
    m_serviceTable->setObjectName(QStringLiteral("modelServiceTable"));
    tuneModelTable(m_serviceTable, 220, 480);
    serviceLayout->addWidget(m_serviceTable);
    bottomLayout->addWidget(servicePanel, 1);
    contentLayout->addWidget(bottom, 1);

    scroll->setWidget(content);
    root->addWidget(scroll, 1);
    connect(ctx().gateway, &PlatformGateway::connectionStateChanged, this, [this, commandBox, confirmButton, voiceActions](bool, bool, bool) {
        for (auto *button : findChildren<QPushButton *>(QStringLiteral("fieldVoiceActionButton"))) {
            button->setEnabled(!button->property("requiresMotionGate").toBool() || motionGateOpen(ctx()));
        }
        const int index = commandBox->currentIndex();
        if (index >= 0 && index < voiceActions.size()) {
            const auto &item = voiceActions[index];
            confirmButton->setEnabled(item.action == QStringLiteral("stop") || item.action == QStringLiteral("emergency_stop") || motionGateOpen(ctx()));
        }
    });
}

void ModelsPage::mount()
{
    BasePage::mount();
    refresh();
}

void ModelsPage::refresh()
{
    QVector<QStringList> commands;
    int templateIndex = 1;
    for (const auto &item : fieldVoiceActions()) {
        commands.push_back({QStringLiteral("voice_%1").arg(templateIndex++, 2, 10, QLatin1Char('0')),
                            item.phrase,
                            item.action,
                            QStringLiteral("开放实训按钮 + DGX safety gate")});
    }
    for (const auto &command : ctx().gateway->commandLibrary()) {
        if (isRemovedNavigationCommand(command)
            || command.id == QStringLiteral("move_forward_0_5m")
            || command.id == QStringLiteral("move_forward_1m")
            || command.id == QStringLiteral("move_backward_0_5m")
            || command.id == QStringLiteral("return_home")) {
            continue;
        }
        commands.push_back({command.id, command.phrase, command.action, command.state});
    }
    UiFactory::setRows(m_commandTable, commands);

    QVector<QStringList> services;
    for (const auto &service : ctx().gateway->services()) {
        services.push_back({service.name, service.endpoint, service.status, service.latency});
    }
    UiFactory::setRows(m_serviceTable, services);

    UiFactory::setRows(m_taskSummaryTable, {
        {QStringLiteral("SenseVoice/Whisper"), QStringLiteral("录音片段"), QStringLiteral("三语转写与结构化计划"), QStringLiteral("speech/model")},
        {QStringLiteral("VLM"), QStringLiteral("视觉问题 + 当前画面"), QStringLiteral("只读场景回答"), QStringLiteral("vlm")},
        {QStringLiteral("YOLO"), QStringLiteral("front frame"), QStringLiteral("person / tool / obstacle"), QStringLiteral("camera/model")}
    });
}

void ModelsPage::uploadVoiceFile(const QString &path)
{
    if (!m_voiceNetwork || !m_voiceStatus || !m_modelPreview) return;

    auto *multiPart = new QHttpMultiPart(QHttpMultiPart::FormDataType);
    QHttpPart audioPart;
    audioPart.setHeader(QNetworkRequest::ContentDispositionHeader,
                        QStringLiteral("form-data; name=\"audio\"; filename=\"%1\"").arg(QFileInfo(path).fileName()));
    auto *file = new QFile(path, multiPart);
    if (!file->open(QIODevice::ReadOnly)) {
        m_voiceStatus->setText(QStringLiteral("音频读取失败: %1").arg(path));
        multiPart->deleteLater();
        return;
    }
    audioPart.setBodyDevice(file);
    multiPart->append(audioPart);

    QNetworkRequest request(QUrl(ctx().gateway->endpointForDevice(ctx().gateway->activeDeviceId()) + QStringLiteral("/api/ai/voice")));
    const bool executeMode = m_voiceExecute && m_voiceExecute->isChecked();
    request.setRawHeader("X-Ginger-Execute", executeMode ? "true" : "false");
    const QString robotId = ctx().gateway->activeDeviceId();
    if (!robotId.isEmpty()) {
        request.setRawHeader("X-Ginger-Robot-Id", robotId.toUtf8());
    }
    request.setTransferTimeout(120000);
    m_voiceStatus->setText(executeMode ? QStringLiteral("正在上传并调用 DGX SenseVoice（执行模式）...")
                                       : QStringLiteral("正在上传并调用 DGX SenseVoice..."));
    if (ctx().auditClient) {
        ctx().auditClient->recordEvent(QStringLiteral("speech"), Severity::Info,
                                       QStringLiteral("audio"), robotId,
                                       QStringLiteral("上传音频并调用 SenseVoice/Whisper"),
                                       {{QStringLiteral("device_id"), robotId},
                                        {QStringLiteral("filename"), QFileInfo(path).fileName()},
                                        {QStringLiteral("execute"), executeMode}});
    }
    auto *reply = m_voiceNetwork->post(request, multiPart);
    multiPart->setParent(reply);
    connect(reply, &QNetworkReply::finished, this, [this, reply]() {
        const auto document = QJsonDocument::fromJson(reply->readAll());
        const QJsonObject root = document.object();
        const bool ok = reply->error() == QNetworkReply::NoError
                        && root.value(QStringLiteral("ok")).toBool(false);
        const QJsonObject task = root.value(QStringLiteral("task")).toObject();
        const QString state = task.value(QStringLiteral("state")).toString();
        const QString commandId = task.value(QStringLiteral("parse")).toObject()
                                      .value(QStringLiteral("command")).toObject()
                                      .value(QStringLiteral("command_id")).toString();
        const QString taskId = task.value(QStringLiteral("task_id")).toString();
        const QString reason = root.value(QStringLiteral("execution")).toObject().value(QStringLiteral("reason")).toString();
        m_modelPreview->setPlainText(QString::fromUtf8(document.toJson(QJsonDocument::Indented)));
        if (!ok) {
            m_voiceStatus->setText(QStringLiteral("语音处理失败: %1").arg(reason.isEmpty() ? reply->errorString() : reason));
        } else if (m_voiceExecute && m_voiceExecute->isChecked() && state == QStringLiteral("awaiting_confirmation")) {
            const QString transcript = root.value(QStringLiteral("model")).toObject().value(QStringLiteral("text")).toString();
            const auto choice = QMessageBox::question(this, QStringLiteral("语音指令确认"),
                QStringLiteral("识别到: “%1”\n指令: %2\n\n确认执行？").arg(transcript, commandId),
                QMessageBox::Yes | QMessageBox::No);
            if (choice == QMessageBox::Yes) {
                confirmVoiceTask(taskId, commandId);
            } else {
                m_voiceStatus->setText(QStringLiteral("已取消执行 %1").arg(commandId));
            }
        } else if (state == QStringLiteral("succeeded")) {
            m_voiceStatus->setText(QStringLiteral("✅ 语音指令执行完成: %1").arg(commandId));
        } else if (state == QStringLiteral("rejected") || state == QStringLiteral("failed")) {
            m_voiceStatus->setText(QStringLiteral("语音指令未执行: %1").arg(reason.isEmpty() ? state : reason));
        } else {
            m_voiceStatus->setText(QStringLiteral("语音转写完成 · 已生成结构化计划（未执行模式）"));
        }
        if (ctx().auditClient) {
            ctx().auditClient->recordEvent(QStringLiteral("speech"), ok ? Severity::Success : Severity::Danger,
                                           QStringLiteral("audio"), ctx().gateway->activeDeviceId(),
                                           ok ? QStringLiteral("SenseVoice/Whisper 处理完成") : QStringLiteral("SenseVoice/Whisper 处理失败"),
                                           {{QStringLiteral("device_id"), ctx().gateway->activeDeviceId()},
                                            {QStringLiteral("task_id"), taskId},
                                            {QStringLiteral("command_id"), commandId},
                                            {QStringLiteral("state"), state},
                                            {QStringLiteral("execute"), m_voiceExecute && m_voiceExecute->isChecked()}});
        }
        reply->deleteLater();
    });
}

void ModelsPage::confirmVoiceTask(const QString &taskId, const QString &commandId)
{
    if (!m_voiceNetwork || taskId.isEmpty()) return;
    QNetworkRequest request(QUrl(ctx().gateway->endpointForDevice(ctx().gateway->activeDeviceId())
                                 + QStringLiteral("/api/tasks/%1/confirm").arg(taskId)));
    request.setHeader(QNetworkRequest::ContentTypeHeader, QStringLiteral("application/json"));
    const QString robotId = ctx().gateway->activeDeviceId();
    if (!robotId.isEmpty()) {
        request.setRawHeader("X-Ginger-Robot-Id", robotId.toUtf8());
    }
    request.setTransferTimeout(180000);
    m_voiceStatus->setText(QStringLiteral("确认执行 %1 ...").arg(commandId));
    auto *reply = m_voiceNetwork->post(request, QByteArrayLiteral("{\"confirmation\":\"确认执行任务\"}"));
    connect(reply, &QNetworkReply::finished, this, [this, reply, commandId]() {
        const auto document = QJsonDocument::fromJson(reply->readAll());
        const QJsonObject root = document.object();
        const QJsonObject task = root.value(QStringLiteral("task")).toObject();
        const QString state = task.value(QStringLiteral("state")).toString();
        const bool executed = task.value(QStringLiteral("execution")).toObject().value(QStringLiteral("executed")).toBool(false);
        const QString reason = task.value(QStringLiteral("execution")).toObject().value(QStringLiteral("reason")).toString();
        m_modelPreview->setPlainText(QString::fromUtf8(document.toJson(QJsonDocument::Indented)));
        if (reply->error() == QNetworkReply::NoError && state == QStringLiteral("succeeded") && executed) {
            m_voiceStatus->setText(QStringLiteral("✅ %1 已执行完成").arg(commandId));
        } else {
            m_voiceStatus->setText(QStringLiteral("执行失败: %1").arg(reason.isEmpty() ? state : reason));
        }
        if (ctx().auditClient) {
            const bool ok = reply->error() == QNetworkReply::NoError && state == QStringLiteral("succeeded") && executed;
            ctx().auditClient->recordEvent(QStringLiteral("model"), ok ? Severity::Success : Severity::Danger,
                                           QStringLiteral("task"), commandId,
                                           ok ? QStringLiteral("语音任务确认执行完成") : QStringLiteral("语音任务确认执行失败"),
                                           {{QStringLiteral("command_id"), commandId},
                                            {QStringLiteral("state"), state},
                                            {QStringLiteral("executed"), executed}});
        }
        reply->deleteLater();
    });
}
