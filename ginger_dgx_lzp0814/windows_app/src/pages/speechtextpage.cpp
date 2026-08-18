#include "speechtextpage.h"

#include <QHBoxLayout>
#include <QHeaderView>
#include <QGroupBox>
#include <QLabel>
#include <QDateTime>
#include <QJsonDocument>
#include <QJsonObject>
#include <QNetworkAccessManager>
#include <QNetworkReply>
#include <QNetworkRequest>
#include <QPlainTextEdit>
#include <QPushButton>
#include <QStringList>
#include <QTableWidget>
#include <QVBoxLayout>

#include "services/auditclient.h"
#include "services/platformgateway.h"
#include "ui/uifactory.h"

namespace {

QString micStateText(const DeviceInfo &device)
{
    if (!device.online) {
        return QStringLiteral("USB 麦克风未挂载（请插入 Jetson USB 耳机/麦克风）");
    }
    return QStringLiteral("Jetson 主机在线 · USB 音频待现场确认");
}

QStringList modelBadgeLines()
{
    return {
        QStringLiteral("ASR · SenseVoice/Whisper 小模型 · 需设备实测"),
        QStringLiteral("TTS · Jetson 音频输出 · 需设备实测"),
        QStringLiteral("VLM · DGX 视觉语言服务 · 只读问答")
    };
}

} // namespace

