"""
Centralized logging configuration for OCTAVE.

Usage:
    from backend.logging_config import setup_logging, get_logger

    # In main.py (once at startup):
    setup_logging(debug=False)
    install_crash_handlers()
    install_qt_message_handler()

    # In any module:
    logger = get_logger(__name__)
    logger.info("Application started")
"""

import faulthandler
import logging
import logging.handlers
import os
import sys
import threading
from datetime import datetime

# Module-level logger cache
_loggers = {}
_initialized = False

# faulthandler writes to this file's descriptor, so it must stay open
_crash_file = None

CRASH_LOG_MAX_BYTES = 1024 * 1024


def _get_log_dir():
    """Get the logs directory, creating it if needed."""
    app_name = "coscar-OS"

    if sys.platform == 'win32':
        base = os.environ.get('APPDATA', os.path.expanduser('~'))
        data_dir = os.path.join(base, app_name)
    elif sys.platform == 'darwin':
        data_dir = os.path.join(os.path.expanduser('~'), 'Library', 'Application Support', app_name)
    else:
        base = os.environ.get('XDG_CONFIG_HOME', os.path.join(os.path.expanduser('~'), '.config'))
        data_dir = os.path.join(base, app_name)

    log_dir = os.path.join(data_dir, 'logs')
    os.makedirs(log_dir, exist_ok=True)
    return log_dir


def get_log_dir():
    """The directory that holds every log file (peer of the C++ logDir)."""
    return _get_log_dir()


def setup_logging(debug: bool = False, console: bool = True, file: bool = True):
    """
    Initialize the logging system. Call once at application startup.

    Logs are persisted across sessions with automatic rotation to prevent
    disk space issues. Good for embedded/vehicle use where you need to
    debug issues after the fact.

    Args:
        debug: Enable DEBUG level logging (verbose)
        console: Enable console output
        file: Enable file output with rotation

    Log rotation policy:
        - octave.log: 5 MB max, keeps 3 backups (~20 MB total)
        - octave-error.log: 2 MB max, keeps 5 backups (~12 MB total)
        - octave-debug.log: 10 MB max, keeps 2 backups (~30 MB total, only with --debug)

    Total max disk usage: ~62 MB (with debug), ~32 MB (without debug)
    """
    global _initialized
    if _initialized:
        return

    root_logger = logging.getLogger('octave')
    root_logger.setLevel(logging.DEBUG if debug else logging.INFO)

    # Clear any existing handlers
    root_logger.handlers.clear()

    # Formatters
    console_formatter = logging.Formatter(
        '%(asctime)s | %(levelname)-7s | %(name)-25s | %(message)s',
        datefmt='%H:%M:%S'
    )

    file_formatter = logging.Formatter(
        '%(asctime)s | %(levelname)-7s | %(name)s | %(filename)s:%(lineno)d | %(funcName)s() | %(message)s',
        datefmt='%Y-%m-%d %H:%M:%S'
    )

    # Console handler
    if console:
        console_handler = logging.StreamHandler(sys.stdout)
        console_handler.setLevel(logging.DEBUG if debug else logging.INFO)
        console_handler.setFormatter(console_formatter)
        root_logger.addHandler(console_handler)

    # File handlers
    if file:
        log_dir = _get_log_dir()

        # Main log file (INFO and above, rotating)
        # Sized for embedded use - keeps several sessions of logs
        main_log = os.path.join(log_dir, 'octave.log')
        main_handler = logging.handlers.RotatingFileHandler(
            main_log,
            maxBytes=5 * 1024 * 1024,  # 5 MB per file
            backupCount=3,             # Keep 3 backups (~20 MB total)
            encoding='utf-8'
        )
        main_handler.setLevel(logging.INFO)
        main_handler.setFormatter(file_formatter)
        root_logger.addHandler(main_handler)

        # Error log file (ERROR and above only)
        # Kept longer since errors are rare but important for debugging
        error_log = os.path.join(log_dir, 'octave-error.log')
        error_handler = logging.handlers.RotatingFileHandler(
            error_log,
            maxBytes=2 * 1024 * 1024,  # 2 MB per file
            backupCount=5,             # Keep 5 backups (~12 MB total)
            encoding='utf-8'
        )
        error_handler.setLevel(logging.ERROR)
        error_handler.setFormatter(file_formatter)
        root_logger.addHandler(error_handler)

        # Debug log (only when debug mode enabled)
        # Larger since debug output is verbose
        if debug:
            debug_log = os.path.join(log_dir, 'octave-debug.log')
            debug_handler = logging.handlers.RotatingFileHandler(
                debug_log,
                maxBytes=10 * 1024 * 1024,  # 10 MB per file
                backupCount=2,              # Keep 2 backups (~30 MB total)
                encoding='utf-8'
            )
            debug_handler.setLevel(logging.DEBUG)
            debug_handler.setFormatter(file_formatter)
            root_logger.addHandler(debug_handler)

    # python-obd speaks the ELM327 protocol on desktop and logs every
    # command/response pair at DEBUG on its own "obd" logger. Route it into
    # our files so --debug yields a protocol transcript (C++: octave.elm327).
    obd_logger = logging.getLogger('obd')
    for handler in root_logger.handlers:
        if handler not in obd_logger.handlers:
            obd_logger.addHandler(handler)
    if debug:
        obd_logger.setLevel(logging.DEBUG)

    _initialized = True
    root_logger.info(f"Logging initialized (debug={debug}, log_dir={_get_log_dir()})")


