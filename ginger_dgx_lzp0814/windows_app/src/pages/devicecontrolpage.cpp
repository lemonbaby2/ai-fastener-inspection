#include "devicecontrolpage.h"

#include <QButtonGroup>
#include <QComboBox>
#include <QDateTime>
#include <QDoubleSpinBox>
#include <QFrame>
#include <QGridLayout>
#include <QGroupBox>
#include <QHBoxLayout>
#include <QHeaderView>
#include <QLabel>
#include <QPainter>
#include <QPushButton>
#include <QScrollArea>
#include <QSizePolicy>
#include <QSlider>
#include <QTableWidget>
#include <QTabWidget>
#include <QTextEdit>
#include <QVBoxLayout>

#include <algorithm>
#include <cmath>
#include <limits>

#include "core/appstatemachine.h"
#include "services/actionclient.h"
#include "services/platformgateway.h"
#include "ui/uifactory.h"

namespace {

QString radText(double value)
{
    return QStringLiteral("%1 rad").arg(QString::number(value, 'f', 3));
}

QString degText(double value)
{
    return QStringLiteral("%1 deg").arg(QString::number(value * 180.0 / M_PI, 'f', 1));
}

bool isVerifiedPrecisionJoint(const QString &jointName)
{
    return jointName == QStringLiteral("neck_yaw")
           || jointName == QStringLiteral("neck_pitch")
           || jointName == QStringLiteral("neck_roll")
           || jointName == QStringLiteral("left_elbow_pitch")
           || jointName == QStringLiteral("right_elbow_pitch")
           || jointName == QStringLiteral("left_elbow_yaw")
           || jointName == QStringLiteral("right_elbow_yaw")
           || jointName.contains(QStringLiteral("wrist"))
           || jointName.contains(QStringLiteral("thumb"))
           || jointName.contains(QStringLiteral("index"))
           || jointName.contains(QStringLiteral("middle"))
           || jointName.contains(QStringLiteral("ring"))
           || jointName.contains(QStringLiteral("pinky"));
}

QString unavailablePrecisionJointReason(const QString &jointName)
{
    if (jointName.contains(QStringLiteral("wheel"))) {
        return QStringLiteral("轮子使用底盘速度控制，不提供关节角度控制");
    }
    if (jointName.contains(QStringLiteral("shoulder"))) {
        return QStringLiteral("肩部动作范围大，待限位和空间验收后开放");
    }
    if (jointName == QStringLiteral("knee") || jointName.startsWith(QStringLiteral("lumbar_"))) {
        return QStringLiteral("躯干关节需要平衡与 homing 验收，当前不开放");
    }
    return QStringLiteral("该关节当前未开放真实控制");
}

QLabel *smallTelemetry(const QString &label, const QString &value, Severity severity, QWidget *parent)
{
    auto *widget = new QLabel(QStringLiteral("<span style='color:#68736F;font-size:10px;'>%1</span><br><b style='color:#17201D;font-size:18px;'>%2</b>")
                                  .arg(label.toHtmlEscaped(), value.toHtmlEscaped()), parent);
    widget->setTextFormat(Qt::RichText);
    widget->setMinimumHeight(58);
    widget->setAlignment(Qt::AlignCenter);
    const QString border = severity == Severity::Danger ? QStringLiteral("#E9B6BB") :
                           severity == Severity::Warning ? QStringLiteral("#EDCFAA") :
                           severity == Severity::Success ? QStringLiteral("#BDDCD5") : QStringLiteral("#D8DFDC");
    widget->setStyleSheet(QStringLiteral("background:#FFFFFF;border:1px solid %1;border-radius:6px;padding:8px;").arg(border));
    return widget;
}

void setTelemetry(QLabel *label, const QString &name, const QString &value, Severity severity)
{
    if (!label) return;
    label->setText(QStringLiteral("<span style='color:#68736F;font-size:10px;'>%1</span><br><b style='color:#17201D;font-size:18px;'>%2</b>")
                       .arg(name.toHtmlEscaped(), value.toHtmlEscaped()));
    const QString border = severity == Severity::Danger ? QStringLiteral("#E9B6BB") :
                           severity == Severity::Warning ? QStringLiteral("#EDCFAA") :
                           severity == Severity::Success ? QStringLiteral("#BDDCD5") : QStringLiteral("#D8DFDC");
    label->setStyleSheet(QStringLiteral("background:#FFFFFF;border:1px solid %1;border-radius:6px;padding:8px;").arg(border));
}

void updateStatusPill(QLabel *label, const QString &text, Severity severity)
{
    if (!label) return;
    QString foreground = QStringLiteral("#5B667A");
    QString background = QStringLiteral("#EEF2F7");
    if (severity == Severity::Success) {
        foreground = QStringLiteral("#188F5B");
        background = QStringLiteral("#E8F6EF");
    } else if (severity == Severity::Warning) {
        foreground = QStringLiteral("#B87503");
        background = QStringLiteral("#FFF3D8");
    } else if (severity == Severity::Danger) {
        foreground = QStringLiteral("#C83A3A");
        background = QStringLiteral("#FDECEC");
    }
    label->setText(text);
    label->setStyleSheet(QStringLiteral("QLabel { color:%1; background:%2; border:1px solid %1; border-radius:4px; padding:4px 8px; font-weight:600; }")
                             .arg(foreground, background));
}

class LidarSafetyMap : public QWidget {
public:
    explicit LidarSafetyMap(QWidget *parent = nullptr)
        : QWidget(parent)
    {
        setObjectName(QStringLiteral("lidarSafetyMap"));
        setMinimumSize(260, 230);
        setSizePolicy(QSizePolicy::Expanding, QSizePolicy::Expanding);
    }

protected:
    void paintEvent(QPaintEvent *) override
    {
        QPainter painter(this);
        painter.setRenderHint(QPainter::Antialiasing, true);
        painter.fillRect(rect(), QColor(QStringLiteral("#F7F9F8")));

        const QRectF area = rect().adjusted(16, 16, -16, -16);
        const QPointF center = area.center();
        const double radius = qMin(area.width(), area.height()) * 0.42;

        painter.setPen(QPen(QColor(QStringLiteral("#D8DFDC")), 1));
        for (int i = 1; i <= 3; ++i) {
            const double r = radius * i / 3.0;
            painter.drawEllipse(center, r, r);
        }

        painter.setPen(QPen(QColor(QStringLiteral("#AAB6B1")), 1, Qt::DashLine));
        painter.drawLine(QPointF(center.x(), center.y() - radius), QPointF(center.x(), center.y() + radius));
        painter.drawLine(QPointF(center.x() - radius, center.y()), QPointF(center.x() + radius, center.y()));

        painter.setPen(Qt::NoPen);
        painter.setBrush(QColor(QStringLiteral("#17201D")));
        const QRectF robot(center.x() - 14, center.y() - 22, 28, 44);
        painter.drawRoundedRect(robot, 5, 5);
        painter.setBrush(QColor(QStringLiteral("#55D19F")));
        const QPointF nose[] = {
            QPointF(center.x(), center.y() - 34),
            QPointF(center.x() - 8, center.y() - 20),
            QPointF(center.x() + 8, center.y() - 20)
        };
        painter.drawPolygon(nose, 3);

        const QVariantList points = property("scanPoints").toList();
        if (points.isEmpty()) {
            painter.setPen(QColor(QStringLiteral("#8A9792")));
            const QString message = property("lidarMessage").toString();
            painter.drawText(area.adjusted(28, 38, -28, -38), Qt::AlignCenter | Qt::TextWordWrap,
                             message.isEmpty() ? QStringLiteral("等待 DGX /scan 实时点云") : message);
        } else {
            painter.setPen(Qt::NoPen);
            const double maxRange = 8.0;
            const int stride = qMax(1, points.size() / 180);
            for (int index = 0; index < points.size(); index += stride) {
                const QPointF scanPoint = points.at(index).toPointF();
                const double angle = scanPoint.x();
                const double distance = scanPoint.y();
                if (!std::isfinite(distance) || distance <= 0.0 || distance > maxRange) continue;
                const double scaled = qMax(3.0, distance / maxRange * radius);
                const QPointF point(center.x() - std::sin(angle) * scaled,
                                    center.y() - std::cos(angle) * scaled);
                painter.setBrush(distance < 0.6 ? QColor(QStringLiteral("#C83A3A"))
                                                : distance < 0.9 ? QColor(QStringLiteral("#C46A0A"))
                                                                 : QColor(QStringLiteral("#2868A9")));
                painter.drawEllipse(point, 2.6, 2.6);
            }
        }

        painter.setPen(QPen(QColor(QStringLiteral("#68736F")), 1));
        painter.drawText(QRectF(area.left(), area.top(), area.width(), 20), Qt::AlignCenter, QStringLiteral("FRONT"));
        painter.drawText(QRectF(area.left(), area.bottom() - 20, area.width(), 20), Qt::AlignCenter, QStringLiteral("REAR"));
        painter.drawText(QRectF(area.left(), center.y() - 10, 44, 20), Qt::AlignLeft | Qt::AlignVCenter, QStringLiteral("LEFT"));
        painter.drawText(QRectF(area.right() - 48, center.y() - 10, 48, 20), Qt::AlignRight | Qt::AlignVCenter, QStringLiteral("RIGHT"));
    }
};

} // namespace

