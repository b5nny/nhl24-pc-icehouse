# Graphics profiles (change 275) - not in the page yet, not tried on any card

`icehouse/gfxprofile.py` turns card name, card memory and screen into size, upscaler and sharpening:
NVIDIA RTX gets DLSS (if the engine has it), every other card FSR, 720p none. Largest size by card memory:
4 GB 720p, 6 to 8 GB 1080p, 10 to 12 GB 1440p, 16 GB and up 4K. The player's own choice stays the starting point
and can always be changed on the Graphics tab. It never touches frame cap, PS4 Pro mode, flip rate or game memory.
The numbers are estimates. Open: a "Recommended" button (api.py and app.js are in the tester-check branch; add it after that merges).
