[![ICEHOUSE 0.1.2: new season, new look. The Center Ice mod with December 2026 rosters, new uniforms and scorebug, a 1.4 GB download, and PS4 Pro mode up to 4K](docs/images/banner-0.1.2.jpg)](https://github.com/MatusRiedl/nhl24-pc-icehouse/releases/latest)

# 🏒 ICEHOUSE: NHL 24 on PC

**Choose the folder with your NHL 24 PKGs. ICEHOUSE installs the game, updates it to 1.60 and starts it.**

A launcher by [ICEHOUSE and Puck Peak](#-credits), with [nhl24pc](https://github.com/HajDEO/nhl24pc) by HajDEO as the game engine.

[![Download](https://img.shields.io/badge/Download-Releases-1fe3e0?style=for-the-badge)](https://github.com/MatusRiedl/nhl24-pc-icehouse/releases/latest)

> **You need your own copy of NHL 24.** ICEHOUSE has no game files and doesn't tell you where to get them.

Discord: [Puck Peak](https://gg.puckpeak.com) · [Ice House](https://discord.gg/CjRw5SpDd2)

[What's new](CHANGELOG.md) · [Known issues](#-known-issues) · [Build it yourself](#-build-it-yourself) · [Licences](THIRD-PARTY.txt)

## 🚀 Get started

1. Download [`NHL-24-Icehouse.exe`](https://github.com/MatusRiedl/nhl24-pc-icehouse/releases/latest/download/NHL-24-Icehouse.exe) and put it in a folder of its own on a drive with about 45 GB free.
2. Start it and press **Choose PKG folder**. Point to the folder with your base game and 1.60 update, as PKGs or in a zip, 7z or rar.
3. Wait. ICEHOUSE puts the game engine in place and installs both PKGs.
4. Press **Play NHL 24**.

More in [QUICKSTART](QUICKSTART.md).

## ✨ What you get

| | |
|---|---|
| ![Play](docs/images/play.png) | ![Lines](docs/images/lines.png) |
| ![Ratings](docs/images/ratings.png) | ![Controls](docs/images/controls.png) |

**Set-up**
- 📦 One choice: your PKG folder. File names don't matter, zip, 7z and rar are unpacked for you, and your files are only read
- 🔁 If the update is missing, ICEHOUSE says so and goes on when you add it
- 🔒 Every download is checked before it is used

**Rosters, by ICEHOUSE**
- 🏒 Trades, numbers, ratings, X-Factors and every line, saved into the game and read back to check
- 🚫 X-Factors off for every player with one switch, and back with one click. New, tried on a copy of the game's files, also together with a roster update and weekly ratings, but not in a match yet
- 🔁 Trades of several players at once, and whole rosters edited in Excel
- ✅ A check for mistakes before every save, and your own edits stay after a roster update
- 📈 Player ratings from this week's real NHL games, worked out every Monday if you like
- 🔄 Rosters and lines compared with NHL.com and the AHL. Utah plays in Arizona's place, and a team left short calls up players from its farm team
- 📦 Mod packages (.cimspkg), such as the Center Ice mod: downloaded, put in, updated and removed on the Mods tab, with every file checked
- ↩️ **Put back the game's roster** undoes all of it

**Play**
- 🎮 Your choice of engine: nhl24pc, ICEHOUSE's build, or a shadPS4 emulator you have
- 💾 Your saves are backed up before every Play. The newest 10 stay. Put any of them back, or copy them to another engine
- 🖥️ Display mode, window size, FSR, sharpening, VSync, a frame rate limit up to 144 and more on one page
- ⚡ DLSS on NVIDIA RTX cards, and up to 4x frame generation (2x on RTX 40), with NVIDIA's files downloaded for you or your own
- 🧪 DLSS 5 on NVIDIA RTX cards, experimental, with our file or your own
- ⌨️ Every key, and the dead zone of both sticks

**Multiplayer (early test, made by B5nny)**
- 🌐 Save a player name once. After that **Play online** signs in by itself, with your own engine, saves and settings. **Play offline**, next to it, starts the game without the online server. New, not tried with the real game yet. When your mod isn't the one the server uses, it says so before the game starts, with a button that fixes it
- 📴 The game starts offline when the server is off, or when your game has roster edits (unless the server gives every player the same roster) or a mod package the server doesn't allow, and ICEHOUSE says why. A switch always starts it offline
- 🧱 Online play needs nhl24pc, the engine that comes with ICEHOUSE. With another engine the game starts offline
- 🧩 Online with a mod, such as the Center Ice mod, when the server allows it. You only meet players with the same mod, version and gameplay setting. New, only tried a little
- 🏒 Switches for Ones Now and World of CHEL: all arenas and players, no tutorials. Off at first and not tested yet. Only in launchers that came with them
- 🔗 Sign in with your CrossCrease ID, with friends and chat on a Friends tab, everyone else who is registered, and live matches on the Multiplayer tab. New: each only shows when the server offers it, and signing in is not tried with a real server yet
- 📺 Live page on the Multiplayer tab: who is online now and every match that is played, when the server offers it. You can hide your name. Not tested yet with a real server
- 🔑 After you sign in, the launcher suggests Discord or a password for your CrossCrease ID, so you can get back in on another PC. It is only a suggestion. Not tested yet with the real service
- 🟢 "Show me online" on the Friends tab: everyone on CrossCreaseNet sees that you are here while the launcher is open, offline games too. It is on, the launcher tells you before anyone sees you, and the switch lets you appear offline. Not tested yet with the real service
- 📋 The Multiplayer tab shows the roster, rating changes and match rules that the server gives everyone. New, not tried with a real server yet
- 📶 When the server has relays in other places, ICEHOUSE measures your ping to each, so the server can pick the best way for a match. New, not tried with real relays yet
- 🗂️ Logs and reports carry your player name, the date and the time, and your sign-in is taken out when the game closes. New, not tried after a real match yet
- 📣 The person who runs the server can close online play and leave a message. The launcher shows it, and the game starts offline until it is open again. New, not tried with the real server yet

## ⚠️ Known issues

- **Microsoft Defender blocks HajDEO's own download of nhl24pc v0.9.5.** ICEHOUSE comes with our build of the same source, without the `launcher.exe` that most antivirus programs flag. If your antivirus blocks a file, ICEHOUSE stops and tells you; it never works around antivirus.
- **The roster tools need one file from your own ICEHOUSE roster launcher** (`oo2core_9_win64.dll`). It is a commercial library that we may not give out.
- **NHL 24 doesn't have every player of today.** A roster update leaves out those it lacks, and can leave two players with the same number or an AHL team short of a goalie. **Check** on Roster lists what is left.
- **A custom roster made in the game hides roster edits.** ICEHOUSE tells you and can set it aside, after a backup.
- **DLSS 5 redraws the finished picture**, menus and score too, and is heavy on the graphics card. Its file (263 MB) is downloaded when you first switch it on. It was tried on an RTX 5080 only.
- **DLSS and frame generation need our build of the engine**, which comes with ICEHOUSE. NVIDIA's files (36 MB) are downloaded from Puck Peak's server when you first switch one on, or you choose your own on the Graphics tab. Frame generation also needs hardware-accelerated GPU scheduling in Windows and turns VSync off.
- **Multiplayer is an early test.** The server is not open to everyone yet, so online play is off, except for testers. An update switches it on. Testers have played whole Versus matches, and some matches still lose the connection.
- **Mod packages can change any file beside the game**, programs too. Only install ones from people you trust.
- This is an early version, tried on few PCs.
- ICEHOUSE's build and shadPS4 can be added, but NHL 24 has not been tried with them from this launcher.
- The European version (CUSA37934) is untested, and the Center Ice mod does not go into it yet: the mod is made for the US version (CUSA37933). The launcher has a part that fits it to the European one. It was only tried on a made-up copy, and it needs files that are not in this repository.

## 🔧 Build it yourself

Windows 10 or 11 with Python 3.11 and the .NET 8 SDK. ICEHOUSE's roster launcher (2026-12-24 v5) goes into the project folder first; its files are not in this repository.

```powershell
powershell -ExecutionPolicy Bypass -File packaging\build_helper.ps1
```

```powershell
powershell -ExecutionPolicy Bypass -File packaging\build.ps1
```

To pack online play in too, run this before `build.ps1`. The kit folder holds `nhl24-online.xml`, `server.json` and, if you like, `config.default.json`:

```powershell
python packaging\zip_online.py <kit folder> build\icehouse-online.zip
```

`build.ps1` runs the tests and makes `dist\NHL 24 Icehouse.exe`. Our changes to the game engine are in [engine](engine/README.md). To run from source: `python -m icehouse`. Its files then go to `run\`, or to the folder in `ICEHOUSE_HOME`. Every step up to a published version is in [docs/RELEASING.md](docs/RELEASING.md).

## 🙏 Credits

- **ICEHOUSE**, the modding team: the Center Ice mod, rosters, lines and ratings
- **[MatusRiedl](https://github.com/MatusRiedl)** and **Puck Peak**: the launcher
- **Iksperial**: maker of Puck Peak and [Faceoff](https://github.com/MatusRiedl/nhl27-pc-faceoff)
- **[B5nny](https://github.com/B5nny)**, of the ICEHOUSE team: multiplayer
- **[HajDEO](https://github.com/HajDEO/nhl24pc)**: nhl24pc, the game engine, built on **[shadPS4](https://github.com/shadps4-emu/shadPS4)**
- **[shutoutmexican30](https://github.com/shutoutmexican30)**: mod packages on the Updates and Mods tabs, and PS4 Pro mode
- **[CrossCrease](https://github.com/CrossCrease)**, by BustaCarl: CrossCrease ID and CrossCreaseNet
- **The testers** who played the online matches and sent their reports

Other games: [NHL Legacy](https://github.com/MatusRiedl/nhl-legacy-pc-online-blueline) · [NHL 19](https://github.com/MatusRiedl/nhl19-pc-online-overtime) · [NHL 27](https://github.com/MatusRiedl/nhl27-pc-faceoff)

Not affiliated with EA SPORTS, the NHL or Sony.
