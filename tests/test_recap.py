import os
import shutil

import pytest
from PIL import Image

from bitbot.session import slots
from bitbot.session.icons import IconStore
from bitbot.session.recap import Amount, Recap
from bitbot.session.recap_view import item_tiles, save_html, to_html

PROJECT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def slot(kind, amount, text=None, border="white"):
    return {"kind": kind, "amount_text": text or f"{amount:,}", "amount": amount, "is_exact": True, "border": border,
            "signature": [0] * 228, "icon": None}


def run(auto, start, won=True, screen=None, cost=None, finished=True, extra=None):
    return {"auto": auto, "started_at": start, "finished_at": start + 60 if finished else None, "won": won,
            "cost": cost or {}, "screen": screen, "extra": extra or {}, "interrupted": None}


def screen(level, exp, gold_total, loot):
    return {"level": level, "exp": exp, "gold_total": gold_total, "loot": loot, "loot_cut": False}


def session(runs, restarts=()):
    return {"started_at": 1000.0, "ended_at": 5000.0, "runs": runs, "plays": [], "restarts": list(restarts),
            "town_at_on": None, "last_town": None, "town_at_off": None, "result_at_off": None, "stuck_message": None}


def test_amounts():
    assert (Amount(3) + Amount(4)).value == 7
    assert (Amount(3) + Amount(None)).value is None
    assert Amount(1500, exact=False).text() == "about 1,500"
    assert Amount(None).text() == "Unknown"


def test_totals_from_result_screens():
    runs = [
        run("quest", 1100, screen=screen(50, [1000, 5000], "10,000", [slot("xp", 300), slot("gold", 500)]),
            cost={"Energy": 12}),
        # XP bar and gold total moved by exactly what this run's slots say
        run("quest", 1200, screen=screen(50, [1400, 5000], "10,600", [slot("xp", 400), slot("gold", 600)]),
            cost={"Energy": 12}),
        run("quest", 1300, cost={"Energy": 12}, finished=False),
        run("pvp", 1400, won=False, screen=screen(50, [1450, 5000], "10,700", [slot("xp", 50), slot("gold", 100)]),
            cost={"PvP tickets": 5}),
    ]
    recap = Recap(session(runs, restarts=[{"time": 1250, "auto": "Quest", "place": "Dungeon", "step": "x", "key": "k",
                                           "screenshot": None, "runs_finished": 2}])).build()
    assert recap["runs_done"] == 3
    totals = recap["totals"]
    assert totals["xp"].value == 750 and totals["gold"].value == 1200 and totals["gems"].value == 0
    assert dict((name, amount.value) for name, amount in totals["resources"]) == {"Energy": 36, "PvP tickets": 5}
    quest = next(auto for auto in recap["per_auto"] if auto["auto"] == "quest")
    assert (quest["runs_done"], quest["wins"], quest["losses"], quest["unfinished"]) == (2, 2, 0, 1)
    pvp = next(auto for auto in recap["per_auto"] if auto["auto"] == "pvp")
    assert (pvp["runs_done"], pvp["losses"]) == (1, 1)
    assert len(recap["restarts"]) == 1


def test_a_level_up_counts_the_end_of_the_bar():
    runs = [run("quest", 1100, screen=screen(50, [4800, 5000], "1,000", [slot("xp", 100)])),
            run("quest", 1200, screen=screen(51, [100, 6000], "1,000", [slot("xp", 300)]))]
    recap = Recap(session(runs)).build()
    assert recap["totals"]["xp"].value == 100 + 300


def test_fishing_counts_what_was_caught():
    runs = [run("fishing", 1100, won=None, cost={"Common worms": 1}, extra={"Fish caught": 1}),
            run("fishing", 1200, won=None, cost={"Common worms": 1}, extra={"Trash": 1})]
    recap = Recap(session(runs)).build()
    assert dict(recap["totals"]["other_items"]) == {"Fish caught": 1, "Trash": 1}
    assert dict((name, amount.value) for name, amount in recap["totals"]["resources"]) == {"Common worms": 2}
    # Fishing next to other Autos doesn't make their totals unknown
    quest = run("quest", 1300, screen=screen(50, [1000, 5000], "10,000", [slot("xp", 300), slot("gold", 500)]))
    assert Recap(session(runs + [quest])).build()["totals"]["xp"].value == 300


