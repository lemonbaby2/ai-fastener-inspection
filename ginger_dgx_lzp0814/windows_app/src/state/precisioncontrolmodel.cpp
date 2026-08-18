#include "precisioncontrolmodel.h"

#include <QtGlobal>

namespace {

QString glyphForDirection(const QString &direction, int sign)
{
    if (direction.contains(QStringLiteral("逆")) || direction.contains(QStringLiteral("反转")) ||
        direction.contains(QStringLiteral("左旋")) || direction.contains(QStringLiteral("内旋"))) {
        return QStringLiteral("↶");
    }
    if (direction.contains(QStringLiteral("顺")) || direction.contains(QStringLiteral("正转")) ||
        direction.contains(QStringLiteral("右旋")) || direction.contains(QStringLiteral("外旋"))) {
        return QStringLiteral("↷");
    }
    if (direction.contains(QStringLiteral("左")) || direction.contains(QStringLiteral("内收"))) {
        return QStringLiteral("←");
    }
    if (direction.contains(QStringLiteral("右")) || direction.contains(QStringLiteral("外展"))) {
        return QStringLiteral("→");
    }
    if (direction.contains(QStringLiteral("前")) || direction.contains(QStringLiteral("上")) ||
        direction.contains(QStringLiteral("抬")) || direction.contains(QStringLiteral("伸展")) ||
        direction.contains(QStringLiteral("弯曲"))) {
        return QStringLiteral("↑");
    }
    if (direction.contains(QStringLiteral("后")) || direction.contains(QStringLiteral("下")) ||
        direction.contains(QStringLiteral("低")) || direction.contains(QStringLiteral("收回")) ||
        direction.contains(QStringLiteral("伸直"))) {
        return QStringLiteral("↓");
    }
    if (direction.contains(QStringLiteral("张开"))) {
        return QStringLiteral("−");
    }
    return sign < 0 ? QStringLiteral("−") : QStringLiteral("+");
}

PrecisionJointSpec joint(const QString &name,
                         const QString &label,
                         const QString &group,
                         const QString &negative,
                         const QString &positive,
                         double minRad,
                         double maxRad,
                         double stepRad)
{
    PrecisionJointSpec spec;
    spec.name = name;
    spec.label = label;
    spec.group = group;
    spec.negativeDirection = negative;
    spec.positiveDirection = positive;
    spec.negativeGlyph = glyphForDirection(negative, -1);
    spec.positiveGlyph = glyphForDirection(positive, +1);
    spec.minRad = minRad;
    spec.maxRad = maxRad;
    spec.defaultStepRad = stepRad;
    return spec;
}

} // namespace

