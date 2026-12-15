"""Turning a recorded session into its recap: totals, a breakdown per Auto, resources used, and a cross-check against the
character's values at ON and at OFF.

Sources, from the most to the least exact:
- the XP bar of the result screens is never rounded: from one run to the next it grew by that run's XP;
- the gold total of the result screens is exact below a million: same idea, plus the gold spent persuading meanwhile;
- the game's own log gives the exact gold, gems and items of quest and raid runs (once the result screen was left);
- the loot slots of the result screens, whose amounts the game cuts short past 999 ("1.5K").
The result screen is the reference for what dropped: the game's log sometimes leaves drops out."""

from collections import Counter
from dataclasses import dataclass

from bitbot.engine.schedule import AUTO_ORDER, AUTO_TITLES
from bitbot.game import digits
from bitbot.session import slots

UNKNOWN = "Unknown"
UNKNOWN_ITEM = "Unknown item"
# Modes of the game's log for each Auto
LOG_MODES = {"quest": {"Zone"}, "raid": {"Raid"}, "pvp": {"PvP"}, "boss": {"Brawl", "WorldBoss", "World Boss"},
             "invasion": {"Invasion"}, "trials": {"Trials"}, "gauntlet": {"Gauntlet"}, "fishing": {"Fishing"}}
# A play of the log belongs to the run it started during (the log is read every second)
PLAY_MARGIN = 30
# A loot amount only rules out exact values this far from it (small digits over a picture are easily misread)
LOOT_TOLERANCE = 0.25


@dataclass
class Amount:
    """A number of the recap: None when it couldn't be read reliably, not exact when the game rounds it ("1.5K")."""
    value: int | None
    exact: bool = True

    def __add__(self, other: "Amount") -> "Amount":
        if self.value is None or other.value is None:
            return Amount(None)
        return Amount(self.value + other.value, self.exact and other.exact)

    def text(self, sign: bool = False) -> str:
        if self.value is None:
            return UNKNOWN
        number = f"{self.value:+,}" if sign else f"{self.value:,}"
        return number if self.exact else f"about {number}"


