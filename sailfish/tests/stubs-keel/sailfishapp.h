// Keel's SailfishApp, the declarations main.cpp uses: for check.sh on a machine without Keel.
#pragma once
#include <QGuiApplication>
#include <QQuickView>
#include <QUrl>

namespace SailfishApp {
QGuiApplication *application(int &argc, char **argv);
QQuickView *createView();
QUrl pathTo(const QString &filename);
}
