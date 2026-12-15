"""Auto World Boss: summons the chosen boss on the chosen tier and difficulty, and regroups after each victory.

Setup, from the town: the boss list, its carousel paged to the boss, the setup window (tier picked in its scrolling list,
difficulty), Summon. In the lobby the bot waits for other players while seats are open, then presses Start.

Start fix and retry limit: Start is tried up to 3 times. "Team not full" is answered Yes; "out of xeals" means the Auto
is out; any other message (a player not ready yet) waits a moment and tries again. After the third failure the bot
leaves the lobby for the town.

Regroup: from the victory screen, Regroup goes straight back to a lobby with the same boss, tier and difficulty; the bot
lets the lobby settle before pressing Start. It goes back to town for the full setup instead when another Auto is due,
when the difficulty drop changed the difficulty, when there's no Regroup button or the lobby doesn't open, or when Start
keeps failing after a Regroup.

Tier checks: the tier list only shows unlocked tiers. A tier it doesn't show is never run: with the difficulty drop on,
the hardest tier below is used; otherwise the tier already set in the game is kept."""

from bitbot.autos.base import Auto
from bitbot.autos.fight import watch_fight
from bitbot.engine.difficulty import make_ladder
from bitbot.game import content

START_TRIES = 3
LOBBY_CHECK_EVERY = 5
REGROUP_TIMEOUT = 15
REGROUP_SETTLE = 2


class BossAuto(Auto):
    NAME = "boss"

    def run(self):
        config, ctx, client = self.config, self.ctx, self.client
        boss, tier = config["boss"], config["tier"]
        name = content.BOSSES[boss - 1]
        ladder = make_ladder(config["difficulty"], tier)
        step = ctx.drops.step_for("boss", ladder)
        if not client.open_boss_list():
            ctx.schedule.skip("boss", "the world boss window didn't open")
            return
        if not client.go_to_carousel_page(boss):
            ctx.schedule.skip("boss", f"{name} isn't in the game's world boss list (is it unlocked?)")
            client.go_to_town()
            return
        if not client.open_boss_setup():
            ctx.schedule.skip("boss", f"the setup of {name} didn't open")
            client.go_to_town()
            return
        if tier > 0:
            step = self._pick_tier(ladder, step, name)
            if step is None:
                client.go_to_town()
                return
        if not client.pick_boss_difficulty(step.level):
            self.log.write(f"The {step.level.title()} difficulty couldn't be picked: keeping the one set in the game")
        ctx.tracker.cost_shown("boss", "BOSS")
        outcome = client.summon_boss()
        if outcome == "out":
            ctx.schedule.ran_out("boss")
            client.go_to_town()
            return
        if outcome != "lobby":
            ctx.schedule.skip("boss", "the lobby didn't open")
            client.go_to_town()
            return
        self.log.write(f"World boss: {name}, {step.label()}")
        regrouped = False
        while True:
            self._wait_for_players()
            started = self._start()
            if started is None and regrouped:
                self.log.write("The fight didn't start after Regroup: back to town for the full setup")
                client.leave_lobby_to_town()
                return
            if not started:
                if started is False:
                    ctx.schedule.ran_out("boss")
                client.leave_lobby_to_town()
                return
            won = self._fight(ladder, step)
            if not won or not self._regroup(ladder, step):
                return
            regrouped = True

    def _pick_tier(self, ladder, step, name):
        ctx, client = self.ctx, self.client
        while True:
            picked, seen = client.pick_boss_tier(step.tier)
            ctx.tiers.record("boss", seen)
            if picked:
                return step
            if step.tier == ladder[-1].tier and not ctx.drops.drop_enabled("boss"):
                self.log.write(f"Tier {step.tier} isn't in the tier list of {name}: keeping the tier set in the game")
                return step
            step = ctx.drops.below_locked_tier("boss", ladder, step)
            if step is None:
                return None

    def _wait_for_players(self):
        seconds = self.config["wait_seconds"]
        if seconds <= 0:
            return
        self.log.write(f"Waiting up to {seconds} seconds for other players to join")
        waited = 0
        with self.ctx.progress.waiting("other players joining the lobby"):
            while waited < seconds and self.client.lobby_open_seats() > 0:
                self.ctx.sleep(LOBBY_CHECK_EVERY)
                waited += LOBBY_CHECK_EVERY

    def _start(self) -> bool | None:
        """True once the fight started, False when out of xeals, None when Start keeps failing."""
        for _ in range(START_TRIES):
            answer = self.client.press_boss_start()
            if answer == "started":
                return True
            if answer == "out":
                return False
            # A player not ready yet, or a message nobody expected: wait a moment and try again
            self.ctx.sleep(LOBBY_CHECK_EVERY)
        self.log.write(f"The world boss didn't start after {START_TRIES} tries")
        return None

    def _fight(self, ladder, step) -> bool:
        ctx, client = self.ctx, self.client
        ctx.tracker.run_started("boss")
        watch_fight(self, "World boss fight in progress")
        won = client.result_is_victory()
        ctx.tracker.run_finished("boss", won=won)
        ctx.counters.add("boss")
        ctx.sleep(1.5)
        ctx.tracker.result_shown("boss", won)
        self.log.write("World boss beaten" if won else "World boss lost" if won is False else "World boss fight finished")
        ctx.drops.after_run("boss", ladder, step, won)
        if not won:
            client.leave_result_to_town()
        return bool(won)

    def _regroup(self, ladder, step) -> bool:
        ctx, client = self.ctx, self.client
        if ctx.schedule.next_auto() != "boss" or ctx.drops.step_for("boss", ladder) != step:
            client.leave_result_to_town()
            return False
        outcome = client.regroup(REGROUP_TIMEOUT)
        if outcome == "lobby":
            self.log.write(f"Regrouped on {step.label()}")
            ctx.sleep(REGROUP_SETTLE)
            return True
        if outcome == "out":
            ctx.schedule.ran_out("boss")
        else:
            self.log.write("Regroup didn't open the lobby: back to town")
        client.leave_result_or_lobby_to_town()
        return False
