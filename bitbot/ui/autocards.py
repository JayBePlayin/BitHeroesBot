"""One card per Auto: its switch and its settings. Every change is saved at once; the autopilot reads the settings
before each run. While the autopilot runs the cards are locked, except "Drop difficulty after a defeat", which applies
to the Auto's next run."""

import customtkinter as ctk

from bitbot.engine.difficulty import MAX_TIER
from bitbot.game import content
from bitbot.settings import WAVE_GAME_DEFAULT, WAVE_HIGHEST, WORMS
from bitbot.ui import theme
from bitbot.ui.widgets import ChoicePicker, Checklist, Tooltip, checkbox, section_label, segmented

DIFFICULTY_LABELS = ["Normal", "Hard", "Heroic"]
WAIT_CHOICES = [(0, "Start right away"), (30, "30 seconds"), (60, "1 minute"), (120, "2 minutes"), (300, "5 minutes")]
WAVE_GROUP = 25
MAX_WAVE = 500
DROP_TIP = ("After a defeat, this Auto runs one difficulty lower next time (e.g. Tier 6 Normal, then Tier 5 Heroic) and "
            "stays on the difficulty it wins. Lost on its easiest difficulty, it stops until the next start. Each start "
            "begins from the difficulty chosen here. Can be changed while the autopilot runs.")
TIER_TIP = ("Tier to run, or keep the tier already set in the game. Tiers the game hasn't shown yet are marked Locked; "
            "a tier the game doesn't offer is never run.")


class AutoCard(ctk.CTkFrame):
    """Common part: header with icon, title and enable switch; a scrollable body."""

    SECTION = ""
    TITLE = ""
    ART = ""
    DESCRIPTION = ""

    def __init__(self, master, settings, on_change=None):
        super().__init__(master, fg_color=theme.PANEL, corner_radius=14, border_width=2, border_color=theme.PANEL_BORDER)
        self.settings = settings
        self.on_change = on_change
        self._running = False
        header = ctk.CTkFrame(self, fg_color="transparent")
        header.pack(fill="x", padx=14, pady=(12, 4))
        ctk.CTkLabel(header, text="", image=theme.icon(self.ART, 40)).pack(side="left")
        titles = ctk.CTkFrame(header, fg_color="transparent")
        titles.pack(side="left", padx=10)
        ctk.CTkLabel(titles, text=self.TITLE, font=theme.font(20, title=True), text_color=theme.GOLD, anchor="w").pack(anchor="w")
        ctk.CTkLabel(titles, text=self.DESCRIPTION, font=theme.font(12), text_color=theme.MUTED, anchor="w",
                     wraplength=360, justify="left").pack(anchor="w")
        self.switch = ctk.CTkSwitch(header, text="", width=50, switch_width=46, switch_height=24, progress_color=theme.GREEN,
                                    button_color=theme.TEXT, button_hover_color=theme.GOLD_HOVER, fg_color=theme.PANEL_BORDER,
                                    command=self._switched)
        self.switch.pack(side="right")
        Tooltip(self.switch, f"Turn Auto {self.TITLE.title()} on or off.")
        if self.get("enabled"):
            self.switch.select()
        self.body = ctk.CTkScrollableFrame(self, fg_color="transparent", height=230, scrollbar_button_color=theme.SCROLL_HANDLE,
                                           scrollbar_button_hover_color=theme.SCROLL_HANDLE_HOVER,
                                           scrollbar_fg_color=theme.SCROLL_TRACK)
        self.body.pack(fill="both", expand=True, padx=8, pady=(4, 10))
        self.drop_box = None
        self.build()
        self.refresh_state()

    # Settings access
    def get(self, key: str):
        return self.settings.get(self.SECTION, key)

    def put(self, key: str, value):
        self.settings.set(self.SECTION, key, value)
        if self.on_change is not None:
            self.on_change(self.SECTION)

    # To override
    def build(self):
        pass

    def controls(self) -> list:
        """Widgets locked while the autopilot runs."""
        return []

    def validate(self) -> list[str]:
        """Problems that keep the autopilot from starting, shown in red."""
        return []

    # Shared parts
    def row(self, label: str):
        section_label(self.body, label).pack(fill="x", padx=6, pady=(10, 3))
        frame = ctk.CTkFrame(self.body, fg_color="transparent")
        frame.pack(fill="x", padx=6)
        return frame

    def add_drop_box(self):
        self.drop_box = checkbox(self.body, "Drop difficulty after a defeat",
                                 command=lambda: self.put("drop_on_defeat", bool(self.drop_box.get())))
        self.drop_box.pack(anchor="w", padx=8, pady=(10, 2))
        if self.get("drop_on_defeat"):
            self.drop_box.select()
        Tooltip(self.drop_box, DROP_TIP)

    def add_difficulty(self, frame):
        current = DIFFICULTY_LABELS[["NORMAL", "HARD", "HEROIC"].index(self.get("difficulty"))]
        self.difficulty = segmented(frame, DIFFICULTY_LABELS, command=lambda value: self.put("difficulty", value.upper()))
        self.difficulty.set(current)
        self.difficulty.pack(anchor="w")
        return self.difficulty

    def set_running(self, running: bool):
        self._running = running
        self.refresh_state()

    def refresh_state(self):
        enabled = not self._running
        self.switch.configure(state="normal" if enabled else "disabled")
        for widget in self.controls():
            if hasattr(widget, "set_enabled"):
                widget.set_enabled(enabled)
            else:
                widget.configure(state="normal" if enabled else "disabled")

    def show_errors(self, problems: list[str]):
        pass

    def _switched(self):
        self.put("enabled", bool(self.switch.get()))


