#include <QtTest/QtTest>

#include <QJsonDocument>
#include <QJsonObject>
#include <QQueue>
#include <QSignalSpy>
#include <QTcpServer>
#include <QTcpSocket>
#include <QUrl>

#include "services/sessionclient.h"

namespace {

struct CapturedHttpRequest {
    QString method;
    QString path;
    QJsonObject body;
    QByteArray authorization;
};

class FakeSparkAuthServer : public QObject {
    Q_OBJECT

public:
    explicit FakeSparkAuthServer(QObject *parent = nullptr)
        : QObject(parent)
    {
        connect(&m_server, &QTcpServer::newConnection, this, [this]() {
            while (m_server.hasPendingConnections()) {
                auto *socket = m_server.nextPendingConnection();
                socket->setParent(this);
                connect(socket, &QTcpSocket::readyRead, this, [this, socket]() {
                    readSocket(socket);
                });
            }
        });
    const QList<quint16> ports = {18080, 18081, 18083, 18084};
        for (quint16 port : ports) {
            if (m_server.listen(QHostAddress::AnyIPv4, port)) {
                break;
            }
        }
    }

    QUrl baseUrl() const
    {
        return QUrl(QStringLiteral("http://127.0.0.1:%1").arg(m_server.serverPort()));
    }

    bool isListening() const
    {
        return m_server.isListening();
    }

    QString errorString() const
    {
        return m_server.errorString();
    }

    void enqueueJson(int statusCode, const QJsonObject &body)
    {
        m_responses.enqueue({statusCode, QJsonDocument(body).toJson(QJsonDocument::Compact)});
    }

    QVector<CapturedHttpRequest> requests;

private:
    void readSocket(QTcpSocket *socket)
    {
        socket->setProperty("buffer", socket->property("buffer").toByteArray() + socket->readAll());
        const QByteArray buffer = socket->property("buffer").toByteArray();
        const int headerEnd = buffer.indexOf("\r\n\r\n");
        if (headerEnd < 0) {
            return;
        }

        const QByteArray headers = buffer.left(headerEnd);
        int contentLength = 0;
        const QList<QByteArray> lines = headers.split('\n');
        for (const QByteArray &line : lines) {
            const QByteArray trimmed = line.trimmed();
            if (trimmed.toLower().startsWith("content-length:")) {
                contentLength = trimmed.mid(QByteArrayLiteral("content-length:").size()).trimmed().toInt();
            }
        }
        if (buffer.size() < headerEnd + 4 + contentLength) {
            return;
        }

        const QByteArray bodyBytes = buffer.mid(headerEnd + 4, contentLength);
        CapturedHttpRequest request;
        const QList<QByteArray> requestLine = lines.isEmpty() ? QList<QByteArray>{} : lines.first().trimmed().split(' ');
        if (requestLine.size() >= 2) {
            request.method = QString::fromLatin1(requestLine.at(0));
            request.path = QString::fromLatin1(requestLine.at(1));
        }
        for (const QByteArray &line : lines) {
            const QByteArray trimmed = line.trimmed();
            if (trimmed.toLower().startsWith("authorization:")) {
                request.authorization = trimmed.mid(QByteArrayLiteral("authorization:").size()).trimmed();
            }
        }
        request.body = QJsonDocument::fromJson(bodyBytes).object();
        requests.append(request);

        const auto response = m_responses.isEmpty()
                                  ? QPair<int, QByteArray>{404, QByteArrayLiteral("{\"success\":false,\"reason\":\"not_found\"}")}
                                  : m_responses.dequeue();
        const QByteArray statusText = response.first >= 400 ? QByteArrayLiteral("ERROR") : QByteArrayLiteral("OK");
        const QByteArray header = QByteArrayLiteral("HTTP/1.1 ") + QByteArray::number(response.first) + QByteArrayLiteral(" ")
                                  + statusText + QByteArrayLiteral("\r\nContent-Type: application/json\r\nContent-Length: ")
                                  + QByteArray::number(response.second.size()) + QByteArrayLiteral("\r\nConnection: close\r\n\r\n");
        socket->write(header + response.second);
        socket->disconnectFromHost();
    }

    QTcpServer m_server;
    QQueue<QPair<int, QByteArray>> m_responses;
};

} // namespace

class TestSessionClient : public QObject {
    Q_OBJECT

private slots:
    void studentDefaultPasswordCreatesMemorySession();
    void rejectsWrongPasswordWithoutSession();
    void changePasswordRequiresCurrentPasswordAndUpdatesLogin();
    void changePasswordAcceptsSpecialCharacters();
    void routesKnownRolesToExpectedLandingPages();
    void logoutClearsActiveSession();
    void sparkHttpLoginPostsPlatformAuthPayloadAndStoresSession();
    void sparkHttpLoginFailureDoesNotCreateSession();
    void sparkHttpPasswordChangePostsSparkPayload();
};

