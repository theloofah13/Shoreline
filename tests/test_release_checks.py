"""Found by an independent release test on 2026-12-02: bad and unusual input, error recovery, security
and data safety, plus behaviour the other tests didn't pin down (planted bugs went unnoticed)."""
import json
import os
import tempfile
import time
import unittest
from unittest import mock

import yaml

import helpers
from helpers import run_page
import app
import build
import core


def form(fields, group=None):
    """A small made-up game for the page tests."""
    return {"id": "auto:Test", "game": "Test", "short": "Test", "auto": True,
            "groups": [{"name": "Options", **(group or {"only_changed": True}), "fields": fields}]}


class BadFiles(unittest.TestCase):
    def path(self, text):
        p = os.path.join(tempfile.mkdtemp(dir=helpers.TEMP_HOME), "x.yaml")
        with open(p, "w", encoding="utf-8") as f:
            f.write(text)
        return p

    def test_alias_bomb_is_refused_quickly(self):
        text = "name: a\ngame: Hollow Knight\nHollow Knight:\n  a: &a [x, x, x, x, x, x, x, x, x]\n"
        prev = "a"
        for i in range(1, 9):
            text += f"  b{i}: &b{i} [" + ", ".join(["*" + prev] * 9) + "]\n"
            prev = f"b{i}"
        # Read it in a separate process with a time limit, so a hang fails the test instead of hanging the run.
        import subprocess
        import sys
        code = ("import sys, json; sys.path.insert(0, sys.argv[1]); import helpers; "
                "print(json.dumps(helpers.make_api()._read_yaml(sys.argv[2])))")
        t = time.time()
        try:
            p = subprocess.run([sys.executable, "-c", code, helpers.TESTS, self.path(text)], capture_output=True,
                               text=True, timeout=30)
        except subprocess.TimeoutExpired:
            self.fail("reading an alias bomb hung for 30 seconds")
        self.assertIn("error", json.loads(p.stdout.strip().splitlines()[-1]))
        self.assertLess(time.time() - t, 20)

    def test_huge_file_is_refused(self):
        r = helpers.make_api()._read_yaml(self.path("name: a\n" + "# filler\n" * 300_000))
        self.assertIn("too big", r["error"])

    def test_options_not_written_as_options_get_a_note(self):
        r = helpers.make_api()._read_yaml(self.path("name: a\ngame: Hollow Knight\nHollow Knight: [1, 2]\n"))
        self.assertEqual(r["options"], {})
        self.assertTrue(any("aren't written as a list of options" in n for n in r["notes"]))

    def test_true_false_and_number_keys_keep_their_yaml_meaning(self):
        text = "name: a\ngame: Hollow Knight\nHollow Knight:\n  DeathLink: {true: 3, false: 1}\n  Goal: {0: 1}\n"
        r = helpers.make_api()._read_yaml(self.path(text))
        self.assertEqual(r["options"], {"DeathLink": {"true": 3, "false": 1}, "Goal": {"0": 1}})


class DamagedSettings(unittest.TestCase):
    def test_a_damaged_settings_file_is_kept_and_reported(self):
        os.makedirs(core.SETTINGS_DIR, exist_ok=True)
        with open(core.SETTINGS_FILE, "w", encoding="utf-8") as f:
            f.write('{"setups": {"hk": {"active": "Race"')  # cut off mid-write
        core.DAMAGED = None
        s = core.load_settings()
        self.assertEqual(s, {"names": {}})
        self.assertTrue(core.DAMAGED and os.path.isfile(core.DAMAGED))
        with open(core.DAMAGED, encoding="utf-8") as f:
            self.assertIn("Race", f.read())
        self.assertEqual(helpers.make_api().get_state()["settings_problem"], core.DAMAGED)
        core.DAMAGED = None

    def test_a_good_start_keeps_a_copy(self):
        core.save_settings({"my_games": ["hk"]})
        core.load_settings()
        with open(os.path.join(core.SETTINGS_DIR, "settings (last opened).json"), encoding="utf-8") as f:
            self.assertEqual(json.load(f)["my_games"], ["hk"])


