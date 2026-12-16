"""Shoreline, a YAML maker for Archipelago (desktop version).

The window is index.html shown with pywebview, which uses the Edge engine built into Windows.
The page asks this file for everything a browser can't do itself:
reading Archipelago's templates, installing APWorlds, saving files, checking YAMLs and hosting.

Run with `python app.py`, or build the .exe with `python build.py`.
"""
import copy
import glob
import json
import os
import re
import shutil
import subprocess
import threading
import time
import urllib.parse
import webbrowser

import webview
import yaml

import applog
import auto_forms
import item_names
import worlds
import core
from applog import log
from core import (APP_NAME, AP_GUESSES, NO_WINDOW, PORT, SETTINGS_DIR, UPLOAD_PAGE, find_data_file, find_generator,
                  generator_error, load_settings, local_ip, run_generator, save_settings, yaml_players)

NETWORK_ERROR = ("Couldn't reach the download site. Check your internet, or try again later (GitHub limits how often "
                 "it can be asked without an account).")


TOO_DEEP = "That file is nested too deeply (lists inside lists, hundreds of levels down) to be a player's YAML."


# https://archipelago.gg/room/<id> (any letter case; a port in the link is ignored)
ROOM_LINK = re.compile(r"https?://([^/:\s]+)(?::\d+)?/room/([\w-]+)", re.I)


def _plain(value, budget=None):
    """A YAML value as plain JSON-able data (keys become text, dates text...). YAML can repeat a part
    many times with aliases (&a / *a), so a small file can unfold into billions of values: stop at
    200,000 by raising ValueError."""
    budget = budget if budget is not None else [200_000]
    budget[0] -= 1
    if budget[0] < 0:
        raise ValueError("too big")
    if isinstance(value, dict):
        return {(k if isinstance(k, str) else json.dumps(k) if isinstance(k, (bool, type(None))) else str(k)):
                _plain(v, budget) for k, v in value.items()}
    if isinstance(value, (list, tuple, set)):
        return [_plain(v, budget) for v in value]
    if isinstance(value, float) and value != value or value in (float("inf"), float("-inf")):
        return str(value)  # .nan / .inf: the page's JSON can't carry them
    if value is None or isinstance(value, (bool, int, float, str)):
        return value
    return str(value)


def _is_archipelago_server(pid):
    """Is this process id a running ArchipelagoServer.exe? (Checks the name, since ids get reused.)"""
    try:
        out = subprocess.run(["tasklist", "/FI", f"PID eq {int(pid)}", "/FO", "CSV", "/NH"], capture_output=True,
                             text=True, timeout=10, creationflags=NO_WINDOW).stdout
    except (OSError, subprocess.SubprocessError, ValueError):
        return False
    return out.lower().startswith('"archipelagoserver.exe"')


def _web_link(url):
    """Only http(s) links reach the page (the sheet is edited by many people)."""
    url = str(url or "").strip()
    return url if re.match(r"https?://", url, re.I) else ""


def _path(result):
    """pywebview's dialogs return a path, a list of paths, or None."""
    if not result:
        return None
    return result if isinstance(result, str) else result[0]


