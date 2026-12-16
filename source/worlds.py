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


class InsecureLink(ValueError):
    """A download that would travel unencrypted. APWorlds are programs, so one could be swapped on the way."""


def _secure(url):
    """http:// links are asked for as https:// (nearly every site has both)."""
    return re.sub(r"^http://", "https://", url, flags=re.I)


class _SecureRedirects(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        if not newurl.lower().startswith("https://"):
            raise InsecureLink("The download site sends this file over an unencrypted connection, so it wasn't downloaded.")
        return super().redirect_request(req, fp, code, msg, headers, newurl)


def _open(req, timeout):
    """urlopen, but only ever over https, redirects included."""
    req.full_url = _secure(req.full_url)
    return urllib.request.build_opener(_SecureRedirects).open(req, timeout=timeout)


def _get(url, timeout=30, accept=None):
    req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT, **({"Accept": accept} if accept else {})})
    with _open(req, timeout=timeout) as r:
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
        g = lambda k, row=row: cells.get(f"{COL[k]}{row}", "").strip()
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
_ROMAN = {"ii": "2", "iii": "3", "iv": "4", "vi": "6", "vii": "7", "viii": "8", "ix": "9", "xi": "11", "xii": "12",
          "xiii": "13", "xiv": "14", "xv": "15", "xvi": "16"}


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
# Files that are lists of names (items, locations, songs...), where words like "dolphin" are just names.
_DATA_FILE = re.compile(r"(?:^|/)(?:test|tests)/|data|(?:item|location|region|enemy|enemies)s?[^/]*\.py$"
                        r"|songs?|names?\.py$", re.I)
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


# ---------------------------------------------------------------- finding the download

def _norm(s):
    s = unicodedata.normalize("NFKD", s).encode("ascii", "ignore").decode()  # "Pokémon" -> "Pokemon"
    return re.sub(r"[^a-z0-9]+", " ", s.lower()).strip()


def _initials(s):
    return "".join(w[0] for w in _norm(s).split() if w)


def find_download(url, game_name):
    """Work out which .apworld to download for a game from its download link.
    Returns {'repo', 'release', 'tag', 'published', 'prerelease', 'assets': [(name, url, size)], 'page'}.

    Understands: GitHub, GitLab and Gitea/Forgejo (Codeberg and other self-hosted Git sites) releases;
    an .apworld inside a release's .zip (only the zip's file list and that one file are downloaded);
    an .apworld kept as a file in the repository (also on a branch, for /tree/<branch> links); and a
    link straight to an .apworld file. Many repos hold several games (forks of Archipelago), so a file
    is only offered when it's clearly this game's: see _choose.
    Raises LookupError('unsupported') for links it can't use, LookupError('no_apworld') if it finds none."""
    url = _secure(url.strip())
    p = urllib.parse.urlparse(url)
    host = p.netloc.lower()
    if p.path.lower().endswith(".apworld"):
        return _direct_file(url)
    if host in ("github.com", "www.github.com"):
        return _github(url, game_name)
    if "gitlab" in host:
        return _gitlab(url, game_name)
    if p.scheme in ("http", "https") and host:
        return _gitea(url, game_name)
    raise LookupError("unsupported")


def _release(name, tag, published, prerelease, assets):
    """One release, the same shape whichever site it came from (assets: [(name, url, size)])."""
    return {"name": name or tag, "tag": tag, "published": (published or "")[:10], "prerelease": bool(prerelease),
            "assets": assets}


# ---------------------------------------------------------------- is it really this game's file?

_WORD = re.compile(r"[a-z0-9]+(?:\.[0-9]+)*")  # words, keeping versions like 1.2.0 in one piece
_STOP = {"the", "of", "and", "a", "an", "to", "in", "on", "for", "game", "apworld", "archipelago", "world"}


def _words(text):
    text = unicodedata.normalize("NFKD", str(text)).encode("ascii", "ignore").decode().lower()
    return [_ROMAN.get(w, w) for w in _WORD.findall(text)]


