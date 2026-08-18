#include "sessionclient.h"

#include <QCryptographicHash>
#include <QJsonDocument>
#include <QNetworkAccessManager>
#include <QNetworkProxy>
#include <QNetworkReply>
#include <QNetworkRequest>
#include <QUuid>

namespace {

QString normalizedAccount(const QString &account)
{
    return account.trimmed().toLower();
}

QString firstString(const QJsonObject &object, std::initializer_list<QString> keys)
{
    for (const QString &key : keys) {
        const QJsonValue value = object.value(key);
        if (value.isString()) {
            const QString text = value.toString().trimmed();
            if (!text.isEmpty()) {
                return text;
            }
        } else if (value.isDouble()) {
            return QString::number(value.toVariant().toLongLong());
        }
    }
    return {};
}

bool firstBool(const QJsonObject &object, std::initializer_list<QString> keys, bool fallback)
{
    for (const QString &key : keys) {
        const QJsonValue value = object.value(key);
        if (value.isBool()) {
            return value.toBool();
        }
        if (value.isString()) {
            const QString text = value.toString().trimmed().toLower();
            if (text == QStringLiteral("true") || text == QStringLiteral("1") || text == QStringLiteral("yes")) {
                return true;
            }
            if (text == QStringLiteral("false") || text == QStringLiteral("0") || text == QStringLiteral("no")) {
                return false;
            }
        }
    }
    return fallback;
}

QJsonObject dataObject(const QJsonObject &payload)
{
    if (payload.value(QStringLiteral("data")).isObject()) {
        return payload.value(QStringLiteral("data")).toObject();
    }
    if (payload.value(QStringLiteral("result")).isObject()) {
        return payload.value(QStringLiteral("result")).toObject();
    }
    return payload;
}

QJsonObject userObject(const QJsonObject &data)
{
    if (data.value(QStringLiteral("user")).isObject()) {
        return data.value(QStringLiteral("user")).toObject();
    }
    if (data.value(QStringLiteral("account")).isObject()) {
        return data.value(QStringLiteral("account")).toObject();
    }
    return {};
}

bool hasExplicitFailure(const QJsonObject &payload)
{
    if (payload.contains(QStringLiteral("success")) && !payload.value(QStringLiteral("success")).toBool()) {
        return true;
    }
    if (payload.contains(QStringLiteral("ok")) && !payload.value(QStringLiteral("ok")).toBool()) {
        return true;
    }
    return false;
}

} // namespace

SessionClient::SessionClient(QObject *parent)
    : QObject(parent)
    , m_networkManager(new QNetworkAccessManager(this))
{
    qRegisterMetaType<SessionInfo>("SessionInfo");
    qRegisterMetaType<SessionResult>("SessionResult");
    qRegisterMetaType<SessionAuthMode>("SessionAuthMode");
    m_networkManager->setProxy(QNetworkProxy::NoProxy);
    seedAccounts();
}

void SessionClient::setAuthMode(SessionAuthMode mode)
{
    m_authMode = mode;
}

SessionAuthMode SessionClient::authMode() const
{
    return m_authMode;
}

void SessionClient::setPlatformEndpoint(const QUrl &endpoint)
{
    if (endpoint.toString().trimmed().isEmpty()) {
        return;
    }

    QUrl normalized = endpoint;
    if (normalized.scheme().isEmpty()) {
        normalized = QUrl(QStringLiteral("http://") + endpoint.toString().trimmed());
    }
    m_platformEndpoint = normalized;
}

QUrl SessionClient::platformEndpoint() const
{
    return m_platformEndpoint;
}

bool SessionClient::isBusy() const
{
    return m_busy;
}

