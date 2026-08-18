#include <QtTest/QtTest>

#include <QCheckBox>
#include <QComboBox>
#include <QDoubleSpinBox>
#include <QLabel>
#include <QLineEdit>
#include <QListWidget>
#include <QPushButton>
#include <QPlainTextEdit>
#include <QScrollArea>
#include <QSettings>
#include <QSlider>
#include <QSpinBox>
#include <QSplitter>
#include <QStackedWidget>
#include <QTabWidget>
#include <QTableWidget>
#include <QTemporaryDir>
#include <QWidget>

#include <type_traits>

#include "appshell/mainwindow.h"
#include "core/appstatemachine.h"
#include "core/workerpool.h"
#include "pages/auditpage.h"
#include "pages/authpage.h"
#include "pages/classespage.h"
#include "pages/dashboardpage.h"
#include "pages/devicecontrolpage.h"
#include "pages/modelspage.h"
#include "pages/settingspage.h"
#include "pages/secondaryprogrammingpage.h"
#include "pages/taskspage.h"
#include "pages/userspage.h"
#include "pages/visiondatapage.h"
#include "services/actionclient.h"
#include "services/auditclient.h"
#include "services/httpplatformgateway.h"
#include "services/mockplatformgateway.h"
#include "services/platformgateway.h"
#include "services/sessionclient.h"
#include "state/controlgrantmodel.h"
#include "ui/uifactory.h"

namespace {

struct PageHarness {
    AppStateMachine stateMachine;
    WorkerPool workerPool;
    MockPlatformGateway gateway;
    ActionClient actionClient;
    SessionClient sessionClient;
    ControlGrantModel grantModel;
    QTemporaryDir auditTempDir;
    AuditClient auditClient;
    PageContext context;

    PageHarness()
        : actionClient(&workerPool)
        , auditClient(nullptr, auditTempDir.filePath(QStringLiteral("events.jsonl")))
        , context{&stateMachine, &gateway, &actionClient, &sessionClient, &workerPool, &grantModel, &auditClient}
    {
    }
};

QPushButton *navButtonByText(MainWindow &window, const QString &text)
{
    const auto buttons = window.findChildren<QPushButton *>(QStringLiteral("navButton"));
    for (auto *button : buttons) {
        if (button->text() == text) {
            return button;
        }
    }
    return nullptr;
}

bool loginAs(MainWindow &window, const QString &account)
{
    auto *accountInput = window.findChild<QLineEdit *>(QStringLiteral("loginAccountInput"));
    auto *passwordInput = window.findChild<QLineEdit *>(QStringLiteral("loginPasswordInput"));
    auto *submit = window.findChild<QPushButton *>(QStringLiteral("loginSubmitButton"));
    if (!accountInput || !passwordInput || !submit) {
        return false;
    }

    accountInput->setText(account);
    bool numericAccount = !account.isEmpty();
    for (const QChar ch : account) {
        if (!ch.isDigit()) {
            numericAccount = false;
            break;
        }
    }
    passwordInput->setText(numericAccount ? account.right(6) : QStringLiteral("password"));
    QTest::mouseClick(submit, Qt::LeftButton);
    return true;
}

} // namespace

class TestPagesUi : public QObject {
    Q_OBJECT

private slots:
    void initTestCase();
    void visionPageShowsCommercialStreamStatusLayer();
    void visionPageKeepsDataReadableInCompactWindows();
    void classesPageProvidesCourseOperationsWorkspace();
    void deviceControlKeepsLidarAndBlocksShoulderControls();
    void deviceControlOmitsNavigationAndSlamWorkspace();
    void chassisUsesDirectionGlyphButtons();
    void deviceControlShowsLocalActionResultNearControls();
    void tasksPageProvidesOpenLabWorkflowWithoutTeacherGrant();
    void secondaryProgrammingPageProvidesDedicatedLargeWorkspace();
    void usersPageProvidesApprovalInviteAndSessionShell();
    void auditPageProvidesCommercialAuditWorkbench();
    void auditPageFiltersSearchAndExportGiveFeedback();
    void uiStyleProvidesDenseAdaptiveShell();
    void commandLibraryOmitsNavigationCommands();
    void modelsPageProvidesVoiceRecordingAction();
    void modelsPageProvidesOperationsWorkbenchWithoutVla();
    void modelsPageShowsV10EvidenceStrip();
    void settingsPageProvidesCommercialConfigurationCenter();
    void settingsPageActionsShowImmediateFeedback();
    void mainWindowProvidesAuthEntryShell();
    void mainWindowUsesV10WindowTitle();
    void mainWindowStartsAtAuthGate();
    void authPageUsesQqInspiredLoginLayout();
    void authPageProvidesFullLoginForm();
    void authPageRemovesRegistrationAndProvidesPasswordChange();
    void authPageRejectsInvalidPasswordThroughSessionClient();
    void authPagePasswordChangeUpdatesSessionClientLogin();
    void mainWindowRoutesTopPasswordButtonToAuthPage();
    void loginRoutesDifferentAccountsToDifferentWorkspaces();
    void studentLoginAppliesTaskFocusedNavigation();
    void developerLoginKeepsFullNavigation();
    void logoutReturnsToAuthGate();
    void studentCanOpenDeviceControlWithoutTeacherGrant();
    void trainingWeeksRemainOpenWithoutGrantControls();
    void pageContextAcceptsPlatformGatewayInterface();
    void httpGatewayRemembersSelectedRobot();
};

void TestPagesUi::initTestCase()
{
    qputenv("GINGER_REQUIRE_LOGIN", "1");
    qputenv("GINGER_APP_MOCK", "1");
    qputenv("GINGER_DISABLE_AUDIO_CAPTURE", "1");
}

void TestPagesUi::httpGatewayRemembersSelectedRobot()
{
    qunsetenv("GINGER_ACTIVE_ROBOT");
    QSettings settings(QStringLiteral("GingerDGX"), QStringLiteral("Ginger DGX Teaching Console"));
    settings.remove(QStringLiteral("platform/activeRobot"));
    settings.sync();

    {
        HttpPlatformGateway gateway(QStringLiteral("http://127.0.0.1:8877"));
        gateway.setActiveDeviceId(QStringLiteral("robot_02"));
        QCOMPARE(gateway.activeDeviceId(), QStringLiteral("robot_02"));
    }

    HttpPlatformGateway restored(QStringLiteral("http://127.0.0.1:8877"));
    QCOMPARE(restored.activeDeviceId(), QStringLiteral("robot_02"));
    settings.remove(QStringLiteral("platform/activeRobot"));
    settings.sync();
}

