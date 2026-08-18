#include <QtTest/QtTest>
#include <QSignalSpy>

#include "core/workerpool.h"

class TestWorkerPool : public QObject {
    Q_OBJECT

private slots:
    void runsTaskAndReturnsResult();
};

void TestWorkerPool::runsTaskAndReturnsResult()
{
    WorkerPool pool;
    QSignalSpy spy(&pool, &WorkerPool::taskFinished);

    pool.run(QStringLiteral("sample"), []() {
        return QVariant(QStringLiteral("ok"));
    });

    QVERIFY(spy.wait(1000));
    QCOMPARE(spy.takeFirst().at(0).toString(), QStringLiteral("sample"));
}

QTEST_MAIN(TestWorkerPool)
#include "test_workerpool.moc"
