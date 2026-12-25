"""Turns a checked tone descriptor into playable chains by picking real TONE3000 captures. No AI involved.

`catalog` needs two methods, both returning {"data": [...]} like the TONE3000 API:
    search(query, gear, limit)   tones
    models(tone_id)              the captures inside one tone
"""

import math
import re
import textwrap
from dataclasses import dataclass

from t3k.http import T3kError

from .formats import check_chain

# Default signal order. Captures sit between comp and eq.
BEFORE_AMP = ["gate", "comp"]
AFTER_CAB = ["eq", "chorus", "delay", "reverb"]

SEARCH_LIMIT = 25  # one full page: the same single request as a shorter one
MAX_NAME = 40  # of the request, in a chain's name; the plugin's preset list is narrow
TONES_TO_TRY = 3  # when a tone turns out to hold no usable models

GAIN = {"clean": 0.1, "low": 0.3, "medium": 0.5, "medium-high": 0.7, "high": 0.9}
GAIN_WORDS = {"clean": 0.1, "edge": 0.3, "breakup": 0.3, "crunch": 0.5, "rhythm": 0.7, "lead": 0.8,
              "high gain": 0.9, "hi gain": 0.9, "highgain": 0.9, "metal": 0.9}
BOOST_WORDS = ["boost", "boosted", "tube screamer", "808", "od808", "sd1"]
# Sharing only one of these words doesn't make it the right gear. Add to them when that goes wrong.
COMMON_WORDS = {"reverb"}
BRANDS = {"ampeg", "blackstar", "bogner", "boogie", "boss", "darkglass", "diezel", "engl", "evh", "fender", "fractal",
          "friedman", "gallien", "hiwatt", "ibanez", "krueger", "laney", "marshall", "mesa", "mxr", "orange", "peavey",
          "proco", "randall", "roland", "soldano", "victory", "vox"}
FAR_MIC_WORDS = ["room", "rear", "back"]


@dataclass
class Pick:
    tone: dict
    model: dict
    boosted: bool  # an amp captured with a boost pedal in front
    substitute: bool  # none of the AI's searches worked, so this is only the right kind of gear

    @property
    def source(self):
        return {"kind": "tone3000", "tone_id": self.tone["id"], "model_id": self.model["id"],
                "title": self.tone.get("title") or "Untitled",
                "model_name": self.model.get("name") or "Unnamed",
                "creator": (self.tone.get("user") or {}).get("username") or "unknown"}


def resolve(descriptor, catalog):
    """Returns (chains, captures, warnings). An option without any usable amp is left out, with a warning.
    If TONE3000 fails halfway, the finished options are kept. `captures` has the TONE3000 data of each picked model,
    by model ID, for writing presets."""
    return _Resolver(descriptor["target"], catalog).run(descriptor["candidates"])


