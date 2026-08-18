#ifndef WINDOWSVOICERECORDER_H
#define WINDOWSVOICERECORDER_H

#include <QString>

class WindowsVoiceRecorder {
public:
    WindowsVoiceRecorder();
    ~WindowsVoiceRecorder();

    bool start(QString *errorMessage = nullptr);
    QString stop(QString *errorMessage = nullptr);
    bool isRecording() const;

private:
    bool runCommand(const QString &command, QString *errorMessage);

    QString m_alias;
    QString m_outputPath;
    bool m_recording = false;
};

#endif
