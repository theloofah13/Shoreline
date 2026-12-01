"""Basics: the code compiles, the data files are valid, and games.json passes build.py's checks."""
import json
import os
import py_compile
import tempfile
import unittest

import helpers  # noqa: F401  (sets up the safe test environment first)
from helpers import SRC


class Basics(unittest.TestCase):
    def test_python_files_compile(self):
        out = tempfile.mkdtemp(dir=helpers.TEMP_HOME)
        for fn in os.listdir(SRC):
            if fn.endswith(".py"):
                with self.subTest(file=fn):
                    py_compile.compile(os.path.join(SRC, fn), cfile=os.path.join(out, fn + "c"), doraise=True)

    def test_json_files_are_valid(self):
        for fn in ("games.json", "rom_needs.json", "download_links.json"):
            with self.subTest(file=fn), open(os.path.join(SRC, fn), encoding="utf-8") as f:
                json.load(f)

    def test_games_json_passes_build_checks(self):
        import build
        self.assertEqual(build.check_games(helpers.games_data()), [])

    def test_retired_games_are_really_gone(self):
        data = helpers.games_data()
        ids = {g["id"] for g in data["games"]}
        for old in data.get("retired", {}):
            self.assertNotIn(old, ids, f"{old} is both a hand-made game and retired")

    def test_download_links_point_at_sheet_style_urls(self):
        import worlds
        with open(os.path.join(SRC, "download_links.json"), encoding="utf-8") as f:
            links = json.load(f)["links"]
        for name, url in links.items():
            with self.subTest(game=name):
                self.assertTrue(worlds.can_install(url), f"Shoreline can't install from {url}")

    def test_page_has_no_leftover_web_version_code(self):
        with open(os.path.join(SRC, "index.html"), encoding="utf-8") as f:
            page = f.read()
        for gone in ("localStorage", "SHEET_JSON", "GAMES_JSON", "APYamlMakerDesktop"):
            self.assertNotIn(gone, page)


if __name__ == "__main__":
    unittest.main()