QVector<PrecisionJointSpec> PrecisionControlModel::gingerJointSpecs()
{
    return {
        joint(QStringLiteral("back_wheel"), QStringLiteral("后轮"), QStringLiteral("底盘"), QStringLiteral("反转"), QStringLiteral("正转"), -6.28, 6.28, 0.05),
        joint(QStringLiteral("left_front_wheel"), QStringLiteral("左前轮"), QStringLiteral("底盘"), QStringLiteral("反转"), QStringLiteral("正转"), -6.28, 6.28, 0.05),
        joint(QStringLiteral("right_front_wheel"), QStringLiteral("右前轮"), QStringLiteral("底盘"), QStringLiteral("反转"), QStringLiteral("正转"), -6.28, 6.28, 0.05),
        joint(QStringLiteral("knee"), QStringLiteral("膝部"), QStringLiteral("躯干"), QStringLiteral("收回"), QStringLiteral("伸展"), -0.45, 0.45, 0.02),
        joint(QStringLiteral("lumbar_pitch"), QStringLiteral("腰部俯仰"), QStringLiteral("躯干"), QStringLiteral("后仰"), QStringLiteral("前俯"), -0.52, 0.52, 0.02),
        joint(QStringLiteral("lumbar_roll"), QStringLiteral("腰部横滚"), QStringLiteral("躯干"), QStringLiteral("左倾"), QStringLiteral("右倾"), -0.45, 0.45, 0.02),
        joint(QStringLiteral("lumbar_yaw"), QStringLiteral("腰部偏航"), QStringLiteral("躯干"), QStringLiteral("左转"), QStringLiteral("右转"), -0.70, 0.70, 0.03),
        joint(QStringLiteral("neck_pitch"), QStringLiteral("颈部俯仰"), QStringLiteral("头部"), QStringLiteral("低头"), QStringLiteral("抬头"), -0.35, 0.35, 0.02),
        joint(QStringLiteral("neck_roll"), QStringLiteral("颈部横滚"), QStringLiteral("头部"), QStringLiteral("左倾"), QStringLiteral("右倾"), -0.25, 0.25, 0.02),
        joint(QStringLiteral("neck_yaw"), QStringLiteral("颈部偏航"), QStringLiteral("头部"), QStringLiteral("左"), QStringLiteral("右"), -0.785, 0.785, 0.03),
        joint(QStringLiteral("left_shoulder_pitch"), QStringLiteral("左肩俯仰"), QStringLiteral("左臂"), QStringLiteral("后摆"), QStringLiteral("前摆"), -1.57, 1.57, 0.04),
        joint(QStringLiteral("left_shoulder_roll"), QStringLiteral("左肩横滚"), QStringLiteral("左臂"), QStringLiteral("内收"), QStringLiteral("外展"), -1.20, 1.20, 0.04),
        joint(QStringLiteral("left_elbow_pitch"), QStringLiteral("左肘俯仰"), QStringLiteral("左臂"), QStringLiteral("伸直"), QStringLiteral("弯曲"), -1.57, 1.57, 0.04),
        joint(QStringLiteral("left_elbow_yaw"), QStringLiteral("左肘偏航"), QStringLiteral("左臂"), QStringLiteral("内旋"), QStringLiteral("外旋"), -1.57, 1.57, 0.04),
        joint(QStringLiteral("left_wrist_pitch"), QStringLiteral("左腕俯仰"), QStringLiteral("左腕"), QStringLiteral("下压"), QStringLiteral("上抬"), -1.20, 1.20, 0.03),
        joint(QStringLiteral("left_wrist_roll"), QStringLiteral("左腕横滚"), QStringLiteral("左腕"), QStringLiteral("逆时针"), QStringLiteral("顺时针"), -1.57, 1.57, 0.03),
        joint(QStringLiteral("left_wrist_yaw"), QStringLiteral("左腕偏航"), QStringLiteral("左腕"), QStringLiteral("左摆"), QStringLiteral("右摆"), -1.57, 1.57, 0.03),
        joint(QStringLiteral("right_shoulder_pitch"), QStringLiteral("右肩俯仰"), QStringLiteral("右臂"), QStringLiteral("后摆"), QStringLiteral("前摆"), -1.57, 1.57, 0.04),
        joint(QStringLiteral("right_shoulder_roll"), QStringLiteral("右肩横滚"), QStringLiteral("右臂"), QStringLiteral("内收"), QStringLiteral("外展"), -1.20, 1.20, 0.04),
        joint(QStringLiteral("right_elbow_pitch"), QStringLiteral("右肘俯仰"), QStringLiteral("右臂"), QStringLiteral("伸直"), QStringLiteral("弯曲"), -1.57, 1.57, 0.04),
        joint(QStringLiteral("right_elbow_yaw"), QStringLiteral("右肘偏航"), QStringLiteral("右臂"), QStringLiteral("内旋"), QStringLiteral("外旋"), -1.57, 1.57, 0.04),
        joint(QStringLiteral("right_wrist_pitch"), QStringLiteral("右腕俯仰"), QStringLiteral("右腕"), QStringLiteral("下压"), QStringLiteral("上抬"), -1.20, 1.20, 0.03),
        joint(QStringLiteral("right_wrist_roll"), QStringLiteral("右腕横滚"), QStringLiteral("右腕"), QStringLiteral("逆时针"), QStringLiteral("顺时针"), -1.57, 1.57, 0.03),
        joint(QStringLiteral("right_wrist_yaw"), QStringLiteral("右腕偏航"), QStringLiteral("右腕"), QStringLiteral("左摆"), QStringLiteral("右摆"), -1.57, 1.57, 0.03),
        joint(QStringLiteral("left_thumb"), QStringLiteral("左拇指"), QStringLiteral("左手"), QStringLiteral("张开"), QStringLiteral("弯曲"), 0.00, 0.85, 0.03),
        joint(QStringLiteral("left_index"), QStringLiteral("左食指"), QStringLiteral("左手"), QStringLiteral("张开"), QStringLiteral("弯曲"), 0.00, 0.85, 0.03),
        joint(QStringLiteral("left_middle"), QStringLiteral("左中指"), QStringLiteral("左手"), QStringLiteral("张开"), QStringLiteral("弯曲"), 0.00, 0.85, 0.03),
        joint(QStringLiteral("left_ring"), QStringLiteral("左无名指"), QStringLiteral("左手"), QStringLiteral("张开"), QStringLiteral("弯曲"), 0.00, 0.85, 0.03),
        joint(QStringLiteral("left_pinky"), QStringLiteral("左小指"), QStringLiteral("左手"), QStringLiteral("张开"), QStringLiteral("弯曲"), 0.00, 0.85, 0.03),
        joint(QStringLiteral("right_thumb"), QStringLiteral("右拇指"), QStringLiteral("右手"), QStringLiteral("张开"), QStringLiteral("弯曲"), 0.00, 0.85, 0.03),
        joint(QStringLiteral("right_index"), QStringLiteral("右食指"), QStringLiteral("右手"), QStringLiteral("张开"), QStringLiteral("弯曲"), 0.00, 0.85, 0.03),
        joint(QStringLiteral("right_middle"), QStringLiteral("右中指"), QStringLiteral("右手"), QStringLiteral("张开"), QStringLiteral("弯曲"), 0.00, 0.85, 0.03),
        joint(QStringLiteral("right_ring"), QStringLiteral("右无名指"), QStringLiteral("右手"), QStringLiteral("张开"), QStringLiteral("弯曲"), 0.00, 0.85, 0.03),
        joint(QStringLiteral("right_pinky"), QStringLiteral("右小指"), QStringLiteral("右手"), QStringLiteral("张开"), QStringLiteral("弯曲"), 0.00, 0.85, 0.03)
    };
}

