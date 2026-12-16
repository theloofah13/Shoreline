"""Opt-in (python tests/run.py --real-app): the real, built Shoreline.exe. Windows open on the screen
for a few seconds each, so it's never part of the everyday run.

Each test starts Shoreline.exe with its own temporary settings folder (APPDATA), so your settings are
never touched, and drives its page through WebView2's debugging port (tests/cdp.py). Shoreline is closed
the normal way (like clicking X) where that matters, and always force-closed at the end."""
import ctypes
import ctypes.wintypes as wt
import json
import os
import socket
import subprocess
import tempfile
import time
import unittest

import helpers
import cdp

EXE = os.path.join(os.path.dirname(helpers.TESTS), "Shoreline.exe")
ENABLED = os.environ.get("SHORELINE_TEST_REAL_APP") == "1"
OFFLINE = "http://127.0.0.1:9"  # a proxy nobody answers on: no internet for Shoreline's Python side

user32 = ctypes.windll.user32
WM_CLOSE = 0x0010


def process_tree(pid):
    """pid and all its children (a one-file .exe starts a second process that owns the window)."""
    out = subprocess.run(["powershell", "-NoProfile", "-Command",
                          "Get-CimInstance Win32_Process | ForEach-Object { \"$($_.ProcessId) $($_.ParentProcessId)\" }"],
                         capture_output=True, text=True).stdout.split()
    pairs = list(zip(map(int, out[0::2]), map(int, out[1::2]), strict=True))
    tree, grew = {pid}, True
    while grew:
        new = {p for p, parent in pairs if parent in tree} - tree
        grew, tree = bool(new), tree | new
    return tree


def windows_of(pids):
    """[(hwnd, class name, title)] of the visible top-level windows that belong to these processes."""
    found = []

    @ctypes.WINFUNCTYPE(wt.BOOL, wt.HWND, wt.LPARAM)
    def each(hwnd, _):
        pid = wt.DWORD()
        user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
        if pid.value in pids and user32.IsWindowVisible(hwnd):
            cls, title = ctypes.create_unicode_buffer(256), ctypes.create_unicode_buffer(256)
            user32.GetClassNameW(hwnd, cls, 256)
            user32.GetWindowTextW(hwnd, title, 256)
            found.append((hwnd, cls.value, title.value))
        return True
    user32.EnumWindows(each, 0)
    return found


def free_port():
    s = socket.socket()
    s.bind(("127.0.0.1", 0))
    port = s.getsockname()[1]
    s.close()
    return port