void TestSessionClient::studentDefaultPasswordCreatesMemorySession()
{
    SessionClient client;
    QSignalSpy spy(&client, &SessionClient::sessionChanged);

    const auto result = client.login(QStringLiteral("2026071801"), QStringLiteral("071801"));

    QVERIFY(result.success);
    QVERIFY(client.hasActiveSession());
    QCOMPARE(result.session.account, QStringLiteral("2026071801"));
    QCOMPARE(result.session.role, QStringLiteral("student"));
    QCOMPARE(result.session.landingPageId, QStringLiteral("tasks"));
    QVERIFY(result.session.requiresPasswordChange);
    QVERIFY(!result.session.sessionId.isEmpty());
    QVERIFY(!result.session.token.isEmpty());
    QCOMPARE(spy.count(), 1);
}

void TestSessionClient::rejectsWrongPasswordWithoutSession()
{
    SessionClient client;
    QSignalSpy failedSpy(&client, &SessionClient::loginFailed);

    const auto result = client.login(QStringLiteral("2026071801"), QStringLiteral("wrong"));

    QVERIFY(!result.success);
    QCOMPARE(result.reason, QStringLiteral("invalid_credentials"));
    QVERIFY(!client.hasActiveSession());
    QCOMPARE(failedSpy.count(), 1);
}

void TestSessionClient::changePasswordRequiresCurrentPasswordAndUpdatesLogin()
{
    SessionClient client;

    auto bad = client.changePassword(QStringLiteral("2026071801"),
                                     QStringLiteral("wrong"),
                                     QStringLiteral("new-password-01!"),
                                     QStringLiteral("new-password-01!"));
    QVERIFY(!bad.success);
    QCOMPARE(bad.reason, QStringLiteral("invalid_current_password"));

    auto changed = client.changePassword(QStringLiteral("2026071801"),
                                         QStringLiteral("071801"),
                                         QStringLiteral("new-password-01!"),
                                         QStringLiteral("new-password-01!"));
    QVERIFY(changed.success);

    auto oldLogin = client.login(QStringLiteral("2026071801"), QStringLiteral("071801"));
    QVERIFY(!oldLogin.success);

    auto newLogin = client.login(QStringLiteral("2026071801"), QStringLiteral("new-password-01!"));
    QVERIFY(newLogin.success);
    QVERIFY(!newLogin.session.requiresPasswordChange);
}

void TestSessionClient::changePasswordAcceptsSpecialCharacters()
{
    SessionClient client;

    const QString specialPassword = QStringLiteral("new-password_01!");
    auto changed = client.changePassword(QStringLiteral("2026071801"),
                                         QStringLiteral("071801"),
                                         specialPassword,
                                         specialPassword);
    QVERIFY(changed.success);
    QVERIFY(!client.login(QStringLiteral("2026071801"), QStringLiteral("071801")).success);
    QVERIFY(client.login(QStringLiteral("2026071801"), specialPassword).success);
}

void TestSessionClient::routesKnownRolesToExpectedLandingPages()
{
    SessionClient client;

    QCOMPARE(client.login(QStringLiteral("developer"), QStringLiteral("password")).session.landingPageId,
             QStringLiteral("dashboard"));
    client.logout();

    QCOMPARE(client.login(QStringLiteral("teacher.lin"), QStringLiteral("password")).session.landingPageId,
             QStringLiteral("tasks"));
    client.logout();

    QCOMPARE(client.login(QStringLiteral("admin.zhao"), QStringLiteral("password")).session.landingPageId,
             QStringLiteral("users"));
}

void TestSessionClient::logoutClearsActiveSession()
{
    SessionClient client;
    QSignalSpy spy(&client, &SessionClient::sessionChanged);

    QVERIFY(client.login(QStringLiteral("developer"), QStringLiteral("password")).success);
    QVERIFY(client.hasActiveSession());

    client.logout();

    QVERIFY(!client.hasActiveSession());
    QVERIFY(client.currentSession().token.isEmpty());
    QCOMPARE(spy.count(), 2);
}

