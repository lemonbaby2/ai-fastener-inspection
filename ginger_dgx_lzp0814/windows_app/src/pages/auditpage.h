#ifndef AUDITPAGE_H
#define AUDITPAGE_H

#include "pages/basepage.h"
#include "state/appmodels.h"

class QComboBox;
class QLabel;
class QLineEdit;
class QTableWidget;

class AuditPage : public BasePage {
public:
    explicit AuditPage(const PageContext &context, QWidget *parent = nullptr);

public slots:
    void mount() override;

private:
    void refresh();
    void applyFilters();
    void updateDetailForCurrentRow();
    void setStatus(const QString &text, Severity severity);

    QComboBox *m_categoryFilter = nullptr;
    QComboBox *m_severityFilter = nullptr;
    QComboBox *m_timeRangeFilter = nullptr;
    QLineEdit *m_searchInput = nullptr;
    QLabel *m_statusLabel = nullptr;
    QLabel *m_detailSummaryLabel = nullptr;
    QLabel *m_detailMetaLabel = nullptr;
    QLabel *m_coverageStatusLabel = nullptr;
    QTableWidget *m_auditTable = nullptr;
    QVector<AuditEntry> m_allEntries;
    QVector<AuditEntry> m_visibleEntries;
};

#endif
