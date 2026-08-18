#ifndef MODELSPAGE_H
#define MODELSPAGE_H

#include "pages/basepage.h"
#include "services/windowsvoicerecorder.h"

class QLabel;
class QCheckBox;
class QNetworkAccessManager;
class QTableWidget;
class QTextEdit;

class ModelsPage : public BasePage {
public:
    explicit ModelsPage(const PageContext &context, QWidget *parent = nullptr);

public slots:
    void mount() override;

private:
    void refresh();
    void uploadVoiceFile(const QString &path);
    void confirmVoiceTask(const QString &taskId, const QString &commandId);

    WindowsVoiceRecorder m_voiceRecorder;
    QNetworkAccessManager *m_voiceNetwork = nullptr;
    QLabel *m_voiceStatus = nullptr;
    QCheckBox *m_voiceExecute = nullptr;
    QLabel *m_liveActionStatus = nullptr;
    QTextEdit *m_modelPreview = nullptr;
    QString m_lastLiveActionRequestId;
    QTableWidget *m_commandTable = nullptr;
    QTableWidget *m_serviceTable = nullptr;
    QTableWidget *m_taskSummaryTable = nullptr;
};

#endif
