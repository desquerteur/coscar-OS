#include "diagnosticsmanager.h"

#include <QClipboard>
#include <QDateTime>
#include <QDesktopServices>
#include <QDir>
#include <QFile>
#include <QFileInfo>
#include <QGuiApplication>
#include <QLoggingCategory>
#include <QSysInfo>
#include <QUrl>
#include <QVariantMap>
#include <QtGlobal>

#include <algorithm>

#ifdef Q_OS_ANDROID
#include <QJniObject>
#endif

#ifndef OCTAVE_VERSION
#define OCTAVE_VERSION "unknown"
#endif

Q_LOGGING_CATEGORY(diagnosticsLog, "octave.diagnostics")

namespace {

constexpr int MAX_LINES = 1000;
// Enough for the asked-for lines in all but pathological logs, without
// reading a whole 5 MB file for a 100-line preview
constexpr qint64 BYTES_PER_LINE_GUESS = 512;

int clampCount(int count) { return qBound(1, count, MAX_LINES); }

// The last `count` lines of one file, oldest first
QStringList tailOfFile(const QString &path, int count)
{
    QFile file(path);
    if (!file.open(QIODevice::ReadOnly))
        return {};

    const qint64 size = file.size();
    const qint64 want = qMin(size, count * BYTES_PER_LINE_GUESS + 4096);
    file.seek(size - want);
    QStringList lines = QString::fromUtf8(file.read(want)).split(QLatin1Char('\n'));
    // A chunk from the middle of the file starts inside a line
    if (want < size && !lines.isEmpty())
        lines.removeFirst();
    while (!lines.isEmpty() && lines.last().isEmpty())
        lines.removeLast();
    for (QString &line : lines) {
        if (line.endsWith(QLatin1Char('\r')))
            line.chop(1);
    }
    if (lines.size() > count)
        lines = lines.mid(lines.size() - count);
    return lines;
}

#ifdef Q_OS_ANDROID
QString buildField(const char *name)
{
    return QJniObject::getStaticObjectField<jstring>("android/os/Build", name).toString();
}
#endif

} // namespace

DiagnosticsManager::DiagnosticsManager(const QString &logDir, QObject *parent)
    : QObject(parent)
    , m_logDir(QDir::cleanPath(logDir))
{
}

QString DiagnosticsManager::appVersion() const { return QStringLiteral(OCTAVE_VERSION); }

QString DiagnosticsManager::backendName() const { return QStringLiteral("C++"); }

bool DiagnosticsManager::canShareLogs() const
{
#ifdef Q_OS_ANDROID
    return true;
#else
    return false;
#endif
}

QString DiagnosticsManager::mainLogName() { return QStringLiteral("octave-cpp.log"); }

QStringList DiagnosticsManager::tailLines(const QString &dir, const QString &fileName, int count)
{
    count = clampCount(count);
    const QString base = QDir(dir).filePath(fileName);
    QStringList lines;
    // The current file first, then the backups from newest (.1) to oldest
    for (int n = 0; lines.size() < count; ++n) {
        const QString path = n == 0 ? base : base + QLatin1Char('.') + QString::number(n);
        if (!QFileInfo::exists(path))
            break;
        lines = tailOfFile(path, count - lines.size()) + lines;
    }
    return lines;
}

QString DiagnosticsManager::deviceInfo() const
{
    QStringList info;
    info << QStringLiteral("coscar-OS %1 (%2 backend)").arg(appVersion(), backendName());
    info << QStringLiteral("Qt %1").arg(QString::fromLatin1(qVersion()));
    info << QStringLiteral("OS: %1 (%2 %3)")
                .arg(QSysInfo::prettyProductName(), QSysInfo::kernelType(), QSysInfo::kernelVersion());
    info << QStringLiteral("CPU: %1").arg(QSysInfo::currentCpuArchitecture());
#ifdef Q_OS_ANDROID
    info << QStringLiteral("Device: %1 %2").arg(buildField("MANUFACTURER"), buildField("MODEL"));
#endif
    info << QStringLiteral("Log folder: %1").arg(QDir::toNativeSeparators(m_logDir));
    info << QStringLiteral("Report time: %1")
                .arg(QDateTime::currentDateTime().toString(Qt::ISODate));
    return info.join(QLatin1Char('\n'));
}

