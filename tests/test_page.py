"""The real interface (source/index.html) in headless Microsoft Edge, with a stand-in for the app's
Python side. Each test opens the page once and runs a small script in it."""
import os
import tempfile
import unittest

import helpers
from helpers import run_page


@unittest.skipUnless(helpers.EDGE, "Microsoft Edge isn't installed")
class Page(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.forms = helpers.hand_made_forms()

    def test_every_game_renders_and_writes_a_yaml(self):
        r = run_page("""async function TEST() {
          const out = {};
          for (const id of Object.keys(T.forms)) {
            await pick(id); $("pname").value = "Tester"; update();
            out[id] = { rows: document.querySelectorAll("#form .opt").length, yaml: buildYaml() };
          }
          return out; }""", self.forms)
        for gid, got in r.items():
            with self.subTest(game=gid):
                self.assertGreater(got["rows"], 5)
                self.assertIn("name: 'Tester'", got["yaml"])
                self.assertIn(f"game: '{self.forms[gid]['game']}'", got["yaml"])

    def test_yamls_open_back_exactly(self):
        """Write plain, random and weighted YAMLs, read them with the app's YAML reader, open them in the
        page again: the same YAML must come out."""
        made = run_page("""async function TEST() {
          const out = {};
          for (const id of Object.keys(T.forms)) {
            await pick(id); $("pname").value = "T"; update();
            out[id + ".plain"] = buildYaml();
            for (const f of allFields(current)) if (canRandom(f)) values[f.key] = "random";
            out[id + ".random"] = buildYaml();
            values = defaults(current);
            for (const f of allFields(current)) if (canWeight(f) && f.options.length > 1)
              values[f.key] = { w: f.options.map((o, i) => [o[0], i < 2 ? 30 + 10 * i : 0]) };
            out[id + ".weighted"] = buildYaml();
          }
          return out; }""", self.forms)
        api = helpers.make_api()
        folder = tempfile.mkdtemp(dir=helpers.TEMP_HOME)
        queue = []
        for name, text in made.items():
            path = os.path.join(folder, name + ".yaml")
            with open(path, "w", encoding="utf-8") as f:
                f.write(text)
            queue.append(api._read_yaml(path))
        back = run_page("""async function TEST() {
          const out = {};
          while (T.queue.length) { const f = T.queue[0].file; await openYaml(); await step(50); out[f] = buildYaml(); }
          return { out, dialogs: DIALOGS }; }""", self.forms, queue=queue, budget_ms=60000)
        self.assertEqual(back["dialogs"], [], "opening Shoreline's own YAMLs shouldn't need any notes")
        body = lambda t: [line for line in t.splitlines() if not line.startswith("#")]
        for name, text in made.items():
            with self.subTest(file=name):
                self.assertEqual(body(back["out"][name + ".yaml"]), body(text))

    def test_setups(self):
        r = run_page("""async function TEST() {
          window.AUTO_ANSWER = false;
          const out = {};
          const type = async v => { $("ask-input").value = v; $("ask-input").dispatchEvent(new Event("input")); await step(30); };
          const enter = async () => {
            $("ask-input").dispatchEvent(new KeyboardEvent("keydown", { key: "Enter" })); await step(100); };
          await pick("hk"); $("pname").value = "Knight"; update(); set("DeathLink", true);
          $("setup-blank").click(); await step(50); await type("hardcore"); await enter();
          out.newIsDefault = same(values, defaults(current)); out.keptSlot = $("pname").value;
          await useSetup("Main"); out.mainKept = values.DeathLink === true;
          $("setup-blank").click(); await step(50); await type("HardCore");
          out.takenMessage = $("ask-err").textContent; out.createDisabled = $("ask-yes").disabled;
          await enter(); out.stillOpen = !$("askm").hidden;
          $("ask-no").click(); await step(50);
          await pick("balatro");
          $("setup-blank").click(); await step(50); await type("hardcore");
          out.otherGameAllowed = !$("ask-yes").disabled; await enter();
          out.hk = Object.keys(setupsOf("hk").saved); out.balatro = Object.keys(setupsOf("balatro").saved);
          return out; }""", self.forms)
        self.assertTrue(r["newIsDefault"])
        self.assertEqual(r["keptSlot"], "Knight")
        self.assertTrue(r["mainKept"])
        self.assertIn('already has a setup called "hardcore"', r["takenMessage"])
        self.assertTrue(r["createDisabled"])
        self.assertTrue(r["stillOpen"])
        self.assertTrue(r["otherGameAllowed"])
        self.assertEqual(r["hk"], ["Main", "hardcore"])
        self.assertEqual(r["balatro"], ["Main", "hardcore"])

    def test_pop_up_lists_can_be_clicked_and_ok_messages_have_one_button(self):
        # a full list of matches, long enough to reach the options below the box
        items = ["Mantis_Claw", "Crystal_Heart", "Crystal_Peak_Map", "Monarch_Wings"] + [f"Crystal_{i:02}" for i in range(20)]
        names = {"hk": {"items": items,
                        "locations": [], "item_groups": [], "location_groups": [], "complete": True}}
        r = run_page("""async function TEST() {
          window.AUTO_ANSWER = false;
          const out = {};
          const clickable = list => [...list.children].map(li => { const b = li.getBoundingClientRect();
            return li.contains(document.elementFromPoint(b.left + 12, b.top + b.height / 2)); });
          const openGroup = async el => {
            const d = el.closest("details"); d.open = true; d.dispatchEvent(new Event("toggle")); await step(1200); };
          await pick("hk");
          const row = rowFor["Goal"]; await openGroup(row); row.scrollIntoView({ block: "start" });
          const dd = row.querySelector(".dd"); dd.querySelector(".dd-btn").click(); await step(400);
          out.dropdown = clickable(dd.querySelector(".dd-list")); dd.close();
          const num = [...document.querySelectorAll("#form .opt")]
            .find(r => !r.hidden && r.querySelector(".range") && r.nextElementSibling);
          await openGroup(num); num.scrollIntoView({ block: "start" });
          const ndd = num.querySelector(".dd"); ndd.querySelector(".dd-btn").click(); await step(400);
          out.numberMode = clickable(ndd.querySelector(".dd-list")); ndd.close();
          const ta = $("f_start_inventory"); await openGroup(ta); ta.scrollIntoView({ block: "start" });
          ta.focus(); ta.dispatchEvent(new Event("focus")); await step(200);
          ta.value = "crystal"; ta.setSelectionRange(7, 7); ta.dispatchEvent(new Event("input")); await step(200);
          const list = ta.parentElement.querySelector(".suggest");
          out.suggested = [...list.children].map(li => li.textContent); out.suggestions = clickable(list);
          ta.dispatchEvent(new KeyboardEvent("keydown", { key: "Enter" })); await step(50);
          out.picked = ta.value;
          ta.value = "Crystal_Heart\\nNot_Real"; ta.dispatchEvent(new Event("input")); await step(600);
          out.typoHint = ta.parentElement.querySelector(".names-hint").textContent;
          tell("hello"); await step(50);
          out.okOnly = getComputedStyle($("ask-no")).display === "none";
          return out; }""", self.forms, names=names)
        for key in ("dropdown", "numberMode", "suggestions"):
            with self.subTest(list=key):
                self.assertTrue(r[key] and all(r[key]), f"some {key} choices are covered by other options: {r[key]}")
        self.assertEqual(r["suggested"][:2], ["Crystal_Heart", "Crystal_Peak_Map"])
        self.assertEqual(len(r["suggested"]), 8)
        self.assertEqual(r["picked"], "Crystal_Heart")
        self.assertIn("Not_Real", r["typoHint"])
        self.assertTrue(r["okOnly"])


if __name__ == "__main__":
    unittest.main()
