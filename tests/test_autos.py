"""The Autos played from start to end against a scripted game: no screen, no clicks, no waiting."""

import pytest

from bitbot.autos import boss, fight
from bitbot.autos.base import Context, GameNeedsRestart, RunNotGoing, StopRequested
from bitbot.autos.boss import BossAuto
from bitbot.autos.events import GauntletAuto, InvasionAuto, TrialsAuto
from bitbot.autos.pvp import PvpAuto
from bitbot.autos.quest import QuestAuto
from bitbot.autos.raid import RaidAuto
from bitbot.engine.difficulty import DifficultyDrops, TierMemory
from bitbot.engine.schedule import AutoSchedule
from bitbot.engine.watchdog import Progress


class Log:
    def __init__(self):
        self.lines = []

    def write(self, text):
        self.lines.append(text)

    detail = write

    def has(self, part):
        return any(part in line for line in self.lines)


class Tracker:
    """Keeps the (event, Auto, won) calls the recap is made of."""

    def __init__(self):
        self.calls = []

    def run_started(self, auto, **_):
        self.calls.append(("started", auto))

    def run_finished(self, auto, won=None, **_):
        self.calls.append(("finished", auto, won))

    def __getattr__(self, name):
        return lambda *args, **kwargs: None


class Counters:
    def __init__(self):
        self.counts = {}

    def add(self, name, amount=1):
        self.counts[name] = self.counts.get(name, 0) + amount


class Familiars:
    def known_name(self, name):
        return name

    def remember(self, name, where):
        pass


class Game:
    """Stands in for the game client. `answers` gives what a call returns: a value, or a list used one per call. Any
    other call returns what makes the Auto go on. Every call is kept in `calls`."""

    GOES_ON = {
        "open_event_window": True, "open_boss_list": True, "open_boss_setup": True, "open_raid_window": True,
        "go_to_carousel_page": True, "summon_from_carousel": True, "pick_raid_difficulty": True,
        "pick_boss_difficulty": True, "summon_boss": "lobby", "press_boss_start": "started", "regroup": "lobby",
        "lobby_open_seats": 0, "press_event_play": "next", "accept_team": "started", "result_screen_shown": True,
        "result_is_victory": True, "event_title": None, "familiar_question": None, "familiar_asks_to_join": True, "story_dialog_shown": False,
        "items_window_shown": False, "battle_auto_looks_off": False, "menus_shown": False, "run_in_progress": True,
    }

    def __init__(self, **answers):
        self.answers = answers
        self.calls = []

    def __getattr__(self, name):
        def call(*args, **kwargs):
            self.calls.append((name, *args))
            answer = self.answers.get(name, self.GOES_ON.get(name))
            if isinstance(answer, list):
                return answer.pop(0) if len(answer) > 1 else answer[0]
            return answer(*args, **kwargs) if callable(answer) else answer
        return call

    def called(self, name):
        return [call[1:] for call in self.calls if call[0] == name]


@pytest.fixture
def play(tmp_path, monkeypatch):
    """play(Auto class, config, game, runs) plays the Auto and returns what can be checked afterwards."""
    monkeypatch.setattr(Context, "sleep", lambda self, seconds: self.check_stop())

    def run(auto_class, config, game, runs=1, stop_after=None):
        name = auto_class.NAME
        log, tracker, counters = Log(), Tracker(), Counters()
        settings = type("Settings", (), {"get": staticmethod(lambda section, key=None: config)})()
        schedule = AutoSchedule(lambda auto: auto == name, lambda: 3, log)
        drops = DifficultyDrops(lambda auto: config.get("drop_on_defeat", False), schedule.stop, log)
        tiers = TierMemory(str(tmp_path))

        def stopped():
            return stop_after is not None and counters.counts.get(name, 0) >= stop_after
        context = Context(game, settings, schedule, drops, tiers, tracker, Progress(), log, Familiars(), counters,
                          stopped)
        auto = auto_class(context)
        for _ in range(runs):
            try:
                auto.run()
            except StopRequested:
                break
        return type("Played", (), {"log": log, "tracker": tracker, "counters": counters, "schedule": schedule,
                                   "drops": drops, "tiers": tiers, "game": game})()
    return run


