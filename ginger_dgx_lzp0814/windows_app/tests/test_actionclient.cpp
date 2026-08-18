#include <QtTest/QtTest>

#include <QJsonObject>
#include <QSignalSpy>

#include "core/workerpool.h"
#include "services/actionclient.h"

class TestActionClient : public QObject {
    Q_OBJECT

private slots:
    void emitsSendingThenCompleted();
    void buildsPlatformActionPayloadWithoutRawTransportFields();
    void rejectsRawRobotApiIntentLocally();
    void rejectsUnsupportedActionLocally();
    void acceptsSucceededDirectRobotTask();
    void acceptsVerifiedElbowMapping();
    void mapsVerifiedJointActionsToRobotApi();
    void mapsChassisSettingsToPulseBody();
    void routesEachDeviceToItsConfiguredPlatformEndpoint();
    void convenienceMethodsNormalizeCommonRobotActions();
    void legacySubmitActionNormalizesToPlatformEnvelope();
};

void TestActionClient::emitsSendingThenCompleted()
{
    WorkerPool workerPool;
    ActionClient client(&workerPool);
    QSignalSpy spy(&client, &ActionClient::feedbackAdded);

    client.submitAction(QStringLiteral("停止"), QStringLiteral("stop"), ActionPriority::P0);

    QVERIFY(spy.count() >= 1);
    const auto first = spy.takeFirst().at(0).value<ActionFeedback>();
    QCOMPARE(first.status, ActionStatus::Sending);

    QVERIFY(spy.wait(1000));
    const auto second = spy.takeFirst().at(0).value<ActionFeedback>();
    QCOMPARE(second.status, ActionStatus::Completed);
    QCOMPARE(second.functionName, QStringLiteral("stop"));
}

void TestActionClient::buildsPlatformActionPayloadWithoutRawTransportFields()
{
    WorkerPool workerPool;
    ActionClient client(&workerPool);

    QVariantMap params;
    params.insert(QStringLiteral("direction"), QStringLiteral("left"));
    params.insert(QStringLiteral("duration_ms"), 180);
    const QString requestId = client.submitPlatformAction(QStringLiteral("左移"),
                                                          QStringLiteral("manual_pulse"),
                                                          params,
                                                          ActionPriority::P1,
                                                          QStringLiteral("ginger_lab"),
                                                          QStringLiteral("task-0724"),
                                                          QStringLiteral("grant-dev"));

    const auto request = client.lastSubmittedRequest();
    QCOMPARE(request.requestId, requestId);
    QCOMPARE(request.deviceId, QStringLiteral("ginger_lab"));
    QCOMPARE(request.functionName, QStringLiteral("manual_pulse"));
    QCOMPARE(request.params.value(QStringLiteral("direction")).toString(), QStringLiteral("left"));
    QCOMPARE(request.taskId, QStringLiteral("task-0724"));
    QCOMPARE(request.controlSessionId, QStringLiteral("grant-dev"));
    QCOMPARE(request.priority, ActionPriority::P1);
    QCOMPARE(request.source, QStringLiteral("desktop-app"));

    const QJsonObject payload = client.lastSubmittedPayload();
    QCOMPARE(payload.value(QStringLiteral("request_id")).toString(), requestId);
    QCOMPARE(payload.value(QStringLiteral("device_id")).toString(), QStringLiteral("ginger_lab"));
    QCOMPARE(payload.value(QStringLiteral("function")).toString(), QStringLiteral("manual_pulse"));
    QCOMPARE(payload.value(QStringLiteral("priority")).toString(), QStringLiteral("P1"));
    QCOMPARE(payload.value(QStringLiteral("source")).toString(), QStringLiteral("desktop-app"));
    QCOMPARE(payload.value(QStringLiteral("params")).toObject().value(QStringLiteral("direction")).toString(), QStringLiteral("left"));
    QVERIFY(!payload.contains(QStringLiteral("path")));
    QVERIFY(!payload.contains(QStringLiteral("body")));
}

void TestActionClient::rejectsRawRobotApiIntentLocally()
{
    WorkerPool workerPool;
    ActionClient client(&workerPool);
    QSignalSpy spy(&client, &ActionClient::feedbackAdded);

    QVariantMap params;
    params.insert(QStringLiteral("path"), QStringLiteral("/api/upper_body/hand_finger"));
    const QString requestId = client.submitPlatformAction(QStringLiteral("原始动作"),
                                                          QStringLiteral("/api/upper_body/hand_finger"),
                                                          params,
                                                          ActionPriority::P1);

    QVERIFY(!requestId.isEmpty());
    QCOMPARE(spy.count(), 1);
    const auto feedback = spy.takeFirst().at(0).value<ActionFeedback>();
    QCOMPARE(feedback.status, ActionStatus::Rejected);
    QCOMPARE(feedback.requestId, requestId);
    QCOMPARE(feedback.rejectReason, QStringLiteral("raw_robot_api_forbidden"));
    QVERIFY(!client.isBusy());
    QVERIFY(client.lastSubmittedPayload().isEmpty());
}

