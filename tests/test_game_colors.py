"""Choosing a game's color in Shoreline: the bar on its tile and the line under its title."""
import json
import os
import unittest

import helpers
from helpers import core

LOOK = """const look = id => ({
    tile: getComputedStyle(document.querySelector(`.game[data-id="${id}"]`)).borderLeftColor,
    line: getComputedStyle(document.querySelector(".title span"), "::after").backgroundColor,
    box: $("color").value, reset: !$("color-reset").hidden });
  const choose = c => { $("color").value = c; $("color").dispatchEvent(new Event("input", { bubbles: true })); };"""
ORANGE, PURPLE = "rgb(255, 136, 0)", "rgb(136, 0, 255)"


class GameColors(unittest.TestCase):
    @unittest.skipUnless(helpers.EDGE, "Microsoft Edge isn't installed")
    def test_choosing_and_resetting(self):
        forms = {k: v for k, v in helpers.hand_made_forms().items() if k in ("hk", "balatro")}
        r = helpers.run_page("""async function TEST() {
          """ + LOOK + """
          const saved = [], out = {};
          api.save_state = async s => { saved.push(JSON.parse(JSON.stringify(s.colors))); return { ok: true }; };
          await pick("hk");
          out.before = look("hk");
          const yaml = buildYaml();
          choose("#ff8800");
          out.hk = look("hk");
          out.sameYaml = buildYaml() === yaml;
          await pick("balatro");
          out.other = look("balatro").reset;
          choose("#8800ff");
          out.balatro = look("balatro");
          out.hkTile = look("hk").tile;
          await pick("hk");
          out.back = look("hk");
          await sleep(300);
          out.saved = saved.at(-1);
          $("color-reset").click();
          out.after = look("hk");
          out.focus = document.activeElement.id;
          await sleep(300);
          out.savedAfter = saved.at(-1);
          return out;
        }""", forms, {"my_games": ["hk", "balatro"], "names": {}, "values": {}, "last": "hk", "setups": {}})
        self.assertFalse(r["before"]["reset"])
        chosen = {"tile": ORANGE, "line": ORANGE, "box": "#ff8800", "reset": True}
        self.assertEqual(r["hk"], chosen)
        self.assertTrue(r["sameYaml"])
        self.assertFalse(r["other"], "changing one game's color leaves the others alone")
        self.assertEqual(r["balatro"], {"tile": PURPLE, "line": PURPLE, "box": "#8800ff", "reset": True})
        self.assertEqual(r["hkTile"], ORANGE)
        self.assertEqual(r["back"], chosen)
        self.assertEqual(r["saved"], {"hk": "#ff8800", "balatro": "#8800ff"})
        self.assertEqual(r["after"], r["before"])
        self.assertEqual(r["focus"], "color")
        self.assertEqual(r["savedAfter"], {"balatro": "#8800ff"})

    def test_colors_are_there_next_time(self):
        helpers.make_api().save_state({"colors": {"hk": "#ff8800"}})
        with open(core.SETTINGS_FILE, encoding="utf-8") as f:
            self.assertEqual(json.load(f)["colors"], {"hk": "#ff8800"})
        self.assertEqual(helpers.make_api().get_state()["colors"], {"hk": "#ff8800"})

    def test_a_broken_color_is_dropped_and_the_rest_kept(self):
        os.makedirs(core.SETTINGS_DIR, exist_ok=True)
        with open(core.SETTINGS_FILE, "w", encoding="utf-8") as f:
            json.dump({"colors": {"hk": "#ff8800", "sm": "red;}", "x": 5}}, f)
        self.addCleanup(setattr, core, "DAMAGED", None)
        self.assertEqual(helpers.make_api().get_state()["colors"], {"hk": "#ff8800"})

    def test_a_retired_game_keeps_its_color(self):
        api = helpers.make_api()
        api._settings["colors"] = {"old": "#ff8800"}
        api._move_retired({"old": "Some Game"})
        self.assertEqual(api._settings["colors"], {"auto:Some Game": "#ff8800"})


if __name__ == "__main__":
    unittest.main()
