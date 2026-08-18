#ifndef SETTINGSPAGE_H
#define SETTINGSPAGE_H

#include "pages/basepage.h"
#include "state/appmodels.h"

class QLabel;
class QTableWidget;

class SettingsPage : public BasePage {
public:
    explicit SettingsPage(const PageContext &context, QWidget *parent = nullptr);

public slots:
    void mount() override;

private:
    void refresh();
    void setStatus(const QString &text, Severity severity);

    QLabel *m_statusLabel = nullptr;
    QTableWidget *m_settingsTable = nullptr;
};

#endif