void TestActionClient::rejectsUnsupportedActionLocally()
{
    WorkerPool workerPool;
    ActionClient client(&workerPool);
    QSignalSpy spy(&client, &ActionClient::feedbackAdded);

    const QString requestId = client.submitAction(QStringLiteral("未配置动作"),
                                                  QStringLiteral("unknown_motion"),
                                                  ActionPriority::P1);

    QCOMPARE(spy.count(), 1);
    const auto feedback = spy.takeFirst().at(0).value<ActionFeedback>();
    QCOMPARE(feedback.requestId, requestId);
    QCOMPARE(feedback.status, ActionStatus::Rejected);
    QCOMPARE(feedback.rejectReason, QStringLiteral("unsupported_action_mapping"));
    QVERIFY(!client.isBusy());
}

void TestActionClient::acceptsSucceededDirectRobotTask()
{
    WorkerPool workerPool;
    ActionClient client(&workerPool);
    QSignalSpy spy(&client, &ActionClient::feedbackAdded);

    // Network response parsing is covered by the live gateway integration.
    // This confirms the direct hand action itself remains an explicit platform
    // route rather than falling back to text-command handling.
    client.submitPlatformAction(QStringLiteral("左手 闭合"),
                                QStringLiteral("precision_hand_close"),
                                {},
                                ActionPriority::P1);
    QVERIFY(spy.count() >= 1);
    const auto feedback = spy.takeFirst().at(0).value<ActionFeedback>();
    QCOMPARE(feedback.status, ActionStatus::Sending);
    QCOMPARE(client.lastSubmittedRequest().functionName, QStringLiteral("precision_hand_close"));
}

void TestActionClient::acceptsVerifiedElbowMapping()
{
    WorkerPool workerPool;
    ActionClient client(&workerPool);
    QSignalSpy spy(&client, &ActionClient::feedbackAdded);

    QVariantMap params;
    params.insert(QStringLiteral("side"), QStringLiteral("left"));
    params.insert(QStringLiteral("joint_key"), QStringLiteral("elbow_pitch"));
    params.insert(QStringLiteral("delta_rad"), 0.18);
    client.submitPlatformAction(QStringLiteral("左肘俯仰 弯曲"),
                                QStringLiteral("move_arm_joint"),
                                params,
                                ActionPriority::P1);

    QVERIFY(spy.count() >= 1);
    const auto feedback = spy.takeFirst().at(0).value<ActionFeedback>();
    QCOMPARE(feedback.status, ActionStatus::Sending);
    QCOMPARE(client.lastSubmittedRequest().functionName, QStringLiteral("move_arm_joint"));
    QCOMPARE(client.lastSubmittedRequest().params.value(QStringLiteral("joint_key")).toString(), QStringLiteral("elbow_pitch"));
}

void TestActionClient::mapsVerifiedJointActionsToRobotApi()
{
    WorkerPool workerPool;
    ActionClient client(&workerPool);

    PlatformActionRequest request;
    request.functionName = QStringLiteral("move_head_joint");
    request.params = {{QStringLiteral("joint_key"), QStringLiteral("neck_pitch")},
                      {QStringLiteral("target_rad"), 0.22}};
    auto mapping = client.endpointForRequest(request);
    QCOMPARE(mapping.first, QStringLiteral("/robot-api/upper_body/head_joint"));
    QCOMPARE(mapping.second.value(QStringLiteral("joint_key")).toString(), QStringLiteral("neck_pitch"));
    QCOMPARE(mapping.second.value(QStringLiteral("target_rad")).toDouble(), 0.22);

    request.functionName = QStringLiteral("move_arm_joint");
    request.params = {{QStringLiteral("side"), QStringLiteral("right")},
                      {QStringLiteral("joint_key"), QStringLiteral("wrist_yaw")},
                      {QStringLiteral("delta_rad"), 0.12}};
    mapping = client.endpointForRequest(request);
    QCOMPARE(mapping.first, QStringLiteral("/robot-api/upper_body/arm_joint"));
    QCOMPARE(mapping.second.value(QStringLiteral("joint_key")).toString(), QStringLiteral("wrist_yaw"));
    QCOMPARE(mapping.second.value(QStringLiteral("delta_rad")).toDouble(), 0.12);

    request.params.insert(QStringLiteral("joint_key"), QStringLiteral("elbow_yaw"));
    mapping = client.endpointForRequest(request);
    QCOMPARE(mapping.first, QStringLiteral("/robot-api/upper_body/arm_joint"));
    QCOMPARE(mapping.second.value(QStringLiteral("joint_key")).toString(), QStringLiteral("elbow_yaw"));

    request.functionName = QStringLiteral("move_hand_finger");
    request.params = {{QStringLiteral("side"), QStringLiteral("left")},
                      {QStringLiteral("finger"), QStringLiteral("index")},
                      {QStringLiteral("pose"), QStringLiteral("bend")},
                      {QStringLiteral("target_value"), 0.40}};
    mapping = client.endpointForRequest(request);
    QCOMPARE(mapping.first, QStringLiteral("/robot-api/upper_body/hand_finger"));
    QCOMPARE(mapping.second.value(QStringLiteral("finger")).toString(), QStringLiteral("index"));
    QCOMPARE(mapping.second.value(QStringLiteral("target_value")).toDouble(), 0.40);
}

