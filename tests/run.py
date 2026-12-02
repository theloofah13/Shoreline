"""Run Shoreline's tests.

    python tests\\run.py                  basics, logic and the page (needs Microsoft Edge)
    python tests\\run.py --archipelago    also: Archipelago's generator accepts the YAMLs (needs Archipelago)
    python tests\\run.py --online         also: real downloads for tricky games (needs internet)
    python tests\\run.py --all            everything above
    python tests\\run.py --real-app       also: the built Shoreline.exe itself (opens windows on the screen;
                                         build it first with python source\\build.py)

Your settings and your Archipelago folder are never changed: see helpers.py.
"""
import os
import sys
import unittest

sys.dont_write_bytecode = True


def main():
    args = set(sys.argv[1:])
    if args - {"--archipelago", "--online", "--all", "--real-app", "-v"}:
        sys.exit(__doc__)
    if args & {"--archipelago", "--all"}:
        os.environ["SHORELINE_TEST_ARCHIPELAGO"] = "1"
    if args & {"--online", "--all"}:
        os.environ["SHORELINE_TEST_ONLINE"] = "1"
    if "--real-app" in args:
        os.environ["SHORELINE_TEST_REAL_APP"] = "1"
    here = os.path.dirname(os.path.abspath(__file__))
    sys.path.insert(0, here)
    import helpers  # noqa: F401  (switches to temporary settings before anything else loads)
    suite = unittest.defaultTestLoader.discover(here, pattern="test_*.py", top_level_dir=here)
    result = unittest.TextTestRunner(verbosity=2 if "-v" in args else 1).run(suite)
    sys.exit(0 if result.wasSuccessful() else 1)


if __name__ == "__main__":
    main()
