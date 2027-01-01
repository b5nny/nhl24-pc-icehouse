# Ready to test? and the tester report (branch tester-check, on play-offline)

Untested in the game. Unit tests only (`tests/test_ready.py`, plus the suite).

## What a tester sees
- **Multiplayer tab, "Ready to test?", Check:** green/amber/red lines for the game, engine, server, player name, offline switch, game files (mod, version, gameplay file code), roster edits, PS4 Pro mode and graphics driver. Red = the players will not meet or Play will not sign in. The last line ("Your files: ...") is one line to read to the other player.
- **Play online** asks the same question when the server names the gameplay file it expects and yours differs.
- **Make a report:** the zip now also has the graphics driver, engine and launcher file codes, the Ready to test result, and what the server said about mods (no address). The server's address is replaced by `<server>` in every file. The launcher selects the file in Explorer. Logs are whole (up to 60 MB), not a tail.

## Why the gameplay file code
The server pairs players by mod name | version | SHA-256 of `user\patches\nhl24.xml` (online_mods.py `of()`). On Dec 31, 9:02 to 9:08 PM two players with the same mod version were not paired because the files differed. The game says nothing. The launcher already sends that hash (`mod.gameplay`); now it also shows its first 8 characters.

## Server side (NOT changed; Dallas untouched)
The check works without any server change: the tester reads the code line to the other player. To make it automatic, the server's `GET /icehouse/online` would add `"gameplay": "<64 hex>"` to each allowed mod entry (the hash of the reference file, for example taken from the first player who signs in with that mod, or set in the Server Manager next to the roster code). `online.news()` already reads it when present and ignores it when not; older servers keep working.

## Not done (steps 3 to 5)
Same version for everyone, a notice after a server restart, a test card.

## Added Jan 1, 06:1x: graphics (changes 275)
- `gfx-profiles-275` is merged in. **Graphics tab, "Recommended for your card", Show:** lists the current and recommended window size, upscaler and sharpening with the reasons; Apply writes those three only (DLSS falls back to FSR when the engine, card or NVIDIA files can't). Frame cap, PS4 Pro mode and game memory are never touched; every setting stays changeable.
- **[GFX-nnn] lines:** `ready.gfx_lines` reads them from the engine's log (else the launcher's copy of the last run). Codes 101, 201, 202 and 301 give an amber "Graphics codes" line in Ready to test?; the report gets the lines under "graphics codes". An engine that writes none (every one before 275) gives no line and the report says so.
- Tests: `tests/test_ready.py` and `tests/test_gfxprofile.py` pass (22). The full suite has NOT passed on this tree: the runs of 10:03 to 10:10 PM failed only because another thread's suite and a stand-in nhl24.exe run at the same time (coordinator). Rerun when the PC is free.
