"""Graphics profiles: what the card and the screen get. Estimates: see the module's note."""
import pytest

from icehouse import config, gfxprofile as g


@pytest.mark.parametrize("gpu, make", [
    ("NVIDIA GeForce RTX 3080 Laptop GPU", "nvidia"), ("NVIDIA GeForce GTX 1660", "nvidia"),
    ("AMD Radeon RX 7800 XT", "amd"), ("Intel(R) Arc(TM) A770", "intel"), ("Intel(R) UHD Graphics 630", "intel"),
    ("Microsoft Basic", "unknown"), (None, "unknown")])
def test_vendor(gpu, make):
    assert g.vendor(gpu) == make


def test_sixteen_gb_keeps_4k_and_eight_gb_does_not():
    assert g.recommend("NVIDIA GeForce RTX 3080 Laptop GPU", 16, want="4K")["size"] == "4K"
    small = g.recommend("NVIDIA GeForce RTX 3070", 8, want="4K")
    assert small["size"] == "1080p"
    assert any("too little" in r for r in small["reasons"])


def test_never_asks_more_than_the_screen_and_never_below_720p():
    assert g.recommend("AMD Radeon RX 580", 4, screen=(1920, 1080))["size"] == "720p"
    assert g.recommend("AMD Radeon RX 580", 1, want="4K")["size"] == "720p"
    assert g.recommend("x", 16, screen=(1280, 720))["size"] == "720p"


def test_unknown_memory_changes_nothing_but_says_so():
    out = g.recommend("Some Card", None, want="1440p")
    assert out["size"] == "1440p" and "not known" in out["reasons"][0]


def test_upscaler_by_make():
    assert g.recommend("NVIDIA GeForce RTX 4070", 12, want="1440p")["upscale"] == "dlss"
    assert g.recommend("NVIDIA GeForce GTX 1660", 6, want="1080p")["upscale"] == "fsr"
    assert g.recommend("AMD Radeon RX 7800 XT", 16, want="1440p")["upscale"] == "fsr"
    assert g.recommend("Intel(R) Arc(TM) A770", 16, want="1440p")["upscale"] == "fsr"
    assert g.recommend("AMD Radeon RX 580", 4, want="720p")["upscale"] == "off"
    assert [g.biggest(x) for x in (4, 6, 8, 10, 12, 16, 24, None)] == ["720p", "1080p", "1080p", "1440p", "1440p", "4K", "4K", None]


def test_only_drawing_settings_are_named():
    out = g.recommend("NVIDIA GeForce RTX 3060", 12, want="1080p")
    for name in ("size", "upscale", "sharpen"):
        config.engine_changes(name, out[name])          # all known, valid values
    assert not {"cap", "pro", "memory", "smooth", "vsync"} & set(out)
    assert out["tested"] is False


def test_apply_writes_and_keeps_the_rest(tmp_path):
    path = tmp_path / "config.json"
    path.write_text('{"General": {"neo_mode": true}, "GPU": {"vblank_frequency": 144}}')
    g.apply(str(path), g.recommend("NVIDIA GeForce RTX 3060", 12, want="1080p"))
    data = config.read_engine(str(path))
    assert data["size"] == "1080p" and data["pro"] is True and data["cap"] == 144
