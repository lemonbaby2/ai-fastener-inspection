#ifndef SESSIONCLIENT_H
#define SESSIONCLIENT_H

#include <QDateTime>
#include <QHash>
#include <QJsonObject>
#include <QObject>
#include <QString>
#include <QUrl>

class QNetworkAccessManager;
class QNetworkReply;

struct SessionInfo {
    QString sessionId;
    QString account;
    QString role;
    QString token;
    QString landingPageId;
    bool active = false;
    bool requiresPasswordChange = false;
    QDateTime loginAt;
};

struct SessionResult {
    bool success = false;
    QString reason;
    QString message;
    SessionInfo session;
};

enum class SessionAuthMode {
    LocalMock,
    SparkHttp
};

class SessionClient : public QObject {
    Q_OBJECT

public:
    explicit SessionClient(QObject *parent = nullptr);

    void setAuthMode(SessionAuthMode mode);
    SessionAuthMode authMode() const;
    void setPlatformEndpoint(const QUrl &endpoint);
    QUrl platformEndpoint() const;
    bool isBusy() const;

    SessionResult login(const QString &account, const QString &password, bool rememberLogin = false);
    void loginAsync(const QString &account, const QString &password, bool rememberLogin = false);
    SessionResult changePassword(const QString &account,
                                 const QString &currentPassword,
                                 const QString &nextPassword,
                                 const QString &confirmPassword);
    void changePasswordAsync(const QString &account,
                             const QString &currentPassword,
                             const QString &nextPassword,
                             const QString &confirmPassword);
    void logout();

    bool hasActiveSession() const;
    SessionInfo currentSession() const;
    QString roleForAccount(const QString &account) const;
    QString landingPageForRole(const QString &role) const;
    QString defaultStudentPassword(const QString &account) const;

signals:
    void loginSucceeded(const SessionInfo &session);
    void sessionChanged(const SessionInfo &session);
    void loginFailed(const QString &account, const QString &reason);
    void loginCompleted(const SessionResult &result);
    void passwordChanged(const QString &account);
    void passwordChangeCompleted(const SessionResult &result);
    void loggedOut(const SessionInfo &previousSession);
    void authBusyChanged(bool busy, const QString &operation);

private:
    struct AccountRecord {
        QString account;
        QString role;
        QString salt;
        QString passwordHash;
        bool enabled = true;
        bool passwordIsDefault = false;
    };

    void seedAccounts();
    void submitSparkLogin(const QString &account, const QString &password, bool rememberLogin);
    void submitSparkPasswordChange(const QString &account,
                                   const QString &currentPassword,
                                   const QString &nextPassword);
    QUrl urlForPath(const QString &path) const;
    SessionResult validatePasswordChangeInput(const QString &account,
                                              const QString &currentPassword,
                                              const QString &nextPassword,
                                              const QString &confirmPassword) const;
    SessionResult resultFromReplyFailure(QNetworkReply *reply, const QJsonObject &payload, const QString &fallbackMessage) const;
    SessionResult parseSparkLoginResult(const QString &requestedAccount,
                                        QNetworkReply *reply,
                                        const QJsonObject &payload) const;
    SessionResult parseSparkPasswordChangeResult(QNetworkReply *reply, const QJsonObject &payload) const;
    QJsonObject replyPayload(QNetworkReply *reply) const;
    void setBusy(bool busy, const QString &operation = QString());
    AccountRecord makeRecord(const QString &account,
                             const QString &role,
                             const QString &password,
                             bool passwordIsDefault) const;
    AccountRecord *recordForAccount(const QString &account);
    const AccountRecord *recordForAccount(const QString &account) const;
    bool verifyPassword(const AccountRecord &record, const QString &password) const;
    QString hashPassword(const QString &salt, const QString &password) const;
    bool isNumericAccount(const QString &account) const;
    SessionResult failLogin(const QString &account, const QString &reason, const QString &message);

    QHash<QString, AccountRecord> m_accounts;
    SessionInfo m_currentSession;
    QNetworkAccessManager *m_networkManager = nullptr;
    QUrl m_platformEndpoint = QUrl(QStringLiteral("http://192.168.1.217:8877"));
    SessionAuthMode m_authMode = SessionAuthMode::LocalMock;
    bool m_busy = false;
};

Q_DECLARE_METATYPE(SessionInfo)
Q_DECLARE_METATYPE(SessionResult)
Q_DECLARE_METATYPE(SessionAuthMode)

#endif
