#ifndef DIAGNOSTICSMANAGER_H
#define DIAGNOSTICSMANAGER_H

#include <QObject>
#include <QString>
#include <QStringList>
#include <QVariantList>

// Lets the user read and hand over the app's own log files without a laptop
// (Settings > About > Diagnostics). Peer of backend/diagnostics_manager.py.
//
// On Android, shareLogs()/emailLogs() zip the log directory and open the system
// share sheet (org.octave.app.OctaveDiagnosticsBridge). On desktop the log
// folder is opened in the file manager instead.
class DiagnosticsManager : public QObject
{
    Q_OBJECT
    Q_PROPERTY(QString appVersion READ appVersion CONSTANT)
    Q_PROPERTY(QString backendName READ backendName CONSTANT)
    Q_PROPERTY(QString logDir READ logDir CONSTANT)
    Q_PROPERTY(bool canShareLogs READ canShareLogs CONSTANT)

public:
    explicit DiagnosticsManager(const QString &logDir, QObject *parent = nullptr);

    QString appVersion() const;
    QString backendName() const;
    QString logDir() const { return m_logDir; }
    bool canShareLogs() const;

    // The log the QML page shows: this backend's main log file
    static QString mainLogName();

    // The last `count` lines of `fileName` in `dir`, oldest first. Continues
    // into the rotated backups (.1, .2, ...) when the current file is short.
    static QStringList tailLines(const QString &dir, const QString &fileName, int count);

    Q_INVOKABLE QString deviceInfo() const;
    Q_INVOKABLE QString recentLogLines(int count = 100) const;
    // [{name, size, modified}] of every log file, newest first
    Q_INVOKABLE QVariantList logFiles() const;
    // Device info + the last `count` lines, as text for a bug report
    Q_INVOKABLE QString reportText(int count = 200) const;
    Q_INVOKABLE bool copyReport(int count = 200) const;
    Q_INVOKABLE bool openLogFolder() const;
    // Android only; false elsewhere
    Q_INVOKABLE bool shareLogs() const;
    Q_INVOKABLE bool emailLogs() const;

private:
    bool startShare(bool emailOnly) const;
    QString reportSubject() const;

    QString m_logDir;
};

#endif // DIAGNOSTICSMANAGER_H
