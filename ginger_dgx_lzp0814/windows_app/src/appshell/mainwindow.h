#ifndef MAINWINDOW_H
#define MAINWINDOW_H

#include <QMainWindow>
#include <QVector>

#include "core/appstatemachine.h"
#include "state/appmodels.h"

class ActionClient;
class AuditClient;
class AuthPage;
class BasePage;
class ControlGrantModel;
class PlatformGateway;
class QButtonGroup;
class QLabel;
class QPushButton;
class SessionClient;
class QStackedWidget;
class QWidget;
class WorkerPool;

class MainWindow : public QMainWindow {
    Q_OBJECT

public:
    explicit MainWindow(QWidget *parent = nullptr);
    ~MainWindow() override;

private slots:
    void switchPage(int index);
    void handleEmergencyStop();
    void updateRunState(AppRunState state, ControlMode mode);
    void updateTelemetry(int uptimeSeconds);
    void showActionFeedback(const ActionFeedback &feedback);
    void handleAuthenticationSucceeded(const QString &account, const QString &role, const QString &landingPageId);

private:
    void setupUi();
    void createPages();
    void addNavigationButton(const QString &title, int id);
    void setPill(QLabel *label, const QString &text, Severity severity);
    void enterAuthGate();
    void showAuthenticatedShell();
    void applyRoleNavigation(const QString &role);
    void refreshGrantShell();
    void showControlAuthorizationDialog();
    void updateGatewayShell();
    void refreshActiveDeviceShell();
    int pageIndexForId(const QString &pageId) const;

    QWidget *m_centralWidget = nullptr;
    QWidget *m_sideBar = nullptr;
    QWidget *m_topStatusBar = nullptr;
    QStackedWidget *m_mainContent = nullptr;
    QButtonGroup *m_navGroup = nullptr;

    QLabel *m_stateLabel = nullptr;
    QLabel *m_deviceLabel = nullptr;
    QLabel *m_latencyLabel = nullptr;
    QLabel *m_userLabel = nullptr;
    QLabel *m_controlLabel = nullptr;
    QLabel *m_activeGrantStatusLabel = nullptr;
    QLabel *m_lastActionLabel = nullptr;
    QLabel *m_sideMetaLabel = nullptr;
    QPushButton *m_loginEntryButton = nullptr;
    QPushButton *m_passwordEntryButton = nullptr;
    QPushButton *m_logoutButton = nullptr;
    QPushButton *m_controlSessionButton = nullptr;
    QPushButton *m_estopButton = nullptr;

    AppStateMachine *m_stateMachine = nullptr;
    WorkerPool *m_workerPool = nullptr;
    PlatformGateway *m_gateway = nullptr;
    ActionClient *m_actionClient = nullptr;
    SessionClient *m_sessionClient = nullptr;
    AuditClient *m_auditClient = nullptr;
    ControlGrantModel *m_grantModel = nullptr;

    QVector<BasePage *> m_pages;
    AuthPage *m_authPage = nullptr;
    int m_authPageIndex = -1;
    int m_currentPageIndex = -1;
    bool m_authenticated = false;
    QString m_currentAccount;
    QString m_currentRole = QStringLiteral("guest/pending");
};

#endif
