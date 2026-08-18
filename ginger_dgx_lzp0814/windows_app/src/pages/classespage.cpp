#include "classespage.h"

#include <QAbstractItemView>
#include <QGridLayout>
#include <QGroupBox>
#include <QHeaderView>
#include <QHBoxLayout>
#include <QLabel>
#include <QLineEdit>
#include <QPushButton>
#include <QProgressBar>
#include <QScrollArea>
#include <QSplitter>
#include <QSizePolicy>
#include <QTableWidget>
#include <QVBoxLayout>

#include "services/platformgateway.h"
#include "ui/uifactory.h"

namespace {

void tuneClassTable(QTableWidget *table, int minimumHeight, int minimumWidth)
{
    table->setMinimumHeight(minimumHeight);
    table->setMinimumWidth(minimumWidth);
    table->setSizePolicy(QSizePolicy::Expanding, QSizePolicy::Expanding);
    table->setHorizontalScrollBarPolicy(Qt::ScrollBarAsNeeded);
    table->setVerticalScrollBarPolicy(Qt::ScrollBarAsNeeded);
    table->setHorizontalScrollMode(QAbstractItemView::ScrollPerPixel);
    table->setVerticalScrollMode(QAbstractItemView::ScrollPerPixel);
    table->horizontalHeader()->setStretchLastSection(false);
    table->horizontalHeader()->setMinimumSectionSize(88);
    table->horizontalHeader()->setSectionResizeMode(QHeaderView::ResizeToContents);
    table->verticalHeader()->setDefaultSectionSize(30);
}

QLabel *roadmapStep(const QString &title, const QString &subtitle, Severity severity, QWidget *parent)
{
    auto *label = UiFactory::statusPill(QStringLiteral("%1\n%2").arg(title, subtitle), severity, parent);
    label->setMinimumHeight(54);
    label->setWordWrap(true);
    return label;
}

} // namespace

