"""The resolver, against a small made-up catalog. No network."""

import copy
import unittest

from t3k.http import T3kError
from tests.test_formats import example
from wizard.formats import REGISTRY, check_chain, check_descriptor
from wizard.resolver import AFTER_CAB, BEFORE_AMP, _boost, _gain_setting, is_good_match, match, resolve


def tone(id, title, gear, downloads=100, tags=(), models=("Model",), format=None):
    return {"id": id, "title": title, "gear": gear, "format": format or ("ir" if gear == "cab" else "nam"),
            "downloads_count": downloads, "makes": [], "tags": [{"name": tag} for tag in tags],
            "user": {"username": "someone"},
            "models": [{"id": id * 100 + i, "name": name} for i, name in enumerate(models)]}


CATALOG = [
    tone(1, "Peavey 5150", "amp", models=["Clean", "Crunch", "Lead gain 7", "Lead gain 7 boosted"]),
    tone(2, "Mesa Dual Rectifier", "amp", models=["Red high gain"]),
    tone(3, "Marshall JCM 800", "amp", models=["Gain 5"]),
    tone(4, "Ibanez Tube Screamer", "pedal"),
    tone(5, "Mesa 412 Vintage 30", "cab", models=["V30 room", "V30 SM57", "V30 R121"]),
    tone(6, "Marshall 4x12 Greenback", "cab"),
]


class FakeCatalog:
    """Finds every tone that shares a word with the query."""

    def __init__(self, tones):
        self.tones = tones
        self.requests = []

    def search(self, query, gear, limit):
        self.requests.append((query, gear))
        return {"data": [t for t in self.tones if t["gear"] == gear and match(query, " ".join([t["title"], *(item["name"] for item in t["tags"] + t["makes"])])) > 0]}

    def models(self, tone_id):
        self.requests.append(tone_id)
        return {"data": next(t["models"] for t in self.tones if t["id"] == tone_id)}


class FailingCatalog(FakeCatalog):
    def __init__(self, tones, after):
        super().__init__(tones)
        self.after = after

    def search(self, *args):
        if len(self.requests) >= self.after:
            raise T3kError("limit")
        return super().search(*args)


def picks(chain):
    return {block.get("role", "cab"): block["source"]["tone_id"] for block in chain["blocks"] if "source" in block}


