"""A familiar asking to join during a quest or a raid.

With Persuade on, the bot reads the familiar's name: it persuades the familiars checked in the Auto's list (every
familiar when none is checked), paying gold. The others are declined when "Decline the others" is on; otherwise the bot
waits for the player to choose. With Persuade off, Decline declines every familiar, or the bot waits. A familiar the
bot's list didn't have for that dungeon or raid is added to it. The game's own auto-persuade setting acts first."""

# The game's own auto-persuade setting answers within this many seconds when it's on for the familiar's rarity
GAME_ANSWERS_WITHIN = 1.5
PERSUADED_TIMEOUT = 8
PLAYER_CHOICE_TIMEOUT = 15 * 60


def handle_familiar(auto, question, persuasion: dict, where: tuple | None):
    """question: the picture that showed the familiar asking."""
    client, ctx, log = auto.client, auto.ctx, auto.log
    ctx.counters.add("familiars")
    name = client.familiar_name(question)
    if name:
        name = ctx.familiars.known_name(name)
        log.write(f"A familiar asks to join: {name}")
        if where is not None:
            ctx.familiars.remember(name, where)
    else:
        log.write("A familiar asks to join (its name couldn't be read)")
    ctx.sleep(GAME_ANSWERS_WITHIN)
    if not client.familiar_asks_to_join():
        log.write("The game's own auto-persuade setting answered it")
        return
    wanted = persuasion.get("familiars") or []
    if persuasion.get("persuade") and (not wanted or (name and name in wanted)):
        client.persuade_familiar()
        if ctx.wait_until(client.persuasion_succeeded, PERSUADED_TIMEOUT, every=0.5):
            log.write("Persuaded! It joined the team")
            client.close_persuasion_result()
        else:
            log.write("The persuasion failed")
        return
    if persuasion.get("decline"):
        log.write("Declining it")
        client.decline_familiar()
        return
    log.write("Waiting for you to choose what to do with the familiar")
    with ctx.progress.waiting("the player choosing for a familiar"):
        ctx.wait_until(lambda: not client.familiar_asks_to_join(), PLAYER_CHOICE_TIMEOUT, every=1)
