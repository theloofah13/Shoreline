"""Work out which games on the community sheet need a ROM / disc image, and save rom_needs.json.

    python update_rom_list.py            (then run build.py to put the new list in the .exe)
    python update_rom_list.py --core-only   (just re-check the games built into Archipelago)

For each game it reads the APWorld's code (does it patch a ROM or talk to an emulator?) and the
setup guide (does it say you need a ROM/ISO?). Built-in games are checked from the Archipelago
source code. Downloads are read in memory only; nothing is installed.

This makes ~800 GitHub requests. Without a token GitHub allows only 60 an hour, so it uses
GITHUB_TOKEN if set, or the GitHub CLI's login (`gh auth token`) if that's installed.
"""
import concurrent.futures as cf
import io
import json
import os
import re
import subprocess
import sys
import time
import zipfile

import worlds as gb

HERE = os.path.dirname(os.path.abspath(__file__))
OUT = os.path.join(HERE, "rom_needs.json")

# Hand-checked answers for games the automatic check gets wrong (sheet name -> needs a ROM/disc image?)
OVERRIDES = {
    "Kingdom Hearts 2": False,                        # played on the PC release; docs only mention an emulator as an option
    "Jak and Daxter: The Precursor Legacy": True,     # runs through OpenGOAL, which needs your PS2 disc image
}


def github_token():
    tok = os.environ.get("GITHUB_TOKEN")
    if tok:
        return tok
    try:
        return subprocess.run(["gh", "auth", "token"], capture_output=True, text=True, timeout=20).stdout.strip() or None
    except (OSError, subprocess.SubprocessError):
        return None


def apply_overrides(result, how):
    for name, val in OVERRIDES.items():
        if name in result:
            result[name], how[name] = val, "checked by hand"


def save(result, how, tag):
    apply_overrides(result, how)
    with open(OUT, "w", encoding="utf-8") as f:
        json.dump({"generated": time.strftime("%Y-%m-%d"), "archipelago": tag, "games": result, "how": how},
                  f, ensure_ascii=False, indent=0)


def main():
    token = github_token()
    plain_get = gb._get

    def get(url, timeout=30, accept=None):  # add the token for GitHub API calls only
        if token and url.startswith("https://api.github.com/"):
            import urllib.request
            req = urllib.request.Request(url, headers={"User-Agent": gb.USER_AGENT, "Authorization": f"Bearer {token}",
                                                       **({"Accept": accept} if accept else {})})
            with urllib.request.urlopen(req, timeout=timeout) as r:
                return r.read()
        return plain_get(url, timeout=timeout, accept=accept)

    gb._get = get
    print("GitHub token:", "yes" if token else "no (only 60 lookups/hour; this will be slow or incomplete)")

    games = gb.apply_link_fixes(gb._parse_sheet(get(gb.SHEET_XLSX, timeout=60)), os.path.join(HERE, "download_links.json"))
    print(f"{len(games)} games on the sheet")
    result, how = {}, {}

    # ---- built-in games: scan the Archipelago source for the latest release
    rel = json.loads(get("https://api.github.com/repos/ArchipelagoMW/Archipelago/releases/latest"))
    tag = rel["tag_name"]
    print(f"Reading Archipelago {tag} source for built-in games…")
    source_zip = f"https://codeload.github.com/ArchipelagoMW/Archipelago/zip/refs/tags/{tag}"
    src = zipfile.ZipFile(io.BytesIO(get(source_zip, timeout=300)))
    worlds = {}
    for n in src.namelist():
        m = re.match(r"[^/]+/worlds/([^/_][^/]*)/(.*\.(?:py|md))$", n)
        if m:
            worlds.setdefault(m.group(1), []).append(n)
    core_games = {}
    for _folder, files in worlds.items():
        code = {f.split("/worlds/", 1)[1]: src.read(f).decode("utf-8", "replace") for f in files if f.endswith(".py")}
        docs = "\n".join(src.read(f).decode("utf-8", "replace") for f in files if f.endswith(".md"))
        name = gb.find_game_name("\n".join(code.values()))
        if name:  # patches a ROM / uses an emulator, or its docs say you need a ROM/ISO (e.g. OpenGOAL ports)
            core_games[name] = bool(gb.code_needs_rom(code) or gb.ROM_TEXT.search(docs))
    for g in games:
        if g["pr"].lower() == "core":
            name = gb.best_match(g["name"], list(core_games))
            hit = core_games[name] if name else None
            result[g["name"]], how[g["name"]] = hit, "core"

    if "--core-only" in sys.argv and os.path.isfile(OUT):  # keep the other games from the last full run
        with open(OUT, encoding="utf-8") as f:
            old = json.load(f)
        for k, v in old["games"].items():
            if old["how"].get(k) not in ("core", "checked by hand"):
                result[k], how[k] = v, old["how"][k]
        save(result, how, tag)
        print("Updated built-in games only.")
        return

    # ---- everything else: APWorld code + setup guide
    def check(g):
        rom_code = rom_text = None
        if gb.can_install(g["download"]):
            try:
                found = gb.find_download(g["download"], g["name"])
                rom_code = gb.apworld_needs_rom(gb.download_apworld(found["assets"][0][1]))
            except Exception:
                pass
        raw = gb.guide_raw_url(g["guide"]) if g["guide"] else None
        if raw:
            try:
                rom_text = bool(gb.ROM_TEXT.search(get(raw, timeout=30).decode("utf-8", "replace")))
            except Exception:
                pass
        if rom_code or rom_text:
            return g["name"], True, "apworld" if rom_code else "guide"
        if rom_code is False:
            return g["name"], False, "apworld"
        if rom_text is False:
            return g["name"], False, "guide"
        return g["name"], None, "unknown"

    todo = [g for g in games if g["pr"].lower() != "core"]
    done, t0 = 0, time.time()
    with cf.ThreadPoolExecutor(8) as ex:
        for name, val, src_kind in ex.map(check, todo):
            result[name], how[name] = val, src_kind
            done += 1
            if done % 50 == 0 or done == len(todo):
                print(f"  {done}/{len(todo)} checked ({time.time() - t0:.0f}s)", flush=True)

    save(result, how, tag)
    yes = sum(v is True for v in result.values())
    no = sum(v is False for v in result.values())
    print(f"Saved {OUT}: {yes} need a ROM, {no} don't, {len(result) - yes - no} unknown")


if __name__ == "__main__":
    sys.path.insert(0, HERE)
    main()
