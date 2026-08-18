#ifndef TEACHINGREPOSITORY_H
#define TEACHINGREPOSITORY_H

#include <QString>
#include <QVector>

struct TeachingArtifact {
    QString id;
    QString kind;
    QString week;
    QString owner;
    QString fileName;
    QString storedPath;
    QString sha256;
    QString status;
    QString createdAt;
    int score = -1;
};

class TeachingRepository {
public:
    explicit TeachingRepository(QString rootPath = {});

    QString rootPath() const;
    TeachingArtifact publishMaterial(const QString &sourcePath, const QString &week, const QString &teacher);
    TeachingArtifact submitResult(const QString &sourcePath, const QString &week, const QString &studentOrGroup);
    bool gradeSubmission(const QString &artifactId, int score, const QString &teacher, QString *error = nullptr);
    bool saveIdea(const QString &week, const QString &owner, const QString &title, const QString &problem,
                  const QString &sensors, const QString &safety, const QString &metrics);
    QVector<TeachingArtifact> materials() const;
    QVector<TeachingArtifact> submissions() const;

private:
    TeachingArtifact archive(const QString &sourcePath, const QString &kind, const QString &week, const QString &owner);
    QVector<TeachingArtifact> readManifest() const;
    bool appendManifest(const TeachingArtifact &artifact, const QString &event, const QString &actor = {});
    QString manifestPath() const;
    QString ideasPath() const;

    QString m_rootPath;
};

#endif
