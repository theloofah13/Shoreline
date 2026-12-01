"""Rebuild everything from games.json.

    python build.py          -> update index.html and build the .exe
    python build.py --html   -> only update index.html (fast)

Shoreline.exe and "Shoreline (web version).html" land in the folder above this one, so that folder
holds just the two things you use. (Run make_logo.py first if you change the logo.)
"""
import base64
import json
import os
import re
import shutil
import subprocess
import sys

sys.dont_write_bytecode = True  # no __pycache__ folder left behind
HERE = os.path.dirname(os.path.abspath(__file__))
OUT_DIR = os.path.dirname(HERE)  # the main folder
WEB_COPY = os.path.join(OUT_DIR, "Shoreline (web version).html")
GAMES = os.path.join(HERE, "games.json")
HTML = os.path.join(HERE, "index.html")
EXE_NAME = "Shoreline"
LOGO_SVG = os.path.join(HERE, "logo.svg")  # made by make_logo.py
LOGO_ICO = os.path.join(HERE, "logo.ico")
FONTS = os.path.join(HERE, "fonts")
ROM_LIST = os.path.join(HERE, "rom_needs.json")  # made by update_rom_list.py
# (family, CSS weight, file) - Lexend Deca and Londrina Solid, both SIL Open Font License (see fonts/OFL-*.txt)
FONT_FACES = [
    ("Lexend Deca", 300, "LexendDeca-Light.ttf"),
    ("Lexend Deca", 400, "LexendDeca-Regular.ttf"),
    ("Lexend Deca", 500, "LexendDeca-Medium.ttf"),
    ("Londrina Solid", 300, "LondrinaSolid-Light.ttf"),
    ("Londrina Solid", 400, "LondrinaSolid-Regular.ttf"),
]


def check_games(data):
    """Catch typos in games.json before they turn into a broken page or app."""
    problems = []
    for g in data["games"]:
        keys = set()
        for gr in g["groups"]:
            for f in gr["fields"]:
                where = f"{g['short']} / {f.get('key')}"
                if f.get("key") in keys:
                    problems.append(f"{where}: key used twice")
                keys.add(f.get("key"))
                t = f.get("type")
                if t not in ("choice", "toggle", "range", "multi", "text_list", "text_counts", "numbers", "text", "rgb"):
                    problems.append(f"{where}: unknown type {t!r}")
                elif t == "numbers" and not all(f["min"] <= d <= f["max"] for _, d in f["entries"]):
                    problems.append(f"{where}: an entry's default is outside min/max")
                elif t in ("text_list", "text_counts") and f.get("def") != "":
                    problems.append(f"{where}: text fields must default to \"\"")
                elif t == "choice" and f["def"] not in [o[0] for o in f["options"]]:
                    problems.append(f"{where}: default {f['def']!r} isn't one of the options")
                elif t == "range" and not (f["min"] <= f["def"] <= f["max"]):
                    problems.append(f"{where}: default outside min/max")
                elif t == "toggle" and not isinstance(f["def"], bool):
                    problems.append(f"{where}: toggle default must be true/false")
        for gr in g["groups"]:
            for f in gr["fields"]:
                for c in f.get("show_if", []):
                    if c.get("key") not in keys:
                        problems.append(f"{g['short']} / {f['key']}: show_if refers to unknown key {c.get('key')!r}")
    return problems


def sheet_snapshot(data):
    """The games sheet (plus ROM answers) in a compact form for the web page; None if it can't be fetched."""
    import time
    sys.path.insert(0, HERE)
    import worlds
    try:
        rows = worlds._parse_sheet(worlds._get(worlds.SHEET_XLSX, timeout=60))
    except Exception:
        return None
    rom = worlds.load_rom_list(ROM_LIST)
    curated = worlds.curated_ids(rows, data["games"])
    games = []
    for r in rows:
        g = {"n": r["name"], "s": r["stability"], "c": r["pr"].lower() == "core", "a": r["adult"],
             "d": r["download"], "g": r["guide"], "p": r["support"], "o": r["notes"], "x": r["disclosures"],
             "r": rom.get(r["name"]), "id": curated.get(r["name"])}
        # Leave out empty values (the page treats missing as empty); keeps index.html smaller.
        # ("r" stays when it's False: that means "no ROM needed", not "unknown".)
        games.append({k: v for k, v in g.items()
                      if k in ("n", "s") or (v is not None and v != "" and (v is not False or k == "r"))})
    return {"date": time.strftime("%Y-%m-%d"), "games": games}


