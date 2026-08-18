#include "secondaryprogrammingpage.h"

#include <QComboBox>
#include <QDateTime>
#include <QFileDialog>
#include <QFormLayout>
#include <QFrame>
#include <QGroupBox>
#include <QHBoxLayout>
#include <QJsonDocument>
#include <QJsonObject>
#include <QLabel>
#include <QLineEdit>
#include <QPlainTextEdit>
#include <QPushButton>
#include <QSaveFile>
#include <QScrollArea>
#include <QSplitter>
#include <QStandardItemModel>
#include <QStringConverter>
#include <QTableWidget>
#include <QTextStream>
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

bool isStopCommand(const QString &phrase, const QString &action)
{
    return action.contains(QStringLiteral("stop"), Qt::CaseInsensitive)
           || phrase.contains(QStringLiteral("停止"))
           || phrase.contains(QStringLiteral("急停"));
}

QString csvCell(QString value)
{
    value.replace(QLatin1Char('"'), QStringLiteral("\"\""));
    return QStringLiteral("\"%1\"").arg(value);
}

} // namespace

SecondaryProgrammingPage::SecondaryProgrammingPage(const PageContext &context, QWidget *parent)
    : BasePage(QStringLiteral("secondary-programming"), QStringLiteral("二次编程"), context, parent)
{
    auto *root = new QVBoxLayout(this);
    root->setContentsMargins(0, 0, 0, 0);

    auto *scroll = new QScrollArea(this);
    scroll->setObjectName(QStringLiteral("secondaryProgrammingScrollArea"));
    scroll->setWidgetResizable(true);
    scroll->setFrameShape(QFrame::NoFrame);
    auto *content = new QWidget(scroll);
    content->setObjectName(QStringLiteral("secondaryProgrammingContent"));
    content->setMinimumWidth(1180);
    auto *layout = new QVBoxLayout(content);
    layout->setContentsMargins(24, 18, 24, 24);
    layout->setSpacing(14);
    layout->addWidget(UiFactory::pageTitle(
        QStringLiteral("二次编程工作台"),
        QStringLiteral("24 条白名单命令 · 设备选择 · API 预览 · dry-run · 安全门 · 审计与测试导出"), content));

    auto *statusStrip = new QWidget(content);
    statusStrip->setObjectName(QStringLiteral("secondaryProgrammingStatusStrip"));
    auto *statusLayout = new QHBoxLayout(statusStrip);
    statusLayout->setContentsMargins(0, 0, 0, 0);
    statusLayout->setSpacing(8);
    m_endpointLabel = UiFactory::statusPill(QStringLiteral("平台端点：--"), Severity::Info, statusStrip);
    m_safetyLabel = UiFactory::statusPill(QStringLiteral("安全门：检查中"), Severity::Warning, statusStrip);
    m_resultStatus = UiFactory::statusPill(QStringLiteral("测试结果：待运行"), Severity::Info, statusStrip);
    m_endpointLabel->setObjectName(QStringLiteral("programmingEndpointLabel"));
    m_safetyLabel->setObjectName(QStringLiteral("programmingSafetyGateLabel"));
    m_resultStatus->setObjectName(QStringLiteral("programmingResultStatusLabel"));
    statusLayout->addWidget(m_endpointLabel, 2);
    statusLayout->addWidget(m_safetyLabel, 2);
    statusLayout->addWidget(m_resultStatus, 2);
    layout->addWidget(statusStrip);

    auto *workspace = new QSplitter(Qt::Horizontal, content);
    workspace->setObjectName(QStringLiteral("secondaryProgrammingWorkspace"));
    workspace->setChildrenCollapsible(false);
    workspace->setMinimumHeight(570);

    auto *libraryPanel = UiFactory::panel(QStringLiteral("命令选择"), workspace);
    auto *libraryLayout = new QVBoxLayout(libraryPanel);
    libraryLayout->setContentsMargins(14, 28, 14, 14);
    m_commandTable = UiFactory::table({QStringLiteral("ID"), QStringLiteral("示例指令"), QStringLiteral("动作"), QStringLiteral("边界")}, libraryPanel);
    m_commandTable->setObjectName(QStringLiteral("secondaryCommandTable"));
    m_commandTable->setMinimumWidth(540);
    m_commandTable->setMinimumHeight(480);
    m_commandTable->setSelectionBehavior(QAbstractItemView::SelectRows);
    m_commandTable->setSelectionMode(QAbstractItemView::SingleSelection);
    libraryLayout->addWidget(m_commandTable, 1);
    workspace->addWidget(libraryPanel);

    auto *editorPanel = UiFactory::panel(QStringLiteral("请求编辑与预览"), workspace);
    auto *editorLayout = new QVBoxLayout(editorPanel);
    editorLayout->setContentsMargins(16, 28, 16, 16);
    editorLayout->setSpacing(10);
    m_commandSummary = new QLabel(QStringLiteral("请选择命令"), editorPanel);
    m_commandSummary->setObjectName(QStringLiteral("programmingCommandSummary"));
    m_commandSummary->setWordWrap(true);
    m_commandSummary->setStyleSheet(QStringLiteral("font-size:17px;font-weight:800;color:#17362E;"));
    editorLayout->addWidget(m_commandSummary);

    auto *form = new QFormLayout();
    form->setLabelAlignment(Qt::AlignLeft | Qt::AlignVCenter);
    form->setFieldGrowthPolicy(QFormLayout::AllNonFixedFieldsGrow);
    m_deviceCombo = new QComboBox(editorPanel);
    m_deviceCombo->setObjectName(QStringLiteral("programmingTargetDeviceCombo"));
    m_deviceCombo->setMinimumHeight(38);
    m_phraseInput = new QLineEdit(editorPanel);
    m_phraseInput->setObjectName(QStringLiteral("programmingPhraseInput"));
    m_phraseInput->setMinimumHeight(38);
    m_phraseInput->setPlaceholderText(QStringLiteral("输入自然语言命令"));
    form->addRow(QStringLiteral("目标设备"), m_deviceCombo);
    form->addRow(QStringLiteral("命令文本"), m_phraseInput);
    editorLayout->addLayout(form);

    auto *parameterLabel = new QLabel(QStringLiteral("参数 JSON"), editorPanel);
    m_parametersInput = new QPlainTextEdit(editorPanel);
    m_parametersInput->setObjectName(QStringLiteral("programmingParametersInput"));
    m_parametersInput->setMinimumHeight(92);
    m_parametersInput->setMaximumHeight(130);
    m_parametersInput->setPlaceholderText(QStringLiteral("仅填写业务参数；禁止填写裸 path、body、token 或密码"));
    editorLayout->addWidget(parameterLabel);
    editorLayout->addWidget(m_parametersInput);

    auto *previewLabel = new QLabel(QStringLiteral("平台 API 预览"), editorPanel);
    m_apiPreview = new QPlainTextEdit(editorPanel);
    m_apiPreview->setObjectName(QStringLiteral("programmingApiPreview"));
    m_apiPreview->setReadOnly(true);
    m_apiPreview->setMinimumHeight(150);
    m_apiPreview->setStyleSheet(QStringLiteral("background:#0F172A;color:#DDE8F0;border:1px solid #26354F;border-radius:6px;font-family:Consolas,monospace;font-size:12px;padding:8px;"));
    editorLayout->addWidget(previewLabel);
    editorLayout->addWidget(m_apiPreview, 1);

    auto *actions = new QHBoxLayout();
    auto *dryRun = UiFactory::button(QStringLiteral("运行 dry-run"), QStringLiteral("ghost"), editorPanel);
    m_executeButton = UiFactory::button(QStringLiteral("确认并提交"), QStringLiteral("primary"), editorPanel);
    auto *exportButton = UiFactory::button(QStringLiteral("导出测试结果"), QStringLiteral("ghost"), editorPanel);
    dryRun->setObjectName(QStringLiteral("programmingDryRunButton"));
    m_executeButton->setObjectName(QStringLiteral("programmingExecuteButton"));
    exportButton->setObjectName(QStringLiteral("programmingExportButton"));
    actions->addWidget(dryRun);
    actions->addWidget(m_executeButton);
    actions->addWidget(exportButton);
    actions->addStretch();
    editorLayout->addLayout(actions);
    workspace->addWidget(editorPanel);
    workspace->setStretchFactor(0, 5);
    workspace->setStretchFactor(1, 6);
    workspace->setSizes({560, 680});
    layout->addWidget(workspace, 3);

    auto *resultPanel = UiFactory::panel(QStringLiteral("dry-run、动作反馈与审计结果"), content);
    auto *resultLayout = new QVBoxLayout(resultPanel);
    resultLayout->setContentsMargins(14, 28, 14, 14);
    m_resultTable = UiFactory::table({QStringLiteral("时间"), QStringLiteral("设备"), QStringLiteral("命令"), QStringLiteral("模式"), QStringLiteral("请求 ID"), QStringLiteral("结果")}, resultPanel);
    m_resultTable->setObjectName(QStringLiteral("programmingResultTable"));
    m_resultTable->setMinimumHeight(210);
    resultLayout->addWidget(m_resultTable);
    layout->addWidget(resultPanel, 2);

    scroll->setWidget(content);
    root->addWidget(scroll);

    connect(m_commandTable, &QTableWidget::currentCellChanged, this, [this](int row) {
        if (row < 0) return;
        const auto *phrase = m_commandTable->item(row, 1);
        if (phrase) m_phraseInput->setText(phrase->text());
        m_parametersInput->setPlainText(QStringLiteral("{\n  \"source\": \"secondary_programming\"\n}"));
        updatePreview();
        updateSafetyState();
    });
    connect(m_deviceCombo, &QComboBox::currentIndexChanged, this, [this](int) {
        const QString deviceId = m_deviceCombo->currentData().toString();
        if (!deviceId.isEmpty()) ctx().gateway->setActiveDeviceId(deviceId);
        updatePreview();
        updateSafetyState();
    });
    connect(m_phraseInput, &QLineEdit::textChanged, this, [this]() {
        updatePreview();
        updateSafetyState();
    });
    connect(m_parametersInput, &QPlainTextEdit::textChanged, this, &SecondaryProgrammingPage::updatePreview);
    connect(dryRun, &QPushButton::clicked, this, [this]() { submit(false); });
    connect(m_executeButton, &QPushButton::clicked, this, [this]() { submit(true); });
    connect(exportButton, &QPushButton::clicked, this, [this]() {
        const QString file = QFileDialog::getSaveFileName(this, QStringLiteral("导出二次编程测试结果"),
                                                          QStringLiteral("ginger-secondary-programming-%1.csv")
                                                              .arg(QDateTime::currentDateTime().toString(QStringLiteral("yyyyMMdd-HHmmss"))),
                                                          QStringLiteral("CSV (*.csv)"));
        if (file.isEmpty()) return;
        QSaveFile output(file);
        if (!output.open(QIODevice::WriteOnly | QIODevice::Text)) {
            setPill(m_resultStatus, QStringLiteral("测试结果：导出失败"), Severity::Danger);
            return;
        }
        QTextStream stream(&output);
        stream.setEncoding(QStringConverter::Utf8);
        for (int column = 0; column < m_resultTable->columnCount(); ++column) {
            if (column) stream << ',';
            stream << csvCell(m_resultTable->horizontalHeaderItem(column)->text());
        }
        stream << '\n';
        for (int row = 0; row < m_resultTable->rowCount(); ++row) {
            for (int column = 0; column < m_resultTable->columnCount(); ++column) {
                if (column) stream << ',';
                const auto *item = m_resultTable->item(row, column);
                stream << csvCell(item ? item->text() : QString());
            }
            stream << '\n';
        }
        const bool ok = output.commit();
        setPill(m_resultStatus, ok ? QStringLiteral("测试结果：已导出") : QStringLiteral("测试结果：导出失败"),
                ok ? Severity::Success : Severity::Danger);
    });
    connect(ctx().gateway, &PlatformGateway::connectionStateChanged, this, [this](bool, bool, bool) {
        updateSafetyState();
    });
    connect(ctx().actionClient, &ActionClient::feedbackAdded, this, [this](const ActionFeedback &feedback) {
        for (int row = 0; row < m_resultTable->rowCount(); ++row) {
            const auto *requestItem = m_resultTable->item(row, 4);
            if (!requestItem || requestItem->text() != feedback.requestId) continue;
            m_resultTable->setItem(row, 5, new QTableWidgetItem(QStringLiteral("%1 · %2")
                                                                   .arg(actionStatusText(feedback.status), feedback.message)));
            const bool ok = feedback.status == ActionStatus::Completed;
            setPill(m_resultStatus,
                    QStringLiteral("测试结果：%1").arg(actionStatusText(feedback.status)),
                    ok ? Severity::Success : feedback.status == ActionStatus::Rejected ? Severity::Warning : Severity::Info);
            break;
        }
    });

    refreshDevices();
    refreshCommands();
    updateSafetyState();
}

