#ifndef CHASSISJOINTPAGE_H
#define CHASSISJOINTPAGE_H

#include "pages/basepage.h"

#include <QVector>

class QLabel;
class QPushButton;
class QTableWidget;

class ChassisJointPage : public BasePage {
    Q_OBJECT

public:
    explicit ChassisJointPage(const PageContext &context, QWidget *parent = nullptr);

public slots:
    void mount() override;
    void unmount() override;

private:
    void refresh();
    void refreshChassis();
    void refreshJoints();
    void sendPulse(const QString &direction, const QString &speed);
    void sendEstop();
    bool motionAllowed(QString *reason = nullptr) const;

    QLabel *m_chassisBadge = nullptr;
    QLabel *m_motionLeaseBadge = nullptr;
    QLabel *m_odomBadge = nullptr;
    QLabel *m_safetyBanner = nullptr;
    QLabel *m_actionResult = nullptr;
    QPushButton *m_forwardButton = nullptr;
    QPushButton *m_backwardButton = nullptr;
    QPushButton *m_leftButton = nullptr;
    QPushButton *m_rightButton = nullptr;
    QPushButton *m_rotateLeftButton = nullptr;
    QPushButton *m_rotateRightButton = nullptr;
    QPushButton *m_estopButton = nullptr;
    QVector<QPushButton *> m_motionButtons;
    QTableWidget *m_chassisTable = nullptr;
    QTableWidget *m_jointTable = nullptr;
    QTableWidget *m_motionLogTable = nullptr;
    QString m_lastActionResult;
};

#endif