SessionResult SessionClient::login(const QString &account, const QString &password, bool rememberLogin)
{
    Q_UNUSED(rememberLogin)

    const QString normalized = normalizedAccount(account);
    if (normalized.isEmpty() || password.isEmpty()) {
        return failLogin(normalized, QStringLiteral("missing_credentials"), QStringLiteral("请输入账号和密码"));
    }

    AccountRecord *record = recordForAccount(normalized);
    if (!record || !record->enabled || !verifyPassword(*record, password)) {
        return failLogin(normalized, QStringLiteral("invalid_credentials"), QStringLiteral("账号或密码错误"));
    }

    SessionInfo session;
    session.sessionId = QUuid::createUuid().toString(QUuid::WithoutBraces);
    session.account = record->account;
    session.role = record->role;
    session.token = QUuid::createUuid().toString(QUuid::WithoutBraces);
    session.landingPageId = landingPageForRole(record->role);
    session.active = true;
    session.requiresPasswordChange = record->passwordIsDefault;
    session.loginAt = QDateTime::currentDateTime();
    m_currentSession = session;

    SessionResult result;
    result.success = true;
    result.message = session.requiresPasswordChange
                         ? QStringLiteral("登录成功，建议先修改初始密码")
                         : QStringLiteral("登录成功");
    result.session = session;
    emit loginSucceeded(m_currentSession);
    emit sessionChanged(m_currentSession);
    return result;
}

void SessionClient::loginAsync(const QString &account, const QString &password, bool rememberLogin)
{
    if (m_authMode == SessionAuthMode::LocalMock) {
        const auto result = login(account, password, rememberLogin);
        emit loginCompleted(result);
        return;
    }

    const QString normalized = normalizedAccount(account);
    if (normalized.isEmpty() || password.isEmpty()) {
        const auto result = failLogin(normalized,
                                      QStringLiteral("missing_credentials"),
                                      QStringLiteral("请输入账号和密码"));
        emit loginCompleted(result);
        return;
    }

    if (m_busy) {
        SessionResult result;
        result.reason = QStringLiteral("request_busy");
        result.message = QStringLiteral("认证请求正在处理中，请稍候");
        emit loginFailed(normalized, result.reason);
        emit loginCompleted(result);
        return;
    }

    submitSparkLogin(normalized, password, rememberLogin);
}

SessionResult SessionClient::changePassword(const QString &account,
                                            const QString &currentPassword,
                                            const QString &nextPassword,
                                            const QString &confirmPassword)
{
    const QString normalized = normalizedAccount(account);
    SessionResult result = validatePasswordChangeInput(normalized, currentPassword, nextPassword, confirmPassword);
    if (!result.reason.isEmpty()) {
        return result;
    }

    AccountRecord *record = recordForAccount(normalized);
    if (!record || !record->enabled || !verifyPassword(*record, currentPassword)) {
        result.reason = QStringLiteral("invalid_current_password");
        result.message = QStringLiteral("当前密码不正确");
        return result;
    }

    record->salt = QUuid::createUuid().toString(QUuid::WithoutBraces);
    record->passwordHash = hashPassword(record->salt, nextPassword);
    record->passwordIsDefault = false;

    if (m_currentSession.active && m_currentSession.account == record->account) {
        m_currentSession.requiresPasswordChange = false;
        emit sessionChanged(m_currentSession);
    }

    result.success = true;
    result.message = QStringLiteral("修改密码成功");
    result.session = m_currentSession;
    emit passwordChanged(record->account);
    return result;
}

void SessionClient::changePasswordAsync(const QString &account,
                                        const QString &currentPassword,
                                        const QString &nextPassword,
                                        const QString &confirmPassword)
{
    const QString normalized = normalizedAccount(account);
    if (m_authMode == SessionAuthMode::LocalMock) {
        const auto result = changePassword(normalized, currentPassword, nextPassword, confirmPassword);
        emit passwordChangeCompleted(result);
        return;
    }

    SessionResult validation = validatePasswordChangeInput(normalized, currentPassword, nextPassword, confirmPassword);
    if (!validation.reason.isEmpty()) {
        emit passwordChangeCompleted(validation);
        return;
    }

    if (m_busy) {
        SessionResult result;
        result.reason = QStringLiteral("request_busy");
        result.message = QStringLiteral("认证请求正在处理中，请稍候");
        emit passwordChangeCompleted(result);
        return;
    }

    submitSparkPasswordChange(normalized, currentPassword, nextPassword);
}