class Security(unittest.TestCase):
    def test_only_web_links_reach_the_page(self):
        self.assertEqual(app._web_link("javascript:alert(1)"), "")
        self.assertEqual(app._web_link(" JaVaScRiPt:x"), "")
        self.assertEqual(app._web_link("file:///C:/x"), "")
        self.assertEqual(app._web_link("https://github.com/a/b"), "https://github.com/a/b")

    def test_only_one_shoreline_at_a_time(self):
        name = f"Local\\ShorelineTest{os.getpid()}"
        self.assertFalse(app.already_running(name))
        self.assertTrue(app.already_running(name))


class Downloads(unittest.TestCase):
    def test_oversized_downloads_are_refused(self):
        import http.server
        import io
        import threading
        import zipfile
        import worlds
        folder = tempfile.mkdtemp(dir=helpers.TEMP_HOME)
        with open(os.path.join(folder, "big.apworld"), "wb") as f:
            f.write(b"x" * 5000)
        handler = lambda *a, **k: http.server.SimpleHTTPRequestHandler(*a, directory=folder, **k)
        server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), handler)
        server.RequestHandlerClass.log_message = lambda *a: None
        threading.Thread(target=server.serve_forever, daemon=True).start()
        self.addCleanup(server.shutdown)
        url = f"http://127.0.0.1:{server.server_address[1]}/big.apworld"
        # this stand-in site is on this PC and has no certificate, so the https rule is switched off for it
        patch = mock.patch.object(worlds, "_secure", side_effect=lambda u: u)
        patch.start()
        self.addCleanup(patch.stop)
        with self.assertRaises(ValueError):
            worlds._download(url, limit=1000)
        self.assertEqual(len(worlds._download(url, limit=10_000)), 5000)
        # a file inside a .zip that would unpack to more than the limit
        buf = io.BytesIO()
        with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
            z.writestr("w.apworld", b"\0" * 50_000)
        old_remote, old_max = worlds._RemoteFile, worlds.MAX_APWORLD
        worlds._RemoteFile, worlds.MAX_APWORLD = (lambda url: io.BytesIO(buf.getvalue())), 10_000
        try:
            with self.assertRaises(ValueError):
                worlds.download_apworld("zip+https://x/pack.zip!w.apworld")
        finally:
            worlds._RemoteFile, worlds.MAX_APWORLD = old_remote, old_max

    def test_a_failed_download_leaves_the_installed_copy_alone(self):
        import worlds
        ap = tempfile.mkdtemp(dir=helpers.TEMP_HOME)
        os.makedirs(os.path.join(ap, "custom_worlds"))
        mine = os.path.join(ap, "custom_worlds", "game.apworld")
        with open(mine, "wb") as f:
            f.write(b"my working copy")
        api = helpers.make_api(ap_folder=ap)
        api._found["Game"] = ({"tag": "v2", "assets": [("game.apworld", "https://x/game.apworld", 1)]}, ap)
        old = worlds.download_apworld
        worlds.download_apworld = lambda url: (_ for _ in ()).throw(OSError("the internet went away"))
        try:
            res = helpers.ORIGINAL["install"](api, "Game")
        finally:
            worlds.download_apworld = old
        self.assertFalse(res["ok"])
        self.assertIn("internet went away", res["message"])
        with open(mine, "rb") as f:
            self.assertEqual(f.read(), b"my working copy")


