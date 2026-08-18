#ifndef DASHBOARDPAGE_H
#define DASHBOARDPAGE_H

#include "pages/basepage.h"

class QTableWidget;

class DashboardPage : public BasePage {
public:
    explicit DashboardPage(const PageContext &context, QWidget *parent = nullptr);

public slots:
    void mount() override;

private:
    void refresh();

    QTableWidget *m_deviceTable = nullptr;
    QTableWidget *m_taskTable = nullptr;
    QTableWidget *m_auditTable = nullptr;
};

#endif
