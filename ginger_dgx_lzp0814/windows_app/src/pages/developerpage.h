#ifndef DEVELOPERPAGE_H
#define DEVELOPERPAGE_H

#include "pages/basepage.h"

class QLabel;
class QTableWidget;

class DeveloperPage : public BasePage {
public:
    explicit DeveloperPage(const PageContext &context, QWidget *parent = nullptr);

public slots:
    void mount() override;

private:
    void refresh();

    QLabel *m_debugModeLabel = nullptr;
    QTableWidget *m_metricsTable = nullptr;
    QTableWidget *m_servicesTable = nullptr;
};

#endif
