"""The error log, and downloads only ever travelling over https."""
import http.server
import logging
import os
import sys
import tempfile
import threading
import unittest
import urllib.request
from unittest import mock

import helpers
from helpers import run_page
import app
import applog
import worlds


class Https(unittest.TestCase):
    def test_http_links_are_upgraded(self):
        with mock.patch.object(worlds, "_direct_file", side_effect=lambda url: url):
            self.assertEqual(worlds.find_download(" HTTP://example.com/g.apworld ", "G"), "https://example.com/g.apworld")
        asked = []
        opener = mock.Mock(open=lambda req, timeout: asked.append(req.full_url))
        with mock.patch.object(urllib.request, "build_opener", return_value=opener):
            worlds._open(urllib.request.Request("http://example.com/a"), timeout=5)
        self.assertEqual(asked, ["https://example.com/a"])

    def test_a_redirect_to_an_unencrypted_address_is_refused(self):
        class Redirect(http.server.BaseHTTPRequestHandler):
            def do_GET(self):
                self.send_response(302)
                self.send_header("Location", "http://127.0.0.1:9/evil.apworld")
                self.end_headers()

            def log_message(self, *a):
                pass

        server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Redirect)
        self.addCleanup(server.server_close)
        self.addCleanup(server.shutdown)
        threading.Thread(target=server.serve_forever, daemon=True).start()
        # (the stand-in site has no certificate, so the upgrade to https is switched off for its first address)
        with mock.patch.object(worlds, "_secure", side_effect=lambda url: url), self.assertRaises(worlds.InsecureLink):
            worlds._download(f"http://127.0.0.1:{server.server_address[1]}/g.apworld")

    def test_redirects_between_https_sites_still_work(self):
        req = worlds._SecureRedirects().redirect_request(
            urllib.request.Request("https://github.com/a"), None, 302, "Found", {}, "https://objects.example.com/a")
        self.assertEqual(req.full_url, "https://objects.example.com/a")

    def test_every_request_goes_through_the_check(self):
        with open(os.path.join(helpers.SRC, "worlds.py"), encoding="utf-8") as f:
            self.assertNotIn("urllib.request.urlopen(", f.read())

    def test_the_app_explains_a_refused_download(self):
        api = helpers.make_api(ap_folder=tempfile.mkdtemp(dir=helpers.TEMP_HOME))
        api._rows = [{"name": "G", "download": "https://example.com/g"}]
        with mock.patch.object(worlds, "find_download", side_effect=worlds.InsecureLink("Unencrypted, so no.")), \
                mock.patch.object(app, "log"):
            res = api.prepare_install("G")
        self.assertIn("Unencrypted, so no.", res["error"])
        self.assertIn("Open download page", res["error"])