def _mentions(text, term):
    """Does a release's name or tag name the game? All the game's words, as whole words and in order
    (or run together, like 'MegaMan'), and not followed by another number: 'Celeste 64' isn't 'Celeste',
    but 'Mother 0.0.1' is 'Mother (Earthbound Beginnings)'."""
    toks = list(_tokens(term)) if term else []
    if not toks:
        return False
    words, n = _words(text), len(toks)
    joined = "".join(toks)
    for i in range(len(words)):
        if words[i:i + n] == toks:
            nxt = words[i + n] if i + n < len(words) else ""
        elif len(joined) >= 5 and words[i] == joined:
            nxt = words[i + 1] if i + 1 < len(words) else ""
        else:
            continue
        if not nxt.isdigit():  # "1.2.0" or "v2" is a version; a plain "64" or "2" is another game
            return True
    return False


def _sig(name):
    """The words of a game name that matter, for comparing two names loosely."""
    return [w[:-1] if len(w) > 4 and w.endswith("s") else w for w in _tokens(name) if w not in _STOP]


def same_game_loose(inside, sheet_name):
    """Is the game named inside an .apworld (e.g. 'KH Days', 'Sonic the Hedgehog 1') the sheet's game
    (e.g. 'Kingdom Hearts 358/2 Days', 'Sonic the Hedgehog')? Everything the file's name says must be
    in the sheet's name (abbreviations count), or the file's name may add a '1'. Different games
    ('Pokemon Emerald' / 'Pokemon Crystal', 'Celeste 64' / 'Celeste') don't match."""
    a, b = _sig(inside), _sig(sheet_name)
    if not a or not b:
        return False
    if same_game(inside, sheet_name) or set(_expand(a, b)) <= set(b):
        return True
    return set(b) <= set(a) and set(a) - set(b) <= {"1"}


def _choose(releases, game_name, query, repo, page, is_fork=lambda: False, pinned=False):
    """The release to install from, newest first. A file is offered only when it's clearly this
    game's: a release names the game, the file is named like it, or the repo only ever had one game's
    file and isn't a fork; otherwise the game named inside the file must match (that downloads it)."""
    apw = lambda r: [a for a in r["assets"] if a[0].lower().endswith(".apworld")]
    names_game = lambda r: _mentions(f"{r['name'] or ''} {r['tag'] or ''}", query) or \
        _mentions(f"{r['name'] or ''} {r['tag'] or ''}", game_name)
    newest = lambda rs: ([r for r in rs if not r["prerelease"]] or rs)

    rel = None
    with_files = [r for r in releases if apw(r)]
    if with_files:
        hits = [r for r in with_files if pinned or names_game(r)]
        rel = newest(hits)[0] if hits else _verified(with_files, apw, game_name, is_fork)
    else:
        # No .apworld attached: look inside the newest releases' .zip files (only their file lists).
        zipped = [r for r in releases if any(a[0].lower().endswith(".zip") for a in r["assets"])]
        hits = [r for r in zipped if pinned or names_game(r)]
        opened = []
        for r in newest(hits or zipped)[:3]:
            assets = []
            for _, zurl, _ in [a for a in r["assets"] if a[0].lower().endswith(".zip")][:3]:
                try:
                    assets += [(os.path.basename(m), f"zip+{zurl}!{m}", size) for m, size in zip_apworlds(zurl)]
                except Exception:
                    continue
            if assets:
                opened.append({**r, "assets": assets})
        if opened:
            rel = opened[0] if hits else _verified(opened, apw, game_name, is_fork)
    if not rel:
        raise LookupError("no_apworld")
    assets = sorted(apw(rel), key=lambda a: _name_score(a[0], game_name), reverse=True)
    return {"repo": repo, "release": rel["name"], "tag": rel["tag"], "published": rel["published"],
            "prerelease": rel["prerelease"], "assets": assets, "page": page}


