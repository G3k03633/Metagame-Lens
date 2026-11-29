"""Archetype classifier for MTGOFormatData rule files (github.com/Jiliac/MTGOFormatData).

Follows the rule format used by MTGOArchetypeParser: an archetype matches when all of its
conditions hold; a matching variant replaces the name; decks that match nothing fall back to
the generic archetype whose common cards they share most, prefixed with the deck's colors.
"""
import json, re
from pathlib import Path

COLOR_NAMES = {
    "W": "Mono White", "U": "Mono Blue", "B": "Mono Black", "R": "Mono Red", "G": "Mono Green", "": "Colorless",
    "WU": "Azorius", "UB": "Dimir", "BR": "Rakdos", "RG": "Gruul", "WG": "Selesnya",
    "WB": "Orzhov", "UR": "Izzet", "BG": "Golgari", "WR": "Boros", "UG": "Simic",
    "WUB": "Esper", "UBR": "Grixis", "BRG": "Jund", "WRG": "Naya", "WUG": "Bant",
    "WBG": "Abzan", "WUR": "Jeskai", "UBG": "Sultai", "WBR": "Mardu", "URG": "Temur",
    "WUBR": "4c", "UBRG": "4c", "WBRG": "4c", "WURG": "4c", "WUBG": "4c", "WUBRG": "5c",
}
WUBRG = "WUBRG"


def load_json(path):
    # Some rule files carry trailing commas, which strict JSON rejects.
    return json.loads(re.sub(r",(\s*[\]}])", r"\1", Path(path).read_text(encoding="utf-8")))


def _names(cards):
    return {c["CardName"] for c in cards}


CANON = {k.lower(): k for k in [
    "InMainboard", "InSideboard", "InMainOrSideboard", "OneOrMoreInMainboard", "OneOrMoreInSideboard",
    "OneOrMoreInMainOrSideboard", "TwoOrMoreInMainboard", "TwoOrMoreInSideboard", "TwoOrMoreInMainOrSideboard",
    "DoesNotContain", "DoesNotContainMainboard", "DoesNotContainSideboard"]}  # rule files vary in capitalisation


def _check(cond, main, side):
    cards = cond["Cards"]
    t = CANON.get(cond["Type"].lower(), cond["Type"])
    both = main | side
    if t == "InMainboard": return all(c in main for c in cards)
    if t == "InSideboard": return all(c in side for c in cards)
    if t == "InMainOrSideboard": return all(c in both for c in cards)
    if t == "OneOrMoreInMainboard": return any(c in main for c in cards)
    if t == "OneOrMoreInSideboard": return any(c in side for c in cards)
    if t == "OneOrMoreInMainOrSideboard": return any(c in both for c in cards)
    if t == "TwoOrMoreInMainboard": return sum(c in main for c in cards) >= 2
    if t == "TwoOrMoreInSideboard": return sum(c in side for c in cards) >= 2
    if t == "TwoOrMoreInMainOrSideboard": return sum(c in both for c in cards) >= 2
    if t == "DoesNotContain": return not any(c in both for c in cards)
    if t == "DoesNotContainMainboard": return not any(c in main for c in cards)
    if t == "DoesNotContainSideboard": return not any(c in side for c in cards)
    raise ValueError(f"Unknown condition type: {t}")


def _pretty(name):
    # "DomainZoo" -> "Domain Zoo", keeps runs like "UR" or "8Cast" readable.
    return re.sub(r"(?<=[a-z])(?=[A-Z0-9])|(?<=[0-9])(?=[A-Z][a-z])", " ", name)


class Classifier:
    def __init__(self, format_dir):
        fd = Path(format_dir)
        self.archetypes = [load_json(p) for p in sorted((fd / "Archetypes").glob("*.json"))]
        self.fallbacks = [load_json(p) for p in sorted((fd / "Fallbacks").glob("*.json"))]
        colors = load_json(fd.parent / "card_colors.json")
        over = load_json(fd / "color_overrides.json") or {}
        self.land_colors = {c["Name"]: c["Color"] for c in colors.get("Lands", [])}
        self.card_colors = {c["Name"]: c["Color"] for c in colors.get("NonLands", [])}
        for c in over.get("Lands") or []: self.land_colors[c["Name"]] = c["Color"]
        for c in over.get("NonLands") or []: self.card_colors[c["Name"]] = c["Color"]

    def colors(self, main, side):
        found = set()
        for c in main | side:
            found |= set(self.card_colors.get(c, ""))
        if not found:  # all-colorless spells: use what the lands make
            for c in main:
                found |= set(self.land_colors.get(c, ""))
        return "".join(x for x in WUBRG if x in found)

    def classify(self, deck):
        main, side = _names(deck.get("Mainboard") or []), _names(deck.get("Sideboard") or [])
        col = self.colors(main, side)
        hits = [a for a in self.archetypes if all(_check(c, main, side) for c in a.get("Conditions", []))]
        if hits:
            a = max(hits, key=lambda a: len(a.get("Conditions", [])))
            pick = a
            for v in a.get("Variants") or []:
                if all(_check(c, main, side) for c in v.get("Conditions", [])):
                    pick = v
                    break
            name = _pretty(pick["Name"])
            if pick.get("IncludeColorInName"):
                name = f"{COLOR_NAMES.get(col, col)} {name}"
            return {"archetype": name, "colors": col, "matched": "rule", "conflicts": len(hits) - 1}
        best, score = None, 0
        for f in self.fallbacks:
            common = f.get("CommonCards", [])
            s = sum(c in main for c in common) / max(1, len(common))
            if s > score:
                best, score = f, s
        if best and score >= 0.1:
            return {"archetype": f"{COLOR_NAMES.get(col, col)} {_pretty(best['Name'])}", "colors": col, "matched": "fallback", "conflicts": 0}
        # No rule or fallback fits: group by colors so these decks still read as something.
        return {"archetype": f"{COLOR_NAMES.get(col, col)} (unclassified)", "colors": col, "matched": "none", "conflicts": 0}
