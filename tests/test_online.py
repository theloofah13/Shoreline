"""Opt-in (python tests/run.py --online): the download finder on real games whose downloads are tricky.
Each .apworld is downloaded into memory only and checked to be the right game. Nothing is installed.
Uses the GitHub CLI's login if there is one (GitHub allows only 60 lookups an hour without)."""
import io
import os
import unittest
import urllib.request
import zipfile

import helpers
import worlds

ENABLED = os.environ.get("SHORELINE_TEST_ONLINE") == "1"

# sheet name, download link, a word the right .apworld's game name contains (None: must NOT be found)
CASES = [
    ("Blasphemous 2", "https://github.com/TRPG0/Archipelago/releases/tag/blas2-1.2.0", "blasphemous"),  # tag link
    ("Super Smash Bros. Melee", "https://github.com/PinkSwitch/Archipelago/releases", "melee"),         # shared fork
    ("Codename: Kids Next Door, Operation: VIDEOGAME", "https://github.com/themasterzuku-debug/knd_apworld/releases/latest",
     "kids next door"),                                                                                # inside a .zip
    ("Age of Empires IV", "https://github.com/skilliard/AOE4-Archipelago/blob/main/aoe4.apworld", "empires"),  # file link
    ("The Settlers: Heritage of Kings", "https://github.com/ZorkManu/SettlersHeritageOfKingsAPWorld/tree/main",
     "settlers"),                                                                                      # file in the repo
    ("Return of the Obra Dinn", "https://gitlab.com/obra-dinn-archipelago/world/-/releases", "obra dinn"),  # GitLab
    ("System Shock 2", "https://codeberg.org/Partatio/SS2-Apworld/releases/latest", "system shock"),      # Codeberg
    ("Space Engineers", "https://github.com/FlySniper/Archipelago/tree/Space-Engineers", None),        # fork of others
]


@unittest.skipUnless(ENABLED, "opt-in: run with --online")
class Downloads(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        token = helpers.gh_token()
        cls._orig = worlds._get

        def _get(url, timeout=30, accept=None):
            h = {"User-Agent": "ArchipelagoYamlMaker", **({"Accept": accept} if accept else {})}
            if token and url.startswith("https://api.github.com/"):
                h["Authorization"] = "Bearer " + token
            with urllib.request.urlopen(urllib.request.Request(url, headers=h), timeout=timeout) as r:
                return r.read()
        worlds._get = _get

    @classmethod
    def tearDownClass(cls):
        worlds._get = cls._orig

    def test_known_games(self):
        for name, url, word in CASES:
            with self.subTest(game=name):
                if word is None:
                    with self.assertRaises(LookupError):
                        worlds.find_download(url, name)
                    continue
                found = worlds.find_download(url, name)
                data = worlds.download_apworld(found["assets"][0][1])
                z = zipfile.ZipFile(io.BytesIO(data))
                code = "\n".join(z.read(n).decode("utf-8", "replace") for n in z.namelist() if n.endswith(".py"))
                self.assertIn(word, (worlds.find_game_name(code) or "").lower())


if __name__ == "__main__":
    unittest.main()