class ResolverTests(unittest.TestCase):
    def setUp(self):
        self.tone = check_descriptor(example("karnivool.tone.json"))[0]
        self.first = self.tone["candidates"][0]

    def resolve(self, *tones):
        self.catalog = FakeCatalog(tones or CATALOG)
        chains, self.captures, self.warnings = resolve(self.tone, self.catalog)
        return chains

    def resolve_first(self, *tones):
        self.tone["candidates"] = [self.first]
        return self.resolve(*tones)[0]

    def test_three_full_chains(self):
        before = copy.deepcopy(self.tone)
        chains = self.resolve()
        self.assertEqual([picks(chain) for chain in chains], [
            {"drive": 4, "amp": 1, "cab": 5}, {"drive": 4, "amp": 2, "cab": 5}, {"amp": 3, "cab": 6}])
        self.assertEqual([block["type"] for block in chains[0]["blocks"]],
                         ["gate", "nam", "nam", "ir", "eq", "reverb"])
        self.assertEqual(chains[1]["name"], "Karnivool-inspired rhythm (modern tight)")
        self.assertEqual(chains[0]["why"], self.first["why"])
        self.assertEqual(chains[0]["blocks"][2]["source"], {
            "kind": "tone3000", "tone_id": 1, "model_id": 102, "title": "Peavey 5150",
            "model_name": "Lead gain 7", "creator": "someone"})
        for chain in chains:
            self.assertEqual(check_chain(chain), (chain, []))
        self.assertEqual(self.warnings, [])
        self.assertEqual(self.captures[102]["models"], [{"id": 102, "name": "Lead gain 7"}])
        self.assertEqual(self.tone, before)

    def test_nothing_is_requested_twice(self):
        self.resolve()
        self.assertEqual(len(self.catalog.requests), len(set(self.catalog.requests)))

    def test_every_effect_has_a_place(self):
        self.assertEqual(sorted(BEFORE_AMP + AFTER_CAB), sorted(REGISTRY["effects"]))

    def test_effects_are_put_in_order(self):
        self.first["effects"] = [{"type": name, "params": {}} for name in ["reverb", "eq", "comp", "gate"]]
        self.assertEqual([block["type"] for block in self.resolve_first()["blocks"]],
                         ["gate", "comp", "nam", "nam", "ir", "eq", "reverb"])

    def test_model_follows_gain(self):
        for gain, model in [("clean", 100), ("medium", 101), ("high", 102)]:
            with self.subTest(gain):
                self.first["amp"]["gain"] = gain
                self.assertEqual(self.resolve_first()["blocks"][2]["source"]["model_id"], model)

    def test_close_mic_is_preferred(self):
        self.assertEqual(self.resolve_first()["blocks"][3]["source"]["model_id"], 501)

    def test_later_searches_are_fallbacks(self):
        evh = tone(7, "EVH 5150", "amp")
        self.first["amp"]["search"] = ["Soldano SLO", "EVH 5150"]
        chain = self.resolve_first(evh, *CATALOG[3:])
        self.assertEqual(picks(chain)["amp"], 7)
        self.assertIn("The amp used here is: EVH 5150.", chain["why"])

    def test_title_beats_other_gear_in_the_recording(self):
        self.first["amp"]["search"] = ["Aguilar"]
        other = tone(7, "Darkglass Harmonic Booster", "amp", downloads=1000, tags=["Aguilar DB 751", "high gain"])
        real = tone(8, "Aguilar Tone Hammer 500", "amp", tags=["nam"])
        chain = self.resolve_first(other, real, *CATALOG[3:])
        self.assertEqual((picks(chain)["amp"], chain["why"]), (8, self.first["why"]))
        self.assertIn("used here is: Darkglass", self.resolve_first(other, *CATALOG[3:])["why"])

    def test_right_amp_named_only_in_makes(self):
        self.first["amp"]["search"] = ["Mesa Boogie Mark V"]
        right = tone(7, "JP lead tones", "amp", downloads=20000, tags=["high gain"])
        right["makes"] = [{"name": "Mesa Boogie Mark V"}]
        wrong = tone(8, "Mesa Boogie Mark IV", "amp", downloads=1000, tags=["high gain"])
        self.assertEqual(picks(self.resolve_first(wrong, right, *CATALOG[3:]))["amp"], 7)

    def test_long_request_is_shortened_in_the_name(self):
        self.tone["target"]["reference"] = "David Gilmour lead guitar tone with sustaining fuzz and analog delay"
        self.assertEqual(self.resolve_first()["name"], "David Gilmour lead guitar tone with... (faithful)")

    def test_popular_but_wrong_amp_loses(self):
        wrong = tone(7, "Peavey Classic 30", "amp", downloads=10**6)
        self.assertEqual(picks(self.resolve_first(wrong, *CATALOG))["amp"], 1)

    def test_no_pedal_before_a_boosted_amp(self):
        boosted = tone(7, "Peavey 5150", "amp", tags=["ts808-boost"])
        chain = self.resolve_first(boosted, *CATALOG[3:])
        self.assertEqual(picks(chain), {"amp": 7, "cab": 5})
        self.assertIn("captured with a boost", chain["why"])

    def test_unboosted_model_keeps_the_pedal(self):
        pack = tone(7, "Peavey 5150 boosted", "amp", models=["Lead SD-1", "Lead no boost"])
        chain = self.resolve_first(pack, *CATALOG[3:])
        self.assertEqual(chain["blocks"][2]["source"]["model_id"], 701)
        self.assertEqual(picks(chain)["drive"], 4)

    def test_missing_pedal(self):
        no_pedal = [t for t in CATALOG if t["gear"] != "pedal"]
        chain = self.resolve_first(*no_pedal)
        self.assertEqual((picks(chain), chain["why"]), ({"amp": 1, "cab": 5}, self.first["why"]))
        self.first["drive"]["optional"] = False
        self.assertIn("No Tube Screamer capture found", self.resolve_first(*no_pedal)["why"])

    def test_amp_found_only_with_its_cab(self):
        combo = tone(7, "Peavey 5150 full rig", "amp-cab")
        chain = self.resolve_first(combo, *CATALOG[1:])
        self.assertEqual(picks(chain), {"drive": 4, "amp": 7})
        self.assertIn("includes its cab", chain["why"])

    def test_no_cab_wanted(self):
        del self.first["cab"]
        self.assertEqual(picks(self.resolve_first(tone(7, "5150 + 4x12", "amp-cab"), *CATALOG)), {"drive": 4, "amp": 7})
        self.assertEqual(picks(self.resolve_first()), {"drive": 4, "amp": 1, "cab": 5})  # none has one: add a cab

    def test_substitutes_are_explained(self):
        self.first["amp"]["search"] = ["Unobtainium"]
        self.first["cab"]["search"] = ["Unobtainium 6x9"]
        high_gain = tone(7, "Some high gain amp", "amp")
        chain = self.resolve_first(high_gain, *CATALOG[3:])
        self.assertEqual(picks(chain), {"drive": 4, "amp": 7, "cab": 5})
        self.assertIn("No Unobtainium capture found", chain["why"])
        self.assertIn("No Unobtainium 6x9 cab found", chain["why"])

    def test_options_use_different_amps(self):
        self.tone["candidates"] = [self.first, copy.deepcopy(self.first)]
        other = tone(7, "EVH 5150", "amp", downloads=1)
        self.assertEqual([picks(chain)["amp"] for chain in self.resolve(other, *CATALOG)], [1, 7])
        chains = self.resolve(tone(8, "Some high gain amp", "amp"), *CATALOG)
        self.assertEqual([picks(chain)["amp"] for chain in chains], [1, 1])  # repeating beats an unrelated amp
        self.assertIn("Same amp", chains[1]["why"])

    def test_unusable_tones_are_skipped(self):
        empty = tone(7, "Peavey 5150", "amp", downloads=10**5, models=[])
        other_format = tone(8, "Peavey 5150", "amp", downloads=10**5, format="proteus")
        self.assertEqual(picks(self.resolve_first(empty, other_format, *CATALOG))["amp"], 1)

    def test_bass(self):
        self.tone["target"]["instrument"] = "bass"
        self.first["amp"]["search"] = ["Ampeg SVT"]
        rows = [tone(7, "Ampeg SVT", "amp", downloads=500), tone(8, "Ampeg SVT bass", "amp"), *CATALOG[3:]]
        self.assertEqual(picks(self.resolve_first(*rows))["amp"], 8)

    def test_finished_options_survive_a_failure(self):
        chains, _, warnings = resolve(self.tone, FailingCatalog(CATALOG, after=8))
        self.assertEqual((len(chains), warnings), (1, ["modern_tight: not finished. limit"]))

    def test_failure_before_the_first_option_is_raised(self):
        with self.assertRaises(T3kError):
            resolve(self.tone, FailingCatalog(CATALOG, after=0))

    def test_empty_catalog(self):
        self.assertEqual(self.resolve(tone(4, "Tube Screamer", "pedal")), [])
        self.assertEqual(len(self.warnings), 3)


