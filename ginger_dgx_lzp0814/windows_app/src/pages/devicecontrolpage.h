#ifndef DEVICECONTROLPAGE_H
#define DEVICECONTROLPAGE_H

#include <QVector>

#include "pages/basepage.h"
#include "state/appmodels.h"
#include "state/precisioncontrolmodel.h"

class QLabel;
class QComboBox;
class QDoubleSpinBox;
class QPushButton;
class QTableWidget;
class QTextEdit;

class DeviceControlPage : public BasePage {
public:
    explicit DeviceControlPage(const PageContext &context, QWidget *parent = nullptr);

public slots:
    void mount() override;
    void unmount() override;

private:
    void submitAction(const QString &label,
                      const QString &functionName,
                      ActionPriority priority,
                      const QVariantMap &params = {});
    void appendFeedback(const ActionFeedback &feedback);
    void stageDraft(const PrecisionMotionDraft &draft);
    void confirmPendingDraft();
    void clearPendingDraft();
    void refreshState();
    void refreshTables();
    bool motionAllowed(QString *reason = nullptr) const;
    double currentRadForSpec(const PrecisionJointSpec &spec, int row) const;

    QVector<QPushButton *> m_motionButtons;
    QComboBox *m_deviceSelector = nullptr;
    QVector<PrecisionJointSpec> m_jointSpecs;
    PrecisionMotionDraft m_pendingDraft;
    bool m_hasPendingDraft = false;

    QLabel *m_precisionPreview = nullptr;
    QPushButton *m_confirmMotionButton = nullptr;
    QLabel *m_chassisActionStatus = nullptr;
    QLabel *m_motionGateLabel = nullptr;
    QLabel *m_lidarSourceLabel = nullptr;
    QLabel *m_lidarDetailLabel = nullptr;
    QLabel *m_controlLatencyMetric = nullptr;
    QLabel *m_bridgeFrequencyMetric = nullptr;
    QLabel *m_obstacleMetric = nullptr;
    QLabel *m_jointMetric = nullptr;
    QLabel *m_controlModeMetric = nullptr;
    QLabel *m_estopLabel = nullptr;
    QLabel *m_bridgeStatusLabel = nullptr;
    QLabel *m_safetyGateStatusLabel = nullptr;
    QComboBox *m_controlModeBox = nullptr;
    QDoubleSpinBox *m_linearSpeed = nullptr;
    QDoubleSpinBox *m_angularSpeed = nullptr;
    QDoubleSpinBox *m_pulseDuration = nullptr;
    QWidget *m_lidarMap = nullptr;
    QTableWidget *m_precisionTable = nullptr;
    QTableWidget *m_jointTable = nullptr;
    QTableWidget *m_safetyTable = nullptr;
    QTextEdit *m_feedbackLog = nullptr;
};

#endif
