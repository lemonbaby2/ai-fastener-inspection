#include "taskspage.h"

#include <QFileDialog>
#include <QDesktopServices>
#include <QGroupBox>
#include <QHBoxLayout>
#include <QInputDialog>
#include <QLabel>
#include <QLineEdit>
#include <QPlainTextEdit>
#include <QPushButton>
#include <QScrollArea>
#include <QSplitter>
#include <QStandardPaths>
#include <QTableWidget>
#include <QTabWidget>
#include <QTextEdit>
#include <QUrl>
#include <QVBoxLayout>

#include "services/actionclient.h"
#include "services/platformgateway.h"
#include "state/controlgrantmodel.h"
#include "ui/uifactory.h"

namespace {

bool motionGateOpen(const PageContext &context)
{
    if (!context.gateway || !context.gateway->runtimeArmed() || !context.gateway->bridgeOnline()) return false;
    const QString activeId = context.gateway->activeDeviceId();
    for (const auto &device : context.gateway->devices()) {
        if (device.id == activeId) return device.identityVerified;
    }
    return false;
}

QWidget *tableTab(const QString &title, QTableWidget *table, QWidget *parent)
{
    auto *tab = new QWidget(parent);
    auto *layout = new QVBoxLayout(tab);
    layout->setContentsMargins(18, 18, 18, 18);
    layout->setSpacing(12);
    auto *heading = new QLabel(title, tab);
    heading->setStyleSheet(QStringLiteral("font-size:17px;font-weight:800;color:#17362E;"));
    layout->addWidget(heading);
    layout->addWidget(table, 1);
    return tab;
}

} // namespace