QStringList PrecisionControlModel::jointNames(const QVector<PrecisionJointSpec> &joints)
{
    QStringList names;
    names.reserve(joints.size());
    for (const auto &spec : joints) {
        names.push_back(spec.name);
    }
    return names;
}

PrecisionMotionDraft PrecisionControlModel::makeJointJogDraft(const PrecisionJointSpec &spec, double currentRad, double stepRad, int directionSign)
{
    const int sign = directionSign < 0 ? -1 : 1;
    const double safeStep = qMax(0.0, stepRad);
    const double target = qBound(spec.minRad, currentRad + safeStep * sign, spec.maxRad);

    PrecisionMotionDraft draft;
    draft.functionName = QStringLiteral("precision_joint_jog");
    draft.jointName = spec.name;
    draft.label = spec.label.isEmpty() ? spec.name : spec.label;
    draft.direction = sign < 0 ? spec.negativeDirection : spec.positiveDirection;
    draft.currentRad = currentRad;
    draft.targetRad = target;
    draft.stepRad = safeStep;
    draft.requiresConfirmation = true;
    draft.preview = QStringLiteral("%1 %2: 当前 %3 rad -> 目标 %4 rad，需确认后运动")
                        .arg(draft.label,
                             draft.direction,
                             QString::number(currentRad, 'f', 3),
                             QString::number(target, 'f', 3));
    return draft;
}