class Recap:
    """Built once from a session dict (see session.tracker)."""

    def __init__(self, session: dict):
        self.session = session
        self.runs = session["runs"]
        self.finished = [run for run in self.runs if run["finished_at"] is not None]
        self._attach_plays()
        self.rewards = [self._reward(run, previous) for run, previous in self._finished_with_previous()]

    # =======================
    # THE RECAP
    # =======================

    def build(self) -> dict:
        per_auto = []
        for auto in [auto for auto in AUTO_ORDER if any(run["auto"] == auto for run in self.runs)]:
            runs = [run for run in self.runs if run["auto"] == auto]
            done = [run for run in runs if run["finished_at"] is not None]
            if not done and not any(self._has_cost(run) for run in runs):
                continue
            per_auto.append(dict(self._totals(done), auto=auto, name=AUTO_TITLES[auto], runs_done=len(done),
                                 wins=sum(1 for run in done if run["won"] is True),
                                 losses=sum(1 for run in done if run["won"] is False),
                                 unfinished=len(runs) - len(done), resources=self._resources(runs)))
        totals = dict(self._totals(self.finished), resources=self._resources(self.runs))
        start_level, end_level = self._levels()
        return {"started_at": self.session["started_at"], "ended_at": self.session["ended_at"],
                "runs_done": len(self.finished), "totals": totals, "start_level": start_level, "end_level": end_level,
                "per_auto": per_auto, "restarts": self.session.get("restarts", []),
                "stuck_message": self.session.get("stuck_message"),
                "cross_check": self._cross_check(totals), "notes": self._notes()}

    # =======================
    # EACH RUN
    # =======================

    def _attach_plays(self):
        plays = [play for play in self.session.get("plays", []) if play.get("started_at") is not None]
        used = set()
        for run in self.runs:
            run["play"] = None
            modes = LOG_MODES.get(run["auto"], set())
            end = run["finished_at"] or self.session.get("ended_at") or run["started_at"] + 3600
            for index, play in enumerate(plays):
                if index not in used and play["mode"] in modes and run["started_at"] - PLAY_MARGIN <= play["started_at"] <= end + 5:
                    run["play"] = play
                    used.add(index)
                    break

    def _finished_with_previous(self):
        previous = None
        for run in self.runs:
            if run["finished_at"] is None:
                # A run that didn't finish breaks the chain of XP bars
                previous = None
                continue
            yield run, previous
            previous = run

    def _reward(self, run: dict, previous: dict | None) -> dict:
        screen = run.get("screen")
        earlier = (previous or {}).get("screen")
        loot = (screen or {}).get("loot")
        play = run.get("play")
        # The game writes a play's end (its gold and gems) only when its result screen is left
        ended = play if play and play.get("result") not in (None, "Unfinished") else None
        fights = play if play and play.get("result") is None else ended
        return {"run": run, "xp": self._xp(screen, earlier, loot), "gold": self._gold(screen, earlier, loot, ended, run),
                "gems": self._gems(loot, ended, screen), "items": self._items(run, loot, fights, screen)}

    @staticmethod
    def _slot(loot, kind: str) -> dict | None:
        return next((slot for slot in loot or [] if slot["kind"] == kind), None)

    @staticmethod
    def _slot_amount(slot: dict | None) -> Amount | None:
        return None if slot is None or slot["amount"] is None else Amount(slot["amount"], slot["is_exact"])

    @staticmethod
    def _agrees(value: int, slot: dict | None) -> bool:
        """Whether an exact value agrees with a loot amount ("1.5K" is anything from 1,500 to 1,599, give or take)."""
        if slot is None or slot["amount"] is None:
            return True
        if slot["is_exact"]:
            lowest = highest = slot["amount"]
        else:
            lowest, highest = digits.amount_range(slot["amount_text"])
        margin = max(2, slot["amount"] * LOOT_TOLERANCE)
        return lowest - margin <= value <= highest + margin

    def _xp(self, screen, earlier, loot) -> Amount:
        slot = self._slot(loot, "xp")
        if screen and earlier and screen.get("exp") and earlier.get("exp") and screen.get("level") and earlier.get("level"):
            (now, _), (before, before_needed) = screen["exp"], earlier["exp"]
            if screen["level"] == earlier["level"]:
                gained = now - before
            elif screen["level"] == earlier["level"] + 1:
                gained = before_needed - before + now
            else:
                gained = None
            if gained is not None and gained >= 0 and self._agrees(gained, slot):
                return Amount(gained)
        amount = self._slot_amount(slot)
        if amount is not None:
            return amount
        return Amount(0) if loot == [] and screen is not None else Amount(None)

    def _gold(self, screen, earlier, loot, play, run) -> Amount:
        slot = self._slot(loot, "gold")
        amount = self._slot_amount(slot)
        totals = [digits.parse_amount(reading.get("gold_total")) if reading else None for reading in (screen, earlier)]
        spent = (run.get("play") or {}).get("persuasion_gold", 0)
        if all(total is not None and total[1] for total in totals):
            gained = totals[0][0] - totals[1][0] + spent
            if gained >= 0 and self._agrees(gained, slot):
                return Amount(gained)
        if amount is not None and amount.exact:
            return amount
        if play is not None and self._agrees(play["gold"], slot) and (slot is not None or screen is None):
            return Amount(play["gold"])
        if amount is not None:
            return amount
        return Amount(0) if loot == [] and screen is not None else Amount(None)

    def _gems(self, loot, play, screen) -> Amount:
        if play is not None:
            return Amount(play["gems"])
        if loot is None or screen is None:
            return Amount(None)
        slot = self._slot(loot, "gems")
        if slot is not None:
            return self._slot_amount(slot) or Amount(None)
        # Not among the slots: none, unless some were hidden below the ones read
        return Amount(None) if screen.get("loot_cut") else Amount(0)

    @staticmethod
    def _items(run, loot, play, screen) -> dict:
        """{"screen": item slots of the result screen, "other": Counter of what has no picture (what was fished, and the
        drops only the game's log counted), "complete": bool}."""
        if run.get("extra"):
            # Fishing: what was caught, counted by the bot
            return {"other": Counter(run["extra"]), "screen": [], "complete": True}
        logged = list(((play or {}).get("items") or {}).values())
        if loot is None or screen is None:
            return {"other": _unknown_items(logged), "screen": [], "complete": bool(logged)}
        drops = [slot for slot in loot if slot["kind"] == "item"]
        whole = not screen.get("loot_cut")
        complete = (whole or bool(logged)) and all(slot["amount"] is not None for slot in drops)
        return {"other": _unknown_items([] if whole else _not_captured(drops, logged)), "screen": drops, "complete": complete}

    # =======================
    # TOTALS
    # =======================

    def _totals(self, runs: list[dict]) -> dict:
        rewards = [reward for reward in self.rewards if reward["run"] in runs]
        totals = {}
        for key in ("xp", "gold", "gems"):
            total, read, missing = Amount(0), Amount(0), 0
            # Fishing has no result screen and earns none of these: it doesn't count as a run that couldn't be read
            counted = [reward for reward in rewards if reward["run"]["auto"] != "fishing"]
            for reward in counted:
                total = total + reward[key]
                if reward[key].value is None:
                    missing += 1
                else:
                    read = read + reward[key]
            totals[key] = total
            totals[f"{key}_read"] = (read, len(counted) - missing, len(counted))
        other, groups, looks, complete = Counter(), [], [], True
        for reward in rewards:
            items = reward["items"]
            other += items["other"]
            complete &= items["complete"]
            for slot in items["screen"]:
                # The same item across runs: same border, same picture
                look = slots.look(slot)
                index = next((index for index, group in enumerate(groups) if group["border"] == slot["border"]
                              and (slots.same_look(looks[index], look) if look is not None and looks[index] is not None
                                   else slots.same_signature(group["signature"], slot["signature"]))), None)
                if index is None:
                    group = {"signature": slot["signature"], "icon": slot["icon"], "border": slot["border"], "count": 0,
                             "unread": False, "exact": True}
                    groups.append(group)
                    looks.append(look)
                else:
                    group = groups[index]
                if slot["amount"] is None:
                    group["unread"] = True
                else:
                    group["count"] += slot["amount"]
                    group["exact"] &= slot["is_exact"]
        totals["other_items"] = sorted(other.items(), key=lambda item: (-item[1], item[0]))
        totals["drops"] = groups
        totals["items_complete"] = complete
        return totals

    @staticmethod
    def _has_cost(run: dict) -> bool:
        return bool(run.get("cost")) or bool((run.get("play") or {}).get("persuasion_gold"))

    @staticmethod
    def _resources(runs: list[dict]) -> list[tuple[str, Amount]]:
        """Everything spent, by finished runs or not."""
        spent: dict[str, Amount] = {}
        for run in runs:
            for name, value in (run.get("cost") or {}).items():
                spent[name] = spent.get(name, Amount(0)) + Amount(value)
            play = run.get("play") or {}
            for key, name in (("persuasion_gold", "Gold (familiar persuasion)"), ("persuasion_gems", "Gems (familiar persuasion)")):
                if play.get(key):
                    spent[name] = spent.get(name, Amount(0)) + Amount(play[key])
        return list(spent.items())

    def _levels(self) -> tuple[int | None, int | None]:
        start = (self.session.get("town_at_on") or {}).get("level")
        screens = [run["screen"] for run in self.finished if run.get("screen") and run["screen"].get("level")]
        if start is None and screens:
            first = screens[0]
            xp = next((reward["xp"] for reward in self.rewards if reward["run"].get("screen") is first), Amount(None))
            if first.get("exp") and xp.value is not None:
                start = first["level"] - (1 if xp.value > first["exp"][0] else 0)
        end = (self.session.get("town_at_off") or {}).get("level") or (self.session.get("result_at_off") or {}).get("level")
        if end is None and screens:
            end = screens[-1]["level"]
        if end is None and (self.session.get("last_town_time") or 0) > (self.session.get("town_at_on_time") or 0):
            end = (self.session.get("last_town") or {}).get("level")
        return start, end

    def _cross_check(self, totals: dict) -> dict:
        start = self.session.get("town_at_on") or {}
        later_town = (self.session.get("last_town_time") or 0) > (self.session.get("town_at_on_time") or 0)
        end, source, end_time = {}, None, None
        if self.session.get("town_at_off"):
            end, source, end_time = dict(self.session["town_at_off"]), "town at OFF", self.session.get("off_read_time")
        elif later_town:
            end, source, end_time = dict(self.session["last_town"]), "last time in town", self.session.get("last_town_time")
        result = self.session.get("result_at_off") or {}
        if result.get("level"):
            end["level"] = result["level"]
            source = (source + " and result screen at OFF") if source else "result screen at OFF"
            end_time = self.session.get("off_read_time")
        if result.get("gold_total") and not self.session.get("town_at_off"):
            end["gold"] = result["gold_total"]
        rows = []

        def row(name, at_on, at_off, change, tracked, verdict):
            rows.append({"name": name, "on": at_on, "off": at_off, "change": change, "tracked": tracked, "verdict": verdict})

        start_level, end_level = self._levels()
        level_change = end["level"] - start["level"] if start.get("level") and end.get("level") else None
        tracked_levels = end_level - start_level if start_level is not None and end_level is not None else None
        row("Level", _or_unknown(start.get("level")), _or_unknown(end.get("level")),
            UNKNOWN if level_change is None else f"{level_change:+}",
            UNKNOWN if tracked_levels is None else f"{tracked_levels:+}", _verdict(level_change, tracked_levels))
        gems_change = end["gems"] - start["gems"] if start.get("gems") is not None and end.get("gems") is not None else None
        spent_gems = sum(amount.value or 0 for name, amount in totals["resources"] if name.startswith("Gems"))
        tracked_gems = totals["gems"].value - spent_gems if totals["gems"].value is not None else None
        row("Gems", _or_unknown(f"{start['gems']:,}" if start.get("gems") is not None else None),
            _or_unknown(f"{end['gems']:,}" if end.get("gems") is not None else None),
            UNKNOWN if gems_change is None else f"{gems_change:+,}",
            totals["gems"].text(sign=True) if tracked_gems is None else f"{tracked_gems:+,}",
            _verdict(gems_change, tracked_gems))
        start_gold, end_gold = digits.parse_amount(start.get("gold")), digits.parse_amount(end.get("gold"))
        spent_gold = sum(amount.value or 0 for name, amount in totals["resources"] if name.startswith("Gold"))
        tracked_gold = totals["gold"].value - spent_gold if totals["gold"].value is not None else None
        gold_change, tolerance = None, 0
        if start_gold and end_gold:
            gold_change = end_gold[0] - start_gold[0]
            for text, (_, exact) in ((start.get("gold"), start_gold), (end.get("gold"), end_gold)):
                if not exact:
                    lowest, highest = digits.amount_range(text)
                    tolerance += (highest - lowest + 1) // 2
        row("Gold", _or_unknown(start.get("gold")), _or_unknown(end.get("gold")),
            UNKNOWN if gold_change is None else (f"{gold_change:+,}" if tolerance == 0 else f"about {gold_change:+,}"),
            UNKNOWN if tracked_gold is None else f"{tracked_gold:+,}", _verdict(gold_change, tracked_gold, tolerance))
        energy = lambda reading: f"{reading['energy'][0]}/{reading['energy'][1]}" if reading.get("energy") else None
        row("Energy", _or_unknown(energy(start)), _or_unknown(energy(end)), "", "", "refills over time, for reference")
        return {"rows": rows, "on_time": self.session.get("town_at_on_time"), "off_source": source, "off_time": end_time}

    def _notes(self) -> list[str]:
        notes = []
        if not self.session.get("log_found"):
            notes.append("The game's log wasn't found: gold, gems and items come from the result screens only.")
        if any(UNKNOWN_ITEM in reward["items"]["other"] for reward in self.rewards):
            notes.append(f"{UNKNOWN_ITEM}: a drop the game's log counted, whose picture couldn't be captured.")
        if any(not reward["items"]["complete"] for reward in self.rewards):
            notes.append("Some result screens had more items than could be read, or an amount that couldn't be read: "
                         "the item list may be incomplete.")
        if any(amount.value is None for _, amount in self._resources(self.runs)):
            notes.append("Some costs couldn't be read in the game's windows: shown as Unknown.")
        return notes