void SessionClient::logout()
{
    if (!m_currentSession.active) {
        return;
    }

    const SessionInfo previous = m_currentSession;
    m_currentSession = {};
    emit loggedOut(previous);
    emit sessionChanged(m_currentSession);
}

bool SessionClient::hasActiveSession() const
{
    return m_currentSession.active;
}

SessionInfo SessionClient::currentSession() const
{
    return m_currentSession;
}

QString SessionClient::roleForAccount(const QString &account) const
{
    const QString normalized = normalizedAccount(account);
    if (const AccountRecord *record = recordForAccount(normalized)) {
        return record->role;
    }
    if (isNumericAccount(normalized)) {
        return QStringLiteral("student");
    }
    return QStringLiteral("guest/pending");
}

QString SessionClient::landingPageForRole(const QString &role) const
{
    if (role == QStringLiteral("teacher") || role == QStringLiteral("student")) {
        return QStringLiteral("tasks");
    }
    if (role == QStringLiteral("admin")) {
        return QStringLiteral("users");
    }
    return QStringLiteral("dashboard");
}

QString SessionClient::defaultStudentPassword(const QString &account) const
{
    const QString normalized = normalizedAccount(account);
    return normalized.size() <= 6 ? normalized : normalized.right(6);
}

void SessionClient::submitSparkLogin(const QString &account, const QString &password, bool rememberLogin)
{
    QNetworkRequest request(urlForPath(QStringLiteral("/api/platform/auth/login")));
    request.setHeader(QNetworkRequest::ContentTypeHeader, QStringLiteral("application/json; charset=utf-8"));
    request.setRawHeader("Accept", "application/json");

    QJsonObject body;
    body.insert(QStringLiteral("account"), account);
    body.insert(QStringLiteral("password"), password);
    body.insert(QStringLiteral("remember"), rememberLogin);
    body.insert(QStringLiteral("source"), QStringLiteral("desktop-app"));

    setBusy(true, QStringLiteral("login"));
    auto *reply = m_networkManager->post(request, QJsonDocument(body).toJson(QJsonDocument::Compact));
    connect(reply, &QNetworkReply::finished, this, [this, reply, account]() {
        const QJsonObject payload = replyPayload(reply);
        SessionResult result = parseSparkLoginResult(account, reply, payload);

        if (result.success) {
            m_currentSession = result.session;
            emit loginSucceeded(m_currentSession);
            emit sessionChanged(m_currentSession);
        } else {
            emit loginFailed(account, result.reason);
        }

        setBusy(false);
        emit loginCompleted(result);
        reply->deleteLater();
    });
}

void SessionClient::submitSparkPasswordChange(const QString &account,
                                              const QString &currentPassword,
                                              const QString &nextPassword)
{
    QNetworkRequest request(urlForPath(QStringLiteral("/api/platform/auth/password/change")));
    request.setHeader(QNetworkRequest::ContentTypeHeader, QStringLiteral("application/json; charset=utf-8"));
    request.setRawHeader("Accept", "application/json");
    if (!m_currentSession.token.isEmpty()) {
        request.setRawHeader("Authorization", QByteArrayLiteral("Bearer ") + m_currentSession.token.toUtf8());
    }

    QJsonObject body;
    body.insert(QStringLiteral("account"), account);
    body.insert(QStringLiteral("current_password"), currentPassword);
    body.insert(QStringLiteral("new_password"), nextPassword);
    body.insert(QStringLiteral("source"), QStringLiteral("desktop-app"));

    setBusy(true, QStringLiteral("password_change"));
    auto *reply = m_networkManager->post(request, QJsonDocument(body).toJson(QJsonDocument::Compact));
    connect(reply, &QNetworkReply::finished, this, [this, reply, account]() {
        const QJsonObject payload = replyPayload(reply);
        SessionResult result = parseSparkPasswordChangeResult(reply, payload);
        if (result.success) {
            if (m_currentSession.active && m_currentSession.account == account) {
                m_currentSession.requiresPasswordChange = false;
                result.session = m_currentSession;
                emit sessionChanged(m_currentSession);
            }
            emit passwordChanged(account);
        }

        setBusy(false);
        emit passwordChangeCompleted(result);
        reply->deleteLater();
    });
}

