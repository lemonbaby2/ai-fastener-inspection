#include "userspage.h"

#include <QGroupBox>
#include <QHBoxLayout>
#include <QLabel>
#include <QLineEdit>
#include <QPushButton>
#include <QTableWidget>
#include <QVBoxLayout>

#include "services/platformgateway.h"
#include "ui/uifactory.h"

UsersPage::UsersPage(const PageContext &context, QWidget *parent)
    : BasePage(QStringLiteral("users"), QStringLiteral("用户权限"), context, parent)
{
    auto *root = new QVBoxLayout(this);
    root->setContentsMargins(24, 20, 24, 20);
    root->setSpacing(16);
    root->addWidget(UiFactory::pageTitle(QStringLiteral("用户权限"), QStringLiteral("学籍账号、角色分配、班级成员、邀请码和 session 管理"), this));

    auto *authShell = UiFactory::panel(QStringLiteral("账号与密码管理"), this);
    authShell->setObjectName(QStringLiteral("authShellPanel"));
    auto *authLayout = new QHBoxLayout(authShell);
    authLayout->setContentsMargins(14, 22, 14, 14);
    authLayout->setSpacing(10);
    auto *loginUser = new QLineEdit(authShell);
    loginUser->setPlaceholderText(QStringLiteral("学号 / 教师账号"));
    auto *inviteCode = new QLineEdit(authShell);
    inviteCode->setObjectName(QStringLiteral("inviteCodeInput"));
    inviteCode->setPlaceholderText(QStringLiteral("班级邀请码，仅绑定课程"));
    auto *loginPreview = UiFactory::button(QStringLiteral("登录预览"), QStringLiteral("primary"), authShell);
    auto *resetPassword = UiFactory::button(QStringLiteral("重置初始密码"), QStringLiteral("ghost"), authShell);
    resetPassword->setObjectName(QStringLiteral("resetPasswordButton"));
    auto *authStatus = UiFactory::statusPill(QStringLiteral("密码策略: 学生初始密码为学号后 6 位，首次登录后可修改"), Severity::Info, authShell);
    authStatus->setObjectName(QStringLiteral("passwordPolicyStatusLabel"));
    authLayout->addWidget(loginUser);
    authLayout->addWidget(inviteCode);
    authLayout->addWidget(loginPreview);
    authLayout->addWidget(resetPassword);
    authLayout->addWidget(authStatus);
    root->addWidget(authShell);

    connect(loginPreview, &QPushButton::clicked, this, [authStatus]() {
        authStatus->setText(QStringLiteral("认证: 登录请求已进入前端状态机"));
    });
    connect(resetPassword, &QPushButton::clicked, this, [authStatus]() {
        authStatus->setText(QStringLiteral("密码策略: 已重置为学号后 6 位，需下次登录后修改"));
    });

    auto *actions = new QHBoxLayout();
    auto *approveUser = UiFactory::button(QStringLiteral("审批通过"), QStringLiteral("primary"), this);
    auto *teacherRole = UiFactory::button(QStringLiteral("设为教师"), QStringLiteral("ghost"), this);
    auto *kickSession = UiFactory::button(QStringLiteral("踢下线"), QStringLiteral("warning"), this);
    auto *disableUser = UiFactory::button(QStringLiteral("禁用账号"), QStringLiteral("danger"), this);
    approveUser->setObjectName(QStringLiteral("approveUserButton"));
    kickSession->setObjectName(QStringLiteral("kickSessionButton"));
    actions->addWidget(approveUser);
    actions->addWidget(teacherRole);
    actions->addWidget(kickSession);
    actions->addWidget(disableUser);
    actions->addStretch();
    root->addLayout(actions);

    auto *userPanel = UiFactory::panel(QStringLiteral("用户与角色"), this);
    auto *userLayout = new QVBoxLayout(userPanel);
    userLayout->setContentsMargins(14, 22, 14, 14);
    m_userTable = UiFactory::table({QStringLiteral("用户"), QStringLiteral("角色"), QStringLiteral("班级"), QStringLiteral("状态"), QStringLiteral("最近在线")}, userPanel);
    userLayout->addWidget(m_userTable);
    root->addWidget(userPanel, 2);

    auto *sessionPanel = UiFactory::panel(QStringLiteral("Session 管理"), this);
    auto *sessionLayout = new QVBoxLayout(sessionPanel);
    sessionLayout->setContentsMargins(14, 22, 14, 14);
    m_sessionTable = UiFactory::table({QStringLiteral("用户"), QStringLiteral("设备"), QStringLiteral("登录时间"), QStringLiteral("状态")}, sessionPanel);
    sessionLayout->addWidget(m_sessionTable);
    root->addWidget(sessionPanel, 1);
}

void UsersPage::mount()
{
    BasePage::mount();
    refresh();
}

void UsersPage::refresh()
{
    QVector<QStringList> users;
    for (const auto &user : ctx().gateway->users()) {
        users.push_back({user.name, user.role, user.className, user.state, user.lastSeen});
    }
    UiFactory::setRows(m_userTable, users);

    UiFactory::setRows(m_sessionTable, {
        {QStringLiteral("developer"), QStringLiteral("Windows Desktop"), QStringLiteral("14:02:11"), QStringLiteral("active")},
        {QStringLiteral("teacher.lin"), QStringLiteral("Lab PC 03"), QStringLiteral("13:58:40"), QStringLiteral("active")},
        {QStringLiteral("2026071801"), QStringLiteral("Student PC"), QStringLiteral("13:51:27"), QStringLiteral("grant-bound")}
    });
}