void TestPagesUi::visionPageShowsCommercialStreamStatusLayer()
{
    PageHarness harness;
    VisionDataPage page(harness.context);
    page.mount();

    QVERIFY(page.findChild<QWidget *>(QStringLiteral("streamStatsPanel")) != nullptr);
    auto *protocol = page.findChild<QLabel *>(QStringLiteral("videoProtocolBadge"));
    auto *fallback = page.findChild<QLabel *>(QStringLiteral("videoFallbackBadge"));
    auto *frameAge = page.findChild<QLabel *>(QStringLiteral("videoFrameAgeLabel"));
    auto *error = page.findChild<QLabel *>(QStringLiteral("videoErrorBanner"));
    QVERIFY(protocol != nullptr);
    QVERIFY(fallback != nullptr);
    QVERIFY(frameAge != nullptr);
    QVERIFY(error != nullptr);
    auto *cameraTable = page.findChild<QTableWidget *>(QStringLiteral("cameraStatusTable"));
    QVERIFY(cameraTable != nullptr);
    QCOMPARE(cameraTable->horizontalHeaderItem(1)->text(), QStringLiteral("传输"));
    QCOMPARE(cameraTable->horizontalHeaderItem(2)->text(), QStringLiteral("FPS"));
    QVERIFY(protocol->text().contains(QStringLiteral("RTSP"))
            || protocol->text().contains(QStringLiteral("MJPEG"))
            || protocol->text().contains(QStringLiteral("JPEG"))
            || protocol->text().contains(QStringLiteral("snapshot"), Qt::CaseInsensitive));
    QVERIFY(frameAge->text().contains(QStringLiteral("帧龄")));
}

void TestPagesUi::visionPageKeepsDataReadableInCompactWindows()
{
    PageHarness harness;
    VisionDataPage page(harness.context);
    page.resize(720, 480);
    page.mount();

    auto *scroll = page.findChild<QScrollArea *>(QStringLiteral("visionScrollArea"));
    auto *content = page.findChild<QWidget *>(QStringLiteral("visionContent"));
    auto *cameraTable = page.findChild<QTableWidget *>(QStringLiteral("cameraStatusTable"));
    auto *detectionTable = page.findChild<QTableWidget *>(QStringLiteral("detectionTable"));
    auto *datasetTable = page.findChild<QTableWidget *>(QStringLiteral("datasetTable"));
    QVERIFY(scroll != nullptr);
    QVERIFY(content != nullptr);
    QVERIFY(cameraTable != nullptr);
    QVERIFY(detectionTable != nullptr);
    QVERIFY(datasetTable != nullptr);
    QVERIFY(scroll->widgetResizable());
    QVERIFY(content->minimumWidth() >= 1040);
    QVERIFY(cameraTable->minimumHeight() >= 190);
    QVERIFY(detectionTable->minimumHeight() >= 170);
    QVERIFY(datasetTable->minimumHeight() >= 170);
}

void TestPagesUi::classesPageProvidesCourseOperationsWorkspace()
{
    PageHarness harness;
    ClassesPage page(harness.context);
    page.resize(760, 480);
    page.mount();

    auto *scroll = page.findChild<QScrollArea *>(QStringLiteral("classesScrollArea"));
    auto *content = page.findChild<QWidget *>(QStringLiteral("classesContent"));
    auto *summary = page.findChild<QWidget *>(QStringLiteral("classSummaryPanel"));
    auto *classroomSplitter = page.findChild<QSplitter *>(QStringLiteral("liveClassroomSplitter"));
    auto *pptStage = page.findChild<QWidget *>(QStringLiteral("pptTeachingStage"));
    auto *roadmap = page.findChild<QWidget *>(QStringLiteral("weekRoadmapPanel"));
    auto *courseTable = page.findChild<QTableWidget *>(QStringLiteral("courseTrackTable"));
    auto *inviteTable = page.findChild<QTableWidget *>(QStringLiteral("inviteCodeTable"));
    auto *memberTable = page.findChild<QTableWidget *>(QStringLiteral("classMemberTable"));
    auto *inviteStatus = page.findChild<QLabel *>(QStringLiteral("invitePolicyStatusLabel"));
    auto *generateInvite = page.findChild<QPushButton *>(QStringLiteral("generateInviteButton"));
    auto *disableInvite = page.findChild<QPushButton *>(QStringLiteral("disableInviteButton"));
    QVERIFY(scroll != nullptr);
    QVERIFY(content != nullptr);
    QVERIFY(summary != nullptr);
    QVERIFY(classroomSplitter != nullptr);
    QVERIFY(pptStage != nullptr);
    QVERIFY(roadmap != nullptr);
    QVERIFY(courseTable != nullptr);
    QVERIFY(inviteTable != nullptr);
    QVERIFY(memberTable != nullptr);
    QVERIFY(inviteStatus != nullptr);
    QVERIFY(generateInvite != nullptr);
    QVERIFY(disableInvite != nullptr);
    QVERIFY(scroll->widgetResizable());
    QVERIFY(content->minimumWidth() >= 1080);
    QVERIFY(courseTable->minimumHeight() >= 190);
    QVERIFY(inviteTable->minimumHeight() >= 170);
    QVERIFY(memberTable->minimumHeight() >= 210);
    QCOMPARE(inviteTable->horizontalHeaderItem(2)->text(), QStringLiteral("课程"));
    QVERIFY(inviteStatus->text().contains(QStringLiteral("只绑定课程")));

    QTest::mouseClick(generateInvite, Qt::LeftButton);
    QVERIFY(inviteStatus->text().contains(QStringLiteral("课程绑定")));
}

void TestPagesUi::deviceControlKeepsLidarAndBlocksShoulderControls()
{
    PageHarness harness;
    DeviceControlPage page(harness.context);

    QVERIFY(page.findChild<QWidget *>(QStringLiteral("lidarSafetyMap")) != nullptr);
    QVERIFY(page.findChild<QWidget *>(QStringLiteral("shoulderPrecisionPanel")) == nullptr);
    for (const auto *button : page.findChildren<QPushButton *>()) {
        QVERIFY2(!button->text().contains(QStringLiteral("捏取")), "pinch control must remain removed");
        QVERIFY2(!button->text().contains(QStringLiteral("笛卡尔")), "Cartesian control must remain removed");
    }
    for (const auto *label : page.findChildren<QLabel *>()) {
        QVERIFY2(!label->text().contains(QStringLiteral("笛卡尔")), "Cartesian UI text must remain removed");
    }
}

void TestPagesUi::deviceControlOmitsNavigationAndSlamWorkspace()
{
    PageHarness harness;
    DeviceControlPage page(harness.context);

    QVERIFY(page.findChild<QWidget *>(QStringLiteral("navigationMapCanvas")) == nullptr);
    QVERIFY(page.findChild<QPushButton *>(QStringLiteral("slamStartButton")) == nullptr);
    QVERIFY(page.findChild<QPushButton *>(QStringLiteral("pathPreviewButton")) == nullptr);
    QVERIFY(page.findChild<QWidget *>(QStringLiteral("waypointListTable")) == nullptr);
}

