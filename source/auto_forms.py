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
TYPED_TEXT = re.compile(r"\b(?:enter|type|characters|any text|name not exceeding)\b", re.I)
OPTION_NAME = re.compile(r"[a-z0-9_\-'.]+")  # how Archipelago writes a choice's name (king's_pass, heat_man)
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
    # A choice whose default is random: every named choice weighted 0 and "random" (or random-low...) 50.
    rand = next((k for k, w, c in weights if w == 50 and isinstance(k, str) and RANDOM_KEYS.match(k)), None)
    random_default = rand is not None and not any(w for k, w, c in named)
    if sorted(str(k).lower() for k in keys) == ["false", "true"]:
        return {**base, "type": "toggle", "def": rand if random_default else str(best).lower() == "true"}
    # A dict default printed as "Name: number" lines (filler weights, starting items...), not choices.
    # Template choices weight the default 50 and everything else 0 (or all 0 when the default is random);
    # dicts have real amounts. Choice names look like option names: king's_pass, heat_man, red.
    nonzero = [w for k, w, c in named if w]
    looks_like_amounts = not random_default and (nonzero != [50] or any(w not in (0, 50) for k, w, c in named))
    if len(keys) > 1 and (looks_like_amounts or any(isinstance(k, str) and not OPTION_NAME.fullmatch(k) for k in keys)):
        return {**base, "type": "numbers", "min": 0, "max": 1000, "full": True,
                "entries": [[str(k), w] for k, w, c in named]}
    if len(keys) == 1 and isinstance(keys[0], str) and not OPTION_NAME.fullmatch(keys[0]):
        return {**base, "type": "text", "def": keys[0]}  # free text (e.g. a phrase like "EMERALD SECRET")
    # Free text whose default looks like a choice: a seed or group name (only "random" listed), or a name you
    # type (its description says so). A real one-choice option like Hollow Knight's King's Pass stays a choice.
    if not keys and random_default:
        return {**base, "type": "text", "def": rand}
    if len(keys) == 1 and isinstance(keys[0], str) and TYPED_TEXT.search(" ".join(doc)):
        return {**base, "type": "text", "def": keys[0]}
    opts = [[k, str(k).replace("_", " ").capitalize()] for k in keys]
    return {**base, "type": "choice", "options": opts, "def": rand if random_default else best}


# ---------------------------------------------------------------- hand-made forms on top of templates

def _same_value(a, b):
    return str(a).lower() == str(b).lower()


# Hand-made and template types that write the same kind of YAML (a list, or a name: number mapping):
# the hand-made way of entering them (checkboxes, one box per charm...) can stay.
_SAME_SHAPE = {("multi", "text_list"), ("choice_list", "text_list"), ("numbers", "text_counts")}


def _shape(f):
    if f["type"] == "choice" and any(isinstance(v, list) for v, _ in f["options"]):
        return "choice_list"  # choices whose values are lists (e.g. Balatro's goal stake)
    return f["type"]


def _range_ok(v, tmpl):
    """Is v a value Archipelago accepts for this number option?"""
    specials = dict(tmpl.get("specials") or [])
    if isinstance(v, int):
        return tmpl["min"] <= v <= tmpl["max"] or v in specials.values()
    return isinstance(v, str) and (v in specials or v.startswith("random"))


