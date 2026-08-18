#include "authpage.h"

#include <QCheckBox>
#include <QComboBox>
#include <QFormLayout>
#include <QGroupBox>
#include <QHBoxLayout>
#include <QLabel>
#include <QLineEdit>
#include <QPushButton>
#include <QTabBar>
#include <QTabWidget>
#include <QVBoxLayout>

#include "services/sessionclient.h"
#include "ui/uifactory.h"

AuthPage::AuthPage(const PageContext &context, QWidget *parent)
    : BasePage(QStringLiteral("auth"), QStringLiteral("登录"), context, parent)
{
    setObjectName(QStringLiteral("authPage"));
    setStyleSheet(QStringLiteral(
        "QWidget#authPage { background:#FFFFFF; }"
        "QWidget#qqAuthShell { background:#FFFFFF; }"
        "QLabel#authLogoMark { color:#FFFFFF; background:qlineargradient(x1:0,y1:0,x2:1,y2:1, stop:0 #12725F, stop:1 #55D19F); border-radius:16px; font-size:32px; font-weight:900; }"
        "QWidget#loginStudentIdRow, QWidget#loginPasswordRow, QWidget#passwordChangeFieldRow { background:#F2F5F3; border:1px solid #D8DFDC; border-radius:9px; }"
        "QWidget#loginStudentIdRow QLineEdit, QWidget#loginPasswordRow QLineEdit, QWidget#passwordChangeFieldRow QLineEdit { background:transparent; border:none; font-size:24px; color:#17201D; padding:0 8px; }"
        "QLabel#loginStudentIdPrefix { color:#68736F; font-size:18px; font-weight:700; }"
        "QPushButton#loginSubmitButton { background:#12725F; color:#FFFFFF; border:none; border-radius:9px; font-size:24px; font-weight:700; }"
        "QPushButton#loginSubmitButton:hover { background:#1D8A73; color:#FFFFFF; }"
        "QPushButton#changePasswordSubmitButton { background:#12725F; color:#FFFFFF; border:none; border-radius:9px; font-size:20px; font-weight:700; }"
        "QPushButton#switchToPasswordChangeButton, QPushButton#forgotPasswordButton, QPushButton#switchToLoginButton { background:transparent; border:none; color:#68736F; font-size:16px; padding:0; }"
        "QCheckBox#autoLoginCheckbox { color:#68736F; font-size:15px; spacing:8px; }"
        "QCheckBox#autoLoginCheckbox::indicator { width:20px; height:20px; border:2px solid #D1D6DC; border-radius:5px; background:#FFFFFF; }"
        "QCheckBox#autoLoginCheckbox::indicator:checked { background:#12725F; border-color:#12725F; }"
        "QLabel#authStatusLabel { color:#56625E; background:#F2F5F3; border:none; border-radius:7px; padding:8px 10px; font-size:13px; }"));

    auto *root = new QVBoxLayout(this);
    root->setContentsMargins(0, 0, 0, 0);
    root->setSpacing(0);
    root->addStretch(1);

    auto *shell = new QWidget(this);
    shell->setObjectName(QStringLiteral("qqAuthShell"));
    shell->setFixedWidth(520);
    auto *shellLayout = new QVBoxLayout(shell);
    shellLayout->setContentsMargins(35, 0, 35, 0);
    shellLayout->setSpacing(0);

    auto *logo = new QLabel(QStringLiteral("G"), shell);
    logo->setObjectName(QStringLiteral("authLogoMark"));
    logo->setAlignment(Qt::AlignCenter);
    logo->setFixedSize(72, 72);
    shellLayout->addWidget(logo, 0, Qt::AlignHCenter);
    shellLayout->addSpacing(72);

    m_tabs = new QTabWidget(shell);
    m_tabs->setObjectName(QStringLiteral("authTabs"));
    m_tabs->tabBar()->hide();
    m_tabs->setDocumentMode(true);
    m_tabs->setStyleSheet(QStringLiteral("QTabWidget::pane { border:none; background:#FFFFFF; }"));
    auto *loginTab = new QWidget(m_tabs);
    auto *passwordChangeTab = new QWidget(m_tabs);
    buildLoginTab(loginTab);
    buildPasswordChangeTab(passwordChangeTab);
    m_tabs->addTab(loginTab, QStringLiteral("登录"));
    m_tabs->addTab(passwordChangeTab, QStringLiteral("修改密码"));
    shellLayout->addWidget(m_tabs);

    m_statusLabel = new QLabel(QStringLiteral("认证状态: 待操作"), shell);
    m_statusLabel->setObjectName(QStringLiteral("authStatusLabel"));
    m_statusLabel->setAlignment(Qt::AlignCenter);
    m_statusLabel->setMinimumHeight(34);
    m_statusLabel->setWordWrap(true);
    shellLayout->addSpacing(18);
    shellLayout->addWidget(m_statusLabel);

    root->addWidget(shell, 0, Qt::AlignHCenter);
    root->addStretch(2);
}

