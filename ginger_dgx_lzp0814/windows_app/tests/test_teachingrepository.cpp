#include <QFile>
#include <QTemporaryDir>
#include <QtTest>

#include "services/teachingrepository.h"

class TestTeachingRepository : public QObject {
    Q_OBJECT

private slots:
    void materialSubmissionIdeaAndGradeArePersisted();
};

void TestTeachingRepository::materialSubmissionIdeaAndGradeArePersisted()
{
    QTemporaryDir directory;
    QVERIFY(directory.isValid());

    const QString samplePath = directory.filePath(QStringLiteral("sample.txt"));
    QFile sample(samplePath);
    QVERIFY(sample.open(QIODevice::WriteOnly));
    QCOMPARE(sample.write("ginger teaching artifact\n"), 25);
    sample.close();

    TeachingRepository repository(directory.filePath(QStringLiteral("repo")));
    const auto material = repository.publishMaterial(samplePath, QStringLiteral("W01"), QStringLiteral("teacher"));
    const auto submission = repository.submitResult(samplePath, QStringLiteral("W01"), QStringLiteral("group-03"));
    QVERIFY(!material.id.isEmpty());
    QVERIFY(!submission.id.isEmpty());
    QVERIFY(QFile::exists(material.storedPath));
    QVERIFY(QFile::exists(submission.storedPath));
    QCOMPARE(material.sha256.size(), 64);
    QCOMPARE(repository.materials().size(), 1);
    QCOMPARE(repository.submissions().size(), 1);

    QVERIFY(repository.saveIdea(QStringLiteral("W01"), QStringLiteral("group-03"), QStringLiteral("弱网诊断"),
                                QStringLiteral("降低状态桥抖动"), QStringLiteral("延迟与丢包"),
                                QStringLiteral("不发布运动命令"), QStringLiteral("P95 延迟下降 20%")));
    QVERIFY(QFile::exists(directory.filePath(QStringLiteral("repo/ideas.jsonl"))));

    QString error;
    QVERIFY(repository.gradeSubmission(submission.id, 92, QStringLiteral("teacher"), &error));
    const auto submissions = repository.submissions();
    QCOMPARE(submissions.size(), 1);
    QCOMPARE(submissions.constFirst().score, 92);
    QCOMPARE(submissions.constFirst().status, QStringLiteral("已验收"));
}

QTEST_MAIN(TestTeachingRepository)
#include "test_teachingrepository.moc"
