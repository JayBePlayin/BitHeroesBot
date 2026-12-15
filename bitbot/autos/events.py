"""Auto Invasion, Auto Trials and Auto Gauntlet: the three events of the event window (a cost, a difficulty, Play).

Trials and Gauntlet take turns, week by week, behind the same town button, and their windows only differ by their title:
the bot reads it. Gauntlet only runs when its title shows; Trials also runs when the title can't be read. When the other
event is on, the Auto waits for its turn (tried again after the retry delay).

Their difficulties are numbers grouped by tier (a list of tier ranges, then the numbers of a range). The HIGHEST or LOWEST
number of a tier is a step of the difficulty-drop ladder. A tier the list doesn't show is locked: never run."""

from bitbot.autos.base import Auto
from bitbot.autos.fight import watch_fight
from bitbot.engine.difficulty import TRIALS_LEVELS, make_ladder
from bitbot.settings import WAVE_GAME_DEFAULT, WAVE_HIGHEST

PLAY_TRIES = 3


class EventAuto(Auto):
    TITLE = ""

    def run(self):
        ctx, client = self.ctx, self.client
        if not client.open_event_window(self.NAME):
            ctx.schedule.skip(self.NAME, f"the {self.TITLE} window didn't open")
            return
        if not self.is_this_event():
            client.go_to_town()
            return
        client.pick_event_cost(self.config["cost"])
        if not self.pick_difficulty():
            client.go_to_town()
            return
        outcome = None
        for _ in range(PLAY_TRIES):
            outcome = client.press_event_play(expect="team")
            if outcome in ("next", "out"):
                break
        if outcome == "out":
            ctx.schedule.ran_out(self.NAME)
            client.go_to_town()
            return
        if outcome != "next":
            ctx.schedule.skip(self.NAME, f"Play didn't open the team window after {PLAY_TRIES} tries")
            client.go_to_town()
            return
        team = client.accept_team()
        if team != "started":
            if team == "out":
                ctx.schedule.ran_out(self.NAME)
            client.go_to_town()
            return
        ctx.tracker.run_started(self.NAME)
        watch_fight(self, f"{self.TITLE} in progress")
        won = client.result_is_victory()
        ctx.tracker.run_finished(self.NAME, won=won)
        ctx.counters.add(self.NAME)
        ctx.sleep(1.5)
        ctx.tracker.result_shown(self.NAME, won)
        self.log.write(f"{self.TITLE} won" if won else f"{self.TITLE} lost" if won is False else f"{self.TITLE} finished")
        self.after_fight(won)
        client.leave_result_to_town()

    def is_this_event(self) -> bool:
        return True

    def pick_difficulty(self) -> bool:
        return True

    def after_fight(self, won):
        pass


class InvasionAuto(EventAuto):
    NAME, TITLE = "invasion", "Invasion"

    def pick_difficulty(self) -> bool:
        wave = self.config["wave"]
        if wave == WAVE_GAME_DEFAULT:
            return True
        picked, highest = self.client.pick_invasion_wave(None if wave == WAVE_HIGHEST else wave)
        if picked:
            self.log.write(f"Invasion starting wave {highest if wave == WAVE_HIGHEST else wave}")
        else:
            self.log.write(f"Wave {wave} isn't offered by the game: keeping the wave set in the game")
        return True


class TrialsAuto(EventAuto):
    NAME, TITLE = "trials", "Trials"
    # Gauntlet only runs when its title is read; Trials also when no title can be read
    TITLE_REQUIRED = False

    def is_this_event(self) -> bool:
        title = self.client.event_title()
        if title == self.TITLE.upper() or (title is None and not self.TITLE_REQUIRED):
            return True
        shown = f"{title.capitalize()} is on in its place" if title else "the game shows another event in its place"
        self.ctx.schedule.skip(self.NAME, f"{self.TITLE} isn't on right now: {shown}")
        return False

    def pick_difficulty(self) -> bool:
        ctx, client, tier = self.ctx, self.client, self.config["tier"]
        self.ladder, self.step = None, None
        if tier == 0:
            return True
        self.ladder = make_ladder(self.config["pick"], tier, TRIALS_LEVELS)
        step = ctx.drops.step_for(self.NAME, self.ladder)
        while True:
            highest = step.level == "HIGHEST"
            number, seen = client.pick_trials_difficulty(step.tier, highest)
            ctx.tiers.record(self.NAME, seen)
            if number is not None:
                self.step = step
                self.log.write(f"{self.TITLE} difficulty {number} ({'hardest' if highest else 'easiest'} of Tier {step.tier})")
                return True
            if step.tier == tier and not ctx.drops.drop_enabled(self.NAME):
                self.log.write(f"Tier {tier} isn't in the {self.TITLE} list: keeping the difficulty set in the game")
                return True
            step = ctx.drops.below_locked_tier(self.NAME, self.ladder, step)
            if step is None:
                return False

    def after_fight(self, won):
        if self.ladder is not None and self.step is not None:
            self.ctx.drops.after_run(self.NAME, self.ladder, self.step, won)
        elif won is False and self.ctx.drops.drop_enabled(self.NAME):
            self.log.write(f"Auto {self.TITLE} keeps the game's difficulty, so it can't drop it: choose a tier to use the drop")


class GauntletAuto(TrialsAuto):
    NAME, TITLE = "gauntlet", "Gauntlet"
    TITLE_REQUIRED = True
