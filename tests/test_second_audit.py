"""The second AI's release audit (2026-12-02): one test per finding that was reproduced, so none can come
back. Everything runs on temporary folders and settings."""
import json
import os
import stat
import subprocess
import sys
import tempfile
import time
import unittest

import helpers
from helpers import ORIGINAL, run_page
import app
import core


class FakeWindow:
    """Stands in for the window's file dialogs."""

    def __init__(self, answer):
        self.answer = answer

    def create_file_dialog(self, *a, **k):
        return self.answer

    def evaluate_js(self, *a):
        pass


def write_settings(obj):
    os.makedirs(core.SETTINGS_DIR, exist_ok=True)
    with open(core.SETTINGS_FILE, "w", encoding="utf-8") as f:
        json.dump(obj, f)


class H1MalformedSettings(unittest.TestCase):
    def tearDown(self):
        core.DAMAGED = None
        if os.path.exists(core.SETTINGS_FILE):
            os.remove(core.SETTINGS_FILE)

    def test_wrong_shapes_are_reset_and_a_copy_kept(self):
        for bad in ({"my_games": None}, {"my_games": "hk"}, {"my_games": [None, 5]}, {"names": None}, {"values": []},
                    {"setups": None}, {"setups": {"hk": {"active": 3}}}, {"installed_from": None}, {"last": 7}):
            with self.subTest(settings=bad):
                write_settings({"my_games": ["hk"], **bad})
                core.DAMAGED = None
                api = helpers.make_api()                      # used to crash for my_games: null
                st = api.get_state()
                self.assertIsInstance(st["my_games"], list)
                self.assertTrue(all(isinstance(g, str) for g in st["my_games"]))
                self.assertIsInstance(st["names"], dict)
                self.assertIsInstance(st["values"], dict)
                self.assertIsInstance(st["setups"], dict)
                self.assertTrue(st["settings_problem"] and os.path.isfile(st["settings_problem"]))

    def test_good_settings_are_left_alone(self):
        good = {"my_games": ["hk"], "names": {"hk": "Jay"}, "values": {"hk": {"Goal": "any"}}, "last": "hk",
                "setups": {"hk": {"active": "Main", "saved": {"Main": {"name": "Jay", "values": {}}}}}}
        write_settings(good)
        core.DAMAGED = None
        st = helpers.make_api().get_state()
        self.assertIsNone(st["settings_problem"])
        for k, v in good.items():
            self.assertEqual(st[k], v)


class H2DuplicateFileNames(unittest.TestCase):
    def test_two_players_with_the_same_file_name_are_both_kept(self):
        api = helpers.make_api()
        api._players = tempfile.mkdtemp(dir=helpers.TEMP_HOME)
        a, b = tempfile.mkdtemp(dir=helpers.TEMP_HOME), tempfile.mkdtemp(dir=helpers.TEMP_HOME)
        for folder, who in ((a, "Alice"), (b, "Bob")):
            with open(os.path.join(folder, "player.yaml"), "w", encoding="utf-8") as f:
                f.write(f"name: {who}\ngame: Hollow Knight\nHollow Knight: {{}}\n")
        api._window = FakeWindow([os.path.join(a, "player.yaml"), os.path.join(b, "player.yaml")])
        st = ORIGINAL["host_add_files"](api)
        self.assertEqual(sorted(p["name"] for p in st["players"]), ["Alice", "Bob"])
        self.assertEqual(sorted(os.listdir(api._players)), ["player (2).yaml", "player.yaml"])
        # adding the very same file again doesn't add a duplicate player
        api._window = FakeWindow([os.path.join(a, "player.yaml")])
        st = ORIGINAL["host_add_files"](api)
        self.assertEqual(len(st["players"]), 2)