DeviceControlPage::DeviceControlPage(const PageContext &context, QWidget *parent)
    : BasePage(QStringLiteral("device-control"), QStringLiteral("设备控制"), context, parent)
    , m_jointSpecs(PrecisionControlModel::gingerJointSpecs())
{
    auto *outer = new QVBoxLayout(this);
    outer->setContentsMargins(0, 0, 0, 0);
    outer->setSpacing(0);
    auto *pageScroll = new QScrollArea(this);
    pageScroll->setWidgetResizable(true);
    pageScroll->setFrameShape(QFrame::NoFrame);
    auto *content = new QWidget(pageScroll);
    content->setObjectName(QStringLiteral("deviceControlContent"));
    auto *root = new QVBoxLayout(content);
    root->setContentsMargins(22, 18, 22, 18);
    root->setSpacing(14);
    root->addWidget(UiFactory::pageTitle(QStringLiteral("设备控制"), QStringLiteral("商业机器人工作站：联锁、底盘、已验证关节精细运动和审计反馈"), content));

    auto *deviceRow = new QHBoxLayout();
    deviceRow->addWidget(UiFactory::mutedLabel(QStringLiteral("当前设备"), content));
    m_deviceSelector = new QComboBox(content);
    m_deviceSelector->setMinimumWidth(260);
    deviceRow->addWidget(m_deviceSelector);
    deviceRow->addWidget(UiFactory::statusPill(QStringLiteral("切换设备后状态/雷达/关节同步切换；动作仍由 DGX 安全门仲裁"), Severity::Info, content), 1);
    root->addLayout(deviceRow);
    connect(m_deviceSelector, qOverload<int>(&QComboBox::currentIndexChanged), this, [this](int index) {
        if (index >= 0) ctx().gateway->setActiveDeviceId(m_deviceSelector->itemData(index).toString());
    });

    auto *metricRow = new QHBoxLayout();
    metricRow->setSpacing(10);
    m_controlLatencyMetric = smallTelemetry(QStringLiteral("控制链路"), QStringLiteral("--"), Severity::Info, this);
    m_bridgeFrequencyMetric = smallTelemetry(QStringLiteral("状态桥"), QStringLiteral("--"), Severity::Info, this);
    m_obstacleMetric = smallTelemetry(QStringLiteral("最近障碍"), QStringLiteral("--"), Severity::Info, this);
    m_jointMetric = smallTelemetry(QStringLiteral("关节回读"), QStringLiteral("--"), Severity::Info, this);
    m_controlModeMetric = smallTelemetry(QStringLiteral("控制模式"), QStringLiteral("精调"), Severity::Info, this);
    metricRow->addWidget(m_controlLatencyMetric);
    metricRow->addWidget(m_bridgeFrequencyMetric);
    metricRow->addWidget(m_obstacleMetric);
    metricRow->addWidget(m_jointMetric);
    metricRow->addWidget(m_controlModeMetric);
    root->addLayout(metricRow);

    auto *safetyPanel = UiFactory::panel(QStringLiteral("SAFETY INTERLOCK"), this);
    auto *safetyLayout = new QHBoxLayout(safetyPanel);
    safetyLayout->setContentsMargins(14, 22, 14, 14);
    safetyLayout->setSpacing(10);
    m_estopLabel = UiFactory::statusPill(QStringLiteral("急停: 正在读取"), Severity::Info, safetyPanel);
    safetyLayout->addWidget(m_estopLabel);
    m_motionGateLabel = UiFactory::statusPill(QStringLiteral("动作门槛: 正在检查"), Severity::Info, safetyPanel);
    safetyLayout->addWidget(m_motionGateLabel);
    m_safetyGateStatusLabel = UiFactory::statusPill(QStringLiteral("Safety Gate: 正在读取"), Severity::Info, safetyPanel);
    safetyLayout->addWidget(m_safetyGateStatusLabel);
    m_bridgeStatusLabel = UiFactory::statusPill(QStringLiteral("状态桥: 正在读取"), Severity::Info, safetyPanel);
    safetyLayout->addWidget(m_bridgeStatusLabel);
    safetyLayout->addStretch();
    auto *stopButton = UiFactory::button(QStringLiteral("停止 STOP"), QStringLiteral("warning"), safetyPanel);
    safetyLayout->addWidget(stopButton);
    root->addWidget(safetyPanel);

    connect(stopButton, &QPushButton::clicked, this, [this]() {
        submitAction(QStringLiteral("停止"), QStringLiteral("stop"), ActionPriority::P0);
    });

    auto *body = new QHBoxLayout();
    body->setSpacing(16);

    auto *tabs = new QTabWidget(this);

    auto *chassisPage = new QWidget(tabs);
    auto *chassisRoot = new QVBoxLayout(chassisPage);
    chassisRoot->setContentsMargins(14, 14, 14, 14);
    chassisRoot->setSpacing(14);

    auto *modePanel = UiFactory::panel(QStringLiteral("模式与运动预算"), chassisPage);
    auto *modeLayout = new QGridLayout(modePanel);
    modeLayout->setContentsMargins(16, 24, 16, 14);
    modeLayout->setHorizontalSpacing(14);
    modeLayout->setVerticalSpacing(10);
    m_controlModeBox = new QComboBox(modePanel);
    m_controlModeBox->addItems({QStringLiteral("精调"), QStringLiteral("标准")});
    m_linearSpeed = new QDoubleSpinBox(modePanel);
    m_linearSpeed->setRange(0.01, 0.20);
    m_linearSpeed->setSingleStep(0.01);
    m_linearSpeed->setValue(0.05);
    m_linearSpeed->setSuffix(QStringLiteral(" m/s"));
    m_angularSpeed = new QDoubleSpinBox(modePanel);
    m_angularSpeed->setRange(0.05, 0.50);
    m_angularSpeed->setSingleStep(0.05);
    m_angularSpeed->setValue(0.15);
    m_angularSpeed->setSuffix(QStringLiteral(" rad/s"));
    m_pulseDuration = new QDoubleSpinBox(modePanel);
    m_pulseDuration->setRange(0.05, 1.0);
    m_pulseDuration->setSingleStep(0.05);
    m_pulseDuration->setValue(0.20);
    m_pulseDuration->setSuffix(QStringLiteral(" s"));
    modeLayout->addWidget(UiFactory::mutedLabel(QStringLiteral("控制模式"), modePanel), 0, 0);
    modeLayout->addWidget(m_controlModeBox, 0, 1);
    modeLayout->addWidget(UiFactory::mutedLabel(QStringLiteral("线速度上限"), modePanel), 0, 2);
    modeLayout->addWidget(m_linearSpeed, 0, 3);
    modeLayout->addWidget(UiFactory::mutedLabel(QStringLiteral("角速度上限"), modePanel), 1, 0);
    modeLayout->addWidget(m_angularSpeed, 1, 1);
    modeLayout->addWidget(UiFactory::mutedLabel(QStringLiteral("脉冲时长"), modePanel), 1, 2);
    modeLayout->addWidget(m_pulseDuration, 1, 3);
    connect(m_controlModeBox, qOverload<int>(&QComboBox::currentIndexChanged), this, [this](int index) {
        const bool precision = index == 0;
        m_linearSpeed->setValue(precision ? 0.05 : 0.10);
        m_angularSpeed->setValue(precision ? 0.15 : 0.25);
        m_pulseDuration->setValue(precision ? 0.20 : 0.35);
        setTelemetry(m_controlModeMetric, QStringLiteral("控制模式"), precision ? QStringLiteral("精调") : QStringLiteral("标准"), Severity::Info);
    });
    chassisRoot->addWidget(modePanel);

    auto *drivePanel = UiFactory::panel(QStringLiteral("全向底盘高精度 Jog"), chassisPage);
    auto *driveLayout = new QGridLayout(drivePanel);
    driveLayout->setContentsMargins(14, 22, 14, 12);
    driveLayout->setHorizontalSpacing(8);
    driveLayout->setVerticalSpacing(6);
    struct DriveAction {
        QString objectName;
        QString glyph;
        QString label;
        QString functionName;
        ActionPriority priority = ActionPriority::P1;
    };
    const QVector<DriveAction> driveActions = {
        {QStringLiteral("chassisRotateLeftButton"), QStringLiteral("↶"), QStringLiteral("左旋"), QStringLiteral("manual_rotate_left"), ActionPriority::P1},
        {QStringLiteral("chassisForwardButton"), QStringLiteral("↑"), QStringLiteral("前进"), QStringLiteral("manual_pulse_forward"), ActionPriority::P1},
        {QStringLiteral("chassisRotateRightButton"), QStringLiteral("↷"), QStringLiteral("右旋"), QStringLiteral("manual_rotate_right"), ActionPriority::P1},
        {QStringLiteral("chassisLeftButton"), QStringLiteral("←"), QStringLiteral("左移"), QStringLiteral("manual_pulse_left"), ActionPriority::P1},
        {QStringLiteral("chassisStopButton"), QStringLiteral("■"), QStringLiteral("停止"), QStringLiteral("stop"), ActionPriority::P0},
        {QStringLiteral("chassisRightButton"), QStringLiteral("→"), QStringLiteral("右移"), QStringLiteral("manual_pulse_right"), ActionPriority::P1},
        {},
        {QStringLiteral("chassisBackwardButton"), QStringLiteral("↓"), QStringLiteral("后退"), QStringLiteral("manual_pulse_backward"), ActionPriority::P1},
        {}
    };
    driveLayout->setColumnStretch(0, 1);
    driveLayout->setColumnStretch(1, 1);
    driveLayout->setColumnStretch(2, 1);
    for (int i = 0; i < driveActions.size(); ++i) {
        if (driveActions[i].glyph.isEmpty()) {
            auto *spacer = new QLabel(QString(), drivePanel);
            spacer->setFixedSize(54, 42);
            driveLayout->addWidget(spacer, i / 3, i % 3);
            continue;
        }
        const auto action = driveActions[i];
        const bool stop = action.functionName == QStringLiteral("stop");
        auto *btn = UiFactory::button(action.glyph, stop ? QStringLiteral("warning") : QStringLiteral("ghost"), drivePanel);
        btn->setObjectName(action.objectName);
        btn->setFixedSize(58, 42);
        btn->setSizePolicy(QSizePolicy::Fixed, QSizePolicy::Fixed);
        btn->setToolTip(QStringLiteral("%1：按当前速度预算发送一次底盘脉冲").arg(action.label));
        btn->setStyleSheet(btn->styleSheet() + QStringLiteral("QPushButton { font-size: 20px; padding: 2px; }"));
        if (!stop) {
            m_motionButtons.push_back(btn);
        }
        driveLayout->addWidget(btn, i / 3, i % 3);
        connect(btn, &QPushButton::clicked, this, [this, action]() {
            QVariantMap params;
            params.insert(QStringLiteral("speed"), m_linearSpeed->value());
            params.insert(QStringLiteral("angular_speed"), m_angularSpeed->value());
            params.insert(QStringLiteral("duration_sec"), m_pulseDuration->value());
            submitAction(action.label, action.functionName, action.priority, params);
        });
    }
    m_chassisActionStatus = UiFactory::statusPill(QStringLiteral("底盘动作: 待操作"), Severity::Info, drivePanel);
    m_chassisActionStatus->setObjectName(QStringLiteral("chassisActionStatusLabel"));
    m_chassisActionStatus->setMinimumHeight(32);
    driveLayout->addWidget(m_chassisActionStatus, 3, 0, 1, 3);
    chassisRoot->addWidget(drivePanel);

    tabs->addTab(chassisPage, QStringLiteral("底盘"));

    auto *jointPage = new QWidget(tabs);
    auto *jointRoot = new QVBoxLayout(jointPage);
    jointRoot->setContentsMargins(14, 14, 14, 14);
    jointRoot->setSpacing(12);
    auto *jointHint = UiFactory::statusPill(QStringLiteral("所有关节动作必须先预览，再点击右侧“确认运动”提交；目标值被限制在每个关节范围内"), Severity::Warning, jointPage);
    jointRoot->addWidget(jointHint);

    m_precisionTable = new QTableWidget(jointPage);
    m_precisionTable->setColumnCount(9);
    m_precisionTable->setHorizontalHeaderLabels({QStringLiteral("组"), QStringLiteral("关节"), QStringLiteral("当前"), QStringLiteral("范围"), QStringLiteral("目标"), QStringLiteral("步进"), QStringLiteral("负向"), QStringLiteral("正向"), QStringLiteral("预览")});
    m_precisionTable->verticalHeader()->setVisible(false);
    m_precisionTable->setAlternatingRowColors(true);
    m_precisionTable->setSelectionMode(QAbstractItemView::NoSelection);
    m_precisionTable->horizontalHeader()->setSectionResizeMode(QHeaderView::Stretch);
    m_precisionTable->setRowCount(m_jointSpecs.size());
    for (int row = 0; row < m_jointSpecs.size(); ++row) {
        const auto spec = m_jointSpecs[row];
        const double current = currentRadForSpec(spec, row);
        const bool supported = isVerifiedPrecisionJoint(spec.name);
        const bool available = std::isfinite(current);
        m_precisionTable->setItem(row, 0, new QTableWidgetItem(spec.group));
        m_precisionTable->setItem(row, 1, new QTableWidgetItem(QStringLiteral("%1\n%2").arg(spec.label, spec.name)));
        m_precisionTable->setItem(row, 2, new QTableWidgetItem(available ? QStringLiteral("%1\n%2").arg(radText(current), degText(current))
                                                                       : QStringLiteral("--\n等待实时回读")));
        m_precisionTable->setItem(row, 3, new QTableWidgetItem(QStringLiteral("%1 .. %2").arg(radText(spec.minRad), radText(spec.maxRad))));

        auto *target = new QDoubleSpinBox(m_precisionTable);
        target->setRange(spec.minRad, spec.maxRad);
        target->setDecimals(3);
        target->setSingleStep(spec.defaultStepRad);
        target->setValue(available ? current : qBound(spec.minRad, 0.0, spec.maxRad));
        target->setSuffix(QStringLiteral(" rad"));
        target->setEnabled(supported && available);
        m_precisionTable->setCellWidget(row, 4, target);

        auto *step = new QDoubleSpinBox(m_precisionTable);
        step->setRange(0.001, 0.300);
        step->setDecimals(3);
        step->setSingleStep(0.005);
        step->setValue(spec.defaultStepRad);
        step->setSuffix(QStringLiteral(" rad"));
        step->setEnabled(supported && available);
        m_precisionTable->setCellWidget(row, 5, step);

        auto *negative = UiFactory::button(spec.negativeDirection, QStringLiteral("ghost"), m_precisionTable);
        auto *positive = UiFactory::button(spec.positiveDirection, QStringLiteral("ghost"), m_precisionTable);
        auto *preview = UiFactory::button(QStringLiteral("目标"), QStringLiteral("primary"), m_precisionTable);
        const QString unavailableReason = unavailablePrecisionJointReason(spec.name);
        negative->setToolTip(supported ? QStringLiteral("%1 负向 jog，先生成待确认动作").arg(spec.label) : unavailableReason);
        positive->setToolTip(supported ? QStringLiteral("%1 正向 jog，先生成待确认动作").arg(spec.label) : unavailableReason);
        preview->setToolTip(supported ? QStringLiteral("按当前目标值生成待确认动作") : unavailableReason);
        negative->setEnabled(supported && available);
        positive->setEnabled(supported && available);
        preview->setEnabled(supported && available);
        if (supported) {
            negative->setProperty("precisionJoint", spec.name);
            positive->setProperty("precisionJoint", spec.name);
            preview->setProperty("precisionJoint", spec.name);
            m_motionButtons.push_back(negative);
            m_motionButtons.push_back(positive);
            m_motionButtons.push_back(preview);
        }
        m_precisionTable->setCellWidget(row, 6, negative);
        m_precisionTable->setCellWidget(row, 7, positive);
        m_precisionTable->setCellWidget(row, 8, preview);

        connect(negative, &QPushButton::clicked, this, [this, spec, row, step, target]() {
            const double current = currentRadForSpec(spec, row);
            if (!std::isfinite(current)) return;
            const auto draft = PrecisionControlModel::makeJointJogDraft(spec, current, step->value(), -1);
            target->setValue(draft.targetRad);
            stageDraft(draft);
        });
        connect(positive, &QPushButton::clicked, this, [this, spec, row, step, target]() {
            const double current = currentRadForSpec(spec, row);
            if (!std::isfinite(current)) return;
            const auto draft = PrecisionControlModel::makeJointJogDraft(spec, current, step->value(), +1);
            target->setValue(draft.targetRad);
            stageDraft(draft);
        });
        connect(preview, &QPushButton::clicked, this, [this, spec, row, target]() {
            const double current = currentRadForSpec(spec, row);
            if (!std::isfinite(current)) return;
            double requestedTarget = target->value();
            if (spec.name.contains(QStringLiteral("elbow_")) || spec.name.contains(QStringLiteral("wrist_"))) {
                const double maxDelta = spec.name.contains(QStringLiteral("wrist_")) ? 0.20 : 0.35;
                requestedTarget = current + qBound(-maxDelta, requestedTarget - current, maxDelta);
                target->setValue(requestedTarget);
            }
            PrecisionMotionDraft draft;
            draft.functionName = QStringLiteral("precision_joint_target");
            draft.jointName = spec.name;
            draft.label = spec.label;
            draft.currentRad = current;
            draft.targetRad = requestedTarget;
            draft.stepRad = std::abs(requestedTarget - current);
            draft.direction = requestedTarget >= current ? spec.positiveDirection : spec.negativeDirection;
            draft.requiresConfirmation = true;
            draft.preview = QStringLiteral("%1 %2: 当前 %3 -> 目标 %4，确认后运动")
                                .arg(spec.label, draft.direction, radText(current), radText(draft.targetRad));
            stageDraft(draft);
        });
    }
    m_precisionTable->resizeRowsToContents();
    jointRoot->addWidget(m_precisionTable, 1);
    tabs->addTab(jointPage, QStringLiteral("全关节精调"));

    auto *handPage = new QWidget(tabs);
    auto *handRoot = new QVBoxLayout(handPage);
    handRoot->setContentsMargins(14, 14, 14, 14);
    handRoot->setSpacing(14);
    auto *handPanel = UiFactory::panel(QStringLiteral("夹爪 / 五指联动"), handPage);
    auto *handLayout = new QGridLayout(handPanel);
    handLayout->setContentsMargins(16, 24, 16, 14);
    const QVector<QString> hands = {QStringLiteral("左手"), QStringLiteral("右手")};
    for (int row = 0; row < hands.size(); ++row) {
        auto *open = UiFactory::button(QStringLiteral("%1 全开").arg(hands[row]), QStringLiteral("ghost"), handPanel);
        auto *close = UiFactory::button(QStringLiteral("%1 闭合").arg(hands[row]), QStringLiteral("primary"), handPanel);
        m_motionButtons.push_back(open);
        m_motionButtons.push_back(close);
        handLayout->addWidget(UiFactory::mutedLabel(hands[row], handPanel), row, 0);
        handLayout->addWidget(open, row, 1);
        handLayout->addWidget(close, row, 2);
        connect(open, &QPushButton::clicked, this, [this, hand = hands[row]]() {
            stageDraft({QStringLiteral("precision_hand_open"),
                        QStringLiteral("hand_group:%1").arg(hand),
                        QStringLiteral("%1 全开").arg(hand),
                        QStringLiteral("全开"),
                        QStringLiteral("手部联动预览：%1 五指全开").arg(hand),
                        0.0, 0.0, 0.0, true});
        });
        connect(close, &QPushButton::clicked, this, [this, hand = hands[row]]() {
            stageDraft({QStringLiteral("precision_hand_close"),
                        QStringLiteral("hand_group:%1").arg(hand),
                        QStringLiteral("%1 闭合").arg(hand),
                        QStringLiteral("闭合"),
                        QStringLiteral("手部联动预览：%1 五指闭合").arg(hand),
                        0.0, 0.0, 0.0, true});
        });
    }
    handRoot->addWidget(handPanel);
    handRoot->addWidget(UiFactory::statusPill(QStringLiteral("五指联动使用全开/闭合；单指控制位于“全关节精调”并需要逐次确认"), Severity::Info, handPage));
    handRoot->addStretch();
    tabs->addTab(handPage, QStringLiteral("手部联动"));

    body->addWidget(tabs, 7);

    auto *rightColumn = new QVBoxLayout();
    rightColumn->setSpacing(14);

    auto *previewPanel = UiFactory::panel(QStringLiteral("待确认动作"), this);
    auto *previewLayout = new QVBoxLayout(previewPanel);
    previewLayout->setContentsMargins(14, 22, 14, 14);
    m_precisionPreview = new QLabel(QStringLiteral("尚未选择精细动作。请在左侧设置目标或点击正/负方向生成预览。"), previewPanel);
    m_precisionPreview->setWordWrap(true);
    m_precisionPreview->setMinimumHeight(92);
    m_precisionPreview->setStyleSheet(QStringLiteral("background:#F7F9F8;border:1px solid #D8DFDC;border-radius:5px;padding:12px;color:#17201D;font-weight:700;"));
    auto *confirmRow = new QHBoxLayout();
    m_confirmMotionButton = UiFactory::button(QStringLiteral("确认运动"), QStringLiteral("danger"), previewPanel);
    auto *clearButton = UiFactory::button(QStringLiteral("清除预览"), QStringLiteral("ghost"), previewPanel);
    m_confirmMotionButton->setEnabled(false);
    confirmRow->addWidget(m_confirmMotionButton);
    confirmRow->addWidget(clearButton);
    previewLayout->addWidget(m_precisionPreview);
    previewLayout->addLayout(confirmRow);
    rightColumn->addWidget(previewPanel);
    connect(m_confirmMotionButton, &QPushButton::clicked, this, &DeviceControlPage::confirmPendingDraft);
    connect(clearButton, &QPushButton::clicked, this, &DeviceControlPage::clearPendingDraft);

    auto *safetyState = UiFactory::panel(QStringLiteral("方向安全门"), this);
    auto *safetyStateLayout = new QVBoxLayout(safetyState);
    safetyStateLayout->setContentsMargins(14, 22, 14, 14);
    m_safetyTable = UiFactory::table({QStringLiteral("方向"), QStringLiteral("最近距离"), QStringLiteral("门状态")}, safetyState);
    safetyStateLayout->addWidget(m_safetyTable);
    rightColumn->addWidget(safetyState, 1);

    auto *lidarPanel = UiFactory::panel(QStringLiteral("激光雷达 / 安全区"), this);
    auto *lidarLayout = new QVBoxLayout(lidarPanel);
    lidarLayout->setContentsMargins(14, 22, 14, 14);
    lidarLayout->setSpacing(10);
    m_lidarMap = new LidarSafetyMap(lidarPanel);
    lidarLayout->addWidget(m_lidarMap, 1);
    auto *lidarStatus = new QHBoxLayout();
    lidarStatus->setSpacing(8);
    m_lidarSourceLabel = UiFactory::statusPill(QStringLiteral("等待雷达诊断"), Severity::Info, lidarPanel);
    lidarStatus->addWidget(m_lidarSourceLabel);
    lidarStatus->addWidget(UiFactory::statusPill(QStringLiteral("0.60 m 安全阈值"), Severity::Warning, lidarPanel));
    lidarStatus->addStretch();
    lidarLayout->addLayout(lidarStatus);
    m_lidarDetailLabel = UiFactory::mutedLabel(QStringLiteral("等待 /api/lidar/diagnostics"), lidarPanel);
    m_lidarDetailLabel->setTextInteractionFlags(Qt::TextSelectableByMouse);
    lidarLayout->addWidget(m_lidarDetailLabel);
    rightColumn->addWidget(lidarPanel, 2);

    auto *jointPanel = UiFactory::panel(QStringLiteral("实时关节回读"), this);
    auto *jointLayout = new QVBoxLayout(jointPanel);
    jointLayout->setContentsMargins(14, 22, 14, 14);
    m_jointTable = UiFactory::table({QStringLiteral("关节"), QStringLiteral("当前"), QStringLiteral("角度"), QStringLiteral("速度"), QStringLiteral("力矩")}, jointPanel);
    jointLayout->addWidget(m_jointTable);
    rightColumn->addWidget(jointPanel, 2);

    auto *feedbackPanel = UiFactory::panel(QStringLiteral("工业动作日志"), this);
    auto *feedbackLayout = new QVBoxLayout(feedbackPanel);
    feedbackLayout->setContentsMargins(14, 22, 14, 14);
    m_feedbackLog = new QTextEdit(feedbackPanel);
    m_feedbackLog->setReadOnly(true);
    m_feedbackLog->setStyleSheet(QStringLiteral("background:#1C2723;color:#D8E5E0;border:none;border-radius:4px;font-family:Consolas,monospace;font-size:12px;padding:10px;"));
    feedbackLayout->addWidget(m_feedbackLog);
    rightColumn->addWidget(feedbackPanel, 2);

    body->addLayout(rightColumn, 4);
    root->addLayout(body, 1);
    pageScroll->setWidget(content);
    outer->addWidget(pageScroll);

    connect(context.actionClient, &ActionClient::feedbackAdded, this, &DeviceControlPage::appendFeedback);
    connect(context.stateMachine, &AppStateMachine::stateChanged, this, [this]() {
        refreshState();
    });
    connect(context.gateway, &PlatformGateway::devicesUpdated, this, [this](const QVector<DeviceInfo> &devices) {
        const QString selected = ctx().gateway->activeDeviceId();
        m_deviceSelector->blockSignals(true);
        m_deviceSelector->clear();
        for (const auto &device : devices) m_deviceSelector->addItem(QStringLiteral("%1 · %2").arg(device.id, device.name), device.id);
        const int selectedIndex = m_deviceSelector->findData(selected);
        if (selectedIndex >= 0) m_deviceSelector->setCurrentIndex(selectedIndex);
        m_deviceSelector->blockSignals(false);
        if (isMounted()) {
            refreshTables();
            refreshState();
        }
    });
}

