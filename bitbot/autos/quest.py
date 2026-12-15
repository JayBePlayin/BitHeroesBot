"""Auto Quest: plays the chosen dungeon again and again until energy runs out.

From the town: open the quest map, page it to the chosen zone with its arrows (the map opens on the last zone visited;
its title tells which one shows), click the dungeon (found by the stars under its icon: a dungeon without them isn't
unlocked yet), pick the difficulty (the last dungeon of a zone has only one) and accept the team. After each clear the
result screen's Rerun plays the dungeon again."""

from bitbot.autos.base import Auto
from bitbot.autos.fight import watch_fight
from bitbot.engine.difficulty import Step, make_ladder
from bitbot.game import content


class QuestAuto(Auto):
    NAME = "quest"

    def run(self):
        config, ctx, client = self.config, self.ctx, self.client
        zone, dungeon = config["zone"], config["dungeon"]
        zone_name = content.ZONES[zone - 1][0]
        last = content.is_last_dungeon(zone, dungeon)
        ladder = [Step("NORMAL")] if last else make_ladder(config["difficulty"])
        step = ctx.drops.step_for("quest", ladder)
        if not client.open_quest_map():
            ctx.schedule.skip("quest", "the quest map didn't open")
            return
        if client.advanced_map_shown():
            self.log.write("The quest map shows Advanced Dungeons: switching it back to the normal dungeons")
            if not client.show_normal_dungeons():
                ctx.schedule.skip("quest", "the quest map stayed on Advanced Dungeons")
                client.go_to_town()
                return
        self.log.write(f"Switching the quest map to {zone_name}")
        if not client.show_zone(zone):
            ctx.schedule.skip("quest", f"the quest map couldn't be switched to {zone_name} (is the zone unlocked?)")
            client.go_to_town()
            return
        if not client.open_dungeon(zone, dungeon):
            ctx.schedule.skip("quest", f"dungeon {dungeon} of {zone_name} didn't open (is it unlocked?)")
            client.go_to_town()
            return
        if last:
            ctx.tracker.cost_shown("quest", "LAST")
            client.run_last_dungeon()
        else:
            ctx.tracker.cost_shown("quest", step.level)
            if not client.pick_dungeon_difficulty(step.level):
                ctx.schedule.skip("quest", f"the {step.label()} difficulty of dungeon {dungeon} couldn't be picked")
                return
        outcome = client.accept_team()
        if outcome == "out":
            ctx.schedule.ran_out("quest")
            return
        if outcome != "started":
            ctx.schedule.skip("quest", "the team couldn't be accepted")
            return
        self.log.write(f"Quest: {zone_name}, dungeon {dungeon}, {step.label()}")
        self._play_until_out_of_energy(ladder, step, zone, dungeon)

    def _play_until_out_of_energy(self, ladder, step, zone, dungeon):
        ctx, client = self.ctx, self.client
        where = ("dungeon", zone, dungeon)
        while True:
            ctx.tracker.run_started("quest")
            watch_fight(self, "Dungeon in progress", persuasion=self.config, where=where)
            won = client.result_is_victory()
            ctx.tracker.run_finished("quest", won=won)
            ctx.sleep(1.5)
            ctx.tracker.result_shown("quest", won)
            if won is False:
                self.log.write("Dungeon lost")
                ctx.drops.after_run("quest", ladder, step, False)
                client.leave_result_to_town()
                return
            ctx.counters.add("quest")
            self.log.write("Dungeon cleared")
            next_step = ctx.drops.step_for("quest", ladder)
            if ctx.schedule.next_auto() != "quest" or next_step != step:
                # Another Auto is due, or the difficulty changed: back to town
                client.leave_result_to_town()
                return
            ctx.sleep(1.5)
            outcome = client.rerun_dungeon()
            if outcome == "out":
                ctx.schedule.ran_out("quest")
                client.go_to_town()
                return
            if outcome != "started":
                client.go_to_town()
                return
