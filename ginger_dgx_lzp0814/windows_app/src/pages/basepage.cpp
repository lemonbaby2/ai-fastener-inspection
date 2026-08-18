#include "basepage.h"

#include <QLabel>

namespace {

QString pillColor(Severity severity)
{
    switch (severity) {
    case Severity::Info: return QStringLiteral("#475569");
    case Severity::Success: return QStringLiteral("#188F5B");
    case Severity::Warning: return QStringLiteral("#B87503");
    case Severity::Danger: return QStringLiteral("#C83A3A");
    }
    return QStringLiteral("#475569");
}

QString pillBackground(Severity severity)
{
    switch (severity) {
    case Severity::Info: return QStringLiteral("#EEF2F7");
    case Severity::Success: return QStringLiteral("#E8F6EF");
    case Severity::Warning: return QStringLiteral("#FFF3D8");
    case Severity::Danger: return QStringLiteral("#FDECEC");
    }
    return QStringLiteral("#EEF2F7");
}

} // namespace

BasePage::BasePage(QString pageId, QString title, const PageContext &context, QWidget *parent)
    : QWidget(parent)
    , m_pageId(std::move(pageId))
    , m_title(std::move(title))
    , m_context(context)
{
    setObjectName(m_pageId);
}

BasePage::~BasePage() = default;

QString BasePage::pageId() const
{
    return m_pageId;
}

QString BasePage::title() const
{
    return m_title;
}

bool BasePage::isMounted() const
{
    return m_mounted;
}

void BasePage::mount()
{
    m_mounted = true;
}

void BasePage::unmount()
{
    m_mounted = false;
}

PageContext BasePage::ctx() const
{
    return m_context;
}

void BasePage::setPill(QLabel *label, const QString &text, Severity severity)
{
    if (!label) {
        return;
    }
    label->setText(text);
    label->setStyleSheet(QStringLiteral(
        "QLabel { color: %1; background: %2; border: 1px solid %1; "
        "border-radius: 4px; padding: 4px 8px; font-weight: 600; }")
                             .arg(pillColor(severity), pillBackground(severity)));
}
