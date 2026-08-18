#ifndef SECONDARYPROGRAMMINGPAGE_H
#define SECONDARYPROGRAMMINGPAGE_H

#include "pages/basepage.h"

class QComboBox;
class QLabel;
class QLineEdit;
class QPlainTextEdit;
class QPushButton;
class QTableWidget;

class SecondaryProgrammingPage : public BasePage {
    Q_OBJECT

public:
    explicit SecondaryProgrammingPage(const PageContext &context, QWidget *parent = nullptr);

public slots:
    void mount() override;

private:
    void refreshCommands();
    void refreshDevices();
    void updatePreview();
    void updateSafetyState();
    void submit(bool execute);
    void appendResult(const QString &requestId, const QString &mode, const QString &result);

    QTableWidget *m_commandTable = nullptr;
    QComboBox *m_deviceCombo = nullptr;
    QLineEdit *m_phraseInput = nullptr;
    QPlainTextEdit *m_parametersInput = nullptr;
    QPlainTextEdit *m_apiPreview = nullptr;
    QLabel *m_commandSummary = nullptr;
    QLabel *m_endpointLabel = nullptr;
    QLabel *m_safetyLabel = nullptr;
    QLabel *m_resultStatus = nullptr;
    QPushButton *m_executeButton = nullptr;
    QTableWidget *m_resultTable = nullptr;
};

#endif