def tier_options(tiers, auto: str) -> list[tuple]:
    options = [(0, "Keep the game's tier", False)]
    for tier in range(1, MAX_TIER + 1):
        options.append((tier, f"Tier {tier}", tiers is not None and tiers.is_locked(auto, tier)))
    return options


class QuestCard(AutoCard):
    SECTION, TITLE, ART = "quest", "Quest", "quest"
    DESCRIPTION = "Runs a quest dungeon again and again until energy runs out."

    def __init__(self, master, settings, familiars, on_change=None):
        self.familiars = familiars
        super().__init__(master, settings, on_change)

    def build(self):
        frame = self.row("Zone and dungeon")
        self.zone = ChoicePicker(frame, width=200, command=self._zone_chosen, placeholder="Choose a zone")
        self.zone.set_options([(index, f"{index}. {name}") for index, (name, _) in enumerate(content.ZONES, 1)])
        self.zone.pack(side="left")
        self.dungeon = ChoicePicker(frame, width=150, command=self._dungeon_chosen, placeholder="Dungeon")
        self.dungeon.pack(side="left", padx=8)
        Tooltip(self.zone, "Quest zone to play.")
        Tooltip(self.dungeon, "Dungeon of the zone. The last dungeon of a zone has a single difficulty.")
        self.add_difficulty(self.row("Difficulty"))
        self.add_drop_box()
        self.add_familiar_part()
        self.zone.set(self.get("zone") or None)
        self._fill_dungeons()
        self.dungeon.set(self.get("dungeon") or None)
        self._fill_familiars()

    def add_familiar_part(self):
        frame = self.row("Familiars")
        left = ctk.CTkFrame(frame, fg_color="transparent")
        left.pack(side="left", anchor="n")
        self.persuade = checkbox(left, "Persuade", command=self._persuade_changed)
        self.persuade.pack(anchor="w", pady=2)
        self.decline = checkbox(left, "Decline the others", command=lambda: self.put("decline", bool(self.decline.get())))
        self.decline.pack(anchor="w", pady=2)
        ctk.CTkLabel(left, text="None checked:\nevery familiar\nis persuaded.", font=theme.font(11), text_color=theme.MUTED,
                     justify="left").pack(anchor="w", pady=(6, 0))
        game_setting = ctk.CTkLabel(left, text="The game's own\nAuto-persuade\nsetting acts first.", font=theme.font(11),
                                    text_color=theme.GOLD, justify="left")
        game_setting.pack(anchor="w", pady=(6, 0))
        Tooltip(game_setting, "In the game's Settings, \"Auto-persuade with gold\" and \"Auto-bribe with gems\" make the "
                              "game persuade familiars by itself while its AUTO is on, before the bot is asked. The bot's "
                              "choices here apply to the familiars the game still asks about. Gold spent either way is "
                              "counted in the recap.")
        self.checklist = Checklist(frame, width=190, height=140, command=lambda names: self.put("familiars", names))
        self.checklist.pack(side="left", padx=10)
        if self.get("persuade"):
            self.persuade.select()
        if self.get("decline"):
            self.decline.select()
        Tooltip(self.persuade, "Persuade familiars with gold when they ask to join: the ones checked in the list, or every "
                               "one when none is checked.")
        Tooltip(self.decline, "Decline every familiar that isn't persuaded. Off: the bot waits for you to choose.")
        Tooltip(self.checklist, "Familiars to persuade. Familiars met that the list didn't have are added to it.")

    def controls(self):
        widgets = [self.zone, self.dungeon, self.difficulty, self.persuade]
        persuading = bool(self.get("persuade"))
        if persuading:
            widgets += [self.decline, self.checklist]
        else:
            # Without persuasion, the familiar choices mean nothing
            self.decline.configure(state="disabled")
            self.checklist.set_enabled(False)
        return widgets

    def validate(self):
        problems = []
        if not self.get("enabled"):
            self.zone.set_error(False)
            self.dungeon.set_error(False)
            return problems
        self.zone.set_error(not self.get("zone"))
        self.dungeon.set_error(not self.get("dungeon"))
        if not self.get("zone"):
            problems.append("Auto Quest: choose a zone")
        if not self.get("dungeon"):
            problems.append("Auto Quest: choose a dungeon")
        return problems

    def refresh_familiars(self):
        self._fill_familiars()

    def _persuade_changed(self):
        self.put("persuade", bool(self.persuade.get()))
        self.refresh_state()

    def _zone_chosen(self, zone):
        self.put("zone", zone)
        self.put("dungeon", 0)
        self._fill_dungeons()
        self.dungeon.set(None)
        self._fill_familiars()

    def _dungeon_chosen(self, dungeon):
        self.put("dungeon", dungeon)
        self._fill_familiars()
        last = content.is_last_dungeon(self.get("zone"), dungeon)
        self.difficulty.configure(state="disabled" if last or self._running else "normal")

    def _fill_dungeons(self):
        zone = self.get("zone")
        if not zone:
            self.dungeon.set_options([])
            return
        count = content.ZONES[zone - 1][1]
        self.dungeon.set_options([(d, f"Dungeon {d}" + (" (last)" if d == count else "")) for d in range(1, count + 1)])

    def _fill_familiars(self):
        zone, dungeon = self.get("zone"), self.get("dungeon")
        found = self.familiars.in_dungeon(zone, dungeon) if zone and dungeon else []
        self.checklist.set_items([(name, theme.RARITY_COLORS.get(rarity, theme.TEXT)) for name, rarity in found],
                                 self.get("familiars"))