def _verified(releases, apw, game_name, is_fork):
    """No release names the game: find the newest one that's really its, or raise LookupError."""
    stable = [r for r in releases if not r["prerelease"]] or releases
    best = lambda r: max(apw(r), key=lambda a: _name_score(a[0], game_name))
    for r in stable:  # 1. a file named like the game
        if _name_score(best(r)[0], game_name) >= 0.6:
            return r
    # 2. one file name throughout (allowing renames like sonic1 -> sonic1-0.5.0-fixed) in a repo that
    #    isn't a fork: a repo made for this one game.
    stems = sorted({re.sub(r"[^a-z0-9]", "", os.path.splitext(a[0].lower())[0]) for r in releases for a in apw(r)}, key=len)
    one_game = bool(stems and stems[0]) and all(s.startswith(stems[0]) for s in stems)
    if one_game and not is_fork():
        return stable[0]
    # 3. the game named inside the newest few files
    for r in stable[:4]:
        try:
            inside = apworld_game(best(r)[1])
        except Exception:
            continue
        if inside and same_game_loose(inside, game_name):
            return r
    raise LookupError("no_apworld")


def apworld_game(asset_url):
    """The game name written inside an .apworld on the web (downloads it)."""
    z = zipfile.ZipFile(io.BytesIO(download_apworld(asset_url)))
    meta = next((n for n in z.namelist() if n.endswith("archipelago.json")), None)
    if meta:
        game = json.loads(z.read(meta).decode("utf-8")).get("game")
        if game:
            return game
    return find_game_name("\n".join(z.read(n).decode("utf-8", "replace") for n in z.namelist() if n.endswith(".py")))


def _name_score(filename, game_name):
    """How much a file name looks like the game's name (0..1), by spelling or initials."""
    stem = _norm(os.path.splitext(filename)[0]).replace(" ", "")
    gname, ginit = _norm(game_name).replace(" ", ""), _initials(game_name)
    return max(difflib.SequenceMatcher(None, stem, gname).ratio(),
               1.0 if stem and stem == ginit else 0.0,
               0.9 if stem and (stem in gname or gname.startswith(stem)) else 0.0)


def _repo_files(repo, files, game_name, page, is_fork=lambda: False, branch=""):
    """An .apworld kept in the repository itself (files: [(path, raw url, size)]), held to the same
    rule as releases: named like the game, the only file in a repo that isn't a fork, or the game
    inside matches. Old copies in folders like dist/ or old/ come last."""
    old = re.compile(r"(^|/)(dist|old|archive|previous|backup|test)s?/", re.I)
    files = sorted(files, key=lambda f: (bool(old.search(f[0])), f[0].count("/"), f[0]))
    named = [f for f in files if _name_score(os.path.basename(f[0]), game_name) >= 0.6]
    names = {os.path.basename(f[0]).lower() for f in files}
    if named:
        files = named
    elif not (len(names) == 1 and not is_fork()):
        for f in files[:3]:
            try:
                if same_game_loose(apworld_game(f[1]) or "", game_name):
                    files = [f]
                    break
            except Exception:
                continue
        else:
            files = []
    if not files:
        raise LookupError("no_apworld")
    return {"repo": repo, "release": "file in the repository" + (f" (branch {branch})" if branch else ""), "tag": None,
            "published": "", "prerelease": False,
            "assets": [(os.path.basename(path), raw, size) for path, raw, size in files], "page": page}


