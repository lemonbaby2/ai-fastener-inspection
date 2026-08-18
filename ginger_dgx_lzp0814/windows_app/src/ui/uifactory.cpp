#include "uifactory.h"

#include <QFrame>
#include <QGroupBox>
#include <QHeaderView>
#include <QLabel>
#include <QPushButton>
#include <QTableWidget>
#include <QVBoxLayout>
#include <QHBoxLayout>

namespace {

QString severityColor(Severity severity)
{
    switch (severity) {
    case Severity::Info:
        return QStringLiteral("#5B667A");
    case Severity::Success:
        return QStringLiteral("#188F5B");
    case Severity::Warning:
        return QStringLiteral("#B87503");
    case Severity::Danger:
        return QStringLiteral("#C83A3A");
    }
    return QStringLiteral("#5B667A");
}

QString severityBackground(Severity severity)
{
    switch (severity) {
    case Severity::Info:
        return QStringLiteral("#EEF2F7");
    case Severity::Success:
        return QStringLiteral("#E8F6EF");
    case Severity::Warning:
        return QStringLiteral("#FFF3D8");
    case Severity::Danger:
        return QStringLiteral("#FDECEC");
    }
    return QStringLiteral("#EEF2F7");
}

} // namespace

namespace UiFactory {

QString globalStyleSheet()
{
    return QStringLiteral(
        "QMainWindow, QWidget { font-family: 'Microsoft YaHei UI', 'Microsoft YaHei', 'Noto Sans CJK SC', sans-serif; font-size: 13px; }"
        "QWidget { color: #18221F; letter-spacing: 0; }"
        "QWidget#appRoot { background: #F5F7F8; }"
        "QWidget#sideBar { background: #FFFFFF; border-right: 1px solid #D8DFDC; }"
        "QWidget#topBar { background: #FFFFFF; border-bottom: 2px solid #35A789; }"
        "QLabel#brandMark { color: #12725F; border: 1px solid #8CCBB8; font-size: 20px; font-weight: 800; }"
        "QLabel#brandText { color: #17201D; font-size: 17px; font-weight: 800; }"
        "QLabel#brandSub { color: #68736F; font-size: 10px; font-weight: 600; }"
        "QLabel#navSectionLabel { color:#56625E; font-size:10px; font-weight:700; padding:12px 12px 3px 12px; }"
        "QPushButton#navButton { color: #44534E; background: transparent; border: none; border-radius:6px; text-align: left; padding: 0 14px; min-height: 44px; font-size: 13px; }"
        "QPushButton#navButton:hover { color: #12725F; background: #EAF7F2; }"
        "QPushButton#navButton:checked { color: #12725F; background: #E4F2EE; border-left: 4px solid #35A789; padding-left: 12px; font-weight: 700; }"
        "QLabel#topStatusPill { color:#44534E; background:#FFFFFF; border:1px solid #D8DFDC; border-radius:5px; padding:4px 9px; font-weight:700; }"
        "QLabel#sideMeta { color: #44534E; background: #F2F5F3; border: 1px solid #D8DFDC; border-radius: 4px; padding: 8px; font-size: 11px; }"
        "QGroupBox { background: #FFFFFF; border: 1px solid #D9E2DE; border-radius: 8px; margin-top: 24px; padding-top: 10px; font-weight: 700; color: #17201D; }"
        "QGroupBox::title { subcontrol-origin: margin; subcontrol-position: top left; left: 14px; top: 2px; padding: 0 4px; background: transparent; color: #56625E; font-size: 12px; letter-spacing: 0; }"
        "QTableWidget { background: #FFFFFF; border: 1px solid #D8DFDC; border-radius: 4px; gridline-color: #E7EDEB; selection-background-color: #E4F2EE; selection-color: #17201D; alternate-background-color: #F7F9F8; font-size: 12px; }"
        "QTableWidget::item { padding: 5px 7px; min-height: 24px; }"
        "QHeaderView::section { background: #F3F6F5; color: #68736F; border: none; border-bottom: 1px solid #D8DFDC; padding: 8px 9px; font-weight: 700; font-size: 11px; }"
        "QLineEdit, QTextEdit, QPlainTextEdit, QComboBox, QSpinBox, QDoubleSpinBox { background: #FFFFFF; border: 1px solid #D8DFDC; border-radius: 6px; padding: 8px 10px; color: #17201D; selection-background-color: #E4F2EE; }"
        "QLineEdit:focus, QTextEdit:focus, QPlainTextEdit:focus, QComboBox:focus, QSpinBox:focus, QDoubleSpinBox:focus { border-color: #2B9D82; }"
        "QCheckBox { color: #17201D; spacing: 8px; }"
        "QSlider::groove:horizontal { height: 5px; background: #D8DFDC; border-radius: 2px; }"
        "QSlider::handle:horizontal { width: 16px; margin: -6px 0; background: #12725F; border: 2px solid #FFFFFF; border-radius: 8px; }"
        "QTabWidget::pane { border: 1px solid #D8DFDC; background: #FFFFFF; border-radius: 6px; }"
        "QTabBar::tab { min-height: 34px; padding: 0 14px; color: #68736F; background: #F7F9F8; border: 1px solid #D8DFDC; border-bottom: none; }"
        "QTabBar::tab:selected { color: #12725F; background: #FFFFFF; font-weight: 700; }"
        "QSplitter::handle { background:#E1E7E5; width:6px; height:6px; margin:2px; }"
        "QSplitter::handle:hover { background:#9ABCB1; }"
        "QScrollArea { border: none; background: transparent; }"
        "QScrollBar:vertical { background:#EDF1EF; width:10px; margin:0; border:none; }"
        "QScrollBar::handle:vertical { background:#A8B7B1; min-height:30px; border-radius:4px; }"
        "QScrollBar::handle:vertical:hover { background:#6F837B; }"
        "QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical { height:0; }"
        "QScrollBar:horizontal { background:#EDF1EF; height:10px; margin:0; border:none; }"
        "QScrollBar::handle:horizontal { background:#A8B7B1; min-width:30px; border-radius:4px; }"
        "QScrollBar::handle:horizontal:hover { background:#6F837B; }"
        "QScrollBar::add-line:horizontal, QScrollBar::sub-line:horizontal { width:0; }"
        "QDialog, QMessageBox { background-color: #FFFFFF; }"
        "QDialog QLabel, QMessageBox QLabel { color: #17201D; background: transparent; }"
        "QMessageBox QPushButton, QDialog QPushButton { background: #FFFFFF; color: #17201D; border: 1px solid #D8DFDC; border-radius: 6px; padding: 6px 16px; min-width: 64px; font-weight: 600; }"
        "QMessageBox QPushButton:hover, QDialog QPushButton:hover { background: #EAF7F2; border-color: #8CCBB8; color: #12725F; }"
        "QMessageBox QPushButton:default { background: #12725F; color: #FFFFFF; border-color: #12725F; }");
}

QLabel *pageTitle(const QString &title, const QString &subtitle, QWidget *parent)
{
    auto *label = new QLabel(QStringLiteral("<div style='font-size:22px;font-weight:800;color:#17201D;'>%1</div>"
                                            "<div style='font-size:12px;color:#68736F;margin-top:2px;'>%2</div>")
                                 .arg(title.toHtmlEscaped(), subtitle.toHtmlEscaped()), parent);
    label->setTextFormat(Qt::RichText);
    label->setMinimumHeight(52);
    return label;
}

QLabel *mutedLabel(const QString &text, QWidget *parent)
{
    auto *label = new QLabel(text, parent);
    label->setStyleSheet(QStringLiteral("color: #68736F; font-size: 12px;"));
    label->setWordWrap(true);
    return label;
}

QLabel *statusPill(const QString &text, Severity severity, QWidget *parent)
{
    auto *label = new QLabel(text, parent);
    label->setAlignment(Qt::AlignCenter);
    label->setStyleSheet(QStringLiteral("QLabel { color: %1; background: %2; border: 1px solid %1; border-radius: 4px; padding: 4px 8px; font-weight: 600; }")
                             .arg(severityColor(severity), severityBackground(severity)));
    return label;
}

QGroupBox *panel(const QString &title, QWidget *parent)
{
    auto *box = new QGroupBox(title, parent);
    box->setContentsMargins(0, 0, 0, 0);
    return box;
}

QPushButton *button(const QString &text, const QString &variant, QWidget *parent)
{
    auto *btn = new QPushButton(text, parent);
    btn->setCursor(Qt::PointingHandCursor);
    btn->setMinimumHeight(34);

    QString background = QStringLiteral("#FFFFFF");
    QString foreground = QStringLiteral("#17201D");
    QString border = QStringLiteral("#D8DFDC");
    QString hover = QStringLiteral("#F7F9F8");

    if (variant == QStringLiteral("primary")) {
        background = QStringLiteral("#12725F");
        foreground = QStringLiteral("#FFFFFF");
        border = QStringLiteral("#12725F");
        hover = QStringLiteral("#1D8A73");
    } else if (variant == QStringLiteral("danger")) {
        background = QStringLiteral("#B32632");
        foreground = QStringLiteral("#FFFFFF");
        border = QStringLiteral("#B32632");
        hover = QStringLiteral("#961D27");
    } else if (variant == QStringLiteral("warning")) {
        background = QStringLiteral("#C46A0A");
        foreground = QStringLiteral("#FFFFFF");
        border = QStringLiteral("#C46A0A");
        hover = QStringLiteral("#A35605");
    } else if (variant == QStringLiteral("ghost")) {
        background = QStringLiteral("#FFFFFF");
        foreground = QStringLiteral("#56625E");
        border = QStringLiteral("#D8DFDC");
        hover = QStringLiteral("#EDF1EF");
    }

    btn->setStyleSheet(QStringLiteral(
        "QPushButton { background: %1; color: %2; border: 1px solid %3; border-radius: 5px; padding: 7px 12px; font-weight: 700; }"
        "QPushButton:hover { background: %4; }"
        "QPushButton:disabled { background: #E5E7EB; color: #9CA3AF; border-color: #D1D5DB; }")
                           .arg(background, foreground, border, hover));
    return btn;
}

QTableWidget *table(const QStringList &headers, QWidget *parent)
{
    auto *table = new QTableWidget(parent);
    table->setColumnCount(headers.size());
    table->setHorizontalHeaderLabels(headers);
    table->verticalHeader()->setVisible(false);
    table->setEditTriggers(QAbstractItemView::NoEditTriggers);
    table->setSelectionBehavior(QAbstractItemView::SelectRows);
    table->setSelectionMode(QAbstractItemView::SingleSelection);
    table->horizontalHeader()->setStretchLastSection(true);
    table->horizontalHeader()->setSectionResizeMode(QHeaderView::Stretch);
    table->setAlternatingRowColors(true);
    table->setShowGrid(false);
    return table;
}

void setRows(QTableWidget *table, const QVector<QStringList> &rows)
{
    table->setRowCount(rows.size());
    for (int row = 0; row < rows.size(); ++row) {
        const auto &values = rows[row];
        for (int column = 0; column < table->columnCount(); ++column) {
            const QString value = column < values.size() ? values[column] : QString();
            auto *item = new QTableWidgetItem(value);
            item->setTextAlignment(Qt::AlignVCenter | Qt::AlignLeft);
            table->setItem(row, column, item);
        }
    }
}

QWidget *metricTile(const QString &title, const QString &value, const QString &subtitle, Severity severity, QWidget *parent)
{
    auto *frame = new QFrame(parent);
    frame->setObjectName(QStringLiteral("metricTile"));
    frame->setStyleSheet(QStringLiteral("QFrame#metricTile { background: #FFFFFF; border: 1px solid #D8DFDC; border-radius: 6px; }"));
    auto *layout = new QVBoxLayout(frame);
    layout->setContentsMargins(14, 12, 14, 12);
    layout->setSpacing(4);

    auto *titleLabel = mutedLabel(title, frame);
    auto *valueLabel = new QLabel(value, frame);
    valueLabel->setStyleSheet(QStringLiteral("color: %1; font-size: 22px; font-weight: 800;").arg(severityColor(severity)));
    auto *subLabel = mutedLabel(subtitle, frame);

    layout->addWidget(titleLabel);
    layout->addWidget(valueLabel);
    layout->addWidget(subLabel);
    return frame;
}

QWidget *keyValueRow(const QString &key, const QString &value, QWidget *parent)
{
    auto *row = new QWidget(parent);
    auto *layout = new QHBoxLayout(row);
    layout->setContentsMargins(0, 0, 0, 0);
    layout->setSpacing(8);

    auto *keyLabel = mutedLabel(key, row);
    auto *valueLabel = new QLabel(value, row);
    valueLabel->setAlignment(Qt::AlignRight | Qt::AlignVCenter);
    valueLabel->setStyleSheet(QStringLiteral("color: #17201D; font-weight: 700;"));

    layout->addWidget(keyLabel);
    layout->addStretch();
    layout->addWidget(valueLabel);
    return row;
}

} // namespace UiFactory