class RaidCard(QuestCard):
    SECTION, TITLE, ART = "raid", "Raid", "raid"
    DESCRIPTION = "Summons a raid with raid shards, as long as there are some."

    def build(self):
        frame = self.row("Raid")
        self.raid = ChoicePicker(frame, width=300, command=self._raid_chosen, placeholder="Choose a raid")
        self.raid.set_options([(index, f"{index}. {name}") for index, name in enumerate(content.RAIDS, 1)])
        self.raid.set(self.get("raid") or None)
        self.raid.pack(side="left")
        Tooltip(self.raid, "Raid to summon. Raids the character hasn't unlocked are skipped.")
        self.add_difficulty(self.row("Difficulty"))
        self.add_drop_box()
        self.add_familiar_part()
        self._fill_familiars()

    def controls(self):
        widgets = [self.raid, self.difficulty, self.persuade]
        if self.get("persuade"):
            widgets += [self.decline, self.checklist]
        else:
            self.decline.configure(state="disabled")
            self.checklist.set_enabled(False)
        return widgets

    def validate(self):
        if not self.get("enabled"):
            self.raid.set_error(False)
            return []
        self.raid.set_error(not self.get("raid"))
        return [] if self.get("raid") else ["Auto Raid: choose a raid"]

    def _raid_chosen(self, raid):
        self.put("raid", raid)
        self._fill_familiars()

    def _fill_familiars(self):
        raid = self.get("raid")
        found = self.familiars.in_raid(raid) if raid else []
        self.checklist.set_items([(name, theme.RARITY_COLORS.get(rarity, theme.TEXT)) for name, rarity in found],
                                 self.get("familiars"))


