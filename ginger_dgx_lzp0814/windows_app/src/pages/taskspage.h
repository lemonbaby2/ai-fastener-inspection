#ifndef TASKSPAGE_H
#define TASKSPAGE_H

#include "pages/basepage.h"
#include "services/teachingrepository.h"

class QTableWidget;

class TasksPage : public BasePage {
public:
    explicit TasksPage(const PageContext &context, QWidget *parent = nullptr);

public slots:
    void mount() override;

private:
    void refresh();

    QTableWidget *m_taskTable = nullptr;
    QTableWidget *m_grantTable = nullptr;
    QTableWidget *m_materialTable = nullptr;
    QTableWidget *m_submissionTable = nullptr;
    QTableWidget *m_pptTable = nullptr;
    TeachingRepository m_repository;
};

#endif
