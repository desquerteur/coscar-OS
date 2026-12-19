"""Read and hand over the app's own log files (Settings > About > Diagnostics).

Peer of src/managers/diagnosticsmanager.{h,cpp}. The Python backend is
desktop-only, so sharing means opening the log folder in the file manager;
the Android share sheet exists only in the C++ build.
"""

import os
import platform
import re
from datetime import datetime

from PySide6 import __version__ as pyside_version
from PySide6.QtCore import QObject, Property, QUrl, Slot, qVersion
from PySide6.QtGui import QDesktopServices, QGuiApplication

from backend.logging_config import get_logger

logger = get_logger(__name__)

MAIN_LOG_NAME = "octave.log"
MAX_LINES = 1000
# Enough for the asked-for lines in all but pathological logs, without
# reading a whole 5 MB file for a 100-line preview
BYTES_PER_LINE_GUESS = 512

_REPO_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def _clamp_count(count):
    return max(1, min(int(count), MAX_LINES))


def _tail_of_file(path, count):
    """The last `count` lines of one file, oldest first."""
    try:
        with open(path, "rb") as f:
            f.seek(0, os.SEEK_END)
            size = f.tell()
            want = min(size, count * BYTES_PER_LINE_GUESS + 4096)
            f.seek(size - want)
            data = f.read(want)
    except OSError:
        return []
    lines = data.decode("utf-8", errors="replace").split("\n")
    # A chunk from the middle of the file starts inside a line
    if want < size and lines:
        lines.pop(0)
    while lines and not lines[-1]:
        lines.pop()
    lines = [line[:-1] if line.endswith("\r") else line for line in lines]
    return lines[-count:]


def tail_lines(log_dir, file_name, count):
    """The last `count` lines of `file_name`, oldest first. Continues into the
    rotated backups (.1, .2, ...) when the current file is short."""
    count = _clamp_count(count)
    base = os.path.join(log_dir, file_name)
    lines = []
    n = 0
    # The current file first, then the backups from newest (.1) to oldest
    while len(lines) < count:
        path = base if n == 0 else f"{base}.{n}"
        if not os.path.exists(path):
            break
        lines = _tail_of_file(path, count - len(lines)) + lines
        n += 1
    return lines


def read_app_version():
    """The version in CMakeLists.txt, the one the C++ build reports."""
    try:
        with open(os.path.join(_REPO_ROOT, "CMakeLists.txt"), encoding="utf-8") as f:
            match = re.search(r"project\(\s*\w+\s+VERSION\s+([\w.]+)", f.read())
        return match.group(1) if match else "unknown"
    except OSError:
        return "unknown"


def _is_log_file(name):
    return name.startswith("octave") and (name.endswith(".log") or ".log." in name)


class DiagnosticsManager(QObject):
    def __init__(self, log_dir, parent=None):
        super().__init__(parent)
        self._log_dir = os.path.normpath(log_dir)
        self._app_version = read_app_version()

    # --- constant properties ---

    def _get_app_version(self):
        return self._app_version

    def _get_backend_name(self):
        return "Python"

    def _get_log_dir(self):
        return self._log_dir

    def _get_can_share_logs(self):
        return False

    appVersion = Property(str, _get_app_version, constant=True)
    backendName = Property(str, _get_backend_name, constant=True)
    logDir = Property(str, _get_log_dir, constant=True)
    canShareLogs = Property(bool, _get_can_share_logs, constant=True)

    # --- slots ---

    @Slot(result=str)
    def deviceInfo(self):
        info = [
            f"coscar-OS {self._app_version} (Python backend)",
            f"Qt {qVersion()} (PySide6 {pyside_version}, Python {platform.python_version()})",
            f"OS: {platform.platform()}",
            f"CPU: {platform.machine()}",
            f"Log folder: {self._log_dir}",
            f"Report time: {datetime.now().astimezone().isoformat(timespec='seconds')}",
        ]
        return "\n".join(info)

    @Slot(result=str)
    @Slot(int, result=str)
    def recentLogLines(self, count=100):
        return "\n".join(tail_lines(self._log_dir, MAIN_LOG_NAME, count))

    @Slot(result=list)
    def logFiles(self):
        """[{name, size, modified}] of every log file, newest first."""
        files = []
        try:
            names = os.listdir(self._log_dir)
        except OSError:
            return []
        for name in names:
            path = os.path.join(self._log_dir, name)
            if not _is_log_file(name) or not os.path.isfile(path):
                continue
            stat = os.stat(path)
            files.append({
                "name": name,
                "size": stat.st_size,
                "modified": datetime.fromtimestamp(stat.st_mtime).isoformat(timespec="seconds"),
                "_mtime": stat.st_mtime,
            })
        files.sort(key=lambda f: f["_mtime"], reverse=True)
        for f in files:
            del f["_mtime"]
        return files

    @Slot(result=str)
    @Slot(int, result=str)
    def reportText(self, count=200):
        lines = tail_lines(self._log_dir, MAIN_LOG_NAME, count)
        return (
            self.deviceInfo()
            + f"\n\n--- last {len(lines)} lines of {MAIN_LOG_NAME} ---\n"
            + "\n".join(lines) + "\n"
        )

    @Slot(result=bool)
    @Slot(int, result=bool)
    def copyReport(self, count=200):
        clipboard = QGuiApplication.clipboard()
        if clipboard is None:
            return False
        clipboard.setText(self.reportText(count))
        logger.info("Copied a diagnostics report to the clipboard")
        return True

    @Slot(result=bool)
    def openLogFolder(self):
        os.makedirs(self._log_dir, exist_ok=True)
        ok = QDesktopServices.openUrl(QUrl.fromLocalFile(self._log_dir))
        if not ok:
            logger.warning("Cannot open the log folder %s", self._log_dir)
        return ok

    # Android only in the C++ build; the desktop Python backend has no share sheet

    @Slot(result=bool)
    def shareLogs(self):
        return False

    @Slot(result=bool)
    def emailLogs(self):
        return False