class PvpCard(AutoCard):
    SECTION, TITLE, ART = "pvp", "PvP", "pvp"
    DESCRIPTION = "Fights PvP with tickets until they run out."

    def build(self):
        self.cost = segmented(self.row("Tickets per fight"), ["1", "2", "3", "4", "5"],
                              command=lambda value: self.put("cost", int(value)))
        self.cost.set(str(self.get("cost")))
        self.cost.pack(anchor="w")
        Tooltip(self.cost, "PvP tickets spent per fight. Higher costs give more rewards.")
        self.opponent = segmented(self.row("Opponent"), ["1", "2", "3", "4"],
                                  command=lambda value: self.put("opponent", int(value)))
        self.opponent.set(str(self.get("opponent")))
        self.opponent.pack(anchor="w")
        Tooltip(self.opponent, "Which opponent of the list to fight (1 is the top one).")

    def controls(self):
        return [self.cost, self.opponent]


class BossCard(AutoCard):
    SECTION, TITLE, ART = "boss", "World Boss", "world_boss"
    DESCRIPTION = "Summons a world boss with xeals and regroups after each victory."

    def __init__(self, master, settings, tiers, on_change=None):
        self.tiers = tiers
        super().__init__(master, settings, on_change)

    def build(self):
        frame = self.row("Boss and tier")
        self.boss = ChoicePicker(frame, width=210, command=lambda value: self.put("boss", value))
        self.boss.set_options([(index, f"{index}. {name}") for index, name in enumerate(content.BOSSES, 1)])
        self.boss.set(self.get("boss"))
        self.boss.pack(side="left")
        self.tier = ChoicePicker(frame, width=170, command=lambda value: self.put("tier", value))
        self.tier.pack(side="left", padx=8)
        self.refresh_tiers()
        Tooltip(self.boss, "World boss to summon. World bosses use xeals.")
        Tooltip(self.tier, TIER_TIP)
        self.add_difficulty(self.row("Difficulty"))
        self.add_drop_box()
        frame = self.row("Wait for other players")
        self.wait = ChoicePicker(frame, width=190, command=lambda value: self.put("wait_seconds", value))
        self.wait.set_options(WAIT_CHOICES)
        self.wait.set(self.get("wait_seconds") if self.get("wait_seconds") in dict(WAIT_CHOICES) else 0)
        self.wait.pack(side="left")
        Tooltip(self.wait, "How long to wait in the lobby for other players to join before starting.")

    def refresh_tiers(self):
        self.tier.set_options(tier_options(self.tiers, "boss"))
        self.tier.set(self.get("tier"))

    def controls(self):
        return [self.boss, self.tier, self.difficulty, self.wait]


class InvasionCard(AutoCard):
    SECTION, TITLE, ART = "invasion", "Invasion", "invasion"
    DESCRIPTION = "Plays the Invasion event with badges, when the game has it on."

    def build(self):
        self.cost = segmented(self.row("Badges per run"), ["1", "2", "3", "4", "5"],
                              command=lambda value: self.put("cost", int(value)))
        self.cost.set(str(self.get("cost")))
        self.cost.pack(anchor="w")
        Tooltip(self.cost, "Invasion badges spent per run. Higher costs give more rewards.")
        frame = self.row("Starting wave")
        self.group = ChoicePicker(frame, width=190, command=self._group_chosen)
        groups = [(WAVE_GAME_DEFAULT, "Keep the game's wave"), (WAVE_HIGHEST, "Highest unlocked")]
        groups += [(first, f"Waves {first}-{first + WAVE_GROUP - 1}") for first in range(1, MAX_WAVE, WAVE_GROUP)]
        self.group.set_options(groups)
        self.group.pack(side="left")
        self.wave_picker = ChoicePicker(frame, width=120, command=lambda value: self.put("wave", value), placeholder="Wave")
        self.wave_picker.pack(side="left", padx=8)
        Tooltip(self.group, "Starting wave, or keep the wave set in the game. You can start up to 10 waves below your best.")
        Tooltip(self.wave_picker, "Starting wave. If the game doesn't offer it, the wave set in the game is kept.")
        wave = self.get("wave")
        if wave in (WAVE_GAME_DEFAULT, WAVE_HIGHEST):
            self.group.set(wave)
            self.wave_picker.set_options([])
        else:
            first = (wave - 1) // WAVE_GROUP * WAVE_GROUP + 1
            self.group.set(first)
            self._fill_waves(first)
            self.wave_picker.set(wave)

    def _group_chosen(self, first):
        if first in (WAVE_GAME_DEFAULT, WAVE_HIGHEST):
            self.put("wave", first)
            self.wave_picker.set_options([])
            self.wave_picker.set(None)
        else:
            self._fill_waves(first)
            self.put("wave", first)
            self.wave_picker.set(first)
        self.refresh_state()

    def _fill_waves(self, first):
        self.wave_picker.set_options([(wave, f"Wave {wave}") for wave in range(first, min(first + WAVE_GROUP, MAX_WAVE + 1))])

    def controls(self):
        return [self.cost, self.group, self.wave_picker]


