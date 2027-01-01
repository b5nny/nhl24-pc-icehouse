"""Where the weekly ratings are kept. Starts no program."""
import os

import pytest

from icehouse import mods, roster

CI = {"name": "Center Ice mod", "version": "2026.12.22"}


@pytest.fixture
def places(tmp_path, monkeypatch):
    shared = tmp_path / "local" / "IceHouse" / "WeeklyRatings"
    shared.mkdir(parents=True)
    (shared / "baseline.json").write_text("{}")
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path / "local"))
    monkeypatch.setattr(mods, "inside", lambda root: CI)
    monkeypatch.setattr(mods, "rosters_in", lambda root: False)
    return str(tmp_path / "roster-tools"), shared


def test_each_mod_version_has_its_own(places, monkeypatch):
    data, _ = places
    one = roster.weekly(data, "x")
    assert os.path.relpath(one, data) == os.path.join("weekly", "center-ice-mod-2026.12.22") and os.listdir(one) == []
    monkeypatch.setattr(mods, "inside", lambda root: {**CI, "version": "2027.1.5"})
    assert roster.weekly(data, "x") != one
    monkeypatch.setattr(mods, "inside", lambda root: {"name": "../..\\", "version": "/.."})
    assert os.path.dirname(roster.weekly(data, "x")) == os.path.join(data, "weekly")
    monkeypatch.setattr(mods, "inside", lambda root: None)
    assert os.path.basename(roster.weekly(data, "x")) == "game"


@pytest.mark.parametrize("broken", [False, True])
def test_a_game_with_changes_goes_on_with_what_is_there(places, monkeypatch, broken):
    data, shared = places

    def changed(root):
        if broken:
            raise OSError
        return True
    monkeypatch.setattr(mods, "rosters_in", changed)
    one = roster.weekly(data, "x")
    assert os.listdir(one) == ["baseline.json"] and os.listdir(shared) == ["baseline.json"]
    (shared / "later.json").write_text("{}")
    assert roster.weekly(data, "x") == one and os.listdir(one) == ["baseline.json"]        # copied once