void DeviceControlPage::mount()
{
    BasePage::mount();
    refreshTables();
    refreshState();
}

void DeviceControlPage::unmount()
{
    BasePage::unmount();
}

void DeviceControlPage::submitAction(const QString &label,
                                     const QString &functionName,
                                     ActionPriority priority,
                                     const QVariantMap &params)
{
    QString motionRejection;
    if (functionName != QStringLiteral("stop") && !motionAllowed(&motionRejection)) {
        if (m_chassisActionStatus) {
            m_chassisActionStatus->setText(QStringLiteral("动作未发送：%1").arg(motionRejection));
        }
        return;
    }
    if (m_chassisActionStatus && (functionName.contains(QStringLiteral("manual_")) || functionName == QStringLiteral("stop"))) {
        m_chassisActionStatus->setText(QStringLiteral("底盘动作: %1 / 发送中 / %2").arg(label, actionPriorityText(priority)));
        m_chassisActionStatus->setStyleSheet(QStringLiteral("QLabel { color:#B87503; background:#FFF3D8; border:1px solid #B87503; border-radius:4px; padding:4px 8px; font-weight:600; }"));
    }
    ctx().actionClient->submitPlatformAction(label, functionName, params, priority, ctx().gateway->activeDeviceId());
}

void DeviceControlPage::appendFeedback(const ActionFeedback &feedback)
{
    if (!isMounted()) {
        return;
    }

    const QString line = QStringLiteral("[%1] [%2] %3 / %4 - %5 %6")
                             .arg(feedback.timestamp.time().toString(QStringLiteral("HH:mm:ss")),
                                  actionPriorityText(feedback.priority),
                                  actionStatusText(feedback.status),
                                  feedback.label,
                                  feedback.message,
                                  feedback.rejectReason.isEmpty() ? QString() : QStringLiteral("(%1)").arg(feedback.rejectReason));
    m_feedbackLog->append(line);
    if (m_chassisActionStatus && (feedback.functionName.contains(QStringLiteral("manual_")) || feedback.functionName == QStringLiteral("stop"))) {
        Severity severity = Severity::Info;
        if (feedback.status == ActionStatus::Completed) {
            severity = Severity::Success;
        } else if (feedback.status == ActionStatus::Rejected || feedback.status == ActionStatus::Timeout) {
            severity = Severity::Warning;
        }
        m_chassisActionStatus->setText(QStringLiteral("底盘动作: %1 / %2 / %3 ms")
                                           .arg(feedback.label, actionStatusText(feedback.status), QString::number(feedback.elapsedMs)));
        const QString color = severity == Severity::Success ? QStringLiteral("#188F5B") :
                              severity == Severity::Warning ? QStringLiteral("#B87503") : QStringLiteral("#5B667A");
        const QString background = severity == Severity::Success ? QStringLiteral("#E8F6EF") :
                                   severity == Severity::Warning ? QStringLiteral("#FFF3D8") : QStringLiteral("#EEF2F7");
        m_chassisActionStatus->setStyleSheet(QStringLiteral("QLabel { color:%1; background:%2; border:1px solid %1; border-radius:4px; padding:4px 8px; font-weight:600; }")
                                                 .arg(color, background));
    }
}