ClassesPage::ClassesPage(const PageContext &context, QWidget *parent)
    : BasePage(QStringLiteral("classes"), QStringLiteral("课程班级"), context, parent)
{
    auto *root = new QVBoxLayout(this);
    root->setContentsMargins(18, 16, 18, 16);
    root->setSpacing(12);
    root->addWidget(UiFactory::pageTitle(QStringLiteral("课程班级"), QStringLiteral("18 周授课方案、班级成员、邀请码和教师课件下发闭环"), this));

    auto *scroll = new QScrollArea(this);
    scroll->setObjectName(QStringLiteral("classesScrollArea"));
    scroll->setWidgetResizable(true);
    scroll->setHorizontalScrollBarPolicy(Qt::ScrollBarAsNeeded);
    scroll->setVerticalScrollBarPolicy(Qt::ScrollBarAsNeeded);

    auto *content = new QWidget(scroll);
    content->setObjectName(QStringLiteral("classesContent"));
    content->setMinimumWidth(1080);
    auto *contentLayout = new QVBoxLayout(content);
    contentLayout->setContentsMargins(6, 4, 6, 6);
    contentLayout->setSpacing(14);

    auto *summaryPanel = UiFactory::panel(QStringLiteral("教学运营概览"), content);
    summaryPanel->setObjectName(QStringLiteral("classSummaryPanel"));
    auto *summaryLayout = new QGridLayout(summaryPanel);
    summaryLayout->setContentsMargins(14, 22, 14, 14);
    summaryLayout->setSpacing(10);
    summaryLayout->addWidget(UiFactory::metricTile(QStringLiteral("授课周期"), QStringLiteral("18 周"), QStringLiteral("16 周主课 + 2 周综合设计"), Severity::Success, summaryPanel), 0, 0);
    summaryLayout->addWidget(UiFactory::metricTile(QStringLiteral("教学闭环"), QStringLiteral("4 步"), QStringLiteral("课件下发 / 实操 / 上传 / 验收"), Severity::Info, summaryPanel), 0, 1);
    summaryLayout->addWidget(UiFactory::metricTile(QStringLiteral("控制授权"), QStringLiteral("任务内"), QStringLiteral("学生只在授权窗口内控制"), Severity::Warning, summaryPanel), 0, 2);
    summaryLayout->addWidget(UiFactory::metricTile(QStringLiteral("成果归档"), QStringLiteral("可追溯"), QStringLiteral("代码、日志、截图、视频统一回传"), Severity::Info, summaryPanel), 0, 3);
    contentLayout->addWidget(summaryPanel);

    auto *classroomPanel = UiFactory::panel(QStringLiteral("课堂进行中 · PPT 联动"), content);
    classroomPanel->setObjectName(QStringLiteral("liveClassroomPanel"));
    auto *classroomLayout = new QVBoxLayout(classroomPanel);
    classroomLayout->setContentsMargins(18, 24, 18, 18);
    classroomLayout->setSpacing(14);
    auto *classroomHeader = new QHBoxLayout();
    auto *lessonTitle = new QLabel(QStringLiteral("W01 · 设备基线与可靠连接"), classroomPanel);
    lessonTitle->setStyleSheet(QStringLiteral("font-size:18px;font-weight:800;color:#17362E;"));
    auto *lessonState = UiFactory::statusPill(QStringLiteral("课前准备"), Severity::Info, classroomPanel);
    lessonState->setObjectName(QStringLiteral("liveLessonStateLabel"));
    classroomHeader->addWidget(lessonTitle);
    classroomHeader->addWidget(lessonState);
    classroomHeader->addStretch();
    classroomLayout->addLayout(classroomHeader);

    auto *classroomActions = new QHBoxLayout();
    classroomActions->setSpacing(10);
    auto *startAttendance = UiFactory::button(QStringLiteral("发起签到"), QStringLiteral("primary"), classroomPanel);
    auto *randomCall = UiFactory::button(QStringLiteral("随机点名"), QStringLiteral("ghost"), classroomPanel);
    auto *openBullet = UiFactory::button(QStringLiteral("课堂弹幕"), QStringLiteral("ghost"), classroomPanel);
    auto *publishQuiz = UiFactory::button(QStringLiteral("发布随堂测验"), QStringLiteral("warning"), classroomPanel);
    auto *syncPpt = UiFactory::button(QStringLiteral("同步当前 PPT"), QStringLiteral("ghost"), classroomPanel);
    auto *openAnalytics = UiFactory::button(QStringLiteral("教学数据"), QStringLiteral("ghost"), classroomPanel);
    startAttendance->setObjectName(QStringLiteral("startAttendanceButton"));
    randomCall->setObjectName(QStringLiteral("randomRollCallButton"));
    publishQuiz->setObjectName(QStringLiteral("publishQuizButton"));
    classroomActions->addWidget(startAttendance);
    classroomActions->addWidget(randomCall);
    classroomActions->addWidget(openBullet);
    classroomActions->addWidget(publishQuiz);
    classroomActions->addWidget(syncPpt);
    classroomActions->addWidget(openAnalytics);
    classroomActions->addStretch();
    classroomLayout->addLayout(classroomActions);

    auto *classroomBody = new QVBoxLayout();
    classroomBody->setSpacing(12);
    auto *classroomSplitter = new QSplitter(Qt::Horizontal, classroomPanel);
    classroomSplitter->setObjectName(QStringLiteral("liveClassroomSplitter"));
    classroomSplitter->setChildrenCollapsible(false);

    auto *pptStage = new QWidget(classroomSplitter);
    pptStage->setObjectName(QStringLiteral("pptTeachingStage"));
    pptStage->setMinimumHeight(240);
    pptStage->setStyleSheet(QStringLiteral("QWidget#pptTeachingStage{background:#F6F8FA;border:1px solid #D7DFE3;border-radius:6px;}"));
    auto *pptLayout = new QVBoxLayout(pptStage);
    pptLayout->setContentsMargins(26, 22, 26, 22);
    auto *pptPage = UiFactory::statusPill(QStringLiteral("PPT 01 / 24 · 教师主屏"), Severity::Info, pptStage);
    pptPage->setAlignment(Qt::AlignLeft | Qt::AlignVCenter);
    auto *pptTitle = new QLabel(QStringLiteral("Ginger + DGX：从观察态进入可验证的机器人实验"), pptStage);
    pptTitle->setWordWrap(true);
    pptTitle->setStyleSheet(QStringLiteral("font-size:24px;font-weight:800;color:#172B26;"));
    auto *pptOutline = new QLabel(QStringLiteral("本节目标\n\n1. 识别 PC、DGX、Ginger 与相机链路\n2. 区分课程授权、DGX 运行锁与安全仲裁\n3. 完成只读状态检查并提交可复现实验证据"), pptStage);
    pptOutline->setWordWrap(true);
    pptOutline->setStyleSheet(QStringLiteral("font-size:15px;color:#44534E;line-height:1.5;"));
    pptLayout->addWidget(pptPage);
    pptLayout->addWidget(pptTitle);
    pptLayout->addWidget(pptOutline, 1);
    classroomSplitter->addWidget(pptStage);

    auto *attendanceTable = UiFactory::table({QStringLiteral("课堂"), QStringLiteral("应到"), QStringLiteral("已签到"), QStringLiteral("迟到"), QStringLiteral("状态")}, classroomPanel);
    attendanceTable->setObjectName(QStringLiteral("attendanceTable"));
    attendanceTable->setMaximumHeight(112);
    UiFactory::setRows(attendanceTable, {{QStringLiteral("DGX-A1 / W01"), QStringLiteral("32"), QStringLiteral("0"), QStringLiteral("0"), QStringLiteral("未开始")}});
    auto *activity = new QWidget(classroomPanel);
    activity->setObjectName(QStringLiteral("classActivitySummary"));
    activity->setMinimumWidth(320);
    activity->setStyleSheet(QStringLiteral("QWidget#classActivitySummary{background:#FFFFFF;border-left:3px solid #35A789;}"));
    auto *activityLayout = new QVBoxLayout(activity);
    activityLayout->setContentsMargins(20, 16, 14, 16);
    auto *activityHeading = new QLabel(QStringLiteral("课堂互动与数据"), activity);
    activityHeading->setStyleSheet(QStringLiteral("font-size:16px;font-weight:800;color:#17362E;"));
    auto *activityText = new QLabel(QStringLiteral("互动状态：等待开课\nPPT：0 / 24 页 · 测验：未发布 · 弹幕：关闭"), activity);
    activityText->setObjectName(QStringLiteral("classActivityStatusLabel"));
    activityText->setWordWrap(true);
    auto *engagement = new QProgressBar(activity);
    engagement->setRange(0, 100);
    engagement->setValue(0);
    engagement->setFormat(QStringLiteral("课堂参与度 %p%"));
    activityLayout->addWidget(activityHeading);
    activityLayout->addWidget(activityText, 1);
    activityLayout->addWidget(engagement);
    classroomSplitter->addWidget(activity);
    classroomSplitter->setStretchFactor(0, 3);
    classroomSplitter->setStretchFactor(1, 1);
    classroomSplitter->setSizes({820, 360});
    classroomBody->addWidget(classroomSplitter);
    classroomBody->addWidget(attendanceTable);
    classroomLayout->addLayout(classroomBody);
    contentLayout->addWidget(classroomPanel);

    connect(startAttendance, &QPushButton::clicked, this, [attendanceTable, lessonState, activityText, engagement]() {
        UiFactory::setRows(attendanceTable, {{QStringLiteral("DGX-A1 / W01"), QStringLiteral("32"), QStringLiteral("27"), QStringLiteral("1"), QStringLiteral("签到中")}});
        lessonState->setText(QStringLiteral("课堂进行中"));
        activityText->setText(QStringLiteral("互动状态：签到已发起\nPPT：1 / 24 页 · 测验：待发布 · 弹幕：关闭"));
        engagement->setValue(84);
    });
    connect(randomCall, &QPushButton::clicked, this, [activityText]() {
        activityText->setText(QStringLiteral("随机点名：第 3 小组 / 2026071807\n请说明 PC → DGX → Ginger 的数据链路与安全边界"));
    });
    connect(openBullet, &QPushButton::clicked, this, [activityText]() {
        activityText->setText(QStringLiteral("课堂弹幕：已开启（实名、教师可见、自动归档）\n当前主题：为什么模型输出不能直接控制机器人？"));
    });
    connect(publishQuiz, &QPushButton::clicked, this, [activityText, engagement]() {
        activityText->setText(QStringLiteral("随堂测验：已发布 5 题 / 限时 8 分钟\n覆盖：状态桥、急停、近障、控制授权、审计日志"));
        engagement->setValue(88);
    });
    connect(syncPpt, &QPushButton::clicked, this, [activityText]() {
        activityText->setText(QStringLiteral("PPT 已同步到学生端：第 6 / 24 页\n学生端只显示本节课资料，不开放未到周次实训"));
    });
    connect(openAnalytics, &QPushButton::clicked, this, [activityText]() {
        activityText->setText(QStringLiteral("教学数据：签到 84% · 测验正确率 -- · 实操完成率 0%\n课后将按学生/小组/知识点生成报告"));
    });

    auto *top = new QWidget(content);
    auto *topLayout = new QHBoxLayout(top);
    topLayout->setContentsMargins(0, 0, 0, 0);
    topLayout->setSpacing(16);

    auto *coursePanel = UiFactory::panel(QStringLiteral("课程轨道"), top);
    auto *courseLayout = new QVBoxLayout(coursePanel);
    courseLayout->setContentsMargins(14, 22, 14, 14);
    m_courseTable = UiFactory::table({QStringLiteral("课程"), QStringLiteral("轨道"), QStringLiteral("班级"), QStringLiteral("进度")}, coursePanel);
    m_courseTable->setObjectName(QStringLiteral("courseTrackTable"));
    tuneClassTable(m_courseTable, 190, 560);
    courseLayout->addWidget(m_courseTable);
    topLayout->addWidget(coursePanel, 3);

    auto *rightStack = new QWidget(top);
    rightStack->setMinimumWidth(420);
    rightStack->setMaximumWidth(480);
    auto *rightStackLayout = new QVBoxLayout(rightStack);
    rightStackLayout->setContentsMargins(0, 0, 0, 0);
    rightStackLayout->setSpacing(14);

    auto *roadmapPanel = UiFactory::panel(QStringLiteral("周次路线与验收"), rightStack);
    roadmapPanel->setObjectName(QStringLiteral("weekRoadmapPanel"));
    auto *roadmapLayout = new QGridLayout(roadmapPanel);
    roadmapLayout->setContentsMargins(14, 22, 14, 14);
    roadmapLayout->setSpacing(8);
    roadmapLayout->addWidget(roadmapStep(QStringLiteral("W1-W4"), QStringLiteral("机器人/App/安全"), Severity::Success, roadmapPanel), 0, 0);
    roadmapLayout->addWidget(roadmapStep(QStringLiteral("W5-W8"), QStringLiteral("语音/文本/三语命令"), Severity::Info, roadmapPanel), 0, 1);
    roadmapLayout->addWidget(roadmapStep(QStringLiteral("W9-W12"), QStringLiteral("OpenCV/YOLO/VLM"), Severity::Info, roadmapPanel), 1, 0);
    roadmapLayout->addWidget(roadmapStep(QStringLiteral("W13-W16"), QStringLiteral("传感器/安全/VLM 集成"), Severity::Warning, roadmapPanel), 1, 1);
    roadmapLayout->addWidget(roadmapStep(QStringLiteral("W17"), QStringLiteral("综合联调与开题"), Severity::Warning, roadmapPanel), 2, 0);
    roadmapLayout->addWidget(roadmapStep(QStringLiteral("W18"), QStringLiteral("大作业验收答辩"), Severity::Success, roadmapPanel), 2, 1);
    rightStackLayout->addWidget(roadmapPanel);

    auto *invitePanel = UiFactory::panel(QStringLiteral("班级邀请码"), rightStack);
    auto *inviteLayout = new QVBoxLayout(invitePanel);
    inviteLayout->setContentsMargins(14, 22, 14, 14);
    inviteLayout->setSpacing(10);
    auto *inviteButtons = new QHBoxLayout();
    auto *generateInvite = UiFactory::button(QStringLiteral("生成邀请码"), QStringLiteral("primary"), invitePanel);
    auto *disableInvite = UiFactory::button(QStringLiteral("禁用选中"), QStringLiteral("ghost"), invitePanel);
    generateInvite->setObjectName(QStringLiteral("generateInviteButton"));
    disableInvite->setObjectName(QStringLiteral("disableInviteButton"));
    inviteButtons->addWidget(generateInvite);
    inviteButtons->addWidget(disableInvite);
    inviteButtons->addStretch();
    inviteLayout->addLayout(inviteButtons);
    auto *invitePolicy = UiFactory::statusPill(QStringLiteral("邀请码策略: 只绑定课程/班级，不创建账号，不赋予角色或运动权限"), Severity::Info, invitePanel);
    invitePolicy->setObjectName(QStringLiteral("invitePolicyStatusLabel"));
    invitePolicy->setWordWrap(true);
    inviteLayout->addWidget(invitePolicy);
    m_inviteTable = UiFactory::table({QStringLiteral("代码"), QStringLiteral("班级"), QStringLiteral("课程"), QStringLiteral("有效期"), QStringLiteral("用途")}, invitePanel);
    m_inviteTable->setObjectName(QStringLiteral("inviteCodeTable"));
    tuneClassTable(m_inviteTable, 170, 400);
    inviteLayout->addWidget(m_inviteTable);
    rightStackLayout->addWidget(invitePanel, 1);
    topLayout->addWidget(rightStack, 2);
    contentLayout->addWidget(top, 1);

    connect(generateInvite, &QPushButton::clicked, this, [invitePolicy]() {
        invitePolicy->setText(QStringLiteral("邀请码策略: 已生成课程绑定码，账号仍由管理员/教务导入"));
    });
    connect(disableInvite, &QPushButton::clicked, this, [invitePolicy]() {
        invitePolicy->setText(QStringLiteral("邀请码策略: 已禁用选中绑定码，不影响既有学号账号"));
    });

    auto *memberPanel = UiFactory::panel(QStringLiteral("班级成员与审批"), content);
    auto *memberLayout = new QVBoxLayout(memberPanel);
    memberLayout->setContentsMargins(14, 22, 14, 14);
    auto *memberActions = new QHBoxLayout();
    auto *approveMember = UiFactory::button(QStringLiteral("激活账号"), QStringLiteral("primary"), memberPanel);
    auto *assignRole = UiFactory::button(QStringLiteral("分配角色"), QStringLiteral("ghost"), memberPanel);
    auto *removeMember = UiFactory::button(QStringLiteral("移出班级"), QStringLiteral("danger"), memberPanel);
    approveMember->setObjectName(QStringLiteral("activateMemberButton"));
    assignRole->setObjectName(QStringLiteral("assignClassRoleButton"));
    removeMember->setObjectName(QStringLiteral("removeClassMemberButton"));
    memberActions->addWidget(approveMember);
    memberActions->addWidget(assignRole);
    memberActions->addWidget(removeMember);
    memberActions->addStretch();
    memberLayout->addLayout(memberActions);
    m_userTable = UiFactory::table({QStringLiteral("用户"), QStringLiteral("角色"), QStringLiteral("班级"), QStringLiteral("状态"), QStringLiteral("最近在线")}, memberPanel);
    m_userTable->setObjectName(QStringLiteral("classMemberTable"));
    tuneClassTable(m_userTable, 210, 980);
    memberLayout->addWidget(m_userTable);
    contentLayout->addWidget(memberPanel, 1);

    scroll->setWidget(content);
    root->addWidget(scroll, 1);
}