def _github(url, game_name):
    p = urllib.parse.urlparse(url)
    parts = [x for x in p.path.split("/") if x]
    if len(parts) < 2:
        raise LookupError("unsupported")
    owner, repo = parts[0], parts[1]
    query = urllib.parse.parse_qs(p.query).get("q", [""])[0]
    tag = parts[4] if len(parts) >= 5 and parts[2] == "releases" and parts[3] == "tag" else None
    branch = parts[3] if len(parts) >= 4 and parts[2] == "tree" else None  # a link to a branch
    api = f"https://api.github.com/repos/{owner}/{repo}"
    gh = "application/vnd.github+json"
    if tag:
        raw = [json.loads(_get(f"{api}/releases/tags/{urllib.parse.quote(tag)}", accept=gh))]
    else:
        raw = json.loads(_get(f"{api}/releases?per_page=100", accept=gh))
    releases = [_release(r.get("name"), r.get("tag_name"), r.get("published_at"), r.get("prerelease"),
                         [(a["name"], a["browser_download_url"], a.get("size", 0)) for a in r.get("assets", [])])
                for r in raw if not r.get("draft")]
    info = {}

    def repo_info():
        if not info:
            info.update(json.loads(_get(api, accept=gh)))
        return info

    is_fork = lambda: bool(repo_info().get("fork"))
    try:
        return _choose(releases, game_name, query, f"github.com/{owner}/{repo}", f"https://github.com/{owner}/{repo}/releases",
                       is_fork=is_fork, pinned=bool(tag))
    except LookupError:
        if tag:
            raise
    branch = branch or repo_info().get("default_branch") or "main"
    tree = json.loads(_get(f"{api}/git/trees/{urllib.parse.quote(branch, safe='')}?recursive=1", accept=gh)).get("tree", [])
    files = [(t["path"], f"https://github.com/{owner}/{repo}/raw/{urllib.parse.quote(branch)}/{urllib.parse.quote(t['path'])}",
              t.get("size", 0)) for t in tree if t.get("type") == "blob" and t["path"].lower().endswith(".apworld")]
    return _repo_files(f"github.com/{owner}/{repo}", files, game_name, f"https://github.com/{owner}/{repo}/tree/{branch}",
                       is_fork=is_fork, branch=branch if branch != repo_info().get("default_branch") else "")


def _gitlab(url, game_name):
    p = urllib.parse.urlparse(url)
    path = p.path.split("/-/")[0].strip("/")
    if path.count("/") < 1:
        raise LookupError("unsupported")
    m = re.search(r"/-/tree/([^/?#]+)", p.path)  # a link to a branch
    base = f"{p.scheme}://{p.netloc}"
    api = f"{base}/api/v4/projects/{urllib.parse.quote(path, safe='')}"
    raw = json.loads(_get(f"{api}/releases?per_page=100"))
    releases = []
    for r in raw:
        links = (r.get("assets") or {}).get("links") or []
        assets = [(l.get("name") or os.path.basename(l["url"]), l.get("direct_asset_url") or l["url"], 0) for l in links]
        releases.append(_release(r.get("name"), r.get("tag_name"), r.get("released_at"), r.get("upcoming_release"), assets))
    info = {}

    def project():
        if not info:
            info.update(json.loads(_get(api)))
        return info

    is_fork = lambda: bool(project().get("forked_from_project"))
    try:
        return _choose(releases, game_name, "", f"{p.netloc}/{path}", f"{base}/{path}/-/releases", is_fork=is_fork)
    except LookupError:
        pass
    branch = m.group(1) if m else project().get("default_branch") or "main"
    entries = []
    for page_no in range(1, 51):  # the file list comes 100 at a time
        batch = json.loads(_get(f"{api}/repository/tree?recursive=true&per_page=100&page={page_no}"
                                f"&ref={urllib.parse.quote(branch, safe='')}"))
        entries += batch
        if len(batch) < 100:
            break
    files = [(t["path"], f"{base}/{path}/-/raw/{urllib.parse.quote(branch)}/{urllib.parse.quote(t['path'])}", 0)
             for t in entries if t.get("type") == "blob" and t["path"].lower().endswith(".apworld")]
    return _repo_files(f"{p.netloc}/{path}", files, game_name, f"{base}/{path}", is_fork=is_fork)


