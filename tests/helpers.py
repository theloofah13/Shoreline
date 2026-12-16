"""Shared setup for Shoreline's tests. Import this before anything from source\\.

Safety, before any of Shoreline's code is imported:
- APPDATA points at a temporary folder, so Shoreline's settings, caches and backups are throwaway
  copies. Your real settings.json is never read or written by the tests (the Archipelago folder is
  read from it once, beforehand, for the optional Archipelago tests).
- Making Archipelago rewrite its templates, installing, uninstalling, saving files and hosting are
  replaced with stubs that fail loudly if a test calls them.
"""
import atexit
import html
import json
import logging
import os
import re
import shutil
import subprocess
import sys
import tempfile

sys.dont_write_bytecode = True  # no __pycache__ folders left behind
logging.lastResort = None  # errors the tests cause on purpose aren't printed
TESTS = os.path.dirname(os.path.abspath(__file__))
SRC = os.path.join(os.path.dirname(TESTS), "source")

# Your Archipelago folder, for the opt-in Archipelago tests: SHORELINE_TEST_AP, or read once from your
# real settings before APPDATA is switched (read only).
_real_settings = os.path.join(os.environ.get("APPDATA", ""), "ArchipelagoYamlMaker", "settings.json")
if "SHORELINE_REAL_AP" not in os.environ:
    try:
        with open(_real_settings, encoding="utf-8") as f:
            os.environ["SHORELINE_REAL_AP"] = json.load(f).get("ap_folder") or ""
    except (OSError, ValueError):
        os.environ["SHORELINE_REAL_AP"] = ""
AP_FOLDER = os.environ.get("SHORELINE_TEST_AP") or os.environ["SHORELINE_REAL_AP"]

if "SHORELINE_TEST_HOME" not in os.environ:
    os.environ["SHORELINE_TEST_HOME"] = tempfile.mkdtemp(prefix="shoreline_tests_")
    atexit.register(shutil.rmtree, os.environ["SHORELINE_TEST_HOME"], True)
TEMP_HOME = os.environ["SHORELINE_TEST_HOME"]
os.environ["APPDATA"] = TEMP_HOME
sys.path.insert(0, SRC)

import auto_forms  # noqa: E402
import core  # noqa: E402

assert core.SETTINGS_DIR.startswith(TEMP_HOME), "tests must never use the real settings folder"


def _refuse(*_a, **_k):
    raise RuntimeError("A test tried to change files outside its temporary folder.")


auto_forms.generate_templates = _refuse
import app  # noqa: E402

# the real methods, for tests that use them on temporary folders only (or with a stand-in for Popen)
ORIGINAL = {n: getattr(app.Api, n) for n in ("install", "host_add_files", "save_yaml", "host_stop", "host_start",
                                             "open_text_client", "open_log")}
for _name in ("install", "uninstall", "save_yaml", "choose_ap_folder", "host_generate", "host_start", "host_stop",
              "host_add_mine", "host_add_files", "host_remove", "host_open_folder", "host_upload", "open_text_client",
              "open_launcher", "open_url", "open_yaml", "open_log"):
    setattr(app.Api, _name, _refuse)


def games_data():
    with open(os.path.join(SRC, "games.json"), encoding="utf-8") as f:
        return json.load(f)


def make_api(ap_folder=None):
    """An app.Api using the temporary settings. ap_folder=None: no Archipelago, so hand-made games use
    their forms as written (the page tests don't depend on what's installed on this PC)."""
    data = games_data()
    api = app.Api(data["games"], data.get("glossary", []), data.get("retired", {}))
    api._settings["ap_folder"] = ap_folder
    api._ap_folder = (lambda: ap_folder) if ap_folder else (lambda: None)
    return api


# ---------------------------------------------------------------- the real page in headless Edge

EDGE = next((p for p in (r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe",
                         r"C:\Program Files\Microsoft\Edge\Application\msedge.exe") if os.path.isfile(p)), None)

