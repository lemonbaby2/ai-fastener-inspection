#ifndef UIFACTORY_H
#define UIFACTORY_H

#include <QStringList>
#include <QVector>

#include "state/appmodels.h"

class QLabel;
class QGroupBox;
class QPushButton;
class QTableWidget;
class QWidget;

namespace UiFactory {

QString globalStyleSheet();
QLabel *pageTitle(const QString &title, const QString &subtitle, QWidget *parent = nullptr);
QLabel *mutedLabel(const QString &text, QWidget *parent = nullptr);
QLabel *statusPill(const QString &text, Severity severity, QWidget *parent = nullptr);
QGroupBox *panel(const QString &title, QWidget *parent = nullptr);
QPushButton *button(const QString &text, const QString &variant, QWidget *parent = nullptr);
QTableWidget *table(const QStringList &headers, QWidget *parent = nullptr);
void setRows(QTableWidget *table, const QVector<QStringList> &rows);
QWidget *metricTile(const QString &title, const QString &value, const QString &subtitle, Severity severity, QWidget *parent = nullptr);
QWidget *keyValueRow(const QString &key, const QString &value, QWidget *parent = nullptr);

}

#endif