def _gitea(url, game_name):
    """Gitea and Forgejo sites (Codeberg and many self-hosted ones) share one API. The site may live in a
    sub-folder (e.g. example.com/git/owner/repo/releases)."""
    p = urllib.parse.urlparse(url)
    segs = [s for s in p.path.split("/") if s]
    if "releases" in segs:
        i = segs.index("releases")
    elif "src" in segs:
        i = segs.index("src")
    else:
        i = len(segs)
    if i < 2:
        raise LookupError("unsupported")
    prefix, owner, repo = segs[:i - 2], segs[i - 2], segs[i - 1]
    base = f"{p.scheme}://{p.netloc}" + "".join("/" + s for s in prefix)
    api = f"{base}/api/v1/repos/{owner}/{repo}"
    try:
        raw = json.loads(_get(f"{api}/releases?limit=50"))
        if not isinstance(raw, list):
            raise ValueError
    except Exception:
        raise LookupError("unsupported") from None  # not a Gitea/Forgejo site
    releases = [_release(r.get("name"), r.get("tag_name"), r.get("published_at"), r.get("prerelease"),
                         [(a["name"], a["browser_download_url"], a.get("size", 0)) for a in r.get("assets", [])])
                for r in raw if not r.get("draft")]
    info = {}

    def repo_info():
        if not info:
            try:
                info.update(json.loads(_get(api)))
            except Exception:
                info["fork"] = True  # can't tell: be careful
        return info

    return _choose(releases, game_name, "", f"{p.netloc}{''.join('/' + s for s in prefix)}/{owner}/{repo}",
                   f"{base}/{owner}/{repo}/releases", is_fork=lambda: bool(repo_info().get("fork")))


def _direct_file(url):
    """A link straight to an .apworld (GitHub and GitLab 'blob' pages become their download links)."""
    p = urllib.parse.urlparse(url)
    if p.netloc.lower().endswith("github.com"):
        url = re.sub(r"^(https?://[^/]+/[^/]+/[^/]+)/blob/", r"\1/raw/", url)
    elif "gitlab" in p.netloc.lower():
        url = url.replace("/-/blob/", "/-/raw/")
    name = urllib.parse.unquote(os.path.basename(urllib.parse.urlparse(url).path))
    size = 0
    try:
        req = urllib.request.Request(url, method="HEAD", headers={"User-Agent": USER_AGENT})
        with _open(req, timeout=20) as r:
            size = int(r.headers.get("Content-Length") or 0)
    except Exception:
        pass
    return {"repo": p.netloc, "release": "direct download", "tag": None, "published": "", "prerelease": False,
            "assets": [(name, url, size)], "page": url}


class _RemoteFile(io.RawIOBase):
    """A file on a web server, read in pieces with HTTP Range requests, so zipfile can list a big .zip
    and take one file out of it without downloading the rest."""
    BLOCK = 256 * 1024

    def __init__(self, url):
        req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT, "Range": "bytes=0-0"})
        with _open(req, timeout=30) as r:
            rng = r.headers.get("Content-Range") or ""
            if r.status != 206 or "/" not in rng:
                raise OSError("the server can't send part of a file")
            self.size = int(rng.rsplit("/", 1)[1])
            self.url = r.geturl()  # after redirects (GitHub sends downloads to another server)
        self.pos, self._cache = 0, (0, b"")

    def readable(self):
        return True

    def seekable(self):
        return True

    def tell(self):
        return self.pos

    def seek(self, offset, whence=0):
        self.pos = offset if whence == 0 else self.pos + offset if whence == 1 else self.size + offset
        return self.pos

    def readinto(self, b):
        n = min(len(b), self.size - self.pos)
        if n <= 0:
            return 0
        start, data = self._cache
        if not (start <= self.pos and self.pos + n <= start + len(data)):
            end = min(self.size, self.pos + max(n, self.BLOCK)) - 1
            req = urllib.request.Request(self.url, headers={"User-Agent": USER_AGENT, "Range": f"bytes={self.pos}-{end}"})
            with _open(req, timeout=60) as r:
                data = r.read()
            start = self.pos
            self._cache = (start, data)
        chunk = data[self.pos - start:self.pos - start + n]
        b[:len(chunk)] = chunk
        self.pos += len(chunk)
        return len(chunk)