class Tidying(unittest.TestCase):
    def make(self, folder, names):
        for i, n in enumerate(names):
            p = os.path.join(folder, n)
            with open(p, "w") as f:
                f.write("x")
            os.utime(p, (1_000_000 + i, 1_000_000 + i))  # later in the list = newer

    def test_only_the_newest_backups_of_each_apworld_are_kept(self):
        folder = tempfile.mkdtemp(dir=helpers.TEMP_HOME)
        a = [f"2026010{i}-000000_game.apworld" for i in range(1, 9)]
        b = ["20260101-000000_other.apworld", "20260102-000000_other.apworld"]
        self.make(folder, a + b)
        deleted = core.prune(folder, core.KEEP_BACKUPS, core.backup_group)
        self.assertEqual(sorted(deleted), a[:3])
        self.assertEqual(sorted(os.listdir(folder)), sorted(a[3:] + b))

    def test_only_the_newest_generated_games_are_kept(self):
        folder = tempfile.mkdtemp(dir=helpers.TEMP_HOME)
        games = [f"AP_{i:03}.zip" for i in range(12)]
        self.make(folder, games + ["notes.txt"])
        api = helpers.make_api()
        api._output, api._backups = folder, tempfile.mkdtemp(dir=helpers.TEMP_HOME)
        api._tidy()
        self.assertEqual(sorted(os.listdir(folder)), sorted(games[2:] + ["notes.txt"]))


class BuildChecks(unittest.TestCase):
    def test_mistakes_in_games_json_are_caught(self):
        f = lambda key, **kw: {"key": key, "label": key, "help": "", **kw}
        bad = {"games": [{"short": "Bad", "groups": [{"name": "G", "fields": [
            f("a", type="choice", options=[["x", "X"]], **{"def": "y"}),       # default isn't a choice
            f("a", type="toggle", **{"def": False}),                             # key used twice
            f("b", type="slider", **{"def": 1}),                                 # unknown type
            f("c", type="range", min=1, max=5, **{"def": 9}),                    # default outside the range
            f("d", type="toggle", **{"def": "yes"}),                             # toggle default not true/false
            f("e", type="toggle", **{"def": False}, show_if=[{"key": "nope", "eq": 1}]),  # unknown show_if key
        ]}]}]}
        self.assertEqual(len(build.check_games(bad)), 6)


