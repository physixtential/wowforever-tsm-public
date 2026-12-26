"""python -m unittest discover tests"""

import csv
import gzip
import io
import json
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
import market  # noqa: E402

T0 = 1_797_000_000  # a Friday, 11 December 2026
H = 3600


def realm_row(name, recent, low=None, value=None):
    return {
        "name": name,
        "marketValue": str(value or recent),
        "minBuyout": str(low if low is not None else recent),
        "recent": str(recent),
        "historical": str(recent),
    }


def region_row(name, sale, rate=0.5, sold=20):
    return {
        "name": name,
        "marketValue": str(sale),
        "avgSalePrice": str(sale),
        "saleRate": str(rate),
        "soldPerDay": str(sold),
    }


def baskets(**over):
    b = {
        "kits": {"melee": {"label": "Melee", "items": [1, 2]}},
        "panels": {"flasks": {"label": "Flasks", "items": [1]}},
        "recipes": {"about": "", "list": [{"item": 1, "from": [[2, 3]], "prof": "Alchemy"}]},
    }
    b.update(over)
    return b


def snapshots(series, step=6 * H):
    """{id: [prices]} -> [(epoch, rows)]"""
    n = len(next(iter(series.values())))
    return [
        (T0 + k * step, {i: realm_row(f"Item {i}", s[k]) for i, s in series.items() if s[k] is not None})
        for k in range(n)
    ]


class Pieces(unittest.TestCase):
    def test_blank_and_zero_are_no_price(self):
        self.assertIsNone(market.number(""))
        self.assertIsNone(market.number("0"))
        self.assertIsNone(market.number(None))
        self.assertEqual(market.number("12.5"), 12.5)

    def test_price_falls_back_to_the_lowest_buyout(self):
        self.assertEqual(market.price({"recent": "0", "minBuyout": "70"}), 70)
        self.assertEqual(market.price({"recent": "60", "minBuyout": "70"}), 60)
        self.assertIsNone(market.price(None))

    def test_joke_listing_is_dropped_but_a_real_spike_stays(self):
        self.assertEqual(market.clean([100, 110, 900, 105]), [100, 110, 900, 105])
        self.assertEqual(market.clean([100, 110, 10_000_000, 105]), [100, 110, None, 105])

    def test_rank_needs_enough_past(self):
        self.assertIsNone(market.rank([1] * 14, 2))
        self.assertEqual(market.rank(list(range(1, 21)), 11), 0.5)
        self.assertEqual(market.rank([5] * 20, 1), 0)

    def test_nearest_snapshot(self):
        times = [0, 6 * H, 12 * H]
        self.assertEqual(market.nearest(times, 7 * H), 1)
        self.assertIsNone(market.nearest(times, 30 * H))
        self.assertIsNone(market.nearest([], 0))

    def test_change(self):
        times = [T0 + k * 6 * H for k in range(9)]
        series = [100] * 8 + [150]
        self.assertAlmostEqual(market.change(times, series, 24 * H), 0.5)
        self.assertIsNone(market.change(times, series, 30 * 24 * H))


class Findings(unittest.TestCase):
    def test_a_spike_that_falls_back_shows_up_in_the_rule(self):
        # Flat for ten days, then a day at triple the price in every sixth day.
        s = [100 + (k % 3) for k in range(120)]
        for k in range(44, 120, 24):
            for j in range(k, min(k + 4, 120)):
                s[j] = 300
        times = [T0 + k * 6 * H for k in range(120)]
        rule = market.check_rule(times, {1: s})
        self.assertLess(rule["high"]["median"], -0.6)
        self.assertGreater(rule["high"]["down"], 0.9)

    def test_weekend_dip_is_found_and_agrees_every_week(self):
        times = [T0 + k * 6 * H for k in range(4 * 28)]
        import datetime as d

        dip = [90 if d.datetime.fromtimestamp(t, market.WEEK_ZONE).weekday() == 5 else 100 for t in times]
        week = {w["day"]: w for w in market.week_rhythm(times, {1: dip})}
        self.assertLess(week[5]["mean"], -0.06)
        self.assertEqual(week[5]["agree"], week[5]["weeks"])
        self.assertGreater(week[1]["mean"], 0)

    def test_flip_needs_a_real_discount_and_real_sales(self):
        hist = {1: [1000] * 20, 2: [1000] * 20, 3: [1000] * 20}
        realm = {i: realm_row("x", 1000, low=500) for i in (1, 2, 3)}
        region = {1: region_row("x", 1000), 2: region_row("x", 1000, sold=1), 3: region_row("x", 550)}
        found = market.find_flips(realm, region, hist)
        self.assertEqual([f["id"] for f in found], [1])  # 2 hardly sells, 3 is not worth 1000
        self.assertEqual(found[0]["profit"], 450)  # 950 after the cut, less 500

    def test_craft_margin(self):
        rows = market.craft_margins([{"item": 1, "from": [[2, 3]], "prof": "Alchemy"}], {1: 1000, 2: 100})
        self.assertEqual((rows[0]["cost"], rows[0]["margin"]), (300, 650))
        self.assertEqual(market.craft_margins([{"item": 1, "from": [[9, 1]], "prof": "x"}], {1: 5}), [])


class Whole(unittest.TestCase):
    def test_kit_carries_a_missing_price_over(self):
        realm = snapshots({1: [100] * 5 + [None] + [100] * 14, 2: [10] * 20})
        m, _ = market.build(realm, [(T0, {1: region_row("a", 100), 2: region_row("b", 10)})], baskets())
        self.assertEqual(m["kits"][0]["p"], [110] * 20)

    def test_kit_has_no_cost_before_every_item_was_seen(self):
        realm = snapshots({1: [None, None] + [100] * 18, 2: [10] * 20})
        m, _ = market.build(realm, [], baskets())
        self.assertEqual(m["kits"][0]["p"][:3], [None, None, 110])

    def test_files_from_a_folder(self):
        with tempfile.TemporaryDirectory() as tmp:
            data, out = Path(tmp) / "data", Path(tmp) / "out"
            for folder, row in (
                ("realm/normal-alliance", realm_row("Thing", 500)),
                ("region/us", region_row("Thing", 480)),
            ):
                (data / folder).mkdir(parents=True)
                for k in range(3):
                    buf = io.StringIO()
                    w = csv.DictWriter(buf, ["itemId", *row])
                    w.writeheader()
                    w.writerow({"itemId": 13510, **row})
                    (data / folder / f"{T0 + k * 6 * H}.csv.gz").write_bytes(gzip.compress(buf.getvalue().encode()))
                (data / folder / f"{T0 + 9 * 6 * H}.csv.gz").write_bytes(b"not gzip")  # skipped, not fatal
            market.main(data, out)
            m = json.loads((out / "market.json").read_text())
            self.assertEqual((m["updated"], len(m["times"])), (T0 + 2 * 6 * H, 3))
            self.assertEqual(json.loads((out / "all.json").read_text()), [[13510, "Thing", 500, 500, 0.5, 20.0]])

    def test_every_basket_item_is_in_one_panel_and_known(self):
        b = json.loads((ROOT / "baskets.json").read_text(encoding="utf-8"))
        ids = [i for p in b["panels"].values() for i in p["items"]]
        self.assertEqual(len(ids), len(set(ids)))
        for kit in b["kits"].values():
            self.assertTrue(set(kit["items"]) <= set(ids), kit["label"])


if __name__ == "__main__":
    unittest.main()