void TestPagesUi::chassisUsesDirectionGlyphButtons()
{
    PageHarness harness;
    DeviceControlPage page(harness.context);

    auto *forward = page.findChild<QPushButton *>(QStringLiteral("chassisForwardButton"));
    auto *left = page.findChild<QPushButton *>(QStringLiteral("chassisLeftButton"));
    auto *rotateLeft = page.findChild<QPushButton *>(QStringLiteral("chassisRotateLeftButton"));
    QVERIFY(forward != nullptr);
    QVERIFY(left != nullptr);
    QVERIFY(rotateLeft != nullptr);
    QCOMPARE(forward->text(), QStringLiteral("↑"));
    QCOMPARE(left->text(), QStringLiteral("←"));
    QCOMPARE(rotateLeft->text(), QStringLiteral("↶"));
    QVERIFY(forward->toolTip().contains(QStringLiteral("前进")));
    QVERIFY(forward->minimumHeight() <= 46);
    QVERIFY(forward->maximumHeight() <= 46);
    QVERIFY(forward->minimumWidth() <= 62);
}

void TestPagesUi::deviceControlShowsLocalActionResultNearControls()
{
    PageHarness harness;
    DeviceControlPage page(harness.context);
    page.mount();

    auto *status = page.findChild<QLabel *>(QStringLiteral("chassisActionStatusLabel"));
    auto *forward = page.findChild<QPushButton *>(QStringLiteral("chassisForwardButton"));
    QVERIFY(status != nullptr);
    QVERIFY(forward != nullptr);

    QVERIFY(!forward->isEnabled());
    QVERIFY(status->text().contains(QStringLiteral("运行时授权")));
}

void TestPagesUi::tasksPageProvidesOpenLabWorkflowWithoutTeacherGrant()
{
    PageHarness harness;
    TasksPage page(harness.context);
    page.mount();

    QVERIFY(page.findChild<QWidget *>(QStringLiteral("grantTimelinePanel")) != nullptr);
    auto *status = page.findChild<QLabel *>(QStringLiteral("grantWorkflowStatus"));
    auto *splitter = page.findChild<QSplitter *>(QStringLiteral("progressiveTaskSplitter"));
    auto *ideaPanel = page.findChild<QWidget *>(QStringLiteral("studentIdeaPanel"));
    auto *repositoryPath = page.findChild<QLabel *>(QStringLiteral("teachingRepositoryPathLabel"));
    auto *safetyTable = page.findChild<QTableWidget *>(QStringLiteral("openLabSafetyTable"));
    QVERIFY(page.findChild<QPushButton *>(QStringLiteral("studentApplyButton")) == nullptr);
    QVERIFY(page.findChild<QPushButton *>(QStringLiteral("approveGrantButton")) == nullptr);
    QVERIFY(page.findChild<QPushButton *>(QStringLiteral("endGrantButton")) == nullptr);
    QVERIFY(status != nullptr);
    QVERIFY(splitter != nullptr);
    QVERIFY(ideaPanel != nullptr);
    QVERIFY(repositoryPath != nullptr);
    QVERIFY(safetyTable != nullptr);
    QVERIFY(repositoryPath->text().contains(QStringLiteral("teaching_repository")));
    QVERIFY(status->text().contains(QStringLiteral("W01-W18")));
    auto *taskTable = page.findChild<QTableWidget *>(QStringLiteral("progressiveTaskTable"));
    QVERIFY(taskTable != nullptr);
    QCOMPARE(taskTable->rowCount(), 18);
    for (int row = 0; row < taskTable->rowCount(); ++row) {
        QCOMPARE(taskTable->item(row, 3)->text(), QStringLiteral("开放"));
    }
}

void TestPagesUi::usersPageProvidesApprovalInviteAndSessionShell()
{
    PageHarness harness;
    UsersPage page(harness.context);

    QVERIFY(page.findChild<QWidget *>(QStringLiteral("authShellPanel")) != nullptr);
    QVERIFY(page.findChild<QLineEdit *>(QStringLiteral("inviteCodeInput")) != nullptr);
    QVERIFY(page.findChild<QPushButton *>(QStringLiteral("approveUserButton")) != nullptr);
    QVERIFY(page.findChild<QPushButton *>(QStringLiteral("kickSessionButton")) != nullptr);
    QVERIFY(page.findChild<QPushButton *>(QStringLiteral("registerPreviewButton")) == nullptr);
    auto *resetPassword = page.findChild<QPushButton *>(QStringLiteral("resetPasswordButton"));
    auto *passwordStatus = page.findChild<QLabel *>(QStringLiteral("passwordPolicyStatusLabel"));
    QVERIFY(resetPassword != nullptr);
    QVERIFY(passwordStatus != nullptr);

    QTest::mouseClick(resetPassword, Qt::LeftButton);
    QVERIFY(passwordStatus->text().contains(QStringLiteral("学号后 6 位")));
}

void TestPagesUi::auditPageProvidesCommercialAuditWorkbench()
{
    PageHarness harness;
    AuditPage page(harness.context);
    page.mount();

    auto *table = page.findChild<QTableWidget *>(QStringLiteral("auditTable"));
    auto *category = page.findChild<QComboBox *>(QStringLiteral("auditCategoryFilter"));
    QVERIFY(page.findChild<QWidget *>(QStringLiteral("auditFilterPanel")) != nullptr);
    QVERIFY(page.findChild<QLineEdit *>(QStringLiteral("auditSearchInput")) != nullptr);
    QVERIFY(category != nullptr);
    QVERIFY(page.findChild<QComboBox *>(QStringLiteral("auditSeverityFilter")) != nullptr);
    QVERIFY(page.findChild<QComboBox *>(QStringLiteral("auditTimeRangeFilter")) != nullptr);
    QVERIFY(page.findChild<QPushButton *>(QStringLiteral("exportAuditButton")) != nullptr);
    QVERIFY(page.findChild<QPushButton *>(QStringLiteral("clearAuditFiltersButton")) != nullptr);
    QVERIFY(page.findChild<QWidget *>(QStringLiteral("auditDetailPanel")) != nullptr);
    QVERIFY(page.findChild<QLabel *>(QStringLiteral("auditDetailSummaryLabel")) != nullptr);
    QVERIFY(page.findChild<QLabel *>(QStringLiteral("auditCoverageStatusLabel")) != nullptr);
    QVERIFY(table != nullptr);
    QVERIFY(table->rowCount() >= 9);
    QVERIFY(category->findText(QStringLiteral("account")) >= 0);
    QVERIFY(category->findText(QStringLiteral("invite")) >= 0);
    QVERIFY(category->findText(QStringLiteral("approval")) >= 0);
    QVERIFY(category->findText(QStringLiteral("model")) >= 0);
}

