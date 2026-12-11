"""The audit agent's findings before v1.3.4 (2026-12-11): one test per fix. Temporary folders and
made-up web answers only."""
import json
import os
import subprocess
import tempfile
import unittest

import helpers
from helpers import ORIGINAL, run_page
import app
import auto_forms
import core
import worlds


def fake_web(test, answer):
    old = worlds._get
    test.addCleanup(setattr, worlds, "_get", old)
    worlds._get = lambda *a, **k: json.dumps(answer).encode()


class Rooms(unittest.TestCase):
    def test_m1_the_room_link_is_remembered_not_the_address(self):
        api = helpers.make_api(ap_folder=helpers.AP_FOLDER or helpers.TEMP_HOME)
        exe = os.path.join(api._ap_folder(), "ArchipelagoTextClient.exe")
        if not os.path.isfile(exe):  # a stand-in, so the method finds "the Text Client"
            open(exe, "w").close()
            self.addCleanup(os.remove, exe)
        started = []
        old = subprocess.Popen
        subprocess.Popen = lambda args, **k: started.append(args)
        try:
            r = ORIGINAL["open_text_client"](api, "archipelago.gg:40000", "Bob", "", "https://archipelago.gg/room/Saved")
        finally:
            subprocess.Popen = old
        self.assertTrue(r.get("ok"))
        self.assertIn("archipelago.gg:40000", started[0])                  # connects to the address...
        self.assertEqual(api._settings["join_address"], "https://archipelago.gg/room/Saved")  # ...remembers the link

    def test_l1_other_web_links_are_refused_and_capital_links_work(self):
        api = helpers.make_api()
        self.assertIn("isn't a room link", api.resolve_room("https://archipelago.gg/seed/AbC")["error"])
        self.assertEqual(api.resolve_room("localhost:38281"), {"address": "localhost:38281"})
        fake_web(self, {"last_port": 54321})
        self.assertEqual(api.resolve_room("HTTPS://Archipelago.gg/room/AbC"), {"address": "archipelago.gg:54321"})

    def test_l2_a_port_in_the_link_is_ignored(self):
        fake_web(self, {"last_port": 54321})
        self.assertEqual(helpers.make_api().host_room("https://archipelago.gg:443/room/X"), {"address": "archipelago.gg:54321"})

    def test_l3_odd_answers_from_the_website_give_a_message(self):
        for answer in ([], {"last_port": "1; rm"}, {"last_port": True}, {"last_port": 99999}, {"last_port": 0}):
            with self.subTest(answer=answer):
                fake_web(self, answer)
                self.assertIn("error", helpers.make_api().resolve_room("https://archipelago.gg/room/X"))


class Hosting(unittest.TestCase):
    def test_m2_template_names_filled_in_later_arent_duplicates(self):
        api = helpers.make_api()
        api._players, api._output = tempfile.mkdtemp(dir=helpers.TEMP_HOME), tempfile.mkdtemp(dir=helpers.TEMP_HOME)
        for f, name in (("a.yaml", "Player{number}"), ("b.yaml", "Player{number}"), ("c.yaml", "Hero{PLAYER}"),
                        ("d.yaml", "Bob"), ("e.yaml", "bob")):
            with open(os.path.join(api._players, f), "w", encoding="utf-8") as fh:
                fh.write(f"name: {name}\ngame: Hollow Knight\nHollow Knight: {{}}\n")
        self.assertEqual(api.host_state()["dupes"], ["bob"])  # real duplicates are still caught

    def test_l6_a_second_server_isnt_started(self):
        api = helpers.make_api(ap_folder=helpers.TEMP_HOME)
        api._output = tempfile.mkdtemp(dir=helpers.TEMP_HOME)
        open(os.path.join(api._output, "AP_1.zip"), "w").close()
        open(os.path.join(helpers.TEMP_HOME, "ArchipelagoServer.exe"), "w").close()
        api._running = lambda: True
        self.assertIn("already running", ORIGINAL["host_start"](api)["error"])


class OddValues(unittest.TestCase):
    def test_l7_nan_and_infinity_in_a_yaml_become_text(self):
        self.assertEqual(app._plain({"x": float("nan"), "y": float("inf"), "z": 1.5}), {"x": "nan", "y": "inf", "z": 1.5})

    def test_l7_nan_in_settings_counts_as_damaged(self):
        os.makedirs(core.SETTINGS_DIR, exist_ok=True)
        with open(core.SETTINGS_FILE, "w", encoding="utf-8") as f:
            f.write('{"my_games": ["hk"], "values": {"hk": {"x": NaN}}}')
        core.DAMAGED = None
        s = core.load_settings()
        self.assertTrue(core.DAMAGED)
        json.dumps(s, allow_nan=False)  # nothing the page can't receive
        core.DAMAGED = None

    def test_one_bad_entry_only_removes_that_entry(self):
        os.makedirs(core.SETTINGS_DIR, exist_ok=True)
        with open(core.SETTINGS_FILE, "w", encoding="utf-8") as f:
            json.dump({"names": {"hk": "Bob", "sm": 7}, "my_games": ["hk", None]}, f)
        core.DAMAGED = None
        s = core.load_settings()
        self.assertEqual(s["names"], {"hk": "Bob"})
        self.assertEqual(s["my_games"], ["hk"])
        core.DAMAGED = None