class Log(unittest.TestCase):
    def setUp(self):
        self.file = os.path.join(tempfile.mkdtemp(dir=helpers.TEMP_HOME), "shoreline.log")
        web = logging.getLogger("pywebview")
        old = sys.excepthook, threading.excepthook, logging.raiseExceptions, list(web.handlers)

        def restore():
            for h in list(applog.log.handlers):
                applog.log.removeHandler(h)
                h.close()
            sys.excepthook, threading.excepthook, logging.raiseExceptions, web.handlers[:] = old
        self.addCleanup(restore)
        for target, value in (("LOG_FILE", self.file), ("_page_errors", 0)):
            p = mock.patch.object(applog, target, value)
            p.start()
            self.addCleanup(p.stop)
        web.handlers[:] = []  # (its usual handler prints to the console)

    def read(self):
        with open(self.file, encoding="utf-8") as f:
            return f.read()

    def test_start_crashes_and_failed_calls_are_logged(self):
        applog.start()
        applog.start()  # twice must not write everything twice
        self.assertEqual(self.read().count(f"Shoreline {app.core.VERSION} started"), 1)

        def fail():
            raise ValueError("background trouble")
        t = threading.Thread(target=fail)
        t.start()
        t.join()
        try:
            raise KeyError("main trouble")
        except KeyError:
            sys.excepthook(*sys.exc_info())
        logging.getLogger("pywebview").error("failed call from the page")
        text = self.read()
        for part in ("background trouble", "main trouble", "Traceback", "failed call from the page"):
            self.assertIn(part, text)

    def test_windows_user_names_are_left_out(self):
        applog.start()
        for path in (r"C:\Users\Jo Smith\Desktop\a.yaml", "C:/Users/Jo Smith/a", repr(r"C:\Users\Jo Smith\x"),
                     r"c:\users\Jo Smith"):
            applog.log.error("Couldn't open %s", path)
        text = self.read()
        self.assertNotIn("Smith", text)
        self.assertIn(r"C:\Users\<user>\Desktop\a.yaml", text)

    def test_page_errors_are_limited(self):
        applog.start()
        for i in range(applog.PAGE_ERRORS + 20):
            helpers.app.Api.log_error(None, f"oops {i} " + "x" * 10_000)
        text = self.read()
        self.assertEqual(text.count("Page: oops"), applog.PAGE_ERRORS)
        self.assertLess(len(text), applog.PAGE_ERRORS * 4200)

    def test_shoreline_still_starts_when_the_log_cant_be_opened(self):
        with mock.patch.object(applog, "LOG_FILE", tempfile.mkdtemp(dir=helpers.TEMP_HOME)):  # a folder, not a file
            applog.start()
        self.assertEqual(applog.log.handlers, [])

    def test_a_failed_install_is_logged(self):
        applog.start()
        api = helpers.make_api(ap_folder=tempfile.mkdtemp(dir=helpers.TEMP_HOME))
        api._found["G"] = ({"tag": "v1", "assets": [("g.apworld", "https://x/g.apworld", 1)]}, api._ap_folder())
        with mock.patch.object(worlds, "install_apworld", side_effect=OSError("disk trouble")):
            res = helpers.ORIGINAL["install"](api, "G")
        self.assertFalse(res["ok"])
        self.assertIn("disk trouble", self.read())

    def test_a_failed_start_is_logged_and_explained(self):
        applog.start()
        import ctypes
        box = mock.Mock()
        with mock.patch.object(app, "run", side_effect=RuntimeError("no WebView2")), \
                mock.patch.object(ctypes, "windll", mock.Mock(user32=mock.Mock(MessageBoxW=box))), \
                self.assertRaises(SystemExit):
            app.main()
        self.assertIn("no WebView2", self.read())
        self.assertIn(self.file, box.call_args[0][1])

    def test_open_log_shows_the_file_in_explorer(self):
        with mock.patch.object(app.subprocess, "Popen") as popen:
            self.assertIn("error", helpers.ORIGINAL["open_log"](None))
            popen.assert_not_called()
            applog.start()
            self.assertEqual(helpers.ORIGINAL["open_log"](None), {"ok": True})
        self.assertEqual(popen.call_args[0][0][0], "explorer")
        self.assertIn(self.file, popen.call_args[0][0][-1])


@unittest.skipUnless(helpers.EDGE, "Microsoft Edge isn't installed")
class Page(unittest.TestCase):
    def test_page_errors_reach_the_log_and_the_link_works(self):
        r = run_page("""async function TEST() {
          const sent = []; let opened = 0;
          pywebview.api.log_error = async t => { sent.push(t); };
          pywebview.api.open_log = async () => { opened++; return { ok: true }; };
          $("open-log").click(); await step(100);
          window.EXPECT_ERRORS = true;
          const stop = window.onerror; window.onerror = null;
          Promise.reject(new Error("promise trouble")); await step(100);
          window.dispatchEvent(new ErrorEvent("error", { message: "script trouble", lineno: 7 })); await step(100);
          // a log that fails must not cause more errors
          pywebview.api.log_error = async () => { sent.push("tried"); throw new Error("log trouble"); };
          Promise.reject(new Error("again")); await step(300);
          window.onerror = stop;
          return { sent, opened, visible: $("open-log").offsetHeight > 0 }; }""", {"hk": helpers.hand_made_forms()["hk"]})
        self.assertEqual(r["opened"], 1)
        self.assertTrue(r["visible"])
        self.assertEqual(len(r["sent"]), 3)
        self.assertIn("promise trouble", r["sent"][0])
        self.assertIn("script trouble (line 7)", r["sent"][1])


if __name__ == "__main__":
    unittest.main()
