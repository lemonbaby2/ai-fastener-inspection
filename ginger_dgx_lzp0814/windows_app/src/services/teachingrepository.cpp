#include "teachingrepository.h"

#include <QCryptographicHash>
#include <QDateTime>
#include <QDir>
#include <QFile>
#include <QFileInfo>
#include <QJsonDocument>
#include <QJsonObject>
#include <QSaveFile>
#include <QStandardPaths>
#include <QUuid>

namespace {

QJsonObject toJson(const TeachingArtifact &artifact, const QString &event, const QString &actor)
{
    return {
        {QStringLiteral("event"), event},
        {QStringLiteral("id"), artifact.id},
        {QStringLiteral("kind"), artifact.kind},
        {QStringLiteral("week"), artifact.week},
        {QStringLiteral("owner"), artifact.owner},
        {QStringLiteral("actor"), actor},
        {QStringLiteral("file_name"), artifact.fileName},
        {QStringLiteral("stored_path"), artifact.storedPath},
        {QStringLiteral("sha256"), artifact.sha256},
        {QStringLiteral("status"), artifact.status},
        {QStringLiteral("created_at"), artifact.createdAt},
        {QStringLiteral("score"), artifact.score}
    };
}

TeachingArtifact fromJson(const QJsonObject &object)
{
    TeachingArtifact artifact;
    artifact.id = object.value(QStringLiteral("id")).toString();
    artifact.kind = object.value(QStringLiteral("kind")).toString();
    artifact.week = object.value(QStringLiteral("week")).toString();
    artifact.owner = object.value(QStringLiteral("owner")).toString();
    artifact.fileName = object.value(QStringLiteral("file_name")).toString();
    artifact.storedPath = object.value(QStringLiteral("stored_path")).toString();
    artifact.sha256 = object.value(QStringLiteral("sha256")).toString();
    artifact.status = object.value(QStringLiteral("status")).toString();
    artifact.createdAt = object.value(QStringLiteral("created_at")).toString();
    artifact.score = object.value(QStringLiteral("score")).toInt(-1);
    return artifact;
}

QString defaultRoot()
{
    const QString configured = qEnvironmentVariable("GINGER_TEACHING_REPO");
    if (!configured.trimmed().isEmpty()) {
        return QDir::cleanPath(configured);
    }
    return QDir(QStandardPaths::writableLocation(QStandardPaths::AppLocalDataLocation))
        .filePath(QStringLiteral("teaching_repository"));
}

} // namespace

TeachingRepository::TeachingRepository(QString rootPath)
    : m_rootPath(rootPath.trimmed().isEmpty() ? defaultRoot() : QDir::cleanPath(rootPath))
{
    QDir().mkpath(m_rootPath);
}

QString TeachingRepository::rootPath() const
{
    return m_rootPath;
}

TeachingArtifact TeachingRepository::publishMaterial(const QString &sourcePath, const QString &week, const QString &teacher)
{
    return archive(sourcePath, QStringLiteral("material"), week, teacher);
}

TeachingArtifact TeachingRepository::submitResult(const QString &sourcePath, const QString &week, const QString &studentOrGroup)
{
    return archive(sourcePath, QStringLiteral("submission"), week, studentOrGroup);
}

TeachingArtifact TeachingRepository::archive(const QString &sourcePath, const QString &kind, const QString &week, const QString &owner)
{
    const QFileInfo source(sourcePath);
    if (!source.exists() || !source.isFile()) {
        return {};
    }

    TeachingArtifact artifact;
    artifact.id = QUuid::createUuid().toString(QUuid::WithoutBraces);
    artifact.kind = kind;
    artifact.week = week;
    artifact.owner = owner;
    artifact.fileName = source.fileName();
    artifact.createdAt = QDateTime::currentDateTimeUtc().toString(Qt::ISODateWithMs);
    artifact.status = kind == QStringLiteral("material") ? QStringLiteral("已下发") : QStringLiteral("待验收");

    const QString directory = QDir(m_rootPath).filePath(QStringLiteral("%1/%2").arg(week, kind));
    if (!QDir().mkpath(directory)) {
        return {};
    }
    const QString storedName = QStringLiteral("%1_%2").arg(artifact.id.left(8), source.fileName());
    artifact.storedPath = QDir(directory).filePath(storedName);
    if (!QFile::copy(source.absoluteFilePath(), artifact.storedPath)) {
        return {};
    }

    QFile stored(artifact.storedPath);
    if (stored.open(QIODevice::ReadOnly)) {
        artifact.sha256 = QString::fromLatin1(QCryptographicHash::hash(stored.readAll(), QCryptographicHash::Sha256).toHex());
    }
    if (!appendManifest(artifact, kind == QStringLiteral("material") ? QStringLiteral("material_published")
                                                                      : QStringLiteral("submission_uploaded"),
                        owner)) {
        QFile::remove(artifact.storedPath);
        return {};
    }
    return artifact;
}

