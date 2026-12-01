"""Build an options form for any installed game from Archipelago's own template YAML.

Archipelago writes a template for every installed game into <Archipelago>/Players/Templates (the
launcher's "Generate Template Options"). Each template lists every option with its description,
choices or min/max, and the default (the value weighted 50). This turns one into the same
form structure games.json uses, so the app can show it like any other game.
"""
import os
import re
import subprocess

COLORS = ["#7aa2ff", "#ff8a3d", "#5fd19a", "#e05a5a", "#b78cff", "#ffd166", "#57c7d3", "#ff6fb1", "#c9d3e6", "#9bd35a"]
# General Archipelago options: they go into the "Archipelago options" group at the end.
COMMON = ["progression_balancing", "accessibility", "start_inventory", "start_inventory_from_pool", "local_items",
          "non_local_items", "start_hints", "start_location_hints", "exclude_locations", "priority_locations"]
SKIP = {"item_links", "plando_items", "plando_connections", "plando_texts", "plando_bosses", "plando_charms"}
RANDOM_KEYS = re.compile(r"^random(?:-low|-high|-range-\d+-\d+)?$")
COMMON_HELP = {
    "start_inventory": "Items you start the game with, one per line. Add ': 2' for more than one. Names must match exactly.",
    "start_inventory_from_pool": "Like 'start inventory', but the items are taken out of the pool and replaced with filler.",
    "local_items": "These items will only be placed in your own game. One per line.",
    "non_local_items": "These items will always be placed in someone else's game. One per line.",
    "start_hints": "You'll know where these items are from the start. One per line.",
    "start_location_hints": "You'll know what's at these spots from the start. One per line.",
    "exclude_locations": "These spots will only get junk. One per line.",
    "priority_locations": "These spots will always get something useful. One per line.",
}


def generate_templates(ap_folder, timeout=300):
    """Ask Archipelago to (re)write its template YAMLs, without opening any windows."""
    exe = os.path.join(ap_folder, "ArchipelagoLauncher.exe")
    flags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
    subprocess.run([exe, "Generate Template Options", "--", "--skip_open_folder"], cwd=ap_folder,
                   stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                   timeout=timeout, creationflags=flags)


_index_cache = {}  # templates folder -> (folder's modified time, index)


def template_index(ap_folder):
    """{game name: template path} for every template Archipelago has written.
    Remembered until a template is added or removed (that changes the folder's modified time),
    so it isn't re-read from ~100 files every time a game is clicked."""
    folder = os.path.join(ap_folder or "", "Players", "Templates")
    try:
        stamp = os.stat(folder).st_mtime_ns
    except OSError:
        return {}
    cached = _index_cache.get(folder)
    if cached and cached[0] == stamp:
        return dict(cached[1])
    out = {}
    for fn in os.listdir(folder):
        if fn.lower().endswith((".yaml", ".yml")):
            path = os.path.join(folder, fn)
            try:
                with open(path, encoding="utf-8-sig") as f:
                    for line in f:
                        m = re.match(r"^game:\s*(.+?)\s*$", line)
                        if m:
                            out[_unquote(m.group(1))] = path
                            break
            except OSError:
                pass
    _index_cache[folder] = (stamp, out)
    return dict(out)


def _unquote(s):
    s = s.strip()
    if len(s) >= 2 and s[0] == s[-1] and s[0] in "'\"":
        q, s = s[0], s[1:-1]
        if q == "'":
            s = s.replace("''", "'")  # YAML's escaped quote inside '...'
    return s


def _scalar(s):
    s = _unquote(s)
    if re.fullmatch(r"-?\d+", s):
        return int(s)
    return s


def _label(key):
    """'RandomizeGrubs' -> 'Randomize grubs', 'starting_location' -> 'Starting location'"""
    k = re.sub(r"(?<=[a-z0-9])(?=[A-Z])", " ", key).replace("_", " ").strip()
    return k[:1].upper() + k[1:].lower() if k else key


def _help(doc):
    keep = [l for l in doc if not re.match(r"(You can define additional values|Minimum value is|Maximum value is)", l)]
    text = " ".join(l.strip() for l in keep if l.strip())
    text = re.sub(r"\*\*([^*]+)\*\*", r"\1", text)
    return re.sub(r"\s+", " ", text).strip()


