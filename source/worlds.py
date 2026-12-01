"""Games: the community Archipelago games sheet, installed APWorlds, ROM checks, and installing
APWorlds from GitHub. (No interface code; the app's window calls these.)

Desktop app only. The sheet is read through its public Excel export (the CSV export drops the
link addresses). APWorlds are downloaded from the GitHub release the sheet links to, after the
user confirms, into Archipelago's custom_worlds folder.
"""
import difflib
import functools
import html
import io
import json
import os
import re
import shutil
import time
import unicodedata
import urllib.parse
import urllib.request
import zipfile

SHEET_ID = "1iuzDTOAvdoNe8Ne8i461qGNucg5OuEoF-Ikqs8aUQZw"
SHEET_TAB = "Playable Worlds"
SHEET_XLSX = f"https://docs.google.com/spreadsheets/d/{SHEET_ID}/export?format=xlsx"
SHEET_PAGE = f"https://docs.google.com/spreadsheets/d/{SHEET_ID}/htmlview"
CACHE_HOURS = 24
USER_AGENT = "ArchipelagoYamlMaker"  # generic client name; no personal details are sent


def _get(url, timeout=30, accept=None):
    req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT, **({"Accept": accept} if accept else {})})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return r.read()


# ---------------------------------------------------------------- the sheet

def _parse_sheet(xlsx_bytes):
    """Return the games on the 'Playable Worlds' tab, with the real link addresses."""
    z = zipfile.ZipFile(io.BytesIO(xlsx_bytes))
    attr = lambda tag, name: (re.search(rf'\b{name}="([^"]*)"', tag) or [None, None])[1]
    shared = [html.unescape(re.sub(r"<[^>]+>", "", si))
              for si in re.findall(r"<si>(.*?)</si>", z.read("xl/sharedStrings.xml").decode("utf-8"), re.S)]
    wb_rels = {attr(r, "Id"): attr(r, "Target")
               for r in re.findall(r"<Relationship\b[^>]*>", z.read("xl/_rels/workbook.xml.rels").decode("utf-8"))}
    sheets = {html.unescape(attr(s, "name")): wb_rels[attr(s, "r:id")]
              for s in re.findall(r"<sheet\b[^>]*>", z.read("xl/workbook.xml").decode("utf-8"))}
    path = "xl/" + sheets.get(SHEET_TAB, next(iter(sheets.values())))
    x = z.read(path).decode("utf-8")
    rels_path = path.replace("worksheets/", "worksheets/_rels/") + ".rels"
    rels = {}
    if rels_path in z.namelist():
        rels = {attr(r, "Id"): html.unescape(attr(r, "Target") or "")
                for r in re.findall(r"<Relationship\b[^>]*>", z.read(rels_path).decode("utf-8"))}
    def unwrap(u):  # some links are wrapped in a Google redirect: google.com/url?q=<real link>
        p = urllib.parse.urlparse(u)
        if "google." in p.netloc and p.path == "/url":
            return urllib.parse.parse_qs(p.query).get("q", [u])[0]
        return u

    links = {attr(h, "ref"): unwrap(rels.get(attr(h, "r:id"), "")) for h in re.findall(r"<hyperlink\b[^>]*>", x)}

    cells = {}
    for ref, a, body in re.findall(r'<c r="([A-Z]+\d+)"([^>]*?)(?:/>|>(.*?)</c>)', x, re.S):
        v = re.search(r"<v>(.*?)</v>", body or "")
        t = re.search(r'\bt="([^"]+)"', a)
        if t and t.group(1) == "inlineStr":
            cells[ref] = html.unescape(re.sub(r"<[^>]+>", "", body))
        elif v:
            val = shared[int(v.group(1))] if t and t.group(1) == "s" else html.unescape(v.group(1))
            cells[ref] = val[:-2] if re.fullmatch(r"\d+\.0", val) else val  # numbers like the game "2048"

    # find the header row ("Game", "Stability", ...) and map columns by name
    header_row = next(int(re.sub(r"\D", "", r)) for r, val in cells.items() if val == "Game" and r.startswith("A"))
    cols = {}
    for r, val in cells.items():
        if re.sub(r"\D", "", r) == str(header_row):
            cols[val.strip()] = re.sub(r"\d", "", r)
    c = lambda name, default: cols.get(name, default)
    COL = {"game": c("Game", "A"), "stability": c("Stability", "B"), "pr": c("PR Status", "C"),
           "adult": c("18+ / Unrated", "D"), "links": c("Links & Downloads", "E"), "guide": c("Setup Guides", "F"),
           "support": c("Support", "G"), "disclosures": c("Disclosures", "H"), "notes": c("Notes", "I")}
    last = max(int(re.sub(r"\D", "", r)) for r in cells)
    games = []
    for row in range(header_row + 1, last + 1):
        name = cells.get(f"{COL['game']}{row}", "").strip()
        if not name:
            continue
        g = lambda k: cells.get(f"{COL[k]}{row}", "").strip()
        games.append({
            "name": name, "stability": g("stability"), "pr": g("pr"),
            "adult": g("adult").upper() in ("TRUE", "1"),
            "links_text": g("links"), "download": links.get(f"{COL['links']}{row}", ""),
            "guide_text": g("guide"), "guide": links.get(f"{COL['guide']}{row}", ""),
            "support_text": g("support"), "support": links.get(f"{COL['support']}{row}", ""),
            "disclosures": g("disclosures"), "notes": g("notes"),
        })
    return games


