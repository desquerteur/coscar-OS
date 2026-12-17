#ifndef LOGGER_H
#define LOGGER_H

#include <QString>

// Persistent logging for the C++ backend (peer of backend/logging_config.py).
//
// Every qDebug/qCDebug/qWarning/... call and every QML console.* call is written
// to <app data>/logs/octave-cpp.log and still reaches the console. The file has
// its own name because the Python backend may keep octave.log open.
namespace Logger {

// Installs the Qt message handler and the crash handler. Call this before
// QGuiApplication is constructed, so that start-up problems are recorded too.
void install(const QString &logDir);

} // namespace Logger

#endif // LOGGER_H
