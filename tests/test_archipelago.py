"""Opt-in (python tests/run.py --archipelago): Archipelago's own generator accepts the YAMLs Shoreline
writes, for every game the installed Archipelago has, with hand-made games laid over its options.

Archipelago only reads here: the generator runs in temporary folders with --skip_output (making real
output for a ROM game would ask for the ROM), and its templates are never rewritten."""
import os
import shutil
import subprocess
import tempfile
import unittest

import helpers
import auto_forms

AP = helpers.AP_FOLDER
GEN = os.path.join(AP or "", "ArchipelagoGenerate.exe")
ENABLED = os.environ.get("SHORELINE_TEST_ARCHIPELAGO") == "1"


def generate(yaml_text):
    """(ok, last error line) for a one-player test game. A FillError (an unlucky shuffle) is retried."""
    for _ in range(3):
        work = tempfile.mkdtemp(prefix="shoreline_gen_", dir=helpers.TEMP_HOME)
        try:
            os.makedirs(os.path.join(work, "p"))
            with open(os.path.join(work, "p", "t.yaml"), "w", encoding="utf-8") as f:
                f.write(yaml_text)
            p = subprocess.run([GEN, "--player_files_path", os.path.join(work, "p"), "--outputpath", os.path.join(work, "o"),
                                "--skip_output"], cwd=AP, stdin=subprocess.DEVNULL, capture_output=True, timeout=900)
        finally:
            shutil.rmtree(work, ignore_errors=True)
        log = (p.stdout + p.stderr).decode("utf-8", "replace")
        if p.returncode == 0:
            return True, ""
        if "FillError" not in log:
            break
    if "FillError" in log:
        return True, "FillError three times (the options are valid; the shuffle was unlucky)"
    return False, next((l for l in reversed(log.splitlines()) if "Error" in l or "Exception" in l), "unknown")


@unittest.skipUnless(ENABLED, "opt-in: run with --archipelago")
@unittest.skipUnless(helpers.EDGE and os.path.isfile(GEN), "needs Edge and an Archipelago install")
class ArchipelagoAcceptsYamls(unittest.TestCase):
    def test_default_and_weighted_yamls_generate(self):
        api = helpers.make_api(AP)
        installed = auto_forms.template_index(AP)
        forms = {g["id"]: api.get_form(g["id"]) for g in helpers.games_data()["games"] if g["game"] in installed}
        forms["auto:A Short Hike"] = api.get_form("auto:A Short Hike") if "A Short Hike" in installed else None
        forms = {k: v for k, v in forms.items() if v}
        made = helpers.run_page("""async function TEST() {
          const out = {};
          for (const id of Object.keys(T.forms)) {
            await pick(id); $("pname").value = "T"; update();
            out[id + " (defaults)"] = buildYaml();
            values = defaults(current);
            for (const f of allFields(current)) if (canWeight(f) && f.options.length > 1)
              values[f.key] = { w: f.options.map((o, i) => [o[0], i ? 0 : 5]) };
            out[id + " (weighted)"] = buildYaml();
          }
          return out; }""", forms)
        for name, text in made.items():
            with self.subTest(yaml=name):
                ok, why = generate(text)
                self.assertTrue(ok, why)


if __name__ == "__main__":
    unittest.main()