void DeviceControlPage::stageDraft(const PrecisionMotionDraft &draft)
{
    m_pendingDraft = draft;
    m_hasPendingDraft = true;
    m_precisionPreview->setText(QStringLiteral("%1\n函数: %2\n关节: %3\n目标: %4 (%5)\nSafety Gate 将在后端再次校验。")
                                    .arg(draft.preview,
                                         draft.functionName,
                                         draft.jointName,
                                         radText(draft.targetRad),
                                         degText(draft.targetRad)));
    refreshState();
}

void DeviceControlPage::confirmPendingDraft()
{
    if (!m_hasPendingDraft) {
        return;
    }
    QString reason;
    if (!motionAllowed(&reason)) {
        m_precisionPreview->setText(QStringLiteral("动作未发送：%1").arg(reason));
        refreshState();
        return;
    }

    const QString actionLabel = m_pendingDraft.jointName.startsWith(QStringLiteral("hand_group:"))
                                    ? m_pendingDraft.label
                                    : QStringLiteral("%1 %2 -> %3").arg(m_pendingDraft.label, m_pendingDraft.direction, radText(m_pendingDraft.targetRad));
    QString functionName = m_pendingDraft.functionName;
    QVariantMap params;
    if (m_pendingDraft.jointName == QStringLiteral("neck_yaw")) {
        functionName = QStringLiteral("move_head_yaw");
        params.insert(QStringLiteral("target_rad"), qBound(-0.785, m_pendingDraft.targetRad, 0.785));
    } else if (m_pendingDraft.jointName == QStringLiteral("neck_pitch")
               || m_pendingDraft.jointName == QStringLiteral("neck_roll")) {
        functionName = QStringLiteral("move_head_joint");
        params.insert(QStringLiteral("joint_key"), m_pendingDraft.jointName);
        const double limit = m_pendingDraft.jointName == QStringLiteral("neck_pitch") ? 0.35 : 0.25;
        params.insert(QStringLiteral("target_rad"), qBound(-limit, m_pendingDraft.targetRad, limit));
    } else if (m_pendingDraft.jointName == QStringLiteral("left_elbow_pitch")
               || m_pendingDraft.jointName == QStringLiteral("right_elbow_pitch")
               || m_pendingDraft.jointName == QStringLiteral("left_elbow_yaw")
               || m_pendingDraft.jointName == QStringLiteral("right_elbow_yaw")
               || m_pendingDraft.jointName.contains(QStringLiteral("wrist_"))) {
        functionName = QStringLiteral("move_arm_joint");
        params.insert(QStringLiteral("side"), m_pendingDraft.jointName.startsWith(QStringLiteral("left_")) ? QStringLiteral("left") : QStringLiteral("right"));
        params.insert(QStringLiteral("joint_key"), m_pendingDraft.jointName.mid(m_pendingDraft.jointName.indexOf(QLatin1Char('_')) + 1));
        const double maxDelta = m_pendingDraft.jointName.contains(QStringLiteral("wrist_")) ? 0.20 : 0.35;
        params.insert(QStringLiteral("delta_rad"), qBound(-maxDelta, m_pendingDraft.targetRad - m_pendingDraft.currentRad, maxDelta));
    } else if (m_pendingDraft.jointName.startsWith(QStringLiteral("left_"))
               || m_pendingDraft.jointName.startsWith(QStringLiteral("right_"))) {
        functionName = QStringLiteral("move_hand_finger");
        const bool left = m_pendingDraft.jointName.startsWith(QStringLiteral("left_"));
        params.insert(QStringLiteral("side"), left ? QStringLiteral("left") : QStringLiteral("right"));
        params.insert(QStringLiteral("finger"), m_pendingDraft.jointName.mid(m_pendingDraft.jointName.indexOf(QLatin1Char('_')) + 1));
        params.insert(QStringLiteral("target_value"), qBound(0.0, m_pendingDraft.targetRad, 0.85));
        params.insert(QStringLiteral("pose"), m_pendingDraft.targetRad <= 0.01 ? QStringLiteral("restore") : QStringLiteral("bend"));
    } else if (!m_pendingDraft.jointName.startsWith(QStringLiteral("hand_group:"))) {
        clearPendingDraft();
        m_precisionPreview->setText(QStringLiteral("动作未发送：该关节没有通过真机验证的控制映射。"));
        return;
    }
    submitAction(actionLabel, functionName, ActionPriority::P1, params);
    clearPendingDraft();
}

