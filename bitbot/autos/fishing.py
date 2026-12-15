"""Auto Fishing: casts and catches with the worms allowed in its tab, until none of them is left.

Each cast aims at a random power between 90 and 100%. The power bar swings up and down and the game moves it by whole
frames, so each swing only passes a few powers near the top, the same ones every swing: the bot watches two swings, then
times its press to land on the one closest to its aim. When the swings can't be followed, it presses a set time after
the bar passes half on its way up. Once a fish bites, it swims across zones of catch rates (0 to 100%) for a few seconds:
CATCH is pressed while it's in the 100% zone, or at the last second. A cast that ends with no fish to catch (trash, or
nothing) is counted as trash."""

import random
import statistics
import time

from bitbot.autos.base import Auto
from bitbot.settings import WORMS

POWER_RANGE = (90, 100)
WATCH_SECONDS = 2.6
# Two readings of the bar this close are the same frame
SAME_POWER = 0.0008
# A frame seen again one swing later comes within this many seconds of the swing's period
SAME_SWING = 0.01
# Seconds a frame of the game shows, when the swings don't tell
FRAME_TIME = 1 / 60
SWING_PERIOD = (1.0, 2.5)
RISE_DELAY = (0.125, 0.15)
START_TRIES = 3
# Seconds to wait for a bite after the cast
BITE_TIMEOUT = 15
# The fish stays on this long at most (its timer starts at 20)
CATCH_TIMEOUT = 22
# Catch at whatever rate when this many seconds are left
LAST_SECONDS = 1


def plan_cast(frames: list[tuple[float, float]], target: float, lowest: float, earliest: float):
    """(time, power) of the press that lands closest to the target power, or None when the swings can't be followed.
    frames: (time, power) of each picture since START, covering two swings. The game draws the bar frame by frame, the
    same powers every swing: only powers seen again one swing later are trusted. A press is taken by the game about one
    frame after the one on screen, and now and then a frame later still: the bot aims at a frame whose neighbours are
    in range too, and presses half a frame before it shows."""
    runs = []
    for moment, power in frames:
        if not runs or abs(power - runs[-1][1]) >= SAME_POWER:
            runs.append((moment, power))
    moving = next((i for i, (_, power) in enumerate(runs) if power < 0.5), None)
    if moving is None:
        return None
    runs = runs[moving:]
    durations = [b[0] - a[0] for a, b in zip(runs, runs[1:])]
    frame = statistics.median(durations) if durations else FRAME_TIME
    repeats = [(a, b) for a in runs for b in runs
               if abs(a[1] - b[1]) < SAME_POWER and SWING_PERIOD[0] < b[0] - a[0] < SWING_PERIOD[1]]
    if len(repeats) < 3:
        return None
    period = statistics.median(b[0] - a[0] for a, b in repeats)
    seen_twice = {b for a, b in repeats if abs(b[0] - a[0] - period) < SAME_SWING}
    candidates = {}
    for index in range(1, len(runs) - 1):
        moment, power = runs[index]
        if runs[index] not in seen_twice or power < lowest:
            continue
        safe = runs[index - 1][1] >= lowest and runs[index + 1][1] >= lowest
        candidates.setdefault(power, [moment, safe])
        candidates[power] = [max(candidates[power][0], moment), candidates[power][1] or safe]
    if not candidates:
        return None
    # Frames with neighbours in range first: a press a frame off still lands in range
    safe = {power: moment for power, (moment, is_safe) in candidates.items() if is_safe}
    pool = safe or {power: moment for power, (moment, _) in candidates.items()}
    best = min(abs(power - target) for power in pool)
    power = random.choice([power for power in pool if abs(abs(power - target) - best) < 0.002])
    fire_at = pool[power] - frame / 2
    while fire_at < earliest:
        fire_at += period
    return fire_at, power


class FishingAuto(Auto):
    NAME = "fishing"

    def run(self):
        ctx, client = self.ctx, self.client
        allowed = [worm for worm in WORMS if self.config["worms"].get(worm)]
        if not client.open_fishing():
            ctx.schedule.skip("fishing", "the fishing spot didn't open")
            return
        while True:
            worm = client.current_worm()
            if worm is None or worm not in allowed:
                worm = client.choose_worm(allowed)
                if worm is None:
                    ctx.schedule.ran_out("fishing")
                    break
            ctx.tracker.run_started("fishing", {f"{worm.capitalize()} worms": 1})
            self._cast()
            # A fish bites (its catch bar shows), or the line comes back with trash (its window fades in over START,
            # so START showing doesn't mean the cast is over)
            phase = None
            end = time.time() + BITE_TIMEOUT
            while time.time() < end and phase not in ("catching", "result"):
                ctx.sleep(0.3)
                phase = client.fishing_phase()
            if phase == "catching":
                self._catch()
                ctx.wait_until(lambda: client.fishing_phase() == "result", timeout=6, every=0.3)
                if client.fish_caught():
                    ctx.counters.add("fish")
                    ctx.tracker.run_finished("fishing", extra={"Fish caught": 1})
                    self.log.write("Fish caught")
                else:
                    ctx.tracker.run_finished("fishing", extra={"Fish got away": 1})
                    self.log.write("The fish got away")
            else:
                ctx.tracker.run_finished("fishing", extra={"Trash": 1})
                self.log.write("No fish to catch on this cast")
            client.close_catch()
        client.leave_fishing()

    def _catch(self):
        """Presses CATCH while the fish swims in the 100% zone, or when the time is nearly out."""
        ctx, client = self.ctx, self.client
        end = time.time() + CATCH_TIMEOUT
        while time.time() < end:
            rate = client.catch_rate()
            if rate is not None and rate >= 100:
                break
            left = client.catch_seconds_left()
            if left is not None and left <= LAST_SECONDS:
                self.log.detail(f"Time nearly out: catching at {rate}%")
                break
            ctx.sleep(0.02)
        client.press_catch()

    def _cast(self):
        ctx, client = self.ctx, self.client
        target = random.randint(*POWER_RANGE) / 100
        frames = []
        for _ in range(START_TRIES):
            client.press_fishing_start()
            # Now and then the game misses the press: the power bar only shows once START is taken
            if ctx.wait_until(lambda: client.fishing_phase() == "casting", timeout=2, every=0.1):
                frames = client.record_cast_power(WATCH_SECONDS)
                break
            self.log.detail("The cast power bar didn't show: pressing START again")
        plan = plan_cast(frames, target, POWER_RANGE[0] / 100 - 0.005, time.perf_counter() + 0.05)
        if plan is None:
            rise = client.wait_cast_power_rising(0.5)
            if rise is not None:
                delay = random.uniform(*RISE_DELAY)
                while time.perf_counter() < rise + delay:
                    pass
        else:
            fire_at, _ = plan
            ctx.sleep(max(0.0, fire_at - time.perf_counter() - 0.03))
            # Busy wait: sleeping isn't precise enough at this scale
            while time.perf_counter() < fire_at:
                pass
        client.press_cast()
        ctx.sleep(0.3)
        self.log.write(f"Cast at {client.cast_power():.0%} power (aimed at {target:.0%})")