TasksPage::TasksPage(const PageContext &context, QWidget *parent)
    : BasePage(QStringLiteral("tasks"), QStringLiteral("实训任务"), context, parent)
{
    auto *root = new QVBoxLayout(this);
    root->setContentsMargins(22, 18, 22, 18);
    root->setSpacing(14);
    root->addWidget(UiFactory::pageTitle(QStringLiteral("分阶实训"),
                                         QStringLiteral("18 周入口全部开放；按学习路径循序推进，机器人动作由 DGX 安全门独立仲裁"), this));

    auto *grantTimeline = UiFactory::panel(QStringLiteral("本节课闭环"), this);
    grantTimeline->setObjectName(QStringLiteral("grantTimelinePanel"));
    auto *timeline = new QHBoxLayout(grantTimeline);
    timeline->setContentsMargins(16, 24, 16, 14);
    timeline->setSpacing(10);
    timeline->addWidget(UiFactory::statusPill(QStringLiteral("1 课件下发"), Severity::Success, grantTimeline));
    timeline->addWidget(UiFactory::statusPill(QStringLiteral("2 安全测验"), Severity::Info, grantTimeline));
    timeline->addWidget(UiFactory::statusPill(QStringLiteral("3 二次编程"), Severity::Success, grantTimeline));
    timeline->addWidget(UiFactory::statusPill(QStringLiteral("4 成果回传"), Severity::Info, grantTimeline));
    timeline->addWidget(UiFactory::statusPill(QStringLiteral("5 教师验收"), Severity::Info, grantTimeline));
    auto *grantStatus = UiFactory::statusPill(QStringLiteral("当前：开放实训，W01-W18 均可直接进入"), Severity::Success, grantTimeline);
    grantStatus->setObjectName(QStringLiteral("grantWorkflowStatus"));
    timeline->addStretch();
    timeline->addWidget(grantStatus);
    root->addWidget(grantTimeline);

    auto *tabs = new QTabWidget(this);
    tabs->setObjectName(QStringLiteral("trainingWorkflowTabs"));

    auto *progressTab = new QWidget(tabs);
    auto *progressLayout = new QHBoxLayout(progressTab);
    progressLayout->setContentsMargins(14, 14, 14, 14);
    progressLayout->setSpacing(0);
    auto *progressSplitter = new QSplitter(Qt::Horizontal, progressTab);
    progressSplitter->setObjectName(QStringLiteral("progressiveTaskSplitter"));
    progressSplitter->setChildrenCollapsible(false);
    m_taskTable = UiFactory::table({QStringLiteral("周次"), QStringLiteral("实训任务"), QStringLiteral("能力域"), QStringLiteral("状态"), QStringLiteral("前置条件"), QStringLiteral("验收证据")}, progressTab);
    m_taskTable->setObjectName(QStringLiteral("progressiveTaskTable"));
    m_taskTable->setMinimumWidth(690);
    progressSplitter->addWidget(m_taskTable);

    auto *weekWorkspace = new QTabWidget(progressTab);
    weekWorkspace->setObjectName(QStringLiteral("weekWorkspaceTabs"));
    auto *weekDetail = UiFactory::panel(QStringLiteral("当前周学习路径"), weekWorkspace);
    auto *weekDetailLayout = new QVBoxLayout(weekDetail);
    weekDetailLayout->setContentsMargins(18, 28, 18, 18);
    auto *currentWeekLabel = new QLabel(QStringLiteral("W01 · 设备基线、App 与安全规范"), weekDetail);
    currentWeekLabel->setObjectName(QStringLiteral("currentWeekTitleLabel"));
    currentWeekLabel->setWordWrap(true);
    currentWeekLabel->setStyleSheet(QStringLiteral("font-size:19px;font-weight:800;color:#143C32;"));
    weekDetailLayout->addWidget(currentWeekLabel);
    auto *learningMode = UiFactory::statusPill(QStringLiteral("学习、编程和实验入口开放"), Severity::Success, weekDetail);
    learningMode->setObjectName(QStringLiteral("currentWeekModeLabel"));
    weekDetailLayout->addWidget(learningMode);
    auto *weekNote = new QTextEdit(weekDetail);
    weekNote->setObjectName(QStringLiteral("currentWeekGuide"));
    weekNote->setReadOnly(true);
    weekNote->setPlainText(QStringLiteral("建议顺序：\n1. 阅读安全规范\n2. 完成课前测验\n3. 运行链路诊断\n4. 使用 SDK 完成二次编程\n5. 上传截图、日志和代码\n\n所有周次均可进入；前置课程仅作为学习建议，不再作为权限门槛。"));
    weekDetailLayout->addWidget(weekNote, 1);
    weekWorkspace->addTab(weekDetail, QStringLiteral("学习路径"));

    auto *codingPanel = UiFactory::panel(QStringLiteral("本周二次编程"), weekWorkspace);
    auto *codingLayout = new QVBoxLayout(codingPanel);
    codingLayout->setContentsMargins(18, 28, 18, 18);
    codingLayout->setSpacing(10);
    auto *codingTitle = new QLabel(QStringLiteral("W01 Python 调库：读取健康状态和相机"), codingPanel);
    codingTitle->setObjectName(QStringLiteral("weekCodingTitleLabel"));
    codingTitle->setWordWrap(true);
    codingTitle->setStyleSheet(QStringLiteral("font-size:18px;font-weight:800;color:#143C32;"));
    auto *codingText = new QTextEdit(codingPanel);
    codingText->setObjectName(QStringLiteral("weekCodingGuide"));
    codingText->setReadOnly(true);
    codingText->setStyleSheet(QStringLiteral("background:#0F172A;color:#DDE8F0;border:1px solid #26354F;border-radius:6px;font-family:Consolas,monospace;font-size:12px;padding:8px;"));
    codingText->setPlainText(QStringLiteral(
        "from ginger_dgx_client import GingerDGX\n"
        "ginger = GingerDGX('%1')\n"
        "print(ginger.health())\n"
        "print(ginger.joints())\n"
        "ginger.snapshot(camera='front')").arg(ctx().gateway->platformEndpoint()));
    auto *codingButtons = new QHBoxLayout();
    auto *openSdkFolder = UiFactory::button(QStringLiteral("打开 SDK 文件夹"), QStringLiteral("ghost"), codingPanel);
    auto *uploadCode = UiFactory::button(QStringLiteral("上传本周代码"), QStringLiteral("primary"), codingPanel);
    openSdkFolder->setObjectName(QStringLiteral("openSdkFolderButton"));
    uploadCode->setObjectName(QStringLiteral("uploadWeekCodeButton"));
    codingButtons->addWidget(openSdkFolder);
    codingButtons->addWidget(uploadCode);
    codingButtons->addStretch();
    codingLayout->addWidget(codingTitle);
    codingLayout->addWidget(codingText, 1);
    codingLayout->addLayout(codingButtons);
    weekWorkspace->addTab(codingPanel, QStringLiteral("二次编程"));

    auto *actionPanel = UiFactory::panel(QStringLiteral("本周动作实验"), weekWorkspace);
    auto *actionLayout = new QVBoxLayout(actionPanel);
    actionLayout->setContentsMargins(18, 28, 18, 18);
    actionLayout->setSpacing(10);
    auto *actionHint = UiFactory::statusPill(QStringLiteral("动作需运行时授权、设备身份验证和状态桥在线；急停不受此门槛限制"), Severity::Warning, actionPanel);
    actionHint->setWordWrap(true);
    actionLayout->addWidget(actionHint);
    auto *actionGrid = new QGridLayout();
    actionGrid->setHorizontalSpacing(8);
    actionGrid->setVerticalSpacing(8);
    struct WeekAction {
        QString label;
        QString functionName;
    };
    const QVector<WeekAction> weekActions = {
        {QStringLiteral("停止"), QStringLiteral("stop")},
        {QStringLiteral("点头"), QStringLiteral("nod")},
        {QStringLiteral("招手"), QStringLiteral("greet")},
        {QStringLiteral("握手"), QStringLiteral("handshake")},
        {QStringLiteral("欢迎"), QStringLiteral("welcome")},
        {QStringLiteral("再见"), QStringLiteral("bye")},
        {QStringLiteral("鞠躬"), QStringLiteral("bow")},
        {QStringLiteral("弯腰"), QStringLiteral("bend")},
        {QStringLiteral("摇头"), QStringLiteral("shake")},
        {QStringLiteral("向右点头"), QStringLiteral("nodright")},
        {QStringLiteral("向左点头"), QStringLiteral("nodleft")},
        {QStringLiteral("举手"), QStringLiteral("handsup")},
        {QStringLiteral("拥抱"), QStringLiteral("hug")},
        {QStringLiteral("前进一点"), QStringLiteral("manual_pulse_forward")},
        {QStringLiteral("后退一点"), QStringLiteral("manual_pulse_backward")}
    };
    for (int i = 0; i < weekActions.size(); ++i) {
        auto item = weekActions[i];
        auto *button = UiFactory::button(item.label, i == 0 ? QStringLiteral("warning") : QStringLiteral("ghost"), actionPanel);
        button->setObjectName(QStringLiteral("weekActionButton"));
        button->setMinimumHeight(44);
        button->setToolTip(QStringLiteral("调用封装动作 %1；学生可在 Python SDK 中调用同名能力").arg(item.functionName));
        const bool isStop = item.functionName == QStringLiteral("stop");
        button->setProperty("requiresMotionGate", !isStop);
        button->setEnabled(isStop || motionGateOpen(ctx()));
        actionGrid->addWidget(button, i / 2, i % 2);
        connect(button, &QPushButton::clicked, this, [this, item, grantStatus]() {
            if (item.functionName != QStringLiteral("stop") && !motionGateOpen(ctx())) {
                grantStatus->setText(QStringLiteral("动作实验：未发送，缺少运行时授权、身份验证或状态桥在线条件"));
                return;
            }
            grantStatus->setText(QStringLiteral("动作实验：%1 已提交到底层封装链，等待 DGX 仲裁").arg(item.label));
            ctx().actionClient->submitPlatformAction(item.label,
                                                     QStringLiteral("command"),
                                                     {{QStringLiteral("text"), item.label},
                                                      {QStringLiteral("confirmed"), true},
                                                      {QStringLiteral("source"), QStringLiteral("week_lab")}},
                                                     item.functionName == QStringLiteral("stop") ? ActionPriority::P0 : ActionPriority::P1,
                                                     ctx().gateway->activeDeviceId());
        });
    }
    connect(ctx().gateway, &PlatformGateway::connectionStateChanged, this, [this, actionHint](bool, bool, bool) {
        const bool open = motionGateOpen(ctx());
        for (auto *button : findChildren<QPushButton *>(QStringLiteral("weekActionButton"))) {
            button->setEnabled(!button->property("requiresMotionGate").toBool() || open);
        }
        actionHint->setText(open
                                ? QStringLiteral("动作门槛已满足；DGX 仍会进行近障与安全门仲裁")
                                : QStringLiteral("动作锁定：需运行时授权、设备身份验证和状态桥在线；急停仍可用"));
    });
    actionLayout->addLayout(actionGrid);
    actionLayout->addStretch();
    weekWorkspace->addTab(actionPanel, QStringLiteral("动作实验"));

    auto *ideaPanel = UiFactory::panel(QStringLiteral("学生二次开发 Idea"), weekWorkspace);
    ideaPanel->setObjectName(QStringLiteral("studentIdeaPanel"));
    auto *ideaLayout = new QVBoxLayout(ideaPanel);
    ideaLayout->setContentsMargins(18, 28, 18, 18);
    ideaLayout->setSpacing(10);
    auto *ideaOwner = new QLineEdit(ideaPanel);
    ideaOwner->setObjectName(QStringLiteral("ideaOwnerInput"));
    ideaOwner->setPlaceholderText(QStringLiteral("学号或小组"));
    auto *ideaTitle = new QLineEdit(ideaPanel);
    ideaTitle->setObjectName(QStringLiteral("ideaTitleInput"));
    ideaTitle->setPlaceholderText(QStringLiteral("Idea 名称"));
    auto *ideaProblem = new QPlainTextEdit(ideaPanel);
    ideaProblem->setObjectName(QStringLiteral("ideaProblemInput"));
    ideaProblem->setPlaceholderText(QStringLiteral("要解决的真实问题"));
    auto *ideaSensors = new QPlainTextEdit(ideaPanel);
    ideaSensors->setPlaceholderText(QStringLiteral("计划使用的传感器、模型和数据"));
    auto *ideaSafety = new QPlainTextEdit(ideaPanel);
    ideaSafety->setPlaceholderText(QStringLiteral("安全边界与拒绝条件"));
    auto *ideaMetrics = new QPlainTextEdit(ideaPanel);
    ideaMetrics->setPlaceholderText(QStringLiteral("里程碑与验收指标"));
    for (auto *editor : {ideaProblem, ideaSensors, ideaSafety, ideaMetrics}) editor->setMaximumHeight(76);
    auto *submitIdea = UiFactory::button(QStringLiteral("提交 Idea"), QStringLiteral("primary"), ideaPanel);
    submitIdea->setObjectName(QStringLiteral("submitIdeaButton"));
    auto *ideaStatus = UiFactory::statusPill(QStringLiteral("Idea 将保存到本机教学仓库并进入教师评审"), Severity::Info, ideaPanel);
    ideaStatus->setWordWrap(true);
    ideaLayout->addWidget(ideaOwner);
    ideaLayout->addWidget(ideaTitle);
    ideaLayout->addWidget(ideaProblem);
    ideaLayout->addWidget(ideaSensors);
    ideaLayout->addWidget(ideaSafety);
    ideaLayout->addWidget(ideaMetrics);
    ideaLayout->addWidget(submitIdea);
    ideaLayout->addWidget(ideaStatus);
    ideaLayout->addStretch();
    weekWorkspace->addTab(ideaPanel, QStringLiteral("二次开发 Idea"));
    progressSplitter->addWidget(weekWorkspace);
    progressSplitter->setStretchFactor(0, 3);
    progressSplitter->setStretchFactor(1, 2);
    progressSplitter->setSizes({760, 480});
    progressLayout->addWidget(progressSplitter);
    tabs->addTab(progressTab, QStringLiteral("18 周任务"));

    m_materialTable = UiFactory::table({QStringLiteral("周次/课次"), QStringLiteral("PPT/讲义"), QStringLiteral("实操手册"), QStringLiteral("示例代码"), QStringLiteral("下发状态")}, tabs);
    m_materialTable->setObjectName(QStringLiteral("teacherMaterialTable"));
    auto *materialTab = tableTab(QStringLiteral("教师课件与实操手册"), m_materialTable, tabs);
    auto *materialActions = new QHBoxLayout();
    auto *publishMaterial = UiFactory::button(QStringLiteral("选择并下发资料"), QStringLiteral("primary"), materialTab);
    publishMaterial->setObjectName(QStringLiteral("publishMaterialButton"));
    materialActions->addWidget(publishMaterial);
    auto *repositoryPath = UiFactory::statusPill(QStringLiteral("本机仓库: %1").arg(m_repository.rootPath()), Severity::Info, materialTab);
    repositoryPath->setObjectName(QStringLiteral("teachingRepositoryPathLabel"));
    repositoryPath->setTextInteractionFlags(Qt::TextSelectableByMouse);
    materialActions->addWidget(repositoryPath, 1);
    materialActions->addStretch();
    qobject_cast<QVBoxLayout *>(materialTab->layout())->insertLayout(1, materialActions);
    tabs->addTab(materialTab, QStringLiteral("课件与手册"));

    m_submissionTable = UiFactory::table({QStringLiteral("小组"), QStringLiteral("提交物"), QStringLiteral("编译/运行"), QStringLiteral("查重"), QStringLiteral("教师处理")}, tabs);
    m_submissionTable->setObjectName(QStringLiteral("studentSubmissionTable"));
    auto *submissionTab = tableTab(QStringLiteral("学生成果回传"), m_submissionTable, tabs);
    auto *submissionActions = new QHBoxLayout();
    auto *uploadResult = UiFactory::button(QStringLiteral("上传代码与编译结果"), QStringLiteral("primary"), submissionTab);
    auto *gradeSubmission = UiFactory::button(QStringLiteral("验收评分"), QStringLiteral("warning"), submissionTab);
    uploadResult->setObjectName(QStringLiteral("uploadBuildResultButton"));
    gradeSubmission->setObjectName(QStringLiteral("gradeSubmissionButton"));
    submissionActions->addWidget(uploadResult);
    submissionActions->addWidget(gradeSubmission);
    submissionActions->addStretch();
    qobject_cast<QVBoxLayout *>(submissionTab->layout())->insertLayout(1, submissionActions);
    tabs->addTab(submissionTab, QStringLiteral("学生提交"));

    auto *safetyTab = new QWidget(tabs);
    auto *safetyLayout = new QVBoxLayout(safetyTab);
    safetyLayout->setContentsMargins(18, 18, 18, 18);
    safetyLayout->addWidget(UiFactory::mutedLabel(
        QStringLiteral("本页不包含教师授权、申请、倒计时或课程锁定。所有用户可进入课程与调用封装 SDK；真实机器人仍会拒绝急停、近障、离线、状态过期和越过白名单的动作。"),
        safetyTab));
    m_grantTable = UiFactory::table({QStringLiteral("安全检查"), QStringLiteral("当前策略"), QStringLiteral("触发条件"), QStringLiteral("处理"), QStringLiteral("执行层")}, safetyTab);
    m_grantTable->setObjectName(QStringLiteral("openLabSafetyTable"));
    safetyLayout->addWidget(m_grantTable, 1);
    tabs->addTab(safetyTab, QStringLiteral("安全边界"));

    m_pptTable = UiFactory::table({QStringLiteral("模块"), QStringLiteral("PPT 主线"), QStringLiteral("课堂互动"), QStringLiteral("必须截图/图示")}, tabs);
    m_pptTable->setObjectName(QStringLiteral("pptDesignTable"));
    tabs->addTab(tableTab(QStringLiteral("PPT 课件制作清单"), m_pptTable, tabs), QStringLiteral("PPT 设计"));
    root->addWidget(tabs, 1);

    connect(m_taskTable, &QTableWidget::currentCellChanged, this, [this, currentWeekLabel, learningMode, weekNote, codingTitle, codingText](int row) {
        if (row < 0) return;
        const QString week = m_taskTable->item(row, 0) ? m_taskTable->item(row, 0)->text() : QStringLiteral("W01");
        const QString title = m_taskTable->item(row, 1) ? m_taskTable->item(row, 1)->text() : QString();
        const QString state = m_taskTable->item(row, 3) ? m_taskTable->item(row, 3)->text() : QString();
        const QString prerequisite = m_taskTable->item(row, 4) ? m_taskTable->item(row, 4)->text() : QString();
        const QString evidence = m_taskTable->item(row, 5) ? m_taskTable->item(row, 5)->text() : QString();
        currentWeekLabel->setText(QStringLiteral("%1 · %2").arg(week, title));
        Q_UNUSED(state)
        learningMode->setText(QStringLiteral("入口开放 · 无教师授权和时长限制 · DGX safety gate 仲裁真实动作"));
        weekNote->setPlainText(QStringLiteral("循序完成：\n1. 阅读本周 PPT 与实操手册\n2. 完成课前测验和风险辨识\n3. 在观察态验证输入数据\n4. 使用二次编程窗口调用封装 SDK\n5. 在动作实验窗口提交封装动作请求\n6. 上传代码、日志、截图或 rosbag\n7. 根据验收反馈改进结果\n\n建议前置知识：%1（不锁定入口）\n验收证据：%2").arg(prerequisite, evidence));
        codingTitle->setText(QStringLiteral("%1 二次编程：%2").arg(week, title));
        QString snippet = QStringLiteral(
            "from ginger_dgx_client import GingerDGX\n"
            "ginger = GingerDGX('%1')\n"
            "\n"
            "# %2: %3\n"
            "print(ginger.health())\n"
            "print(ginger.joints())\n");
        if (week <= QStringLiteral("W04")) {
            snippet += QStringLiteral("ginger.say_and_plan('点头')\nginger.nod()\nginger.wave()\n");
        } else if (week <= QStringLiteral("W08")) {
            snippet += QStringLiteral("plan = ginger.say_and_plan('向前走一点')\nprint(plan)\nginger.submit_command('停止')\n");
        } else if (week <= QStringLiteral("W12")) {
            snippet += QStringLiteral("ginger.snapshot(camera='sence')\nprint(ginger.detect(camera='sence'))\n");
        } else if (week <= QStringLiteral("W16")) {
            snippet += QStringLiteral("print(ginger.map_status())\nprint(ginger.plan_path('A', preview_only=True))\n");
        } else {
            snippet += QStringLiteral("ginger.create_project_manifest(team='group_03')\nginger.archive_submission('report.docx')\n");
        }
        codingText->setPlainText(snippet.arg(ctx().gateway->platformEndpoint(), week, title));
    });
    connect(openSdkFolder, &QPushButton::clicked, this, []() {
        QDesktopServices::openUrl(QUrl::fromLocalFile(QStandardPaths::writableLocation(QStandardPaths::DesktopLocation)));
    });
    connect(uploadCode, &QPushButton::clicked, this, [this, grantStatus]() {
        const QString file = QFileDialog::getOpenFileName(this,
                                                          QStringLiteral("选择本周 Python/C++/日志/压缩包"),
                                                          QStandardPaths::writableLocation(QStandardPaths::DesktopLocation),
                                                          QStringLiteral("代码与成果 (*.py *.cpp *.h *.zip *.log *.txt *.pdf *.docx);;所有文件 (*)"));
        if (file.isEmpty()) return;
        const int row = qMax(0, m_taskTable->currentRow());
        const QString week = m_taskTable->item(row, 0) ? m_taskTable->item(row, 0)->text() : QStringLiteral("W01");
        const auto artifact = m_repository.submitResult(file, week, QStringLiteral("当前学生/小组"));
        grantStatus->setText(artifact.id.isEmpty() ? QStringLiteral("本周代码上传失败，请检查仓库权限")
                                                   : QStringLiteral("本周代码已上传，提交编号 %1").arg(artifact.id.left(8)));
        refresh();
    });
    connect(submitIdea, &QPushButton::clicked, this, [this, ideaOwner, ideaTitle, ideaProblem, ideaSensors, ideaSafety, ideaMetrics, ideaStatus]() {
        const int row = qMax(0, m_taskTable->currentRow());
        const QString week = m_taskTable->item(row, 0) ? m_taskTable->item(row, 0)->text() : QStringLiteral("W01");
        const bool saved = m_repository.saveIdea(week, ideaOwner->text(), ideaTitle->text(), ideaProblem->toPlainText(),
                                                 ideaSensors->toPlainText(), ideaSafety->toPlainText(), ideaMetrics->toPlainText());
        ideaStatus->setText(saved ? QStringLiteral("Idea 已归档，教师端可按周次评审")
                                  : QStringLiteral("请至少填写 Idea 名称和真实问题，或检查仓库写入权限"));
    });
    connect(publishMaterial, &QPushButton::clicked, this, [this, grantStatus]() {
        const QString file = QFileDialog::getOpenFileName(this,
                                                          QStringLiteral("选择 PPT、PDF 或实操手册"),
                                                          QStandardPaths::writableLocation(QStandardPaths::DesktopLocation),
                                                          QStringLiteral("教学资料 (*.pptx *.pdf *.docx *.zip);;所有文件 (*)"));
        if (file.isEmpty()) {
            grantStatus->setText(QStringLiteral("资料下发已取消"));
            return;
        }
        const int row = qMax(0, m_taskTable->currentRow());
        const QString week = m_taskTable->item(row, 0) ? m_taskTable->item(row, 0)->text() : QStringLiteral("W01");
        const auto artifact = m_repository.publishMaterial(file, week, QStringLiteral("teacher"));
        grantStatus->setText(artifact.id.isEmpty() ? QStringLiteral("资料归档失败，请检查本机教学仓库权限")
                                                   : QStringLiteral("资料已归档并下发 · SHA256 %1").arg(artifact.sha256.left(12)));
        refresh();
    });
    connect(uploadResult, &QPushButton::clicked, this, [this, grantStatus]() {
        const QString file = QFileDialog::getOpenFileName(this,
                                                          QStringLiteral("选择代码包、日志或报告"),
                                                          QStandardPaths::writableLocation(QStandardPaths::DesktopLocation),
                                                          QStringLiteral("成果文件 (*.zip *.log *.txt *.pdf *.docx);;所有文件 (*)"));
        if (file.isEmpty()) {
            grantStatus->setText(QStringLiteral("成果上传已取消"));
            return;
        }
        const int row = qMax(0, m_taskTable->currentRow());
        const QString week = m_taskTable->item(row, 0) ? m_taskTable->item(row, 0)->text() : QStringLiteral("W01");
        const auto artifact = m_repository.submitResult(file, week, QStringLiteral("当前学生/小组"));
        grantStatus->setText(artifact.id.isEmpty() ? QStringLiteral("成果归档失败，请检查本机教学仓库权限")
                                                   : QStringLiteral("成果已回传，提交编号 %1").arg(artifact.id.left(8)));
        refresh();
    });
    connect(gradeSubmission, &QPushButton::clicked, this, [this, grantStatus]() {
        const auto submissions = m_repository.submissions();
        if (submissions.isEmpty()) {
            grantStatus->setText(QStringLiteral("教师验收：本机仓库尚无学生提交"));
            return;
        }
        bool ok = false;
        const int score = QInputDialog::getInt(this, QStringLiteral("验收评分"), QStringLiteral("分数 (0-100)"), 85, 0, 100, 1, &ok);
        if (!ok) return;
        QString error;
        const bool graded = m_repository.gradeSubmission(submissions.constLast().id, score, QStringLiteral("teacher"), &error);
        grantStatus->setText(graded ? QStringLiteral("教师验收：已归档评分 %1").arg(score) : error);
        refresh();
    });
}