@unittest.skipUnless(ENABLED, "opt-in: run with --real-app (opens windows on the screen)")
@unittest.skipUnless(os.path.isfile(EXE), "build Shoreline.exe first (python source/build.py)")
class RealApp(unittest.TestCase):
    def start(self, settings=None, offline=False, home=None):
        """Start Shoreline.exe with fresh settings; returns (process, page, settings folder)."""
        home = home or tempfile.mkdtemp(prefix="shoreline_realapp_", dir=helpers.TEMP_HOME)
        folder = os.path.join(home, "ArchipelagoYamlMaker")
        if settings is not None:
            os.makedirs(folder, exist_ok=True)
            with open(os.path.join(folder, "settings.json"), "w", encoding="utf-8") as f:
                json.dump(settings, f)
        port = free_port()
        env = dict(os.environ, APPDATA=home, WEBVIEW2_ADDITIONAL_BROWSER_ARGUMENTS=f"--remote-debugging-port={port}")
        if offline:
            env.update(HTTP_PROXY=OFFLINE, HTTPS_PROXY=OFFLINE, http_proxy=OFFLINE, https_proxy=OFFLINE)
        proc = subprocess.Popen([EXE], env=env)
        self.addCleanup(lambda: subprocess.run(["taskkill", "/PID", str(proc.pid), "/T", "/F"], capture_output=True))
        page = cdp.Page(cdp.page_socket_url(port))
        self.addCleanup(page.close)
        # The window starts on a blank page and then loads Shoreline: wait until Shoreline's page is up and
        # its Python side is connected (a page that's being replaced throws "context destroyed": try again).
        end = time.time() + 60
        while True:
            try:
                if page.js("return document.title.startsWith('Shoreline') && !!(window.pywebview && pywebview.api"
                           " && pywebview.api.get_state) && !!state;", timeout=10):
                    break
            except RuntimeError:
                pass
            if time.time() > end:
                raise TimeoutError("Shoreline's page never finished loading")
            time.sleep(0.3)
        page.js("await new Promise(r => setTimeout(r, 500)); return 1;")
        return proc, page, folder

    def close_normally(self, proc, timeout=20):
        """Like clicking the window's X: Shoreline saves and exits."""
        for hwnd, _, title in windows_of(process_tree(proc.pid)):
            if title == "Shoreline":
                user32.PostMessageW(hwnd, WM_CLOSE, 0, 0)
        proc.wait(timeout=timeout)

    def test_new_pc_offline_without_archipelago(self):
        proc, page, folder = self.start(offline=True)
        first = page.js("""const text = document.getElementById("form").innerText.toLowerCase();
                           return { empty: text.includes("add your first game"),
                                    glossary: document.querySelectorAll("#glossary-list dt").length,
                                    state: await pywebview.api.get_state() };""")
        self.assertTrue(first["empty"])
        self.assertGreater(first["glossary"], 5)
        self.assertIsNone(first["state"]["ap_folder"])
        # the games list can't load without internet: a clear message, not a crash
        sheet = page.js("""await openFinder(); await new Promise(r => setTimeout(r, 1500));
                           const m = $("fcount").textContent; closeModal("finder"); return m;""")
        self.assertIn("Couldn't load the games sheet", sheet)
        # a hand-made game without Archipelago: its own form, a note, and "Check" asks for the folder
        hk = page.js("""state.my_games.push("hk"); await pick("hk"); $("pname").value = "Knight"; update();
                        const note = $("gamenote").innerText, yaml = buildYaml();
                        window.AUTO = setInterval(() => { if (!$("askm").hidden) { window.ASKED = $("ask-text").textContent;
                          $("ask-no").click(); } }, 50);
                        await $("check").onclick(); clearInterval(window.AUTO);
                        const names = await pywebview.api.names("hk");
                        await new Promise(r => setTimeout(r, 400));  // let the settings save
                        return { note, yaml, asked: window.ASKED || "", names };""", timeout=90)
        self.assertIn("couldn't be checked", hk["note"])
        self.assertIn("name: 'Knight'", hk["yaml"])
        self.assertIn("couldn't find Archipelago", hk["asked"])
        self.assertEqual(hk["names"], {}, "with no internet there are no names to suggest, and no error")
        page.js("""Promise.reject(new Error("page trouble")); await new Promise(r => setTimeout(r, 400)); return 1;""")
        # closing normally keeps what was done
        self.close_normally(proc)
        with open(os.path.join(folder, "settings.json"), encoding="utf-8") as f:
            saved = json.load(f)
        self.assertEqual(saved["my_games"], ["hk"])
        self.assertEqual(saved["names"]["hk"], "Knight")
        # the built app's log has the start, the failed games list and the page error, without the Windows user name
        with open(os.path.join(folder, "shoreline.log"), encoding="utf-8") as f:
            log = f.read()
        for part in ("started (", "built app", "Loading the games sheet failed", "page trouble"):
            self.assertIn(part, log)
        self.assertNotRegex(log, r"(?i)[\\/]users[\\/]+(?!<user>)")

    def test_online_the_games_list_loads(self):
        _, page, _ = self.start()
        n = page.js("""await openFinder();
                       for (let i = 0; i < 600 && !(rows && rows.length); i++) await new Promise(r => setTimeout(r, 100));
                       return rows ? rows.length : 0;""", timeout=90)
        self.assertGreater(n, 500)

    @unittest.skipUnless(helpers.AP_FOLDER and os.path.isfile(os.path.join(helpers.AP_FOLDER, "ArchipelagoTextClient.exe")),
                         "needs your Archipelago install")
    def test_with_archipelago_check_and_text_client(self):
        _, page, _ = self.start(settings={"ap_folder": helpers.AP_FOLDER, "my_games": ["hk"]})
        check = page.js("""await pick("hk"); $("pname").value = "Knight"; update();
                           return await pywebview.api.check_yaml(buildYaml(), "Knight.yaml");""", timeout=600)
        self.assertEqual(check["kind"], "ok", check.get("reason"))
        before = set(self._text_clients())
        r = page.js("""return await pywebview.api.open_text_client("localhost:1", "Knight", "");""")
        self.assertTrue(r.get("ok"), r)
        new = []
        for _ in range(40):
            new = [c for c in self._text_clients() if c[0] not in {b[0] for b in before}]
            if new:
                break
            time.sleep(0.5)
        for pid, _ in new:
            subprocess.run(["taskkill", "/PID", str(pid), "/T", "/F"], capture_output=True)
        self.assertTrue(new, "the Text Client didn't start")
        self.assertIn("--connect localhost:1", new[0][1])
        self.assertIn("--name Knight", new[0][1])

    def _text_clients(self):
        out = subprocess.run(["powershell", "-NoProfile", "-Command",
                              "Get-CimInstance Win32_Process -Filter \"Name='ArchipelagoTextClient.exe'\" | "
                              "ForEach-Object { \"$($_.ProcessId)`t$($_.CommandLine)\" }"], capture_output=True, text=True).stdout
        return [(int(line.split("\t", 1)[0]), line.split("\t", 1)[1]) for line in out.splitlines() if "\t" in line]

    def test_a_second_shoreline_only_says_its_already_open(self):
        first, page, folder = self.start(settings={})
        home = os.path.dirname(folder)
        second = subprocess.Popen([EXE], env=dict(os.environ, APPDATA=home))
        self.addCleanup(lambda: subprocess.run(["taskkill", "/PID", str(second.pid), "/T", "/F"], capture_output=True))
        boxes = []
        for _ in range(40):
            boxes = windows_of(process_tree(second.pid))
            if boxes:
                break
            time.sleep(0.5)
        self.assertTrue(boxes, "the second Shoreline showed nothing")
        self.assertTrue(all(cls == "#32770" for _, cls, _ in boxes), f"expected only a message box, got {boxes}")
        for hwnd, _, _ in boxes:
            user32.PostMessageW(hwnd, WM_CLOSE, 0, 0)
        second.wait(timeout=20)
        self.assertIsNone(first.poll(), "the first Shoreline should still be running")
        self.assertEqual(page.js("return document.title;"), "Shoreline: a YAML maker for Archipelago")


if __name__ == "__main__":
    unittest.main()
