# Shoreline — a YAML maker for Archipelago

Shoreline helps you make the settings file (the **YAML**) you need to join an
[Archipelago](https://archipelago.gg) multiworld. You don't have to edit text by hand.
Pick a game, choose your options from plain-English menus, and save the file.

It's a Windows app: one file, `Shoreline.exe`, with nothing to install.

---

## What you need

- **Windows 10 or 11.**
- **Microsoft Edge WebView2 Runtime.** Shoreline uses it to draw its window. It comes with
  Windows 11 and most updated Windows 10 PCs. If the app opens a blank window or won't start,
  install it from Microsoft's site (search "WebView2 Runtime").
- **Archipelago** installed ([archipelago.gg](https://archipelago.gg)). Shoreline reads each game's
  options from it, and uses it to check YAMLs, install APWorlds and host. (Without it, only the 9
  hand-made games work, using the options as they were written.)
  Shoreline looks for it in the usual places (`C:\ProgramData\Archipelago`,
  `%LOCALAPPDATA%\Archipelago`, `C:\Program Files\Archipelago`, `C:\Archipelago`). If it isn't
  there, Shoreline asks you to pick the folder that contains `ArchipelagoGenerate.exe`.
- **Internet**, but only for the community games list and for downloading APWorlds. Making
  and saving YAMLs works offline.

---

## Using it

1. **Add a game.** The list on the left ("My games") starts empty. Press the yellow
   **+ Add a game** button and search for your game.
   - Every game gets its form from Archipelago's own option list.
   - Some games also have hand-written labels and plain-English help on every option (see
     "Editing a hand-made game" below to add your own).
   - Games that need an extra APWorld can be installed from the search window, which downloads it
     after you confirm. That works for nearly every game on the list. The few exceptions only have
     a download on Discord, itch.io or a mod site, so use **Open download page** for those. When an installed APWorld has a newer
     release, the list marks it with **· update**, and **Update APWorld** installs it.
   - Use the **Installed APWorlds** and **Built into Archipelago** filters to narrow the list. The
     **ROM needed?** column tells you whether you'll need your own copy of the game file.
2. **Enter your slot name**, the name you'll use to join the room. Every player needs a
   different one. You can't save until it's filled in.
3. **Choose your options.** The main options are shown first. Groups marked **ADVANCED** are
   fine-tuning: they start folded away, and an option in them is only written to your YAML if
   you change it. Your goal is always written.
   - Most options can be set to 🎲 **Random**. Dropdowns also have 🎲 **Weighted random…**:
     give each choice a number, and higher numbers are more likely (for example 70 and 30).
   - Boxes that take item or location names, like "Start with these items", suggest names as you
     type, and point out names the game doesn't have.
4. **Save YAML**. The file is named after your slot name.
   Give it to whoever is hosting.
5. **Check with Archipelago**: runs Archipelago's generator on your YAML to confirm it works.
   "Unlucky shuffle" (a FillError) means the YAML is fine but that particular random roll
   didn't work out. Shoreline retries automatically.

### Game colors

Every game has its own color, shown on its tile and under its title. To change it, open the game and click the
**Color** box next to **Remove**: pick one of the ready-made colors, or **Other…** for any color. **Reset** goes
back to the original. It only changes how the game looks in Shoreline, not your YAML.

### Setups

Each game can keep several **setups**, each with its own options and slot name. Examples are
"Chill run" and "Race", or one per friend if you make their YAMLs. Use the **Setup** dropdown
under the slot name to switch. **New setup…** starts one with every option at its default, and
**Duplicate…** copies the current one. There's no Save button: every change is saved
automatically, so a setup is always as you left it.

### Opening a YAML

**Open a YAML** (at the top) loads any YAML into the form, for example last week's file or a
friend's. It opens into a new setup named after the file, so nothing you have is overwritten.
Anything Shoreline can't show (an option the game doesn't have, `triggers`, more than one player
in a file) is listed when it opens.

### Connecting to a game

**Connect** (at the top) is for a game that has already been generated and is running, on
someone's PC or on archipelago.gg. Shoreline doesn't play the game itself: you connect from your
game's own Archipelago mod or client. The Connect window puts what you need in one place:
- **The room address:** `localhost:38281` for a game on your own PC. Games on archipelago.gg have
  their own port, so paste the room's link and Shoreline finds the address.
- **Your slot name and the password**, with a button to copy them.
- **A link to the game's setup guide**, and a note when the game runs through an emulator client.
- **Archipelago's Text Client** (for the chat and hints), opened already connecting to the room.

You can only connect with a slot name that's in that game. A new player means generating again.

### Hosting a game

Press **Host a game** at the top.

1. Add YAMLs: your own with one click, plus your friends' files.
   Shoreline warns you if two players share a slot name. Files with the same name (two
   `Player.yaml`s) are both kept: the second becomes `Player (2).yaml`.
2. **Generate** makes the multiworld.
3. **Start server** runs `ArchipelagoServer.exe` on port **38281** in its own console window.
   Shoreline shows the address to connect to: `localhost` on your PC, or your local network
   address for others on your Wi-Fi. The port is always 38281. Friends outside your home would
   need it forwarded on your router, so for them use archipelago.gg instead (next step).
4. **Host it on archipelago.gg instead:** the website hosts the game for free, for friends anywhere.
   1. Shoreline opens the upload page and shows the game file.
   2. Upload it, then click **Create New Room**.
   3. Copy the room page's link and paste it into **Room link**.

   Shoreline shows the address friends connect to and remembers the room for the Connect window.
   Rooms sleep when nobody's playing; opening the room page wakes them up, and the port can
   change, so the room link is the best thing to share.
5. Closing Shoreline while the server runs asks first, because closing it stops the server. If
   Shoreline was closed some other way (a crash, or End task in Task Manager), the server keeps
   running. The next time you open **Host a game**, Shoreline says so, and **Stop** ends it.

### Using the keyboard

Everything except dragging games into a new order works without a mouse:

- **Tab** and **Shift+Tab** move between controls, and **Enter** or **Space** presses them. **Escape** closes a pop-up.
- **In a list of games or players:** Tab goes to the list, the arrows, Home and End move, and Enter or Space picks.
  In Add a game, the down arrow goes straight from the search box to the first game found.
- **In a dropdown:** the arrows, Home, End or typing a name move, Enter picks, and Escape closes it.

---

## Where Shoreline keeps its files

Everything it saves lives in **`%APPDATA%\ArchipelagoYamlMaker\`**:

| File / folder | What it is |
|---|---|
| `settings.json` | Your games list, setups, slot names, game colors, chosen options, Archipelago folder, last save folder and room |
| `games_sheet_cache.json` | Cached copy of the community games list (refreshed every 24 hours, or with **Refresh list**) |
| `names_builtin.json`, `names\` | Item and location names for the suggestions (refreshed weekly / when a game's APWorld changes) |
| `update_check.json` | The last check for APWorld updates (at most every 12 hours) |
| `apworld_backups\` | APWorlds that were replaced or uninstalled. The 5 newest backups of each are kept |
| `multiworld\players\` | YAMLs collected for hosting |
| `multiworld\output\` | Generated multiworld `.zip` files (the 10 newest are kept) |
| `shoreline.log`, `shoreline.log.1` | The error log, for when something goes wrong (1 MB at most) |
| `settings (last opened).json` | A copy of your settings from the last time Shoreline started fine |

Shoreline changes Archipelago's own files in only two places: it puts APWorlds into
`custom_worlds\` when you install, and it removes a game's options template from
`Players\Templates\` when you uninstall that game.

### Backup and recovery

- **Backing up your settings:** close Shoreline, then copy `settings.json` from
  `%APPDATA%\ArchipelagoYamlMaker\` somewhere safe. That one file holds your games, setups, slot
  names and options. To restore it, close Shoreline and copy it back.
- **Automatic copy:** every time Shoreline starts fine, it saves a copy called
  `settings (last opened).json`. If your settings ever go wrong, close Shoreline, delete
  `settings.json`, and rename that copy to `settings.json`.
- **Damaged settings:** if `settings.json` can't be read (for example after a crash or power cut
  while saving), Shoreline doesn't overwrite it. It moves it aside as
  `settings (damaged <date> <time>).json`, starts fresh, and tells you. If only some parts are
  wrong (for example after editing the file by hand), Shoreline resets just those parts, keeps a
  copy of the old file under the same kind of name, and tells you. Either way, you can then
  restore `settings (last opened).json` as above.
- **If settings can't be saved** (the folder is read-only or full, or another program has locked
  the file), a red bar at the top says so. It disappears once saving works again. Until then,
  changes are lost when Shoreline closes.
- **Your YAML files** are saved wherever you choose, and Shoreline never deletes them. To edit one
  again later, use **Open a YAML**.
- **An APWorld you replaced or uninstalled** is in `apworld_backups\`, named like
  `20261201-092429_pokemon_crystal.apworld` (the date and time it was backed up). To put it back:
  1. Close Archipelago.
  2. Copy the file into Archipelago's `custom_worlds\` folder.
  3. Remove the date and time from the start of the name.
  4. If a newer copy of the same game is in `custom_worlds\`, move it out, because Archipelago
     can't load the same game twice.

  Shoreline keeps the 5 newest backups of each APWorld.
- **Generated games** in `multiworld\output\` are kept until there are more than 10. Copy any you
  want to keep for good somewhere else.
- **The code** is in git. Every change is a commit, and each release is tagged (v1.0, v1.1 …), so
  any earlier version can be restored.

---

## How it works

```
Shoreline.exe
 ├─ app.py      opens a window (pywebview → Edge WebView2) showing index.html, and gives the
 │              page everything: game forms, files, Archipelago, installs, hosting
 ├─ core.py     settings, finding Archipelago, running its generator, hosting helpers
 ├─ applog.py   the error log
 ├─ worlds.py   the community games sheet, installed APWorlds, GitHub downloads, ROM checks,
 │              update checks
 ├─ item_names.py  item and location names for the suggestions
 └─ auto_forms.py  turns Archipelago's template YAMLs into option forms, and lays the
                   hand-made games over them
index.html      the whole interface, and the only place the YAML text is written (JavaScript)
games.json      the hand-made text for some games + the glossary
```

- **The page asks the app for everything** through `pywebview.api.<name>(...)`. It can't run on
  its own in a browser.
- **Archipelago's option list:** the app runs
  `ArchipelagoLauncher.exe "Generate Template Options" -- --skip_open_folder` so Archipelago
  writes a template for every installed game into `Players\Templates\`. `auto_forms.py` reads the
  descriptions, choices, ranges and defaults from that template. When a game's APWorld, or
  Archipelago itself, is newer than its template, the templates are rewritten when you open the game.
- **Hand-made games are a layer on top**, so they can't go out of date:
  - Option names, choices, limits and defaults always come from the installed game.
  - `games.json` adds the friendly labels, help text, order and groups.
  - If a game adds an option, it appears in an ADVANCED **More options** group with Archipelago's
    own description.
  - If a game removes an option, it disappears.
  - If an option changes so much that the hand-made version would write the wrong kind of
    value (for example, on/off became a list), Archipelago's version is used instead.
  - If the game isn't installed in Archipelago, the hand-made form is used as written.
- **The games list** is the community "Playable Worlds" Google Sheet, read through its
  Excel export because the CSV export loses the link addresses. The sheet's game names don't always
  match Archipelago's names, so `worlds.py` matches them up loosely (extra words like
  "Recompiled" or "Remastered", Roman numerals, and so on).
- **Installing** finds the `.apworld` from the download link the sheet gives, shows you which
  release and file it found, and only downloads after you confirm. It warns you if the game needs a
  newer Archipelago than yours. Places it looks, in order:
  1. The `.apworld` attached to the newest release, on GitHub, GitLab, or a Gitea/Forgejo site
     like Codeberg.
  2. An `.apworld` inside a release's `.zip`. Only the zip's file list and that one file are
     downloaded.
  3. An `.apworld` kept as a file in the repository.
  4. A link that goes straight to an `.apworld`.

  Downloads only travel over encrypted connections (`https://`). `http://` links are switched to `https://`,
  and a site that sends the file unencrypted anyway is refused.
- **Better download links** go in `source\download_links.json` (sheet game name → link). They
  replace the sheet's link everywhere: installing, update checks and the ROM check. Use it for
  games the sheet only links to a Discord post.
- **ROM needed?** answers come from `rom_needs.json`, made by `update_rom_list.py`.
- **Item and location names** for games built into Archipelago come from archipelago.gg's public
  list (fetched in the background at startup, at most once a week). For installed community games
  that don't need a ROM, Shoreline makes a quick test game in a temporary folder and reads the names
  from its spoiler log. It never does this for ROM games, because their output asks for the ROM.
  Lists from a test game can miss a few names, so only complete lists flag unknown names.
- **Opening a YAML** is read with PyYAML (`yaml.safe_load`) in Python, then matched to the form in
  the page.

---

## Building it yourself

All code lives in `source\`. The main folder holds only what you use.

### Requirements

- **Python 3.12** or newer, on Windows. It's often not on PATH; it's usually at
  `%LOCALAPPDATA%\Programs\Python\Python312\python.exe`.
- Python packages, from the main folder:
  ```
  python -m pip install -r requirements.txt
  ```
  `requirements.txt` lists the tested versions:
  - `pywebview` runs the window.
  - `pyyaml` reads YAML files.
  - `pyinstaller` packs the .exe.
  - `pillow` is only used by `make_logo.py`.
  - `ruff` checks the code.

  Everything else is from Python's standard library.
- Microsoft Edge (comes with Windows). The interface tests use it, and `make_logo.py` uses it to
  draw the icon.

### Commands (run from `source\`)

| Command | What it does |
|---|---|
| `python build.py` | Checks `games.json` for mistakes, updates `index.html`, then builds `Shoreline.exe` in the main folder |
| `python build.py --html` | Same, but skips the .exe (fast; then try it with `python app.py`) |
| `python app.py` | Runs the app straight from source, without building |
| `python new_game.py "Game Name"` | Drafts a hand-made entry for a game in `games.json` from Archipelago's options (see below). Add `--templates` to ask Archipelago to rewrite its templates first |
| `python make_logo.py` | Redraws `logo.svg` and `logo.ico`. Run `build.py` afterwards |
| `python update_rom_list.py` | Rechecks which games need a ROM and saves `rom_needs.json` (about 800 GitHub requests; uses `GITHUB_TOKEN` or a `gh` login if available). Add `--core-only` to check only the games built into Archipelago |

`build.py` builds the fonts and logo into `index.html`, and packs it with `games.json` and
`rom_needs.json` into the .exe.

### Testing

Run the tests after a change, from the main folder:

```
python tests\run.py                 basics, logic and the interface (about 20 seconds)
python tests\run.py --archipelago   also: Archipelago's generator accepts the YAMLs Shoreline writes
python tests\run.py --online        also: real downloads for games with tricky download links
python tests\run.py --all           everything above (a few minutes)
python tests\run.py --real-app      also: the built Shoreline.exe itself (build it first)
```

`--real-app` starts the real `Shoreline.exe` a few times, with its own temporary settings, and drives
it through WebView2's debugging port (`tests\cdp.py`). **Its windows appear on the screen for about a
minute.** It covers:
- a new PC with no Archipelago and no internet;
- settings surviving a normal close;
- the games list loading;
- a real "Check with Archipelago" and the Text Client starting with the right room and name;
- a second Shoreline only saying it's already open.

They also run **Ruff**, a Python checker that catches likely mistakes such as unused or misspelled
names and common bug patterns. It's in `requirements.txt`. You can also run it on its own
with `python -m ruff check`. Its settings are in `ruff.toml`.

The tests check that the code compiles, `games.json` is valid, hand-made games layer correctly, the
right `.apworld` is picked (also in repos shared by several games), YAMLs open back exactly, setups
work, and pop-up lists can be clicked. The interface tests run the real `index.html` in a hidden
Microsoft Edge window.

The tests are safe to run on your own PC. They use a temporary settings folder, so your real
settings are never touched. Installing, uninstalling, saving and hosting are switched off.
Archipelago is only asked to check YAMLs (`--skip_output`), never to change anything. See
`tests\helpers.py`.

**On GitHub:** after every push, and every Monday, GitHub runs Ruff and the basic tests on a fresh Windows
PC, checks that the .exe still builds, and checks the libraries for known security holes (see the
**Actions** tab, and `.github\workflows\tests.yml`). The Archipelago, online and real-app tests still
need to be run on your own PC before a release. Once a month, Dependabot suggests library updates as
pull requests. Nothing changes until one is merged.

### Files in `source\`

| File | Purpose |
|---|---|
| `index.html` | The interface (HTML/CSS/JS) |
| `games.json` | Hand-made labels and help for some games, and the glossary |
| `app.py`, `core.py`, `applog.py`, `worlds.py`, `item_names.py`, `auto_forms.py` | The app (see "How it works") |
| `new_game.py` | Drafts a hand-made game entry |
| `build.py` | Build script |
| `make_logo.py`, `logo.svg`, `logo.ico` | The logo |
| `update_rom_list.py`, `rom_needs.json` | The "ROM needed?" data |
| `download_links.json` | Better download links than the sheet's, found by hand |
| `fonts\` | Lexend Deca and Londrina Solid (SIL Open Font License, see `OFL-*.txt`) |

### Editing a hand-made game (`games.json`)

To add a game, run `python new_game.py "Game Name"` (Archipelago's name for the game). It
writes a draft entry with every option, using Archipelago's own labels and descriptions, in
alphabetical order. Then:
1. Rewrite the labels and help in plain English.
2. Arrange the groups.
3. Remove `"advanced": true` from the groups everyone should see. The draft starts with every
   group marked advanced, so its YAML stays small until you decide.

Because the installed game's own option list always wins on names, choices, limits and defaults,
`games.json` mainly needs good **labels, help, order and groups**. Choices and defaults written
there are only used when the game isn't installed in Archipelago.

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

To remove a hand-made game, delete its entry and add its id to `"retired"` at the top
(`"id": "Archipelago's game name"`). People's saved settings for it then move to the regular form
of that game.

`def` is the default. `show_if` hides a field unless another field has a certain value. Groups
with `"advanced": true` only write options you changed. `build.py` refuses to build if it finds a
mistake, such as a default that isn't one of the choices or a key used twice. Option names and
values must match the game's APWorld exactly. Check them against the APWorld's code, not
from memory.

---

## Known limitations

- **Windows only.** Shoreline uses Windows' built-in Edge engine (WebView2) for its window, and
  Archipelago's Windows programs. It has been tested on Windows 11. Windows 10 should work but
  hasn't been tested yet.
- **Some games can't be installed with one click.** About 30 games on the community list (out of
  nearly 900) can't be. Most only have a download on Discord, itch.io or a mod site, and a few
  link to a project that's gone. For those, use **Open download page** and put the `.apworld` in
  Archipelago's `custom_worlds\` folder yourself.
- **APWorlds are programs that Archipelago runs.** Shoreline checks that it's installing the right
  game's file, from the link on the community list, and asks first. It can't check that the file
  is safe, so only install games from sources you trust.
- **Item and location name suggestions:**
  - Games built into Archipelago have complete lists, downloaded from archipelago.gg.
  - Installed community games that don't need a ROM get their names from a quick test game, so
    their lists can miss a few names. Shoreline only suggests names for those and never flags a
    name as wrong.
  - Other games have no suggestions.
- **Hand-written labels and help** exist for only a few games. Every other game uses
  Archipelago's own option names and descriptions.
- **Weighted random** works for dropdowns only. On/off switches and numbers can be set to plain
  🎲 Random. Opening a YAML that gives them odds sets them to plain Random, and Shoreline tells you.
- **Opening a YAML** loads one player and one game. If a file holds several players, or picks a
  random game, Shoreline opens the first player and the likeliest game. `triggers`,
  `linked_options` and `requires` can't be edited, so they're left out, and Shoreline tells you.
- **One Shoreline at a time.** Opening it a second time only shows "already open".
- **Hosting:** friends outside your home network need port 38281 forwarded on your router, or use
  the upload to archipelago.gg instead.

---

## Troubleshooting

- **Something went wrong and you want help**: press **Open the log** at the bottom of the page and send
  `shoreline.log` to whoever helps you. It lists errors, and your Shoreline, Windows and Python versions.
  Windows user names are taken out of folder paths. It can mention games, file names and player names.
- **"Couldn't find ArchipelagoGenerate.exe"**: choose your Archipelago folder (the one that
  contains `ArchipelagoGenerate.exe`).
- **A hand-made game says its options "couldn't be checked against the latest version"**: the
  game isn't installed in your Archipelago, so the options shown are the ones written in
  `games.json`. Install its APWorld and open the game again.
- **"Archipelago couldn't load this game"**: the APWorld may need a newer Archipelago, or may be
  broken. Check the game's setup guide.
- **Install says it couldn't reach the download site**: GitHub limits how often it can be asked
  without an account, and smaller Git sites are sometimes down. Wait a while and try again.
- **Uninstall fails**: close Archipelago (it may have the file open) and try again.
- **Friends can't connect to your server**: they need your public IP and a forwarded port 38281,
  or upload the game to archipelago.gg instead.
