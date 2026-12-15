"""Difficulty steps, the drop after a defeat, and tiers the game hasn't unlocked yet.

A ladder is every difficulty an Auto may run, from the easiest up to the one chosen in its tab, e.g. for a world boss
set to Tier 3 Hard: T1 Normal, T1 Hard, T1 Heroic, T2 Normal, ... T3 Normal, T3 Hard. With "Drop difficulty after a
defeat" checked, a defeat moves the Auto one step down for its next run, and it stays on the step it wins at. Each start
of the autopilot begins again from the top of the ladder."""

import json
import os
import threading
from dataclasses import dataclass

from bitbot import paths

DUNGEON_LEVELS = ("NORMAL", "HARD", "HEROIC")
TRIALS_LEVELS = ("LOWEST", "HIGHEST")
# Every Auto that has difficulty tiers; Tier N unlocks with zone N, up to the game's highest tier
TIER_AUTOS = ("boss", "trials", "gauntlet")
MAX_TIER = 21


@dataclass(frozen=True)
class Step:
    level: str          # NORMAL / HARD / HEROIC, or LOWEST / HIGHEST of a Trials tier
    tier: int = 0       # 0: no tiers, or the tier already set in the game

    def label(self) -> str:
        name = self.level.capitalize()
        return f"Tier {self.tier} {name}" if self.tier else name


def make_ladder(top_level: str, top_tier: int = 0, levels: tuple = DUNGEON_LEVELS) -> list[Step]:
    tiers = range(1, top_tier + 1) if top_tier > 0 else (0,)
    steps = [Step(level, tier) for tier in tiers for level in levels]
    return steps[:steps.index(Step(top_level, top_tier)) + 1]


class DifficultyDrops:
    """One per autopilot. `drop_enabled(auto)` reads the Auto's checkbox before each run, so changing it while the
    autopilot runs applies to that Auto's next run. `stop_auto(auto, reason)` is called when an Auto is defeated on its
    easiest step: it stops until the autopilot is started again."""

    def __init__(self, drop_enabled, stop_auto, log):
        self.drop_enabled = drop_enabled
        self.stop_auto = stop_auto
        self.log = log
        self._current: dict[str, Step] = {}

    def reset(self):
        self._current.clear()

    def step_for(self, auto: str, ladder: list[Step]) -> Step:
        """The step the Auto's next run is played at."""
        dropped = self._current.get(auto)
        if dropped is not None and not self.drop_enabled(auto):
            del self._current[auto]
            self.log.write(f"Difficulty drop turned off: {auto.capitalize()} is back on {ladder[-1].label()}")
            return ladder[-1]
        return dropped if dropped in ladder else ladder[-1]

    def after_run(self, auto: str, ladder: list[Step], step: Step, won: bool | None) -> bool:
        """Records a result. Returns False when the Auto got stopped (lost on its easiest step)."""
        if won is not False or not self.drop_enabled(auto):
            return True
        position = ladder.index(step) if step in ladder else len(ladder) - 1
        if position == 0:
            self.stop_auto(auto, f"Lost on {step.label()}, the easiest difficulty it can drop to")
            return False
        self._current[auto] = ladder[position - 1]
        self.log.write(f"Lost on {step.label()}: next {auto.capitalize()} run on {ladder[position - 1].label()}")
        return True

    def below_locked_tier(self, auto: str, ladder: list[Step], step: Step) -> Step | None:
        """The game doesn't offer the step's tier (locked): the hardest step of a lower tier, or None when there is no
        lower tier (the Auto is then stopped). A locked tier is never run."""
        lower = next((each for each in reversed(ladder) if each.tier < step.tier), None)
        if lower is None:
            self.stop_auto(auto, f"Tier {step.tier} is locked in the game and there is no lower tier to run")
            return None
        self._current[auto] = lower
        self.log.write(f"Tier {step.tier} is locked in the game: {auto.capitalize()} runs {lower.label()} instead")
        return lower

    def export(self) -> dict:
        return {auto: [step.level, step.tier] for auto, step in self._current.items()}

    def restore(self, state: dict):
        self._current = {auto: Step(level, tier) for auto, (level, tier) in state.items()}


class TierMemory:
    """The highest tier each Auto's tier list has shown, kept between sessions. Tiers unlock in order, so every tier up
    to it is unlocked and every tier above it is shown as Locked in the menus until the game lists it."""

    FILE = "known_tiers.json"

    def __init__(self, folder: str | None = None):
        self.path = os.path.join(folder or paths.data_dir(), self.FILE)
        self._lock = threading.Lock()
        try:
            with open(self.path, encoding="utf-8") as f:
                self._highest = {auto: int(tier) for auto, tier in json.load(f).items() if auto in TIER_AUTOS}
        except (OSError, ValueError, AttributeError):
            self._highest = {}
        self._listeners = []

    def add_listener(self, listener):
        """listener(auto) whenever an Auto's known tiers change."""
        self._listeners.append(listener)

    def highest(self, auto: str) -> int:
        with self._lock:
            return self._highest.get(auto, 0)

    def is_locked(self, auto: str, tier: int) -> bool:
        return tier > self.highest(auto)

    def record(self, auto: str, tiers_shown):
        """Tiers the game's list showed."""
        tiers = [tier for tier in tiers_shown if 0 < tier <= MAX_TIER]
        if not tiers:
            return
        with self._lock:
            if max(tiers) <= self._highest.get(auto, 0):
                return
            self._highest[auto] = max(tiers)
            try:
                paths.write_atomic(self.path, json.dumps(self._highest, indent=1).encode("utf-8"))
            except OSError:
                pass
        for listener in list(self._listeners):
            try:
                listener(auto)
            except Exception:
                pass
