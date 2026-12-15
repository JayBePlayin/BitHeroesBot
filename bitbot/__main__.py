"""Starts the bot: python -m bitbot, or BitHeroesBot.exe.

Arguments, only used by the bot when it restarts itself:
  --resume       the autopilot starts again at once and carries the saved session on
  --show-recap   the saved session is shown as a recap (the previous copy gave up and couldn't show it)
  --wait-pid N   waits until the copy of the bot that started this one has closed"""

import sys

from bitbot.winsys.dpi import make_dpi_aware

# Before any window exists: positions and pictures are then in real screen pixels
make_dpi_aware()


def main(arguments: list[str]) -> int:
    from bitbot.winsys import process
    process.wait_for_previous_copy(arguments)

    from bitbot.activity import ActivityLog
    from bitbot.engine.autopilot import RESUME_ARGUMENT, SHOW_RECAP_ARGUMENT, Autopilot
    from bitbot.engine.difficulty import TierMemory
    from bitbot.game.content import Familiars
    from bitbot.session.icons import IconStore
    from bitbot.settings import Settings
    from bitbot.ui import theme
    from bitbot.ui.mainwindow import MainWindow
    from bitbot.winsys.hotkey import GlobalHotkey

    theme.apply()
    settings = Settings()
    log = ActivityLog(settings)
    found_game = None if settings.get("general", "game_path") else process.find_game_path()
    if found_game:
        settings.set("general", "game_path", found_game)
    tiers = TierMemory()
    familiars = Familiars()
    icons = IconStore(log=log)
    hotkey = GlobalHotkey()
    window = MainWindow(settings, log, tiers, familiars, hotkey, icons)
    autopilot = Autopilot(window, settings, log, tiers, familiars, icons)
    window.set_controller(autopilot)
    hotkey.poll(window, autopilot.toggle)
    tiers.add_listener(lambda auto: window.call_soon(window.refresh_tiers, auto))
    familiars.add_listener(lambda: window.call_soon(window.refresh_familiars))

    def closing():
        autopilot.stop()
        # The game keeps running in its own window
        autopilot.client.window.detach()
        window.destroy()
    window.protocol("WM_DELETE_WINDOW", closing)

    if found_game:
        log.write("Bit Heroes was found in Steam's folder")
    if settings.converted_from_old:
        log.write("Your settings from the previous version were carried over")
    if RESUME_ARGUMENT in arguments:
        window.after(500, lambda: autopilot.start(resume=True))
    elif SHOW_RECAP_ARGUMENT in arguments:
        window.after(500, autopilot.show_saved_recap)
        window.after(1500, autopilot.tracker.discard_saved)
    else:
        # A session saved by a copy that didn't get to finish it (closed by Windows, a crash): shown as a recap
        leftover = autopilot.tracker.load()
        if leftover is not None and leftover.get("runs"):
            window.after(500, autopilot.show_saved_recap)
        window.after(1500, autopilot.tracker.discard_saved)
    log.write("Ready. Choose the Autos, then press START")
    window.mainloop()
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