QUrl SessionClient::urlForPath(const QString &path) const
{
    QUrl url = m_platformEndpoint;
    QString basePath = url.path();
    if (basePath.endsWith(QLatin1Char('/'))) {
        basePath.chop(1);
    }

    QString suffix = path.startsWith(QLatin1Char('/')) ? path : QStringLiteral("/") + path;
    const QString platformPrefix = QStringLiteral("/api/platform");
    if (basePath.endsWith(platformPrefix) && suffix.startsWith(platformPrefix + QStringLiteral("/"))) {
        suffix = suffix.mid(platformPrefix.size());
    }

    url.setPath(basePath + suffix);
    url.setQuery(QString());
    url.setFragment(QString());
    return url;
}

SessionResult SessionClient::validatePasswordChangeInput(const QString &account,
                                                         const QString &currentPassword,
                                                         const QString &nextPassword,
                                                         const QString &confirmPassword) const
{
    SessionResult result;
    if (account.isEmpty() || currentPassword.isEmpty() || nextPassword.isEmpty()) {
        result.reason = QStringLiteral("missing_fields");
        result.message = QStringLiteral("请填写账号、当前密码和新密码");
        return result;
    }
    if (nextPassword != confirmPassword) {
        result.reason = QStringLiteral("password_mismatch");
        result.message = QStringLiteral("两次密码不一致");
        return result;
    }
    if (nextPassword.size() < 8) {
        result.reason = QStringLiteral("weak_password");
        result.message = QStringLiteral("新密码至少 8 位");
        return result;
    }
    return result;
}

SessionResult SessionClient::resultFromReplyFailure(QNetworkReply *reply,
                                                    const QJsonObject &payload,
                                                    const QString &fallbackMessage) const
{
    const QJsonObject data = dataObject(payload);
    SessionResult result;
    result.reason = firstString(payload, {QStringLiteral("reason"), QStringLiteral("error"), QStringLiteral("code")});
    if (result.reason.isEmpty()) {
        result.reason = firstString(data, {QStringLiteral("reason"), QStringLiteral("error"), QStringLiteral("code")});
    }

    const int statusCode = reply->attribute(QNetworkRequest::HttpStatusCodeAttribute).toInt();
    if (result.reason.isEmpty()) {
        result.reason = reply->error() != QNetworkReply::NoError
                            ? QStringLiteral("network_error")
                            : QStringLiteral("http_%1").arg(statusCode);
    }

    result.message = firstString(payload, {QStringLiteral("message"), QStringLiteral("detail"), QStringLiteral("msg")});
    if (result.message.isEmpty()) {
        result.message = firstString(data, {QStringLiteral("message"), QStringLiteral("detail"), QStringLiteral("msg")});
    }
    if (result.message.isEmpty()) {
        result.message = reply->error() != QNetworkReply::NoError ? reply->errorString() : fallbackMessage;
    }
    return result;
}

