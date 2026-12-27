"""The shopping line and the detailed notes. Items, matches and answers here are invented."""
import json
import re
import tempfile
import threading
import time
import unittest
from pathlib import Path
from unittest.mock import patch

from run import Studio
from studio import lol, notes, shop, sim, tracker


def state(gold, bag=(), **changes):
    items = [dict(id=int(i), slot=n, count=1) for n, i in enumerate(bag)]
    return dict(dict(gold=gold, items=items, map=11, dead=False, shop_when_dead=False), **changes)


def names(result):
    return [(row["name"], row["cost"]) for row in result["buy"]]


class ShopTest(unittest.TestCase):
    def trip(self, *args, goals=("906", "907"), **changes):
        return shop.trip(shop.DEMO, state(*args, **changes), goals, "en")

    def test_finished_item_uses_the_parts_in_the_bag(self):
        result = self.trip(1550, ("903", "902"))
        self.assertEqual((names(result), result["left"], result["next"]["name"]), ([("Starlight Staff", 1550)], 0, "Nightwatch Cloak"))

    def test_parts_first_when_the_item_is_too_expensive(self):
        result = self.trip(1000)
        self.assertEqual((names(result), result["left"], result["next"]["lack"]), ([("Glimmer Wand", 850)], 150, 1800))

    def test_order_of_the_player_is_kept(self):
        """Enough gold for the second goal, but the player wants the first one first."""
        result = self.trip(2650)
        self.assertEqual(result["next"]["name"], "Starlight Staff")
        self.assertTrue(all(row["part"] for row in result["buy"]))

    def test_gold_is_never_overspent(self):
        for gold in range(0, 6000, 130):
            for bag in ((), ("901",), ("902", "902"), ("903", "904", "902")):
                result = self.trip(gold, bag, goals=shop.DEMO_GOALS)
                self.assertEqual(sum(row["cost"] for row in result["buy"]) + result["left"], gold)
                self.assertGreaterEqual(result["left"], 0)

    def test_full_bag(self):
        full = ("901",) * 6
        self.assertEqual(self.trip(5000, full)["buy"], [])
        self.assertTrue(self.trip(5000, full)["next"]["full"])
        self.assertEqual(names(self.trip(1550, ("901",) * 4 + ("903", "902"))), [("Starlight Staff", 1550)])

    def test_owned_goals_are_done(self):
        self.assertTrue(self.trip(100, ("906", "907"))["done"])

    def test_upgraded_items_count_as_the_original(self):
        items = dict(shop.DEMO, **{"908": dict(shop.DEMO["906"], en="Starlight Staff II", maps=[], was="906")})
        self.assertTrue(shop.trip(items, state(100, ("908",)), ["906"], "en")["done"])

    def test_unknown_modes_stay_silent(self):
        self.assertIsNone(self.trip(1000, map=30))
        self.assertIsNone(self.trip(1000, ("773031",)))
        self.assertIsNone(shop.trip({}, state(1000), ["906"], "en"))

    def test_shop_that_opens_while_dead(self):
        self.assertEqual(self.trip(1, shop_when_dead=True)["when"], "dead_only")
        self.assertEqual(self.trip(1, shop_when_dead=True, dead=True)["when"], "now")

    def test_price_table_is_downloaded_once_asked(self):
        def item(name, total, base=None, parts=(), **more):
            return dict(name=name, gold=dict(total=total, base=base or total, purchasable=True), maps={"11": True, "12": False}, tags=[],
                        **{"from": list(parts)}, **more)
        table = dict(data={"1111": item("Part", 400, into=["2222"]), "2222": item("<b>Whole</b>", 1500, 1100, ["1111"]),
                           "2223": dict(item("Grown", 1500), inStore=False, specialRecipe=2222), "222222": item("Copy", 1)})
        pages = {"/api/versions.json": ["99.1.1"], "/cdn/99.1.1/data/zh_CN/item.json": table, "/cdn/99.1.1/data/en_US/item.json": table}
        with tempfile.TemporaryDirectory() as folder, patch.object(shop, "_json", side_effect=pages.__getitem__) as web:
            app = Studio(Path(folder))
            self.assertEqual(app.api("items", {})["version"], None)
            web.assert_not_called()
            got = app.api("items-get", {})
            self.assertEqual(got["goals"], {"11": [dict(id="2222", name="Whole", cost=1500)], "12": []})
            self.assertEqual(shop.Catalog(folder).items["2223"]["was"], "2222")
            web.side_effect = OSError
            with self.assertRaises(ValueError):
                app.catalog.download()
            self.assertEqual(app.catalog.version, "99.1.1")


