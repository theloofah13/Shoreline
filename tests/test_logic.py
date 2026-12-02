"""Logic that needs no internet and no Archipelago: layering hand-made games, picking downloads, update
checks, ROM checks, reading YAML files, and moving retired games' settings."""
import io
import json
import os
import tempfile
import unittest
import zipfile

import helpers
import app
import auto_forms
import worlds


def field(key, type_, **kw):
    return {"key": key, "type": type_, "label": key, "help": "", **kw}


class Layering(unittest.TestCase):
    """A hand-made game laid over Archipelago's option list (auto_forms.layer)."""

    def setUp(self):
        self.hand = {"id": "g", "game": "G", "groups": [
            {"name": "Main", "fields": [
                field("goal", "choice", options=[["a", "Plan A"], ["b", "Plan B"]], def_="a"),
                field("gone", "toggle", **{"def": False}),
                field("count", "range", min=1, max=5, **{"def": 2}),
                field("start", "toggle", **{"def": False}, show_if=[{"key": "gone", "eq": True}]),
                field("pick", "multi", options=["x", "y"], **{"def": []}),
            ]}]}
        for f in self.hand["groups"][0]["fields"]:
            if "def_" in f:
                f["def"] = f.pop("def_")
        self.auto = {"groups": [{"name": "Options", "fields": [
            field("goal", "choice", options=[["b", "B"], ["c", "C new"]], **{"def": "b"}),
            field("count", "range", min=0, max=10, **{"def": 3}),
            field("start", "text_list", **{"def": ""}),   # was on/off, now a list
            field("pick", "text_list", **{"def": ""}),    # same kind of value as checkboxes
            field("brand_new", "toggle", **{"def": True}),
            field("start_hints", "text_list", **{"def": ""}),
        ]}]}

    def layered(self):
        game, changes = auto_forms.layer(self.hand, self.auto)
        return {f["key"]: f for g in game["groups"] for f in g["fields"]}, game, changes

    def test_facts_come_from_archipelago_words_from_hand(self):
        f, _, _ = self.layered()
        self.assertEqual([o[0] for o in f["goal"]["options"]], ["b", "c"])
        self.assertEqual(f["goal"]["options"][0][1], "Plan B")      # hand-made label kept
        self.assertEqual(f["goal"]["def"], "b")
        self.assertEqual((f["count"]["min"], f["count"]["max"], f["count"]["def"]), (0, 10, 3))

    def test_removed_options_disappear_and_new_ones_appear(self):
        f, game, changes = self.layered()
        self.assertNotIn("gone", f)
        self.assertEqual(changes["dropped"], ["gone"])
        self.assertIn("brand_new", f)
        more = next(g for g in game["groups"] if g["name"] == "More options")
        self.assertTrue(more["advanced"])

    def test_changed_kind_uses_archipelagos_version(self):
        f, _, changes = self.layered()
        self.assertEqual(f["start"]["type"], "text_list")
        self.assertIn("start", changes["replaced"])
        self.assertTrue(f["start"]["advanced"])
        self.assertEqual(f["pick"]["type"], "multi")                  # lists stay as checkboxes

    def test_show_if_on_a_removed_option_is_dropped(self):
        f, _, _ = self.layered()
        self.assertNotIn("show_if", f["start"])

    def test_number_dropdown_keeps_only_allowed_choices(self):
        self.hand["groups"][0]["fields"].append(
            field("cost", "choice", options=[["vanilla", "Normal"], [90, "Random"], [999, "Too big"]], **{"def": "vanilla"}))
        self.auto["groups"][0]["fields"].append(
            field("cost", "range", min=0, max=240, **{"def": "vanilla"}, specials=[["vanilla", -1]]))
        f, _, _ = self.layered()
        self.assertEqual([o[0] for o in f["cost"]["options"]], ["vanilla", 90])
        self.assertEqual(f["cost"]["def"], "vanilla")