def load_sheet(cache_file, force=False):
    """Games from the cache if it's fresh, otherwise downloaded. Returns (games, fetched_at)."""
    if not force and os.path.isfile(cache_file):
        try:
            with open(cache_file, encoding="utf-8") as f:
                data = json.load(f)
            if time.time() - data["fetched_at"] < CACHE_HOURS * 3600 and data["games"]:
                return data["games"], data["fetched_at"]
        except (OSError, ValueError, KeyError):
            pass
    games = _parse_sheet(_get(SHEET_XLSX, timeout=45))
    now = time.time()
    try:
        os.makedirs(os.path.dirname(cache_file), exist_ok=True)
        with open(cache_file, "w", encoding="utf-8") as f:
            json.dump({"fetched_at": now, "games": games}, f)
    except OSError:
        pass
    return games, now


# ---------------------------------------------------------------- installed worlds

_GAME_LITERAL = re.compile(r'''^\s*game\s*(?::\s*[\w\[\]., ]+)?=\s*(?:"([^"]+)"|'([^']+)')''', re.M)
_GAME_NAME_REF = re.compile(r"^\s*game\s*(?::\s*[\w\[\]., ]+)?=\s*([A-Za-z_][\w.]*)\s*$", re.M)


def find_game_name(text):
    """The game name from an Archipelago world's code: `game = "Name"`, or `game = SOME_CONSTANT`
    with the constant defined somewhere in the same code."""
    m = _GAME_LITERAL.search(text)
    if m:
        return m.group(1) or m.group(2)
    ref = _GAME_NAME_REF.search(text)
    if ref:
        const = ref.group(1).split(".")[-1]
        c = re.search(rf'''^\s*{re.escape(const)}\s*(?::\s*[\w\[\]., ]+)?=\s*(?:"([^"]+)"|'([^']+)')''', text, re.M)
        if c:
            return c.group(1) or c.group(2)
    return None


def apworld_info(path):
    """{'game', 'world_version', 'minimum_ap_version'} read from inside an .apworld (a zip)."""
    info = {"file": os.path.basename(path)}
    try:
        with zipfile.ZipFile(path) as z:
            names = z.namelist()
            meta = next((n for n in names if n.endswith("archipelago.json")), None)
            if meta:
                m = json.loads(z.read(meta).decode("utf-8"))
                info.update({k: m.get(k) for k in ("game", "world_version", "minimum_ap_version")})
            if not info.get("game"):
                code = "\n".join(z.read(n).decode("utf-8", "replace") for n in names if n.endswith(".py"))
                info["game"] = find_game_name(code)
    except (OSError, zipfile.BadZipFile, ValueError):
        pass
    return info


