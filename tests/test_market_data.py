import importlib.util
import json
import os
import tempfile
import unittest
from unittest import mock


ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def load_module(name, relative):
    spec = importlib.util.spec_from_file_location(name, os.path.join(ROOT, relative))
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


build_craft = load_module("build_craft", "skills/wuxian-craft/build_craft.py")
sync_market = load_module("sync_market", "skills/wuxian-market/sync_market.py")
fetch_turnover = load_module("fetch_turnover", "skills/wuxian-craft/fetch_turnover.py")


def market(market_key, price, observed):
    return {
        "market": market_key,
        "observedCst": observed,
        "complete": True,
        "pages": 1,
        "pagesTotal": 1,
        "items": [{"id": 1, "name": "测试物品", "quality": 1, "price": price,
                   "qty": 10, "change": 1, "reference": price - 1,
                   "marketValue": price * 10, "turnoverRank": 90}],
    }


TABLES = {
    "items": {"1": {"name": "测试物品", "q": 1, "ilvl": 1, "sell": 10, "stack": 1}},
    "recipes": [{"id": 1, "name": "测试配方", "skill": 171, "spell": 0,
                 "products": [[1, 1]], "reagents": [[1, 1]], "trivial": [1, 2]}],
}


class ThreeMarketDataTests(unittest.TestCase):
    def test_build_keeps_each_market_fields_and_turnover_separate(self):
        markets = {
            "horde": market("forever.pvp.horde.cn", 100, "h"),
            "alliance": market("forever.pvp.alliance.cn", 200, "a"),
            "neutral": market("forever.pvp.neutral.cn", 300, "n"),
        }

        def turnovers(ah):
            return {1: {"amount": 1000}} if ah == "horde" else {}

        with mock.patch.object(build_craft, "load_turnover_cache", side_effect=turnovers), \
                mock.patch.object(build_craft, "VENDOR_SEED_IDS", [1]):
            data = build_craft.build(TABLES, markets, [171], 0.05)
        self.assertEqual(data["schemaVersion"], 2)
        self.assertEqual(data["markets"]["horde"]["items"]["1"]["p"], 100)
        self.assertEqual(data["markets"]["horde"]["items"]["1"]["tv"], 1000)
        self.assertEqual(data["markets"]["alliance"]["items"]["1"]["p"], 200)
        self.assertNotIn("tv", data["markets"]["alliance"]["items"]["1"])
        self.assertEqual(data["markets"]["neutral"]["items"]["1"]["p"], 300)
        self.assertNotIn("p", data["items"]["1"])
        self.assertEqual(data["markets"]["alliance"]["observedCst"], "a")

    def test_missing_market_stays_empty_and_legacy_json_only_maps_to_horde(self):
        legacy = market("forever.pvp.horde.cn", 100, "old")
        loaded = build_craft.load_market_files([os.path.join("tmp", "market.json")],
                                               opener=lambda path: legacy)
        self.assertEqual(set(loaded), {"horde"})
        with mock.patch.object(build_craft, "load_turnover_cache", return_value={}), \
                mock.patch.object(build_craft, "VENDOR_SEED_IDS", [1]):
            data = build_craft.build(TABLES, loaded, [171], 0.05)
        self.assertEqual(data["markets"]["horde"]["items"]["1"]["p"], 100)
        self.assertEqual(data["markets"]["alliance"]["items"], {})
        self.assertTrue(data["markets"]["alliance"]["missing"])

    def test_lua_writer_emits_market_buckets_without_cross_market_values(self):
        markets = {
            "horde": market("forever.pvp.horde.cn", 100, "h"),
            "alliance": market("forever.pvp.alliance.cn", 200, "a"),
            "neutral": market("forever.pvp.neutral.cn", 300, "n"),
        }
        with mock.patch.object(build_craft, "load_turnover_cache", return_value={}), \
                mock.patch.object(build_craft, "VENDOR_SEED_IDS", [1]):
            data = build_craft.build(TABLES, markets, [171], 0.05)
        with tempfile.TemporaryDirectory() as tmp:
            path, _ = build_craft.write_lua(data, tmp)
            with open(path, "r", encoding="utf-8") as f:
                text = f.read()
        self.assertIn("markets = {", text)
        self.assertIn('horde = {market="forever.pvp.horde.cn"', text)
        self.assertIn('alliance = {market="forever.pvp.alliance.cn"', text)
        self.assertNotIn("Auctionator", text)

    def test_each_market_has_independent_resume_cache_and_output(self):
        self.assertNotEqual(sync_market.cache_path_for("pages", "horde"),
                            sync_market.cache_path_for("pages", "alliance"))
        self.assertNotEqual(sync_market.output_path_for("out", "horde"),
                            sync_market.output_path_for("out", "neutral"))
        self.assertNotEqual(fetch_turnover.cache_path_for("cache", "horde"),
                            fetch_turnover.cache_path_for("cache", "alliance"))
        self.assertEqual(fetch_turnover.market_key("neutral"), "forever.pvp.neutral.cn")
        self.assertEqual(sync_market.market_key("alliance"), "forever.pvp.alliance.cn")


if __name__ == "__main__":
    unittest.main()
