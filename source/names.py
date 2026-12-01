"""Item and location names for a game, for the suggestions in boxes like "Start with these items".

- Games built into Archipelago: archipelago.gg's public list of every game's names (its "data
  package"), downloaded at most once a week and kept in the app's folder.
- Installed community games that don't need a ROM: a quick test game is generated in a temporary
  folder, and the names are read from its spoiler log. (Never for ROM games: making their output
  would ask for the ROM.) Kept until the game's .apworld changes.
- Anything else: no names, and the boxes work as before.
"""
import json
import os
import shutil
import subprocess
import tempfile
import threading
import time
import urllib.request
import zipfile

from core import NO_WINDOW

DATA_PACKAGE = "https://archipelago.gg/api/datapackage"
MAX_AGE = 7 * 24 * 3600
_lock = threading.Lock()  # one download / test game at a time


def _save(path, data):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(data, f)
    os.replace(tmp, path)


def _load(path):
    try:
        with open(path, encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError):
        return None


def _core_games(cache_dir):
    """{game: {items, locations, item_groups, location_groups}} for the games archipelago.gg knows."""
    path = os.path.join(cache_dir, "names_builtin.json")
    data = _load(path)
    if data and time.time() - data.get("when", 0) < MAX_AGE:
        return data["games"]
    try:
        req = urllib.request.Request(DATA_PACKAGE, headers={"User-Agent": "ArchipelagoYamlMaker"})
        with urllib.request.urlopen(req, timeout=60) as r:
            raw = json.load(r)
        games = {g: {"items": sorted(d.get("item_name_to_id", {})), "locations": sorted(d.get("location_name_to_id", {})),
                     "item_groups": sorted(d.get("item_name_groups", {})),
                     "location_groups": sorted(d.get("location_name_groups", {}))}
                 for g, d in raw["games"].items()}
        data = {"when": time.time(), "games": games}
        _save(path, data)
    except Exception:
        pass  # offline: an older copy still helps
    return data["games"] if data else {}


def _from_test_game(game, ap_folder, apworld_path, cache_dir):
    """Names from the spoiler log of a test game with default options (community games, no ROM)."""
    stamp = os.path.getmtime(apworld_path)
    safe = "".join(c if c.isalnum() else "_" for c in game)
    path = os.path.join(cache_dir, "names", safe + ".json")
    cached = _load(path)
    if cached and cached.get("stamp") == stamp:
        return cached["names"]
    work = tempfile.mkdtemp(prefix="shoreline_names_")
    try:
        players, out = os.path.join(work, "players"), os.path.join(work, "out")
        os.makedirs(players)
        os.makedirs(out)
        quoted = json.dumps(game)  # a JSON string is a valid YAML string
        with open(os.path.join(players, "names.yaml"), "w", encoding="utf-8") as f:
            f.write(f"name: Names\ngame: {quoted}\n{quoted}: {{}}\n")
        exe = os.path.join(ap_folder, "ArchipelagoGenerate.exe")
        subprocess.run([exe, "--player_files_path", players, "--outputpath", out, "--skip_prog_balancing"],
                       cwd=ap_folder, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                       timeout=120, creationflags=NO_WINDOW)
        zips = [f for f in os.listdir(out) if f.endswith(".zip")]
        if not zips:
            return {}
        with zipfile.ZipFile(os.path.join(out, zips[0])) as z:
            spoiler = next((n for n in z.namelist() if n.endswith("_Spoiler.txt")), None)
            text = z.read(spoiler).decode("utf-8", "replace") if spoiler else ""
    except (OSError, subprocess.SubprocessError, zipfile.BadZipFile):
        return {}
    finally:
        shutil.rmtree(work, ignore_errors=True)
    items, locations, section = set(), set(), None
    for line in text.splitlines():
        if line and not line.startswith(" ") and line.endswith(":") and ": " not in line:
            section = line[:-1]  # "Locations:", "Playthrough:", ...
        elif section == "Locations" and ": " in line:
            loc, item = line.split(": ", 1)
            locations.add(loc.strip())
            items.add(item.strip())
    if not locations:
        return {}
    names = {"items": sorted(items), "locations": sorted(locations), "item_groups": [], "location_groups": []}
    _save(path, {"stamp": stamp, "names": names})
    return names


def for_game(game, ap_folder, apworld_path, needs_rom, cache_dir):
    """{items, locations, item_groups, location_groups, complete} or {} if there's no way to know.
    complete is True when the list has every name (so a name that isn't on it is a typo)."""
    with _lock:
        core = _core_games(cache_dir).get(game)
        if core and not apworld_path:
            return {**core, "complete": True}
        if apworld_path and ap_folder and not needs_rom:
            names = _from_test_game(game, ap_folder, apworld_path, cache_dir)
            return {**names, "complete": False} if names else {}
        return {**core, "complete": False} if core else {}


def prefetch(cache_dir):
    """Refresh the built-in games' names in the background at startup, so nobody waits for it later."""
    with _lock:
        try:
            _core_games(cache_dir)
        except Exception:
            pass