def installed_worlds(ap_folder):
    """Lower-cased game name -> info, for every .apworld in custom_worlds."""
    out = {}
    folder = os.path.join(ap_folder or "", "custom_worlds")
    if os.path.isdir(folder):
        for fn in os.listdir(folder):
            if fn.lower().endswith(".apworld"):
                info = apworld_info(os.path.join(folder, fn))
                if info.get("game"):
                    out[info["game"].lower()] = info
    return out


_SUFFIXES = {"recompiled", "remastered", "remake", "hd", "rando", "randomizer", "archipelago", "ap", "apworld"}


def _tokens(name):
    """'Hollow Knight: Silksong (Batsong)' -> ['hollow', 'knight', 'silksong']"""
    return list(_tokens_cached(name))


# Roman numerals count as numbers, so "Slay the Spire II" matches "Slay the Spire 2".
# (Single letters like "v" or "x" are left alone: they're often just letters.)
_ROMAN = {"ii": "2", "iii": "3", "iv": "4", "vi": "6", "vii": "7", "viii": "8", "ix": "9"}


@functools.lru_cache(maxsize=4096)
def _tokens_cached(name):
    name = re.sub(r"\([^)]*\)|\[[^\]]*\]", " ", name)
    toks = [_ROMAN.get(t, t) for t in _norm(name).split()]
    if toks[:1] == ["the"]:
        toks = toks[1:]
    while toks and toks[-1] in _SUFFIXES:
        toks.pop()
    return tuple(toks)


def _expand(toks, other):
    """Expand abbreviations like 'td6' when they are the initials of a run of words in `other`."""
    out = []
    for t in toks:
        if t in other or len(t) < 2:
            out.append(t)
            continue
        hit = None
        for i in range(len(other)):
            for j in range(i + 2, len(other) + 1):
                if "".join(w[0] for w in other[i:j]) == t:
                    hit = other[i:j]
                    break
            if hit:
                break
        out.extend(hit or [t])
    return out


def same_game(installed_name, sheet_name):
    """Does an installed APWorld's game name refer to this row of the sheet?
    The APWorld's words must all appear, in order, inside the sheet's name (after tidying), so
    'Majora's Mask Recompiled' matches 'The Legend of Zelda: Majora's Mask' but
    'Hollow Knight: Silksong' does not match 'Hollow Knight'."""
    a, b = _tokens(installed_name), _tokens(sheet_name)
    if not a or not b:
        return False
    a = _expand(a, b)
    if a == b or "".join(a) == "".join(b):  # also "MegaMan" vs "Mega Man"
        return True
    n = len(a)
    return n >= 2 and any(b[i:i + n] == a for i in range(len(b) - n + 1))


# ---------------------------------------------------------------- does a game need a ROM / disc image?
# The sheet doesn't say, so it's worked out from (a) the APWorld's code: games that patch a ROM or talk to
# an emulator use Archipelago's patch/emulator-client classes, and (b) the setup guide's wording.
ROM_CODE = re.compile(r"APProcedurePatch|APDeltaPatch|APAutoPatchInterface|APPatchExtension|\brom_file\b|"
                      r"\biso_file\b|get_base_rom|BizHawkClient|SNIClient|\bRomFile\b|\bIsoFile\b", re.I)
# Emulator names only count in program code: data files can contain them by accident (Muse Dash has a song
# called "Dolphin").
EMU_CODE = re.compile(r"\b(?:dolphin|pcsx2|duckstation|bizhawk|retroarch|mgba|project ?64)\b", re.I)
_DATA_FILE = re.compile(r"(?:^|/)(?:test|tests)/|data|items?\.py$|locations?\.py$|songs?|names?\.py$", re.I)
ROM_TEXT = re.compile(r"\b(?:roms?|iso|isos|wbfs|rvz|z64|sfc|smc|gba|gbc|nds|bizhawk|sni|dolphin|pcsx2|duckstation|"
                      r"retroarch|project ?64|mgba|emulators?)\b", re.I)


def code_needs_rom(files):
    """files: {path: source text}. True if the code patches a ROM or talks to an emulator."""
    return any(ROM_CODE.search(text) or (not _DATA_FILE.search(path) and EMU_CODE.search(text))
               for path, text in files.items())


