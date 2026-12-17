#include "logger.h"
#include "crashhandler.h"

#include <QDateTime>
#include <QDir>
#include <QFile>
#include <QFileInfo>
#include <QMutex>
#include <QMutexLocker>
#include <QSysInfo>
#include <QtGlobal>

#include <cstdio>

#ifndef OCTAVE_VERSION
#define OCTAVE_VERSION "unknown"
#endif

namespace {

// Same limits as octave.log in backend/logging_config.py
constexpr qint64 MAX_FILE_SIZE = 5 * 1024 * 1024;
constexpr int BACKUP_COUNT = 3;

class RotatingFile
{
public:
    explicit RotatingFile(const QString &path) : m_path(path) { open(); }

    bool isOpen() const { return m_file.isOpen(); }

    void write(const QByteArray &line)
    {
        QMutexLocker lock(&m_mutex);
        if (m_size > 0 && m_size + line.size() > MAX_FILE_SIZE)
            rotate();
        // Unbuffered: the line is with the OS at once and survives a crash
        if (m_file.isOpen())
            m_size += qMax<qint64>(0, m_file.write(line));
    }

private:
    void open()
    {
        m_file.setFileName(m_path);
        m_file.open(QIODevice::WriteOnly | QIODevice::Append | QIODevice::Unbuffered);
        m_size = m_file.size();
    }

    QString backup(int n) const { return m_path + QLatin1Char('.') + QString::number(n); }

    void rotate()
    {
        m_file.close();
        QFile::remove(backup(BACKUP_COUNT));
        for (int n = BACKUP_COUNT - 1; n >= 1; --n)
            QFile::rename(backup(n), backup(n + 1));
        const bool moved = QFile::rename(m_path, backup(1));
        open();
        // If another process holds the file, go on in it and retry after the
        // next 5 MB rather than on every single message
        if (!moved) m_size = 0;
    }

    QString m_path;
    QFile m_file;
    QMutex m_mutex;
    qint64 m_size = 0;
};

// Never deleted: static destructors may still log while the app shuts down
RotatingFile *g_file = nullptr;
QtMessageHandler g_previousHandler = nullptr;

const char *levelName(QtMsgType type)
{
    switch (type) {
    case QtDebugMsg:    return "DEBUG  ";
    case QtInfoMsg:     return "INFO   ";
    case QtWarningMsg:  return "WARNING";
    case QtCriticalMsg: return "ERROR  ";
    case QtFatalMsg:    return "FATAL  ";
    }
    return "UNKNOWN";
}

// Same columns as the Python file format:
// time | level | category | file:line | function | message
QByteArray formatLine(QtMsgType type, const QMessageLogContext &context, const QString &message)
{
    QByteArray line = QDateTime::currentDateTime()
                          .toString(QStringLiteral("yyyy-MM-dd HH:mm:ss.zzz")).toLatin1();
    line += " | ";
    line += levelName(type);
    line += " | ";
    line += context.category ? context.category : "default";
    // Release builds carry no source location for C++ messages, QML always does
    if (context.file) {
        const QByteArray file(context.file);
        line += " | " + file.mid(file.lastIndexOf('/') + 1) + ':' + QByteArray::number(context.line);
    }
    if (context.function) {
        line += " | ";
        line += context.function;
    }
    line += " | " + message.toUtf8() + '\n';
    return line;
}

void handleMessage(QtMsgType type, const QMessageLogContext &context, const QString &message)
{
    // Writing the file can itself make Qt log; that must not recurse or deadlock
    thread_local bool writing = false;
    if (!writing) {
        writing = true;
        g_file->write(formatLine(type, context, message));
        writing = false;
    }
    if (g_previousHandler)
        g_previousHandler(type, context, message);
}

} // namespace

void Logger::install(const QString &logDir)
{
    if (g_file) return;

    const QDir dir(logDir);
    dir.mkpath(QStringLiteral("."));
    auto *file = new RotatingFile(dir.filePath(QStringLiteral("octave-cpp.log")));
    if (!file->isOpen()) {
        delete file;
        std::fprintf(stderr, "Cannot write logs to %s\n", qPrintable(logDir));
        return;
    }

    g_file = file;
    g_previousHandler = qInstallMessageHandler(handleMessage);

    const QString crashLog = dir.filePath(QStringLiteral("octave-crash.log"));
    if (!CrashHandler::install(QFileInfo(crashLog).filesystemAbsoluteFilePath(), OCTAVE_VERSION))
        qWarning("Crash handler not installed: cannot write %s", qPrintable(crashLog));

    qInfo("coscar-OS %s started (Qt %s, %s, %s)", OCTAVE_VERSION, qVersion(),
          qPrintable(QSysInfo::prettyProductName()),
          qPrintable(QSysInfo::currentCpuArchitecture()));
}