# =======================
# TRIALS AND GAUNTLET
# =======================

TRIALS = {"cost": 1, "tier": 3, "pick": "LOWEST", "drop_on_defeat": False}


def trials_list(tiers):
    """The game's difficulty list when these tiers are unlocked."""
    return lambda tier, highest: ((tier * 10 + (9 if highest else 0)) if tier in tiers else None, list(tiers))


def test_gauntlet_runs_when_its_window_shows(play):
    game = Game(event_title="GAUNTLET", pick_trials_difficulty=trials_list([3, 2, 1]))
    played = play(GauntletAuto, TRIALS, game)
    assert game.called("open_event_window") == [("gauntlet",)]
    assert game.called("pick_event_cost") == [(1,)]
    assert game.called("pick_trials_difficulty") == [(3, False)]
    assert played.tracker.calls == [("started", "gauntlet"), ("finished", "gauntlet", True)]
    assert played.counters.counts == {"gauntlet": 1}
    assert game.called("leave_result_to_town")


@pytest.mark.parametrize("title", ["TRIALS", None])
def test_gauntlet_waits_when_its_window_does_not_show(play, title):
    game = Game(event_title=title)
    played = play(GauntletAuto, TRIALS, game)
    assert not game.called("press_event_play")
    assert played.schedule.next_auto() is None and not played.schedule.all_stopped()
    assert played.log.has("Gauntlet isn't on right now")


@pytest.mark.parametrize("title, runs", [("TRIALS", True), (None, True), ("GAUNTLET", False)])
def test_trials_runs_unless_gauntlet_is_on(play, title, runs):
    game = Game(event_title=title, pick_trials_difficulty=trials_list([3, 2, 1]))
    played = play(TrialsAuto, TRIALS, game)
    assert bool(played.counters.counts) is runs


def test_a_locked_tier_is_not_run_and_is_remembered(play):
    config = {**TRIALS, "tier": 5, "drop_on_defeat": True}
    game = Game(event_title="GAUNTLET", pick_trials_difficulty=trials_list([3, 2, 1]))
    played = play(GauntletAuto, config, game)
    # Tier 5, then Tier 4, aren't in the list: the hardest of Tier 3 is run
    assert game.called("pick_trials_difficulty")[-1] == (3, True)
    assert played.counters.counts == {"gauntlet": 1}
    assert played.tiers.highest("gauntlet") == 3
    assert played.tiers.is_locked("gauntlet", 4) and not played.tiers.is_locked("gauntlet", 3)


def test_trials_drop_after_a_defeat(play):
    config = {**TRIALS, "pick": "HIGHEST", "drop_on_defeat": True}
    game = Game(event_title="TRIALS", pick_trials_difficulty=trials_list([3, 2, 1]), result_is_victory=[False, False, True])
    play(TrialsAuto, config, game, runs=4)
    # Hardest of Tier 3, its easiest after a defeat, the hardest of Tier 2 after another, and it stays there once it wins
    assert game.called("pick_trials_difficulty") == [(3, True), (3, False), (2, True), (2, True)]


def test_trials_keep_their_difficulty_with_the_drop_off(play):
    config = {**TRIALS, "pick": "HIGHEST"}
    game = Game(event_title="TRIALS", pick_trials_difficulty=trials_list([3, 2, 1]), result_is_victory=False)
    play(TrialsAuto, config, game, runs=3)
    assert game.called("pick_trials_difficulty") == [(3, True)] * 3


def test_an_event_out_of_tokens_waits(play):
    game = Game(event_title="GAUNTLET", pick_trials_difficulty=trials_list([3]), press_event_play="out")
    played = play(GauntletAuto, TRIALS, game)
    assert not played.counters.counts and not played.tracker.calls
    assert played.log.has("out of gauntlet tokens")


# =======================
# INVASION
# =======================

