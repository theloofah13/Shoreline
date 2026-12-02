"""One test per finding of the code review on 2026-12-01 (security, data loss, edge cases), so none of
them can quietly come back. The 'internet' here is made up: worlds._get serves fixed answers."""
import io
import json
import os
import tempfile
import unittest
import zipfile

import helpers
import app
import worlds


def apworld_bytes(game, extra=None):
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        z.writestr("w/archipelago.json", json.dumps({"game": game, **(extra or {})}))
        z.writestr("w/__init__.py", f"game = {game!r}")
    return buf.getvalue()


class Patched(unittest.TestCase):
    """Swap functions in worlds for the length of one test."""

    def patch(self, **funcs):
        for name, f in funcs.items():
            old = getattr(worlds, name)
            self.addCleanup(setattr, worlds, name, old)
            setattr(worlds, name, f)

    def rel(self, name, files, pre=False):
        return worlds._release(name, name, "2026-01-01", pre, [(f, "https://x/" + f, 1) for f in files])


class WrongGameProtection(Patched):
    def test_1_fork_with_only_another_games_release(self):
        """A fork whose only release is another game's must not hand it out."""
        self.patch(apworld_game=lambda url: "Super Smash Bros. Melee")
        with self.assertRaises(LookupError):
            worlds._choose([self.rel("v0.4", ["melee.apworld"]), self.rel("v0.3", ["melee.apworld"])],
                           "Some Other Game", "", "r", "p", is_fork=lambda: True)

    def test_1b_fork_with_its_own_game_under_another_name(self):
        """...but a fork that only releases this game, under a short name, is fine (checked inside)."""
        self.patch(apworld_game=lambda url: "KH Days")
        got = worlds._choose([self.rel("V0.4", ["khdays.apworld"])], "Kingdom Hearts 358/2 Days", "", "r", "p",
                             is_fork=lambda: True)
        self.assertEqual(got["assets"][0][0], "khdays.apworld")

    def test_2_repo_files_in_a_fork_must_be_this_game(self):
        self.patch(apworld_game=lambda url: "Other Game")
        files = [("worlds/other_game.apworld", "https://x/other_game.apworld", 1)]
        with self.assertRaises(LookupError):
            worlds._repo_files("r", files, "My Game", "p", is_fork=lambda: True)

    def test_3_zips_in_a_fork_must_be_this_game(self):
        self.patch(zip_apworlds=lambda url: [("OtherGame.apworld", 1)], apworld_game=lambda url: "Other Game")
        rels = [worlds._release("OtherGame v2", "v2", "", False, [("OtherGame.zip", "https://x/OtherGame.zip", 1)])]
        with self.assertRaises(LookupError):
            worlds._choose(rels, "My Game", "", "r", "p", is_fork=lambda: True)

    def test_4_whole_words_only(self):
        m = worlds._mentions
        self.assertFalse(m("Keys v1", "Ys"))
        self.assertFalse(m("Celeste 64 v1.2", "Celeste"))
        self.assertTrue(m("Celeste v0.3", "Celeste"))
        self.assertFalse(m("Blasphemous 2 v1.0", "Blasphemous"))
        self.assertTrue(m("Blasphemous 2 Apworld 1.2.0", "Blasphemous 2"))
        self.assertTrue(m("Slay the Spire II 1.0", "Slay the Spire 2"))

    def test_5_brackets_in_the_name(self):
        self.assertTrue(worlds._mentions("Mother 0.0.1", "Mother (Earthbound Beginnings)"))

    def test_loose_game_names(self):
        same = worlds.same_game_loose
        self.assertTrue(same("KH Days", "Kingdom Hearts 358/2 Days"))
        self.assertTrue(same("Sonic the Hedgehog 1", "Sonic the Hedgehog"))
        self.assertTrue(same("Final Fantasy 12 Open World", "Final Fantasy XII: Open World"))
        self.assertTrue(same("The Legend of Zelda: Four Swords Adventures", "The Legend of Zelda: Four Swords Adventure"))
        self.assertFalse(same("Pokemon Emerald", "Pokemon Crystal"))
        self.assertFalse(same("Celeste 64", "Celeste"))
        self.assertFalse(same("Wargroove 2", "Space Engineers"))