void TasksPage::mount()
{
    BasePage::mount();
    refresh();
}

void TasksPage::refresh()
{
    const QVector<QStringList> weeks = {
        {"W01", "设备基线、App 与安全规范", "系统/安全", "开放", "无", "链路图 + 诊断日志"},
        {"W02", "只读状态、关节与弱网诊断", "状态回读", "开放", "建议 W01", "状态截图 + 延迟报告"},
        {"W03", "底盘低速脉冲与停止优先", "底盘控制", "开放", "建议完成安全测验", "动作前后回读"},
        {"W04", "上半身、手臂与手部模板", "关节控制", "开放", "建议 W03", "模板与拒绝日志"},
        {"W05", "数字音频与语音采集", "语音基础", "开放", "建议 W04", "音频样本包"},
        {"W06", "ASR：普通话/粤语/英语", "语音识别", "开放", "建议 W05", "三语转写报告"},
        {"W07", "文本清洗、意图和 JSON Schema", "语言理解", "开放", "建议 W06", "结构化命令"},
        {"W08", "24 条命令库与安全编排", "任务编排", "开放", "建议 W07", "单测与审计"},
        {"W09", "OpenCV 图像基础与标定", "视觉基础", "开放", "建议 W08", "标定结果"},
        {"W10", "YOLO 多目标检测与数据集", "目标检测", "开放", "建议 W09", "图片/标签/manifest"},
        {"W11", "VLM 场景理解与证据链", "视觉语言", "开放", "建议 W10", "VLM 任务 JSON"},
        {"W12", "VLM 场景理解与失败分析", "视觉模型", "开放", "建议 W11", "场景摘要对比"},
        {"W13", "LiDAR/IMU/里程计融合", "多模态感知", "开放", "建议 W12", "传感器时序报告"},
        {"W14", "多传感器时间同步与质量评估", "数据质量", "开放", "建议 W13", "同步报告 + rosbag"},
        {"W15", "安全门诊断与动作回归", "控制验证", "开放", "建议 W14", "动作回归报告"},
        {"W16", "任务状态机与闭环控制", "决策执行", "开放", "建议 W15", "端到端回归报告"},
        {"W17", "综合项目开题与系统联调", "课程设计", "开放", "建议完成主课", "方案/接口/测试计划"},
        {"W18", "大作业验收、答辩与归档", "课程设计", "开放", "建议 W17", "代码包/报告/演示"}
    };
    UiFactory::setRows(m_taskTable, weeks);
    if (m_taskTable->currentRow() < 0) m_taskTable->setCurrentCell(0, 0);

    QVector<QStringList> materialRows;
    for (const auto &artifact : m_repository.materials()) {
        materialRows.push_back({artifact.week, artifact.fileName, QStringLiteral("本机归档"), artifact.sha256.left(12), artifact.status});
    }
    if (materialRows.isEmpty()) {
        materialRows = {
            {"W01", "等待教师下发 PPT/讲义", "等待实操手册", "--", "尚未归档"},
            {"W02-W18", "按验收顺序开放", "完成前置任务后可见", "--", "预习目录可见"}
        };
    }
    UiFactory::setRows(m_materialTable, materialRows);

    QVector<QStringList> submissionRows;
    for (const auto &artifact : m_repository.submissions()) {
        submissionRows.push_back({artifact.owner, QStringLiteral("%1 / %2").arg(artifact.week, artifact.fileName),
                                  artifact.sha256.left(12), QStringLiteral("本机证据"),
                                  artifact.score >= 0 ? QStringLiteral("已验收 %1").arg(artifact.score) : artifact.status});
    }
    if (submissionRows.isEmpty()) {
        submissionRows.push_back({QStringLiteral("当前学生/小组"), QStringLiteral("等待上传代码、日志、截图或报告"),
                                  QStringLiteral("--"), QStringLiteral("--"), QStringLiteral("未提交")});
    }
    UiFactory::setRows(m_submissionTable, submissionRows);
    UiFactory::setRows(m_grantTable, {
        {"课程与 SDK", "默认开放", "无账号、无教师授权", "直接进入", "Windows App"},
        {"物理急停", "始终启用", "急停触发", "拒绝所有运动", "Ginger / DGX"},
        {"近障保护", "始终启用", "距离低于安全阈值", "拒绝对应方向运动", "DGX safety gate"},
        {"状态新鲜度", "始终启用", "状态桥离线或数据过期", "拒绝真实动作", "DGX orchestrator"},
        {"动作白名单", "始终启用", "未封装或越权接口", "拒绝并写审计日志", "Action Layer"},
        {"VLM", "场景理解", "模型只生成视觉摘要", "不直接发布关节/cmd_vel", "DGX model service"}
    });
    UiFactory::setRows(m_pptTable, {
        {"W1-W4", "机器人/App/安全，从观察到低风险动作", "签到 + 安全测验 + 现场演示", "拓扑、急停、拒绝码、回读"},
        {"W5-W8", "语音→文本→结构化命令→编排", "三语听写 + 命令纠错", "ASR、JSON、低置信度澄清"},
        {"W9-W12", "OpenCV→YOLO→VLM", "标注练习 + 误检讨论", "多目标框、证据包、场景摘要"},
        {"W13-W16", "感知→数据质量→安全控制", "数据评审 + 动作回归", "时序、安全门、状态机"},
        {"W17-W18", "综合联调、答辩、复盘与归档", "小组路演 + 交叉评审", "架构、测试、失败案例、指标"}
    });
}
