"""The app's non-interface pieces: where files live, settings, running Archipelago's generator,
and the bits hosting needs. (The window is index.html; app.py connects the two.)"""
import json
import os
import re
import shutil
import socket
import subprocess
import sys
import tempfile
import time

APP_NAME = "Shoreline"
VERSION = "1.4.0+"  # set to the release number when releasing; "+" = changes since that release
PORT = 38281  # Archipelago's standard server port
UPLOAD_PAGE = "https://archipelago.gg/uploads"
NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)

# ---------------------------------------------------------------- paths


def app_dir():
    """Folder the .exe (or app.py) lives in."""
    if getattr(sys, "frozen", False):
        return os.path.dirname(sys.executable)
    return os.path.dirname(os.path.abspath(__file__))


def find_data_file(name):
    """A data file next to the .exe wins (so it can be updated without rebuilding), else the bundled copy."""
    candidates = [os.path.join(app_dir(), name)]
    if hasattr(sys, "_MEIPASS"):
        candidates.append(os.path.join(sys._MEIPASS, name))
    return next((p for p in candidates if os.path.isfile(p)), None)


# ---------------------------------------------------------------- settings

SETTINGS_DIR = os.path.join(os.environ.get("APPDATA", os.path.expanduser("~")), "ArchipelagoYamlMaker")
SETTINGS_FILE = os.path.join(SETTINGS_DIR, "settings.json")


DAMAGED = None  # where a damaged settings file was moved to (the app tells the person once)


def load_settings():
    """The saved settings. A file that can't be read (e.g. cut off by a crash or power cut) is moved
    aside, not overwritten, and each good start also keeps a copy as 'settings (last opened).json'."""
    global DAMAGED
    try:
        with open(SETTINGS_FILE, encoding="utf-8") as f:
            s = json.load(f, parse_constant=_bad_number)
        if not isinstance(s, dict):
            raise ValueError("not a settings file")
        try:
            shutil.copyfile(SETTINGS_FILE, os.path.join(SETTINGS_DIR, "settings (last opened).json"))
        except OSError:
            pass
    except FileNotFoundError:
        s = {}
    except (OSError, ValueError, UnicodeDecodeError):
        s = {}
        moved = os.path.join(SETTINGS_DIR, f"settings (damaged {time.strftime('%Y-%m-%d %H%M%S')}).json")
        try:
            os.replace(SETTINGS_FILE, moved)
            DAMAGED = moved
        except OSError:
            DAMAGED = SETTINGS_FILE
    # Each game remembers its own slot name. Very old versions kept one name for every game:
    # it goes to the game that was open last.
    if "names" not in s:
        old, last = s.pop("name", ""), s.get("last")
        s["names"] = {last: old} if old and last else {}
    if _repair(s) and DAMAGED is None:
        # Some parts had the wrong shape (e.g. the file was edited by hand): they were reset; keep the original.
        kept = os.path.join(SETTINGS_DIR, f"settings (damaged {time.strftime('%Y-%m-%d %H%M%S')}).json")
        try:
            shutil.copyfile(SETTINGS_FILE, kept)
            DAMAGED = kept
        except OSError:
            DAMAGED = SETTINGS_FILE
    return s


def _bad_number(name):
    """NaN / Infinity in settings.json (only from hand edits): the page can't receive them, so they count as broken."""
    raise ValueError(f"{name} isn't allowed in settings")


def _repair(s):
    """Reset the parts of the settings that don't have the shape Shoreline expects. True if any were."""
    text = lambda v: isinstance(v, str)
    table = lambda v, ok: isinstance(v, dict) and all(text(k) and ok(x) for k, x in v.items())
    setup = lambda v: isinstance(v, dict) and text(v.get("active")) and table(v.get("saved"), lambda x: isinstance(x, dict))
    color = lambda v: text(v) and re.fullmatch("#[0-9a-f]{6}", v) is not None
    shapes = {
        "my_games": lambda v: isinstance(v, list) and all(text(x) for x in v),
        "names": lambda v: table(v, text),
        "values": lambda v: table(v, lambda x: isinstance(x, dict)),
        "setups": lambda v: table(v, setup),
        "colors": lambda v: table(v, color),
        "last": lambda v: v is None or text(v),
        "ap_folder": lambda v: v is None or text(v),
        "save_dir": lambda v: v is None or text(v),
        "join_address": text,
        "host_room": text,
        "installed_from": lambda v: table(v, text),
        "installed_tag": lambda v: table(v, lambda x: x is None or text(x)),
        "auto_notes": lambda v: table(v, text),
        "server_pid": lambda v: v is None or isinstance(v, int),
    }
    entry_ok = {  # for tables: keep the good entries, drop only the broken ones
        "names": text, "values": lambda x: isinstance(x, dict), "setups": setup, "colors": color, "installed_from": text,
        "installed_tag": lambda x: x is None or text(x), "auto_notes": text,
    }
    bad = []
    for k, ok in shapes.items():
        if k not in s or ok(s[k]):
            continue
        bad.append(k)
        if k in entry_ok and isinstance(s[k], dict):
            s[k] = {key: v for key, v in s[k].items() if text(key) and entry_ok[k](v)}
        elif k == "my_games" and isinstance(s[k], list):
            s[k] = [g for g in s[k] if text(g)]
        else:
            del s[k]
    if "names" not in s:
        s["names"] = {}
    return bool(bad)