class Api:
    """Everything here can be called from the page as `pywebview.api.<name>(...)`. Each call runs on
    its own thread, so slow ones (installing, generating) don't freeze the window.
    (Names starting with _ are private: pywebview doesn't show them to the page.)"""

    def __init__(self, library, glossary=(), retired=None):
        self._settings = load_settings()
        self._lock = threading.Lock()
        self._window = None
        self._library = library                          # the hand-made forms (games.json)
        self._glossary = list(glossary)
        self._move_retired(retired or {})
        self._by_name = {g["game"].lower(): g["id"] for g in library}
        self._rom_list = worlds.load_rom_list(find_data_file("rom_needs.json") or "")
        self._rows, self._when, self._curated = None, 0, {}
        self._installed, self._answers, self._rom_scan = {}, {}, {}
        self._found = {}                                  # sheet name -> (download info, folder) while installing
        self._server = None
        self._backups = os.path.join(SETTINGS_DIR, "apworld_backups")
        self._players = os.path.join(SETTINGS_DIR, "multiworld", "players")
        self._output = os.path.join(SETTINGS_DIR, "multiworld", "output")

    # ------------------------------------------------------------ helpers
    def _move_retired(self, retired):
        """Hand-made games that were taken out of games.json ("retired": {id: game}) become regular games
        ("auto:<game>"): their saved options, slot names and setups move along, so nothing is lost."""
        s, changed = self._settings, False
        for old, game in retired.items():
            new = f"auto:{game}"
            for k in ("values", "names", "setups", "colors"):
                d = s.get(k)
                if isinstance(d, dict) and old in d:
                    d.setdefault(new, d[old])
                    del d[old]
                    changed = True
            games = s.get("my_games", [])
            if old in games:
                s["my_games"] = list(dict.fromkeys(new if g == old else g for g in games))
                changed = True
            if s.get("last") == old:
                s["last"] = new
                changed = True
        if changed:
            self._save()

    def _save(self):
        with self._lock:
            save_settings(self._settings)

    def _js(self, fn, *args):
        """Call a function in the page (e.g. to show progress while something slow runs)."""
        try:
            self._window.evaluate_js(f"{fn}(...{json.dumps(list(args))})")
        except Exception:
            pass

    def _ap_folder(self):
        folder = self._settings.get("ap_folder")
        if find_generator(folder):
            return folder
        for guess in AP_GUESSES:
            if find_generator(guess):
                self._settings["ap_folder"] = guess
                self._save()
                return guess
        return None

    def _id_for_game(self, name):
        """A hand-made form's id if we have one for this Archipelago game name, else 'auto:<name>'."""
        return self._by_name.get(name.lower(), f"auto:{name}")

    # ------------------------------------------------------------ the page's saved state
    def get_state(self):
        s = self._settings
        return {"my_games": s.get("my_games", []), "names": s.get("names", {}), "values": s.get("values", {}),
                "last": s.get("last"), "setups": s.get("setups", {}), "colors": s.get("colors", {}),
                "ap_folder": self._ap_folder(),
                "settings_problem": core.DAMAGED}

    def save_state(self, state):
        with self._lock:
            for k in ("my_games", "names", "values", "last", "setups", "colors"):
                if k in state:
                    self._settings[k] = state[k]
            error = save_settings(self._settings)
        if error:
            log.error("Saving settings failed: %s", error)
        return {"error": error} if error else {"ok": True}

    def get_library(self):
        """What the page shows before a game is opened: the glossary and the hand-made games' names."""
        return {"glossary": self._glossary,
                "games": [{k: g.get(k) for k in ("id", "game", "short", "tag", "color")} for g in self._library]}

    def _fresh_template(self, game):
        """The path of Archipelago's template for this game, asking Archipelago to rewrite its
        templates first if the game's APWorld (or Archipelago itself) is newer than the template."""
        folder = self._ap_folder()
        if not folder:
            return None
        path = auto_forms.template_index(folder).get(game)
        if not self._installed:
            self._refresh_installed()
        newest = [os.path.join(folder, "ArchipelagoGenerate.exe")] + \
                 [os.path.join(folder, "custom_worlds", i["file"]) for i in self._installed.values() if i.get("game") == game]
        try:
            stale = path and os.path.getmtime(path) < max(os.path.getmtime(p) for p in newest if os.path.exists(p))
        except (OSError, ValueError):
            stale = False
        if stale:
            self._js("setStatus", "Getting this game's latest options from Archipelago… this can take a minute.", "muted")
            try:
                auto_forms.generate_templates(folder)
            except Exception:  # the older template still beats nothing
                log.exception("Archipelago couldn't rewrite its option templates")
            path = auto_forms.template_index(folder).get(game, path)
        return path

    def get_form(self, gid):
        """The options form for a game. Hand-made games are laid over Archipelago's template, so their
        options always match the installed version; other games are built from the template alone."""
        gid = str(gid)
        hand = next((g for g in self._library if g["id"] == gid), None)
        if hand:
            path = self._fresh_template(hand["game"])
            try:
                if path:
                    game, _ = auto_forms.layer(copy.deepcopy(hand), auto_forms.parse_template(path, gid))
                    return game
            except Exception:
                log.exception("Reading the options of %s failed", hand["game"])
            # Archipelago doesn't have this game (yet): the hand-made form as written.
            game = copy.deepcopy(hand)
            game["note"] = (game.get("note", "") + "\n\nThis game isn't installed in your Archipelago, so its options "
                            "couldn't be checked against the latest version.").strip()
            return game
        if not gid.startswith("auto:"):
            return None
        path = self._fresh_template(gid[5:])
        if not path:
            return None
        try:
            game = auto_forms.parse_template(path, gid)
        except Exception:
            log.exception("Reading the options of %s failed", gid[5:])
            return None
        game["note"] = self._settings.get("auto_notes", {}).get(gid, "Built into Archipelago, so no extra APWorld is needed.")
        return game

    # ------------------------------------------------------------ files and folders
    def choose_ap_folder(self):
        folder = _path(self._window.create_file_dialog(webview.FileDialog.FOLDER))
        if not folder:
            return {"folder": None}
        if not find_generator(folder):
            return {"folder": None, "error": "That folder doesn't have ArchipelagoGenerate.exe in it."}
        self._settings["ap_folder"] = folder
        self._save()
        self._refresh_installed()
        return {"folder": folder}

    def save_yaml(self, file_name, text):
        start = self._settings.get("save_dir") or os.path.join(os.path.expanduser("~"), "Desktop")
        path = _path(self._window.create_file_dialog(webview.FileDialog.SAVE, directory=start, save_filename=file_name,
                                                     file_types=("YAML files (*.yaml)", "All files (*.*)")))
        if not path:
            return None
        if not os.path.splitext(path)[1]:
            path += ".yaml"
        try:
            with open(path, "w", encoding="utf-8", newline="\n") as f:
                f.write(text)
        except OSError as e:
            log.exception("Saving a YAML failed")
            return {"error": f"Couldn't save {os.path.basename(path)}: {e.strerror or e}. Try another folder."}
        self._settings["save_dir"] = os.path.dirname(path)
        self._save()
        return os.path.basename(path)

    def _game_name(self, gid):
        """Archipelago's name for a game in my list."""
        gid = str(gid)
        return next((g["game"] for g in self._library if g["id"] == gid), gid[5:] if gid.startswith("auto:") else None)

    def names(self, gid):
        """Item and location names for a game's suggestions (see item_names.py), or {}."""
        game = self._game_name(gid)
        folder = self._ap_folder()
        if not game:
            return {}
        if folder and not self._installed:
            self._refresh_installed()
        info = next((i for i in self._installed.values() if i.get("game") == game), None)
        path = os.path.join(folder, "custom_worlds", info["file"]) if info and folder else None
        needs_rom = True  # unless the APWorld's code shows otherwise: making a ROM game's output asks for the ROM
        if path:
            try:
                key = (path, os.path.getmtime(path))
                if key not in self._rom_scan:
                    self._rom_scan[key] = worlds.apworld_needs_rom(path)
                needs_rom = self._rom_scan[key] is not False  # unknown counts as "might"
            except OSError:
                pass
        try:
            return item_names.for_game(game, folder, path, needs_rom, SETTINGS_DIR)
        except Exception:
            return {}

    # ------------------------------------------------------------ joining a game
    def join_info(self, gid):
        """What the Join window shows for a game: its setup guide, whether it needs a ROM, the last room."""
        game = self._game_name(gid)
        out = {"game": game, "guide": "", "rom": None, "address": self._settings.get("join_address", "")}
        try:
            if self._rows is None:
                self.sheet()
            rows = self._rows or []
            r = next((r for r in rows if self._curated.get(r["name"]) == gid), None) or \
                next((r for r in rows if worlds.same_game(game, r["name"])), None)
            if r:
                out["guide"] = r["guide"]
                out["rom"] = self._answers_for(r)[1]
        except Exception:
            pass
        # Built-in games only link the general tutorial list on the sheet: their own page is better.
        if not out["guide"] or out["guide"].rstrip("/").endswith("archipelago.gg/tutorial"):
            custom = any(i.get("game") == game for i in self._installed.values())
            if game and not custom and game in auto_forms.template_index(self._ap_folder()):
                out["guide"] = "https://archipelago.gg/games/" + urllib.parse.quote(game) + "/info/en"
        return out

    def resolve_room(self, text):
        """A room link (https://archipelago.gg/room/...) -> the address to connect to (host:port).
        Plain addresses (localhost:38281) come back as they are; other web links are refused."""
        text = str(text).strip()
        m = ROOM_LINK.match(text)
        if not m:
            if re.match(r"https?://", text, re.I):
                return {"error": "That link isn't a room link. A room link looks like https://archipelago.gg/room/… "
                                 "(the address bar of the room page, not the seed or tracker page)."}
            return {"address": text}
        host, room = m.group(1).lower(), m.group(2)
        try:
            data = json.loads(worlds._get(f"https://{host}/api/room_status/{room}", timeout=20))
            port = data.get("last_port") if isinstance(data, dict) else None
        except Exception:
            return {"error": "Couldn't look up that room. Open the room page in your browser and copy the address "
                             f"it shows (like {host}:12345)."}
        if not isinstance(port, int) or isinstance(port, bool) or not 0 < port < 65536:
            return {"error": "That room isn't running right now. Open the room page in your browser (that starts "
                             "it), then try again."}
        return {"address": f"{host}:{port}"}

    def open_text_client(self, address, name, password="", remember=None):
        """Open Archipelago's Text Client, already connecting to the room (for chat and hints).
        `remember` is what the person typed (e.g. a room link), kept for next time instead of the address:
        an archipelago.gg room's port changes when it wakes up, its link doesn't."""
        exe = os.path.join(self._ap_folder() or "", "ArchipelagoTextClient.exe")
        if not os.path.isfile(exe):
            return {"error": "Couldn't find ArchipelagoTextClient.exe. Pick your Archipelago folder with 'AP folder…'."}
        args = [exe, "--connect", str(address), "--name", str(name)] + (["--password", str(password)] if password else [])
        subprocess.Popen(args, cwd=os.path.dirname(exe))
        self._settings["join_address"] = str(remember or address)
        self._save()
        return {"ok": True}

    def open_launcher(self):
        exe = os.path.join(self._ap_folder() or "", "ArchipelagoLauncher.exe")
        if not os.path.isfile(exe):
            return {"error": "Couldn't find ArchipelagoLauncher.exe. Pick your Archipelago folder with 'AP folder…'."}
        subprocess.Popen([exe], cwd=os.path.dirname(exe))
        return {"ok": True}

    def open_yaml(self):
        """Pick a YAML file and read it. Returns {file, name, game, gid, options, notes}, {error}, or None."""
        path = _path(self._window.create_file_dialog(webview.FileDialog.OPEN, directory=self._settings.get("save_dir") or "",
                                                     file_types=("YAML files (*.yaml;*.yml)", "All files (*.*)")))
        return self._read_yaml(path) if path else None

    def _read_yaml(self, path):
        try:
            if os.path.getsize(path) > 2_000_000:
                return {"error": "That file is too big to be a player's YAML (over 2 MB)."}
            with open(path, encoding="utf-8-sig") as f:
                docs = [d for d in yaml.safe_load_all(f) if d is not None]
        except (OSError, UnicodeDecodeError, yaml.YAMLError) as e:
            return {"error": f"Couldn't read that file:\n{e}"}
        except RecursionError:
            return {"error": TOO_DEEP}
        if not docs or not isinstance(docs[0], dict):
            return {"error": "That file doesn't look like an Archipelago YAML."}
        doc, notes = docs[0], []
        if len(docs) > 1:
            notes.append(f"The file holds {len(docs)} players; only the first ({doc.get('name', '?')}) was opened.")
        game = doc.get("game")
        if isinstance(game, dict):  # a random pick between games: open the likeliest one that has options
            odds = sorted(((w, g) for g, w in game.items() if isinstance(w, (int, float)) and w > 0 and g in doc),
                          key=lambda t: -t[0])
            if not odds:
                return {"error": "This YAML doesn't say which game it's for."}
            if len(odds) > 1:
                notes.append("It picks a random game from " + ", ".join(str(g) for _, g in odds) + f"; {odds[0][1]} was opened.")
            game = odds[0][1]
        if not isinstance(game, str) or not game:
            return {"error": "This YAML doesn't say which game it's for."}
        section = doc.get(game)
        gid = self._by_name.get(game.lower())
        if not gid:
            if game not in auto_forms.template_index(self._ap_folder()):
                return {"error": f"This YAML is for {game}, which isn't installed in your Archipelago.\n\n"
                                 "Add the game with + Add a game first, then open the YAML again."}
            gid = self._id_for_game(game)
        for k in ("triggers", "linked_options", "requires"):
            if k in doc or (isinstance(section, dict) and k in section):
                notes.append(f"Shoreline can't edit '{k}', so it was left out.")
        if isinstance(section, dict):
            section = {k: v for k, v in section.items() if k not in ("triggers", "linked_options", "requires")}
        if section is not None and not isinstance(section, dict):
            notes.append(f"The file's options for {game} aren't written as a list of options, so none were loaded.")
        name = doc.get("name")
        try:
            options = _plain(section if isinstance(section, dict) else {})
        except RecursionError:
            return {"error": TOO_DEEP}
        except ValueError:
            return {"error": "That file repeats parts of itself so many times that it would take up an enormous "
                             "amount of memory, so it wasn't opened."}
        return {"file": os.path.basename(path), "name": "" if name is None else str(name), "game": game, "gid": gid,
                "options": options, "notes": notes}

    def log_error(self, text):
        """An error in the page, for the log."""
        applog.page_error(text)

    def open_log(self):
        """Show the log file in Explorer, ready to be sent to someone."""
        if not os.path.isfile(applog.LOG_FILE):
            return {"error": "There's no log yet."}
        subprocess.Popen(["explorer", "/select,", os.path.normpath(applog.LOG_FILE)])
        return {"ok": True}

    def open_url(self, url):
        if str(url).startswith(("https://", "http://")):
            webbrowser.open(url)

    # ------------------------------------------------------------ checking a YAML
    def check_yaml(self, text, file_name):
        folder = self._ap_folder()
        if not folder:
            return {"kind": "need_folder"}
        exe = find_generator(folder)
        # Generation is random: restrictive settings can fail on one shuffle and work on the next.
        # A FillError means the YAML itself was fine, so retry a few times before giving up.
        for attempt in range(1, 4):
            if attempt > 1:
                self._js("setStatus", f"Unlucky shuffle, retrying ({attempt}/3)…")
            ok, log = run_generator(exe, text, file_name)
            if ok or "FillError" not in log:
                break
        if ok:
            kind = "ok"
        elif "FillError" in log:
            kind = "fill"
        elif "No world found to handle game" in log or "Unknown game" in log:
            kind = "missing"
        else:
            kind = "error"
        return {"kind": kind, "reason": generator_error(log)[:300], "log": log.strip()[-20000:]}

    # ------------------------------------------------------------ the community games sheet
    def sheet(self, force=False):
        """Every game on the sheet, with what this PC has: [{n, s, c, a, l, d, g, p, o, x, r, have, id, gid}]."""
        try:
            rows, when = worlds.load_sheet(os.path.join(SETTINGS_DIR, "games_sheet_cache.json"), force=force)
            worlds.apply_link_fixes(rows, find_data_file("download_links.json") or "")
        except Exception:
            log.exception("Loading the games sheet failed")
            if self._rows is None:
                return {"error": "Couldn't load the games sheet. Check your internet and press Refresh."}
            rows, when = self._rows, self._when
        self._rows, self._when = rows, when
        self._curated = worlds.curated_ids(rows, self._library)
        self._refresh_installed()
        idx = auto_forms.template_index(self._ap_folder())
        return {"when": when, "games": [self._row(r, idx) for r in rows]}

    def _refresh_installed(self):
        self._installed = worlds.installed_worlds(self._ap_folder())
        self._answers = {}

    def _find_row(self, name):
        return next((r for r in self._rows or [] if r["name"] == name), None)

    def _installed_info(self, r):
        """The installed APWorld for a sheet row: one we installed (remembered exactly), else a name match."""
        remembered = self._settings.get("installed_from", {}).get(r["name"])
        if remembered:
            for info in self._installed.values():
                if info["file"] == remembered:
                    return info
        return next((info for info in self._installed.values() if worlds.same_game(info["game"], r["name"])), None)

    def _answers_for(self, r):
        """(On your PC, ROM needed?) for a sheet row; worked out once per refresh."""
        a = self._answers.get(r["name"])
        if a is None:
            core = r["pr"].lower() == "core"
            info = None if core else self._installed_info(r)
            have = "Built in" if core else \
                ("Installed" + (f" (v{info['world_version']})" if info.get("world_version") else "")) if info else ""
            rom = self._rom_list.get(r["name"])
            if info:  # installed APWorlds are checked exactly
                path = os.path.join(self._ap_folder() or "", "custom_worlds", info["file"])
                try:
                    key = (path, os.path.getmtime(path))
                    if key not in self._rom_scan:
                        self._rom_scan[key] = worlds.apworld_needs_rom(path)
                    # a guide saying "you need a ROM" still counts (e.g. recompiled ports)
                    rom = bool(self._rom_scan[key] or rom)
                except OSError:
                    pass
            a = self._answers[r["name"]] = (have, rom, info)
        return a

    def _game_id(self, r, info, idx):
        """The id this sheet row has (or would have) in my games, if its form can be made."""
        if r["name"] in self._curated:
            return self._curated[r["name"]]
        if not (r["pr"].lower() == "core" or info):
            return None
        name = info["game"] if info and info.get("game") else worlds.best_match(r["name"], list(idx))
        return self._id_for_game(name) if name else None

    def _row(self, r, idx):
        have, rom, info = self._answers_for(r)
        return {"n": r["name"], "s": r["stability"], "c": r["pr"].lower() == "core", "a": r["adult"],
                "l": r["links_text"], "d": _web_link(r["download"]), "g": _web_link(r["guide"]),
                "p": _web_link(r["support"]), "o": r["notes"],
                "x": r["disclosures"], "r": rom, "have": have, "id": self._curated.get(r["name"]),
                "i": r["pr"].lower() != "core" and worlds.can_install(r["download"]),
                "gid": self._game_id(r, info, idx)}

    # ------------------------------------------------------------ updates for installed APWorlds
    _UPDATES = os.path.join(SETTINGS_DIR, "update_check.json")

    def _tidy(self):
        """Keep the newest few backups of each .apworld and the newest generated games (core.prune)."""
        core.prune(self._backups, core.KEEP_BACKUPS, core.backup_group)
        core.prune(self._output, core.KEEP_GAMES, key=lambda n: "zip" if n.lower().endswith(".zip") else n)

    def _forget_updates(self):
        try:
            os.remove(self._UPDATES)
        except OSError:
            pass

    def check_updates(self, force=False):
        """{sheet name: {latest, current}} for installed APWorlds that have a newer GitHub release.
        Asks GitHub at most every 12 hours (it limits how often it can be asked without an account)."""
        folder = self._ap_folder()
        try:
            with open(self._UPDATES, encoding="utf-8") as f:
                data = json.load(f)
        except (OSError, ValueError):
            data = {}
        if not force and data.get("folder") == folder and time.time() - data.get("when", 0) < 12 * 3600:
            return data.get("updates", {})
        if self._rows is None or not folder:
            return {}
        updates, failed = {}, False
        for r in self._rows:
            if r["pr"].lower() == "core" or not worlds.can_install(r["download"]):
                continue
            info = self._answers_for(r)[2]
            if not info:
                continue
            try:
                found = worlds.find_download(r["download"], r["name"])
            except LookupError:
                continue  # no download Shoreline can use for this game: a lasting answer, not a hiccup
            except Exception:
                failed = True
                continue
            path = os.path.join(folder, "custom_worlds", info["file"])
            if worlds.release_is_newer(found, info, path, self._settings.get("installed_tag", {}).get(r["name"])):
                updates[r["name"]] = {"latest": found.get("release") or found.get("tag") or "",
                                      "current": info.get("world_version") or ""}
        if not failed:  # a network hiccup shouldn't hide updates for 12 hours
            try:
                with open(self._UPDATES, "w", encoding="utf-8") as f:
                    json.dump({"when": time.time(), "folder": folder, "updates": updates}, f)
            except OSError:
                pass
        return updates

    # ------------------------------------------------------------ adding, installing, uninstalling
    def add_game(self, name):
        """Get a sheet game ready to add. Returns {gid} or {need_folder} / {install} / {error}."""
        r = self._find_row(name)
        if not r:
            return {"error": "That game isn't on the list any more. Press Refresh."}
        if r["name"] in self._curated:  # hand-made form: nothing else needed
            return {"gid": self._curated[r["name"]]}
        folder = self._ap_folder()
        if not folder:
            return {"need_folder": True}
        core = r["pr"].lower() == "core"
        info = None if core else self._answers_for(r)[2]
        if not core and not info:
            if worlds.can_install(r["download"]):
                return {"install": True}
            return {"error": "Download the APWorld from its page, put it in your custom_worlds folder, "
                             "then press Add again."}
        for attempt in range(2):
            idx = auto_forms.template_index(folder)
            arch = info["game"] if info and info.get("game") else worlds.best_match(r["name"], list(idx))
            if arch and (self._id_for_game(arch) in self._by_name.values() or arch in idx):
                gid = self._id_for_game(arch)
                if gid.startswith("auto:") and not core:
                    link = r["download"] or r["support"] or worlds.SHEET_PAGE
                    self._settings.setdefault("auto_notes", {})[gid] = f"Needs the [{arch} APWorld]({link})."
                    self._save()
                return {"gid": gid, "name": arch}
            if attempt == 0:  # Archipelago hasn't written this game's template yet: ask it to
                self._js("setFinderStatus", "Getting this game's options from Archipelago… this can take a minute.")
                try:
                    auto_forms.generate_templates(folder)
                except Exception as e:
                    return {"error": f"Couldn't run Archipelago to read the game's options: {e}"}
        return {"error": "Archipelago couldn't load this game, so its options can't be shown. It may need a newer "
                         "version of Archipelago; check the game's setup guide."}

    def prepare_install(self, name):
        """Find the .apworld to download for a game. Returns what the page shows before asking to install."""
        r = self._find_row(name)
        folder = self._ap_folder()
        if not r:
            return {"error": "That game isn't on the list any more. Press Refresh."}
        if not folder:
            return {"need_folder": True}
        try:
            found = worlds.find_download(r["download"], r["name"])
        except LookupError as e:
            return {"error": {"unsupported": "This download link isn't one Shoreline can install from (it needs a GitHub, "
                                             "GitLab, Codeberg or similar Git page, or a link to the .apworld itself). Use "
                                             "'Open download page' to get it by hand.",
                              "no_apworld": "I couldn't find an .apworld file there (in its releases, inside their .zip "
                                            "files, or in the repository). Use 'Open download page' to get it by hand."}
                    .get(str(e), NETWORK_ERROR)}
        except worlds.InsecureLink as e:
            log.warning("Looking up %s: %s", name, e)
            return {"error": f"{e} Use 'Open download page' to get it by hand."}
        except Exception:
            log.exception("Looking up the download for %s failed", name)
            return {"error": NETWORK_ERROR}
        self._found[name] = (found, folder)
        return {"repo": found["repo"], "release": found["release"], "published": found["published"],
                "prerelease": found["prerelease"], "assets": [[n, size] for n, _, size in found["assets"]],
                "existing": [os.path.exists(os.path.join(folder, "custom_worlds", n)) for n, _, _ in found["assets"]]}

    def install(self, name, index=0):
        found, folder = self._found.pop(name, (None, None))
        if not found:
            return {"ok": False, "message": "Something went wrong; press the button again."}
        file_name, url, _ = found["assets"][index]
        try:
            dest, backup = worlds.install_apworld(url, file_name, folder, self._backups)
        except Exception as e:
            log.exception("Installing %s failed", name)
            return {"ok": False, "message": f"Install failed: {e}"}
        info = worlds.apworld_info(dest)
        # An update with a new file name (sonic1-0.5.0 -> sonic1-0.6.0) would leave two copies of the game,
        # and Archipelago won't load a game twice: older copies go to the backups too.
        if info.get("game"):
            cw = os.path.join(folder, "custom_worlds")
            for fn in os.listdir(cw):
                other = os.path.join(cw, fn)
                if fn.lower().endswith(".apworld") and other != dest and \
                        (worlds.apworld_info(other).get("game") or "").lower() == info["game"].lower():
                    moved = os.path.join(self._backups, f"{time.strftime('%Y%m%d-%H%M%S')}_{fn}")
                    try:
                        os.makedirs(self._backups, exist_ok=True)
                        shutil.move(other, moved)
                        backup = backup or moved
                    except OSError:
                        pass
        self._settings.setdefault("installed_from", {})[name] = os.path.basename(dest)
        self._settings.setdefault("installed_tag", {})[name] = found.get("tag")
        self._forget_updates()
        self._save()
        msg = f"Installed {os.path.basename(dest)}."
        if info.get("game") and info["game"].lower() != name.lower():
            msg += f" (Archipelago knows it as \"{info['game']}\".)"
        need, have = worlds._version_tuple(info.get("minimum_ap_version")), worlds.ap_version(folder)
        blocked = bool(need and have and need > have)
        if blocked:
            msg += (f"\n\nHeads up: this game needs Archipelago {'.'.join(map(str, need))} or newer, and you have "
                    f"{'.'.join(map(str, have))}. Update Archipelago or it won't load.")
        if backup:
            msg += f"\n\nYour previous copy was backed up to:\n{backup}"
        self._refresh_installed()
        self._tidy()
        return {"ok": True, "message": msg, "blocked": blocked}

    def uninstall(self, name):
        """Move a game's .apworld out of custom_worlds (into the backup folder)."""
        r = self._find_row(name)
        folder = self._ap_folder()
        info = self._answers_for(r)[2] if r and folder else None
        if not info:
            return {"ok": False, "message": "That game isn't installed."}
        arch = info.get("game") or name
        src = os.path.join(folder, "custom_worlds", info["file"])
        os.makedirs(self._backups, exist_ok=True)
        backup = os.path.join(self._backups, f"{time.strftime('%Y%m%d-%H%M%S')}_{info['file']}")
        try:
            shutil.move(src, backup)
        except OSError as e:
            return {"ok": False, "message": f"Couldn't uninstall: {e}\n\nIf Archipelago is open, close it and try again."}
        # Its options template would otherwise linger and still offer the game.
        template = auto_forms.template_index(folder).get(arch)
        if template:
            try:
                os.remove(template)
            except OSError:
                pass
        self._settings.get("installed_from", {}).pop(name, None)
        self._settings.get("installed_tag", {}).pop(name, None)
        self._forget_updates()
        self._save()
        self._refresh_installed()
        self._tidy()
        return {"ok": True, "gid": self._id_for_game(arch), "file": info["file"],
                "message": f"Uninstalled {arch}. A backup copy is in:\n{backup}"}

    # ------------------------------------------------------------ hosting
    def _newest_game(self):
        zips = glob.glob(os.path.join(self._output, "*.zip"))
        return max(zips, key=os.path.getmtime) if zips else None

    def _leftover_server(self):
        """The process id of a server an earlier Shoreline started and didn't stop (e.g. it was force-closed),
        if that very server is still running. Only a server Shoreline started is ever recognised."""
        pid = self._settings.get("server_pid")
        if not pid or (self._server and self._server.pid == pid):
            return None
        if _is_archipelago_server(pid):
            return pid
        self._settings.pop("server_pid", None)
        self._save()
        return None

    def _running(self):
        return bool(self._server and self._server.poll() is None) or bool(self._leftover_server())

    def host_state(self):
        os.makedirs(self._players, exist_ok=True)
        os.makedirs(self._output, exist_ok=True)
        files = sorted(glob.glob(os.path.join(self._players, "*.yaml")) + glob.glob(os.path.join(self._players, "*.yml")))
        players, seen, dupes = [], set(), set()
        for path in files:
            names, games = yaml_players(path)
            for i, n in enumerate(names or ["(no name)"]):
                players.append({"name": n, "game": games[i] if i < len(games) else "?", "file": os.path.basename(path)})
                if re.search(r"\{(number|player)\}", n, re.I):
                    continue  # Archipelago fills these in (Player{number} -> Player1, Player2...)
                if n.lower() in seen:
                    dupes.add(n)  # two players can't share a slot name
                seen.add(n.lower())
        game = self._newest_game()
        running = self._running()
        leftover = bool(self._leftover_server())
        return {"leftover": leftover, "room_link": self._settings.get("host_room", ""), "players": players,
                "dupes": sorted(dupes), "files": [os.path.basename(p) for p in files],
                "game_file": os.path.basename(game) if game else None, "running": running, "port": PORT,
                "ip": local_ip() if running else None}

    def host_add_mine(self, file_name, text):
        os.makedirs(self._players, exist_ok=True)
        with open(os.path.join(self._players, os.path.basename(file_name)), "w", encoding="utf-8", newline="\n") as f:
            f.write(text)
        return self.host_state()

    def host_add_files(self):
        paths = self._window.create_file_dialog(webview.FileDialog.OPEN, allow_multiple=True,
                                                file_types=("YAML files (*.yaml;*.yml)", "All files (*.*)")) or []
        os.makedirs(self._players, exist_ok=True)
        for p in paths:
            if os.path.dirname(os.path.abspath(p)) == os.path.abspath(self._players):
                continue  # already in the game
            try:
                with open(p, "rb") as f:
                    data = f.read()
            except OSError:
                continue
            # Friends' files often share a name (Player.yaml): never overwrite another player's file.
            stem, ext = os.path.splitext(os.path.basename(p))
            dest, n = os.path.join(self._players, stem + ext), 2
            while os.path.exists(dest):
                with open(dest, "rb") as f:
                    if f.read() == data:
                        break  # the very same file again: nothing to add
                dest, n = os.path.join(self._players, f"{stem} ({n}){ext}"), n + 1
            else:
                with open(dest, "wb") as f:
                    f.write(data)
        return self.host_state()

    def host_remove(self, files):
        for f in files:
            try:
                os.remove(os.path.join(self._players, os.path.basename(f)))
            except OSError:
                pass
        return self.host_state()

    def host_open_folder(self):
        os.makedirs(self._players, exist_ok=True)
        os.startfile(self._players)

    def host_generate(self):
        exe = find_generator(self._ap_folder())
        if not exe:
            return {"need_folder": True}
        try:
            p = subprocess.run([exe, "--player_files_path", self._players, "--outputpath", self._output],
                               cwd=os.path.dirname(exe), stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                               stderr=subprocess.STDOUT, timeout=1800, creationflags=NO_WINDOW)
            ok, log = p.returncode == 0, p.stdout.decode("utf-8", "replace")
        except Exception as e:
            ok, log = False, str(e)
        if ok:
            self._tidy()
            return {"ok": True, "message": f"Done! Game file: {os.path.basename(self._newest_game() or '')}"}
        reason = generator_error(log) or next((l for l in reversed(log.splitlines()) if "Error" in l), "Unknown problem")
        applog.log.error("Generating failed: %s", reason[:300])
        hint = " (Unlucky shuffle: just try again.)" if "FillError" in log else ""
        return {"ok": False, "message": f"Couldn't generate: {reason[:300]}{hint}"}

    def host_start(self):
        game = self._newest_game()
        exe = os.path.join(self._ap_folder() or "", "ArchipelagoServer.exe")
        if not game:
            return {"error": "Generate the game first."}
        if not os.path.isfile(exe):
            return {"error": "Couldn't find ArchipelagoServer.exe in your Archipelago folder."}
        if self._running():
            return {"error": "The server is already running. Stop it first to start it again."}
        # the server gets its own window you can watch
        self._server = subprocess.Popen([exe, game, "--port", str(PORT)], cwd=os.path.dirname(exe),
                                        creationflags=getattr(subprocess, "CREATE_NEW_CONSOLE", 0))
        self._settings["server_pid"] = self._server.pid  # so a later Shoreline can find it if this one is killed
        self._save()
        return self.host_state()

    def host_stop(self):
        leftover = self._leftover_server()
        if leftover:
            subprocess.run(["taskkill", "/PID", str(leftover), "/T", "/F"], capture_output=True, creationflags=NO_WINDOW)
        if self._server and self._server.poll() is None:
            self._server.terminate()
        self._server = None
        self._settings.pop("server_pid", None)
        self._save()
        return self.host_state()

    def host_room(self, link):
        """A game hosted on archipelago.gg: from its room link, the address and port friends connect to.
        The link is remembered (also for the Connect window)."""
        link = str(link).strip()
        if not ROOM_LINK.match(link):
            return {"error": "That isn't a room link. It looks like https://archipelago.gg/room/… (copy it from the "
                             "address bar of the room page)."}
        r = self.resolve_room(link)
        if "address" in r:
            self._settings["host_room"] = link
            self._settings["join_address"] = link
            self._save()
        return r

    def host_upload(self):
        webbrowser.open(UPLOAD_PAGE)
        game = self._newest_game()
        if game:
            subprocess.Popen(["explorer", "/select,", os.path.normpath(game)])

    # ------------------------------------------------------------ closing
    def _closing(self):
        """Ask before closing while the server still runs (closing the app would stop it)."""
        if self._running():
            if not self._window.create_confirmation_dialog("Host a game", "The server is still running. Stop it and close?"):
                return False
            self.host_stop()
        return True


