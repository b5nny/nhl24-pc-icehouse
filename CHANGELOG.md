[![ICEHOUSE 0.1.2: new season, new look](docs/images/banner-0.1.2.jpg)](https://github.com/MatusRiedl/nhl24-pc-icehouse/releases/latest)

# Changelog

What changed in each version, for players.

## 0.1.3 (not released yet)

- Shaders, not tried in the game yet: the Graphics tab shows the engine's shader cache (pipelines, shaders, size, when it was filled, what the last start loaded and how much it still had to compile) and says in plain words when the engine reset it. Clear and rebuild puts the cache aside, keeps the old one until the new one has worked once, and never touches saves or settings. Prepare shaders builds every saved shader with a progress bar before the game opens; it needs an engine with the new option and says so when yours does not have it. Prepare needs an engine that has it; with another one the button is off and says so.
- Ready to test?, not tried in the game yet: a button on the Multiplayer tab that checks your game files, engine, player name and the server before you press Play, and says in plain words why two players would not be paired (a mod of the same version with another gameplay file, roster edits, a closed server). Play asks the same when the server names the gameplay file it expects.
- The report now also holds the graphics driver, the engine's and launcher's file codes, what the server said about mods, and the Ready to test result. The server's address is taken out of it, and the launcher shows the file when it is made. Nothing is sent by itself.
- Play online, not tried in the game yet: when your mod isn't the one the server uses, the launcher says so before the game starts. That is playing without Center Ice, an older or newer version, gameplay changes switched off, or a damaged gameplay file. One button fixes it, another plays anyway. Before, the game kept searching and never said why.
- Mods: the European edition of the game (CUSA37934) is told at once that the Center Ice mod is made for the US edition. Before, it was offered, downloaded, and then refused because of files "changed by something else".
- Mods, not tried with a real European game yet: ICEHOUSE can fit a mod made for the US edition to the European one (CUSA37934) by itself, with the same button. The two editions are not the same everywhere (crowd, benches, arena entrances, cutscenes): where the mod leaves such a thing alone, your game keeps its own. Launchers without the files for it still say that the mod is for the US one. Your game's own data stays as it is, every file is checked first, and Remove mod brings it back. Nothing changes for the US edition.
- Multiplayer: save a player name once. After that the button at the top right is Play online, and the game signs in by itself, with your own engine, saves and settings.
- When the server is off, or your game has roster edits or a mod package, the game starts offline and the launcher says why.
- Two buttons at the top right once a player name is saved: Play online and Play offline. Play offline does not contact the online server at all when it starts the game.
- Multiplayer: how many players are online now, with the players, games and goals so far, and a card for every match that is played on the server. Only when the person who runs the server switches it on. A player who hides the name is shown as "Hidden player". Not tested yet with a real server.
- Accounts: after you sign in with your CrossCrease ID, the launcher suggests once to connect Discord or set a password, so that you can get back in on another PC. Both go straight to CrossCrease, nobody has to, and it is also on the Multiplayer tab. Only there when the server has accounts. Not tested yet with the real service.
- Accounts: signing in works with the certificate of a real Ice House server. Before, the launcher refused it because of its date. Checked against the server without signing in; not tried with an account yet.
- Multiplayer: the card with the number of players online is only there when the server gives the numbers.
- The log window says when it shows only the end of a long log, and has a button for a report, which holds much more.
- Friends: you show as online on CrossCreaseNet while ICEHOUSE is open, also in the menus, in offline games and while the Ice House server restarts. Everyone there can see it, not only friends. The launcher says so first, and nobody sees you before you answer. Show me online on the Friends tab switches it off. With it on, "Ask to play" sends an online player a ready message. Not tested yet with the real service.
- Your saved player name is your name in the game offline too, instead of shadPS4. Your saves stay as they are.
- The Multiplayer tab shows whether the server is online, and has a switch to always start offline.
- The person who runs the server can close online play for a while and leave a message. The launcher shows it on the Play and Multiplayer tabs, and the game starts offline until it is open again.
- Online play with a mod, such as the Center Ice mod, when the person who runs the server allows it. You only meet players with the same version of it and the same gameplay setting. Otherwise the game starts offline, as before, and the launcher says why.
- X-Factors off for every player, offline too: a switch on the Updates tab of the roster tools, off at first. Saved rosters and running Franchise and Be a Pro saves keep their own. One click brings X-Factors back.
- Your own roster edits no longer keep you offline when the server gives every player the same roster. Your own is back when the game starts again.
- Online roster, not tested yet with a real server: the Multiplayer tab shows which roster and match rules the server gives every player, and lists every rating that was changed.
- Online roster: a button puts its ratings into your own game too, for offline play. Put back the game's roster takes them out again. Not tested yet.
- Lower ping, not tested yet: when the server has relays in other places, the launcher measures how far you are from each, in the background, and tells the server when you press Play. The server then picks the best way for each match.
- PS4 Pro mode can stay on when Play NHL 24 signs in to play online.
- Two switches on the Multiplayer tab, not tested yet: unlock all arenas and players in Ones Now, and skip the World of CHEL tutorials. They are off until you turn them on, and only there in launchers that came with them.
- CrossCreaseNet: sign in on the Multiplayer tab with your CrossCrease ID, and see your friends and chat on the Friends tab, with everyone else who is registered, whether they are playing, and a button to add them. Each is only there when the server offers it.
- Live matches on the Multiplayer tab: who plays online right now on the Ice House server, when it offers its list, and on CrossCrease's servers for their NHL games. You can hide your own name.
- Your online sign-in is taken out of the logs themselves as soon as the game closes, not only out of a report. Not tried after a real match yet.
- Logs and reports have the player name, the date and the time in their name, such as Player-2026-12-31-1913.log. Every run keeps its own log as soon as the game closes: the last 20, or 500 MB. Not tried after a real match yet.
- Weekly ratings also reach players that a mod has twice, such as the second Utah and Colorado teams in the Center Ice mod. Tried on a copy of the game's files, not in a match yet.
- Weekly ratings remember what every player started from separately for each mod version. Before, a game with a mod could start from another game's ratings. Tried on a copy of the game's files, not in a match yet.
- Launchers for the online test get the Update button too. The test server's address stays on the player's PC and is never in a release.
- Make a report is on the Multiplayer tab too, with the first steps in the game.
- The engine from the first online test launcher is updated by itself.
- Pressing Play again right after the game closed keeps the settings of the new game.
- The logs of the last six runs before the newest one are kept, so a run with a problem can still be looked at later.
- The Play tab says so when Windows logged a graphics driver error while the game ran, also when the game closed without an error code. The log of that run is kept.

## 0.1.2

- New Mods tab: download the Center Ice mod, put it in, update it and remove it, with one button each. You can play during the download, pause it, and go on after a lost connection. It goes in when the game is closed.
- The mod's gameplay changes have a switch of their own, and work with ICEHOUSE's engine.
- A much smaller download for mods: what your game already has is taken from your own files instead of downloaded again. Every file is the same as before, and is checked.
- A pop-up tells you when a newer mod is out. You can switch that off on the Mods tab.
- ICEHOUSE also finds mod packages, and zips with one in them, on every drive of this PC.
- The Updates tab is now called About.
- PS4 Pro mode, on the Graphics tab, drawn in 1080p, 1440p or 4K. ICEHOUSE changes a few bytes of the game's program the way ICEHOUSE's V3.2 package does, because the picture goes black without that, and puts them back when you switch it off.

## 0.1.1

- Fixed: NHL 24 could close with an error while a match was loading.
- Mod packages (.cimspkg), such as the Center Ice mod: ICEHOUSE finds the newest one in your Downloads folder, checks that it fits your game, puts it in and reads every file back. A newer package goes in the place of the old one, and Take it out puts every file back.
- Multiplayer, an early test made by B5nny: save a player name once, see the server, press Play online. Play online stays off until the server is open to everyone; an update switches it on. It has its own copy of the engine, with its own saves and settings, so your normal game stays as it is.
- A warning before online play when your game has roster edits or a mod package.
- Updates show on the first page, and a newer launcher puts its newer game engine in place by itself.
- A report no longer holds your online sign-in, and its logs cover a whole match.

## 0.1.0

- Choose your PKG folder once: ICEHOUSE puts the game engine in place, installs NHL 24 and its 1.60 update. A zip, 7z or rar with the PKGs in it works too.
- Play with nhl24pc, ICEHOUSE's build or a shadPS4 emulator you have.
- ICEHOUSE's roster tools: trades, numbers, ratings, X-Factors, lines, weekly ratings and roster updates. One button puts the game's own roster back.
- Weekly ratings count age, a poor season costs more than before, and a goalie no longer jumps after a few good games.
- Trade several players between two teams at once, with their new numbers.
- Edit the rosters in Excel and bring the file back in.
- A check for mistakes before every save: numbers worn twice, too few goalies, teams that are too full.
- Your own edits stay after a roster update or new ratings.
- If a save can't be finished, everything it had written is put back, so there is never half a trade in your game.
- A roster update gives Utah's players to Arizona's place in the game, and a team left short calls up players from its farm team.
- A warning when a custom roster made in the game hides your edits, and a button to set it aside.
- Save backups before every Play, Restore, and copying saves to another engine.
- Graphics settings, keyboard keys and stick dead zones. L1 and R1 change the tab.
- Buttons, tabs and switches that move when you use them, over a slowly moving background. It rests while you play or use another window, and Windows' "Animation effects" switch turns it all off.
- Buttons for our NHL Legacy, NHL 19 and NHL 27 launchers.
- Rosters checked when the launcher opens and new ratings every Monday, if you switch them on. Nothing goes into your game until you say so.
- A list of your last runs, with the log of a run that ended with an error.
- A frame rate limit of 60, 90, 120 or 144, and a frame rate counter.
- DLSS upscaling on NVIDIA RTX cards, and frame generation on RTX 40 and 50. NVIDIA's files are downloaded when you switch one on, or choose your own.
- Game priority, more details in the log, and a list to change between several copies of the game.
- DLSS 5 on NVIDIA RTX cards, experimental: with the file we provide, or your own.
- A new player starts in full screen, at 1080p.
- About, on the Updates tab: both Discords and a Ko-fi button to support the development.
- A Multiplayer tab, under construction.
- Launcher updates, and a report zip without your name or folders.