def test_recap_page_is_saved_with_everything_inside(tmp_path):
    runs = [run("quest", 1100, screen=screen(50, [1000, 5000], "10,000", [slot("xp", 300), slot("gold", 500)]),
                cost={"Energy": 12})]
    recap = Recap(session(runs)).build()
    path = save_html(recap, IconStore(str(tmp_path / "Icons")), str(tmp_path))
    page = open(path, encoding="utf-8").read()
    assert os.path.basename(path).startswith("Recap_") and path.endswith(".html")
    # Pictures and font are inside the page: old recaps keep showing whatever happens to the Icons folder
    assert "data:image/png;base64," in page and "src=\"http" not in page and "url(http" not in page
    assert "Quest" in page and "Energy" in page


def item_slot(amount, border="green", exact=True, text=None):
    return dict(slot("item", amount, text, border), is_exact=exact, signature=[amount] * 228)


def play(items, start=1100):
    return {"mode": "Zone", "started_at": start, "ended_at": start + 50, "result": "Win", "gold": 0, "gems": 0,
            "items": items, "persuasion_gold": 0, "persuasion_gems": 0}


def test_drops_are_pictures_with_amounts_and_no_names(tmp_path):
    runs = [run("quest", 1100, screen=screen(50, [1000, 5000], "10,000", [item_slot(2)])),
            run("quest", 1200, screen=screen(50, [1100, 5000], "10,000", [item_slot(2), item_slot(40, "white")]))]
    recap = Recap(dict(session(runs), plays=[play({"equipment_head_12150_name": 2})])).build()
    tiles = item_tiles(recap["totals"], IconStore(str(tmp_path / "Icons")))
    assert [(tile["name"], tile["border"], tile["count"]) for tile in tiles] == [(None, "green", "x4"), (None, "white", "x40")]
    # The game's log isn't used to name them
    page = to_html(recap, IconStore(str(tmp_path / "Icons")))
    assert "12150" not in page and "x40" in page


def test_a_drop_without_a_picture_is_an_unknown_item(tmp_path):
    """The list was cut: the game's log counts more drops than the slots captured."""
    cut = dict(screen(50, [1000, 5000], "10,000", [item_slot(2)]), loot_cut=True)
    recap = Recap(dict(session([run("quest", 1100, screen=cut)]), plays=[play({"a": 2, "b": 3})])).build()
    tiles = item_tiles(recap["totals"], IconStore(str(tmp_path / "Icons")))
    assert [(tile["name"], tile["count"]) for tile in tiles] == [(None, "x2"), ("Unknown item", "x3")]
    assert recap["totals"]["items_complete"]


def test_a_new_drop_is_saved_as_a_picture_only(tmp_path):
    """Neutral file name, nothing about the item's name in the index; seen again, it's the same item."""
    picture = Image.new("RGB", (60, 60), slots.BORDER_COLORS["green"])
    picture.paste((90, 40, 30), (4, 4, 56, 56))
    drop = dict(item_slot(1), amount_text=None, icon=slots.encode(picture))
    store = IconStore(str(tmp_path / "Icons"))
    store.learn_from_result([drop])
    store.learn_from_result([drop])
    assert sorted(os.listdir(tmp_path / "Icons" / "items")) == ["green_item_1.png", "index.json"]
    assert [sorted(item) for item in IconStore(str(tmp_path / "Icons")).items] == [["border", "file", "quality", "reference"]]


@pytest.mark.skipif(not os.path.isdir(os.path.join(PROJECT, "Icons", "items")), reason="no Icons folder")
def test_every_saved_item_is_recognized_by_its_picture(tmp_path):
    folder = tmp_path / "Icons"
    shutil.copytree(os.path.join(PROJECT, "Icons"), folder)
    store = IconStore(str(folder))
    assert store.items
    for item in store.items:
        found = store.item_for_slot({"icon": item["reference"], "border": item["border"]})
        assert found is not None and found["file"] == item["file"], item["file"]