class H3FailedSaves(unittest.TestCase):
    def test_a_save_that_fails_is_reported(self):
        write_settings({"my_games": []})
        api = helpers.make_api()
        os.chmod(core.SETTINGS_FILE, stat.S_IREAD)  # read-only
        try:
            r = api.save_state({"my_games": ["hk"]})
        finally:
            os.chmod(core.SETTINGS_FILE, stat.S_IREAD | stat.S_IWRITE)
        self.assertIn("error", r)
        self.assertEqual(api.save_state({"my_games": ["hk"]}), {"ok": True})

    @unittest.skipUnless(helpers.EDGE, "Microsoft Edge isn't installed")
    def test_the_page_shows_a_warning_until_saving_works_again(self):
        r = run_page("""async function TEST() {
          let fail = true;
          pywebview.api.save_state = async () => fail ? { error: "Access is denied" } : { ok: true };
          await pick("hk"); set("DeathLink", true); await step(400);
          const shown = !$("savewarn").hidden, text = $("savewarn").textContent;
          fail = false; set("DeathLink", false); await step(400);
          return { shown, text, goneAfter: $("savewarn").hidden }; }""", {"hk": helpers.hand_made_forms()["hk"]})
        self.assertTrue(r["shown"])
        self.assertIn("Access is denied", r["text"])
        self.assertTrue(r["goneAfter"])


class M1YamlSaveErrors(unittest.TestCase):
    def test_saving_where_it_cant_be_written_says_why(self):
        api = helpers.make_api()
        api._window = FakeWindow(os.path.join(helpers.TEMP_HOME, "no_such_folder", "Knight.yaml"))
        r = ORIGINAL["save_yaml"](api, "Knight.yaml", "name: Knight\n")
        self.assertIn("Couldn't save Knight.yaml", r["error"])

    @unittest.skipUnless(helpers.EDGE, "Microsoft Edge isn't installed")
    def test_the_page_shows_save_errors_and_unexpected_failures(self):
        r = run_page("""async function TEST() {
          await pick("hk"); $("pname").value = "Knight"; update();
          pywebview.api.save_yaml = async () => ({ error: "Couldn't save Knight.yaml: Access is denied." });
          await $("save").onclick(); const saveMsg = $("status").textContent;
          window.EXPECT_ERRORS = true;
          pywebview.api.save_yaml = async () => { throw new Error("disk exploded"); };
          $("save").click(); await step(300);
          return { saveMsg, unexpected: $("status").textContent }; }""", {"hk": helpers.hand_made_forms()["hk"]})
        self.assertIn("Access is denied", r["saveMsg"])
        self.assertIn("disk exploded", r["unexpected"])


class M2LeftoverServer(unittest.TestCase):
    def test_a_server_from_an_earlier_shoreline_is_found_and_can_be_stopped(self):
        # a stand-in for ArchipelagoServer.exe that outlived a force-closed Shoreline
        server = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(60)"])
        self.addCleanup(lambda: subprocess.run(["taskkill", "/PID", str(server.pid), "/F"], capture_output=True))
        old = app._is_archipelago_server
        app._is_archipelago_server = lambda pid: pid == server.pid and server.poll() is None
        try:
            api = helpers.make_api()
            api._players, api._output = tempfile.mkdtemp(dir=helpers.TEMP_HOME), tempfile.mkdtemp(dir=helpers.TEMP_HOME)
            api._settings["server_pid"] = server.pid
            st = api.host_state()
            self.assertTrue(st["running"] and st["leftover"])
            st = ORIGINAL["host_stop"](api)
            server.wait(timeout=10)
            self.assertFalse(st["running"])
            self.assertNotIn("server_pid", api._settings)
        finally:
            app._is_archipelago_server = old

    def test_a_server_shoreline_didnt_start_is_never_touched(self):
        api = helpers.make_api()
        api._settings["server_pid"] = os.getpid()  # some other running program, not ArchipelagoServer.exe
        self.assertIsNone(api._leftover_server())
        self.assertNotIn("server_pid", api._settings)


class M3DeeplyNestedYaml(unittest.TestCase):
    def test_a_deeply_nested_file_gets_a_clear_message(self):
        folder = tempfile.mkdtemp(dir=helpers.TEMP_HOME)
        # the YAML reader itself runs out of room at both depths; Shoreline must answer with a message, not crash
        for label, body in (("lists", "[" * 1000 + "]" * 1000), ("mappings", "{a: " * 1000 + "1" + "}" * 1000),
                            ("5000 lists", "[" * 5000 + "]" * 5000)):
            with self.subTest(nested=label):
                p = os.path.join(folder, label + ".yaml")
                with open(p, "w", encoding="utf-8") as f:
                    f.write("name: a\ngame: Hollow Knight\nHollow Knight:\n  x: " + body + "\n")
                t = time.time()
                r = helpers.make_api()._read_yaml(p)
                self.assertIn("nested too deeply", r.get("error", ""))
                self.assertLess(time.time() - t, 10)


if __name__ == "__main__":
    unittest.main()