class FreeTextOptions(unittest.TestCase):
    TEMPLATE = """game: Test Game
Test Game:
  # Game Options #
  trainer_name:
    # Your trainer name. If not set to choose_in_game, must be a name not exceeding 7 characters.
    choose_in_game: 50

  map_seed:
    # You can enter a number to use as a seed, or a group name.
    random: 50

  StartLocation:
    # Choose your start location. This is currently only locked to King's Pass.
    king's_pass: 50
"""

    def test_l8_names_and_seeds_can_be_typed_one_real_choice_stays_a_dropdown(self):
        path = os.path.join(tempfile.mkdtemp(dir=helpers.TEMP_HOME), "Test Game.yaml")
        with open(path, "w", encoding="utf-8") as f:
            f.write(self.TEMPLATE)
        f = {x["key"]: x for g in auto_forms.parse_template(path, "auto:Test Game")["groups"] for x in g["fields"]}
        self.assertEqual((f["trainer_name"]["type"], f["trainer_name"]["def"]), ("text", "choose_in_game"))
        self.assertEqual((f["map_seed"]["type"], f["map_seed"]["def"]), ("text", "random"))
        self.assertEqual(f["StartLocation"]["type"], "choice")

    def test_a_random_default_survives_in_hand_made_games(self):
        hand = {"key": "boss", "type": "choice", "label": "Boss", "help": "",
                "options": [["heat_man", "Heat Man"], ["air_man", "Air Man"]], "def": "heat_man"}
        tmpl = {"key": "boss", "type": "choice", "options": [["heat_man", "Heat man"], ["air_man", "Air man"]], "def": "random"}
        field, _ = auto_forms._refresh_field(hand, tmpl)
        self.assertEqual(field["def"], "random")


@unittest.skipUnless(helpers.EDGE, "Microsoft Edge isn't installed")
class Page(unittest.TestCase):
    def test_page_fixes(self):
        r = run_page("""async function TEST() {
          window.AUTO_ANSWER = false;
          const out = {};
          // M1: the Connect box keeps the room link; the Text Client gets the address and the link to remember
          const calls = [];
          pywebview.api.resolve_room = async v => ({ address: "archipelago.gg:40000" });
          pywebview.api.open_text_client = async (...a) => { calls.push(a); return { ok: true }; };
          await pick("hk"); $("join-open").click(); await step(200);
          $("j-addr").value = "https://archipelago.gg/room/Saved"; $("j-name").value = "Bob";
          await $("j-text").onclick();
          out.box = $("j-addr").value; out.sent = calls[0];
          closeModal("join");
          // L4: an error line with no text takes no room
          $("h-gstatus").className = "status err"; $("h-gstatus").textContent = "";
          out.emptyErr = getComputedStyle($("h-gstatus")).display;
          // L5 + L3: two clicks, one lookup; a failing lookup still ends with a message
          let lookups = 0;
          pywebview.api.host_state = async () => ({ players: [], dupes: [], files: [], game_file: "AP_1.zip", running: false,
                                                   port: 38281, leftover: false, room_link: "" });
          pywebview.api.host_room = async () => { lookups++; await step(100); throw new Error("site exploded"); };
          $("host-open").click(); await step(200);
          $("h-room").value = "https://archipelago.gg/room/X";
          $("h-room-check").click(); $("h-room-check").click(); await step(400);
          out.lookups = lookups; out.roomMsg = $("h-room-info").innerText;
          // L6: double-clicking Start asks once
          let starts = 0;
          pywebview.api.host_start = async () => { starts++; await step(100); return { players: [], dupes: [], files: [],
            game_file: "AP_1.zip", running: true, port: 38281, leftover: false, room_link: "" }; };
          $("h-start").disabled = false; $("h-start").click(); $("h-start").click(); await step(300);
          out.starts = starts;
          return out; }""", {"hk": helpers.hand_made_forms()["hk"]})
        self.assertEqual(r["box"], "https://archipelago.gg/room/Saved")
        self.assertEqual(r["sent"], ["archipelago.gg:40000", "Bob", "", "https://archipelago.gg/room/Saved"])
        self.assertEqual(r["emptyErr"], "none")
        self.assertEqual(r["lookups"], 1)
        self.assertIn("Couldn't look up the room", r["roomMsg"])
        self.assertEqual(r["starts"], 1)


if __name__ == "__main__":
    unittest.main()