def save_settings(data):
    """Save the settings. Returns None, or what went wrong (so the person can be told)."""
    error = None
    for attempt in range(4):
        try:
            os.makedirs(SETTINGS_DIR, exist_ok=True)
            tmp = SETTINGS_FILE + ".tmp"
            with open(tmp, "w", encoding="utf-8") as f:
                json.dump(data, f, indent=2)
            os.replace(tmp, SETTINGS_FILE)  # never leaves a half-written file behind
            return None
        except OSError as e:
            error = e.strerror or str(e)
            time.sleep(0.15 * (attempt + 1))
    return f"{error} ({SETTINGS_FILE})"


# ---------------------------------------------------------------- tidying up

KEEP_BACKUPS = 5   # newest backups kept of each .apworld
KEEP_GAMES = 10    # newest generated multiworlds kept


def prune(folder, keep, key=lambda name: name):
    """Delete all but the `keep` newest files of each group in a folder (key(file name) -> group).
    Returns the names deleted. Only plain files are touched; anything that can't be deleted stays."""
    try:
        names = [n for n in os.listdir(folder) if os.path.isfile(os.path.join(folder, n))]
    except OSError:
        return []
    groups = {}
    for n in names:
        groups.setdefault(key(n), []).append(n)
    deleted = []
    for files in groups.values():
        files.sort(key=lambda n: os.path.getmtime(os.path.join(folder, n)), reverse=True)
        for n in files[keep:]:
            try:
                os.remove(os.path.join(folder, n))
                deleted.append(n)
            except OSError:
                pass
    return deleted


def backup_group(name):
    """'20261201-092429_pokemon_crystal.apworld' -> 'pokemon_crystal.apworld' (backups of one file)."""
    return re.sub(r"^\d{8}-\d{6}_", "", name)


# ---------------------------------------------------------------- Archipelago

AP_GUESSES = [r"C:\ProgramData\Archipelago", os.path.expandvars(r"%LOCALAPPDATA%\Archipelago"),
              r"C:\Program Files\Archipelago", r"C:\Archipelago"]


def find_generator(folder):
    if folder:
        exe = os.path.join(folder, "ArchipelagoGenerate.exe")
        if os.path.isfile(exe):
            return exe
    return None


def run_generator(exe, yaml_text, file_name):
    """Generate a throwaway 1-player game with this YAML. Returns (ok, log)."""
    work = tempfile.mkdtemp(prefix="apyaml_")
    try:
        players = os.path.join(work, "players")
        out = os.path.join(work, "out")
        os.makedirs(players)
        os.makedirs(out)
        with open(os.path.join(players, file_name), "w", encoding="utf-8") as f:
            f.write(yaml_text)
        proc = subprocess.run(
            [exe, "--player_files_path", players, "--outputpath", out, "--skip_output"],
            cwd=os.path.dirname(exe), stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT, timeout=600, creationflags=NO_WINDOW,
        )
        return proc.returncode == 0, proc.stdout.decode("utf-8", errors="replace")
    except subprocess.TimeoutExpired:
        return False, "Generation took longer than 10 minutes and was stopped."
    except OSError as e:
        return False, f"Couldn't start the generator: {e}"
    finally:
        shutil.rmtree(work, ignore_errors=True)


def generator_error(log):
    """The line of Archipelago's generator output that says what went wrong, or ''.
    Option problems ("OptionError: ...") explain themselves best; then Exception lines."""
    lines = log.splitlines()
    for marker in ("OptionError:", "Exception:"):
        for line in lines:
            if marker in line and "reading settings" not in line and "Encountered" not in line:
                return line.split(marker, 1)[1].strip()
    return ""


# ---------------------------------------------------------------- hosting

TOP_KEY = re.compile(r"^(name|game):\s*(.+?)\s*(?:#.*)?$")


def yaml_players(path):
    """(slot names, games) in a YAML file, read in one pass (a file can hold several players)."""
    found = {"name": [], "game": []}
    try:
        with open(path, encoding="utf-8-sig", errors="replace") as f:
            for line in f:
                m = TOP_KEY.match(line)
                if m:
                    v = m.group(2).strip()
                    if len(v) >= 2 and v[0] == v[-1] and v[0] in "'\"":
                        v = v[1:-1].replace("''", "'")
                    found[m.group(1)].append(v)
    except OSError:
        pass
    return found["name"], found["game"]


def local_ip():
    """This PC's address on the home network (no data is sent anywhere)."""
    try:
        s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        s.connect(("10.255.255.255", 1))
        ip = s.getsockname()[0]
        s.close()
        return ip
    except OSError:
        return None