SessionResult SessionClient::parseSparkLoginResult(const QString &requestedAccount,
                                                   QNetworkReply *reply,
                                                   const QJsonObject &payload) const
{
    const int statusCode = reply->attribute(QNetworkRequest::HttpStatusCodeAttribute).toInt();
    const bool httpOk = reply->error() == QNetworkReply::NoError && (statusCode == 0 || statusCode < 400);
    if (!httpOk || hasExplicitFailure(payload)) {
        return resultFromReplyFailure(reply, payload, QStringLiteral("登录请求被 Spark 后端拒绝"));
    }

    const QJsonObject data = dataObject(payload);
    const QJsonObject user = userObject(data);
    const QString account = normalizedAccount(firstString(data, {QStringLiteral("account"),
                                                                 QStringLiteral("student_id"),
                                                                 QStringLiteral("studentId"),
                                                                 QStringLiteral("username"),
                                                                 QStringLiteral("user_name")})
                                             .isEmpty()
                                             ? firstString(user, {QStringLiteral("account"),
                                                                  QStringLiteral("student_id"),
                                                                  QStringLiteral("studentId"),
                                                                  QStringLiteral("username"),
                                                                  QStringLiteral("user_name")})
                                             : firstString(data, {QStringLiteral("account"),
                                                                  QStringLiteral("student_id"),
                                                                  QStringLiteral("studentId"),
                                                                  QStringLiteral("username"),
                                                                  QStringLiteral("user_name")}));
    const QString role = firstString(data, {QStringLiteral("role"), QStringLiteral("user_role")}).isEmpty()
                             ? firstString(user, {QStringLiteral("role"), QStringLiteral("user_role")})
                             : firstString(data, {QStringLiteral("role"), QStringLiteral("user_role")});

    SessionInfo session;
    session.sessionId = firstString(data, {QStringLiteral("session_id"), QStringLiteral("sessionId"), QStringLiteral("sid")});
    if (session.sessionId.isEmpty()) {
        session.sessionId = firstString(payload, {QStringLiteral("session_id"), QStringLiteral("sessionId"), QStringLiteral("sid")});
    }
    if (session.sessionId.isEmpty()) {
        session.sessionId = QUuid::createUuid().toString(QUuid::WithoutBraces);
    }

    session.token = firstString(data,
                                {QStringLiteral("token"),
                                 QStringLiteral("access_token"),
                                 QStringLiteral("session_token"),
                                 QStringLiteral("jwt")});
    if (session.token.isEmpty()) {
        session.token = firstString(payload,
                                    {QStringLiteral("token"),
                                     QStringLiteral("access_token"),
                                     QStringLiteral("session_token"),
                                     QStringLiteral("jwt")});
    }
    session.account = account.isEmpty() ? requestedAccount : account;
    session.role = role.isEmpty() ? roleForAccount(session.account) : role;
    session.landingPageId = landingPageForRole(session.role);
    session.active = true;
    session.requiresPasswordChange = firstBool(data,
                                               {QStringLiteral("requires_password_change"),
                                                QStringLiteral("requiresPasswordChange"),
                                                QStringLiteral("password_is_default")},
                                               firstBool(payload,
                                                         {QStringLiteral("requires_password_change"),
                                                          QStringLiteral("requiresPasswordChange"),
                                                          QStringLiteral("password_is_default")},
                                                         false));
    session.loginAt = QDateTime::currentDateTime();

    SessionResult result;
    result.success = true;
    result.message = firstString(payload, {QStringLiteral("message"), QStringLiteral("msg")});
    if (result.message.isEmpty()) {
        result.message = session.requiresPasswordChange
                             ? QStringLiteral("登录成功，建议先修改初始密码")
                             : QStringLiteral("登录成功");
    }
    result.session = session;
    return result;
}

SessionResult SessionClient::parseSparkPasswordChangeResult(QNetworkReply *reply, const QJsonObject &payload) const
{
    const int statusCode = reply->attribute(QNetworkRequest::HttpStatusCodeAttribute).toInt();
    const bool httpOk = reply->error() == QNetworkReply::NoError && (statusCode == 0 || statusCode < 400);
    if (!httpOk || hasExplicitFailure(payload)) {
        return resultFromReplyFailure(reply, payload, QStringLiteral("修改密码请求被 Spark 后端拒绝"));
    }

    SessionResult result;
    result.success = true;
    result.message = firstString(payload, {QStringLiteral("message"), QStringLiteral("msg")});
    if (result.message.isEmpty()) {
        result.message = firstString(dataObject(payload), {QStringLiteral("message"), QStringLiteral("msg")});
    }
    if (result.message.isEmpty()) {
        result.message = QStringLiteral("修改密码成功");
    }
    result.session = m_currentSession;
    return result;
}

