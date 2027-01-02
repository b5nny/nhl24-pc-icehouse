# Shaders: panel, Clear and rebuild, Prepare

Not tried in the game yet. The engine part is branch `shader-prepare-335` of the engine repository.

## What the Graphics tab shows

Pipelines and shaders in the engine's cache (`engines\<engine>\user\cache\CUSA3793x`), its size, when it was last filled,
what the last start loaded ("Preloaded N pipelines" in the engine log) and how many it still compiled while playing. When
the engine reset the cache or skipped it, one sentence says why. The log is read only while the game is closed.

## Try it (needs the engine built from shader-prepare-335, installed by hand)

1. Close NHL 24. Open the launcher, Graphics tab: the Shaders card shows numbers that fit the folder
   `engines\nhl24pc\user\cache\CUSA37933`.
2. Press Prepare. The bar moves and the game window does not stay open. It ends with "Done: N of N pipelines built".
   If the engine is an older one, the launcher says it can't prepare yet and no game is left running.
3. Play a short offline game. Close it. The card should say the last start loaded about the same N and compiled few.
4. Press Clear and rebuild. `CUSA37933` becomes `CUSA37933.old`; saves and settings are untouched.
5. Play once more and close. The card shows a small new cache; after a start that closed normally the `.old` folder is
   deleted once the new cache holds half as many pipelines as the old one.

If something looks wrong: rename `CUSA37933.old` back to `CUSA37933`.