def parse_template(path, game_id, color_index=0):
    """Turn a template YAML into a games.json-style game (groups of fields)."""
    lines = open(path, encoding="utf-8-sig").read().splitlines()
    game = next(_unquote(m.group(1)) for l in lines for m in [re.match(r"^game:\s*(.+?)\s*$", l)] if m)
    start = next(i for i, l in enumerate(lines) if re.match(r"^\S.*:\s*$", l) and _unquote(l.rstrip()[:-1]) == game)

    groups, group = [], None
    options = []  # (group name, key, doc lines, value lines)
    i = start + 1
    while i < len(lines):
        line = lines[i]
        if line and not line.startswith(" "):
            break  # end of this game's section
        m_group = re.match(r"^  # (.+?) #\s*$", line)
        m_opt = re.match(r"^  ([A-Za-z_][\w]*):\s*$", line)
        if m_group:
            group = m_group.group(1).strip()
        elif m_opt:
            key, doc, vals = m_opt.group(1), [], []
            i += 1
            while i < len(lines) and (lines[i].startswith("    ") or not lines[i].strip()):
                body = lines[i][4:]
                if body.startswith("#"):
                    doc.append(body[1:].strip())
                elif body.strip():
                    vals.append(body)
                i += 1
            options.append((group or "Options", key, doc, vals))
            continue
        i += 1

    fields_by_group, common = {}, {}
    for gname, key, doc, vals in options:
        if key in SKIP:
            continue
        f = _field(key, doc, vals)
        if not f:
            continue
        if key in COMMON:
            if key in COMMON_HELP:
                f["help"] = COMMON_HELP[key]
            common[key] = f
        else:
            fields_by_group.setdefault(gname, []).append(f)

    for gname, fields in fields_by_group.items():
        groups.append({"name": "Options" if gname == "Game Options" else gname, "only_changed": True,
                       "open": False, "fields": fields})
    if common:
        groups.append({"name": "Archipelago options", "advanced": True, "open": False,
                       "fields": [common[k] for k in COMMON if k in common]})
    return {"id": game_id, "game": game, "short": game, "color": COLORS[color_index % len(COLORS)],
            "tag": "Auto", "auto": True, "groups": groups}


def _field(key, doc, vals):
    help_text = _help(doc)
    base = {"key": key, "label": _label(key), "help": help_text}
    joined = "\n".join(vals).strip()
    # lists / dicts
    if joined in ("[]", "{}") or joined.startswith(("[", "{")):
        if joined.startswith("{"):
            return {**base, "type": "text_counts", "def": "", "placeholder": "Item name: 1"}
        # Show the default list as the example (it uses real names), e.g. ['Spring Breeze', 'Dyna Blade']
        items = [_unquote(x) for x in re.findall(r"'(?:[^']|'')*'|\"[^\"]*\"|[^,\[\]]+", joined.strip("[]")) if x.strip()]
        items = [i.strip() for i in items if i.strip()]
        if items:
            base["help"] = (help_text + " " if help_text else "") + "Leave empty to keep the default."
        return {**base, "type": "text_list", "def": "", "placeholder": "\n".join(items[:6]) or "One per line"}
    weights = []
    for v in vals:
        m = re.match(r"^(.+?):\s*(-?\d+)\s*(?:#\s*(.*))?$", v)
        if m:
            weights.append((_scalar(m.group(1)), int(m.group(2)), m.group(3) or ""))
    if not weights:
        return None
    named = [(k, w, c) for k, w, c in weights if not (isinstance(k, str) and RANDOM_KEYS.match(k))]
    best = max(named or weights, key=lambda t: t[1])[0]
    mn = next((int(m.group(1)) for l in doc for m in [re.match(r"Minimum value is (-?\d+)", l)] if m), None)
    mx = next((int(m.group(1)) for l in doc for m in [re.match(r"Maximum value is (-?\d+)", l)] if m), None)
    if mn is not None and mx is not None:
        specials = [[k, int(m.group(1))] for k, w, c in named if isinstance(k, str)
                    for m in [re.match(r"equivalent to (-?\d+)", c)] if m]
        if isinstance(best, str):
            sp = dict(specials)
            # a named default that lies inside the range becomes its number (e.g. 'normal' -> 50)
            if best in sp and mn <= sp[best] <= mx and all(mn <= v <= mx for v in sp.values()):
                best = sp[best]
        f = {**base, "type": "range", "min": mn, "max": mx, "def": best}
        if any(not (mn <= v <= mx) for _, v in specials) or isinstance(best, str):
            f["specials"] = specials  # presets like 'vanilla' (-1) that sit outside the number range
        return f
    keys = [k for k, w, c in named]
    if sorted(str(k).lower() for k in keys) == ["false", "true"]:
        return {**base, "type": "toggle", "def": str(best).lower() == "true"}
    # A dict default printed as "Name: number" lines (filler weights, starting items...), not choices.
    # Template choices always weight the default 50 and everything else 0; dicts have real amounts.
    nonzero = [w for k, w, c in named if w]
    looks_like_amounts = nonzero != [50] or any(w not in (0, 50) for k, w, c in named)
    if len(keys) > 1 and (looks_like_amounts or
                          any(isinstance(k, str) and not re.fullmatch(r"[a-z0-9_\-]+", k) for k in keys)):
        return {**base, "type": "numbers", "min": 0, "max": 1000, "full": True,
                "entries": [[str(k), w] for k, w, c in named]}
    if len(keys) == 1 and isinstance(keys[0], str) and not re.fullmatch(r"[a-z0-9_\-]+", keys[0]):
        return {**base, "type": "text", "def": keys[0]}  # free text (e.g. a phrase)
    opts = [[k, str(k).replace("_", " ").capitalize()] for k in keys]
    return {**base, "type": "choice", "options": opts, "def": best}