QJsonObject SessionClient::replyPayload(QNetworkReply *reply) const
{
    const QJsonDocument document = QJsonDocument::fromJson(reply->readAll());
    return document.isObject() ? document.object() : QJsonObject{};
}

void SessionClient::setBusy(bool busy, const QString &operation)
{
    if (m_busy == busy) {
        return;
    }
    m_busy = busy;
    emit authBusyChanged(m_busy, operation);
}

void SessionClient::seedAccounts()
{
    const QVector<AccountRecord> defaults = {
        makeRecord(QStringLiteral("developer"), QStringLiteral("developer"), QStringLiteral("password"), false),
        makeRecord(QStringLiteral("teacher.lin"), QStringLiteral("teacher"), QStringLiteral("password"), false),
        makeRecord(QStringLiteral("teacher"), QStringLiteral("teacher"), QStringLiteral("password"), false),
        makeRecord(QStringLiteral("admin.zhao"), QStringLiteral("admin"), QStringLiteral("password"), false),
        makeRecord(QStringLiteral("admin"), QStringLiteral("admin"), QStringLiteral("password"), false),
        makeRecord(QStringLiteral("2026071801"), QStringLiteral("student"), QStringLiteral("071801"), true),
        makeRecord(QStringLiteral("2026071802"), QStringLiteral("student"), QStringLiteral("071802"), true)
    };

    for (const auto &record : defaults) {
        m_accounts.insert(record.account, record);
    }
}

SessionClient::AccountRecord SessionClient::makeRecord(const QString &account,
                                                       const QString &role,
                                                       const QString &password,
                                                       bool passwordIsDefault) const
{
    AccountRecord record;
    record.account = normalizedAccount(account);
    record.role = role;
    record.salt = QUuid::createUuid().toString(QUuid::WithoutBraces);
    record.passwordHash = hashPassword(record.salt, password);
    record.passwordIsDefault = passwordIsDefault;
    return record;
}

SessionClient::AccountRecord *SessionClient::recordForAccount(const QString &account)
{
    const QString normalized = normalizedAccount(account);
    if (m_accounts.contains(normalized)) {
        return &m_accounts[normalized];
    }

    if (isNumericAccount(normalized)) {
        const auto record = makeRecord(normalized, QStringLiteral("student"), defaultStudentPassword(normalized), true);
        m_accounts.insert(normalized, record);
        return &m_accounts[normalized];
    }

    return nullptr;
}

const SessionClient::AccountRecord *SessionClient::recordForAccount(const QString &account) const
{
    const QString normalized = normalizedAccount(account);
    const auto it = m_accounts.constFind(normalized);
    if (it != m_accounts.constEnd()) {
        return &it.value();
    }
    return nullptr;
}

bool SessionClient::verifyPassword(const AccountRecord &record, const QString &password) const
{
    return record.passwordHash == hashPassword(record.salt, password);
}

QString SessionClient::hashPassword(const QString &salt, const QString &password) const
{
    QByteArray digest = salt.toUtf8() + QByteArrayLiteral(":") + password.toUtf8();
    const QByteArray saltBytes = salt.toUtf8();
    for (int i = 0; i < 4096; ++i) {
        digest = QCryptographicHash::hash(digest + saltBytes, QCryptographicHash::Sha256);
    }
    return QString::fromLatin1(digest.toHex());
}

bool SessionClient::isNumericAccount(const QString &account) const
{
    if (account.isEmpty()) {
        return false;
    }
    for (const QChar ch : account) {
        if (!ch.isDigit()) {
            return false;
        }
    }
    return true;
}

SessionResult SessionClient::failLogin(const QString &account, const QString &reason, const QString &message)
{
    SessionResult result;
    result.reason = reason;
    result.message = message;
    emit loginFailed(account, reason);
    return result;
}
