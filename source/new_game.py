"""Start a hand-made entry for a game in games.json, drafted from Archipelago's own option list.

    python new_game.py "A Short Hike"
    python new_game.py "Pokemon Crystal" --templates   (ask Archipelago to rewrite its templates first)

The draft has every option, with Archipelago's own labels and descriptions, in Archipelago's groups.
What's left is the writing: give each option a friendly label and plain-English help, put them in a
sensible order and groups, and remove "advanced": true from the groups everyone should see.
(Choices, limits and defaults always come from the installed game when Shoreline runs, so only the
words, order and groups matter here.) Then run `python build.py --html` and try it with `python app.py`.
"""
import argparse
import difflib
import json
import os
import re
import sys

sys.dont_write_bytecode = True  # no __pycache__ folder left behind
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import auto_forms  # noqa: E402
import worlds  # noqa: E402
from build import check_games  # noqa: E402
from core import AP_GUESSES, SETTINGS_DIR, find_generator, load_settings  # noqa: E402


def ap_folder(given):
    for folder in [given, load_settings().get("ap_folder"), *AP_GUESSES]:
        if folder and find_generator(folder):
            return folder
    sys.exit("Couldn't find Archipelago. Pass its folder with --ap \"C:\\path\\to\\Archipelago\".")


def download_link(game):
    """The game's download page from the community sheet (cached by the app), or ''."""
    try:
        rows, _ = worlds.load_sheet(os.path.join(SETTINGS_DIR, "games_sheet_cache.json"))
    except Exception:
        return ""
    r = next((r for r in rows if worlds.same_game(game, r["name"])), None)
    return r["download"] if r else ""


def draft(game, folder, games):
    path = auto_forms.template_index(folder).get(game)
    if not path:
        names = sorted(auto_forms.template_index(folder))
        close = [n for n in names if game.lower() in n.lower() or n.lower() in game.lower()] or \
            difflib.get_close_matches(game, names, n=3, cutoff=0.6)
        sys.exit(f"Archipelago has no options template for {game!r}." +
                 (f" Did you mean: {', '.join(close)}?" if close else
                  " Check the spelling (it must be Archipelago's name for the game), install its APWorld, "
                  "or run again with --templates."))
    gid = re.sub(r"[^a-z0-9]+", "", game.lower())[:16] or "game"
    taken = {g["id"] for g in games}
    base, n = gid, 2
    while gid in taken:
        gid, n = f"{base}{n}", n + 1
    auto = auto_forms.parse_template(path, gid)
    used = {g.get("color") for g in games}
    color = next((c for c in auto_forms.COLORS if c not in used), auto_forms.COLORS[len(games) % len(auto_forms.COLORS)])
    custom = any(i.get("game") == game for i in worlds.installed_worlds(folder).values())
    entry = {"id": gid, "game": game, "short": game, "color": color, "tag": "APWorld" if custom else "Core AP"}
    if custom:
        link = download_link(game)
        entry["note"] = f"Needs the [{game} APWorld]({link})." if link else f"Needs the {game} APWorld."
    groups = []
    for gr in auto["groups"]:
        # Every group starts as ADVANCED (only changed options are written), so the draft's YAML stays
        # small until you decide which groups everyone should see.
        groups.append({"name": gr["name"], "advanced": True, "open": False, "fields": gr["fields"]})
    entry["groups"] = groups
    return entry


def entry_text(e):
    """The entry in games.json's layout: one option per line."""
    keys = [k for k in ("id", "game", "short", "color", "tag", "note") if k in e]
    head = [f'      "{k}": {json.dumps(e[k], ensure_ascii=False)},' for k in keys]
    out = ["    {", *head, '      "groups": [']
    for gi, gr in enumerate(e["groups"]):
        name = json.dumps(gr["name"], ensure_ascii=False)
        out.append(f'        {{"name": {name}, "advanced": true, "open": false, "fields": [')
        out += ["          " + json.dumps(f, ensure_ascii=False) + ("," if fi < len(gr["fields"]) - 1 else "")
                for fi, f in enumerate(gr["fields"])]
        out.append("        ]}" + ("," if gi < len(e["groups"]) - 1 else ""))
    out += ["      ]", "    }"]
    return "\n".join(out)


def main():
    ap = argparse.ArgumentParser(description="Draft a hand-made games.json entry from Archipelago's option list.")
    ap.add_argument("game", help="Archipelago's name for the game, e.g. \"A Short Hike\"")
    ap.add_argument("--ap", help="your Archipelago folder (found automatically if not given)")
    ap.add_argument("--templates", action="store_true", help="ask Archipelago to rewrite its option templates first")
    ap.add_argument("--games", default=os.path.join(HERE, "games.json"), help=argparse.SUPPRESS)  # for testing
    args = ap.parse_args()
    folder = ap_folder(args.ap)
    if args.templates:
        print("Asking Archipelago for its option templates (this can take a minute)…")
        auto_forms.generate_templates(folder)
    text = open(args.games, encoding="utf-8").read()
    data = json.loads(text)
    games = data["games"]
    if any(g["game"].lower() == args.game.lower() for g in games):
        sys.exit(f"{args.game} already has an entry in games.json.")
    entry = draft(args.game, folder, games)
    problems = check_games({"games": games + [entry]})
    if problems:
        sys.exit("The draft wouldn't pass build.py's checks:\n  - " + "\n  - ".join(problems))
    # Games stay in alphabetical order by name.
    i = sum(1 for g in games if g["game"].lower() < entry["game"].lower())
    starts = [m.start() for m in re.finditer(r'\n    \{\n      "id":', text)]
    if i < len(starts):
        text = text[:starts[i] + 1] + entry_text(entry) + ",\n" + text[starts[i] + 1:]
    else:
        end = text.rindex("\n    }\n  ]")
        text = text[:end + 6] + ",\n" + entry_text(entry) + text[end + 6:]
    json.loads(text)  # still valid JSON
    with open(args.games, "w", encoding="utf-8", newline="\n") as f:
        f.write(text)
    n = sum(len(g["fields"]) for g in entry["groups"])
    print(f"Added {entry['game']} to games.json (id \"{entry['id']}\"): {n} options in {len(entry['groups'])} groups.")
    print("Next: rewrite its labels and help in plain English, arrange the groups, and remove \"advanced\": true from\n"
          "the groups everyone should see. Then run `python build.py --html` and try it with `python app.py`.")


if __name__ == "__main__":
    main()
