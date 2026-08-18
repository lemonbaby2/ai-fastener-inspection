#include <QtTest/QtTest>

#include "core/appstatemachine.h"

class TestAppStateMachine : public QObject {
    Q_OBJECT

private slots:
    void startsInStarting();
    void canEnterObservingAndControl();
    void emergencyStopBlocksControlUntilReset();
};

void TestAppStateMachine::startsInStarting()
{
    AppStateMachine machine;
    QCOMPARE(machine.state(), AppRunState::Starting);
    QCOMPARE(machine.controlMode(), ControlMode::None);
}

void TestAppStateMachine::canEnterObservingAndControl()
{
    AppStateMachine machine;
    QVERIFY(machine.transitionTo(AppRunState::Observing));
    QVERIFY(machine.startControl(ControlMode::DeveloperDebug));
    QCOMPARE(machine.state(), AppRunState::Controlling);
    QCOMPARE(machine.controlMode(), ControlMode::DeveloperDebug);
    QVERIFY(machine.stopControl());
    QCOMPARE(machine.state(), AppRunState::Observing);
}

void TestAppStateMachine::emergencyStopBlocksControlUntilReset()
{
    AppStateMachine machine;
    machine.transitionTo(AppRunState::Observing);
    QVERIFY(machine.triggerEmergencyStop());
    QCOMPARE(machine.state(), AppRunState::EmergencyStopped);
    QVERIFY(!machine.startControl(ControlMode::Teacher));
    QVERIFY(machine.resetEmergencyStop());
    QCOMPARE(machine.state(), AppRunState::Observing);
    QVERIFY(machine.startControl(ControlMode::Teacher));
}

QTEST_MAIN(TestAppStateMachine)
#include "test_appstatemachine.moc"
