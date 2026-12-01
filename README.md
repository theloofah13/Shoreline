# Shoreline — a YAML maker for Archipelago

Shoreline helps you make the settings file (the **YAML**) you need to join an
[Archipelago](https://archipelago.gg) multiworld. You don't have to edit text by hand.
Pick a game, choose your options from plain-English menus, and save the file.

It comes in two versions built from the same page:

| | **Shoreline.exe** (desktop app) | **Shoreline (web version).html** |
|---|---|---|
| Make YAMLs for the 9 hand-made games | ✔ | ✔ |
| Make YAMLs for any other Archipelago game | ✔ (from your installed Archipelago) | ✘ |
| Search the community games list | ✔ (live) | ✔ (snapshot from the last build) |
| Install / uninstall APWorlds from GitHub | ✔ | ✘ |
| Check a YAML with Archipelago's own generator | ✔ | ✘ |
| Host a multiworld on your PC | ✔ | ✘ |
| Needs installing | No (one .exe) | No (open it in any browser) |

---

## What you need

### To use the desktop app (Shoreline.exe)

- **Windows 10 or 11.**
- **Microsoft Edge WebView2 Runtime.** Shoreline uses it to draw its window. It comes with
  Windows 11 and most updated Windows 10 PCs. If the app opens a blank window or won't start,
  install it from Microsoft's site (search "WebView2 Runtime").
- **Archipelago** installed ([archipelago.gg](https://archipelago.gg)). You need it to check YAMLs,
  to make forms for games beyond the 9 built-in ones, to install APWorlds and to host.
  Shoreline looks for it in the usual places (`C:\ProgramData\Archipelago`,
  `%LOCALAPPDATA%\Archipelago`, `C:\Program Files\Archipelago`, `C:\Archipelago`). If it isn't
  there, Shoreline asks you to pick the folder that contains `ArchipelagoGenerate.exe`.
- **Internet**, but only for the community games list and for downloading APWorlds. Making
  and saving YAMLs works offline.

### To use the web version

- Any up-to-date browser (Edge, Chrome, Firefox). It's a single file, so you can open it from
  your computer or share it, and it works offline. Fonts and the game data are built into it.

---

## Using it

1. **Add a game.** The list on the left ("My games") starts empty. Press the yellow
   **+ Add a game** button and search for your game.
   - The 9 hand-made games (Balatro, Bloons TD6, Hollow Knight, Hollow Knight: Silksong,
     Majora's Mask Recompiled, Metroid Fusion, Metroid: Zero Mission, Ocarina of Time,
     Super Metroid) have hand-written forms with an explanation on every option.
   - **Desktop app only:** any other game gets a form built automatically from Archipelago's own
     option templates. Games that need an extra APWorld can be installed from the search
     window, which downloads it from the game's GitHub release after you confirm. Use the
     **Installed APWorlds** and **Built into Archipelago** filters to narrow the list. The
     **ROM needed?** column tells you whether you'll need your own copy of the game file.
2. **Enter your slot name**, the name you'll use to join the room. Every player needs a
   different one. You can't save until it's filled in.
3. **Choose your options.** The main options are shown first. Groups marked **ADVANCED** are
   fine-tuning: they start folded away, and an option in them is only written to your YAML if
   you change it. Your goal is always written. Most options can also be set to 🎲 Random.
4. **Save** (desktop) or **Download .yaml** (web). The file is named after your slot name.
   Give it to whoever is hosting.
5. **Check** (desktop): runs Archipelago's generator on your YAML to confirm it works.
   "Unlucky shuffle" (a FillError) means the YAML is fine but that particular random roll
   didn't work out. Shoreline retries automatically.

### Hosting a game (desktop app)

Press **Host a game** at the top.

1. Add YAMLs: your own with one click, plus your friends' files.
   Shoreline warns you if two players share a slot name.
2. **Generate** makes the multiworld.
3. **Start server** runs `ArchipelagoServer.exe` on port **38281** in its own console window.
   Shoreline shows the address to connect to: `localhost` on your PC, or your local network
   address for others on your Wi-Fi. Friends outside your home need port forwarding, or use the
   **upload to archipelago.gg** option, which opens the upload page and shows you the game file.
4. Closing Shoreline while the server runs asks first, because closing it stops the server.

---

## Where Shoreline keeps its files

Everything it saves lives in **`%APPDATA%\ArchipelagoYamlMaker\`**:

| File / folder | What it is |
|---|---|
| `settings.json` | Your games list, slot names, chosen options, Archipelago folder, last save folder |
| `games_sheet_cache.json` | Cached copy of the community games list (refreshed every 24 hours, or with **Refresh list**) |
| `apworld_backups\` | APWorlds that were replaced or uninstalled. Nothing is deleted; it's moved here |
| `multiworld\players\` | YAMLs collected for hosting |
| `multiworld\output\` | Generated multiworld `.zip` files |

The web version keeps your choices in the browser's local storage instead.

Shoreline changes Archipelago's own files in only two places: it puts APWorlds into
`custom_worlds\` when you install, and it removes a game's options template from
`Players\Templates\` when you uninstall that game.

---

## How it works

```
Shoreline.exe
 ├─ app.py      opens a window (pywebview → Edge WebView2) showing index.html, and gives the
 │              page the things a browser can't do: files, Archipelago, installs, hosting
 ├─ core.py     settings, finding Archipelago, running its generator, hosting helpers
 ├─ worlds.py   the community games sheet, installed APWorlds, GitHub downloads, ROM checks
 └─ auto_forms.py  turns Archipelago's template YAMLs into option forms
index.html      the whole interface, and the only place the YAML text is written (JavaScript)
games.json      the 9 hand-made game forms + the glossary
```

- **One page, two versions.** `index.html` is the interface for both. The page notices when it
  is running inside the desktop app and shows the desktop-only parts (marked `class="desk"`).
  It calls Python through `pywebview.api.<name>(...)`.
- **Hand-made forms** come from `games.json`. Option names, choices and defaults were taken
  from the actual APWorlds and Archipelago's source for the installed version, not
  written from memory.
- **Automatic forms:** the app runs
  `ArchipelagoLauncher.exe "Generate Template Options" -- --skip_open_folder` so Archipelago
  writes a template for every installed game into `Players\Templates\`. `auto_forms.py` reads the
  descriptions, choices, ranges and defaults from that template.
- **The games list** is the community "Playable Worlds" Google Sheet, read through its
  Excel export because the CSV export loses the link addresses. The sheet's game names don't always
  match Archipelago's names, so `worlds.py` matches them up loosely ("Majora's Mask
  Recompiled" ↔ "Majora's Mask", Roman numerals, and so on).
- **Installing** finds the `.apworld` in the GitHub release the sheet links to, shows you
  which release and file it found, and only downloads after you confirm. It warns you if the game
  needs a newer Archipelago than yours.
- **ROM needed?** answers come from `rom_needs.json`, made by `update_rom_list.py`.

---

## Building it yourself

All code lives in `source\`. The main folder holds only what you use.

### Requirements

- **Python 3.12** (on this PC: `%LOCALAPPDATA%\Programs\Python\Python312\python.exe`, which isn't on PATH)
- Python packages:
  ```
  python -m pip install pywebview pyinstaller pillow
  ```
  (`pywebview` runs the window, `pyinstaller` packs the .exe, and `pillow` is only used by
  `make_logo.py`.) Everything else is from Python's standard library.
- Microsoft Edge (comes with Windows). Only needed by `make_logo.py` to draw the icon.

### Commands (run from `source\`)

| Command | What it does |
|---|---|
| `python build.py` | Checks `games.json` for mistakes, updates `index.html`, then builds `Shoreline.exe` and `Shoreline (web version).html` in the main folder |
| `python build.py --html` | Same, but skips the .exe (fast; for testing the page) |
| `python app.py` | Runs the desktop app straight from source, without building |
| `python make_logo.py` | Redraws `logo.svg` and `logo.ico`. Run `build.py` afterwards |
| `python update_rom_list.py` | Rechecks which games need a ROM and saves `rom_needs.json` (about 800 GitHub requests; uses `GITHUB_TOKEN` or a `gh` login if available). Add `--core-only` to check only the games built into Archipelago |

`build.py` builds fonts, the logo, game data and a snapshot of the games sheet into
`index.html`, so it stays a single file that works offline. If the sheet can't be downloaded,
the previous snapshot is kept.

### Files in `source\`

| File | Purpose |
|---|---|
| `index.html` | The interface (HTML/CSS/JS) |
| `games.json` | Hand-made game forms and the glossary |
| `app.py`, `core.py`, `worlds.py`, `auto_forms.py` | Desktop app (see "How it works") |
| `build.py` | Build script |
| `make_logo.py`, `logo.svg`, `logo.ico` | The logo |
| `update_rom_list.py`, `rom_needs.json` | The "ROM needed?" data |
| `fonts\` | Lexend Deca and Londrina Solid (SIL Open Font License, see `OFL-*.txt`) |

### Editing a hand-made game (`games.json`)

Each game has `groups` of `fields`. Field types:

- `choice`: pick one (`options: [[yaml_value, label], ...]`)
- `toggle`: on/off
- `range`: a number between `min` and `max`
- `multi`: tick several from a list
- `text_list`: one entry per line → a list
- `text_counts`: `Name: 2` per line → a mapping
- `numbers`: several named numbers
- `text`
- `rgb`

`def` is the default. `show_if` hides a field unless another field has a certain value. Groups
with `"advanced": true` only write options you changed. `build.py` refuses to build if it finds a
mistake, such as a default that isn't one of the choices or a key used twice. Option names and
values must match the game's APWorld exactly. Check them against the APWorld's code, not
from memory.

---

## Troubleshooting

- **"Couldn't find ArchipelagoGenerate.exe"**: choose your Archipelago folder (the one that
  contains `ArchipelagoGenerate.exe`).
- **A game shows "needs the desktop app"** in the web version: only the 9 hand-made games work
  in the browser.
- **"Archipelago couldn't load this game"**: the APWorld may need a newer Archipelago, or may be
  broken. Check the game's setup guide.
- **Install says it couldn't reach GitHub**: GitHub limits how often it can be asked without an
  account. Wait a while and try again.
- **Uninstall fails**: close Archipelago (it may have the file open) and try again.
- **Friends can't connect to your server**: they need your public IP and a forwarded port 38281,
  or upload the game to archipelago.gg instead.
