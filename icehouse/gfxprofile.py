"""Graphics settings that suit the card and the screen. Only how the game is drawn: size, upscaler, sharpening.
Nothing here touches gameplay, timing (frame cap, flip rate, PS4 Pro mode) or the game's own memory.

The numbers are ESTIMATES from the texture cache's limits and one measured session (a Versus wants 6.7 to 7.6 GB of
textures on a 16 GB card, no leak). No card but one has been tried: every profile is untested on real cards."""
import re

from . import config, nvidia

# The game's textures (6.7 to 7.6 GB in a Versus) do not depend on the window size: only the targets, the swap chain and
# the upscaler's history do, about 0.15 GB at 720p up to about 1.2 GB at 4K (a guess). So the size is limited by the card's
# memory, and the texture cache's own cleanup limits (engine patch gc-limits-small-cards) do the rest.
ORDER = ("720p", "1080p", "1440p", "4K")
MAX_BY_GB = ((4, "720p"), (6, "1080p"), (8, "1080p"), (12, "1440p"))      # up to this much memory: the largest size; above: 4K


def vendor(gpu):
    """'nvidia', 'amd', 'intel' or 'unknown', from the card's name."""
    name = (gpu or "").lower()
    if "nvidia" in name or "geforce" in name or re.search(r"\b(rtx|gtx)\b", name):
        return "nvidia"
    if "amd" in name or "radeon" in name:
        return "amd"
    if "intel" in name or re.search(r"\barc\b|\buhd\b|\biris\b", name):
        return "intel"
    return "unknown"


def _size_for(screen):
    """The largest of our sizes that is not bigger than the screen (width, height), or a size's name."""
    if screen in config.SIZES:
        return screen
    try:
        width, height = screen
    except (TypeError, ValueError):
        return "1080p"
    fit = [n for n in ORDER if config.SIZES[n][0] <= width and config.SIZES[n][1] <= height]
    return fit[-1] if fit else "720p"


def biggest(vram_gb):
    """The largest size that keeps a Versus smooth on this much card memory (an estimate); None: memory not known."""
    if not vram_gb:
        return None
    return next((size for gb, size in MAX_BY_GB if vram_gb <= gb), "4K")


def recommend(gpu, vram_gb, screen=None, want=None):
    """Settings for this card. want: a size the player asked for (else the screen's). Returns
    {"size", "upscale", "sharpen", "reasons": [...], "tested": False}; the keys are the names of config.engine_changes."""
    make, series = vendor(gpu), nvidia.series(gpu)
    size = want if want in config.SIZES else _size_for(screen)
    reasons = []
    top = biggest(vram_gb)
    if top is None:
        reasons.append("the card's memory is not known: size left as asked")
    else:
        asked = size
        if ORDER.index(size) > ORDER.index(top):
            size = top
            reasons.append(f"{vram_gb} GB of card memory is too little for {asked}: {size} is the largest that is smooth")
        if vram_gb <= 8:
            reasons.append(f"{vram_gb} GB is tight for a Versus: the engine's cleanup limits are raised for it")
    if make == "nvidia" and series >= 20:
        upscale = "dlss" if size != "720p" and _dlss_ok(series) else "fsr"
    else:
        upscale = "fsr"              # AMD, Intel and older NVIDIA cards: FSR works on every card
    if size == "720p":
        upscale = "off"
    sharpen = 40 if upscale != "off" else 0
    if upscale == "dlss":
        reasons.append("DLSS also needs an engine that has it: the launcher's own DLSS check decides")
    return {"size": size, "upscale": upscale, "sharpen": sharpen, "vendor": make, "reasons": reasons, "tested": False}


def _dlss_ok(series):
    return series >= 20


def apply(path, choice):
    """Write the recommendation into the engine's config.json with the same function the page uses. Returns the changes."""
    done = []
    for name in ("size", "upscale", "sharpen"):
        config.write_engine(path, name, choice[name])
        done.append((name, choice[name]))
    return done
