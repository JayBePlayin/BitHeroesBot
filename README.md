# Bit Heroes Bot

A Windows autopilot for **Bit Heroes** (the Steam version). It holds the game inside its own window, plays the Autos you
switch on, and shows a recap of what the session earned and spent.

![The bot's window](docs/panel.png)

> **Unofficial fan project.** Not affiliated with or endorsed by the game's developer. Using bots may go against the
> game's terms of service and can get an account penalized. You use it at your own risk.

## Contents

- [Features](#features)
- [Requirements](#requirements)
- [Download and run](#download-and-run)
- [Windows SmartScreen and antivirus warnings](#windows-smartscreen-and-antivirus-warnings)
- [Using the bot](#using-the-bot)
- [The Autos](#the-autos)
- [Recaps](#recaps)
- [Troubleshooting](#troubleshooting)
- [Known limits](#known-limits)
- [Your data](#your-data)
- [Building it yourself](#building-it-yourself)
- [License and credits](#license-and-credits)
- [Disclaimer](#disclaimer)

## Features

- **Eight Autos:** Quest, Raid, PvP, World Boss, Invasion, Trials, Gauntlet and Fishing.
- **One after another.** The Autos you switch on run in the order of the tabs. One that runs out of energy, tickets or
  tokens is tried again later while the others go on.
- **Drop difficulty after a defeat**, if you want it: the next run is one step easier.
- **Locked tiers** are marked in the tier menus and never run.
- **Familiars:** persuade the ones you choose, or all of them, and decline the others.
- **The game's AUTO** is turned on only when it is really off.
- **Session recap** with a picture of every drop, saved as a web page.
- **Automatic restart** when nothing happens for 5 minutes, at most 3 times in a row.
- **Stopped means stopped:** when the autopilot is off, the bot never clicks in the game.

## Requirements

- Windows 10 or 11, 64-bit.
- Bit Heroes installed through Steam, with Steam running and signed in.
- The game in **English**: the bot reads its text.
- The game in **windowed mode**, which is how it starts by default.
- A screen of at least 1366 x 768. On small screens the panel is drawn smaller to fit.
- The game has to stay visible, and the bot uses your mouse while it plays, so use it when you're away from the PC.

There is nothing to install: no Python, no Tesseract, no fonts.

## Download and run

1. On the [Releases page](https://github.com/JayBePlayin/BitHeroesBot/releases), download `BitHeroesBot_v1.0.0.zip`.
2. Right-click the zip, choose **Extract All**, and pick any folder.
3. Start Steam and sign in.
4. Open `BitHeroesBot.exe`. The first start takes a few seconds.
5. The bot looks for the game in Steam's folders. If it doesn't find it, open the **General** tab (the gear) and choose
   `Bit Heroes.exe`, usually in `C:\Program Files (x86)\Steam\steamapps\common\Bit Heroes`.

## Windows SmartScreen and antivirus warnings

`BitHeroesBot.exe` isn't code-signed, because signing certificates cost money. Windows SmartScreen may therefore say
"Windows protected your PC", and some antivirus programs may flag it: programs packed into a single file that move the
mouse often are.

**Check your download first.** Each release lists the SHA-256 checksum of its zip. In PowerShell:

```powershell
Get-FileHash "$HOME\Downloads\BitHeroesBot_v1.0.0.zip" -Algorithm SHA256
```

If the result is the checksum in the release notes, the file is exactly the one published here. If it is different,
delete it and download it again from this page.

**Then run it.** In the SmartScreen window, click **More info**, then **Run anyway**. If your antivirus removed the file,
restore it from quarantine and allow it only if the checksum matched. If you'd rather not trust the exe,
[build it yourself](#building-it-yourself).

## Using the bot

1. Open the tab of each Auto you want, flip its switch on, and choose its settings. A switched-on Auto has a green
   border in the tab bar.
2. Press **START**, or the hotkey (F8 unless you change it in **General**). The bot starts the game if needed.
3. Press **STOP** or the hotkey again to stop. The recap opens.

While the autopilot runs, the settings are locked, except *Drop difficulty after a defeat*.

Other tabs:

- **General** (gear): the game's path, keeping the window on top, the start/stop hotkey.
- **Advanced** (wrench): a more detailed log, saving the log to a file, how long to wait before trying an Auto that ran
  out again, and a button to open the data folder.
- **Info** (book): a short guide, and the licenses.
- **Recaps** (scroll): every saved recap.

## The Autos

| Auto | Uses | Settings |
| --- | --- | --- |
| **Quest** | Energy | Zone, dungeon, difficulty (Normal, Hard, Heroic), familiars, drop after a defeat. The last dungeon of a zone has a single difficulty. |
| **Raid** | Raid shards | Raid, difficulty, familiars, drop after a defeat. |
| **PvP** | Tickets | Tickets per fight (1 to 5), and which opponent of the list to fight (1 is the top one). |
| **World Boss** | Xeals | Boss, tier, difficulty, how long to wait in the lobby for other players, drop after a defeat. It regroups after each victory. |
| **Invasion** | Badges | Badges per run (1 to 5), starting wave: the game's own, the highest unlocked, or one you choose. |
| **Trials** | Tokens | Tokens per run (1 to 5), tier, the highest or lowest difficulty of the tier, drop after a defeat. |
| **Gauntlet** | Tokens | Same as Trials. |
| **Fishing** | Worms | Which worms may be used. The first allowed worm you have is used, from Common up. Worms you don't tick are never used. |

Good to know:

- **Events.** Trials and Gauntlet take turns in the game, week by week, and Invasion isn't always on. An Auto whose event
  is off waits for it.
- **Drop difficulty after a defeat.** After a loss the next run is one step easier, for example Tier 6 Normal, then Tier 5
  Heroic. Losing on the easiest step stops that Auto until you press START again.
- **Tiers.** *Keep the game's tier* leaves the tier already set in the game. *Locked* marks tiers your game hasn't shown
  yet.
- **Familiars.** With *Persuade* on, the bot persuades the familiars ticked in the list, or every familiar if none is
  ticked. *Decline the others* declines the rest; without it, the bot waits for you to choose.
- **The game's own setting acts first.** In the game's Settings, *Auto-persuade with gold* and *Auto-bribe with gems* make
  the game persuade familiars by itself, and spend your gold or gems, before the bot is asked. Turn them off if you don't
  want that.
- The bot never buys refills, never spends gems and never bribes.

## Recaps

When you stop the autopilot after at least one finished run, a recap opens: runs won and lost, XP, gold and gems, every
drop with its picture and amount, the resources used, and a breakdown per Auto.

Each recap is also saved as a web page in `%APPDATA%\BitHeroes-Bot\recaps`. To open one again, use the **Recaps** tab, or
its **Open recaps folder** button and double-click the file. Every page holds its own pictures, so you can move it
anywhere.

*about* means the game itself only shows a rounded amount, such as 6.4K. *Unknown item* is a drop whose picture couldn't be captured. *Unknown* next to a total means the bot couldn't read a
number; it doesn't guess.

## Troubleshooting

| Problem | What to do |
| --- | --- |
| "General: choose the game (Bit Heroes.exe)" | The game wasn't found in Steam's folders. Choose it in **General**. |
| "The game can't log in" | Start Steam, sign in, then press START again. |
| "Something is in front of the game" | Another window covers the game. Move it away; the bot goes on by itself. *Keep the bot's window on top* in **General** prevents it. |
| The bot doesn't click, or clicks don't arrive | Windows gives the keyboard and mouse to the window you're using. Leave the PC alone after pressing START. If Steam or the game runs as administrator, run it normally. |
| "The hotkey is already used by another program" | Choose another one in **General**. |
| An Auto is skipped | The log under the game says why: its event is off, a raid is locked, or nothing is left to spend. It is tried again later. |
| Gold went down during a session | The game's *Auto-persuade with gold* setting. See [The Autos](#the-autos). |
| The text in the panel is very small | Your screen is small, so the panel was shrunk to fit. A higher screen resolution helps. |
| The bot restarted the game | Nothing had happened for 5 minutes. After 3 restarts in a row it stops and shows the recap. |
| Something else | Turn on *Detailed log* and *Save the activity log to a file* in **Advanced**, reproduce it, and open an issue with the log. |

Before sharing anything from the data folder, look at it: recaps show what your character earned, and when the bot gets
stuck it saves a picture of the game in `logs`.

## Known limits

- On the quest map, the dungeons after zone 6, dungeon 2 haven't been tried in the real game yet. If the bot picks the
  wrong one, please open an issue.
- Gauntlet and Invasion have only been tested offline so far, because the game didn't have them on.
## Your data

- Settings, logs, recaps and captured item pictures stay on your PC, in `%APPDATA%\BitHeroes-Bot`. Nothing is created next
  to the exe. To start over with default settings, close the bot and delete that folder.
- The bot has no online features: it sends nothing, checks for no updates and collects no statistics.
- It reads the game from the screen, and reads the log file the game writes, to count what you earned. It doesn't change
  the game's files or memory.

## Building it yourself

With [Python](https://www.python.org/downloads/) 3.15 (64-bit) on Windows, in a copy of this repository:

```powershell
python -m venv .venv
.venv\Scripts\python -m pip install -r requirements.txt
.venv\Scripts\python -m pytest tests
.venv\Scripts\python -m tools.build
```

The last command makes `BitHeroesBot.exe` in this folder. To run the bot without building it, use
`.venv\Scripts\python -m bitbot`.

```
bitbot/               the bot
  autos/              what each Auto does in the game
  engine/             autopilot, schedule, difficulty drops, stuck watchdog
  game/               reading the game's screens
  session/            recording a session, its recap, the item pictures
  ui/                 the panel
  winsys/             Windows: holding the game's window, pictures, mouse and keyboard
Icons/items/          pictures of items, used to recognize drops
resources/            art, fonts, positions and data, the Tesseract text reader
tests/                automatic tests
tools/build.py        builds the exe
third_party_sources/  source code that two of Tesseract's libraries ask to ship with them
```

## License and credits

- The bot's code is under the [MIT License](LICENSE).
- The list of familiars, `resources/data/familiars.json`, is based on the
  [Bit Heroes Wiki](https://bit-heroes.fandom.com/wiki/Familiar) and is under
  [CC BY-SA 3.0](https://creativecommons.org/licenses/by-sa/3.0/), not MIT.
- Tesseract, the fonts and every library, with their licenses: [THIRD_PARTY_LICENSES.txt](THIRD_PARTY_LICENSES.txt).
- The small pictures taken from the game (`Icons/items`, `resources/data/marks`) belong to the game's owners. They are
  only used to recognize what is on the screen and are not covered by the MIT License.

## Disclaimer

This is an unofficial fan project. It is not affiliated with, sponsored by or endorsed by the developer or publisher of
Bit Heroes. Bit Heroes, its names and its pictures belong to their owners.

Using bots may go against the game's terms of service and can lead to penalties, including the loss of your account. The
software comes without any warranty. You use it at your own risk.