def _refresh_field(hand, tmpl):
    """A hand-made field with its facts (choices, limits, default) brought up to date from the
    template. Labels, help text and anything the template can't describe are kept as written.
    Returns (field, replaced): replaced is True when the option changed so much that the hand-made
    version would write something wrong, and Archipelago's own version is used instead."""
    f = dict(hand)
    t_type, h_shape = tmpl["type"], _shape(hand)
    if h_shape == t_type == "choice":
        mine = {str(v).lower(): label for v, label in hand["options"]}
        theirs = [v for v, _ in tmpl["options"]]
        # Keep the hand-made order for choices that still exist, then add any new ones.
        kept = [v for v, _ in hand["options"] if any(_same_value(v, t) for t in theirs)]
        if not kept:
            return dict(tmpl), True
        new = [t for t in theirs if not any(_same_value(t, v) for v in kept)]
        labels = dict(tmpl["options"])
        f["options"] = [[next(t for t in theirs if _same_value(t, v)), mine[str(v).lower()]] for v in kept] + \
                       [[t, labels[t]] for t in new]
        if isinstance(tmpl["def"], str) and RANDOM_KEYS.match(tmpl["def"]):
            f["def"] = tmpl["def"]  # Archipelago's default is random: keep it
        else:
            f["def"] = next((v for v, _ in f["options"] if _same_value(v, tmpl["def"])), f["options"][0][0])
    elif h_shape == t_type == "range":
        f["min"], f["max"] = tmpl["min"], tmpl["max"]
        specials = dict(tmpl.get("specials") or [])
        d = tmpl["def"]
        # A named default that is just a number in the range (e.g. 'forty_six') is shown as that number.
        f["def"] = specials[d] if isinstance(d, str) and d in specials and tmpl["min"] <= specials[d] <= tmpl["max"] else d
        if tmpl.get("specials"):
            f["specials"] = tmpl["specials"]
        else:
            f.pop("specials", None)
    elif h_shape == "choice" and t_type == "range":
        # A friendly dropdown for a number option (e.g. map difficulty 0-3, or charm cost presets):
        # keep the choices Archipelago still accepts.
        opts = [o for o in hand["options"] if _range_ok(o[0], tmpl)]
        if not opts:
            return dict(tmpl), True
        f["options"] = opts
        specials = dict(tmpl.get("specials") or [])
        names = {v: k for k, v in specials.items()}
        d = tmpl["def"]
        same = [d, specials.get(d), names.get(d)]  # e.g. 'vanilla' and -1 mean the same thing
        f["def"] = next((v for v, _ in opts if any(x is not None and _same_value(v, x) for x in same)), opts[0][0])
    elif h_shape == t_type == "toggle":
        f["def"] = tmpl["def"]
    elif h_shape == t_type == "numbers":
        f["entries"] = tmpl["entries"]
        f["min"] = min([hand["min"]] + [d for _, d in tmpl["entries"]])
        f["max"] = max([hand["max"]] + [d for _, d in tmpl["entries"]])
    elif (h_shape, t_type) in _SAME_SHAPE or h_shape == t_type:
        pass  # the template can't describe these better than the hand-made form
    else:
        return dict(tmpl), True  # e.g. an on/off option that became a list
    return f, False


def layer(hand, auto):
    """Lay a hand-made game (games.json) over the form built from Archipelago's template.

    Option names, choices, limits and defaults come from the template, so they match the installed
    game even after it updates. The hand-made labels, help, order and groups are kept. Options the
    game no longer has are left out; options the hand-made form doesn't know yet are added to an
    ADVANCED group with Archipelago's own descriptions (written only if you change them).
    Returns (game, changes) where changes lists what was different, for checking.
    """
    tmpl = {f["key"]: f for g in auto["groups"] for f in g["fields"]}
    used, dropped, replaced, groups = set(), [], [], []
    for gr in hand["groups"]:
        fields = []
        for f in gr["fields"]:
            t = tmpl.get(f["key"])
            if t is None:
                dropped.append(f["key"])
                continue
            field, swapped = _refresh_field(f, t)
            if swapped:
                replaced.append(f["key"])
                field["advanced"] = True  # Archipelago's version: only written if you change it
            fields.append(field)
            used.add(f["key"])
        if fields:
            groups.append({**gr, "fields": fields})
    # show_if conditions on options that are gone can't be met any more: forget them.
    for gr in groups:
        for f in gr["fields"]:
            if "show_if" in f:
                conds = [c for c in f["show_if"] if c["key"] in used]
                if conds:
                    f["show_if"] = conds
                else:
                    del f["show_if"]
    extra = [f for key, f in tmpl.items() if key not in used]
    common = [f for f in extra if f["key"] in COMMON]
    other = [f for f in extra if f["key"] not in COMMON]
    ap_group = next((g for g in groups if g["name"] == "Archipelago options"), None)
    if common and ap_group:
        ap_group["fields"] = ap_group["fields"] + common
    elif common:
        other += common
    if other:
        new = {"name": "More options", "advanced": True, "open": False, "fields": other}
        groups.insert(groups.index(ap_group) if ap_group else len(groups), new)
    changes = {"dropped": dropped, "added": [f["key"] for f in extra], "replaced": replaced}
    return {**hand, "groups": groups}, changes