class FakeSite(Patched):
    """worlds._get answering from a dict of URL fragments -> JSON."""

    def serve(self, answers):
        asked = []

        def _get(url, timeout=30, accept=None):
            asked.append(url)
            for frag, body in answers.items():
                if frag in url:
                    return json.dumps(body).encode()
            raise OSError("not served: " + url)
        self.patch(_get=_get)
        return asked

    def test_9_branch_links_use_that_branch(self):
        asked = self.serve({"/releases?": [], "/repos/o/Archipelago/git/trees/": {"tree": [
                            {"path": "mother.apworld", "type": "blob", "size": 5}]},
                            "/repos/o/Archipelago": {"fork": True, "default_branch": "main"}})
        got = worlds.find_download("https://github.com/o/Archipelago/tree/mother", "Mother (Earthbound Beginnings)")
        self.assertTrue(any("/git/trees/mother" in u for u in asked), asked)
        self.assertIn("/raw/mother/", got["assets"][0][1])

    def test_10_gitlab_file_lists_are_read_to_the_end(self):
        page1 = [{"path": f"worlds/f{i}.py", "type": "blob"} for i in range(100)]
        page2 = [{"path": "worlds/mygame.apworld", "type": "blob"}]
        self.serve({"/releases": [], "page=1&": page1, "page=2&": page2, "/projects/a%2Fb": {"default_branch": "main"}})
        got = worlds.find_download("https://gitlab.com/a/b/-/releases", "My Game")
        self.assertEqual(got["assets"][0][0], "mygame.apworld")


class Updates(unittest.TestCase):
    def test_6_version_comes_from_the_end_of_the_tag(self):
        found = {"tag": "blas2-1.2.0", "published": "2026-01-01"}
        self.assertFalse(worlds.release_is_newer(found, {"world_version": "1.2.0"}, "x"))
        self.assertTrue(worlds.release_is_newer({"tag": "blas2-1.3.0"}, {"world_version": "1.2.0"}, "x"))
        self.assertEqual(worlds._tag_version("kh2-v3"), (3,))

    def test_7_a_game_without_a_usable_download_still_lets_the_check_be_saved(self):
        api = helpers.make_api(ap_folder=tempfile.mkdtemp(dir=helpers.TEMP_HOME))
        api._rows = [{"name": "Game", "pr": "", "download": "https://github.com/a/b/releases"}]
        api._answers_for = lambda r: ("Installed", False, {"file": "game.apworld", "game": "Game"})
        old = worlds.find_download
        worlds.find_download = lambda *a: (_ for _ in ()).throw(LookupError("no_apworld"))
        try:
            self.assertEqual(api.check_updates(force=True), {})
        finally:
            worlds.find_download = old
        self.assertTrue(os.path.isfile(api._UPDATES), "the 12-hour cache should be saved")


class Install(unittest.TestCase):
    def test_8_update_with_a_new_file_name_leaves_one_copy(self):
        ap = tempfile.mkdtemp(dir=helpers.TEMP_HOME)
        cw = os.path.join(ap, "custom_worlds")
        os.makedirs(cw)
        with open(os.path.join(cw, "sonic1-0.5.0.apworld"), "wb") as f:
            f.write(apworld_bytes("Sonic the Hedgehog 1"))
        with open(os.path.join(cw, "other.apworld"), "wb") as f:
            f.write(apworld_bytes("Another Game"))
        api = helpers.make_api(ap_folder=ap)
        api._found["Sonic the Hedgehog"] = ({"tag": "v0.6.0", "assets": [("sonic1-0.6.0.apworld", "https://x/new", 1)]}, ap)
        old = worlds.download_apworld
        worlds.download_apworld = lambda url: apworld_bytes("Sonic the Hedgehog 1")
        try:
            res = helpers.ORIGINAL["install"](api, "Sonic the Hedgehog")
        finally:
            worlds.download_apworld = old
        self.assertTrue(res["ok"], res)
        self.assertEqual(sorted(os.listdir(cw)), ["other.apworld", "sonic1-0.6.0.apworld"])
        self.assertTrue(any(f.endswith("sonic1-0.5.0.apworld") for f in os.listdir(api._backups)))


if __name__ == "__main__":
    unittest.main()