# Stands in for pywebview.api: the page calls these instead of Python. Every test passes its own data.
SHIM = """
const T = %s;
const DIALOGS = [];
window.pywebview = { api: {
  get_library: async () => T.library,
  get_form: async id => structuredClone(T.forms[id] || null),
  get_state: async () => structuredClone(T.state),
  save_state: async () => {},
  names: async id => T.names[id] || {},
  open_yaml: async () => T.queue.shift(),
  open_url: () => {},
  join_info: async id => ({ game: id, guide: "", rom: null, address: "" }),
  check_updates: async () => ({}),
  sheet: async () => ({ when: 0, games: [] }),
} };
// Pop-up questions are answered with their main button (unless a test says otherwise), and recorded.
window.AUTO_ANSWER = true;
setInterval(() => { const m = document.getElementById("askm");
  if (window.AUTO_ANSWER && m && !m.hidden && !document.getElementById("ask-yes").disabled) {
    DIALOGS.push(document.getElementById("ask-text").textContent); document.getElementById("ask-yes").click(); } }, 20);
"""

FINISH = """
// (a test that causes an error on purpose sets window.EXPECT_ERRORS, to check how the page handles it)
window.addEventListener("unhandledrejection", e => window.EXPECT_ERRORS ||
  report({ error: String(e.reason && e.reason.stack || e.reason) }));
window.onerror = m => report({ error: String(m) });
function report(obj) { if (document.getElementById("result")) return;
  const pre = document.createElement("pre"); pre.id = "result"; pre.textContent = JSON.stringify(obj);
  document.body.appendChild(pre); }
const step = async ms => new Promise(r => setTimeout(r, ms));
(async () => { await step(300); try { report(await TEST()); } catch (e) { report({ error: String(e && e.stack || e) }); } })();
"""


def run_page(test_js, forms, state=None, names=None, queue=None, budget_ms=30000):
    """Open the real index.html in headless Edge with the stand-in API, run `async function TEST()`
    (defined in test_js), and return what it returns. Raises if the page reports an error."""
    if not EDGE:
        raise RuntimeError("Microsoft Edge wasn't found")
    api = make_api()
    data = {"library": api.get_library(), "forms": forms, "names": names or {}, "queue": queue or [],
            "state": state or {"my_games": list(forms), "names": {}, "values": {}, "last": None, "setups": {}}}
    with open(os.path.join(SRC, "index.html"), encoding="utf-8") as f:
        page = f.read()
    i = page.index("<script>")
    page = page[:i] + "<script>" + SHIM % json.dumps(data) + "</script>\n" + page[i:]
    page = page.replace("</body>", "<script>\n" + test_js + "\n" + FINISH + "</script>\n</body>")
    work = tempfile.mkdtemp(prefix="shoreline_page_", dir=TEMP_HOME)
    path = os.path.join(work, "page.html")
    with open(path, "w", encoding="utf-8") as f:
        f.write(page)
    # VS Code can pass on a Windows compatibility setting that makes Edge relaunch itself, losing its output
    env = {k: v for k, v in os.environ.items() if k.upper() != "__COMPAT_LAYER"}
    out = subprocess.run([EDGE, "--headless=new", "--disable-gpu", "--no-first-run",
                          "--user-data-dir=" + os.path.join(work, "profile"), f"--virtual-time-budget={budget_ms}",
                          "--dump-dom", "file:///" + path.replace("\\", "/")],
                         capture_output=True, timeout=180, env=env).stdout.decode("utf-8", "replace")
    m = re.search(r'<pre id="result">(.*?)</pre>', out, re.S)
    if not m:
        raise AssertionError("The page didn't report a result (it may have stopped on an error).")
    result = json.loads(html.unescape(m.group(1)))
    if isinstance(result, dict) and "error" in result and len(result) == 1:
        raise AssertionError("Error in the page: " + result["error"])
    return result


def hand_made_forms():
    """Every hand-made game's form, as the app gives it when Archipelago isn't installed."""
    api = make_api()
    return {g["id"]: api.get_form(g["id"]) for g in games_data()["games"]}


def gh_token():
    """The GitHub CLI's login, for the online tests (GitHub allows 60 lookups an hour without one)."""
    try:
        return subprocess.run(["gh", "auth", "token"], capture_output=True, text=True, timeout=20).stdout.strip() or None
    except (OSError, subprocess.SubprocessError):
        return None