SpeechTextPage::SpeechTextPage(const PageContext &context, QWidget *parent)
    : BasePage(QStringLiteral("speech_text"), QStringLiteral("语音与文本"), context, parent)
{
    auto *root = new QVBoxLayout(this);
    root->setContentsMargins(26, 20, 26, 22);
    root->setSpacing(12);
    root->addWidget(UiFactory::pageTitle(
        QStringLiteral("语音与文本"),
        QStringLiteral("SenseVoice/Whisper · VLM 视觉问答 · DGX 只读多模态对话"), this));

    m_safetyBanner = new QLabel(this);
    m_safetyBanner->setObjectName(QStringLiteral("speechSafetyBanner"));
    m_safetyBanner->setMinimumHeight(56);
    m_safetyBanner->setWordWrap(true);
    m_safetyBanner->setAlignment(Qt::AlignVCenter | Qt::AlignLeft);
    root->addWidget(m_safetyBanner);

    auto *badgeRow = new QHBoxLayout();
    badgeRow->setSpacing(10);
    m_micStatus = UiFactory::statusPill(QStringLiteral("麦克风: 等待"), Severity::Info, this);
    m_asrBadge = UiFactory::statusPill(QStringLiteral("ASR: 待机"), Severity::Info, this);
    m_ttsBadge = UiFactory::statusPill(QStringLiteral("TTS: 待机"), Severity::Info, this);
    m_vlmBadge = UiFactory::statusPill(QStringLiteral("VLM: 关闭"), Severity::Warning, this);
    badgeRow->addWidget(m_micStatus);
    badgeRow->addWidget(m_asrBadge);
    badgeRow->addWidget(m_ttsBadge);
    badgeRow->addWidget(m_vlmBadge);
    badgeRow->addStretch();
    root->addLayout(badgeRow);

    auto *body = new QHBoxLayout();
    body->setSpacing(16);

    auto *dialogPanel = UiFactory::panel(QStringLiteral("多模态对话上下文"), this);
    auto *dialogLayout = new QVBoxLayout(dialogPanel);
    m_sessionLog = new QPlainTextEdit(dialogPanel);
    m_sessionLog->setReadOnly(true);
    m_sessionLog->setMinimumHeight(220);
    m_sessionLog->setPlaceholderText(QStringLiteral("等待语音输入或文本输入…"));
    dialogLayout->addWidget(m_sessionLog);

    m_commandInput = new QPlainTextEdit(dialogPanel);
    m_commandInput->setPlaceholderText(QStringLiteral("输入文本命令或视觉描述，例如「这是哪个物体」「抓取杯子」"));
    m_commandInput->setMaximumHeight(70);
    dialogLayout->addWidget(m_commandInput);

    auto *buttonRow = new QHBoxLayout();
    buttonRow->setSpacing(8);
    m_simulateButton = UiFactory::button(QStringLiteral("填入视觉示例"), QStringLiteral("ghost"), dialogPanel);
    m_submitButton = UiFactory::button(QStringLiteral("发送文本"), QStringLiteral("primary"), dialogPanel);
    m_clearButton = UiFactory::button(QStringLiteral("清空上下文"), QStringLiteral("ghost"), dialogPanel);
    buttonRow->addWidget(m_simulateButton);
    buttonRow->addWidget(m_submitButton);
    buttonRow->addWidget(m_clearButton);
    buttonRow->addStretch();
    dialogLayout->addLayout(buttonRow);
    body->addWidget(dialogPanel, 3);

    auto *sidePanel = UiFactory::panel(QStringLiteral("意图与端点"), this);
    auto *sideLayout = new QVBoxLayout(sidePanel);
    m_intentTable = UiFactory::table(
        {QStringLiteral("时间"), QStringLiteral("用户"), QStringLiteral("意图"), QStringLiteral("动作")}, sidePanel);
    m_intentTable->setMinimumHeight(140);
    sideLayout->addWidget(m_intentTable);

    m_endpointTable = UiFactory::table(
        {QStringLiteral("模型"), QStringLiteral("部署"), QStringLiteral("状态"), QStringLiteral("备注")}, sidePanel);
    m_endpointTable->setMinimumHeight(170);
    sideLayout->addWidget(m_endpointTable);

    body->addWidget(sidePanel, 2);
    root->addLayout(body, 1);
    m_network = new QNetworkAccessManager(this);

    connect(m_simulateButton, &QPushButton::clicked, this, [this]() {
        simulateUtterance(QStringLiteral("（模拟）这是什么物体"));
    });
    connect(m_submitButton, &QPushButton::clicked, this, [this]() {
        const QString text = m_commandInput->toPlainText().trimmed();
        if (text.isEmpty()) {
            return;
        }
        submitTranscribedCommand(text);
        m_commandInput->clear();
    });
    connect(m_clearButton, &QPushButton::clicked, this, [this]() {
        m_sessionLog->clear();
        m_intentTable->setRowCount(0);
        m_recentIntents.clear();
        setPill(m_asrBadge, QStringLiteral("ASR: 待机"), Severity::Info);
        setPill(m_ttsBadge, QStringLiteral("TTS: 待机"), Severity::Info);
        if (ctx().auditClient) {
            ctx().auditClient->recordEvent(QStringLiteral("speech"), Severity::Info,
                                           QStringLiteral("conversation"), ctx().gateway->activeDeviceId(),
                                           QStringLiteral("清空语音与文本上下文"));
        }
    });
}

void SpeechTextPage::mount()
{
    BasePage::mount();
    refresh();
}

void SpeechTextPage::unmount()
{
    BasePage::unmount();
}