void TestSessionClient::sparkHttpLoginPostsPlatformAuthPayloadAndStoresSession()
{
    FakeSparkAuthServer server;
    QVERIFY2(server.isListening(), qPrintable(server.errorString()));
    server.enqueueJson(200,
                       QJsonObject{{QStringLiteral("success"), true},
                                   {QStringLiteral("token"), QStringLiteral("spark-token")},
                                   {QStringLiteral("session_id"), QStringLiteral("spark-session")},
                                   {QStringLiteral("user"),
                                    QJsonObject{{QStringLiteral("account"), QStringLiteral("2026071801")},
                                                {QStringLiteral("role"), QStringLiteral("student")}}},
                                   {QStringLiteral("requires_password_change"), true}});

    SessionClient client;
    client.setAuthMode(SessionAuthMode::SparkHttp);
    client.setPlatformEndpoint(server.baseUrl());
    QSignalSpy completed(&client, &SessionClient::loginCompleted);

    client.loginAsync(QStringLiteral("2026071801"), QStringLiteral("071801"), true);

    QVERIFY(completed.wait(1000));
    const auto result = completed.takeFirst().at(0).value<SessionResult>();
    QVERIFY2(result.success,
             qPrintable(result.reason + QStringLiteral(" / ") + result.message
                        + QStringLiteral(" / requests=") + QString::number(server.requests.size())));
    QCOMPARE(result.session.account, QStringLiteral("2026071801"));
    QCOMPARE(result.session.role, QStringLiteral("student"));
    QCOMPARE(result.session.token, QStringLiteral("spark-token"));
    QCOMPARE(result.session.sessionId, QStringLiteral("spark-session"));
    QCOMPARE(result.session.landingPageId, QStringLiteral("tasks"));
    QVERIFY(result.session.requiresPasswordChange);
    QVERIFY(client.hasActiveSession());

    QCOMPARE(server.requests.size(), 1);
    const auto request = server.requests.first();
    QCOMPARE(request.method, QStringLiteral("POST"));
    QCOMPARE(request.path, QStringLiteral("/api/platform/auth/login"));
    QCOMPARE(request.body.value(QStringLiteral("account")).toString(), QStringLiteral("2026071801"));
    QCOMPARE(request.body.value(QStringLiteral("password")).toString(), QStringLiteral("071801"));
    QCOMPARE(request.body.value(QStringLiteral("remember")).toBool(), true);
    QCOMPARE(request.body.value(QStringLiteral("source")).toString(), QStringLiteral("desktop-app"));
}

void TestSessionClient::sparkHttpLoginFailureDoesNotCreateSession()
{
    FakeSparkAuthServer server;
    QVERIFY2(server.isListening(), qPrintable(server.errorString()));
    server.enqueueJson(401,
                       QJsonObject{{QStringLiteral("success"), false},
                                   {QStringLiteral("reason"), QStringLiteral("invalid_credentials")},
                                   {QStringLiteral("message"), QStringLiteral("账号或密码错误")}});

    SessionClient client;
    client.setAuthMode(SessionAuthMode::SparkHttp);
    client.setPlatformEndpoint(server.baseUrl());
    QSignalSpy completed(&client, &SessionClient::loginCompleted);
    QSignalSpy failed(&client, &SessionClient::loginFailed);

    client.loginAsync(QStringLiteral("2026071801"), QStringLiteral("wrong"), false);

    QVERIFY(completed.wait(1000));
    const auto result = completed.takeFirst().at(0).value<SessionResult>();
    QVERIFY(!result.success);
    QCOMPARE(result.reason, QStringLiteral("invalid_credentials"));
    QCOMPARE(result.message, QStringLiteral("账号或密码错误"));
    QVERIFY(!client.hasActiveSession());
    QCOMPARE(failed.count(), 1);

    QCOMPARE(server.requests.size(), 1);
    QCOMPARE(server.requests.first().path, QStringLiteral("/api/platform/auth/login"));
}

void TestSessionClient::sparkHttpPasswordChangePostsSparkPayload()
{
    FakeSparkAuthServer server;
    QVERIFY2(server.isListening(), qPrintable(server.errorString()));
    server.enqueueJson(200,
                       QJsonObject{{QStringLiteral("success"), true},
                                   {QStringLiteral("message"), QStringLiteral("修改密码成功")}});

    SessionClient client;
    client.setAuthMode(SessionAuthMode::SparkHttp);
    client.setPlatformEndpoint(server.baseUrl());
    QSignalSpy completed(&client, &SessionClient::passwordChangeCompleted);
    QSignalSpy changed(&client, &SessionClient::passwordChanged);

    client.changePasswordAsync(QStringLiteral("2026071801"),
                               QStringLiteral("071801"),
                               QStringLiteral("new-password-01!"),
                               QStringLiteral("new-password-01!"));

    QVERIFY(completed.wait(1000));
    const auto result = completed.takeFirst().at(0).value<SessionResult>();
    QVERIFY2(result.success,
             qPrintable(result.reason + QStringLiteral(" / ") + result.message
                        + QStringLiteral(" / requests=") + QString::number(server.requests.size())));
    QCOMPARE(result.message, QStringLiteral("修改密码成功"));
    QCOMPARE(changed.count(), 1);

    QCOMPARE(server.requests.size(), 1);
    const auto request = server.requests.first();
    QCOMPARE(request.method, QStringLiteral("POST"));
    QCOMPARE(request.path, QStringLiteral("/api/platform/auth/password/change"));
    QCOMPARE(request.body.value(QStringLiteral("account")).toString(), QStringLiteral("2026071801"));
    QCOMPARE(request.body.value(QStringLiteral("current_password")).toString(), QStringLiteral("071801"));
    QCOMPARE(request.body.value(QStringLiteral("new_password")).toString(), QStringLiteral("new-password-01!"));
    QCOMPARE(request.body.value(QStringLiteral("source")).toString(), QStringLiteral("desktop-app"));
}

QTEST_MAIN(TestSessionClient)
#include "test_sessionclient.moc"