void ClassesPage::mount()
{
    BasePage::mount();
    refresh();
}

void ClassesPage::refresh()
{
    QVector<QStringList> courses;
    for (const auto &course : ctx().gateway->courses()) {
        courses.push_back({course.name, course.track, course.className, course.progress});
    }
    UiFactory::setRows(m_courseTable, courses);

    UiFactory::setRows(m_inviteTable, {
        {QStringLiteral("DGX-A1-2026"), QStringLiteral("DGX-A1"), QStringLiteral("Ginger + DGX 18 周机器人多模态实训"), QStringLiteral("2026-08-30"), QStringLiteral("绑定课程")},
        {QStringLiteral("VISION-LAB"), QStringLiteral("DGX-Vision"), QStringLiteral("机器人视觉采集专题"), QStringLiteral("2026-09-12"), QStringLiteral("绑定课程")},
        {QStringLiteral("R2-RESEARCH"), QStringLiteral("DGX-R2"), QStringLiteral("科研进阶 52 周"), QStringLiteral("一次性"), QStringLiteral("绑定课程")}
    });

    QVector<QStringList> users;
    for (const auto &user : ctx().gateway->users()) {
        users.push_back({user.name, user.role, user.className, user.state, user.lastSeen});
    }
    UiFactory::setRows(m_userTable, users);
}
