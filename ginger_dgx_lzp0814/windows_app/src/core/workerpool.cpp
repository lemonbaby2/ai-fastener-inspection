#include "workerpool.h"

#include <QMetaObject>
#include <QPointer>
#include <QRunnable>
#include <QThread>

WorkerPool::WorkerPool(QObject *parent)
    : QObject(parent)
{
    m_pool.setMaxThreadCount(qMax(2, QThread::idealThreadCount()));
}

WorkerPool::~WorkerPool()
{
    m_pool.waitForDone(1000);
}

void WorkerPool::run(const QString &taskId, Task task)
{
    QPointer<WorkerPool> guard(this);
    auto runnable = QRunnable::create([guard, taskId, task = std::move(task)]() mutable {
        if (!guard) {
            return;
        }

        try {
            const QVariant result = task ? task() : QVariant();
            if (!guard) {
                return;
            }
            QMetaObject::invokeMethod(guard.data(), [guard, taskId, result]() {
                if (guard) {
                    emit guard->taskFinished(taskId, result);
                }
            }, Qt::QueuedConnection);
        } catch (const std::exception &ex) {
            if (!guard) {
                return;
            }
            const QString message = QString::fromLocal8Bit(ex.what());
            QMetaObject::invokeMethod(guard.data(), [guard, taskId, message]() {
                if (guard) {
                    emit guard->taskFailed(taskId, message);
                }
            }, Qt::QueuedConnection);
        } catch (...) {
            if (!guard) {
                return;
            }
            QMetaObject::invokeMethod(guard.data(), [guard, taskId]() {
                if (guard) {
                    emit guard->taskFailed(taskId, QStringLiteral("未知线程池任务异常"));
                }
            }, Qt::QueuedConnection);
        }
    });

    m_pool.start(runnable);
}

int WorkerPool::maxThreadCount() const
{
    return m_pool.maxThreadCount();
}

void WorkerPool::setMaxThreadCount(int count)
{
    m_pool.setMaxThreadCount(qMax(1, count));
}
