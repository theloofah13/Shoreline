"""Gaps the test-checker agent found on 2026-12-11 (planted bugs no test noticed): one test each."""
import json
import os
import tempfile
import unittest

import helpers
from helpers import run_page
import auto_forms
import core


def host_with(names):
    """An Api whose Host folder holds one YAML per name, in this order."""
    api = helpers.make_api()
    api._players, api._output = tempfile.mkdtemp(dir=helpers.TEMP_HOME), tempfile.mkdtemp(dir=helpers.TEMP_HOME)
    for i, name in enumerate(names):
        with open(os.path.join(api._players, f"{i:02}.yaml"), "w", encoding="utf-8") as f:
            f.write(f"name: {name}\ngame: Hollow Knight\nHollow Knight: {{}}\n")
    return api


class DuplicateNames(unittest.TestCase):
    def test_1_player_placeholders_in_any_case_arent_duplicates(self):
        self.assertEqual(host_with(["Hero{player}", "Hero{PLAYER}"]).host_state()["dupes"], [])

    def test_2_names_differing_only_in_capitals_are_duplicates_in_either_order(self):
        for names in (["Bob", "BOB"], ["BOB", "Bob"], ["bob", "Bob"]):
            with self.subTest(names=names):
                self.assertEqual(len(host_with(names).host_state()["dupes"]), 1)


class Settings(unittest.TestCase):
    def test_5_a_bad_remembered_room_is_reset(self):
        os.makedirs(core.SETTINGS_DIR, exist_ok=True)
        with open(core.SETTINGS_FILE, "w", encoding="utf-8") as f:
            json.dump({"host_room": 5, "join_address": [], "my_games": ["hk"]}, f)
        core.DAMAGED = None
        s = core.load_settings()
        self.assertNotIn("host_room", s)
        self.assertNotIn("join_address", s)
        self.assertEqual(s["my_games"], ["hk"])
        self.assertTrue(core.DAMAGED)
        core.DAMAGED = None


class TypedText(unittest.TestCase):
    def read(self, description):
        path = os.path.join(tempfile.mkdtemp(dir=helpers.TEMP_HOME), "Test Game.yaml")
        with open(path, "w", encoding="utf-8") as f:
            f.write(f"game: Test Game\nTest Game:\n  # Game Options #\n  ship_name:\n    # {description}\n    default_ship: 50\n")
        return next(x for g in auto_forms.parse_template(path, "auto:Test Game")["groups"] for x in g["fields"])

    def test_6_each_typing_word_makes_a_text_box_and_a_plain_description_stays_a_choice(self):
        for description in ("Enter a name for your ship.", "Type the name of your ship.",
                            "Your ship's name, up to 10 characters."):
            with self.subTest(description=description):
                self.assertEqual(self.read(description)["type"], "text")
        self.assertEqual(self.read("Pick your ship. Only one is available for now.")["type"], "choice")


@unittest.skipUnless(helpers.EDGE, "Microsoft Edge isn't installed")
class Page(unittest.TestCase):
    def test_4_7_8(self):
        r = run_page("""async function TEST() {
          window.AUTO_ANSWER = false;
          const out = {};
          // 4: the player-name note takes no room once a name is filled in
          await pick("hk"); $("pname").value = "Bob"; update();
          out.noteText = $("nameerr").textContent; out.noteDisplay = getComputedStyle($("nameerr")).display;
          // 7: a save that fails outright (not just with an error answer) still shows the red bar
          window.EXPECT_ERRORS = true;
          pywebview.api.save_state = async () => { throw new Error("disk unplugged"); };
          set("DeathLink", true); await step(400);
          out.barShown = !$("savewarn").hidden; out.barText = $("savewarn").textContent;
          // 8: Enter in the room-link box looks the room up (once)
          let lookups = 0;
          pywebview.api.host_state = async () => ({ players: [], dupes: [], files: [], game_file: null, running: false,
                                                   port: 38281, leftover: false, room_link: "" });
          pywebview.api.host_room = async () => { lookups++; return { address: "archipelago.gg:54321" }; };
          $("host-open").click(); await step(200);
          $("h-room").value = "https://archipelago.gg/room/X";
          $("h-room").dispatchEvent(new KeyboardEvent("keydown", { key: "Enter", bubbles: true })); await step(200);
          out.lookups = lookups; out.roomInfo = $("h-room-info").innerText;
          return out; }""", {"hk": helpers.hand_made_forms()["hk"]})
        self.assertEqual(r["noteText"], "")
        self.assertEqual(r["noteDisplay"], "none")
        self.assertTrue(r["barShown"])
        self.assertIn("disk unplugged", r["barText"])
        self.assertEqual(r["lookups"], 1)
        self.assertIn("archipelago.gg:54321", r["roomInfo"])


if __name__ == "__main__":
    unittest.main()