class TrialsCard(AutoCard):
    SECTION, TITLE, ART = "trials", "Trials", "trials"
    DESCRIPTION = "Plays Trials with tokens. Trials and Gauntlet take turns in the game, week by week."

    def __init__(self, master, settings, tiers, on_change=None):
        self.tiers = tiers
        super().__init__(master, settings, on_change)

    def build(self):
        self.cost = segmented(self.row("Tokens per run"), ["1", "2", "3", "4", "5"],
                              command=lambda value: self.put("cost", int(value)))
        self.cost.set(str(self.get("cost")))
        self.cost.pack(anchor="w")
        Tooltip(self.cost, "Tokens spent per run. Higher costs give more rewards.")
        frame = self.row("Difficulty")
        self.tier = ChoicePicker(frame, width=180, command=self._tier_chosen)
        self.tier.pack(side="left")
        self.pick = segmented(frame, ["Highest", "Lowest"], command=lambda value: self.put("pick", value.upper()))
        self.pick.set(self.get("pick").capitalize())
        self.pick.pack(side="left", padx=8)
        self.refresh_tiers()
        Tooltip(self.tier, TIER_TIP)
        Tooltip(self.pick, "Run the hardest or the easiest difficulty of the tier.")
        self.add_drop_box()

    def refresh_tiers(self):
        self.tier.set_options(tier_options(self.tiers, self.SECTION))
        self.tier.set(self.get("tier"))

    def _tier_chosen(self, tier):
        self.put("tier", tier)
        self.refresh_state()

    def controls(self):
        widgets = [self.cost, self.tier]
        # Highest or lowest only means something once a tier is chosen
        if self.get("tier"):
            widgets.append(self.pick)
        else:
            self.pick.configure(state="disabled")
        return widgets


class GauntletCard(TrialsCard):
    SECTION, TITLE, ART = "gauntlet", "Gauntlet", "gauntlet"
    DESCRIPTION = "Plays Gauntlet with tokens. While Trials is on instead, Auto Gauntlet waits for its turn."


class FishingCard(AutoCard):
    SECTION, TITLE, ART = "fishing", "Fishing", "fishing"
    DESCRIPTION = "Casts and catches fish with the worms allowed here."

    def build(self):
        frame = self.row("Worms to use")
        self.worm_boxes = {}
        worms = self.get("worms")
        for index, worm in enumerate(WORMS):
            cell = ctk.CTkFrame(frame, fg_color="transparent")
            cell.grid(row=index // 2, column=index % 2, sticky="w", padx=(0, 24), pady=4)
            ctk.CTkLabel(cell, text="", image=theme.icon(f"worm_{worm}", 28)).pack(side="left")
            box = checkbox(cell, worm.capitalize(), command=lambda worm=worm: self._worm_changed(worm))
            box.pack(side="left", padx=6)
            if worms.get(worm):
                box.select()
            self.worm_boxes[worm] = box
        ctk.CTkLabel(self.body, text="The first allowed worm you have is used, from Common up.", font=theme.font(12),
                     text_color=theme.MUTED).pack(anchor="w", padx=8, pady=(8, 0))

    def _worm_changed(self, worm):
        worms = self.get("worms")
        worms[worm] = bool(self.worm_boxes[worm].get())
        self.put("worms", worms)

    def controls(self):
        return list(self.worm_boxes.values())

    def validate(self):
        chosen = any(self.get("worms").values()) or not self.get("enabled")
        for box in self.worm_boxes.values():
            box.configure(border_color=theme.PANEL_BORDER if chosen else theme.RED)
        return [] if chosen else ["Auto Fishing: allow at least one kind of worm"]