# =======================
# HELPERS
# =======================

def _unknown_items(quantities: list[int]) -> Counter:
    return Counter({UNKNOWN_ITEM: sum(quantities)}) if quantities else Counter()


def _not_captured(drops: list[dict], logged: list[int]) -> list[int]:
    """The quantities of the log that no captured drop has: the items hidden below the ones read."""
    left, missing = list(drops), []
    for quantity in logged:
        slot = next((slot for slot in left if _may_be(slot, quantity)), None)
        if slot is None:
            missing.append(quantity)
        else:
            left.remove(slot)
    return missing


def _may_be(slot: dict, quantity: int) -> bool:
    if slot["amount"] is None:
        return True
    if slot["is_exact"]:
        return quantity == slot["amount"]
    lowest, highest = digits.amount_range(slot["amount_text"])
    return lowest <= quantity <= highest


def _or_unknown(value) -> str:
    return UNKNOWN if value in (None, "") else str(value)


def _verdict(change, tracked, tolerance: int = 0) -> str:
    if change is None or tracked is None:
        return "can't compare"
    difference = change - tracked
    return "matches" if abs(difference) <= tolerance else f"differs by {difference:+,} (gained or spent outside the runs)"


def drop_count_text(group: dict) -> str:
    """"x4", or "x4 or more" when one of its amounts couldn't be read."""
    if not group["unread"]:
        return f"x{group['count']:,}" if group["exact"] else f"about x{group['count']:,}"
    return f"amount {UNKNOWN}" if group["count"] == 0 else f"x{group['count']:,} or more"


def total_text(totals: dict, key: str) -> str:
    amount = totals[key]
    if amount.value is not None:
        return amount.text()
    read, readable, count = totals[f"{key}_read"]
    return f"{UNKNOWN} (read on {readable} of {count} runs: {read.text()})" if readable else UNKNOWN


def results_text(auto: dict) -> str:
    if not auto["wins"] and not auto["losses"]:
        return ""
    unread = auto["runs_done"] - auto["wins"] - auto["losses"]
    return f" ({auto['wins']} won, {auto['losses']} lost" + (f", {unread} not read)" if unread else ")")
