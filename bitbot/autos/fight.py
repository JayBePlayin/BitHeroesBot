"""Watching a fight, a dungeon or a raid until its result screen.

While it lasts, the bot only steps in when needed:
- the game's AUTO button is pressed only when AUTO is really off. Between two rooms the button looks off for a moment
  while AUTO is still on, so it has to look off on several checks in a row; after a press the bot waits for it to turn
  on, so it never turns it back off;
- boss story dialogs are clicked through, the items of a chest or a level-up collected when AUTO leaves them;
- a familiar asking to join is handled by the persuasion settings (persuade, decline, or wait for the player);
- a lost connection or a closed game restarts the game;
- the town or the quest map showing for several seconds means no run is going on (the game didn't start it, or the
  player left it): the Auto starts over instead of waiting for a result screen that won't come."""

import time

from bitbot.autos.base import Auto, GameNeedsRestart, RunNotGoing
from bitbot.autos.persuasion import handle_familiar

FIGHT_TIMEOUT = 20 * 60
# Short, to see a familiar before the game's own auto-persuade answers it
CHECK_EVERY = 0.4
AUTO_OFF_CHECKS = 6
AUTO_CHECK_EVERY = 0.5
# Times in a row the ITEMS window has to show before the bot presses COLLECT itself
ITEMS_CHECKS = 5
# How long the town or the quest map has to show before the run is taken as not going on
MENUS_SECONDS = 6
# A run shows the game's AUTO button, or one of its windows, again and again: nothing of it for this long is a game stuck
# on something unknown, even when the picture moves
UNKNOWN_TIMEOUT = 5 * 60


def auto_is_really_off(auto: Auto) -> bool:
    for check in range(AUTO_OFF_CHECKS):
        if check:
            auto.ctx.sleep(AUTO_CHECK_EVERY)
        if not auto.client.battle_auto_looks_off():
            return False
    return True


def watch_fight(auto: Auto, description: str, persuasion: dict | None = None, where: tuple | None = None,
                until=None) -> None:
    """Waits until the result screen shows (or until(), for dungeons that end on their own screen). persuasion: the
    Auto's settings about familiars (quest, raid), None when familiars can't show up."""
    client, ctx = auto.client, auto.ctx
    finished = until or client.result_screen_shown
    start = known_at = time.time()
    items_shown = 0
    began, menus_since = False, None
    ctx.sleep(2)
    with ctx.progress.fighting(description):
        while not finished():
            question = client.familiar_question() if persuasion is not None else None
            if question is not None:
                handle_familiar(auto, question, persuasion, where)
                known_at = time.time()
            elif client.story_dialog_shown():
                client.next_story_line()
            elif client.items_window_shown():
                # The game's AUTO collects the items of a chest by itself, most often right away
                items_shown += 1
                if items_shown >= ITEMS_CHECKS:
                    auto.log.write("Collecting the items found")
                    client.collect_items()
                    items_shown = 0
            elif auto_is_really_off(auto):
                # The game turns AUTO off when a hero dies
                auto.log.write("The game's AUTO was off: turning it back on")
                client.turn_battle_auto_on()
            else:
                items_shown = 0
            client.check_connection()
            if client.menus_shown():
                menus_since = menus_since or time.time()
                if time.time() - menus_since >= MENUS_SECONDS:
                    if not began:
                        ctx.tracker.run_never_began(auto.NAME)
                    raise RunNotGoing("the run was left" if began else "the run didn't start")
            else:
                menus_since = None
                if client.run_in_progress():
                    began, known_at = True, time.time()
            if time.time() - known_at > UNKNOWN_TIMEOUT:
                raise GameNeedsRestart(f"no run has shown on the screen for {UNKNOWN_TIMEOUT // 60} minutes")
            if time.time() - start > FIGHT_TIMEOUT:
                raise GameNeedsRestart(f"The fight hasn't ended after {FIGHT_TIMEOUT // 60} minutes")
            ctx.sleep(CHECK_EVERY)
