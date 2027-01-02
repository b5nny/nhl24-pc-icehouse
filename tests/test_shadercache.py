"""The shader cache panel: counting, the reason for a reset, clear and rebuild."""
import os

from icehouse import shadercache as s


def make(user, name, pipelines, profile=True):
    d = os.path.join(user, "cache", name)
    os.makedirs(d, exist_ok=True)
    for i in range(pipelines):
        for ext in (".key", ".meta", ".spv"):
            with open(os.path.join(d, f"{i}{ext}"), "wb") as f:
                f.write(b"x" * 10)
    if profile:
        with open(os.path.join(d, "profile.bin"), "wb") as f:
            f.write(b"p")


def test_counts_each_cache_and_knows_the_region(tmp_path):
    make(str(tmp_path), "CUSA37933", 3)
    make(str(tmp_path), "CUSA37934-motion", 2)
    found = {c["name"]: c for c in s.scan(str(tmp_path))}
    assert found["CUSA37933"]["pipelines"] == 3 and found["CUSA37933"]["shaders"] == 3 and found["CUSA37933"]["region"] == "US"
    assert found["CUSA37934-motion"]["motion"] and found["CUSA37934-motion"]["region"] == "EU"


def test_no_cache_folder_is_an_empty_list(tmp_path):
    assert s.scan(str(tmp_path)) == [] and s.summary(str(tmp_path))["pipelines"] == 0


def test_log_reading_takes_only_the_last_start():
    log = ("[Config] Vulkan PipelineCacheEnabled: true\nWarmUp: Preloaded 5 pipelines\n"
           "[Config] Vulkan PipelineCacheEnabled: true\nWarmUp: Preloaded 2000 pipelines\nWarmUp: 3 stale pipelines were found\n"
           "frame stats: compiled 2 pipelines / 3 shaders, x\nframe stats: compiled 0 pipelines / 4 shaders, y\n")
    last = s.last_start(log)
    assert (last["loaded"], last["stale"], last["compiled_pipelines"], last["compiled_shaders"]) == (2000, 3, 2, 7)


def test_the_reasons_are_said_in_plain_words(tmp_path):
    make(str(tmp_path), "CUSA37933", 4)
    caches = s.scan(str(tmp_path))
    reset = s.last_start("Vulkan PipelineCacheEnabled: true\nPipeline cache isn't compatible with current system. Rebuilding the cache\n")
    assert "reset" in s.why(reset, caches) and "graphics card or its driver" in s.why(reset, caches)
    off = s.last_start("Vulkan PipelineCacheEnabled: false\n")
    assert "switched off" in s.why(off, caches)
    none = s.last_start("Vulkan PipelineCacheEnabled: true\nWarmUp: Preloaded 0 pipelines\n")
    assert "profile.bin" in s.why(none, caches)
    assert s.why(s.last_start("Vulkan PipelineCacheEnabled: true\nWarmUp: Preloaded 9 pipelines\n"), caches) == ""


def test_clear_keeps_a_backup_until_the_new_cache_works(tmp_path):
    user = str(tmp_path)
    make(user, "CUSA37933", 10)
    assert s.clear(user) == 1
    assert [c["name"] for c in s.scan(user)] == ["CUSA37933.old"]
    assert s.settle(user) == 0                      # nothing rebuilt yet: the backup stays
    make(user, "CUSA37933", 2)                       # a start that barely filled it
    assert s.settle(user) == 0
    make(user, "CUSA37933", 6)
    assert s.settle(user) == 1 and [c["name"] for c in s.scan(user)] == ["CUSA37933"]


def test_clearing_twice_keeps_the_good_backup(tmp_path):
    user = str(tmp_path)
    make(user, "CUSA37933", 10)
    s.clear(user)
    make(user, "CUSA37933", 0, profile=True)        # a fresh, empty cache
    s.clear(user)
    assert {c["name"]: c["pipelines"] for c in s.scan(user)} == {"CUSA37933.old": 10}


def test_clear_never_touches_saves_or_settings(tmp_path):
    user = str(tmp_path)
    make(user, "CUSA37933", 1)
    for name in ("config.json", "savedata/a.bin"):
        p = os.path.join(user, name)
        os.makedirs(os.path.dirname(p), exist_ok=True)
        open(p, "w").write("keep")
    s.clear(user)
    assert open(os.path.join(user, "config.json")).read() == "keep" and os.path.isfile(os.path.join(user, "savedata", "a.bin"))


def test_prepare_output_is_followed_to_the_end():
    seen = []
    lines = ["noise", "PREPARE: start 50 pipelines", "PREPARE: 25/50", "PREPARE: 50/50", "PREPARE: done, 48 of 50 pipelines built in 12.5 s", "later"]
    assert s.read_prepare(iter(lines), lambda d, t: seen.append((d, t))) == {"built": 48, "total": 50, "seconds": 12.5}
    assert seen == [(25, 50), (50, 50)]


def test_prepare_of_an_empty_cache_and_of_an_engine_without_the_option():
    assert s.read_prepare(iter(["PREPARE: done, the cache was empty or made for another card, nothing to build"]), lambda *a: None) == {"empty": True}
    assert s.read_prepare(iter(["Vulkan PipelineCacheEnabled: true", "game running"]), lambda *a: None) is None


def test_an_engine_without_the_option_is_never_started_for_it(tmp_path):
    exe = tmp_path / "nhl24.exe"
    exe.write_bytes(b"MZ the old engine")
    assert not s.can_prepare(str(exe)) and not s.can_prepare(str(tmp_path / "none.exe"))
    exe.write_bytes(b"MZ the new engine NHLPORT_PREPARE_SHADERS ")
    assert s.can_prepare(str(exe))
