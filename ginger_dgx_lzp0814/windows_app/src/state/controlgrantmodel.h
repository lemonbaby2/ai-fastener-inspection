#ifndef CONTROLGRANTMODEL_H
#define CONTROLGRANTMODEL_H

#include <QObject>
#include <QString>

struct ControlGrant {
    bool active = false;
    QString taskId;
    QString assignee;
    QString deviceId;
    QString grantedBy;
    QString remainingText;
    QString summary;
};

Q_DECLARE_METATYPE(ControlGrant)

class ControlGrantModel : public QObject {
    Q_OBJECT

public:
    explicit ControlGrantModel(QObject *parent = nullptr);

    bool hasActiveGrant() const;
    ControlGrant activeGrant() const;

public slots:
    void activateStudentGrant(const QString &taskId,
                              const QString &assignee,
                              const QString &deviceId,
                              int remainingMinutes,
                              const QString &grantedBy);
    void endGrant();

signals:
    void grantChanged(const ControlGrant &grant);

private:
    ControlGrant m_grant;
};

#endif