void TestPagesUi::auditPageFiltersSearchAndExportGiveFeedback()
{
    PageHarness harness;
    AuditPage page(harness.context);
    page.mount();

    auto *table = page.findChild<QTableWidget *>(QStringLiteral("auditTable"));
    auto *category = page.findChild<QComboBox *>(QStringLiteral("auditCategoryFilter"));
    auto *search = page.findChild<QLineEdit *>(QStringLiteral("auditSearchInput"));
    auto *exportButton = page.findChild<QPushButton *>(QStringLiteral("exportAuditButton"));
    auto *clear = page.findChild<QPushButton *>(QStringLiteral("clearAuditFiltersButton"));
    auto *status = page.findChild<QLabel *>(QStringLiteral("auditStatusLabel"));
    auto *detail = page.findChild<QLabel *>(QStringLiteral("auditDetailSummaryLabel"));
    QVERIFY(table != nullptr);
    QVERIFY(category != nullptr);
    QVERIFY(search != nullptr);
    QVERIFY(exportButton != nullptr);
    QVERIFY(clear != nullptr);
    QVERIFY(status != nullptr);
    QVERIFY(detail != nullptr);

    category->setCurrentText(QStringLiteral("safety"));
    QCOMPARE(table->rowCount(), 1);
    QCOMPARE(table->item(0, 2)->text(), QStringLiteral("safety"));

    search->setText(QStringLiteral("YOLO"));
    QCOMPARE(table->rowCount(), 0);
    category->setCurrentText(QStringLiteral("全部类别"));
    QCOMPARE(table->rowCount(), 1);
    table->selectRow(0);
    QVERIFY(!detail->text().isEmpty());

    QTest::mouseClick(exportButton, Qt::LeftButton);
    QVERIFY(status->text().contains(QStringLiteral("导出")));

    QTest::mouseClick(clear, Qt::LeftButton);
    QVERIFY(table->rowCount() >= 9);
}

void TestPagesUi::uiStyleProvidesDenseAdaptiveShell()
{
    const QString style = UiFactory::globalStyleSheet();
    const int groupStart = style.indexOf(QStringLiteral("QGroupBox {"));
    const int groupEnd = style.indexOf(QStringLiteral("}"), groupStart);
    const QString groupStyle = style.mid(groupStart, groupEnd - groupStart);
    const int titleStart = style.indexOf(QStringLiteral("QGroupBox::title"));
    const int titleEnd = style.indexOf(QStringLiteral("}"), titleStart);
    const QString titleStyle = style.mid(titleStart, titleEnd - titleStart);
    QVERIFY(style.contains(QStringLiteral("QTableWidget::item")));
    QVERIFY(style.contains(QStringLiteral("QScrollBar::handle:vertical")));
    QVERIFY(style.contains(QStringLiteral("QScrollBar::handle:horizontal")));
    QVERIFY(groupStyle.contains(QStringLiteral("margin-top: 24px")));
    QVERIFY(groupStyle.contains(QStringLiteral("padding-top: 10px")));
    QVERIFY(titleStyle.contains(QStringLiteral("subcontrol-position: top left")));
    QVERIFY(titleStyle.contains(QStringLiteral("top: 2px")));
    QVERIFY(titleStyle.contains(QStringLiteral("padding: 0 4px")));
    QVERIFY(titleStyle.contains(QStringLiteral("background: transparent")));
    QVERIFY(!titleStyle.contains(QStringLiteral("background: #FFFFFF")));
}

void TestPagesUi::commandLibraryOmitsNavigationCommands()
{
    PageHarness harness;
    for (const auto &command : harness.gateway.commandLibrary()) {
        QVERIFY(!command.action.contains(QStringLiteral("slam")));
        QVERIFY(!command.action.contains(QStringLiteral("navigation")));
        QVERIFY(!command.action.contains(QStringLiteral("goto")));
    }
}

void TestPagesUi::secondaryProgrammingPageProvidesDedicatedLargeWorkspace()
{
    PageHarness harness;
    SecondaryProgrammingPage page(harness.context);
    page.mount();

    auto *content = page.findChild<QWidget *>(QStringLiteral("secondaryProgrammingContent"));
    auto *workspace = page.findChild<QSplitter *>(QStringLiteral("secondaryProgrammingWorkspace"));
    auto *commands = page.findChild<QTableWidget *>(QStringLiteral("secondaryCommandTable"));
    auto *devices = page.findChild<QComboBox *>(QStringLiteral("programmingTargetDeviceCombo"));
    auto *preview = page.findChild<QPlainTextEdit *>(QStringLiteral("programmingApiPreview"));
    auto *dryRun = page.findChild<QPushButton *>(QStringLiteral("programmingDryRunButton"));
    auto *execute = page.findChild<QPushButton *>(QStringLiteral("programmingExecuteButton"));
    auto *results = page.findChild<QTableWidget *>(QStringLiteral("programmingResultTable"));
    QVERIFY(content != nullptr);
    QVERIFY(workspace != nullptr);
    QVERIFY(commands != nullptr);
    QVERIFY(devices != nullptr);
    QVERIFY(preview != nullptr);
    QVERIFY(dryRun != nullptr);
    QVERIFY(execute != nullptr);
    QVERIFY(results != nullptr);
    QVERIFY(content->minimumWidth() >= 1180);
    QVERIFY(workspace->minimumHeight() >= 570);
    QCOMPARE(commands->rowCount(), 24);
    QVERIFY(preview->toPlainText().contains(QStringLiteral("/api/ai/text")));
    QVERIFY(preview->toPlainText().contains(QStringLiteral("execute")));
    QVERIFY(execute->isEnabled()); // Stop remains available even when the safety gate is closed.
    commands->setCurrentCell(4, 0);
    QVERIFY(!execute->isEnabled());

    QTest::mouseClick(dryRun, Qt::LeftButton);
    QCOMPARE(results->rowCount(), 1);
    QCOMPARE(harness.actionClient.lastSubmittedRequest().functionName, QStringLiteral("command_parse_dry_run"));
}

void TestPagesUi::modelsPageProvidesVoiceRecordingAction()
{
    PageHarness harness;
    ModelsPage page(harness.context);

    auto *record = page.findChild<QPushButton *>(QStringLiteral("voiceRecordButton"));
    QVERIFY(record != nullptr);
    QVERIFY(record->text().contains(QStringLiteral("录音")));

    auto *status = page.findChild<QLabel *>(QStringLiteral("voiceStatusLabel"));
    QVERIFY(status != nullptr);
    QTest::mouseClick(record, Qt::LeftButton);
    QVERIFY(status->text().contains(QStringLiteral("录音")));
}