void SpeechTextPage::refresh()
{
    const QVector<DeviceInfo> devices = ctx().gateway ? ctx().gateway->devices() : QVector<DeviceInfo>{};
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
        primary.name = QStringLiteral("Ginger_01");
        primary.online = false;
    }
    const bool online = primary.online && ctx().gateway && ctx().gateway->bridgeOnline();
    setPill(m_micStatus, micStateText(primary), online ? Severity::Success : Severity::Warning);
    setPill(m_asrBadge, online ? QStringLiteral("ASR: 待机 · 等待唤醒词") : QStringLiteral("ASR: 离线"),
            online ? Severity::Success : Severity::Danger);
    setPill(m_ttsBadge, online ? QStringLiteral("TTS: 待机 · Jetson 推理") : QStringLiteral("TTS: 离线"),
            online ? Severity::Success : Severity::Danger);
    const auto services = ctx().gateway ? ctx().gateway->services() : QVector<ServiceStatus>{};
    auto serviceState = [&services](const QStringList &needles) {
        for (const auto &service : services) {
            for (const auto &needle : needles) {
                if (service.name.contains(needle, Qt::CaseInsensitive)) {
                    return service.status;
                }
            }
        }
        return QStringLiteral("未观测");
    };
    const QString asrState = serviceState({QStringLiteral("sense"), QStringLiteral("whisper"), QStringLiteral("asr")});
    const QString ttsState = serviceState({QStringLiteral("tts"), QStringLiteral("piper"), QStringLiteral("audio")});
    const QString vlmState = serviceState({QStringLiteral("vlm"), QStringLiteral("qwen"), QStringLiteral("vision-language")});
    const bool vlmOnline = vlmState.contains(QStringLiteral("online"), Qt::CaseInsensitive)
                           || vlmState.contains(QStringLiteral("active"), Qt::CaseInsensitive)
                           || vlmState.contains(QStringLiteral("运行"));
    setPill(m_vlmBadge, vlmOnline ? QStringLiteral("VLM: 在线 · 只读问答")
                                  : QStringLiteral("VLM: %1").arg(vlmState),
            vlmOnline ? Severity::Success : Severity::Warning);

    const QString safety = online
                               ? QStringLiteral("文本和语音先进入 DGX 意图路由；本页固定只读模式，VLM 只返回观察结果，不执行机器人动作。")
                               : QStringLiteral("当前设备状态桥离线；仍可向在线 DGX 提交只读文本/VLM 请求，不会直接控制机器人。");
    m_safetyBanner->setText(safety);
    UiFactory::setRows(m_endpointTable, {
        {QStringLiteral("ASR"), QStringLiteral("DGX :7863"), asrState,
         QStringLiteral("SenseVoice 优先，Whisper 回退")},
        {QStringLiteral("TTS"), QStringLiteral("DGX/Edge"), ttsState,
         QStringLiteral("仅播放回复，不进入动作控制")},
        {QStringLiteral("VLM"), QStringLiteral("DGX :18086"), vlmState,
         QStringLiteral("视觉问题只读回答")},
        {QStringLiteral("对话路由"), ctx().gateway->platformEndpoint(),
         ctx().gateway->platformOnline() ? QStringLiteral("online") : QStringLiteral("offline"),
         QStringLiteral("/api/conversation/text · execute=false")},
    });
}

void SpeechTextPage::simulateUtterance(const QString &text)
{
    ++m_simulateCounter;
    setPill(m_asrBadge, QStringLiteral("ASR: 识别中"), Severity::Warning);
    setPill(m_ttsBadge, QStringLiteral("TTS: 回复中"), Severity::Warning);
    m_sessionLog->appendPlainText(QStringLiteral("[语音 %1] 用户：%2").arg(m_simulateCounter).arg(text));
    submitTranscribedCommand(text);
}