def zip_apworlds(zip_url):
    """[(path inside the zip, size)] of the .apworld files in a .zip on the web."""
    with zipfile.ZipFile(io.BufferedReader(_RemoteFile(zip_url), buffer_size=64 * 1024)) as z:
        return [(i.filename, i.file_size) for i in z.infolist()
                if i.filename.lower().endswith(".apworld") and not i.filename.startswith("__MACOSX/")]


MAX_APWORLD = 300 * 1024 * 1024  # the biggest real one is under 100 MB; anything far bigger is broken or hostile


def _download(url, timeout=120, limit=MAX_APWORLD):
    """Download a file, stopping with ValueError if it's bigger than `limit`."""
    req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
    with _open(req, timeout=timeout) as r:
        data = r.read(limit + 1)
    if len(data) > limit:
        raise ValueError(f"The download is bigger than {limit // (1024 * 1024)} MB, which no APWorld should be.")
    return data


def download_apworld(asset_url):
    """The .apworld's bytes: a normal download, or (for 'zip+<zip url>!<path>') one file out of a .zip.
    Either way it can't be bigger than MAX_APWORLD (a file that unpacks to gigabytes is refused)."""
    if asset_url.startswith("zip+"):
        zurl, member = asset_url[4:].rsplit("!", 1)
        with zipfile.ZipFile(io.BufferedReader(_RemoteFile(zurl), buffer_size=64 * 1024)) as z:
            if z.getinfo(member).file_size > MAX_APWORLD:
                raise ValueError(f"That .apworld would unpack to more than {MAX_APWORLD // (1024 * 1024)} MB.")
            return z.read(member)
    return _download(asset_url)


def can_install(url):
    """Could find_download() possibly use this link? (Cheap: no network. Gitea sites are a guess.)"""
    p = urllib.parse.urlparse(url or "")
    host = p.netloc.lower()
    if p.scheme not in ("http", "https") or not host:
        return False
    if p.path.lower().endswith(".apworld") or host in ("github.com", "www.github.com") or "gitlab" in host:
        return True
    return host == "codeberg.org" or "/releases" in p.path or host.startswith(("git.", "gitea.", "forgejo."))


def _tag_version(tag):
    """The version at the end of a release tag: 'blas2-1.2.0' -> (1, 2, 0), 'kh2-v3' -> (3,), 'v0.3.7' -> (0, 3, 7).
    (Numbers earlier in the tag are usually part of the game's name.)"""
    m = re.search(r"(\d+(?:\.\d+)*)\D*$", str(tag or ""))
    return tuple(int(x) for x in m.group(1).split(".")[:3]) if m else None


def release_is_newer(found, info, path, installed_tag=None):
    """Is the release find_download() found newer than the installed .apworld?
    Version numbers when both have one; else the tag Shoreline installed; else the release date
    against the file's date (so a newer build from elsewhere isn't called out of date)."""
    have, latest = _version_tuple(info.get("world_version")), _tag_version(found.get("tag"))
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
    data = download_apworld(asset_url)
    try:
        zipfile.ZipFile(io.BytesIO(data)).namelist()
    except zipfile.BadZipFile as e:
        raise ValueError("The download isn't a valid .apworld file.") from e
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


def apply_link_fixes(rows, path):
    """Better download links found by hand (download_links.json: {"links": {sheet name: url}}) replace the
    sheet's, e.g. for games the sheet links to a Discord post."""
    try:
        with open(path, encoding="utf-8") as f:
            links = json.load(f).get("links", {})
    except (OSError, ValueError, TypeError):
        return rows
    for r in rows:
        if links.get(r["name"]):
            r["download"] = links[r["name"]]
    return rows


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
