#include "auditpage.h"

#include <QComboBox>
#include <QDateTime>
#include <QDir>
#include <QFileDialog>
#include <QGroupBox>
#include <QHBoxLayout>
#include <QItemSelectionModel>
#include <QLabel>
#include <QLineEdit>
#include <QPushButton>
#include <QTableWidget>
#include <QVBoxLayout>

#include "services/auditclient.h"
#include "services/platformgateway.h"
#include "ui/uifactory.h"

namespace {

QString severityColor(Severity severity)
{
    if (severity == Severity::Success) {
        return QStringLiteral("#188F5B");
    }
    if (severity == Severity::Warning) {
        return QStringLiteral("#B87503");
    }
    if (severity == Severity::Danger) {
        return QStringLiteral("#C83A3A");
    }
    return QStringLiteral("#5B667A");
}

QString severityBackground(Severity severity)
{
    if (severity == Severity::Success) {
        return QStringLiteral("#E8F6EF");
    }
    if (severity == Severity::Warning) {
        return QStringLiteral("#FFF3D8");
    }
    if (severity == Severity::Danger) {
        return QStringLiteral("#FDECEC");
    }
    return QStringLiteral("#EEF2F7");
}

QString auditObjectForCategory(const QString &category)
{
    if (category == QStringLiteral("login")) {
        return QStringLiteral("session");
    }
    if (category == QStringLiteral("account") || category == QStringLiteral("approval")) {
        return QStringLiteral("user");
    }
    if (category == QStringLiteral("invite")) {
        return QStringLiteral("invitation_code");
    }
    if (category == QStringLiteral("grant")) {
        return QStringLiteral("control_grant");
    }
    if (category == QStringLiteral("control") || category == QStringLiteral("safety")) {
        return QStringLiteral("ginger_01");
    }
    if (category == QStringLiteral("camera")) {
        return QStringLiteral("front");
    }
    if (category == QStringLiteral("model")) {
        return QStringLiteral("model-advice");
    }
    if (category == QStringLiteral("speech") || category == QStringLiteral("vlm")) {
        return QStringLiteral("multimodal-request");
    }
    if (category == QStringLiteral("settings") || category == QStringLiteral("connection")) {
        return QStringLiteral("platform-endpoint");
    }
    if (category == QStringLiteral("device") || category == QStringLiteral("authorization")) {
        return QStringLiteral("device-session");
    }
    if (category == QStringLiteral("cache") || category == QStringLiteral("audit")) {
        return QStringLiteral("local-storage");
    }
    return QStringLiteral("platform");
}

bool entryMatchesText(const AuditEntry &entry, const QString &needle)
{
    if (needle.trimmed().isEmpty()) {
        return true;
    }

    const QString query = needle.trimmed();
    return entry.time.contains(query, Qt::CaseInsensitive)
        || entry.actor.contains(query, Qt::CaseInsensitive)
        || entry.category.contains(query, Qt::CaseInsensitive)
        || severityText(entry.severity).contains(query, Qt::CaseInsensitive)
        || entry.summary.contains(query, Qt::CaseInsensitive)
        || auditObjectForCategory(entry.category).contains(query, Qt::CaseInsensitive);
}

} // namespace

