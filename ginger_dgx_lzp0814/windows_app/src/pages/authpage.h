#ifndef AUTHPAGE_H
#define AUTHPAGE_H

#include "pages/basepage.h"
#include "state/appmodels.h"

class QLabel;
class QLineEdit;
class QTabWidget;

class AuthPage : public BasePage {
    Q_OBJECT

public:
    explicit AuthPage(const PageContext &context, QWidget *parent = nullptr);

public slots:
    void showLogin();
    void showPasswordChange();

signals:
    void authenticationSucceeded(const QString &account, const QString &role, const QString &landingPageId);

private:
    void buildLoginTab(QWidget *tab);
    void buildPasswordChangeTab(QWidget *tab);
    void setStatus(const QString &text, Severity severity);

    QTabWidget *m_tabs = nullptr;
    QLabel *m_statusLabel = nullptr;
};

#endif