@unittest.skipUnless(helpers.EDGE, "Microsoft Edge isn't installed")
class PageBehaviour(unittest.TestCase):
    def test_tricky_names_stay_text_in_the_yaml(self):
        tricky = ["123", "0x1f", "012", "1_000", "yes", "No", "null", "~", "1e3", "-", "#tag", "a: b", "'quote", '"dq"',
                  "[x]", "{x}", "&a", "*a", "!tag", "%x", "@x", "née", "1.5", ".inf", "<<", "y", "N", "on"]
        hk = helpers.hand_made_forms()["hk"]
        r = run_page("""async function TEST() {
          const names = %s, out = {};
          await pick("hk");
          for (const n of names) { $("pname").value = n; update(); out[n] = buildYaml(); }
          $("pname").value = "T"; set("start_hints", names.join("\\n")); out.__items = buildYaml();
          return out; }""" % json.dumps(tricky), {"hk": hk})
        for n in tricky:
            with self.subTest(name=n):
                self.assertEqual(yaml.safe_load(r[n])["name"], n)
        self.assertEqual(yaml.safe_load(r["__items"])["Hollow Knight"]["start_hints"], tricky)

    def test_file_names_and_odd_setup_names(self):
        r = run_page("""async function TEST() {
          window.AUTO_ANSWER = false;
          await pick("auto:Test");
          const files = ["CON", "nul", "com1", "LPT9", "name.", "Normal"].map(n => { $("pname").value = n; return fileName(); });
          const proto = setupNameProblem(setupsOf("auto:Test"), "__proto__");
          T.queue.push({ file: "__proto__.yaml", name: "A", game: "Test", gid: "auto:Test", options: {}, notes: [] });
          await openYaml();
          return { files, proto, setups: Object.keys(setupsOf("auto:Test").saved),
                   protoIntact: Object.getPrototypeOf(setupsOf("auto:Test").saved) === Object.prototype }; }""",
                     {"auto:Test": form([{"key": "x", "type": "toggle", "label": "X", "help": "", "def": False}])})
        self.assertEqual(r["files"], ["CON_.yaml", "nul_.yaml", "com1_.yaml", "LPT9_.yaml", "name.yaml", "Normal.yaml"])
        self.assertIn("can't be used", r["proto"])
        self.assertIn("Opened", r["setups"])
        self.assertTrue(r["protoIntact"])

    def test_sheet_links_that_arent_web_links_are_left_out(self):
        r = run_page("""async function TEST() {
          openModal("finder");
          showDetail({ n: "Evil", s: "", d: "javascript:x()", g: "https://ok.example/guide", p: "file:///C:/x", c: false,
                       a: false, r: null, have: "", i: false });
          return [...document.querySelectorAll("#fdetail a")].map(a => a.getAttribute("href")); }""",
                     helpers.hand_made_forms())
        self.assertEqual(r, ["https://ok.example/guide"])

    def test_damaged_settings_are_reported_on_start(self):
        state = {"my_games": [], "names": {}, "values": {}, "last": None, "setups": {},
                 "settings_problem": "C:\\somewhere\\settings (damaged).json"}
        r = run_page("async function TEST() { await step(200); return DIALOGS; }", helpers.hand_made_forms(), state=state)
        self.assertTrue(any("settings (damaged).json" in d for d in r))

    def test_goal_always_written_untouched_advanced_options_not(self):
        fields = [{"key": "goal", "type": "choice", "label": "Goal", "help": "", "options": [["a", "A"], ["b", "B"]], "def": "a"},
                  {"key": "extra", "type": "toggle", "label": "Extra", "help": "", "def": False}]
        r = run_page("""async function TEST() {
          await pick("auto:Test"); $("pname").value = "T"; update();
          const before = buildYaml(); set("extra", true);
          return { before, after: buildYaml() }; }""", {"auto:Test": form(fields)})
        self.assertIn("goal: a", r["before"])
        self.assertNotIn("extra", r["before"])
        self.assertIn("extra: true", r["after"])

    def test_hidden_options_are_hidden_and_not_written(self):
        fields = [{"key": "mode", "type": "choice", "label": "Mode", "help": "", "options": [["x", "X"], ["y", "Y"]], "def": "x"},
                  {"key": "count", "type": "range", "label": "Count", "help": "", "min": 1, "max": 9, "def": 3,
                   "show_if": [{"key": "mode", "eq": "y"}]}]
        r = run_page("""async function TEST() {
          await pick("auto:Test"); $("pname").value = "T"; update();
          const hidden = rowFor.count.hidden, yamlHidden = buildYaml();
          set("mode", "y");
          return { hidden, yamlHidden, shown: !rowFor.count.hidden, yamlShown: buildYaml() }; }""",
                     {"auto:Test": form(fields, group={"name": "Options"})})
        self.assertTrue(r["hidden"])
        self.assertNotIn("count", r["yamlHidden"])
        self.assertTrue(r["shown"])
        self.assertIn("count: 3", r["yamlShown"])

    def test_each_setup_keeps_its_own_changes(self):
        r = run_page("""async function TEST() {
          window.AUTO_ANSWER = false;
          window.SAVED = null;
          const real = pywebview.api.save_state;
          pywebview.api.save_state = async s => { window.SAVED = JSON.parse(JSON.stringify(s)); };
          await pick("hk"); set("DeathLink", true);
          $("setup-blank").click(); await step(50);
          $("ask-input").value = "Race"; $("ask-input").dispatchEvent(new Event("input")); $("ask-yes").click(); await step(100);
          set("Goal", "radiance");
          await useSetup("Main"); const mainDeath = values.DeathLink, mainGoal = values.Goal;
          await useSetup("Race"); const raceGoal = values.Goal, raceDeath = values.DeathLink;
          await step(300);
          return { mainDeath, mainGoal, raceGoal, raceDeath, saved: SAVED && SAVED.setups.hk.saved.Race.values.Goal }; }""",
                     {"hk": helpers.hand_made_forms()["hk"]})
        self.assertEqual((r["mainDeath"], r["mainGoal"]), (True, "any"))
        self.assertEqual((r["raceGoal"], r["raceDeath"]), ("radiance", False))
        self.assertEqual(r["saved"], "radiance", "the setup's change should reach the saved settings")


if __name__ == "__main__":
    unittest.main()