void SecondaryProgrammingPage::mount()
{
    BasePage::mount();
    refreshDevices();
    refreshCommands();
    updateSafetyState();
}

void SecondaryProgrammingPage::refreshCommands()
{
    QVector<QStringList> rows;
    for (const auto &command : ctx().gateway->commandLibrary()) {
        const QString action = command.action.toLower();
        if (action.contains(QStringLiteral("navigation")) || action.contains(QStringLiteral("mapping"))
            || action.contains(QStringLiteral("slam")) || action.contains(QStringLiteral("patrol"))
            || action.contains(QStringLiteral("goto"))) {
            continue;
        }
        rows.push_back({command.id, command.phrase, command.action, command.state});
    }
    UiFactory::setRows(m_commandTable, rows);
    if (m_commandTable->rowCount() > 0) m_commandTable->setCurrentCell(0, 0);
}

void SecondaryProgrammingPage::refreshDevices()
{
    const QString selected = m_deviceCombo->currentData().toString();
    m_deviceCombo->clear();
    const auto endpoints = ctx().gateway->deviceEndpoints();
    if (!endpoints.isEmpty()) {
        for (const auto &endpoint : endpoints) {
            const QString label = QStringLiteral("%1 · %2 · %3")
                                      .arg(endpoint.name, endpoint.deviceId,
                                           endpoint.enabled ? endpoint.baseUrl : QStringLiteral("预留/禁用"));
            m_deviceCombo->addItem(label, endpoint.deviceId);
            if (!endpoint.enabled) {
                if (auto *model = qobject_cast<QStandardItemModel *>(m_deviceCombo->model())) {
                    if (auto *item = model->item(m_deviceCombo->count() - 1)) item->setEnabled(false);
                }
            }
        }
    } else {
        for (const auto &device : ctx().gateway->devices()) {
            m_deviceCombo->addItem(QStringLiteral("%1 · %2").arg(device.name, device.id), device.id);
        }
    }
    const int restored = m_deviceCombo->findData(selected.isEmpty() ? ctx().gateway->activeDeviceId() : selected);
    if (restored >= 0) m_deviceCombo->setCurrentIndex(restored);
}