AuditPage::AuditPage(const PageContext &context, QWidget *parent)
    : BasePage(QStringLiteral("audit"), QStringLiteral("审计日志"), context, parent)
{
    auto *root = new QVBoxLayout(this);
    root->setContentsMargins(24, 20, 24, 20);
    root->setSpacing(16);
    root->addWidget(UiFactory::pageTitle(QStringLiteral("审计日志"), QStringLiteral("登录、账号、授权、控制动作、安全拒绝、采集和模型任务追溯"), this));

    auto *filterPanel = UiFactory::panel(QStringLiteral("审计筛选"), this);
    filterPanel->setObjectName(QStringLiteral("auditFilterPanel"));
    auto *filters = new QHBoxLayout(filterPanel);
    filters->setContentsMargins(14, 22, 14, 14);
    filters->setSpacing(10);
    m_categoryFilter = new QComboBox(filterPanel);
    m_categoryFilter->setObjectName(QStringLiteral("auditCategoryFilter"));
    m_categoryFilter->addItems({QStringLiteral("全部类别"),
                                QStringLiteral("login"),
                                QStringLiteral("account"),
                                QStringLiteral("approval"),
                                QStringLiteral("invite"),
                                QStringLiteral("grant"),
                                QStringLiteral("control"),
                                QStringLiteral("safety"),
                                QStringLiteral("camera"),
                                QStringLiteral("model"),
                                QStringLiteral("speech"),
                                QStringLiteral("vlm"),
                                QStringLiteral("device"),
                                QStringLiteral("connection"),
                                QStringLiteral("authorization"),
                                QStringLiteral("settings"),
                                QStringLiteral("cache"),
                                QStringLiteral("audit")});
    m_severityFilter = new QComboBox(filterPanel);
    m_severityFilter->setObjectName(QStringLiteral("auditSeverityFilter"));
    m_severityFilter->addItems({QStringLiteral("全部级别"), QStringLiteral("信息"), QStringLiteral("正常"), QStringLiteral("警告"), QStringLiteral("危险")});
    m_timeRangeFilter = new QComboBox(filterPanel);
    m_timeRangeFilter->setObjectName(QStringLiteral("auditTimeRangeFilter"));
    m_timeRangeFilter->addItems({QStringLiteral("最近 1 小时"), QStringLiteral("今天"), QStringLiteral("最近 7 天"), QStringLiteral("全部")});
    m_searchInput = new QLineEdit(filterPanel);
    m_searchInput->setObjectName(QStringLiteral("auditSearchInput"));
    m_searchInput->setPlaceholderText(QStringLiteral("搜索操作者 / 类别 / 设备 / 摘要"));
    auto *exportCsv = UiFactory::button(QStringLiteral("导出 CSV"), QStringLiteral("ghost"), filterPanel);
    exportCsv->setObjectName(QStringLiteral("exportAuditButton"));
    auto *clearFilters = UiFactory::button(QStringLiteral("清空筛选"), QStringLiteral("ghost"), filterPanel);
    clearFilters->setObjectName(QStringLiteral("clearAuditFiltersButton"));
    filters->addWidget(UiFactory::mutedLabel(QStringLiteral("类别"), filterPanel));
    filters->addWidget(m_categoryFilter);
    filters->addWidget(UiFactory::mutedLabel(QStringLiteral("级别"), filterPanel));
    filters->addWidget(m_severityFilter);
    filters->addWidget(UiFactory::mutedLabel(QStringLiteral("时间"), filterPanel));
    filters->addWidget(m_timeRangeFilter);
    filters->addWidget(m_searchInput, 1);
    filters->addWidget(exportCsv);
    filters->addWidget(clearFilters);
    root->addWidget(filterPanel);

    auto *statusPanel = UiFactory::panel(QStringLiteral("审计覆盖"), this);
    auto *statusLayout = new QHBoxLayout(statusPanel);
    statusLayout->setContentsMargins(14, 22, 14, 14);
    statusLayout->setSpacing(10);
    m_statusLabel = UiFactory::statusPill(QStringLiteral("审计状态: 待筛选"), Severity::Info, statusPanel);
    m_statusLabel->setObjectName(QStringLiteral("auditStatusLabel"));
    m_coverageStatusLabel = UiFactory::statusPill(QStringLiteral("覆盖: 登录 / 账号 / 授权 / 控制 / 安全 / 相机 / 模型 / 语音 / VLM / 设备 / 设置 / 导出"), Severity::Success, statusPanel);
    m_coverageStatusLabel->setObjectName(QStringLiteral("auditCoverageStatusLabel"));
    statusLayout->addWidget(m_statusLabel, 1);
    statusLayout->addWidget(m_coverageStatusLabel, 2);
    root->addWidget(statusPanel);

    auto *workspace = new QHBoxLayout();
    workspace->setSpacing(16);

    auto *panel = UiFactory::panel(QStringLiteral("审计流水"), this);
    auto *layout = new QVBoxLayout(panel);
    layout->setContentsMargins(14, 22, 14, 14);
    m_auditTable = UiFactory::table({QStringLiteral("时间"),
                                     QStringLiteral("操作者"),
                                     QStringLiteral("类别"),
                                     QStringLiteral("级别"),
                                     QStringLiteral("对象"),
                                     QStringLiteral("摘要")},
                                    panel);
    m_auditTable->setObjectName(QStringLiteral("auditTable"));
    layout->addWidget(m_auditTable);
    workspace->addWidget(panel, 3);

    auto *detailPanel = UiFactory::panel(QStringLiteral("事件详情"), this);
    detailPanel->setObjectName(QStringLiteral("auditDetailPanel"));
    auto *detailLayout = new QVBoxLayout(detailPanel);
    detailLayout->setContentsMargins(14, 22, 14, 14);
    detailLayout->setSpacing(10);
    m_detailSummaryLabel = new QLabel(QStringLiteral("选择一条审计记录查看详情"), detailPanel);
    m_detailSummaryLabel->setObjectName(QStringLiteral("auditDetailSummaryLabel"));
    m_detailSummaryLabel->setWordWrap(true);
    m_detailSummaryLabel->setMinimumHeight(96);
    m_detailSummaryLabel->setStyleSheet(QStringLiteral("background:#F7F9F8;border:1px solid #D8DFDC;border-radius:5px;padding:12px;color:#17201D;font-weight:700;"));
    m_detailMetaLabel = UiFactory::mutedLabel(QStringLiteral("task_id / device_id / user_id / session_id 会在后端接入后展示真实值"), detailPanel);
    m_detailMetaLabel->setObjectName(QStringLiteral("auditDetailMetaLabel"));
    detailLayout->addWidget(m_detailSummaryLabel);
    detailLayout->addWidget(m_detailMetaLabel);
    detailLayout->addWidget(UiFactory::statusPill(QStringLiteral("模型和语音只记录输入输出摘要，不允许绕过安全门"), Severity::Warning, detailPanel));
    detailLayout->addStretch();
    workspace->addWidget(detailPanel, 2);
    root->addLayout(workspace, 1);

    connect(m_categoryFilter, &QComboBox::currentTextChanged, this, [this]() { applyFilters(); });
    connect(m_severityFilter, &QComboBox::currentTextChanged, this, [this]() { applyFilters(); });
    connect(m_timeRangeFilter, &QComboBox::currentTextChanged, this, [this]() { applyFilters(); });
    connect(m_searchInput, &QLineEdit::textChanged, this, [this]() { applyFilters(); });
    connect(m_auditTable->selectionModel(), &QItemSelectionModel::selectionChanged, this, [this]() {
        updateDetailForCurrentRow();
    });
    connect(exportCsv, &QPushButton::clicked, this, [this]() {
        if (!ctx().auditClient) {
            setStatus(QStringLiteral("审计状态: AuditClient 不可用"), Severity::Danger);
            return;
        }
        const QString defaultName = QStringLiteral("ginger-audit-%1.csv")
                                        .arg(QDateTime::currentDateTime().toString(QStringLiteral("yyyyMMdd-HHmmss")));
        QString path = qEnvironmentVariable("GINGER_AUDIT_EXPORT_PATH");
        if (path.isEmpty() && qEnvironmentVariableIntValue("GINGER_APP_MOCK") == 1) {
            path = QDir::temp().filePath(defaultName);
        }
        if (path.isEmpty()) {
            path = QFileDialog::getSaveFileName(this, QStringLiteral("导出审计 CSV"), defaultName,
                                                QStringLiteral("CSV 文件 (*.csv)"));
        }
        if (path.isEmpty()) {
            return;
        }
        const bool ok = ctx().auditClient->exportCsv(path);
        ctx().auditClient->recordEvent(QStringLiteral("audit"), ok ? Severity::Success : Severity::Danger,
                                       QStringLiteral("file"), path,
                                       ok ? QStringLiteral("导出审计 CSV 成功") : QStringLiteral("导出审计 CSV 失败"),
                                       {{QStringLiteral("visible_count"), m_visibleEntries.size()}});
        setStatus(ok ? QStringLiteral("审计状态: 已导出 CSV 至 %1").arg(path)
                     : QStringLiteral("审计状态: CSV 导出失败"),
                  ok ? Severity::Success : Severity::Danger);
    });
    connect(clearFilters, &QPushButton::clicked, this, [this]() {
        m_categoryFilter->setCurrentIndex(0);
        m_severityFilter->setCurrentIndex(0);
        m_timeRangeFilter->setCurrentIndex(0);
        m_searchInput->clear();
        applyFilters();
        setStatus(QStringLiteral("审计状态: 筛选已清空"), Severity::Info);
    });

    connect(context.gateway, &PlatformGateway::auditGenerated, this, [this]() {
        if (isMounted()) {
            refresh();
        }
    });
    if (context.auditClient) {
        connect(context.auditClient, &AuditClient::auditWritten, this, [this]() {
            if (isMounted()) {
                refresh();
            }
        });
    }
}