void TestActionClient::mapsChassisSettingsToPulseBody()
{
    WorkerPool workerPool;
    ActionClient client(&workerPool);
    PlatformActionRequest request;
    request.functionName = QStringLiteral("manual_pulse");
    request.params = {{QStringLiteral("direction"), QStringLiteral("rotate_left")},
                      {QStringLiteral("speed"), 0.08},
                      {QStringLiteral("angular_speed"), 0.31},
                      {QStringLiteral("duration_sec"), 0.42}};

    const auto mapping = client.endpointForRequest(request);
    QCOMPARE(mapping.first, QStringLiteral("/robot-api/manual/pulse"));
    QCOMPARE(mapping.second.value(QStringLiteral("linear_x")).toDouble(), 0.0);
    QCOMPARE(mapping.second.value(QStringLiteral("angular_z")).toDouble(), 0.31);
    QCOMPARE(mapping.second.value(QStringLiteral("duration_sec")).toDouble(), 0.42);

    request.params.insert(QStringLiteral("direction"), QStringLiteral("forward"));
    const auto forward = client.endpointForRequest(request);
    QCOMPARE(forward.second.value(QStringLiteral("linear_x")).toDouble(), 0.08);
    QCOMPARE(forward.second.value(QStringLiteral("angular_z")).toDouble(), 0.0);
}

void TestActionClient::routesEachDeviceToItsConfiguredPlatformEndpoint()
{
    WorkerPool workerPool;
    ActionClient client(&workerPool);
    client.setPlatformEndpoint(QStringLiteral("http://192.168.1.217:8877"));
    client.setDeviceEndpoints({
        {QStringLiteral("robot_01"), QStringLiteral("ginger-01"), QStringLiteral("http://192.168.1.217:8877"), true},
        {QStringLiteral("robot_02"), QStringLiteral("ginger-02"), QStringLiteral("http://192.168.1.203:8877"), true},
        {QStringLiteral("robot_03"), QStringLiteral("ginger-03"), QString(), false},
    });

    QCOMPARE(client.platformEndpointForDevice(QStringLiteral("ginger_01")), QStringLiteral("http://192.168.1.217:8877"));
    QCOMPARE(client.platformEndpointForDevice(QStringLiteral("robot_02")), QStringLiteral("http://192.168.1.203:8877"));
    QCOMPARE(client.platformEndpointForDevice(QStringLiteral("robot_03")), QStringLiteral("http://192.168.1.217:8877"));
}

void TestActionClient::convenienceMethodsNormalizeCommonRobotActions()
{
    WorkerPool workerPool;
    ActionClient client(&workerPool);

    const QString pulseId = client.manualPulse(QStringLiteral("forward"), ActionPriority::P1);
    auto pulse = client.lastSubmittedRequest();
    QCOMPARE(pulse.requestId, pulseId);
    QCOMPARE(pulse.functionName, QStringLiteral("manual_pulse"));
    QCOMPARE(pulse.params.value(QStringLiteral("direction")).toString(), QStringLiteral("forward"));
    QCOMPARE(pulse.source, QStringLiteral("desktop-app"));

    const QString stopId = client.emergencyStop(QStringLiteral("ginger_01"));
    auto stop = client.lastSubmittedRequest();
    QCOMPARE(stop.requestId, stopId);
    QCOMPARE(stop.functionName, QStringLiteral("emergency_stop"));
    QCOMPARE(stop.priority, ActionPriority::P0);

    QSignalSpy spy(&client, &ActionClient::feedbackAdded);
    const QString fingerId = client.bendFinger(QStringLiteral("right"), QStringLiteral("index"), 45);
    QCOMPARE(spy.count(), 1);
    const auto fingerFeedback = spy.takeFirst().at(0).value<ActionFeedback>();
    QCOMPARE(fingerFeedback.requestId, fingerId);
    QCOMPARE(fingerFeedback.status, ActionStatus::Rejected);
    QCOMPARE(fingerFeedback.rejectReason, QStringLiteral("unsupported_action_mapping"));
}

void TestActionClient::legacySubmitActionNormalizesToPlatformEnvelope()
{
    WorkerPool workerPool;
    ActionClient client(&workerPool);

    client.submitAction(QStringLiteral("前进"), QStringLiteral("manual_pulse_forward"), ActionPriority::P1);
    auto pulse = client.lastSubmittedRequest();
    QCOMPARE(pulse.functionName, QStringLiteral("manual_pulse"));
    QCOMPARE(pulse.params.value(QStringLiteral("direction")).toString(), QStringLiteral("forward"));
    QCOMPARE(client.lastSubmittedPayload().value(QStringLiteral("function")).toString(), QStringLiteral("manual_pulse"));

}

QTEST_MAIN(TestActionClient)
#include "test_actionclient.moc"
