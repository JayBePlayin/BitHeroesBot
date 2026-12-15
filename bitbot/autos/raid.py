"""Auto Raid: summons the chosen raid with raid shards.

From the town: open the raid window, page its carousel to the raid (the page dots tell where it is), summon it (the first
summon plays a story dialog), pick the difficulty and accept the team; the shards are spent once the team is accepted."""

from bitbot.autos.base import Auto
from bitbot.autos.fight import watch_fight
from bitbot.engine.difficulty import make_ladder
from bitbot.game import content


class RaidAuto(Auto):
    NAME = "raid"

    def run(self):
        config, ctx, client = self.config, self.ctx, self.client
        raid = config["raid"]
        name = content.RAIDS[raid - 1]
        ladder = make_ladder(config["difficulty"])
        step = ctx.drops.step_for("raid", ladder)
        if not client.open_raid_window():
            ctx.schedule.skip("raid", "the raid window didn't open")
            return
        if not client.go_to_carousel_page(raid):
            ctx.schedule.skip("raid", f"{name} isn't in the game's raid list (is it unlocked?)")
            client.go_to_town()
            return
        if not client.summon_from_carousel():
            ctx.schedule.skip("raid", f"{name} couldn't be summoned")
            client.go_to_town()
            return
        ctx.tracker.cost_shown("raid", step.level)
        if not client.pick_raid_difficulty(step.level):
            ctx.schedule.skip("raid", f"the {step.label()} difficulty couldn't be picked")
            client.go_to_town()
            return
        outcome = client.accept_team()
        if outcome == "out":
            ctx.schedule.ran_out("raid")
            client.go_to_town()
            return
        if outcome != "started":
            ctx.schedule.skip("raid", "the team couldn't be accepted")
            client.go_to_town()
            return
        self.log.write(f"Raid: {name}, {step.label()}")
        ctx.tracker.run_started("raid")
        watch_fight(self, "Raid in progress", persuasion=config, where=("raid", raid))
        won = client.result_is_victory()
        ctx.tracker.run_finished("raid", won=won)
        ctx.counters.add("raid")
        ctx.sleep(1.5)
        ctx.tracker.result_shown("raid", won)
        self.log.write("Raid won" if won else "Raid lost" if won is False else "Raid finished")
        ctx.drops.after_run("raid", ladder, step, won)
        client.leave_result_to_town()