def already_running(name="Local\\ShorelineYamlMaker"):
    """True if another Shoreline is open (a Windows named mutex; it lasts while this process runs)."""
    global _INSTANCE
    try:
        import ctypes
        k32 = ctypes.windll.kernel32
        handle = k32.CreateMutexW(None, False, name)
        if k32.GetLastError() == 183:  # ERROR_ALREADY_EXISTS
            return True
        _INSTANCE = handle
    except (OSError, AttributeError):
        pass
    return False


_INSTANCE = None


def main():
    """Start Shoreline. If it can't start at all, say so and where the log is, instead of just vanishing."""
    try:
        run()
    except Exception:
        log.critical("Shoreline couldn't start or stopped unexpectedly", exc_info=True)
        try:
            import ctypes
            ctypes.windll.user32.MessageBoxW(None, "Shoreline ran into a problem and has to close.\n\nThe details are in "
                                             f"this file, which you can send to whoever helps you:\n{applog.LOG_FILE}",
                                             APP_NAME, 0x10)
        except (OSError, AttributeError):
            pass
        raise SystemExit(1) from None


def run():
    if already_running():
        try:
            import ctypes
            ctypes.windll.user32.MessageBoxW(None, "Shoreline is already open. Look for its window on the taskbar.",
                                             APP_NAME, 0x40)
        except (OSError, AttributeError):
            pass
        return
    applog.start()
    page = find_data_file("index.html")
    with open(find_data_file("games.json"), encoding="utf-8") as f:
        data = json.load(f)
    api = Api(data["games"], data.get("glossary", []), data.get("retired", {}))
    window = webview.create_window(APP_NAME, url=page, js_api=api, width=1260, height=820, min_size=(900, 560),
                                   maximized=True, text_select=True, background_color="#3fab41")
    api._window = window
    window.events.closing += api._closing
    threading.Thread(target=item_names.prefetch, args=(SETTINGS_DIR,), daemon=True).start()
    webview.start(http_server=True)


if __name__ == "__main__":
    main()