bool TeachingRepository::gradeSubmission(const QString &artifactId, int score, const QString &teacher, QString *error)
{
    const auto entries = readManifest();
    for (auto it = entries.crbegin(); it != entries.crend(); ++it) {
        if (it->id != artifactId || it->kind != QStringLiteral("submission")) {
            continue;
        }
        TeachingArtifact graded = *it;
        graded.score = qBound(0, score, 100);
        graded.status = QStringLiteral("已验收");
        if (!appendManifest(graded, QStringLiteral("submission_graded"), teacher)) {
            if (error) *error = QStringLiteral("无法写入教学仓库清单");
            return false;
        }
        return true;
    }
    if (error) *error = QStringLiteral("没有可验收的学生提交");
    return false;
}

bool TeachingRepository::saveIdea(const QString &week, const QString &owner, const QString &title, const QString &problem,
                                  const QString &sensors, const QString &safety, const QString &metrics)
{
    if (title.trimmed().isEmpty() || problem.trimmed().isEmpty()) {
        return false;
    }
    QFile ideas(ideasPath());
    if (!ideas.open(QIODevice::WriteOnly | QIODevice::Append | QIODevice::Text)) {
        return false;
    }
    const QJsonObject object = {
        {QStringLiteral("event"), QStringLiteral("idea_submitted")},
        {QStringLiteral("id"), QUuid::createUuid().toString(QUuid::WithoutBraces)},
        {QStringLiteral("week"), week},
        {QStringLiteral("owner"), owner},
        {QStringLiteral("title"), title.trimmed()},
        {QStringLiteral("problem"), problem.trimmed()},
        {QStringLiteral("sensors"), sensors.trimmed()},
        {QStringLiteral("safety"), safety.trimmed()},
        {QStringLiteral("metrics"), metrics.trimmed()},
        {QStringLiteral("created_at"), QDateTime::currentDateTimeUtc().toString(Qt::ISODateWithMs)}
    };
    ideas.write(QJsonDocument(object).toJson(QJsonDocument::Compact));
    ideas.write("\n");
    return ideas.flush();
}

QVector<TeachingArtifact> TeachingRepository::materials() const
{
    QVector<TeachingArtifact> result;
    for (const auto &entry : readManifest()) {
        if (entry.kind == QStringLiteral("material")) result.push_back(entry);
    }
    return result;
}

QVector<TeachingArtifact> TeachingRepository::submissions() const
{
    QVector<TeachingArtifact> result;
    for (const auto &entry : readManifest()) {
        if (entry.kind == QStringLiteral("submission")) result.push_back(entry);
    }
    return result;
}

QString TeachingRepository::manifestPath() const
{
    return QDir(m_rootPath).filePath(QStringLiteral("manifest.jsonl"));
}

QString TeachingRepository::ideasPath() const
{
    return QDir(m_rootPath).filePath(QStringLiteral("ideas.jsonl"));
}

bool TeachingRepository::appendManifest(const TeachingArtifact &artifact, const QString &event, const QString &actor)
{
    QFile manifest(manifestPath());
    if (!manifest.open(QIODevice::WriteOnly | QIODevice::Append | QIODevice::Text)) {
        return false;
    }
    manifest.write(QJsonDocument(toJson(artifact, event, actor)).toJson(QJsonDocument::Compact));
    manifest.write("\n");
    return manifest.flush();
}

QVector<TeachingArtifact> TeachingRepository::readManifest() const
{
    QFile manifest(manifestPath());
    if (!manifest.open(QIODevice::ReadOnly | QIODevice::Text)) {
        return {};
    }

    QVector<TeachingArtifact> ordered;
    QHash<QString, int> indexById;
    while (!manifest.atEnd()) {
        const auto document = QJsonDocument::fromJson(manifest.readLine());
        if (!document.isObject()) continue;
        const auto artifact = fromJson(document.object());
        if (artifact.id.isEmpty()) continue;
        if (indexById.contains(artifact.id)) {
            ordered[indexById.value(artifact.id)] = artifact;
        } else {
            indexById.insert(artifact.id, ordered.size());
            ordered.push_back(artifact);
        }
    }
    return ordered;
}
