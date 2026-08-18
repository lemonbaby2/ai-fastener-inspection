#ifndef SPEECHTEXTPAGE_H
#define SPEECHTEXTPAGE_H

#include "pages/basepage.h"

class QLabel;
class QNetworkAccessManager;
class QPlainTextEdit;
class QPushButton;
class QTableWidget;

class SpeechTextPage : public BasePage {
    Q_OBJECT

public:
    explicit SpeechTextPage(const PageContext &context, QWidget *parent = nullptr);

public slots:
    void mount() override;
    void unmount() override;

private:
    void refresh();
    void simulateUtterance(const QString &text);
    void submitTranscribedCommand(const QString &utterance);

    QLabel *m_micStatus = nullptr;
    QLabel *m_asrBadge = nullptr;
    QLabel *m_ttsBadge = nullptr;
    QLabel *m_vlmBadge = nullptr;
    QLabel *m_safetyBanner = nullptr;
    QPlainTextEdit *m_sessionLog = nullptr;
    QPlainTextEdit *m_commandInput = nullptr;
    QPushButton *m_simulateButton = nullptr;
    QPushButton *m_submitButton = nullptr;
    QPushButton *m_clearButton = nullptr;
    QTableWidget *m_intentTable = nullptr;
    QTableWidget *m_endpointTable = nullptr;
    QNetworkAccessManager *m_network = nullptr;
    QStringList m_recentIntents;
    int m_simulateCounter = 0;
    bool m_requestInFlight = false;
};

#endif
