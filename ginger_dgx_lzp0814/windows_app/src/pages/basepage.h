#ifndef BASEPAGE_H
#define BASEPAGE_H

#include <QWidget>

#include "state/appmodels.h"

class ActionClient;
class AuditClient;
class AppStateMachine;
class ControlGrantModel;
class PlatformGateway;
class SessionClient;
class WorkerPool;
class QLabel;

struct PageContext {
    AppStateMachine *stateMachine = nullptr;
    PlatformGateway *gateway = nullptr;
    ActionClient *actionClient = nullptr;
    SessionClient *sessionClient = nullptr;
    WorkerPool *workerPool = nullptr;
    ControlGrantModel *grantModel = nullptr;
    AuditClient *auditClient = nullptr;
};

class BasePage : public QWidget {
    Q_OBJECT

public:
    BasePage(QString pageId, QString title, const PageContext &context, QWidget *parent = nullptr);
    ~BasePage() override;

    QString pageId() const;
    QString title() const;
    bool isMounted() const;

public slots:
    virtual void mount();
    virtual void unmount();

protected:
    PageContext ctx() const;
    void setPill(QLabel *label, const QString &text, Severity severity);

private:
    QString m_pageId;
    QString m_title;
    PageContext m_context;
    bool m_mounted = false;
};

#endif