QString DiagnosticsManager::recentLogLines(int count) const
{
    return tailLines(m_logDir, mainLogName(), count).join(QLatin1Char('\n'));
}

QVariantList DiagnosticsManager::logFiles() const
{
    QFileInfoList files = QDir(m_logDir).entryInfoList(
        {QStringLiteral("octave*.log"), QStringLiteral("octave*.log.*")}, QDir::Files);
    std::sort(files.begin(), files.end(), [](const QFileInfo &a, const QFileInfo &b) {
        return a.lastModified() > b.lastModified();
    });

    QVariantList result;
    for (const QFileInfo &file : files) {
        result.append(QVariantMap{
            {QStringLiteral("name"), file.fileName()},
            {QStringLiteral("size"), file.size()},
            {QStringLiteral("modified"), file.lastModified().toString(Qt::ISODate)},
        });
    }
    return result;
}

QString DiagnosticsManager::reportText(int count) const
{
    const QStringList lines = tailLines(m_logDir, mainLogName(), count);
    return deviceInfo()
           + QStringLiteral("\n\n--- last %1 lines of %2 ---\n").arg(lines.size()).arg(mainLogName())
           + lines.join(QLatin1Char('\n')) + QLatin1Char('\n');
}

bool DiagnosticsManager::copyReport(int count) const
{
    QClipboard *clipboard = QGuiApplication::clipboard();
    if (!clipboard)
        return false;
    clipboard->setText(reportText(count));
    qCInfo(diagnosticsLog) << "Copied a diagnostics report to the clipboard";
    return true;
}

bool DiagnosticsManager::openLogFolder() const
{
#ifdef Q_OS_ANDROID
    // App-private storage: no file manager can open it, use shareLogs()
    return false;
#else
    QDir().mkpath(m_logDir);
    const bool ok = QDesktopServices::openUrl(QUrl::fromLocalFile(m_logDir));
    if (!ok)
        qCWarning(diagnosticsLog) << "Cannot open the log folder" << m_logDir;
    return ok;
#endif
}

bool DiagnosticsManager::shareLogs() const { return startShare(false); }

bool DiagnosticsManager::emailLogs() const { return startShare(true); }

QString DiagnosticsManager::reportSubject() const
{
    return QStringLiteral("coscar-OS bug report — %1")
        .arg(QDate::currentDate().toString(Qt::ISODate));
}

bool DiagnosticsManager::startShare(bool emailOnly) const
{
#ifdef Q_OS_ANDROID
    QJniObject activity = QJniObject::callStaticObjectMethod(
        "org/qtproject/qt/android/QtNative", "activity", "()Landroid/app/Activity;");
    if (!activity.isValid()) {
        qCWarning(diagnosticsLog) << "Cannot share logs: no Android activity";
        return false;
    }
    // Zipping runs on a Java worker thread; failures show as a toast and in logcat
    const jboolean started = QJniObject::callStaticMethod<jboolean>(
        "org/octave/app/OctaveDiagnosticsBridge", "shareLogs",
        "(Landroid/app/Activity;Ljava/lang/String;Ljava/lang/String;Ljava/lang/String;Z)Z",
        activity.object<jobject>(),
        QJniObject::fromString(m_logDir).object<jstring>(),
        QJniObject::fromString(reportSubject()).object<jstring>(),
        QJniObject::fromString(deviceInfo()).object<jstring>(),
        jboolean(emailOnly));
    qCInfo(diagnosticsLog) << (emailOnly ? "Emailing logs" : "Sharing logs")
                           << (started ? "started" : "failed to start");
    return started;
#else
    Q_UNUSED(emailOnly)
    return false;
#endif
}
