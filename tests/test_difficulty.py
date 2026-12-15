from bitbot.engine.difficulty import TRIALS_LEVELS, DifficultyDrops, Step, TierMemory, make_ladder
from bitbot.engine.schedule import AutoSchedule


class Log:
    def __init__(self):
        self.lines = []

    def write(self, text, detail=False):
        self.lines.append(text)

    def detail(self, text):
        self.lines.append(text)


def drops(enabled=True):
    stopped = []
    state = {"enabled": enabled}
    return DifficultyDrops(lambda auto: state["enabled"], lambda auto, reason: stopped.append((auto, reason)), Log()), \
        stopped, state


def test_ladder_without_tiers():
    assert make_ladder("HARD") == [Step("NORMAL"), Step("HARD")]
    assert make_ladder("NORMAL") == [Step("NORMAL")]


def test_ladder_with_tiers_goes_up_to_the_chosen_step():
    ladder = make_ladder("HARD", 3)
    assert ladder[0] == Step("NORMAL", 1)
    assert ladder[-1] == Step("HARD", 3)
    assert len(ladder) == 3 + 3 + 2


def test_trials_ladder():
    assert make_ladder("HIGHEST", 2, TRIALS_LEVELS) == [Step("LOWEST", 1), Step("HIGHEST", 1), Step("LOWEST", 2),
                                                        Step("HIGHEST", 2)]


def test_a_defeat_drops_one_step_and_a_win_stays():
    drop, stopped, _ = drops()
    ladder = make_ladder("HEROIC")
    step = drop.step_for("quest", ladder)
    assert step == Step("HEROIC")
    drop.after_run("quest", ladder, step, False)
    assert drop.step_for("quest", ladder) == Step("HARD")
    drop.after_run("quest", ladder, Step("HARD"), True)
    assert drop.step_for("quest", ladder) == Step("HARD")
    assert not stopped


def test_drop_off_keeps_the_chosen_difficulty():
    drop, stopped, _ = drops(enabled=False)
    ladder = make_ladder("HEROIC")
    drop.after_run("quest", ladder, Step("HEROIC"), False)
    assert drop.step_for("quest", ladder) == Step("HEROIC")
    assert not stopped


def test_turning_the_drop_off_goes_back_to_the_chosen_difficulty():
    drop, _, state = drops()
    ladder = make_ladder("HEROIC")
    drop.after_run("raid", ladder, Step("HEROIC"), False)
    state["enabled"] = False
    assert drop.step_for("raid", ladder) == Step("HEROIC")


def test_losing_on_the_easiest_step_stops_the_auto():
    drop, stopped, _ = drops()
    ladder = make_ladder("NORMAL")
    assert drop.after_run("quest", ladder, Step("NORMAL"), False) is False
    assert stopped and stopped[0][0] == "quest"


def test_unknown_result_changes_nothing():
    drop, stopped, _ = drops()
    ladder = make_ladder("HARD")
    drop.after_run("pvp", ladder, Step("HARD"), None)
    assert drop.step_for("pvp", ladder) == Step("HARD")


def test_locked_tier_moves_to_the_hardest_step_below():
    drop, stopped, _ = drops()
    ladder = make_ladder("HARD", 3)
    lower = drop.below_locked_tier("boss", ladder, Step("HARD", 3))
    assert lower == Step("HEROIC", 2)
    assert drop.step_for("boss", ladder) == Step("HEROIC", 2)
    assert drop.below_locked_tier("boss", ladder, Step("NORMAL", 1)) is None
    assert stopped


def test_drops_survive_a_restart():
    drop, _, _ = drops()
    ladder = make_ladder("HEROIC", 2)
    drop.after_run("boss", ladder, Step("HEROIC", 2), False)
    again, _, _ = drops()
    again.restore(drop.export())
    assert again.step_for("boss", ladder) == Step("HARD", 2)


def test_tier_memory_marks_tiers_above_the_highest_seen(tmp_path):
    tiers = TierMemory(str(tmp_path))
    assert tiers.is_locked("boss", 1)
    changed = []
    tiers.add_listener(changed.append)
    tiers.record("boss", [1, 2, 3, 4])
    assert not tiers.is_locked("boss", 4) and tiers.is_locked("boss", 5)
    assert changed == ["boss"]
    tiers.record("boss", [1, 2])
    assert TierMemory(str(tmp_path)).highest("boss") == 4
    assert TierMemory(str(tmp_path)).highest("trials") == 0


def test_schedule_order_and_waits():
    enabled = {"quest": True, "raid": True, "pvp": False}
    schedule = AutoSchedule(lambda auto: enabled.get(auto, False), lambda: 5, Log())
    assert schedule.next_auto() == "quest"
    schedule.ran_out("quest")
    assert schedule.next_auto() == "raid"
    schedule.skip("raid", "test")
    assert schedule.next_auto() is None
    assert 4 * 60 < schedule.seconds_to_next() <= 5 * 60
    assert not schedule.all_stopped()
    schedule.stop("quest", "test")
    schedule.stop("raid", "test")
    assert schedule.all_stopped()
    copy = AutoSchedule(lambda auto: enabled.get(auto, False), lambda: 5, Log())
    copy.restore(schedule.export())
    assert copy.all_stopped()
    schedule.reset()
    assert schedule.next_auto() == "quest"