class _Resolver:
    def __init__(self, target, catalog):
        self.target = target
        self.bass = target["instrument"] == "bass"
        self.catalog = catalog
        self.captures = {}
        self.used_amps = set()  # tone IDs, so the options don't share an amp
        # Options often share a pedal or cab: ask once. Lives for one request only (API terms: no stored results).
        self.searches, self.model_lists = {}, {}

    def run(self, candidates):
        chains, warnings = [], []
        for candidate in candidates:
            try:
                chain = self.chain(candidate)
            except T3kError as error:
                if not chains:
                    raise
                warnings.append(f"{candidate['style']}: not finished. {error}")
                break  # the next option would fail too
            if chain is None:
                warnings.append(f"{candidate['style']}: no usable amp and cab found, option left out")
                continue
            chain, fixes = check_chain(chain)
            chains.append(chain)
            warnings += [f"{candidate['style']}: {fix}" for fix in fixes]
        return chains, self.captures, warnings

    def chain(self, candidate):
        amp, cab = self.amp_and_cab(candidate)
        if amp is None:
            return None
        notes = []
        if amp.tone["id"] in self.used_amps:
            notes.append("Same amp as an earlier option.")
        self.used_amps.add(amp.tone["id"])
        if amp.substitute:
            notes.append(f"No {candidate['amp']['search'][0]} capture found, so this uses the closest kind of amp.")
        elif not is_good_match(candidate["amp"]["search"][0], amp.tone.get("title") or ""):
            notes.append(f"The amp used here is: {amp.source['title']}.")  # `why` may promise the first choice
        if cab and cab.substitute and "cab" in candidate:
            notes.append(f"No {candidate['cab']['search'][0]} cab found, so this uses a common one.")
        if cab is None and "cab" in candidate:
            notes.append("The amp capture already includes its cab.")

        blocks = _effects(candidate, BEFORE_AMP)
        drive = self.drive(candidate, amp, notes)
        if drive:
            blocks.append(self.capture("nam", drive, role="drive"))
        blocks.append(self.capture("nam", amp, role="amp"))
        if cab:
            blocks.append(self.capture("ir", cab))
        blocks += _effects(candidate, AFTER_CAB)
        return {
            "schema_version": 1,
            "name": f"{textwrap.shorten(self.target['reference'], MAX_NAME, placeholder='...')} ({candidate['style'].replace('_', ' ')})",
            "why": " ".join([candidate["why"], *notes]),
            "instrument": self.target["instrument"],
            "blocks": blocks,
        }

    def capture(self, kind, pick, **extra):
        self.captures[pick.model["id"]] = {**pick.tone, "models": [pick.model]}  # the shape the plugin stores
        return {"type": kind, "enabled": True, **extra, "source": pick.source, "params": {}}  # check_chain adds params

    def amp_and_cab(self, candidate):
        """An amp plus a cab, or one capture of both (cab is None). The AI's preference goes first, unless
        only the other way finds the amp it asked for."""
        ways = [self.separate, self.combined] if "cab" in candidate else [self.combined, self.separate]
        second_best = (None, None)
        for way in ways:
            amp, cab = way(candidate)
            if amp and not amp.substitute:
                return amp, cab
            if second_best[0] is None:
                second_best = (amp, cab)
        return second_best

    def separate(self, candidate):
        amp = self.amp(candidate, "amp")
        if amp is None:
            return None, None
        searches = candidate.get("cab", {}).get("search", [])
        cab = self.find("cab", searches, "bass 8x10" if self.bass else "4x12 V30")
        return (amp, cab) if cab else (None, None)  # an amp without any cab is unusable

    def combined(self, candidate):
        return self.amp(candidate, "amp-cab"), None

    def amp(self, candidate, gear):
        wanted = candidate["amp"]
        kind = {"clean": "clean", "low": "crunch", "medium": "crunch"}.get(wanted["gain"], "high gain")
        last_resort = "bass amp" if self.bass else kind
        return self.find(gear, wanted["search"], last_resort, wanted["gain"])

    def drive(self, candidate, amp, notes):
        wanted = candidate.get("drive")
        if not wanted:
            return None
        if amp.boosted:
            notes.append("The amp was captured with a boost, so no extra pedal.")
            return None
        drive = self.find("pedal", wanted["search"])
        if drive is None and not wanted.get("optional"):
            notes.append(f"No {wanted['search'][0]} capture found, so there is no pedal.")
        return drive

    def find(self, gear, searches, last_resort=None, gain=None):
        """The best capture for the first search that has a good match. An amp used by an earlier option is
        only repeated when the AI's searches find no other; that still beats the last resort."""
        for queries, substitute in [(searches, False), ([last_resort] if last_resort else [], True)]:
            for query, skip in [(query, skip) for skip in (self.used_amps, set()) for query in queries]:
                tones = [tone for tone in self.search(query, gear) if tone["id"] not in skip
                         and (substitute or is_good_match(query, _about(tone)))]
                tones.sort(key=lambda tone: self.tone_score(tone, query, gain), reverse=True)
                for tone in tones[:TONES_TO_TRY]:
                    models = self.models(tone["id"])
                    if models:
                        model = max(models, key=lambda m: self.model_score(m, query, gear, gain))
                        return Pick(tone, model, _boosted(tone, model, models), substitute)
        return None

    def search(self, query, gear):
        key = (query.lower(), gear)
        if key not in self.searches:
            # A cab must be an impulse response; amps and pedals must be NAM. TONE3000 has other formats too.
            wanted = "ir" if gear == "cab" else "nam"
            tones = self.catalog.search(query, gear, SEARCH_LIMIT).get("data") or []
            self.searches[key] = [tone for tone in tones if tone.get("format") == wanted]
        return self.searches[key]

    def models(self, tone_id):
        if tone_id not in self.model_lists:
            self.model_lists[tone_id] = self.catalog.models(tone_id).get("data") or []
        return self.model_lists[tone_id]

    # Scores: the weights are first guesses, to be tuned with real results. Ties keep TONE3000's own order.

    def tone_score(self, tone, query, gain):
        about = _about(tone)
        popularity = min(math.log10((tone.get("downloads_count") or 0) + 1) / 5, 1)  # 100,000 downloads = 1
        # A bonus for the title, which says what it is. Makes and tags can also list other gear used in the recording.
        score = 3 * match(query, about) + match(query, tone.get("title") or "") + 0.5 * popularity
        if gain:
            score += _gain_fit(about, gain)
        if _mentions(about, ["bass"]) != self.bass:
            score -= 1
        return score

    def model_score(self, model, query, gear, gain):
        name = model.get("name") or ""
        score = match(query, name)
        if gain:
            score += 2 * _gain_fit(name, gain) - 0.5 * (_boost(name) is True)
        if gear == "cab":
            score += 0.3 * _mentions(name, ["sm57", "57"]) - 0.5 * _mentions(name, FAR_MIC_WORDS)
        return score