void SecondaryProgrammingPage::updatePreview()
{
    const int row = m_commandTable->currentRow();
    const QString commandId = row >= 0 && m_commandTable->item(row, 0) ? m_commandTable->item(row, 0)->text() : QStringLiteral("--");
    const QString action = row >= 0 && m_commandTable->item(row, 2) ? m_commandTable->item(row, 2)->text() : QStringLiteral("--");
    const QString deviceId = m_deviceCombo->currentData().toString();
    const QString endpoint = ctx().gateway->endpointForDevice(deviceId);
    const QJsonObject body{{QStringLiteral("text"), m_phraseInput->text().trimmed()},
                           {QStringLiteral("execute"), false},
                           {QStringLiteral("source"), QStringLiteral("secondary_programming")},
                           {QStringLiteral("parameters"), m_parametersInput->toPlainText().trimmed()}};
    m_commandSummary->setText(QStringLiteral("%1 · %2").arg(commandId, action));
    m_endpointLabel->setText(QStringLiteral("平台端点：%1").arg(endpoint));
    m_apiPreview->setPlainText(QStringLiteral("POST %1/api/ai/text\nX-Ginger-Robot-Id: %2\nContent-Type: application/json\n\n%3")
                                   .arg(endpoint, deviceId, QString::fromUtf8(QJsonDocument(body).toJson(QJsonDocument::Indented))));
}