def apworld_needs_rom(source):
    """True if an .apworld (path or bytes) patches a ROM or uses an emulator client."""
    try:
        z = zipfile.ZipFile(io.BytesIO(source) if isinstance(source, (bytes, bytearray)) else source)
        return code_needs_rom({n: z.read(n).decode("utf-8", "replace") for n in z.namelist() if n.endswith(".py")})
    except (OSError, zipfile.BadZipFile):
        return None


def guide_raw_url(url):
    """A GitHub setup-guide link as a raw text URL (README for repo links); None if not on GitHub."""
    p = urllib.parse.urlparse(url)
    if p.netloc != "github.com":
        return None
    parts = [x for x in p.path.split("/") if x]
    if len(parts) >= 5 and parts[2] == "blob":
        return f"https://raw.githubusercontent.com/{parts[0]}/{parts[1]}/{'/'.join(parts[3:])}"
    if len(parts) == 2 or (len(parts) >= 3 and parts[2] in ("tree", "releases")):
        return f"https://raw.githubusercontent.com/{parts[0]}/{parts[1]}/HEAD/README.md"
    return None


def load_rom_list(path):
    """{sheet game name: True/False/None} from rom_needs.json (made by update_rom_list.py)."""
    try:
        with open(path, encoding="utf-8") as f:
            return json.load(f).get("games", {})
    except (OSError, ValueError):
        return {}


def best_match(sheet_name, game_names):
    """The installed/core game name that best fits a sheet row: an exact match if there is one,
    otherwise the longest name found inside the sheet's name (so 'Kingdom Hearts 2' beats 'Kingdom Hearts')."""
    exact = [n for n in game_names if _tokens(n) == _tokens(sheet_name) or "".join(_tokens(n)) == "".join(_tokens(sheet_name))]
    if exact:
        return exact[0]
    inside = [n for n in game_names if same_game(n, sheet_name)]
    sheet = _tokens(sheet_name)

    def score(n):  # longer is better; a match at the end (the subtitle) beats a series name at the start
        t = _expand(_tokens(n), sheet)
        return len(t) + (2 if sheet[-len(t):] == t else 0)

    return max(inside, key=score, default=None)


def ap_version(ap_folder):
    try:
        with open(os.path.join(ap_folder, "manifest.json"), encoding="utf-8") as f:
            v = json.load(f)["version"]
        return tuple(int(x) for x in v[:3])
    except (OSError, ValueError, KeyError, TypeError):
        return None


def _version_tuple(s):
    return tuple(int(x) for x in re.findall(r"\d+", str(s))[:3]) or None


# ---------------------------------------------------------------- finding the download on GitHub

def _norm(s):
    s = unicodedata.normalize("NFKD", s).encode("ascii", "ignore").decode()  # "Pokémon" -> "Pokemon"
    return re.sub(r"[^a-z0-9]+", " ", s.lower()).strip()


def _initials(s):
    return "".join(w[0] for w in _norm(s).split() if w)


