"""The error log (shoreline.log in the settings folder): what a friend can send when something breaks.

It holds start-ups (Shoreline, Windows and Python versions), crashes with their details, and errors from
the page. It's kept small (two files of 500 KB at most), and Windows user names are taken out of paths,
because people share it. Passwords, YAML contents and other typed text are never logged on purpose.
"""
import logging
import logging.handlers
import os
import platform
import re
import sys
import threading

from core import SETTINGS_DIR, VERSION

LOG_FILE = os.path.join(SETTINGS_DIR, "shoreline.log")
MAX_BYTES = 500_000
PAGE_ERRORS = 50  # at most this many page errors per run, so a repeating one can't flood the log
log = logging.getLogger("shoreline")

_USER_PATH = re.compile(r"([A-Za-z]:[\\/]+Users[\\/]+)[^\\/:*?\"'<>|\r\n]+", re.I)
_page_errors = 0


def scrub(text):
    """Take the Windows user name out of paths: C:\\Users\\Someone\\Desktop -> C:\\Users\\<user>\\Desktop."""
    return _USER_PATH.sub(lambda m: m.group(1) + "<user>", str(text))


class _Formatter(logging.Formatter):
    def format(self, record):
        return scrub(super().format(record))


def start():
    """Open the log and catch crashes. Never stops Shoreline from starting: without a log it just runs."""
    if log.handlers:
        return
    try:
        os.makedirs(SETTINGS_DIR, exist_ok=True)
        handler = logging.handlers.RotatingFileHandler(LOG_FILE, maxBytes=MAX_BYTES, backupCount=1, encoding="utf-8")
    except OSError:
        return
    handler.setFormatter(_Formatter("%(asctime)s %(levelname)s %(message)s", "%Y-%m-%d %H:%M:%S"))
    log.setLevel(logging.INFO)
    log.propagate = False
    log.addHandler(handler)
    logging.raiseExceptions = False  # a full disk mustn't cause errors about the log itself
    # pywebview reports every failed call from the page here, with its full details
    logging.getLogger("pywebview").addHandler(handler)
    sys.excepthook = lambda kind, error, trace: log.critical("Crash", exc_info=(kind, error, trace))
    threading.excepthook = lambda a: log.error("Error in the background", exc_info=(a.exc_type, a.exc_value, a.exc_traceback))
    log.info("Shoreline %s started (%s, Python %s, %s)", VERSION, platform.platform(), platform.python_version(),
             "built app" if getattr(sys, "frozen", False) else "from source")


def page_error(text):
    """An error in the page (JavaScript)."""
    global _page_errors
    _page_errors += 1
    if _page_errors <= PAGE_ERRORS:
        log.error("Page: %s", str(text)[:4000])