@pytest.mark.parametrize("wave, asked", [(-1, []), (0, [(None,)]), (12, [(12,)])])
def test_invasion_waves(play, wave, asked):
    from bitbot.settings import WAVE_GAME_DEFAULT, WAVE_HIGHEST
    wave = {-1: WAVE_GAME_DEFAULT, 0: WAVE_HIGHEST}.get(wave, wave)
    game = Game(pick_invasion_wave=(True, 20))
    played = play(InvasionAuto, {"cost": 2, "wave": wave}, game)
    assert game.called("open_event_window") == [("invasion",)]
    assert game.called("pick_invasion_wave") == asked
    assert played.counters.counts == {"invasion": 1}


def test_invasion_waits_when_its_window_does_not_open(play):
    played = play(InvasionAuto, {"cost": 2, "wave": -1}, Game(open_event_window=False))
    assert not played.counters.counts
    assert played.schedule.next_auto() is None


# =======================
# WORLD BOSS
# =======================

BOSS = {"boss": 1, "tier": 2, "difficulty": "NORMAL", "wait_seconds": 0, "drop_on_defeat": False}


def boss_list(tiers):
    return lambda tier: (tier in tiers, list(tiers))


def test_boss_regroups_after_each_victory(play):
    game = Game(pick_boss_tier=boss_list([2, 1]))
    played = play(BossAuto, BOSS, game, stop_after=3)
    # One setup, then straight from the victory screen to the lobby
    assert len(game.called("open_boss_list")) == 1
    assert len(game.called("regroup")) == 2
    assert played.counters.counts == {"boss": 3}


def test_boss_start_is_tried_again_then_given_up(play):
    game = Game(pick_boss_tier=boss_list([2, 1]), press_boss_start=["retry", "retry", "started"])
    played = play(BossAuto, BOSS, game, stop_after=1)
    assert played.counters.counts == {"boss": 1}

    game = Game(pick_boss_tier=boss_list([2, 1]), press_boss_start="retry")
    played = play(BossAuto, BOSS, game)
    assert len(game.called("press_boss_start")) == boss.START_TRIES
    assert len(game.called("leave_lobby_to_town")) == 1 and not played.counters.counts


def test_boss_goes_back_to_town_when_start_fails_after_a_regroup(play):
    game = Game(pick_boss_tier=boss_list([2, 1]), press_boss_start=["started", "retry"])
    played = play(BossAuto, BOSS, game)
    assert played.counters.counts == {"boss": 1}
    assert len(game.called("leave_lobby_to_town")) == 1
    assert played.log.has("back to town for the full setup")
    # Not a reason to wait: the full setup is done right away
    assert played.schedule.next_auto() == "boss"


def test_boss_does_not_regroup_after_a_defeat(play):
    config = {**BOSS, "drop_on_defeat": True}
    game = Game(pick_boss_tier=boss_list([2, 1]), result_is_victory=False)
    play(BossAuto, config, game, runs=2)
    assert not game.called("regroup")
    # Tier 2 Normal, then one step down: Tier 1 Heroic
    assert game.called("pick_boss_tier") == [(2,), (1,)]
    assert game.called("pick_boss_difficulty") == [("NORMAL",), ("HEROIC",)]


def test_boss_out_of_xeals_at_start_leaves_the_lobby(play):
    game = Game(pick_boss_tier=boss_list([2, 1]), press_boss_start="out")
    played = play(BossAuto, BOSS, game)
    assert game.called("leave_lobby_to_town") and played.schedule.next_auto() is None


# =======================
# PVP AND RAID
# =======================

def test_pvp_fights_the_chosen_opponent(play):
    game = Game()
    played = play(PvpAuto, {"cost": 1, "opponent": 3}, game)
    assert game.called("pick_event_cost") == [(1,)] and game.called("pick_pvp_opponent") == [(3,)]
    assert played.counters.counts == {"pvp": 1}


RAID = {"raid": 2, "difficulty": "HARD", "drop_on_defeat": True, "persuade": False, "decline": True, "familiars": []}


def test_raid_drops_to_its_easiest_difficulty_then_stops(play):
    game = Game(result_is_victory=False)
    played = play(RaidAuto, RAID, game, runs=2)
    assert game.called("go_to_carousel_page") == [(2,), (2,)]
    assert game.called("pick_raid_difficulty") == [("HARD",), ("NORMAL",)]
    assert played.schedule.all_stopped()


