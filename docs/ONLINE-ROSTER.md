# Online roster: the server's pages and the list of changes
Nothing here may go into `GET /icehouse/online` apart from one flag: every launcher that is out now throws that whole page away
when it is longer than 4096 bytes, and then thinks no mod is allowed. So the details have their own page.

## 1. `GET /icehouse/online`: one more key
`"roster_info": true` only while page 2 has at least one entry in `rosters`. Missing: the launcher asks nothing and shows nothing.

## 2. `GET /icehouse/roster` (web port, no sign-in, JSON, at most 16384 bytes)
```json
{"icehouse_roster": 1,
 "rosters": [
  {"mod": {"name": "Center Ice mod", "version": "2026.12.22"}, "made": "2026-12-31",
   "lines": true, "ratings": true, "xfactors": false, "sticks": false,
   "list": "3f2a9c0d11e84b57", "changed": 412},
  {"mod": null, "made": "2026-12-31", "lines": false, "ratings": false, "xfactors": false, "sticks": false}],
 "rules": {"choose": true, "list": [["Period length", "3 minutes"], ["Rules", "NHL"]]}}
```
- `rosters`: one entry for each game that is named another roster NOW: the switch is on and the file is here and usable. At most 20.
  `mod` is exactly the name and version of the allowed mod; `null` is the game without a mod. No entry = that game keeps its own roster.
- `made`: the day the roster was made, YYYY-MM-DD.
- Four flags, all always there, true or false: `lines` (teams and lines updated), `ratings` (weekly ratings in it), `xfactors`
  (true = players HAVE X-Factors), `sticks` (stick and skate setups in it).
- `list` and `changed` (both or neither): the list of changes of page 3, and how many players are in it. `list` is the first 16
  characters, lower case, of the SHA-256 of that file's bytes.
- `rules`: what a new match gets now, as pairs of texts (the operator page's own names, at most 30; 40 characters each).
  `choose`: whether what both players pick on the game's own page counts. Missing = the launcher shows no rules.
- Never on this page: roster codes, file names, addresses, player accounts.

## 3. `GET /icehouse/roster/<list>` (the file as it is, `text/csv; charset=utf-8`, at most 4 MB; 404 when unknown)
Only names of 16 characters 0-9 a-f that page 2 holds. The launcher asks for it only when the player opens the list, checks it against
its name and keeps it.

## The list of changes (the same file everywhere: weekly roster, sticks and skates, server, launcher)
UTF-8 without BOM, comma, standard CSV quoting, first line exactly:
```
id,name,team,field,old,new
10860,Nikita Kucherov,TBL,c_slapshotpower,93,91
```
- One row per changed value. `id`: the player's game id, a whole number. `name`, `team` (short code, may be empty): only to show.
- `field`: the game's own field name as in nhl_game-meta.xml (`c_slapshotpower`, `skill_overall`, not shortened), `xsa1`-`xsa5` and
  `xza` for X-Factors, or `team` for a move (old and new are then team codes).
- `old`: the value in the roster that comes with the game or mod version. `new`: the value in the finished roster. Whole numbers
  as the game stores them, except for `team`. Rows where both are equal are left out.
- Sorted by id, then field. At most 60000 rows.
- The list that goes to the server is always made last, by comparing the finished file with the mod's own. Lists of single steps (only
  sticks and skates, say) have the same columns, with `old` = the value before that step, and are for checking.
