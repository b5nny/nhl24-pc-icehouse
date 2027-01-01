import os

from icehouse import __file__ as here

WEB = os.path.join(os.path.dirname(here), "web")


def test_one_way_to_play_and_one_to_play_offline():
    """Top right, on every tab: the game signs in by itself when it can, and Play offline leaves the server alone."""
    with open(os.path.join(WEB, "index.html"), encoding="utf-8") as f:
        page = f.read()
    with open(os.path.join(WEB, "app.js"), encoding="utf-8") as f:
        script = f.read()
    head = page[page.index("<header"):page.index("</header>")]
    assert head.count('id="play"') == 1 == page.count('class="play"') and head.count('id="offline"') == 1 == page.count('id="offline"')
    assert script.count("call('play'") == 1 and "play_online" not in script