class Downloads(unittest.TestCase):
    """Choosing what to download, without the internet (worlds._choose with made-up releases)."""

    def rel(self, name, files, pre=False):
        return worlds._release(name, name, "2026-01-01", pre, [(f, "https://x/" + f, 1) for f in files])

    def test_release_that_mentions_the_game_wins(self):
        rels = [self.rel("Other Game 2.0", ["other.apworld"]), self.rel("My Game 1.0", ["mygame.apworld"])]
        got = worlds._choose(rels, "My Game", "", "repo", "page")
        self.assertEqual(got["assets"][0][0], "mygame.apworld")

    def test_stable_release_before_prerelease(self):
        rels = [self.rel("My Game 2.0 beta", ["mygame.apworld"], pre=True), self.rel("My Game 1.0", ["mygame.apworld"])]
        self.assertEqual(worlds._choose(rels, "My Game", "", "r", "p")["release"], "My Game 1.0")

    def test_shared_fork_never_hands_out_another_games_file(self):
        rels = [self.rel("Wargroove 2 fixes", ["wargroove2.apworld"]), self.rel("Votes", ["votipelago.apworld"])]
        old = worlds.apworld_game
        worlds.apworld_game = lambda url: "Wargroove 2" if "wargroove" in url else "Votipelago"
        try:
            with self.assertRaises(LookupError):
                worlds._choose(rels, "Space Engineers", "", "r", "p", is_fork=lambda: True)
        finally:
            worlds.apworld_game = old

    def test_shared_fork_finds_the_game_by_file_name(self):
        rels = [self.rel("Castlevania", ["cv_por.apworld"]), self.rel("Melee 1.2", ["melee.apworld"])]
        got = worlds._choose(rels, "Super Smash Bros. Melee", "", "r", "p", is_fork=lambda: True)
        self.assertEqual(got["assets"][0][0], "melee.apworld")

    def test_one_game_repo_with_renamed_files_still_works(self):
        rels = [self.rel("Polishing", ["sonic1.apworld"]), self.rel("Old", ["sonic1-0.5.0-fixed.apworld"])]
        # not a fork: one file name throughout means a repo made for this game
        got = worlds._choose(rels, "Sonic the Hedgehog", "", "r", "p", is_fork=lambda: False)
        self.assertEqual(got["assets"][0][0], "sonic1.apworld")
        # a fork: only after checking the game inside the file
        old = worlds.apworld_game
        worlds.apworld_game = lambda url: "Sonic the Hedgehog 1"
        try:
            got = worlds._choose(rels, "Sonic the Hedgehog", "", "r", "p", is_fork=lambda: True)
        finally:
            worlds.apworld_game = old
        self.assertEqual(got["assets"][0][0], "sonic1.apworld")

    def test_can_install(self):
        yes = ["https://github.com/a/b/releases", "https://gitlab.com/a/b/-/releases", "https://codeberg.org/a/b/releases",
               "https://example.com/x/game.apworld", "https://git.example.com/a/b/releases"]
        no = ["https://discord.com/channels/1/2", "https://someone.itch.io/game", "", "not a link"]
        for u in yes:
            self.assertTrue(worlds.can_install(u), u)
        for u in no:
            self.assertFalse(worlds.can_install(u), u)

    def test_hand_found_links_replace_the_sheets(self):
        path = os.path.join(tempfile.mkdtemp(dir=helpers.TEMP_HOME), "links.json")
        with open(path, "w", encoding="utf-8") as f:
            json.dump({"links": {"Game A": "https://github.com/a/a/releases"}}, f)
        rows = worlds.apply_link_fixes([{"name": "Game A", "download": "https://discord.com/x"},
                                        {"name": "Game B", "download": "keep"}], path)
        self.assertEqual([r["download"] for r in rows], ["https://github.com/a/a/releases", "keep"])

    def test_update_check_rules(self):
        F = lambda tag, pub="2026-01-01": {"tag": tag, "published": pub}
        self.assertTrue(worlds.release_is_newer(F("v1.3.0"), {"world_version": "1.2.0"}, "x"))
        self.assertFalse(worlds.release_is_newer(F("v1.2.0"), {"world_version": "1.2.0"}, "x"))
        self.assertTrue(worlds.release_is_newer(F("v2"), {}, "x", installed_tag="v1"))
        self.assertFalse(worlds.release_is_newer(F("v2"), {}, "x", installed_tag="v2"))


