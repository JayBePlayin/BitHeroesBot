"""Auto PvP: fights the chosen opponent of the PvP list with the chosen number of tickets."""

from bitbot.autos.base import Auto
from bitbot.autos.fight import watch_fight


class PvpAuto(Auto):
    NAME = "pvp"

    def run(self):
        config, ctx, client = self.config, self.ctx, self.client
        if not client.open_event_window("pvp"):
            ctx.schedule.skip("pvp", "the PvP window didn't open")
            return
        client.pick_event_cost(config["cost"])
        # Play spends the tickets at once, or asks to buy more when there aren't enough
        outcome = client.press_event_play(expect="opponents")
        if outcome == "out":
            ctx.schedule.ran_out("pvp")
            client.go_to_town()
            return
        if outcome != "next":
            ctx.schedule.skip("pvp", "the opponent list didn't open")
            client.go_to_town()
            return
        ctx.tracker.run_started("pvp")
        client.pick_pvp_opponent(config["opponent"])
        outcome = client.accept_team()
        if outcome != "started":
            if outcome == "out":
                ctx.schedule.ran_out("pvp")
            client.go_to_town()
            return
        watch_fight(self, "PvP fight in progress")
        won = client.result_is_victory()
        ctx.tracker.run_finished("pvp", won=won)
        ctx.counters.add("pvp")
        ctx.sleep(1.5)
        ctx.tracker.result_shown("pvp", won)
        self.log.write("PvP fight won" if won else "PvP fight lost" if won is False else "PvP fight finished")
        client.leave_result_to_town()