def match(query, text):
    """How much of the query the text mentions, 0 to 1. Words with a digit (5150, V30) count double,
    because they name the model. "JCM800" and "JCM 800" are the same."""
    words = _found(query, text)
    total = sum(_weight(word) for word, _ in words)
    return sum(_weight(word) for word, found in words if found) / total if total else 0


def is_good_match(query, text):
    """Is this the gear we searched for? Brands, common words, cab sizes and short numbers aren't enough by themselves."""
    words = _found(query, text)
    naming = [(word, found) for word, found in words
              if word not in BRANDS | COMMON_WORDS and not re.fullmatch(r"\d{1,2}|\dx\d\d", word)]
    if not naming:  # e.g. "Marshall 4x12": then all of it has to be there
        return bool(words) and all(found for _, found in words)
    numbers = [found for word, found in naming if _weight(word) == 2]
    share = sum(found for _, found in naming) / len(naming)
    return any(numbers) or (share > 0.5 if numbers else share >= 0.5)


def _found(query, text):
    wanted, known = _words(query), _words(text)
    known = {*known, *_pairs(known)}
    return [(word, word in known or any(pair in known for pair in _pairs(wanted[max(i - 1, 0):i + 2])))
            for i, word in enumerate(wanted)]


def _weight(word):
    return 2 if any(c.isdigit() for c in word) else 1


def _words(text):
    """Lowercase words, with common spellings of the same gear made equal."""
    text = re.sub(r"vintage[\s_-]*30\b", "v30", text.lower())
    text = re.sub(r"(?<![a-z0-9])([1248])\s?[x×]?\s?(10|12|15)(?![a-z0-9])", r"\1x\2", text)  # 412, 4 x 12
    text = re.sub(r"(?<![a-z0-9])(sd|od)[\s_-](1|808)(?![a-z0-9])", r"\1\2", text)
    text = re.sub(r"(?<![a-z0-9])ts[\s_-]?(9|808)(?![a-z0-9])", r"ts\1 tube screamer", text)
    text = text.replace("tubescreamer", "tube screamer")
    return re.findall(r"[a-z0-9]+", text)


def _pairs(words):
    return [a + b for a, b in zip(words, words[1:])]


def _mentions(text, phrases):
    words = f" {' '.join(_words(text))} "
    return any(f" {phrase} " in words for phrase in phrases)


def _about(tone):
    named = [*(tone.get("makes") or []), *(tone.get("tags") or [])]
    return " | ".join([tone.get("title") or "", *(item.get("name") or "" for item in named)])


def _gain_fit(text, gain):
    """1 = the gain asked for, lower = further off. Reads words ("crunch") and settings ("gain 7", "G7")."""
    levels = [level for word, level in GAIN_WORDS.items() if _mentions(text, [word])]
    setting = _gain_setting(text)
    if setting is not None:
        levels.append(setting)
    if not levels:
        return 0.6  # says nothing: better than clearly wrong, worse than clearly right
    return 1 - abs(sum(levels) / len(levels) - GAIN[gain])


def _gain_setting(text):
    """A knob position as 0 to 1: "gain 7", "gain 70%", "gain 3 o'clock". None if there isn't one."""
    text = re.sub(r"hi(gh)?[\s_-]*gain", " ", text.lower())  # "High Gain 2" is the second capture, not a setting
    found = re.search(r"(?<![a-z])(gain|g)[\s_:=-]*(\d+(?:\.\d+)?)\s*(%|o.?clock)?", text)
    if not found:
        return None
    word, value, unit = found[1], float(found[2]), found[3]
    if unit and unit != "%":  # knobs turn from 7 o'clock (0) over noon to 5 o'clock (10)
        value = (value + 12 if value <= 5 else value) - 7
    elif unit == "%" or (word == "gain" and value > 10):  # "G12" is a speaker, not a setting
        value /= 10
    return value / 10 if 0 <= value <= 10 else None


def _boost(text):
    """True = says it's boosted, False = says it isn't ("no boost"), None = doesn't say."""
    words = f" {' '.join(_words(text))} ".replace(" top boost ", " ")  # a channel on Vox amps, not a pedal
    rest = re.sub(r" (no|non|not|without) (ts\d+ )?(tube screamer|\w+)(?= )", "", words)
    if _mentions(rest, BOOST_WORDS):
        return True
    return False if _mentions(words, [*BOOST_WORDS, "unboosted"]) else None


def _boosted(tone, model, models):
    said = _boost(model.get("name") or "")
    if said is not None:
        return said
    if any(_boost(m.get("name") or "") for m in models):
        return False  # the pack names its boosted models, and this isn't one
    return _boost(_about(tone)) is True


def _effects(candidate, order):
    chosen = [effect for effect in candidate["effects"] if effect["type"] in order]
    chosen.sort(key=lambda effect: order.index(effect["type"]))
    return [{"type": effect["type"], "enabled": True, "params": effect["params"]} for effect in chosen]