class MatchTests(unittest.TestCase):
    def test_match(self):
        for query, text, expected in [
            ("Marshall JCM800", "marshall jcm 800", 1), ("JCM 900", "JCM900", 1), ("4x12 V30", "Mesa 412 Vintage 30", 1),
            ("Peavey 5150", "Peavey Classic 30", 1 / 3), ("Peavey 5150", "EVH 5150", 2 / 3), ("TS9", "Guitars 9", 0),
            ("4x12", "4x10", 0), ("!!", "anything", 0),
        ]:
            with self.subTest(f"{query} / {text}"):
                self.assertAlmostEqual(match(query, text), expected)

    def test_good_match(self):
        for query, text, expected in [
            ("Marshall Plexi", "Marshall JCM800", False), ("Orange Rockerverb", "Orange Tiny Terror", False),
            ("Mesa Boogie Dual Rectifier", "Mesa Boogie Mark V", False), ("Ampeg SVT", "Ampeg B15", False),
            ("Marshall 4x12", "Fender 4x12 Jensen", False), ("Marshall 4x12", "Marshall 4×12 G12M", True),
            ("JCM 900", "JCM 800", False), ("Fender Deluxe Reverb", "Fender Twin Reverb", False),
            ("Marshall JCM800 2203", "JCM800", True),
            ("Mesa Dual Rectifier", "Dual Rec", True), ("Rat 2", "ProCo RAT", True),
            ("Ibanez TS808 Tube Screamer", "TS808", True), ("Tube Screamer", "TS-9", True), ("!!", "anything", False),
        ]:
            with self.subTest(f"{query} / {text}"):
                self.assertEqual(is_good_match(query, text), expected)

    def test_boost(self):
        for text, expected in [("5150 + TS-808", True), ("Lead TS9", True), ("Lead SD-1", True), ("Lead", None),
                               ("5150 (no boost)", False), ("no TS9", False), ("Vox AC30 Top Boost", None),
                               ("Lead unboosted", False)]:
            with self.subTest(text):
                self.assertEqual(_boost(text), expected)

    def test_gain_setting(self):
        for text, expected in [("Gain 7", 0.7), ("G7", 0.7), ("gain 10%", 0.1), ("Gain 100", 1), ("G12M", None), ("High Gain 2", None),
                               ("Hi-Gain 3", None),
                               ("Gain 9 o'clock", 0.2), ("gain 3 o'clock", 0.8), ("Lead", None)]:
            with self.subTest(text):
                self.assertEqual(_gain_setting(text), expected)


if __name__ == "__main__":
    unittest.main()