void SecondaryProgrammingPage::updateSafetyState()
{
    const int row = m_commandTable->currentRow();
    const QString phrase = m_phraseInput->text();
    const QString action = row >= 0 && m_commandTable->item(row, 2) ? m_commandTable->item(row, 2)->text() : QString();
    const bool stop = isStopCommand(phrase, action);
    const bool open = motionGateOpen(ctx());
    m_executeButton->setEnabled(stop || open);
    if (stop) {
        setPill(m_safetyLabel, QStringLiteral("安全门：停止/急停始终可提交"), Severity::Warning);
    } else if (open) {
        setPill(m_safetyLabel, QStringLiteral("安全门：身份、状态桥和运行时授权已通过"), Severity::Success);
    } else {
        setPill(m_safetyLabel, QStringLiteral("安全门：仅允许 dry-run，真实动作锁定"), Severity::Warning);
    }
}

void SecondaryProgrammingPage::submit(bool execute)
{
    const int row = m_commandTable->currentRow();
    if (row < 0 || m_phraseInput->text().trimmed().isEmpty()) {
        setPill(m_resultStatus, QStringLiteral("测试结果：请选择命令"), Severity::Warning);
        return;
    }
    const QString action = m_commandTable->item(row, 2)->text();
    const bool stop = isStopCommand(m_phraseInput->text(), action);
    if (execute && !stop && !motionGateOpen(ctx())) {
        appendResult(QString(), QStringLiteral("execute"), QStringLiteral("BLOCKED · 安全门未满足"));
        setPill(m_resultStatus, QStringLiteral("测试结果：安全门拒绝"), Severity::Warning);
        return;
    }
    const QString deviceId = m_deviceCombo->currentData().toString();
    const QString mode = execute ? QStringLiteral("execute") : QStringLiteral("dry-run");
    const QString requestId = ctx().actionClient->submitPlatformAction(
        m_phraseInput->text().trimmed(), execute ? QStringLiteral("command") : QStringLiteral("command_parse_dry_run"),
        {{QStringLiteral("text"), m_phraseInput->text().trimmed()},
         {QStringLiteral("confirmed"), execute},
         {QStringLiteral("parameters"), m_parametersInput->toPlainText().trimmed()},
         {QStringLiteral("source"), QStringLiteral("secondary_programming")}},
        stop ? ActionPriority::P0 : execute ? ActionPriority::P1 : ActionPriority::P2, deviceId);
    appendResult(requestId, mode, QStringLiteral("已提交，等待平台反馈"));
    if (ctx().auditClient) {
        ctx().auditClient->recordEvent(QStringLiteral("secondary_programming"), Severity::Info,
                                       QStringLiteral("command"), m_commandTable->item(row, 0)->text(),
                                       QStringLiteral("%1 / %2 / %3").arg(mode, deviceId, m_phraseInput->text().trimmed()),
                                       {{QStringLiteral("request_id"), requestId},
                                        {QStringLiteral("device_id"), deviceId},
                                        {QStringLiteral("execute"), execute}});
    }
    setPill(m_resultStatus, QStringLiteral("测试结果：请求已提交"), Severity::Info);
}

void SecondaryProgrammingPage::appendResult(const QString &requestId, const QString &mode, const QString &result)
{
    const int row = 0;
    m_resultTable->insertRow(row);
    const int selectedRow = m_commandTable->currentRow();
    const QString commandId = selectedRow >= 0 && m_commandTable->item(selectedRow, 0)
                                  ? m_commandTable->item(selectedRow, 0)->text() : QStringLiteral("--");
    const QStringList values = {QDateTime::currentDateTime().toString(QStringLiteral("MM-dd HH:mm:ss")),
                                m_deviceCombo->currentData().toString(), commandId, mode, requestId, result};
    for (int column = 0; column < values.size(); ++column) {
        m_resultTable->setItem(row, column, new QTableWidgetItem(values[column]));
    }
}
