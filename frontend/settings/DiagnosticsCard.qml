import QtQuick 2.15
import QtQuick.Controls 2.15
import QtQuick.Layouts 1.15
import ".." as App

// Settings > About > Diagnostics: the latest log lines and a way to hand the
// logs over without a laptop. Backed by diagnosticsManager
// (src/managers/diagnosticsmanager.cpp, backend/diagnostics_manager.py).
Rectangle {
    // Local dp/dpMin wrappers — work around Qt Android singleton-function bug.
    function dp(size) { return Math.round(size * (App.Spacing.effectiveScale || 1.0)) }
    function dpMin(size, floor) { return Math.max(floor, Math.round(size * (App.Spacing.effectiveScale || 1.0))) }

    id: card

    readonly property bool available: typeof diagnosticsManager !== "undefined" && diagnosticsManager !== null
    readonly property int previewLines: 100
    property bool logVisible: false
    property string logText: ""
    property string fileSummary: ""
    property string statusText: ""

    function formatSize(bytes) {
        if (bytes >= 1024 * 1024) return (bytes / (1024 * 1024)).toFixed(1) + " MB"
        if (bytes >= 1024) return Math.round(bytes / 1024) + " KB"
        return bytes + " B"
    }

    function refresh() {
        if (!available) return
        logText = diagnosticsManager.recentLogLines(previewLines) || "The log is empty."
        var files = diagnosticsManager.logFiles()
        var parts = []
        for (var i = 0; i < files.length; i++)
            parts.push(files[i].name + " " + formatSize(files[i].size))
        fileSummary = parts.length > 0 ? parts.join("  ·  ") : "No log files yet."
    }

    function showStatus(text) {
        statusText = text
        statusTimer.restart()
    }

    visible: available
    Layout.fillWidth: true
    Layout.preferredHeight: visible ? diagColumn.implicitHeight + App.Spacing.overallSpacing * 2 : 0
    color: Qt.rgba(App.Style.hoverColor.r, App.Style.hoverColor.g, App.Style.hoverColor.b, 0.3)
    radius: App.Spacing.overallRadius

    Timer {
        id: statusTimer
        interval: 4000
        onTriggered: card.statusText = ""
    }

    ColumnLayout {
        id: diagColumn
        anchors.fill: parent
        anchors.margins: App.Spacing.overallSpacing
        spacing: App.Spacing.overallSpacing * 0.5

        RowLayout {
            Layout.fillWidth: true
            spacing: App.Spacing.overallSpacing

            Text {
                text: "Diagnostics"
                color: App.Style.accent
                font.pixelSize: App.Spacing.overallText * 0.9
                font.family: App.Style.fontFamily
                font.bold: true
            }

            Text {
                text: card.available
                      ? "coscar-OS " + diagnosticsManager.appVersion + " · " + diagnosticsManager.backendName + " backend"
                      : ""
                color: App.Style.secondaryTextColor
                font.pixelSize: App.Spacing.overallText * 0.75
                font.family: App.Style.fontFamily
                elide: Text.ElideRight
                Layout.fillWidth: true
            }
        }

        Text {
            text: card.available && diagnosticsManager.canShareLogs
                  ? "Send the log files from this device, e.g. to yourself by email, to report a problem."
                  : "Copy a short report or open the folder with all log files to report a problem."
            color: App.Style.secondaryTextColor
            font.pixelSize: App.Spacing.overallText * 0.75
            font.family: App.Style.fontFamily
            wrapMode: Text.WordWrap
            Layout.fillWidth: true
        }

        RowLayout {
            Layout.fillWidth: true
            spacing: App.Spacing.overallSpacing * 0.5

            SettingsButton {
                text: card.logVisible ? "Hide Log" : "Show Log"
                height: dp(30)
                onClicked: {
                    card.logVisible = !card.logVisible
                    if (card.logVisible) card.refresh()
                }
            }

            SettingsButton {
                text: "Copy Report"
                height: dp(30)
                onClicked: card.showStatus(diagnosticsManager.copyReport(200)
                                           ? "Report with the last 200 log lines copied."
                                           : "Cannot reach the clipboard.")
            }

            SettingsButton {
                text: "Share Logs"
                height: dp(30)
                visible: card.available && diagnosticsManager.canShareLogs
                onClicked: card.showStatus(diagnosticsManager.shareLogs()
                                           ? "Bundling the logs…" : "Cannot share the logs.")
            }

            SettingsButton {
                text: "Email Logs"
                height: dp(30)
                visible: card.available && diagnosticsManager.canShareLogs
                onClicked: card.showStatus(diagnosticsManager.emailLogs()
                                           ? "Bundling the logs…" : "Cannot email the logs.")
            }

            SettingsButton {
                text: "Open Log Folder"
                height: dp(30)
                visible: card.available && !diagnosticsManager.canShareLogs
                onClicked: {
                    if (!diagnosticsManager.openLogFolder())
                        card.showStatus("Cannot open " + diagnosticsManager.logDir)
                }
            }

            Item { Layout.fillWidth: true }
        }

        Text {
            text: card.statusText
            visible: text !== ""
            color: App.Style.primaryTextColor
            font.pixelSize: App.Spacing.overallText * 0.8
            font.family: App.Style.fontFamily
            wrapMode: Text.WordWrap
            Layout.fillWidth: true
        }

        // ─── Log preview ───
        ColumnLayout {
            Layout.fillWidth: true
            spacing: App.Spacing.overallSpacing * 0.5
            visible: card.logVisible

            RowLayout {
                Layout.fillWidth: true
                spacing: App.Spacing.overallSpacing

                Text {
                    text: card.fileSummary
                    color: App.Style.secondaryTextColor
                    font.pixelSize: App.Spacing.overallText * 0.7
                    font.family: App.Style.fontFamily
                    wrapMode: Text.WordWrap
                    Layout.fillWidth: true
                }

                SettingsButton {
                    text: "Refresh"
                    height: dp(26)
                    onClicked: card.refresh()
                }
            }

            Rectangle {
                Layout.fillWidth: true
                Layout.preferredHeight: dp(260)
                color: Qt.rgba(0, 0, 0, 0.35)
                radius: App.Spacing.overallRadius * 0.5
                clip: true

                Flickable {
                    id: logFlick
                    anchors.fill: parent
                    anchors.margins: App.Spacing.overallSpacing * 0.5
                    contentWidth: width
                    contentHeight: logEdit.implicitHeight
                    flickableDirection: Flickable.VerticalFlick
                    boundsBehavior: Flickable.StopAtBounds
                    clip: true
                    ScrollBar.vertical: ScrollBar { policy: ScrollBar.AsNeeded }

                    // Newest lines are at the end: start there
                    onContentHeightChanged: contentY = Math.max(0, contentHeight - height)

                    TextEdit {
                        id: logEdit
                        width: logFlick.width
                        text: card.logText
                        readOnly: true
                        selectByMouse: true
                        wrapMode: TextEdit.WrapAnywhere
                        color: App.Style.primaryTextColor
                        font.pixelSize: Math.max(10, App.Spacing.overallText * 0.65)
                        font.family: "Consolas, Monaco, monospace"
                    }
                }
            }
        }
    }
}