void DeviceControlPage::clearPendingDraft()
{
    m_hasPendingDraft = false;
    m_precisionPreview->setText(QStringLiteral("尚未选择精细动作。请在左侧设置目标或点击正/负方向生成预览。"));
    m_confirmMotionButton->setEnabled(false);
}

void DeviceControlPage::refreshState()
{
    const bool emergency = ctx().stateMachine->state() == AppRunState::EmergencyStopped;
    QString reason;
    const bool allowed = !emergency && motionAllowed(&reason);
    for (auto *button : m_motionButtons) {
        bool hasFeedback = true;
        const QString jointName = button->property("precisionJoint").toString();
        if (!jointName.isEmpty()) {
            const auto specIt = std::find_if(m_jointSpecs.cbegin(), m_jointSpecs.cend(), [&jointName](const PrecisionJointSpec &spec) {
                return spec.name == jointName;
            });
            hasFeedback = specIt != m_jointSpecs.cend() && std::isfinite(currentRadForSpec(*specIt, 0));
        }
        button->setEnabled(allowed && hasFeedback);
    }
    m_confirmMotionButton->setEnabled(allowed && m_hasPendingDraft);
    if (m_motionGateLabel) {
        updateStatusPill(m_motionGateLabel,
                         allowed ? QStringLiteral("动作门槛: 已满足")
                                 : emergency ? QStringLiteral("动作门槛: 急停状态")
                                             : QStringLiteral("动作门槛: %1").arg(reason),
                         allowed ? Severity::Success : Severity::Warning);
    }
    if (m_chassisActionStatus && !allowed) {
        m_chassisActionStatus->setText(emergency ? QStringLiteral("动作锁定：急停状态") : QStringLiteral("动作锁定：%1").arg(reason));
    }
}

