#ifndef PRECISIONCONTROLMODEL_H
#define PRECISIONCONTROLMODEL_H

#include <QString>
#include <QStringList>
#include <QVector>

struct PrecisionJointSpec {
    QString name;
    QString label;
    QString group;
    QString negativeDirection;
    QString positiveDirection;
    QString negativeGlyph;
    QString positiveGlyph;
    double minRad = -1.57;
    double maxRad = 1.57;
    double defaultStepRad = 0.05;
};

struct PrecisionMotionDraft {
    QString functionName;
    QString jointName;
    QString label;
    QString direction;
    QString preview;
    double currentRad = 0.0;
    double targetRad = 0.0;
    double stepRad = 0.0;
    bool requiresConfirmation = true;
};

class PrecisionControlModel {
public:
    static QVector<PrecisionJointSpec> gingerJointSpecs();
    static QStringList jointNames(const QVector<PrecisionJointSpec> &joints);
    static PrecisionMotionDraft makeJointJogDraft(const PrecisionJointSpec &spec, double currentRad, double stepRad, int directionSign);
};

#endif