void AuditPage::mount()
{
    BasePage::mount();
    refresh();
}

void AuditPage::refresh()
{
    m_allEntries.clear();
    if (ctx().auditClient) {
        m_allEntries = ctx().auditClient->entries(500);
    }
    if (ctx().gateway) {
        m_allEntries += ctx().gateway->audits();
    }
    applyFilters();
}

void AuditPage::applyFilters()
{
    if (!m_auditTable) {
        return;
    }

    const QString category = m_categoryFilter ? m_categoryFilter->currentText() : QStringLiteral("全部类别");
    const QString severity = m_severityFilter ? m_severityFilter->currentText() : QStringLiteral("全部级别");
    const QString searchText = m_searchInput ? m_searchInput->text() : QString();
    const QString timeRange = m_timeRangeFilter ? m_timeRangeFilter->currentText() : QStringLiteral("全部");
    const QDateTime now = QDateTime::currentDateTime();

    m_visibleEntries.clear();
    QVector<QStringList> rows;
    for (const auto &entry : m_allEntries) {
        if (category != QStringLiteral("全部类别") && entry.category != category) {
            continue;
        }
        if (severity != QStringLiteral("全部级别") && severityText(entry.severity) != severity) {
            continue;
        }
        if (entry.timestamp.isValid() && timeRange != QStringLiteral("全部")) {
            const QDateTime local = entry.timestamp.toLocalTime();
            if (timeRange == QStringLiteral("最近 1 小时") && local < now.addSecs(-3600)) continue;
            if (timeRange == QStringLiteral("今天") && local.date() != now.date()) continue;
            if (timeRange == QStringLiteral("最近 7 天") && local < now.addDays(-7)) continue;
        }
        if (!entryMatchesText(entry, searchText)) {
            continue;
        }

        m_visibleEntries.push_back(entry);
        rows.push_back({entry.time,
                        entry.actor,
                        entry.category,
                        severityText(entry.severity),
                        auditObjectForCategory(entry.category),
                        entry.summary});
    }

    UiFactory::setRows(m_auditTable, rows);
    setStatus(QStringLiteral("审计状态: 当前显示 %1 / 总计 %2 条").arg(rows.size()).arg(m_allEntries.size()),
              rows.isEmpty() ? Severity::Warning : Severity::Info);
    if (!rows.isEmpty()) {
        m_auditTable->selectRow(0);
    } else {
        updateDetailForCurrentRow();
    }
}