void AuthPage::showLogin()
{
    if (m_tabs) {
        m_tabs->setCurrentIndex(0);
    }
    setStatus(QStringLiteral("认证状态: 登录页已就绪"), Severity::Info);
}

void AuthPage::showPasswordChange()
{
    if (m_tabs) {
        m_tabs->setCurrentIndex(1);
    }
    setStatus(QStringLiteral("认证状态: 修改密码页已就绪，学生初始密码为学号后 6 位"), Severity::Info);
}

void AuthPage::buildLoginTab(QWidget *tab)
{
    auto *layout = new QVBoxLayout(tab);
    layout->setContentsMargins(0, 0, 0, 0);
    layout->setSpacing(0);

    auto *studentIdRow = new QWidget(tab);
    studentIdRow->setObjectName(QStringLiteral("loginStudentIdRow"));
    studentIdRow->setFixedHeight(72);
    auto *studentIdLayout = new QHBoxLayout(studentIdRow);
    studentIdLayout->setContentsMargins(20, 0, 18, 0);
    studentIdLayout->setSpacing(16);
    auto *prefix = new QLabel(QStringLiteral("学号"), studentIdRow);
    prefix->setObjectName(QStringLiteral("loginStudentIdPrefix"));
    prefix->setFixedWidth(72);
    auto *separator = new QLabel(QStringLiteral("|"), studentIdRow);
    separator->setStyleSheet(QStringLiteral("color:#D8DFDC;font-size:22px;"));
    auto *account = new QLineEdit(studentIdRow);
    account->setObjectName(QStringLiteral("loginAccountInput"));
    account->setText(QStringLiteral("2026071801"));
    account->setPlaceholderText(QStringLiteral("请输入学号"));
    studentIdLayout->addWidget(prefix);
    studentIdLayout->addWidget(separator);
    studentIdLayout->addWidget(account, 1);
    layout->addWidget(studentIdRow);
    layout->addSpacing(18);

    auto *passwordRow = new QWidget(tab);
    passwordRow->setObjectName(QStringLiteral("loginPasswordRow"));
    passwordRow->setFixedHeight(72);
    auto *passwordLayout = new QHBoxLayout(passwordRow);
    passwordLayout->setContentsMargins(14, 0, 16, 0);
    passwordLayout->setSpacing(8);
    auto *password = new QLineEdit(passwordRow);
    password->setObjectName(QStringLiteral("loginPasswordInput"));
    password->setText(QStringLiteral("071801"));
    password->setPlaceholderText(QStringLiteral("请输入密码（初始为学号后 6 位）"));
    password->setEchoMode(QLineEdit::Password);
    auto *visibility = new QPushButton(QStringLiteral("⌁"), passwordRow);
    visibility->setObjectName(QStringLiteral("passwordVisibilityButton"));
    visibility->setFixedSize(44, 44);
    visibility->setStyleSheet(QStringLiteral("background:transparent;border:none;color:#6B7280;font-size:24px;"));
    passwordLayout->addWidget(password, 1);
    passwordLayout->addWidget(visibility);
    layout->addWidget(passwordRow);

    auto *endpoint = new QLineEdit(tab);
    endpoint->setObjectName(QStringLiteral("loginEndpointInput"));
    endpoint->setText(QStringLiteral("http://192.168.1.217:8877"));
    endpoint->hide();

    auto *roleHint = new QLabel(QStringLiteral("统一登录入口 · 登录成功后按账号角色显示教师、学生或开发者页面"), tab);
    roleHint->setObjectName(QStringLiteral("roleRoutingHint"));
    roleHint->setWordWrap(true);
    roleHint->setAlignment(Qt::AlignCenter);
    roleHint->setStyleSheet(QStringLiteral("color:#56625E;background:#F2F5F3;border:1px solid #D8DFDC;border-radius:7px;padding:8px 10px;font-size:13px;"));
    layout->addWidget(roleHint);

    layout->addSpacing(18);
    auto *submit = new QPushButton(QStringLiteral("登录"), tab);
    submit->setObjectName(QStringLiteral("loginSubmitButton"));
    submit->setMinimumSize(430, 64);
    submit->setCursor(Qt::PointingHandCursor);
    layout->addWidget(submit);
    layout->addSpacing(26);

    auto *bottom = new QHBoxLayout();
    bottom->setContentsMargins(0, 0, 0, 0);
    auto *remember = new QCheckBox(QStringLiteral("自动登录"), tab);
    remember->setObjectName(QStringLiteral("autoLoginCheckbox"));
    remember->setChecked(true);
    auto *forgot = new QPushButton(QStringLiteral("忘记密码"), tab);
    forgot->setObjectName(QStringLiteral("forgotPasswordButton"));
    forgot->setCursor(Qt::PointingHandCursor);
    auto *changePassword = new QPushButton(QStringLiteral("修改密码"), tab);
    changePassword->setObjectName(QStringLiteral("switchToPasswordChangeButton"));
    changePassword->setCursor(Qt::PointingHandCursor);
    bottom->addWidget(remember);
    bottom->addStretch();
    bottom->addWidget(forgot);
    bottom->addSpacing(14);
    bottom->addWidget(changePassword);
    layout->addLayout(bottom);

    connect(visibility, &QPushButton::clicked, this, [password]() {
        password->setEchoMode(password->echoMode() == QLineEdit::Password ? QLineEdit::Normal : QLineEdit::Password);
    });

    connect(submit, &QPushButton::clicked, this, [this, account, password, remember]() {
        if (!ctx().sessionClient) {
            setStatus(QStringLiteral("认证状态: SessionClient 未初始化"), Severity::Danger);
            return;
        }
        const QString user = account->text().trimmed().isEmpty() ? QStringLiteral("developer") : account->text().trimmed();
        const auto result = ctx().sessionClient->login(user, password->text(), remember->isChecked());
        if (!result.success) {
            setStatus(QStringLiteral("认证状态: 登录失败 / %1 / %2").arg(user, result.message), Severity::Danger);
            return;
        }
        setStatus(QStringLiteral("认证状态: 登录成功 / %1 / %2").arg(result.session.account, result.session.role),
                  result.session.requiresPasswordChange ? Severity::Warning : Severity::Success);
        emit authenticationSucceeded(result.session.account, result.session.role, result.session.landingPageId);
    });
    connect(forgot, &QPushButton::clicked, this, [this]() {
        showPasswordChange();
        setStatus(QStringLiteral("认证状态: 忘记密码请由教师或管理员重置初始密码"), Severity::Warning);
    });
    connect(changePassword, &QPushButton::clicked, this, &AuthPage::showPasswordChange);
}

