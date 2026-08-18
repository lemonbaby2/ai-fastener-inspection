#ifndef CLASSESPAGE_H
#define CLASSESPAGE_H

#include "pages/basepage.h"

class QTableWidget;

class ClassesPage : public BasePage {
public:
    explicit ClassesPage(const PageContext &context, QWidget *parent = nullptr);

public slots:
    void mount() override;

private:
    void refresh();

    QTableWidget *m_courseTable = nullptr;
    QTableWidget *m_userTable = nullptr;
    QTableWidget *m_inviteTable = nullptr;
};

#endif
