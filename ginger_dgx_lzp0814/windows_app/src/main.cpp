#include "appshell/mainwindow.h"

#include <QApplication>
#include <QFont>

int main(int argc, char *argv[])
{
    QApplication app(argc, argv);

    QApplication::setApplicationName(QStringLiteral("Ginger DGX Teaching Console"));
    QApplication::setOrganizationName(QStringLiteral("GingerDGX"));

    QFont defaultFont(QStringLiteral("WenQuanYi Micro Hei"));
    defaultFont.setStyleHint(QFont::SansSerif);
    QApplication::setFont(defaultFont);

    MainWindow window;
    window.show();

    return app.exec();
}