def find_download(url, game_name):
    """Work out which .apworld to download for a game from its GitHub link.
    Returns {'repo', 'release', 'tag', 'published', 'prerelease', 'assets': [(name, url, size)], 'page'}."""
    p = urllib.parse.urlparse(url)
    if "github.com" not in p.netloc:
        raise LookupError("not_github")
    parts = [x for x in p.path.split("/") if x]
    if len(parts) < 2:
        raise LookupError("not_github")
    owner, repo = parts[0], parts[1]
    query = urllib.parse.parse_qs(p.query).get("q", [""])[0]
    tag = parts[4] if len(parts) >= 5 and parts[2] == "releases" and parts[3] == "tag" else None
    api = f"https://api.github.com/repos/{owner}/{repo}"
    if tag:
        releases = [json.loads(_get(f"{api}/releases/tags/{urllib.parse.quote(tag)}",
                                    accept="application/vnd.github+json"))]
    else:
        releases = json.loads(_get(f"{api}/releases?per_page=100", accept="application/vnd.github+json"))
    releases = [r for r in releases if not r.get("draft")]

    def apworlds(r):
        return [(a["name"], a["browser_download_url"], a.get("size", 0)) for a in r.get("assets", [])
                if a["name"].lower().endswith(".apworld")]

    with_files = [r for r in releases if apworlds(r)]
    if not with_files:
        raise LookupError("no_apworld")

    # Shared repos hold many games: narrow to releases that mention this game (search term or name)
    def mentions(r, term):
        t = _norm(term)
        hay = _norm(f"{r.get('name') or ''} {r.get('tag_name') or ''}")
        return bool(t) and (t in hay or t.replace(" ", "") in hay.replace(" ", ""))

    for term in (query, game_name):
        narrowed = [r for r in with_files if mentions(r, term)]
        if narrowed:
            with_files = narrowed
            break
    stable = [r for r in with_files if not r.get("prerelease")]
    rel = (stable or with_files)[0]  # GitHub lists newest first

    # Best-matching file first (by name or initials), in case a release has several
    assets = apworlds(rel)
    gname, ginit = _norm(game_name).replace(" ", ""), _initials(game_name)

    def score(a):
        stem = _norm(os.path.splitext(a[0])[0]).replace(" ", "")
        return max(difflib.SequenceMatcher(None, stem, gname).ratio(),
                   1.0 if stem and stem == ginit else 0.0,
                   0.9 if stem and (stem in gname or gname.startswith(stem)) else 0.0)

    assets.sort(key=score, reverse=True)
    return {"repo": f"{owner}/{repo}", "release": rel.get("name") or rel.get("tag_name"), "tag": rel.get("tag_name"),
            "published": (rel.get("published_at") or "")[:10], "prerelease": bool(rel.get("prerelease")),
            "assets": assets, "page": rel.get("html_url") or url}


def release_is_newer(found, info, path, installed_tag=None):
    """Is the release find_download() found newer than the installed .apworld?
    Version numbers when both have one; else the tag Shoreline installed; else the release date
    against the file's date (so a newer build from elsewhere isn't called out of date)."""
    have, latest = _version_tuple(info.get("world_version")), _version_tuple(found.get("tag"))
    if have and latest:
        return latest > have
    if installed_tag:
        return found.get("tag") != installed_tag
    try:
        return (found.get("published") or "") > time.strftime("%Y-%m-%d", time.localtime(os.path.getmtime(path)))
    except OSError:
        return False


def install_apworld(asset_url, filename, ap_folder, backup_dir):
    """Download into custom_worlds. An existing file with the same name is moved to backup_dir first."""
    data = _get(asset_url, timeout=120)
    try:
        zipfile.ZipFile(io.BytesIO(data)).namelist()
    except zipfile.BadZipFile:
        raise ValueError("The download isn't a valid .apworld file.")
    folder = os.path.join(ap_folder, "custom_worlds")
    os.makedirs(folder, exist_ok=True)
    dest = os.path.join(folder, os.path.basename(filename))
    backup = None
    if os.path.exists(dest):
        os.makedirs(backup_dir, exist_ok=True)
        backup = os.path.join(backup_dir, f"{time.strftime('%Y%m%d-%H%M%S')}_{os.path.basename(filename)}")
        shutil.move(dest, backup)
    tmp = dest + ".part"
    with open(tmp, "wb") as f:
        f.write(data)
    os.replace(tmp, dest)
    return dest, backup


def curated_ids(rows, games):
    """{sheet name: polished game id}: each hand-made form (games.json) is linked to exactly one sheet
    row, the best match for *its* name, so e.g. "Super Metroid" doesn't also claim "Super Metroid Map Rando"."""
    out = {}
    for g in games:
        cands = [r for r in rows if same_game(g["game"], r["name"])]
        exact = [r for r in cands if _tokens(r["name"]) == _tokens(g["game"])]
        # prefer the built-in entry (e.g. core Ocarina of Time over a community variant), then the shortest name
        ranked = sorted(exact or cands, key=lambda r: (r["pr"].lower() != "core", len(_tokens(r["name"]))))
        if ranked:
            out[ranked[0]["name"]] = g["id"]
    return out