def install_crash_handlers():
    """
    Record whatever ends the process. Call once, right after setup_logging().

    - Uncaught exceptions, on any thread, go to the normal and the error log.
    - Native crashes (segfault, abort) go to octave-crash.log, which the C++
      backend uses as well (src/util/crashhandler.cpp).
    """
    global _crash_file
    if _crash_file is not None:
        return

    crash_logger = get_logger('crash')

    def log_exception(exc_type, exc_value, exc_traceback):
        if issubclass(exc_type, Exception):
            crash_logger.critical("Uncaught exception",
                                  exc_info=(exc_type, exc_value, exc_traceback))
        sys.__excepthook__(exc_type, exc_value, exc_traceback)

    def log_thread_exception(hook_args):
        if issubclass(hook_args.exc_type, Exception):
            thread_name = hook_args.thread.name if hook_args.thread else "unknown"
            crash_logger.critical(
                f"Uncaught exception in thread {thread_name}",
                exc_info=(hook_args.exc_type, hook_args.exc_value, hook_args.exc_traceback))
        threading.__excepthook__(hook_args)

    sys.excepthook = log_exception
    threading.excepthook = log_thread_exception

    path = os.path.join(_get_log_dir(), 'octave-crash.log')
    try:
        if os.path.exists(path) and os.path.getsize(path) > CRASH_LOG_MAX_BYTES:
            os.replace(path, path + '.1')
    except OSError as e:
        crash_logger.warning(f"Could not rotate {path}: {e}")

    # faulthandler prints no date, so each session marks its own start
    _crash_file = open(path, 'a', encoding='utf-8')
    _crash_file.write(f"--- Python session started {datetime.now():%Y-%m-%d %H:%M:%S} ---\n")
    _crash_file.flush()
    faulthandler.enable(file=_crash_file)


def install_qt_message_handler():
    """Send Qt warnings and QML console.* output to the log files as well."""
    from PySide6.QtCore import QtMsgType, qInstallMessageHandler

    levels = {
        QtMsgType.QtDebugMsg: logging.DEBUG,
        QtMsgType.QtInfoMsg: logging.INFO,
        QtMsgType.QtWarningMsg: logging.WARNING,
        QtMsgType.QtCriticalMsg: logging.ERROR,
        QtMsgType.QtFatalMsg: logging.CRITICAL,
    }

    def handle(msg_type, context, message):
        category = context.category or 'default'
        level = levels.get(msg_type, logging.INFO)
        # console.log() is a debug message to Qt; keep it visible without --debug
        if category in ('qml', 'js'):
            level = max(level, logging.INFO)
        where = f" ({context.file}:{context.line})" if context.file else ""
        get_logger(f'qt.{category}').log(level, f"{message}{where}")

    qInstallMessageHandler(handle)


def get_logger(name: str) -> logging.Logger:
    """
    Get a logger for a module. Converts module names to hierarchical octave.* names.

    Args:
        name: Usually __name__ from the calling module

    Returns:
        A configured logger instance

    Examples:
        # In backend/obd_manager.py:
        logger = get_logger(__name__)  # Returns logger named 'octave.obd'

        # In backend/phone_mirror/scrcpy_host.py:
        logger = get_logger(__name__)  # Returns logger named 'octave.phone_mirror.host'
    """
    # Map module paths to clean logger names
    name_map = {
        'backend.obd_manager': 'octave.obd',
        'backend.elm327_protocol': 'octave.elm327',  # same name as the C++ category
        'backend.media_manager': 'octave.media',
        'backend.spotify_manager': 'octave.spotify',
        'backend.settings_manager': 'octave.settings',
        'backend.clock': 'octave.clock',
        'backend.android_auto.manager': 'octave.android_auto',
        'backend.android_auto.dhu_capture': 'octave.android_auto.capture',
        'backend.android_auto.embedded_dhu': 'octave.android_auto.embedded',
        'backend.phone_mirror.manager': 'octave.phone_mirror',
        'backend.phone_mirror.scrcpy_capture': 'octave.phone_mirror.capture',
        'backend.phone_mirror.scrcpy_host': 'octave.phone_mirror.host',
        'backend.phone_mirror.scrcpy_container': 'octave.phone_mirror.container',
        'backend.phone_mirror.embedded_widget': 'octave.phone_mirror.embedded',
        '__main__': 'octave.app',
        'main': 'octave.app',
    }

    logger_name = name_map.get(name, f'octave.{name.replace("backend.", "")}')

    if logger_name not in _loggers:
        _loggers[logger_name] = logging.getLogger(logger_name)

    return _loggers[logger_name]