void SpeechTextPage::submitTranscribedCommand(const QString &utterance)
{
    if (!m_network || m_requestInFlight || utterance.trimmed().isEmpty()) {
        return;
    }
    m_requestInFlight = true;
    m_submitButton->setEnabled(false);
    setPill(m_asrBadge, QStringLiteral("文本: DGX 路由中"), Severity::Warning);
    m_sessionLog->appendPlainText(QStringLiteral("[%1] 用户：%2")
                                      .arg(QDateTime::currentDateTime().toString(QStringLiteral("HH:mm:ss")), utterance));

    const QString deviceId = ctx().gateway->activeDeviceId();
    const QString baseUrl = ctx().gateway->endpointForDevice(deviceId);
    QNetworkRequest request(QUrl(baseUrl + QStringLiteral("/api/conversation/text")));
    request.setHeader(QNetworkRequest::ContentTypeHeader, QStringLiteral("application/json"));
    request.setRawHeader("X-Ginger-Robot-Id", deviceId.toUtf8());
    request.setTransferTimeout(240000);
    const QJsonObject payload{{QStringLiteral("text"), utterance},
                              {QStringLiteral("execute"), false},
                              {QStringLiteral("source"), QStringLiteral("desktop-speech-text")}};
    if (ctx().auditClient) {
        ctx().auditClient->recordEvent(QStringLiteral("speech"), Severity::Info,
                                       QStringLiteral("conversation"), deviceId,
                                       QStringLiteral("提交只读文本/VLM 请求"),
                                       {{QStringLiteral("device_id"), deviceId},
                                        {QStringLiteral("endpoint"), baseUrl},
                                        {QStringLiteral("execute"), false}});
    }

    auto *reply = m_network->post(request, QJsonDocument(payload).toJson(QJsonDocument::Compact));
    connect(reply, &QNetworkReply::finished, this, [this, reply, utterance, deviceId]() {
        m_requestInFlight = false;
        m_submitButton->setEnabled(true);
        const QByteArray raw = reply->readAll();
        const QJsonDocument document = QJsonDocument::fromJson(raw);
        const QJsonObject root = document.object();
        const bool ok = reply->error() == QNetworkReply::NoError
                        && (!root.contains(QStringLiteral("ok")) || root.value(QStringLiteral("ok")).toBool());
        const QJsonObject route = root.value(QStringLiteral("route")).toObject();
        QString intent = route.value(QStringLiteral("route")).toString(root.value(QStringLiteral("type")).toString());
        if (intent.isEmpty()) intent = ok ? QStringLiteral("chat") : QStringLiteral("error");
        const QString responseText = root.value(QStringLiteral("reply")).toString();
        const QString reason = root.value(QStringLiteral("reason")).toString(reply->errorString());
        const bool vlm = intent == QStringLiteral("vision") || root.value(QStringLiteral("type")).toString() == QStringLiteral("vision");
        const QString action = ok
                                   ? (vlm ? QStringLiteral("VLM 只读回答")
                                          : QStringLiteral("DGX 只读响应，未执行动作"))
                                   : QStringLiteral("请求失败: %1").arg(reason);
        m_sessionLog->appendPlainText(ok
                                         ? QStringLiteral("[系统] %1：%2").arg(intent, responseText.isEmpty() ? action : responseText)
                                         : QStringLiteral("[系统] %1").arg(action));
        setPill(m_asrBadge, ok ? QStringLiteral("文本: 已处理") : QStringLiteral("文本: 失败"),
                ok ? Severity::Success : Severity::Danger);
        setPill(m_ttsBadge, ok && root.value(QStringLiteral("speak")).isObject()
                                 ? QStringLiteral("TTS: 已返回") : QStringLiteral("TTS: 未请求"),
                ok ? Severity::Info : Severity::Warning);
        if (vlm) {
            setPill(m_vlmBadge, ok ? QStringLiteral("VLM: 回答完成 · 只读") : QStringLiteral("VLM: 请求失败"),
                    ok ? Severity::Success : Severity::Danger);
        }

        m_intentTable->insertRow(0);
        m_intentTable->setItem(0, 0, new QTableWidgetItem(QDateTime::currentDateTime().toString(QStringLiteral("HH:mm:ss"))));
        m_intentTable->setItem(0, 1, new QTableWidgetItem(utterance));
        m_intentTable->setItem(0, 2, new QTableWidgetItem(intent));
        m_intentTable->setItem(0, 3, new QTableWidgetItem(action));
        while (m_intentTable->rowCount() > 10) m_intentTable->removeRow(m_intentTable->rowCount() - 1);
        m_recentIntents.append(intent);
        while (m_recentIntents.size() > 50) m_recentIntents.removeFirst();

        if (ctx().auditClient) {
            ctx().auditClient->recordEvent(vlm ? QStringLiteral("vlm") : QStringLiteral("speech"),
                                           ok ? Severity::Success : Severity::Danger,
                                           QStringLiteral("conversation"), deviceId,
                                           ok ? QStringLiteral("只读多模态请求完成") : QStringLiteral("只读多模态请求失败"),
                                           {{QStringLiteral("device_id"), deviceId},
                                            {QStringLiteral("intent"), intent},
                                            {QStringLiteral("execute"), false},
                                            {QStringLiteral("http_status"), reply->attribute(QNetworkRequest::HttpStatusCodeAttribute).toInt()}});
        }
        reply->deleteLater();
    });
}