def update_html(data):
    blob = json.dumps(data, ensure_ascii=False, separators=(",", ":")).replace("</", "<\\/")
    with open(HTML, encoding="utf-8") as f:
        html = f.read()
    pattern = re.compile(r"/\*GAMES_JSON\*/.*?/\*END_GAMES_JSON\*/", re.S)
    if not pattern.search(html):
        sys.exit("index.html is missing the /*GAMES_JSON*/ markers.")
    html = pattern.sub(lambda m: f"/*GAMES_JSON*/{blob}/*END_GAMES_JSON*/", html)
    # Embed the fonts so index.html stays a single file that works offline. The compact .woff2
    # copies (a third of the size; Latin letters and symbols only) are used when they're there.
    faces = []
    for family, weight, fname in FONT_FACES:
        woff2 = os.path.join(FONTS, fname[:-4] + ".woff2")
        path, mime, fmt = (woff2, "font/woff2", "woff2") if os.path.isfile(woff2) else             (os.path.join(FONTS, fname), "font/ttf", "truetype")
        if os.path.isfile(path):
            with open(path, "rb") as f:
                b64 = base64.b64encode(f.read()).decode("ascii")
            faces.append(f"@font-face{{font-family:'{family}';font-weight:{weight};font-display:swap;"
                         f"src:url(data:{mime};base64,{b64}) format('{fmt}');}}")
    fonts_re = re.compile(r"/\*FONTS\*/.*?/\*END_FONTS\*/", re.S)
    html = fonts_re.sub(lambda m: "/*FONTS*/" + "".join(faces) + "/*END_FONTS*/", html)
    # A snapshot of the community games sheet for the page's "Add a game" search.
    snap = sheet_snapshot(data)
    sheet_re = re.compile(r"/\*SHEET_JSON\*/.*?/\*END_SHEET_JSON\*/", re.S)
    if snap is not None and sheet_re.search(html):
        blob = json.dumps(snap, ensure_ascii=False, separators=(",", ":")).replace("</", "<\\/")
        html = sheet_re.sub(lambda m: f"/*SHEET_JSON*/{blob}/*END_SHEET_JSON*/", html)
        print(f"Embedded games sheet snapshot ({len(snap['games'])} games)")
    elif snap is None:
        print("Couldn't download the games sheet; keeping the previous snapshot in index.html")
    # The logo in the header, and as the browser tab's icon.
    if os.path.isfile(LOGO_SVG):
        with open(LOGO_SVG, encoding="utf-8") as f:
            logo = f.read().strip()
        html = re.sub(r"<!--LOGO-->.*?<!--END_LOGO-->", lambda m: f"<!--LOGO-->{logo}<!--END_LOGO-->", html, flags=re.S)
        icon = "data:image/svg+xml;base64," + base64.b64encode(logo.encode("utf-8")).decode("ascii")
        html = re.sub(r"/\*FAVICON\*/.*?/\*END_FAVICON\*/", lambda m: f"/*FAVICON*/{icon}/*END_FAVICON*/", html, flags=re.S)
    with open(HTML, "w", encoding="utf-8", newline="\n") as f:
        f.write(html)
    shutil.copyfile(HTML, WEB_COPY)  # the copy you open or share
    print("Updated index.html")


def build_exe():
    work = os.path.join(HERE, "build")
    # The app's window is index.html (fonts and all are inside it); games.json and the ROM list are
    # read by the Python side. The font licences go along too.
    licences = [os.path.join(FONTS, f) for f in os.listdir(FONTS) if f.endswith(".txt")]
    subprocess.run([
        sys.executable, "-m", "PyInstaller", "--noconfirm", "--clean", "--onefile", "--windowed",
        "--name", EXE_NAME, *(["--icon", LOGO_ICO] if os.path.isfile(LOGO_ICO) else []), "--add-data", f"{HTML}{os.pathsep}.", "--add-data", f"{GAMES}{os.pathsep}.",
        *[x for f in licences for x in ("--add-data", f"{f}{os.pathsep}fonts")],
        *(["--add-data", f"{ROM_LIST}{os.pathsep}."] if os.path.isfile(ROM_LIST) else []),
        "--distpath", OUT_DIR, "--workpath", work, "--specpath", work,
        os.path.join(HERE, "app.py"),
    ], check=True)
    shutil.rmtree(work, ignore_errors=True)
    print(f"Built {EXE_NAME}.exe")


if __name__ == "__main__":
    with open(GAMES, encoding="utf-8") as f:
        data = json.load(f)
    issues = check_games(data)
    if issues:
        print("games.json has problems:")
        for p in issues:
            print("  -", p)
        sys.exit(1)
    update_html(data)
    if "--html" not in sys.argv:
        build_exe()