void DeviceControlPage::refreshTables()
{
    const auto devices = ctx().gateway->devices();
    const QString activeId = ctx().gateway->activeDeviceId();
    const auto activeDevice = std::find_if(devices.cbegin(), devices.cend(), [&activeId](const DeviceInfo &device) {
        return device.id == activeId;
    });
    const double nearest = activeDevice == devices.cend() ? -1.0 : activeDevice->nearestObstacleMeters;
    const QString distance = nearest >= 0.0 ? QStringLiteral("%1 m").arg(nearest, 0, 'f', 3) : QStringLiteral("--");
    const bool safe = nearest >= 0.6;
    if (activeDevice != devices.cend()) {
        setTelemetry(m_controlLatencyMetric, QStringLiteral("控制链路"), activeDevice->latency.isEmpty() ? QStringLiteral("--") : activeDevice->latency,
                     activeDevice->online ? Severity::Success : Severity::Danger);
        setTelemetry(m_bridgeFrequencyMetric, QStringLiteral("状态桥"), activeDevice->bridgeFrequencyHz > 0.0
                         ? QStringLiteral("%1 Hz").arg(activeDevice->bridgeFrequencyHz, 0, 'f', 1) : QStringLiteral("--"),
                     ctx().gateway->bridgeOnline() ? Severity::Success : Severity::Danger);
        setTelemetry(m_obstacleMetric, QStringLiteral("最近障碍"), distance,
                     nearest < 0.0 ? Severity::Info : safe ? Severity::Success : Severity::Danger);
        const QString jointValue = activeDevice->jointAgeMs >= 0.0
                                       ? QStringLiteral("%1 轴 / %2 ms").arg(activeDevice->jointCount).arg(activeDevice->jointAgeMs, 0, 'f', 0)
                                       : QStringLiteral("%1 轴").arg(activeDevice->jointCount);
        setTelemetry(m_jointMetric, QStringLiteral("关节回读"), jointValue,
                     activeDevice->jointCount > 0 && activeDevice->jointAgeMs >= 0.0 && activeDevice->jointAgeMs <= 800.0
                         ? Severity::Success : Severity::Danger);
        updateStatusPill(m_estopLabel, activeDevice->softEstop ? QStringLiteral("急停: 已触发") : QStringLiteral("急停: 未触发"),
                         activeDevice->softEstop ? Severity::Danger : Severity::Success);
        updateStatusPill(m_bridgeStatusLabel,
                         activeDevice->jointAgeMs >= 0.0 ? QStringLiteral("状态桥: 关节 %1 ms").arg(activeDevice->jointAgeMs, 0, 'f', 0)
                                                         : QStringLiteral("状态桥: 无关节时间戳"),
                         ctx().gateway->bridgeOnline() ? Severity::Success : Severity::Danger);
        const bool safetyBlocked = activeDevice->hardStop || activeDevice->obstacleStop;
        updateStatusPill(m_safetyGateStatusLabel, safetyBlocked ? QStringLiteral("Safety Gate: 阻断") : QStringLiteral("Safety Gate: 在线"),
                         safetyBlocked ? Severity::Danger : Severity::Success);
    } else {
        setTelemetry(m_controlLatencyMetric, QStringLiteral("控制链路"), QStringLiteral("--"), Severity::Danger);
        setTelemetry(m_bridgeFrequencyMetric, QStringLiteral("状态桥"), QStringLiteral("--"), Severity::Danger);
        setTelemetry(m_obstacleMetric, QStringLiteral("最近障碍"), QStringLiteral("--"), Severity::Info);
        setTelemetry(m_jointMetric, QStringLiteral("关节回读"), QStringLiteral("--"), Severity::Danger);
        updateStatusPill(m_estopLabel, QStringLiteral("急停: 状态未知"), Severity::Danger);
        updateStatusPill(m_bridgeStatusLabel, QStringLiteral("状态桥: 离线"), Severity::Danger);
        updateStatusPill(m_safetyGateStatusLabel, QStringLiteral("Safety Gate: 不可用"), Severity::Danger);
    }
    UiFactory::setRows(m_safetyTable, {
        {QStringLiteral("全局最近障碍"), distance, safe ? QStringLiteral("安全门评估") : QStringLiteral("近障阻断")},
        {QStringLiteral("各方向动作"), QStringLiteral("DGX 扇区数据"), QStringLiteral("后端逐方向仲裁")}
    });
    QVariantList scanPoints;
    for (const auto &point : ctx().gateway->scanPoints()) scanPoints.push_back(point);
    if (m_lidarMap) {
        m_lidarMap->setProperty("scanPoints", scanPoints);
        const QString sourceKind = ctx().gateway->lidarSourceKind();
        const QString reason = ctx().gateway->lidarStatusReason();
        m_lidarMap->setProperty("lidarMessage", QStringLiteral("%1\n%2").arg(sourceKind, reason));
        m_lidarMap->update();
    }
    const QString sourceKind = ctx().gateway->lidarSourceKind();
    const bool verified = sourceKind == QStringLiteral("hardware_verified");
    const bool candidate = sourceKind == QStringLiteral("hardware_candidate");
    const Severity lidarSeverity = verified ? Severity::Success
                                             : candidate ? Severity::Warning
                                                         : sourceKind == QStringLiteral("unknown") ? Severity::Info : Severity::Danger;
    updateStatusPill(m_lidarSourceLabel,
                     QStringLiteral("%1 · %2 点").arg(sourceKind).arg(ctx().gateway->lidarPointCount()),
                     lidarSeverity);
    if (m_lidarDetailLabel) {
        const QString topic = ctx().gateway->lidarSourceTopic().isEmpty() ? QStringLiteral("无实时话题") : ctx().gateway->lidarSourceTopic();
        const QString safetyInput = (verified || candidate) ? QStringLiteral("安全输入可观测") : QStringLiteral("安全输入不可用");
        m_lidarDetailLabel->setText(QStringLiteral("%1 · %2\n%3").arg(topic, safetyInput, ctx().gateway->lidarStatusReason()));
    }

    QVector<QStringList> rows = ctx().gateway->jointRows();
    if (rows.isEmpty() && ctx().gateway->gatewayMode() != QStringLiteral("DGX 实时")) {
        for (int i = 0; i < m_jointSpecs.size(); ++i) {
            const auto &spec = m_jointSpecs[i];
            const double current = currentRadForSpec(spec, i);
            rows.push_back({spec.name,
                            radText(current),
                            degText(current),
                            QString::number((i % 7) * 0.001, 'f', 4),
                            QString::number((i % 9) * 0.036, 'f', 3)});
        }
    }
    UiFactory::setRows(m_jointTable, rows);

    for (int row = 0; row < m_jointSpecs.size(); ++row) {
        const auto &spec = m_jointSpecs[row];
        const double current = currentRadForSpec(spec, row);
        const bool available = std::isfinite(current);
        if (auto *item = m_precisionTable->item(row, 2)) {
            item->setText(available ? QStringLiteral("%1\n%2").arg(radText(current), degText(current)) : QStringLiteral("--\n数据不可用"));
        }
        auto *target = qobject_cast<QDoubleSpinBox *>(m_precisionTable->cellWidget(row, 4));
        auto *step = qobject_cast<QDoubleSpinBox *>(m_precisionTable->cellWidget(row, 5));
        const bool enabled = available && isVerifiedPrecisionJoint(spec.name);
        if (target) {
            target->setEnabled(enabled);
            if (enabled && !target->hasFocus() && !m_hasPendingDraft) target->setValue(current);
        }
        if (step) step->setEnabled(enabled);
    }
}

bool DeviceControlPage::motionAllowed(QString *reason) const
{
    if (!ctx().gateway || !ctx().gateway->runtimeArmed()) {
        if (reason) *reason = QStringLiteral("未完成运行时授权");
        return false;
    }
    if (!ctx().gateway->bridgeOnline()) {
        if (reason) *reason = QStringLiteral("状态桥离线");
        return false;
    }
    const QString activeId = ctx().gateway->activeDeviceId();
    for (const auto &device : ctx().gateway->devices()) {
        if (device.id == activeId && device.identityVerified) return true;
    }
    if (reason) *reason = QStringLiteral("当前设备身份未验证");
    return false;
}

double DeviceControlPage::currentRadForSpec(const PrecisionJointSpec &spec, int row) const
{
    Q_UNUSED(row)
    for (const auto &values : ctx().gateway->jointRows()) {
        if (values.size() < 2 || values.at(0) != spec.name) continue;
        bool ok = false;
        const double value = values.at(1).toDouble(&ok);
        return ok ? value : std::numeric_limits<double>::quiet_NaN();
    }
    return std::numeric_limits<double>::quiet_NaN();
}