void TestPagesUi::modelsPageProvidesOperationsWorkbenchWithoutVla()
{
    PageHarness harness;
    ModelsPage page(harness.context);
    page.resize(780, 520);
    page.mount();

    auto *scroll = page.findChild<QScrollArea *>(QStringLiteral("modelsScrollArea"));
    auto *content = page.findChild<QWidget *>(QStringLiteral("modelsContent"));
    auto *nlPanel = page.findChild<QWidget *>(QStringLiteral("naturalLanguageTaskPanel"));
    auto *safetyPanel = page.findChild<QWidget *>(QStringLiteral("modelSafetyBoundaryPanel"));
    auto *summaryTable = page.findChild<QTableWidget *>(QStringLiteral("modelTaskSummaryTable"));
    auto *commandTable = page.findChild<QTableWidget *>(QStringLiteral("commandLibraryTable"));
    auto *serviceTable = page.findChild<QTableWidget *>(QStringLiteral("modelServiceTable"));
    auto *confirm = page.findChild<QPushButton *>(QStringLiteral("confirmModelTaskButton"));
    auto *liveCommands = page.findChild<QComboBox *>(QStringLiteral("liveCommandComboBox"));
    auto *cancel = page.findChild<QPushButton *>(QStringLiteral("cancelModelTaskButton"));
    auto *yoloConfig = page.findChild<QWidget *>(QStringLiteral("yoloConfigPanel"));
    auto *confidence = page.findChild<QDoubleSpinBox *>(QStringLiteral("yoloConfidenceSpinBox"));
    QVERIFY(scroll != nullptr);
    QVERIFY(content != nullptr);
    QVERIFY(nlPanel != nullptr);
    QVERIFY(safetyPanel != nullptr);
    QVERIFY(summaryTable != nullptr);
    QVERIFY(commandTable != nullptr);
    QVERIFY(serviceTable != nullptr);
    QVERIFY(confirm != nullptr);
    QVERIFY(liveCommands != nullptr);
    QCOMPARE(liveCommands->count(), 24);
    for (int index = 0; index < liveCommands->count(); ++index) {
        const QString text = liveCommands->itemText(index);
        QVERIFY(!text.contains(QStringLiteral("已验证")));
        QVERIFY(!text.contains(QStringLiteral("待标定")));
        QVERIFY(!text.contains(QStringLiteral("待导航验收")));
        QVERIFY(!text.contains(QStringLiteral("前进0.5米")));
        QVERIFY(!text.contains(QStringLiteral("前进1米")));
        QVERIFY(!text.contains(QStringLiteral("后退0.5米")));
        QVERIFY(!text.contains(QStringLiteral("返回原点")));
    }
    QVERIFY(cancel != nullptr);
    QVERIFY(page.findChild<QTableWidget *>(QStringLiteral("shadowPlanTable")) == nullptr);
    QVERIFY(page.findChild<QPushButton *>(QStringLiteral("generateShadowPlanButton")) == nullptr);
    QVERIFY(yoloConfig != nullptr);
    QVERIFY(confidence != nullptr);
    QVERIFY(scroll->widgetResizable());
    QVERIFY(content->minimumWidth() >= 1120);
    QVERIFY(summaryTable->rowCount() >= 2);
    for (int row = 0; row < serviceTable->rowCount(); ++row) {
        QVERIFY(!serviceTable->item(row, 0)->text().contains(QStringLiteral("VLA"), Qt::CaseInsensitive));
    }
    QVERIFY(commandTable->minimumHeight() >= 220);
    QCOMPARE(confidence->value(), 0.45);

    QSignalSpy spy(&harness.actionClient, &ActionClient::feedbackAdded);
    QTest::mouseClick(confirm, Qt::LeftButton);
    QVERIFY(spy.count() >= 1);
    QCOMPARE(harness.actionClient.lastSubmittedRequest().functionName, QStringLiteral("command"));
    QVERIFY(harness.actionClient.lastSubmittedRequest().params.value(QStringLiteral("confirmed")).toBool());
}

void TestPagesUi::modelsPageShowsV10EvidenceStrip()
{
    PageHarness harness;
    ModelsPage page(harness.context);
    page.mount();

    auto *evidenceStrip = page.findChild<QWidget *>(QStringLiteral("modelEvidenceStrip"));
    QVERIFY(evidenceStrip != nullptr);
    const auto labels = evidenceStrip->findChildren<QLabel *>();
    QString text;
    for (auto *label : labels) {
        text += label->text();
        text += QLatin1Char('\n');
    }
    QVERIFY(text.contains(QStringLiteral("8/8")));
    QVERIFY(text.contains(QStringLiteral("Jetson .203")));
    QVERIFY(text.contains(QStringLiteral("YOLO")));
    QVERIFY(text.contains(QStringLiteral("白名单")));
}

void TestPagesUi::settingsPageProvidesCommercialConfigurationCenter()
{
    PageHarness harness;
    SettingsPage page(harness.context);
    page.mount();

    QVERIFY(page.findChild<QWidget *>(QStringLiteral("settingsScrollArea")) != nullptr);
    QVERIFY(page.findChild<QWidget *>(QStringLiteral("connectionSettingsPanel")) != nullptr);
    QVERIFY(page.findChild<QWidget *>(QStringLiteral("videoPipelineSettingsPanel")) != nullptr);
    QVERIFY(page.findChild<QWidget *>(QStringLiteral("trafficSchedulerSettingsPanel")) != nullptr);
    QVERIFY(page.findChild<QWidget *>(QStringLiteral("localCacheSettingsPanel")) != nullptr);
    QVERIFY(page.findChild<QWidget *>(QStringLiteral("securitySettingsPanel")) != nullptr);
    QVERIFY(page.findChild<QWidget *>(QStringLiteral("licenseCompliancePanel")) != nullptr);
    QVERIFY(page.findChild<QLineEdit *>(QStringLiteral("platformEndpointInput")) != nullptr);
    auto *serverPreset = page.findChild<QComboBox *>(QStringLiteral("serverPresetBox"));
    QVERIFY(serverPreset != nullptr);
    QVERIFY(serverPreset->count() >= 5);
    bool sawJetson203 = false;
    bool sawUsbJetson = false;
    for (int i = 0; i < serverPreset->count(); ++i) {
        sawJetson203 = sawJetson203 || serverPreset->itemData(i).toString().contains(QStringLiteral("192.168.1.203"));
        sawUsbJetson = sawUsbJetson || serverPreset->itemData(i).toString().contains(QStringLiteral("192.168.55.1"));
    }
    QVERIFY(sawJetson203);
    QVERIFY(sawUsbJetson);
    auto *restoreDefaults = page.findChild<QPushButton *>(QStringLiteral("restoreDefaultSettingsButton"));
    auto *deviceEndpoints = page.findChild<QListWidget *>(QStringLiteral("deviceEndpointList"));
    QVERIFY(restoreDefaults != nullptr);
    QVERIFY(deviceEndpoints != nullptr);
    QTest::mouseClick(restoreDefaults, Qt::LeftButton);
    QCOMPARE(deviceEndpoints->count(), 6);
    QCOMPARE(deviceEndpoints->item(0)->text(), QStringLiteral("robot_01 | ginger-01 | http://192.168.1.217:8877 | 启用"));
    QCOMPARE(deviceEndpoints->item(1)->text(), QStringLiteral("robot_02 | ginger-02 | http://192.168.1.203:8877 | 启用"));
    QVERIFY(deviceEndpoints->item(2)->text().contains(QStringLiteral("ginger-03")));
    QVERIFY(deviceEndpoints->item(3)->text().contains(QStringLiteral("patrol-01")));
    QVERIFY(deviceEndpoints->item(4)->text().contains(QStringLiteral("patrol-02")));
    QVERIFY(deviceEndpoints->item(5)->text().contains(QStringLiteral("patrol-03")));
    QVERIFY(page.findChild<QLineEdit *>(QStringLiteral("websocketEndpointInput")) != nullptr);
    QVERIFY(page.findChild<QComboBox *>(QStringLiteral("videoProtocolBox")) != nullptr);
    QVERIFY(page.findChild<QCheckBox *>(QStringLiteral("hardwareDecodeCheckbox")) != nullptr);
    QVERIFY(page.findChild<QSlider *>(QStringLiteral("controlStateVideoBudgetSlider")) != nullptr);
    QVERIFY(page.findChild<QSpinBox *>(QStringLiteral("cacheRetentionSpinBox")) != nullptr);
    QVERIFY(page.findChild<QCheckBox *>(QStringLiteral("qtDynamicLinkCheckbox")) != nullptr);
    QVERIFY(page.findChild<QCheckBox *>(QStringLiteral("gplOnlyBlockCheckbox")) != nullptr);
}