def test_raid_out_of_shards_waits(play):
    game = Game(accept_team="out")
    played = play(RaidAuto, RAID, game)
    assert not played.counters.counts and played.schedule.next_auto() is None


def test_a_familiar_the_game_answers_itself_is_left_alone(play):
    """The game's auto-persuade was faster: a click now would land on the dungeon behind the window."""
    game = Game(result_screen_shown=[False, True], familiar_question=["picture", None], familiar_name="Gobby",
                familiar_asks_to_join=False)
    played = play(RaidAuto, RAID, game)
    assert game.called("familiar_name") == [("picture",)]
    assert not game.called("decline_familiar") and not game.called("persuade_familiar")
    assert played.counters.counts == {"raid": 1, "familiars": 1}


@pytest.mark.parametrize("settings, persuaded, declined", [
    ({"persuade": False}, 0, 1),
    ({"persuade": True}, 1, 0),
    ({"persuade": True, "familiars": ["Gobby"]}, 1, 0),
    ({"persuade": True, "familiars": ["Blemb"]}, 0, 1),
])
def test_a_familiar_is_persuaded_or_declined(play, settings, persuaded, declined):
    game = Game(result_screen_shown=[False, True], familiar_question=["picture", None], familiar_name="Gobby",
                persuasion_succeeded=True)
    play(RaidAuto, {**RAID, **settings}, game)
    assert len(game.called("persuade_familiar")) == persuaded
    assert len(game.called("decline_familiar")) == declined


# =======================
# WATCHING A FIGHT
# =======================

def test_a_rerun_the_game_did_not_start_is_not_waited_for(play, monkeypatch):
    """Rerun once left the game on the quest map: no run, nothing spent, and no result screen to wait for."""
    monkeypatch.setattr(fight, "MENUS_SECONDS", 0)
    cancelled = []
    monkeypatch.setattr(Tracker, "run_never_began", lambda self, auto: cancelled.append(auto), raising=False)
    quest = {"zone": 1, "dungeon": 2, "difficulty": "NORMAL", "drop_on_defeat": False, "persuade": False,
             "decline": True, "familiars": []}
    game = Game(advanced_map_shown=False, open_quest_map=True, show_zone=True, open_dungeon=True,
                pick_dungeon_difficulty=True, rerun_dungeon="started", result_screen_shown=[True, False],
                menus_shown=True, run_in_progress=False)
    with pytest.raises(RunNotGoing):
        play(QuestAuto, quest, game)
    assert cancelled == ["quest"]
    assert len(game.called("rerun_dungeon")) == 1


def test_a_screen_the_bot_does_not_know_ends_in_a_restart(play, monkeypatch):
    monkeypatch.setattr(fight, "UNKNOWN_TIMEOUT", 0)
    game = Game(result_screen_shown=False, run_in_progress=False)
    with pytest.raises(GameNeedsRestart):
        play(PvpAuto, {"cost": 1, "opponent": 1}, game)


def test_items_are_collected_only_when_the_game_leaves_them(play):
    # Collected by the game's AUTO after a moment: no click
    game = Game(result_screen_shown=[False, False, False, True], items_window_shown=[True, False])
    play(RaidAuto, RAID, game)
    assert not game.called("collect_items")
    # Left open: collected
    game = Game(result_screen_shown=[False] * fight.ITEMS_CHECKS + [True], items_window_shown=True)
    play(RaidAuto, RAID, game)
    assert len(game.called("collect_items")) == 1


def test_auto_is_only_pressed_when_it_is_off(play):
    # Off for a moment between two rooms: left alone
    game = Game(result_screen_shown=[False, True], battle_auto_looks_off=[True, True, False])
    play(PvpAuto, {"cost": 1, "opponent": 1}, game)
    assert not game.called("turn_battle_auto_on")
    # Off on every check: pressed
    game = Game(result_screen_shown=[False, True], battle_auto_looks_off=True)
    play(PvpAuto, {"cost": 1, "opponent": 1}, game)
    assert len(game.called("battle_auto_looks_off")) == fight.AUTO_OFF_CHECKS
    assert len(game.called("turn_battle_auto_on")) == 1
