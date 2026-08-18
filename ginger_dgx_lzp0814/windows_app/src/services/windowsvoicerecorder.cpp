#include "windowsvoicerecorder.h"

#include <QCoreApplication>
#include <QDateTime>
#include <QDir>
#include <QStandardPaths>

#ifdef Q_OS_WIN
#include <windows.h>
#include <mmsystem.h>
#endif

WindowsVoiceRecorder::WindowsVoiceRecorder()
    : m_alias(QStringLiteral("ginger_voice_%1").arg(QCoreApplication::applicationPid()))
{
}

WindowsVoiceRecorder::~WindowsVoiceRecorder()
{
#ifdef Q_OS_WIN
    if (m_recording) {
        mciSendStringW(QStringLiteral("stop %1").arg(m_alias).toStdWString().c_str(), nullptr, 0, nullptr);
    }
    mciSendStringW(QStringLiteral("close %1").arg(m_alias).toStdWString().c_str(), nullptr, 0, nullptr);
#endif
}

bool WindowsVoiceRecorder::start(QString *errorMessage)
{
#ifndef Q_OS_WIN
    if (errorMessage) *errorMessage = QStringLiteral("当前平台不支持 Windows 原生录音");
    return false;
#else
    if (m_recording) return true;

    const QString directory = QStandardPaths::writableLocation(QStandardPaths::AppLocalDataLocation)
                              + QStringLiteral("/recordings");
    if (!QDir().mkpath(directory)) {
        if (errorMessage) *errorMessage = QStringLiteral("无法创建录音目录: %1").arg(directory);
        return false;
    }
    m_outputPath = QDir(directory).filePath(QStringLiteral("voice_%1.wav")
                                               .arg(QDateTime::currentDateTime().toString(QStringLiteral("yyyyMMdd_HHmmss_zzz"))));

    mciSendStringW(QStringLiteral("close %1").arg(m_alias).toStdWString().c_str(), nullptr, 0, nullptr);
    if (!runCommand(QStringLiteral("open new type waveaudio alias %1").arg(m_alias), errorMessage)) return false;
    if (!runCommand(QStringLiteral("set %1 time format ms bitspersample 16 samplespersec 16000 channels 1 bytespersec 32000 alignment 2")
                        .arg(m_alias), errorMessage)) {
        mciSendStringW(QStringLiteral("close %1").arg(m_alias).toStdWString().c_str(), nullptr, 0, nullptr);
        return false;
    }
    if (!runCommand(QStringLiteral("record %1").arg(m_alias), errorMessage)) {
        mciSendStringW(QStringLiteral("close %1").arg(m_alias).toStdWString().c_str(), nullptr, 0, nullptr);
        return false;
    }
    m_recording = true;
    return true;
#endif
}

QString WindowsVoiceRecorder::stop(QString *errorMessage)
{
#ifndef Q_OS_WIN
    if (errorMessage) *errorMessage = QStringLiteral("当前平台不支持 Windows 原生录音");
    return {};
#else
    if (!m_recording) return {};
    m_recording = false;

    QString error;
    bool ok = runCommand(QStringLiteral("stop %1").arg(m_alias), &error);
    QString safePath = QDir::toNativeSeparators(m_outputPath);
    safePath.remove(QLatin1Char('"'));
    ok = runCommand(QStringLiteral("save %1 \"%2\"").arg(m_alias, safePath), &error) && ok;
    mciSendStringW(QStringLiteral("close %1").arg(m_alias).toStdWString().c_str(), nullptr, 0, nullptr);
    if (!ok) {
        if (errorMessage) *errorMessage = error;
        return {};
    }
    return m_outputPath;
#endif
}

bool WindowsVoiceRecorder::isRecording() const
{
    return m_recording;
}

bool WindowsVoiceRecorder::runCommand(const QString &command, QString *errorMessage)
{
#ifndef Q_OS_WIN
    Q_UNUSED(command)
    if (errorMessage) *errorMessage = QStringLiteral("不支持的录音平台");
    return false;
#else
    const MCIERROR code = mciSendStringW(command.toStdWString().c_str(), nullptr, 0, nullptr);
    if (code == 0) return true;

    wchar_t buffer[256] = {};
    if (mciGetErrorStringW(code, buffer, 256)) {
        if (errorMessage) *errorMessage = QString::fromWCharArray(buffer);
    } else if (errorMessage) {
        *errorMessage = QStringLiteral("Windows 录音错误 %1").arg(code);
    }
    return false;
#endif
}
