#include <QtTest/QtTest>

#include <QJsonDocument>
#include <QSignalSpy>
#include <QTemporaryDir>

#include "core/workerpool.h"
#include "services/actionclient.h"
#include "services/auditclient.h"
#include "services/sessionclient.h"

class TestAuditClient : public QObject {
    Q_OBJECT

private slots:
    void auditClientRecordsSessionEventsWithoutSecrets();
    void auditClientRecordsActionQueueAndFeedback();
};

void TestAuditClient::auditClientRecordsSessionEventsWithoutSecrets()
{
    SessionClient sessionClient;
    QTemporaryDir temporaryDir;
    QVERIFY(temporaryDir.isValid());
    AuditClient auditClient(nullptr, temporaryDir.filePath(QStringLiteral("audit.jsonl")));
    auditClient.attachSessionClient(&sessionClient);

    const auto login = sessionClient.login(QStringLiteral("2026071801"), QStringLiteral("071801"));
    QVERIFY(login.success);
    QVERIFY(sessionClient.changePassword(QStringLiteral("2026071801"),
                                         QStringLiteral("071801"),
                                         QStringLiteral("new-password-01!"),
                                         QStringLiteral("new-password-01!")).success);
    sessionClient.logout();

    const auto records = auditClient.records(20);
    QVERIFY(records.size() >= 3);

    bool sawLogin = false;
    bool sawPassword = false;
    bool sawLogout = false;
    for (const auto &record : records) {
        sawLogin = sawLogin || (record.category == QStringLiteral("login") && record.summary.contains(QStringLiteral("登录成功")));
        sawPassword = sawPassword || (record.category == QStringLiteral("account") && record.summary.contains(QStringLiteral("修改密码")));
        sawLogout = sawLogout || (record.category == QStringLiteral("login") && record.summary.contains(QStringLiteral("退出登录")));

        const QByteArray metadataJson = QJsonDocument(record.metadata).toJson(QJsonDocument::Compact);
        QVERIFY(!metadataJson.contains(login.session.token.toUtf8()));
        QVERIFY(!metadataJson.contains("071801"));
        QVERIFY(!metadataJson.contains("new-password-01!"));
    }
    QVERIFY(sawLogin);
    QVERIFY(sawPassword);
    QVERIFY(sawLogout);
}

void TestAuditClient::auditClientRecordsActionQueueAndFeedback()
{
    WorkerPool workerPool;
    ActionClient actionClient(&workerPool);
    SessionClient sessionClient;
    QTemporaryDir temporaryDir;
    QVERIFY(temporaryDir.isValid());
    AuditClient auditClient(nullptr, temporaryDir.filePath(QStringLiteral("audit.jsonl")));
    auditClient.attachSessionClient(&sessionClient);
    auditClient.attachActionClient(&actionClient);
    QSignalSpy auditSpy(&auditClient, &AuditClient::auditWritten);

    QVERIFY(sessionClient.login(QStringLiteral("developer"), QStringLiteral("password")).success);
    actionClient.manualPulse(QStringLiteral("forward"), ActionPriority::P1);

    QTRY_VERIFY_WITH_TIMEOUT(auditSpy.count() >= 4, 1000);

    const auto records = auditClient.records(30);
    bool sawQueued = false;
    bool sawRejectedFeedback = false;
    for (const auto &record : records) {
        sawQueued = sawQueued || (record.category == QStringLiteral("control")
                                  && record.summary.contains(QStringLiteral("manual_pulse"))
                                  && record.summary.contains(QStringLiteral("已入队")));
        sawRejectedFeedback = sawRejectedFeedback || (record.category == QStringLiteral("control")
                                                      && record.summary.contains(QStringLiteral("near_obstacle")));
    }
    QVERIFY(sawQueued);
    QVERIFY(sawRejectedFeedback);
}

QTEST_MAIN(TestAuditClient)
#include "test_auditclient.moc"
