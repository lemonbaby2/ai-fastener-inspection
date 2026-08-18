#ifndef USERSPAGE_H
#define USERSPAGE_H

#include "pages/basepage.h"

class QTableWidget;

class UsersPage : public BasePage {
public:
    explicit UsersPage(const PageContext &context, QWidget *parent = nullptr);

public slots:
    void mount() override;

private:
    void refresh();

    QTableWidget *m_userTable = nullptr;
    QTableWidget *m_sessionTable = nullptr;
};

#endif