void TestPagesUi::settingsPageActionsShowImmediateFeedback()
{
    PageHarness harness;
    SettingsPage page(harness.context);

    auto *status = page.findChild<QLabel *>(QStringLiteral("settingsStatusLabel"));
    auto *testConnection = page.findChild<QPushButton *>(QStringLiteral("testConnectionButton"));
    auto *save = page.findChild<QPushButton *>(QStringLiteral("saveSettingsButton"));
    auto *clearCache = page.findChild<QPushButton *>(QStringLiteral("clearCacheButton"));
    QVERIFY(status != nullptr);
    QVERIFY(testConnection != nullptr);
    QVERIFY(save != nullptr);
    QVERIFY(clearCache != nullptr);

    QTest::mouseClick(testConnection, Qt::LeftButton);
    QVERIFY(status->text().contains(QStringLiteral("连接测试")));

    QTest::mouseClick(save, Qt::LeftButton);
    QVERIFY(status->text().contains(QStringLiteral("已保存")));

    QTest::mouseClick(clearCache, Qt::LeftButton);
    QVERIFY(status->text().contains(QStringLiteral("清理")));
}

void TestPagesUi::mainWindowProvidesAuthEntryShell()
{
    MainWindow window;

    auto *login = window.findChild<QPushButton *>(QStringLiteral("loginEntryButton"));
    auto *passwordButton = window.findChild<QPushButton *>(QStringLiteral("passwordEntryButton"));
    QVERIFY(login != nullptr);
    QVERIFY(passwordButton != nullptr);
    QVERIFY(window.findChild<QPushButton *>(QStringLiteral("registerEntryButton")) == nullptr);
    QVERIFY(window.findChild<QLineEdit *>(QStringLiteral("globalInviteCodeInput")) == nullptr);
}

void TestPagesUi::mainWindowUsesV10WindowTitle()
{
    MainWindow window;

    QVERIFY(window.windowTitle().contains(QStringLiteral("V10")));
}

void TestPagesUi::mainWindowStartsAtAuthGate()
{
    MainWindow window;

    auto *stack = window.findChild<QStackedWidget *>();
    auto *auth = window.findChild<QWidget *>(QStringLiteral("authPage"));
    auto *sideBar = window.findChild<QWidget *>(QStringLiteral("sideBar"));
    auto *topBar = window.findChild<QWidget *>(QStringLiteral("topBar"));
    QVERIFY(stack != nullptr);
    QVERIFY(auth != nullptr);
    QVERIFY(sideBar != nullptr);
    QVERIFY(topBar != nullptr);
    QCOMPARE(stack->currentWidget(), auth);
    QVERIFY(sideBar->isHidden());
    QVERIFY(topBar->isHidden());
}

void TestPagesUi::authPageUsesQqInspiredLoginLayout()
{
    PageHarness harness;
    AuthPage page(harness.context);

    auto *shell = page.findChild<QWidget *>(QStringLiteral("qqAuthShell"));
    auto *logo = page.findChild<QLabel *>(QStringLiteral("authLogoMark"));
    auto *greeting = page.findChild<QLabel *>(QStringLiteral("authGreetingLabel"));
    auto *country = page.findChild<QComboBox *>(QStringLiteral("loginCountryCodeBox"));
    auto *studentRow = page.findChild<QWidget *>(QStringLiteral("loginStudentIdRow"));
    auto *account = page.findChild<QLineEdit *>(QStringLiteral("loginAccountInput"));
    auto *password = page.findChild<QLineEdit *>(QStringLiteral("loginPasswordInput"));
    auto *submit = page.findChild<QPushButton *>(QStringLiteral("loginSubmitButton"));
    auto *autoLogin = page.findChild<QCheckBox *>(QStringLiteral("autoLoginCheckbox"));
    auto *forgot = page.findChild<QPushButton *>(QStringLiteral("forgotPasswordButton"));
    auto *registerLink = page.findChild<QPushButton *>(QStringLiteral("switchToRegisterButton"));
    auto *changePassword = page.findChild<QPushButton *>(QStringLiteral("switchToPasswordChangeButton"));

    QVERIFY(shell != nullptr);
    QVERIFY(logo != nullptr);
    QVERIFY(greeting == nullptr);
    QVERIFY(country == nullptr);
    QVERIFY(studentRow != nullptr);
    QVERIFY(account != nullptr);
    QVERIFY(password != nullptr);
    QVERIFY(submit != nullptr);
    QVERIFY(autoLogin != nullptr);
    QVERIFY(forgot != nullptr);
    QVERIFY(registerLink == nullptr);
    QVERIFY(changePassword != nullptr);
    QCOMPARE(account->text(), QStringLiteral("2026071801"));
    QCOMPARE(account->placeholderText(), QStringLiteral("请输入学号"));
    QCOMPARE(password->text(), QStringLiteral("071801"));
    QVERIFY(password->placeholderText().contains(QStringLiteral("学号后 6 位")));
    QCOMPARE(submit->text(), QStringLiteral("登录"));
    QVERIFY(submit->minimumHeight() >= 64);
    QVERIFY(submit->minimumWidth() >= 430);
    QVERIFY(page.styleSheet().contains(QStringLiteral("#12725F")));
    QVERIFY(!page.styleSheet().contains(QStringLiteral("#1472F5")));
}

void TestPagesUi::authPageProvidesFullLoginForm()
{
    PageHarness harness;
    AuthPage page(harness.context);

    auto *account = page.findChild<QLineEdit *>(QStringLiteral("loginAccountInput"));
    auto *password = page.findChild<QLineEdit *>(QStringLiteral("loginPasswordInput"));
    auto *submit = page.findChild<QPushButton *>(QStringLiteral("loginSubmitButton"));
    auto *status = page.findChild<QLabel *>(QStringLiteral("authStatusLabel"));
    QVERIFY(account != nullptr);
    QVERIFY(password != nullptr);
    QVERIFY(submit != nullptr);
    QVERIFY(status != nullptr);

    account->setText(QStringLiteral("developer"));
    password->setText(QStringLiteral("password"));
    QTest::mouseClick(submit, Qt::LeftButton);
    QVERIFY(status->text().contains(QStringLiteral("登录")));
}