class NotesTest(unittest.TestCase):
    def play(self, steps=sim.LENGTH):
        coach = tracker.Tracker()
        for step in range(steps):
            coach.feed(lol.parse(sim.snapshot(step)))
        return coach

    def test_moments(self):
        book = self.play().notes
        self.assertEqual([(n["clock"], n["why"]) for n in book.items][:3], [("06:52", "level"), ("08:33", "death"), ("12:50", "objective")])
        self.assertEqual(book.items[-1]["why"], "end")
        self.assertEqual([d["gold"] for d in book.deaths], [1240, 3420, 410])

    def test_both_languages_and_no_names(self):
        coach = self.play()
        for lang in ("zh", "en"):
            for note in notes.fresh(coach, lang)["notes"]:
                self.assertGreaterEqual(len(note["parts"]), 3)
                text = json.dumps(note, ensure_ascii=False)
                for private in (sim.ME, sim.TAG, *sim.ALLIES, *sim.ENEMIES):
                    self.assertNotIn(private, text)
                if lang == "en":
                    self.assertIsNone(re.search("[\u3400-\u9fff]", text))

    def test_only_new_notes_are_sent(self):
        coach = self.play()
        everything = notes.fresh(coach, "en")
        self.assertEqual(notes.fresh(coach, "en", everything["match"], everything["rev"])["notes"], [])
        self.assertEqual(len(notes.fresh(coach, "en", "another match", everything["rev"])["notes"]), len(everything["notes"]))

    def test_a_new_match_starts_a_new_book(self):
        coach = self.play()
        first = coach.match
        coach.feed(lol.parse(sim.snapshot(0)))
        self.assertNotEqual(coach.match, first)
        self.assertEqual(coach.notes.items, [])

    def test_local_model_adds_its_part_without_blocking(self):
        app, release = Studio(Path(tempfile.gettempdir()) / "none", model="tiny"), threading.Event()
        answer = dict(situation="You lead by 5 kills. Their flash is down.", fight="Wait for allies, or hold the tower.", gold=7)

        def model(*args, **options):
            release.wait(5)
            return dict(message=dict(content=json.dumps(answer)))

        ask = lambda **more: app.api("live", dict(mode="demo", step=30, lang="en", **more))
        with patch.object(notes.links, "local", side_effect=model) as local:
            self.assertEqual(ask(deep=False)["book"]["notes"][-1]["ai"], [])
            local.assert_not_called()
            first = ask(deep=True)["book"]
            self.assertEqual(first["notes"][-1]["ai"], [])
            ask(deep=True)
            release.set()
            for _ in range(100):
                later = ask(deep=True, match=first["match"], since=first["rev"])["book"]["notes"]
                if later:
                    break
                time.sleep(.02)
            self.assertEqual(local.call_count, 1)
        self.assertEqual([p["lines"] for p in later[0]["ai"]], [["You lead by 5 kills."], ["Wait for allies, or hold the tower."]])

    def test_notes_can_be_switched_off(self):
        self.assertNotIn("book", Studio(Path("none")).api("live", dict(mode="demo", step=60, notes=False)))


if __name__ == "__main__":
    unittest.main()