class RomCheck(unittest.TestCase):
    def apworld(self, files):
        buf = io.BytesIO()
        with zipfile.ZipFile(buf, "w") as z:
            for name, text in files.items():
                z.writestr(name, text)
        return buf.getvalue()

    def test_patching_code_means_a_rom(self):
        data = self.apworld({"g/__init__.py": "class P(APProcedurePatch): pass"})
        self.assertTrue(worlds.apworld_needs_rom(data))

    def test_a_dolphin_in_a_location_list_is_not_an_emulator(self):
        data = self.apworld({"yoku/LocationTable.py": '"dolphin slug jump": LocationData(1)',
                             "yoku/__init__.py": "game = 'Yoku'"})
        self.assertFalse(worlds.apworld_needs_rom(data))


class OpeningYaml(unittest.TestCase):
    """app.Api._read_yaml: what the page gets when you open a YAML file."""

    def read(self, text):
        path = os.path.join(tempfile.mkdtemp(dir=helpers.TEMP_HOME), "Friend.yaml")
        with open(path, "w", encoding="utf-8") as f:
            f.write(text)
        return helpers.make_api()._read_yaml(path)

    def test_a_normal_yaml(self):
        r = self.read("name: Jay\ngame: Hollow Knight\nHollow Knight:\n  Goal: any\n  DeathLink: true\n")
        self.assertEqual((r["file"], r["name"], r["game"], r["gid"]), ("Friend.yaml", "Jay", "Hollow Knight", "hk"))
        self.assertEqual(r["options"], {"Goal": "any", "DeathLink": True})
        self.assertEqual(r["notes"], [])

    def test_several_players_triggers_and_a_random_game(self):
        r = self.read("name: A\ngame: {Hollow Knight: 80, Balatro: 20}\nHollow Knight:\n  Goal: any\n  triggers: []\n"
                      "Balatro: {}\n---\nname: B\ngame: Balatro\n")
        self.assertEqual(r["game"], "Hollow Knight")
        self.assertNotIn("triggers", r["options"])
        self.assertEqual(len(r["notes"]), 3)

    def test_a_game_that_isnt_installed(self):
        self.assertIn("isn't installed", self.read("name: A\ngame: Not A Real Game\nNot A Real Game: {}\n")["error"])

    def test_not_a_yaml(self):
        self.assertIn("error", self.read("{{{ not yaml"))
        self.assertIn("error", self.read("- just\n- a list\n"))


class RetiredGames(unittest.TestCase):
    def test_saved_settings_move_to_the_regular_form(self):
        api = helpers.make_api()
        api._settings.update({"my_games": ["old", "hk"], "values": {"old": {"x": 1}}, "names": {"old": "Jay"},
                              "setups": {"old": {"active": "Main", "saved": {}}}, "last": "old"})
        api._move_retired({"old": "Some Game"})
        s = api._settings
        self.assertEqual(s["my_games"], ["auto:Some Game", "hk"])
        self.assertEqual(s["values"], {"auto:Some Game": {"x": 1}})
        self.assertEqual(s["names"], {"auto:Some Game": "Jay"})
        self.assertIn("auto:Some Game", s["setups"])
        self.assertEqual(s["last"], "auto:Some Game")


class SavedState(unittest.TestCase):
    def test_state_round_trip_in_the_temporary_settings(self):
        api = helpers.make_api()
        state = {"my_games": ["hk"], "names": {"hk": "Jay"}, "values": {"hk": {"DeathLink": True}}, "last": "hk",
                 "setups": {"hk": {"active": "Race", "saved": {"Race": {"name": "Jay", "values": {}}}}}}
        api.save_state(state)
        again = helpers.make_api().get_state()
        for k in state:
            self.assertEqual(again[k], state[k])

    def test_hand_made_game_without_archipelago_uses_its_own_form(self):
        form = helpers.make_api().get_form("hk")
        self.assertTrue(form["groups"])
        self.assertIn("couldn't be checked", form["note"])


if __name__ == "__main__":
    unittest.main()