void TestPagesUi::authPageRemovesRegistrationAndProvidesPasswordChange()
{
    PageHarness harness;
    AuthPage page(harness.context);
    page.showPasswordChange();

    QVERIFY(page.findChild<QLineEdit *>(QStringLiteral("registerNameInput")) == nullptr);
    QVERIFY(page.findChild<QLineEdit *>(QStringLiteral("registerEmailInput")) == nullptr);
    QVERIFY(page.findChild<QPushButton *>(QStringLiteral("registerSubmitButton")) == nullptr);

    auto *studentId = page.findChild<QLineEdit *>(QStringLiteral("changePasswordStudentIdInput"));
    auto *current = page.findChild<QLineEdit *>(QStringLiteral("changePasswordCurrentInput"));
    auto *next = page.findChild<QLineEdit *>(QStringLiteral("changePasswordNewInput"));
    auto *confirm = page.findChild<QLineEdit *>(QStringLiteral("changePasswordConfirmInput"));
    auto *submit = page.findChild<QPushButton *>(QStringLiteral("changePasswordSubmitButton"));
    auto *status = page.findChild<QLabel *>(QStringLiteral("authStatusLabel"));
    auto *hint = page.findChild<QLabel *>(QStringLiteral("studentDefaultPasswordHint"));
    QVERIFY(studentId != nullptr);
    QVERIFY(current != nullptr);
    QVERIFY(next != nullptr);
    QVERIFY(confirm != nullptr);
    QVERIFY(submit != nullptr);
    QVERIFY(status != nullptr);
    QVERIFY(hint != nullptr);
    QVERIFY(hint->text().contains(QStringLiteral("学号后 6 位")));

    studentId->setText(QStringLiteral("2026071801"));
    current->setText(QStringLiteral("071801"));
    next->setText(QStringLiteral("new-password-01!"));
    confirm->setText(QStringLiteral("new-password-01!"));
    QTest::mouseClick(submit, Qt::LeftButton);
    QVERIFY(status->text().contains(QStringLiteral("修改密码")));
}

void TestPagesUi::authPageRejectsInvalidPasswordThroughSessionClient()
{
    PageHarness harness;
    AuthPage page(harness.context);
    QSignalSpy successSpy(&page, &AuthPage::authenticationSucceeded);

    auto *account = page.findChild<QLineEdit *>(QStringLiteral("loginAccountInput"));
    auto *password = page.findChild<QLineEdit *>(QStringLiteral("loginPasswordInput"));
    auto *submit = page.findChild<QPushButton *>(QStringLiteral("loginSubmitButton"));
    auto *status = page.findChild<QLabel *>(QStringLiteral("authStatusLabel"));
    QVERIFY(account != nullptr);
    QVERIFY(password != nullptr);
    QVERIFY(submit != nullptr);
    QVERIFY(status != nullptr);

    account->setText(QStringLiteral("2026071801"));
    password->setText(QStringLiteral("wrong"));
    QTest::mouseClick(submit, Qt::LeftButton);

    QCOMPARE(successSpy.count(), 0);
    QVERIFY(!harness.sessionClient.hasActiveSession());
    QVERIFY(status->text().contains(QStringLiteral("登录失败")));
}

void TestPagesUi::authPagePasswordChangeUpdatesSessionClientLogin()
{
    PageHarness harness;
    AuthPage page(harness.context);
    page.showPasswordChange();

    auto *studentId = page.findChild<QLineEdit *>(QStringLiteral("changePasswordStudentIdInput"));
    auto *current = page.findChild<QLineEdit *>(QStringLiteral("changePasswordCurrentInput"));
    auto *next = page.findChild<QLineEdit *>(QStringLiteral("changePasswordNewInput"));
    auto *confirm = page.findChild<QLineEdit *>(QStringLiteral("changePasswordConfirmInput"));
    auto *submit = page.findChild<QPushButton *>(QStringLiteral("changePasswordSubmitButton"));
    auto *status = page.findChild<QLabel *>(QStringLiteral("authStatusLabel"));
    QVERIFY(studentId != nullptr);
    QVERIFY(current != nullptr);
    QVERIFY(next != nullptr);
    QVERIFY(confirm != nullptr);
    QVERIFY(submit != nullptr);
    QVERIFY(status != nullptr);

    studentId->setText(QStringLiteral("2026071801"));
    current->setText(QStringLiteral("071801"));
    next->setText(QStringLiteral("new-password-01!"));
    confirm->setText(QStringLiteral("new-password-01!"));
    QTest::mouseClick(submit, Qt::LeftButton);

    QVERIFY(status->text().contains(QStringLiteral("修改密码成功")));
    QVERIFY(!harness.sessionClient.login(QStringLiteral("2026071801"), QStringLiteral("071801")).success);
    QVERIFY(harness.sessionClient.login(QStringLiteral("2026071801"), QStringLiteral("new-password-01!")).success);
}

void TestPagesUi::mainWindowRoutesTopPasswordButtonToAuthPage()
{
    MainWindow window;

    auto *login = window.findChild<QPushButton *>(QStringLiteral("loginEntryButton"));
    auto *passwordButton = window.findChild<QPushButton *>(QStringLiteral("passwordEntryButton"));
    auto *tabs = window.findChild<QTabWidget *>(QStringLiteral("authTabs"));
    QVERIFY(login != nullptr);
    QVERIFY(passwordButton != nullptr);
    QVERIFY(window.findChild<QPushButton *>(QStringLiteral("registerEntryButton")) == nullptr);
    QVERIFY(tabs != nullptr);

    QTest::mouseClick(login, Qt::LeftButton);
    QCOMPARE(tabs->currentIndex(), 0);
    QTest::mouseClick(passwordButton, Qt::LeftButton);
    QCOMPARE(tabs->currentIndex(), 1);
}

void TestPagesUi::loginRoutesDifferentAccountsToDifferentWorkspaces()
{
    MainWindow developerWindow;
    auto *developerStack = developerWindow.findChild<QStackedWidget *>();
    auto *developerSideBar = developerWindow.findChild<QWidget *>(QStringLiteral("sideBar"));
    auto *developerTopBar = developerWindow.findChild<QWidget *>(QStringLiteral("topBar"));
    auto *developerAccount = developerWindow.findChild<QLineEdit *>(QStringLiteral("loginAccountInput"));
    auto *developerPassword = developerWindow.findChild<QLineEdit *>(QStringLiteral("loginPasswordInput"));
    auto *developerSubmit = developerWindow.findChild<QPushButton *>(QStringLiteral("loginSubmitButton"));
    QVERIFY(developerStack != nullptr);
    QVERIFY(developerAccount != nullptr);
    QVERIFY(developerPassword != nullptr);
    QVERIFY(developerSubmit != nullptr);
    developerAccount->setText(QStringLiteral("developer"));
    developerPassword->setText(QStringLiteral("password"));
    QTest::mouseClick(developerSubmit, Qt::LeftButton);
    QVERIFY(!developerSideBar->isHidden());
    QVERIFY(!developerTopBar->isHidden());
    QCOMPARE(developerStack->currentWidget()->objectName(), QStringLiteral("dashboard"));

    MainWindow studentWindow;
    auto *studentStack = studentWindow.findChild<QStackedWidget *>();
    auto *studentAccount = studentWindow.findChild<QLineEdit *>(QStringLiteral("loginAccountInput"));
    auto *studentPassword = studentWindow.findChild<QLineEdit *>(QStringLiteral("loginPasswordInput"));
    auto *studentSubmit = studentWindow.findChild<QPushButton *>(QStringLiteral("loginSubmitButton"));
    QVERIFY(studentStack != nullptr);
    QVERIFY(studentAccount != nullptr);
    QVERIFY(studentPassword != nullptr);
    QVERIFY(studentSubmit != nullptr);
    studentAccount->setText(QStringLiteral("2026071801"));
    studentPassword->setText(QStringLiteral("071801"));
    QTest::mouseClick(studentSubmit, Qt::LeftButton);
    QCOMPARE(studentStack->currentWidget()->objectName(), QStringLiteral("tasks"));
}