void AuthPage::buildPasswordChangeTab(QWidget *tab)
{
    auto *layout = new QVBoxLayout(tab);
    layout->setContentsMargins(0, 0, 0, 0);
    layout->setSpacing(12);

    auto *title = new QLabel(QStringLiteral("修改登录密码"), tab);
    title->setAlignment(Qt::AlignCenter);
    title->setStyleSheet(QStringLiteral("color:#111111;font-size:24px;font-weight:900;"));
    layout->addWidget(title);
    layout->addSpacing(10);

    auto *form = new QFormLayout();
    form->setLabelAlignment(Qt::AlignRight);
    auto *studentId = new QLineEdit(tab);
    studentId->setObjectName(QStringLiteral("changePasswordStudentIdInput"));
    studentId->setText(QStringLiteral("2026071801"));
    studentId->setPlaceholderText(QStringLiteral("请输入学号"));
    auto *current = new QLineEdit(tab);
    current->setObjectName(QStringLiteral("changePasswordCurrentInput"));
    current->setEchoMode(QLineEdit::Password);
    current->setPlaceholderText(QStringLiteral("当前密码 / 初始为学号后 6 位"));
    auto *nextPassword = new QLineEdit(tab);
    nextPassword->setObjectName(QStringLiteral("changePasswordNewInput"));
    nextPassword->setEchoMode(QLineEdit::Password);
    nextPassword->setPlaceholderText(QStringLiteral("输入新密码"));
    auto *confirm = new QLineEdit(tab);
    confirm->setObjectName(QStringLiteral("changePasswordConfirmInput"));
    confirm->setEchoMode(QLineEdit::Password);
    confirm->setPlaceholderText(QStringLiteral("再次输入新密码"));

    form->addRow(QStringLiteral("学号"), studentId);
    form->addRow(QStringLiteral("当前密码"), current);
    form->addRow(QStringLiteral("新密码"), nextPassword);
    form->addRow(QStringLiteral("确认密码"), confirm);
    auto *fieldWrap = new QWidget(tab);
    fieldWrap->setObjectName(QStringLiteral("passwordChangeFieldRow"));
    auto *fieldLayout = new QVBoxLayout(fieldWrap);
    fieldLayout->setContentsMargins(16, 14, 16, 14);
    fieldLayout->addLayout(form);
    layout->addWidget(fieldWrap);
    auto *hint = new QLabel(QStringLiteral("学生账号默认为学号，初始密码为学号后 6 位；忘记密码请由教师或管理员重置。"), tab);
    hint->setObjectName(QStringLiteral("studentDefaultPasswordHint"));
    hint->setWordWrap(true);
    hint->setStyleSheet(QStringLiteral("color:#68736F;font-size:13px;"));
    layout->addWidget(hint);
    layout->addStretch();

    auto *actions = new QHBoxLayout();
    auto *submit = new QPushButton(QStringLiteral("确认修改"), tab);
    submit->setObjectName(QStringLiteral("changePasswordSubmitButton"));
    submit->setMinimumHeight(54);
    submit->setCursor(Qt::PointingHandCursor);
    auto *clear = UiFactory::button(QStringLiteral("清空"), QStringLiteral("ghost"), tab);
    auto *backToLogin = new QPushButton(QStringLiteral("返回登录"), tab);
    backToLogin->setObjectName(QStringLiteral("switchToLoginButton"));
    backToLogin->setCursor(Qt::PointingHandCursor);
    actions->addWidget(submit);
    actions->addWidget(clear);
    actions->addStretch();
    actions->addWidget(backToLogin);
    layout->addLayout(actions);

    connect(submit, &QPushButton::clicked, this, [this, studentId, current, nextPassword, confirm]() {
        if (!ctx().sessionClient) {
            setStatus(QStringLiteral("认证状态: SessionClient 未初始化"), Severity::Danger);
            return;
        }
        const QString account = studentId->text().trimmed();
        const auto result = ctx().sessionClient->changePassword(account,
                                                                current->text(),
                                                                nextPassword->text(),
                                                                confirm->text());
        if (!result.success) {
            setStatus(QStringLiteral("认证状态: 修改密码失败 / %1").arg(result.message), Severity::Danger);
            return;
        }
        setStatus(QStringLiteral("认证状态: 修改密码成功 / %1").arg(account), Severity::Success);
    });
    connect(clear, &QPushButton::clicked, this, [this, studentId, current, nextPassword, confirm]() {
        studentId->setText(QStringLiteral("2026071801"));
        current->clear();
        nextPassword->clear();
        confirm->clear();
        setStatus(QStringLiteral("认证状态: 修改密码表单已清空"), Severity::Info);
    });
    connect(backToLogin, &QPushButton::clicked, this, &AuthPage::showLogin);
}

void AuthPage::setStatus(const QString &text, Severity severity)
{
    if (!m_statusLabel) {
        return;
    }
    const QString color = severity == Severity::Success ? QStringLiteral("#188F5B") :
                          severity == Severity::Warning ? QStringLiteral("#B87503") :
                          severity == Severity::Danger ? QStringLiteral("#C83A3A") : QStringLiteral("#5B667A");
    const QString background = severity == Severity::Success ? QStringLiteral("#E8F6EF") :
                               severity == Severity::Warning ? QStringLiteral("#FFF3D8") :
                               severity == Severity::Danger ? QStringLiteral("#FDECEC") : QStringLiteral("#EEF2F7");
    m_statusLabel->setText(text);
    m_statusLabel->setStyleSheet(QStringLiteral("QLabel { color:%1; background:%2; border:1px solid %1; border-radius:4px; padding:4px 8px; font-weight:600; }")
                                     .arg(color, background));
}
