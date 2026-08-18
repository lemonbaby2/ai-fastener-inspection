#ifndef WORKERPOOL_H
#define WORKERPOOL_H

#include <QObject>
#include <QThreadPool>
#include <QVariant>

#include <functional>

class WorkerPool : public QObject {
    Q_OBJECT

public:
    using Task = std::function<QVariant()>;

    explicit WorkerPool(QObject *parent = nullptr);
    ~WorkerPool() override;

    void run(const QString &taskId, Task task);
    int maxThreadCount() const;
    void setMaxThreadCount(int count);

signals:
    void taskFinished(const QString &taskId, const QVariant &result);
    void taskFailed(const QString &taskId, const QString &message);

private:
    QThreadPool m_pool;
};

#endif