void TestPagesUi::studentLoginAppliesTaskFocusedNavigation()
{
    MainWindow window;
    QVERIFY(loginAs(window, QStringLiteral("2026071801")));

    auto *tasks = navButtonByText(window, QStringLiteral("实训任务"));
    auto *programming = navButtonByText(window, QStringLiteral("二次编程"));
    auto *vision = navButtonByText(window, QStringLiteral("视觉与数据"));
    auto *device = navButtonByText(window, QStringLiteral("设备控制"));
    auto *users = navButtonByText(window, QStringLiteral("用户权限"));
    auto *developer = navButtonByText(window, QStringLiteral("开发者中心"));
    QVERIFY(tasks != nullptr);
    QVERIFY(programming != nullptr);
    QVERIFY(vision != nullptr);
    QVERIFY(device != nullptr);
    QVERIFY(users != nullptr);
    QVERIFY(developer != nullptr);

    QVERIFY(!tasks->isHidden());
    QVERIFY(!programming->isHidden());
    QVERIFY(!vision->isHidden());
    QVERIFY(!device->isHidden());
    QVERIFY(device->isEnabled());
    QVERIFY(users->isHidden());
    QVERIFY(developer->isHidden());
}

void TestPagesUi::developerLoginKeepsFullNavigation()
{
    MainWindow window;
    QVERIFY(loginAs(window, QStringLiteral("developer")));

    QVERIFY(!navButtonByText(window, QStringLiteral("设备控制"))->isHidden());
    QVERIFY(!navButtonByText(window, QStringLiteral("用户权限"))->isHidden());
    QVERIFY(!navButtonByText(window, QStringLiteral("开发者中心"))->isHidden());
    QVERIFY(!navButtonByText(window, QStringLiteral("系统设置"))->isHidden());
    QVERIFY(navButtonByText(window, QStringLiteral("SLAM 与地图")) == nullptr);
}

void TestPagesUi::logoutReturnsToAuthGate()
{
    MainWindow window;
    QVERIFY(loginAs(window, QStringLiteral("developer")));

    auto *logout = window.findChild<QPushButton *>(QStringLiteral("logoutButton"));
    auto *stack = window.findChild<QStackedWidget *>();
    auto *auth = window.findChild<QWidget *>(QStringLiteral("authPage"));
    auto *sideBar = window.findChild<QWidget *>(QStringLiteral("sideBar"));
    auto *topBar = window.findChild<QWidget *>(QStringLiteral("topBar"));
    auto *tabs = window.findChild<QTabWidget *>(QStringLiteral("authTabs"));
    QVERIFY(logout != nullptr);
    QVERIFY(stack != nullptr);
    QVERIFY(auth != nullptr);
    QVERIFY(sideBar != nullptr);
    QVERIFY(topBar != nullptr);
    QVERIFY(tabs != nullptr);

    QTest::mouseClick(logout, Qt::LeftButton);
    QCOMPARE(stack->currentWidget(), auth);
    QCOMPARE(tabs->currentIndex(), 0);
    QVERIFY(sideBar->isHidden());
    QVERIFY(topBar->isHidden());
}

void TestPagesUi::studentCanOpenDeviceControlWithoutTeacherGrant()
{
    MainWindow window;
    QVERIFY(loginAs(window, QStringLiteral("2026071801")));

    auto *device = navButtonByText(window, QStringLiteral("设备控制"));
    auto *stack = window.findChild<QStackedWidget *>();
    QVERIFY(device != nullptr);
    QVERIFY(stack != nullptr);
    QVERIFY(!device->isHidden());
    QVERIFY(!device->isHidden());
    QVERIFY(device->isEnabled());
    QVERIFY(window.findChild<QPushButton *>(QStringLiteral("approveGrantButton")) == nullptr);

    QTest::mouseClick(device, Qt::LeftButton);
    QCOMPARE(stack->currentWidget()->objectName(), QStringLiteral("device-control"));
}

void TestPagesUi::trainingWeeksRemainOpenWithoutGrantControls()
{
    MainWindow window;
    QVERIFY(loginAs(window, QStringLiteral("2026071801")));

    auto *taskTable = window.findChild<QTableWidget *>(QStringLiteral("progressiveTaskTable"));
    QVERIFY(taskTable != nullptr);
    QCOMPARE(taskTable->rowCount(), 18);
    QVERIFY(window.findChild<QPushButton *>(QStringLiteral("approveGrantButton")) == nullptr);
    QVERIFY(window.findChild<QPushButton *>(QStringLiteral("endGrantButton")) == nullptr);
    for (int row = 0; row < taskTable->rowCount(); ++row) {
        QCOMPARE(taskTable->item(row, 3)->text(), QStringLiteral("开放"));
    }
}

void TestPagesUi::pageContextAcceptsPlatformGatewayInterface()
{
    static_assert(std::is_base_of_v<PlatformGateway, MockPlatformGateway>,
                  "MockPlatformGateway must implement the gateway interface");

    AppStateMachine stateMachine;
    WorkerPool workerPool;
    ActionClient actionClient(&workerPool);
    SessionClient sessionClient;
    ControlGrantModel grantModel;
    HttpPlatformGateway gateway(QStringLiteral("http://127.0.0.1:8877/api/platform"));
    PageContext context{&stateMachine, &gateway, &actionClient, &sessionClient, &workerPool, &grantModel};

    QCOMPARE(gateway.platformEndpoint(), QStringLiteral("http://127.0.0.1:8877/api/platform"));
    QSignalSpy readySpy(&gateway, &PlatformGateway::platformReady);
    gateway.start();
    QCOMPARE(readySpy.count(), 0);
    QVERIFY(!gateway.platformOnline());

    DashboardPage page(context);
    page.mount();
    QVERIFY(page.findChild<QTableWidget *>() != nullptr);
}

QTEST_MAIN(TestPagesUi)
#include "test_pages_ui.moc"
