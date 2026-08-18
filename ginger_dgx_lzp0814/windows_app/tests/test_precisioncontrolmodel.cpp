#include <QtTest/QtTest>

#include "state/precisioncontrolmodel.h"

class TestPrecisionControlModel : public QObject {
    Q_OBJECT

private slots:
    void exposesAllGingerJoints();
    void jointJogDraftRequiresConfirmationAndClampsRange();
    void shoulderJointsExposeDirectionalGlyphs();
};

void TestPrecisionControlModel::exposesAllGingerJoints()
{
    const auto joints = PrecisionControlModel::gingerJointSpecs();
    QVERIFY(joints.size() >= 34);

    const auto names = PrecisionControlModel::jointNames(joints);
    QVERIFY(names.contains(QStringLiteral("neck_yaw")));
    QVERIFY(names.contains(QStringLiteral("lumbar_pitch")));
    QVERIFY(names.contains(QStringLiteral("left_shoulder_pitch")));
    QVERIFY(names.contains(QStringLiteral("right_wrist_yaw")));
    QVERIFY(names.contains(QStringLiteral("left_thumb")));
    QVERIFY(names.contains(QStringLiteral("right_pinky")));
}

void TestPrecisionControlModel::jointJogDraftRequiresConfirmationAndClampsRange()
{
    PrecisionJointSpec spec;
    spec.name = QStringLiteral("neck_yaw");
    spec.group = QStringLiteral("头部");
    spec.negativeDirection = QStringLiteral("左");
    spec.positiveDirection = QStringLiteral("右");
    spec.minRad = -0.5;
    spec.maxRad = 0.5;
    spec.defaultStepRad = 0.1;

    const auto draft = PrecisionControlModel::makeJointJogDraft(spec, 0.48, 0.2, +1);
    QCOMPARE(draft.functionName, QStringLiteral("precision_joint_jog"));
    QCOMPARE(draft.jointName, QStringLiteral("neck_yaw"));
    QCOMPARE(draft.targetRad, 0.5);
    QVERIFY(draft.requiresConfirmation);
    QVERIFY(draft.preview.contains(QStringLiteral("右")));
    QVERIFY(draft.preview.contains(QStringLiteral("确认")));
}

void TestPrecisionControlModel::shoulderJointsExposeDirectionalGlyphs()
{
    const auto joints = PrecisionControlModel::gingerJointSpecs();
    const auto names = PrecisionControlModel::jointNames(joints);
    for (const auto &name : {QStringLiteral("left_shoulder_pitch"),
                             QStringLiteral("left_shoulder_roll"),
                             QStringLiteral("right_shoulder_pitch"),
                             QStringLiteral("right_shoulder_roll")}) {
        QVERIFY(names.contains(name));
    }

    auto findSpec = [&joints](const QString &name) {
        for (const auto &spec : joints) {
            if (spec.name == name) {
                return spec;
            }
        }
        return PrecisionJointSpec{};
    };

    const auto pitch = findSpec(QStringLiteral("left_shoulder_pitch"));
    const auto roll = findSpec(QStringLiteral("right_shoulder_roll"));
    QVERIFY(!pitch.negativeGlyph.isEmpty());
    QVERIFY(!pitch.positiveGlyph.isEmpty());
    QVERIFY(!roll.negativeGlyph.isEmpty());
    QVERIFY(!roll.positiveGlyph.isEmpty());
    QVERIFY(pitch.negativeGlyph != pitch.negativeDirection);
    QVERIFY(roll.positiveGlyph != roll.positiveDirection);
}

QTEST_MAIN(TestPrecisionControlModel)
#include "test_precisioncontrolmodel.moc"
