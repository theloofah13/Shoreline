"""How Archipelago's option templates are read (found 2026-12-03: Hollow Knight's StartLocation became a
free-text box, so a typed "dirtmouth" broke generating; "random by default" choices became number
tables), and error messages being readable (they were pale pink on yellow)."""
import os
import tempfile
import unittest

import helpers
from helpers import run_page
import auto_forms

TEMPLATE = """# Q. Template
game: Test Game
Test Game:
  # Game Options #
  StartLocation:
    # Choose your start location. This is currently only locked to King's Pass.
    king's_pass: 50

  medallion:
    # Required medallion.
    ether: 0
    bombos: 0
    quake: 0
    random: 50

  easter_egg:
    # Enter certain phrases and something special might happen.
    EMERALD SECRET: 50

  starting_items:
    # Mapping of item to amount.
    burner-mining-drill: 4
    raw-fish: 50

  death_link:
    # Die together.
    false: 0
    true: 0
    random: 50

  goal:
    # What to do.
    any: 50
    boss: 0
"""


class ReadingOptions(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        path = os.path.join(tempfile.mkdtemp(dir=helpers.TEMP_HOME), "Test Game.yaml")
        with open(path, "w", encoding="utf-8") as f:
            f.write(TEMPLATE)
        game = auto_forms.parse_template(path, "auto:Test Game")
        cls.f = {f["key"]: f for g in game["groups"] for f in g["fields"]}

    def test_a_single_choice_with_an_apostrophe_is_a_choice_not_free_text(self):
        f = self.f["StartLocation"]
        self.assertEqual(f["type"], "choice")
        self.assertEqual([o[0] for o in f["options"]], ["king's_pass"])
        self.assertEqual(f["def"], "king's_pass")

    def test_a_choice_that_is_random_by_default_is_a_choice(self):
        f = self.f["medallion"]
        self.assertEqual(f["type"], "choice")
        self.assertEqual([o[0] for o in f["options"]], ["ether", "bombos", "quake"])
        self.assertEqual(f["def"], "random")

    def test_an_on_off_option_that_is_random_by_default(self):
        self.assertEqual((self.f["death_link"]["type"], self.f["death_link"]["def"]), ("toggle", "random"))

    def test_free_text_and_real_number_tables_stay_what_they_are(self):
        self.assertEqual((self.f["easter_egg"]["type"], self.f["easter_egg"]["def"]), ("text", "EMERALD SECRET"))
        self.assertEqual(self.f["starting_items"]["type"], "numbers")
        self.assertEqual(self.f["starting_items"]["entries"], [["burner-mining-drill", 4], ["raw-fish", 50]])
        self.assertEqual((self.f["goal"]["type"], self.f["goal"]["def"]), ("choice", "any"))


@unittest.skipUnless(helpers.AP_FOLDER and os.path.isdir(os.path.join(helpers.AP_FOLDER, "Players", "Templates"))
                     and os.environ.get("SHORELINE_TEST_ARCHIPELAGO") == "1", "opt-in: run with --archipelago")
class InstalledGames(unittest.TestCase):
    def test_no_choice_is_read_as_free_text(self):
        """A text box whose default looks like a choice's name must really be free text: a seed or group name
        (default "random") or something its description says to type (a name). Otherwise it's a choice,
        like Hollow Knight's StartLocation (king's_pass), which became a text box once and broke generating."""
        idx = auto_forms.template_index(helpers.AP_FOLDER)
        for game, path in idx.items():
            for g in auto_forms.parse_template(path, "x")["groups"]:
                for f in g["fields"]:
                    if f["type"] == "text" and auto_forms.OPTION_NAME.fullmatch(f["def"]):
                        with self.subTest(game=game, option=f["key"]):
                            self.assertTrue(f["def"] == "random" or auto_forms.TYPED_TEXT.search(f["help"]),
                                            "looks like a choice, not free text")

    def test_hollow_knights_start_location_is_a_dropdown(self):
        api = helpers.make_api(helpers.AP_FOLDER)
        form = api.get_form("hk")
        f = next(f for g in form["groups"] for f in g["fields"] if f["key"] == "StartLocation")
        self.assertEqual(f["type"], "choice")


def contrast(fg, bg):
    """WCAG contrast ratio of two (r, g, b) colours."""
    def lum(c):
        ch = [x / 255 for x in c]
        ch = [x / 12.92 if x <= 0.03928 else ((x + 0.055) / 1.055) ** 2.4 for x in ch]
        return 0.2126 * ch[0] + 0.7152 * ch[1] + 0.0722 * ch[2]
    a, b = sorted((lum(fg), lum(bg)), reverse=True)
    return (a + 0.05) / (b + 0.05)


@unittest.skipUnless(helpers.EDGE, "Microsoft Edge isn't installed")
class ReadableErrors(unittest.TestCase):
    def test_error_messages_have_strong_contrast(self):
        r = run_page("""async function TEST() {
          const out = {};
          for (const id of ["status", "h-gstatus", "j-status"]) {
            const el = $(id); el.className = "status err"; el.textContent = "Couldn't generate: example";
            if (el.closest(".modal")) el.closest(".modal").hidden = false;
            const cs = getComputedStyle(el), card = getComputedStyle(el.closest(".modal > .card") || el.closest(".card"));
            out[id] = { color: cs.color, bg: cs.backgroundColor, under: card.backgroundColor };
          }
          return out; }""", helpers.hand_made_forms())
        rgba = lambda s: [float(x) for x in s[s.index("(") + 1:-1].split(",")] + [1.0]
        for where, c in r.items():
            with self.subTest(where=where):
                fg, bg, under = rgba(c["color"])[:3], rgba(c["bg"]), rgba(c["under"])
                # the card itself is see-through over the green page; the error box sits on top of both
                page = [63, 171, 65]
                card = [under[i] * under[3] + page[i] * (1 - under[3]) for i in range(3)]
                shown = [bg[i] * bg[3] + card[i] * (1 - bg[3]) for i in range(3)]
                self.assertGreaterEqual(contrast(fg, shown), 4.5, f"{c}")


if __name__ == "__main__":
    unittest.main()