void AuditPage::updateDetailForCurrentRow()
{
    const int row = m_auditTable ? m_auditTable->currentRow() : -1;
    if (row < 0 || row >= m_visibleEntries.size()) {
        if (m_detailSummaryLabel) {
            m_detailSummaryLabel->setText(QStringLiteral("没有匹配的审计记录"));
        }
        if (m_detailMetaLabel) {
            m_detailMetaLabel->setText(QStringLiteral("调整筛选条件或清空筛选后再查看详情"));
        }
        return;
    }

    const auto &entry = m_visibleEntries[row];
    if (m_detailSummaryLabel) {
        m_detailSummaryLabel->setText(QStringLiteral("%1 / %2 / %3\n%4")
                                          .arg(entry.time,
                                               entry.actor,
                                               entry.category,
                                               entry.summary));
    }
    if (m_detailMetaLabel) {
        m_detailMetaLabel->setText(QStringLiteral("对象: %1 / 级别: %2 / 绑定字段: task_id + device_id + user_id + session_id")
                                       .arg(auditObjectForCategory(entry.category), severityText(entry.severity)));
    }
}

void AuditPage::setStatus(const QString &text, Severity severity)
{
    if (!m_statusLabel) {
        return;
    }

    m_statusLabel->setText(text);
    m_statusLabel->setStyleSheet(QStringLiteral("QLabel { color:%1; background:%2; border:1px solid %1; border-radius:4px; padding:4px 8px; font-weight:600; }")
                                     .arg(severityColor(severity), severityBackground(severity)));
}
