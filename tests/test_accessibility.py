"""Using Shoreline with only a keyboard, with a screen reader, zoomed in, or in a small window.
Found by the accessibility check on 2026-12-15. These press real keys in a hidden Edge window."""
import unittest

import helpers

FOCUS = """const e = document.activeElement, m = e.closest(".modal");
  return [m ? m.id : "page", e.id || e.dataset.key || e.dataset.id || e.className || e.tagName];"""
GAMES = """const g = (n, s) => ({ n, s, have: "", i: true, r: false, d: "https://x.example/" + n });
  pywebview.api.sheet = async () => ({ when: 1, games: [g("Alpha", "Stable"), g("Beta", "Stable"), g("Gamma", "Unstable")] });"""
HOST = """const st = { players: [["Ann", "a.yaml"], ["Bob", "b.yaml"]]
    .map(([name, file]) => ({ name, file, game: "Hollow Knight" })),
  files: ["a.yaml", "b.yaml"], dupes: [], game_file: "g.zip", running: false, port: 38281 };
  pywebview.api.host_state = async () => st;"""


@unittest.skipUnless(helpers.EDGE, "Microsoft Edge isn't installed")
class Accessibility(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        forms = {k: v for k, v in helpers.hand_made_forms().items() if k in ("hk", "sm")}
        cls.p = helpers.LivePage(forms, {"my_games": ["hk", "sm"], "names": {}, "values": {}, "last": "hk", "setups": {}})
        cls.addClassCleanup(cls.p.close)

    def setUp(self):
        self.p.resize(1280, 900)
        self.p.js("""for (const id of MODALS) if (id === "askm" && !$(id).hidden) $(id).cancel(); else closeModal(id);
          rows = null; finderSel = null; hostSel.clear(); $("fq").value = ""; await pick("hk"); return 1;""")

    def focus(self):
        return self.p.js(FOCUS)

    def open_with_enter(self, button, modal):
        self.p.js(f"$('{button}').focus(); return 1;")
        self.p.press("Enter")
        self.p.js(f"for (let i = 0; i < 60 && $('{modal}').hidden; i++) await sleep(50); await sleep(150); return 1;")

    def test_a_game_can_be_chosen_with_the_keyboard(self):
        self.p.js(GAMES + "document.querySelector('.game.add').focus(); return 1;")
        self.p.press("Enter")
        self.p.js("await sleep(300); return 1;")
        self.assertEqual(self.focus(), ["finder", "fq"])
        self.p.press("ArrowDown")
        self.assertEqual(self.focus(), ["finder", "Alpha"])
        self.p.press("ArrowDown", "ArrowDown", "ArrowDown")  # stops at the last one
        self.assertEqual(self.focus(), ["finder", "Gamma"])
        self.assertEqual(self.p.js("return $('ftable').querySelectorAll('[tabindex=\"0\"]').length;"), 1, "one stop for Tab")
        self.p.press("Home", "ArrowDown", "Enter")
        self.assertEqual(self.p.js("return [$('fdetail').querySelector('h3').textContent, "
                                   "$('ftable').querySelector('[aria-selected=true]').dataset.key];"), ["Beta", "Beta"])
        self.p.js("renderFinder(); return 1;")  # e.g. the update check finishing
        self.assertEqual(self.focus(), ["finder", "Beta"])
        self.p.press("Tab")  # on to the buttons, not through every game
        self.assertEqual(self.focus(), ["finder", "fd-add"])

    def test_players_can_be_chosen_with_the_keyboard(self):
        self.p.js(HOST + "return 1;")
        self.open_with_enter("host-open", "host")
        self.p.press("Tab", "Tab", "ArrowDown", " ")
        self.assertEqual(self.p.js("return [...hostSel];"), ["b.yaml"])
        self.assertEqual(self.focus(), ["host", "b.yaml"])
        self.p.press(" ")
        self.assertEqual(self.p.js("return [...hostSel];"), [])

    def test_the_keyboard_stays_in_the_pop_up_and_goes_back(self):
        self.p.js(HOST + "return 1;")
        for button, modal in (("host-open", "host"), ("join-open", "join"), ("remove", "askm")):
            with self.subTest(modal=modal):
                self.open_with_enter(button, modal)
                self.assertEqual(self.focus()[0], modal)
                for _ in range(25):
                    self.p.press("Tab")
                    where = self.focus()
                    self.assertTrue(where[0] == modal or where[1] == "BODY", where)  # BODY: passing the window's edge
                self.p.press("Escape")
                self.assertEqual(self.focus(), ["page", button])
        self.assertEqual(self.p.js("return document.querySelectorAll('[inert]').length;"), 0)

    def test_a_question_on_top_of_a_pop_up(self):
        self.p.js(HOST + "return 1;")
        self.open_with_enter("host-open", "host")
        self.p.js("hostSel.add('a.yaml'); $('h-remove').focus(); return 1;")
        self.p.press("Enter")
        self.assertEqual(self.focus(), ["askm", "ask-yes"])
        self.assertTrue(self.p.js("return $('host').inert;"))
        self.p.press("Escape")
        self.assertEqual(self.focus(), ["host", "h-remove"])
        self.assertFalse(self.p.js("return $('host').inert || $('host').hidden;"))

    def test_redrawing_the_page_doesnt_lose_the_keyboard(self):
        self.p.js("document.querySelector('.game[data-id=sm]').focus(); return 1;")
        self.p.press("Enter")
        self.p.js("await sleep(300); return 1;")
        self.assertEqual(self.p.js("return current.id;"), "sm")
        self.assertEqual(self.focus(), ["page", "sm"])
        ring = self.p.js("return getComputedStyle(document.activeElement).outlineColor;")
        self.assertEqual(ring, "rgb(255, 255, 255)", "the open game looks different when the keyboard is on it")
        self.p.js("$('setup-new').focus(); return 1;")
        self.p.press("Enter", "Enter")  # Duplicate…, Create: the form is drawn again
        self.p.js("await sleep(300); return 1;")
        self.assertEqual(self.p.js("return Object.keys(setupsOf('sm').saved).length;"), 2)
        self.assertEqual(self.focus(), ["page", "setup-new"])

    def test_dropdowns_say_whats_happening_and_jump_to_typed_letters(self):
        state = """const b = document.activeElement, a = b.getAttribute("aria-activedescendant");
          return [b.getAttribute("role"), b.getAttribute("aria-expanded"), a && $(a).textContent];"""
        self.p.js("""$("form").prepend(makeSelect(["Any", "Blue", "Black", "Cyan"].map(x => [x, x]), "Any", v => window.GOT = v,
          { label: "Colour" })); $("form").querySelector(".dd-btn").focus(); return 1;""")
        self.assertEqual(self.p.js(state), ["combobox", "false", None])
        self.p.press("b")
        self.assertEqual(self.p.js(state), ["combobox", "true", "Blue"])
        self.p.press("b")
        self.assertEqual(self.p.js(state)[2], "Black")
        self.p.press("Home")
        self.assertEqual(self.p.js(state)[2], "Any")
        self.p.js("await sleep(900); return 1;")
        self.p.press("b", "l", "a")
        self.assertEqual(self.p.js(state)[2], "Black")
        self.p.press("End", "Enter")
        self.assertEqual(self.p.js(state), ["combobox", "false", None])
        self.assertEqual(self.p.js("return window.GOT;"), "Cyan")

    def test_messages_are_read_out_and_controls_have_names(self):
        self.assertEqual(self.p.js("""return ["status", "fcount", "j-status", "h-pstatus", "h-gstatus", "h-room-info"]
          .filter(id => $(id).getAttribute("role") !== "status");"""), [])
        self.assertEqual(self.p.js("""return [...document.querySelectorAll("[role=dialog], [role=alertdialog]")].filter(d =>
          !d.getAttribute("aria-label") && !($(d.getAttribute("aria-labelledby")) || {}).textContent).length;"""), 0)
        names = self.p.js("return [...document.querySelectorAll('.dice')].map(d => d.getAttribute('aria-label'));")
        self.assertIn("Random: Death Link", names)
        self.assertEqual(len(names), len(set(names)))
        self.assertEqual(self.p.js("""return [...document.querySelectorAll("#form input, #form textarea")].filter(i =>
          !i.labels.length && !i.getAttribute("aria-label")).map(i => i.outerHTML);"""), [])

    def test_text_stands_out_from_its_background(self):
        """4.5:1 or more, the usual guideline (WCAG AA), for each text colour on each kind of background."""
        low = self.p.js("""const css = getComputedStyle(document.documentElement);
          const ctx = document.createElement("canvas").getContext("2d");
          const paint = (...layers) => { for (const c of layers) { ctx.fillStyle = c; ctx.fillRect(0, 0, 1, 1); }
            return [...ctx.getImageData(0, 0, 1, 1).data].slice(0, 3); };
          const light = rgb => rgb.map(v => v / 255).map(v => v <= .04045 ? v / 12.92 : ((v + .055) / 1.055) ** 2.4)
            .reduce((sum, v, i) => sum + v * [.2126, .7152, .0722][i], 0);
          const v = n => css.getPropertyValue(n).trim(), bg = s => getComputedStyle(document.querySelector(s)).backgroundColor;
          const grass = v("--grass"), low = [];
          for (const [where, layers] of [["panel", [grass, bg("#form")]], ["game", [grass, bg(".game:not(.active)")]],
              ["open game", [grass, bg(".game.active")]], ["foot", [grass, bg(".foot")]],
              ["pop-up", [grass, bg("#host > .card")]]])
            for (const text of ["--text", "--muted", "--link"]) {
              const a = light(paint(...layers)), b = light(paint(...layers, v(text)));
              const ratio = (Math.max(a, b) + .05) / (Math.min(a, b) + .05);
              if (ratio < 4.5) low.push(`${text} on ${where}: ${ratio.toFixed(2)}`);
            }
          return low;""")
        self.assertEqual(low, [])

    def test_everything_can_be_reached_in_small_windows(self):
        self.p.js(HOST + "return 1;")
        self.open_with_enter("host-open", "host")
        for w, h in ((1280, 680), (884, 521), (640, 450)):
            with self.subTest(size=(w, h)):
                self.p.resize(w, h)
                r = self.p.js("""await sleep(300); $("h-room-check").scrollIntoView({ block: "nearest" }); await sleep(100);
                  const b = $("h-room-check").getBoundingClientRect(), c = $("host-close").getBoundingClientRect();
                  return [b.bottom <= innerHeight, c.top >= 0,
                    document.elementFromPoint(b.left + 5, b.top + 5) === $("h-room-check")];""")
                self.assertEqual(r, [True, True, True])
        self.p.js("""closeModal("host"); for (const d of document.querySelectorAll("details")) d.open = true;
          await sleep(500); return 1;""")
        self.assertLessEqual(self.p.js("return document.documentElement.scrollWidth;"), 640, "no sideways scrolling at 200% zoom")


if __name__ == "__main__":
    unittest.main()
