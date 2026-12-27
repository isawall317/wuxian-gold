import io
import math
import os
import unittest

try:
    from lupa import LuaRuntime
except ImportError:  # pragma: no cover - documented local test dependency
    LuaRuntime = None

from test_auction_house_separation import STUBS


ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
MAIN_PATH = os.path.join(ROOT, "AddOns", "WuxianCraft", "WuxianCraft.lua")
INVENTORY_PATH = os.path.join(ROOT, "AddOns", "WuxianCraft", "Inventory.lua")
DATA_PATH = os.path.join(ROOT, "AddOns", "WuxianCraft", "WuxianCraft_Data.lua")
TOC_PATH = os.path.join(ROOT, "AddOns", "WuxianCraft", "WuxianCraft.toc")


def recipe(index, item, reags, out=1, prods=None, skill=171, prof="炼金术"):
    return {
        "item": item,
        "name": "物品%d" % item,
        "recipe": "配方%d" % index,
        "q": 1,
        "sk": skill,
        "prof": prof,
        "sp": 0,
        "y": 1,
        "g": 2,
        "out": out,
        "spec": "",
        "reags": [list(pair) for pair in reags],
        "prods": [list(pair) for pair in (prods or [(item, out)])],
    }


def data_with(rows, horde, alliance=None, neutral=None):
    item_ids = set()
    for row in rows:
        item_ids.add(row["item"])
        item_ids.update(pair[0] for pair in row["reags"])
        item_ids.update(pair[0] for pair in row["prods"])
    for market in (horde, alliance or {}, neutral or {}):
        item_ids.update(market)
    return {
        "schemaVersion": 2,
        "generatedCst": "test",
        "feeRate": 0.05,
        "items": {item_id: {"name": "物品%d" % item_id, "q": 1, "ilvl": 1}
                  for item_id in sorted(item_ids)},
        "rows": rows,
        "markets": {
            "horde": {"market": "forever.pvp.horde.cn", "observedCst": "h", "items": horde},
            "alliance": {"market": "forever.pvp.alliance.cn", "observedCst": "a", "items": alliance or {}},
            "neutral": {"market": "forever.pvp.neutral.cn", "observedCst": "n", "items": neutral or {}},
        },
        "vendors": {},
    }


def to_lua(lua, value):
    if isinstance(value, dict):
        result = lua.table()
        for key, item in value.items():
            result[key] = to_lua(lua, item)
        return result
    if isinstance(value, (list, tuple)):
        result = lua.table()
        for index, item in enumerate(value, 1):
            result[index] = to_lua(lua, item)
        return result
    return value


@unittest.skipIf(LuaRuntime is None, "install lupa to execute the Lua regression suite")
class IndustryMetricsTests(unittest.TestCase):
    def load(self, data, inventory=False):
        self.lua = LuaRuntime(unpack_returned_tuples=True)
        self.lua.execute(STUBS)
        self.lua.globals().WuxianCraftData = to_lua(self.lua, data)
        self.lua.globals().WuxianCraftDB = self.lua.table()
        with io.open(MAIN_PATH, "r", encoding="utf-8") as handle:
            self.lua.execute(handle.read(), "WuxianCraft", self.lua.table())
        self.ns = self.lua.globals().WoWBridgeNS["WuxianCraft"]
        if inventory:
            with io.open(INVENTORY_PATH, "r", encoding="utf-8") as handle:
                self.lua.execute(handle.read(), "WuxianCraft", self.ns)
        self.data = data
        return self.ns

    def chain(self, ah="horde"):
        return self.ns.GetChain(self.ns.GetPriceMap(ah), ah)

    def item(self, item_id, ah="horde"):
        return self.ns.Chain.Get(self.chain(ah), item_id)

    def recipe_metric(self, index, ah="horde"):
        chain = self.chain(ah)
        return self.ns.Chain.EvaluateRecipe(chain, self.data_rows[index], self.ns.GetPriceMap(ah))

    def test_buy_craft_minimum_reason_and_recipe_costs(self):
        data = data_with([
            recipe(1, 2, [(1, 1)]),
            recipe(2, 3, [(2, 2)]),
        ], {
            1: {"p": 100, "qty": 10},
            2: {"p": 50, "qty": 5},
            3: {"p": 1000, "qty": 3},
        })
        self.load(data)
        self.data_rows = self.lua.globals().WuxianCraftData["rows"]

        intermediate = self.item(2)
        self.assertEqual(intermediate["direct"], 50)
        self.assertEqual(intermediate["pure"], 100)
        self.assertEqual(intermediate["best"], 50)
        self.assertEqual(intermediate["choice"], "buy")
        self.assertEqual(intermediate["reasonCode"], "buy_cheaper")
        product = self.item(3)
        self.assertEqual(product["pure"], 200)
        self.assertEqual(product["best"], 200)
        self.assertEqual(product["choice"], "craft")
        self.assertEqual(product["reasonCode"], "craft_cheaper")

        metric = self.recipe_metric(2)
        self.assertEqual(metric["oneLayerCost"], 100)
        self.assertEqual(metric["fullChainCost"], 200)
        self.assertEqual(metric["bestAcquisitionCost"], 100)
        self.assertEqual(metric["deltaFullVsOne"], 100)
        self.assertEqual(metric["deltaBestVsOne"], 0)
        self.assertIn("买上游", metric["advice"])
        self.assertEqual(metric["conservativeNet"], 1000 * 0.95 * 0.95)

    def test_sale_fee_is_charged_once_and_next_price_reuses_conservative_logic(self):
        data = data_with([
            recipe(1, 2, [(1, 1)]),
            recipe(2, 3, [(2, 1)]),
        ], {
            1: {"p": 100, "qty": 10},
            2: {"p": 500, "p2": 490, "qty": 5},
            3: {"p": 1000, "p2": 990, "qty": 3},
        })
        # BuildPriceMap owns p2, so put trusted observed values in the selected house live bucket.
        self.load(data)
        self.ns.RecordLive(2, 500, 5, 490, "horde")
        self.ns.RecordLive(3, 1000, 3, 990, "horde")
        self.data_rows = self.lua.globals().WuxianCraftData["rows"]

        self.assertEqual(self.item(2)["pure"], 100)
        self.assertEqual(self.item(3)["pure"], 100)
        metric = self.recipe_metric(2)
        self.assertAlmostEqual(metric["conservativePrice"], 990 * 0.95)
        self.assertAlmostEqual(metric["conservativeNet"], 990 * 0.95 * 0.95)
        self.assertEqual(metric["fullChainCost"], 100)
        direct_net = self.ns.Chain.DirectSaleNet(self.ns.GetPriceMap("horde"), 2, 0.05)
        self.assertAlmostEqual(direct_net, 490 * 0.95 * 0.95)

    def test_missing_nan_infinite_and_invalid_prices_never_become_zero(self):
        for bad_price in (0, -10, "bad", float("nan"), float("inf")):
            with self.subTest(price=bad_price):
                data = data_with([
                    recipe(1, 2, [(1, 1)]),
                    recipe(2, 3, [(2, 1)]),
                ], {1: {"p": bad_price}, 2: {"p": 0}, 3: {"p": 50}})
                self.load(data)
                self.assertIsNone(self.item(1)["direct"])
                self.assertIsNone(self.item(2)["pure"])
                self.assertIsNone(self.item(2)["best"])
                self.assertIsNone(self.item(3)["pure"])
                self.assertEqual(self.item(3)["best"], 50)  # direct purchase remains independently known
                self.assertNotEqual(self.item(3)["best"], 0)

    def test_selected_market_isolated_and_produced_market_price_does_not_seed_pure_cost(self):
        data = data_with([recipe(1, 3, [(1, 1)])],
                         {1: {"p": 100}, 3: {"p": 10}},
                         {1: {"p": 200}, 3: {"p": 20}},
                         {3: {"p": 30}})
        self.load(data)
        self.assertEqual(self.item(3, "horde")["pure"], 100)
        self.assertEqual(self.item(3, "alliance")["pure"], 200)
        neutral = self.item(3, "neutral")
        self.assertIsNone(neutral["pure"])
        self.assertEqual(neutral["best"], 30)
        self.assertEqual(neutral["direct"], 30)

    def test_cycle_without_leaf_is_unknown_and_external_base_is_well_founded(self):
        cyclic = data_with([
            recipe(1, 1, [(2, 1)]),
            recipe(2, 2, [(1, 1)]),
        ], {1: {"p": 100}, 2: {"p": 200}})
        self.load(cyclic)
        chain = self.chain()
        self.assertTrue(chain["converged"])
        self.assertIsNone(self.ns.Chain.Get(chain, 1)["pure"])
        self.assertEqual(self.ns.Chain.Get(chain, 1)["reasonCode"], "unknown_cycle")
        self.assertEqual(self.ns.Chain.Get(chain, 1)["best"], 100)

        founded = data_with([
            recipe(1, 1, [(2, 1)]),
            recipe(2, 2, [(1, 1)]),
            recipe(3, 2, [(3, 2)]),
        ], {1: {"p": 100}, 2: {"p": 200}, 3: {"p": 40}})
        self.load(founded)
        self.assertEqual(self.item(2)["pure"], 80)
        self.assertEqual(self.item(1)["pure"], 80)
        self.assertEqual(self.item(1)["depth"], 2)

    def test_productive_cycle_marks_not_converged_and_suppresses_pure_costs(self):
        data = data_with([
            recipe(1, 1, [(2, 1)]),
            recipe(2, 2, [(1, 1)], out=2),
            recipe(3, 1, [(3, 1)]),
        ], {1: {"p": 999}, 2: {"p": 999}, 3: {"p": 10}})
        self.load(data)
        chain = self.chain()
        self.assertFalse(chain["converged"])
        self.assertLessEqual(chain["iterations"], chain["nodeCount"] + 1)
        for item_id in (1, 2):
            metric = self.ns.Chain.Get(chain, item_id)
            self.assertIsNone(metric["pure"])
            self.assertEqual(metric["reasonCode"], "not_converged")
            self.assertEqual(metric["best"], 999)

    def test_downstream_exposure_deduplicates_diamonds_and_cycles(self):
        data = data_with([
            recipe(1, 3, [(1, 1)]),
            recipe(2, 4, [(1, 1)]),
            recipe(3, 5, [(3, 1), (4, 1)]),
            recipe(4, 1, [(5, 1)]),
        ], {})
        self.load(data)
        chain = self.chain()
        self.assertEqual(self.ns.Chain.Get(chain, 1)["downstreamCount"], 3)
        self.assertEqual(list(self.ns.Chain.Get(chain, 1)["downstream"].values()), [3, 4, 5])
        self.assertEqual(self.ns.Chain.Get(chain, 3)["downstreamCount"], 3)
        self.assertEqual(list(self.ns.Chain.Get(chain, 3)["downstream"].values()), [1, 4, 5])
        self.assertEqual(self.ns.Chain.Get(chain, 5)["downstreamCount"], 3)

    def test_leaf_expansion_respects_out_and_reports_cost_share(self):
        data = data_with([
            recipe(1, 3, [(1, 2)], out=2),
            recipe(2, 4, [(3, 3), (2, 1)]),
        ], {1: {"p": 100, "qty": 9}, 2: {"p": 50, "qty": 8}, 3: {"p": 500}, 4: {"p": 1000}})
        self.load(data)
        metric = self.item(4)
        self.assertEqual(metric["pure"], 350)
        self.assertEqual(len(metric["leaves"]), 2)
        first, second = metric["leaves"][1], metric["leaves"][2]
        self.assertEqual((first["item"], first["quantity"]), (1, 3))
        self.assertAlmostEqual(first["costSharePct"], 300 / 350 * 100)
        self.assertEqual(first["listedQty"], 9)
        self.assertEqual((second["item"], second["quantity"]), (2, 1))
        self.assertAlmostEqual(second["costSharePct"], 50 / 350 * 100)

    def test_alternative_routes_sort_known_costs_and_skip_missing_routes(self):
        data = data_with([
            recipe(1, 3, [(1, 2)]),
            recipe(2, 3, [(1, 3)], skill=164, prof="锻造"),
            recipe(3, 3, [(2, 1)], skill=197, prof="裁缝"),
        ], {1: {"p": 100}, 2: {"p": 0}, 3: {"p": 250}})
        self.load(data)
        alternatives = self.item(3)["alternatives"]
        self.assertEqual(alternatives["cheapestCost"], 200)
        self.assertEqual(alternatives["secondCost"], 300)
        self.assertEqual(alternatives["cheapestProf"], "炼金术")
        self.assertEqual(alternatives["secondProf"], "锻造")
        self.assertEqual(alternatives["premiumPct"], 50)
        self.assertEqual(alternatives["knownRoutes"], 2)
        self.assertEqual(alternatives["allRoutes"], 3)

    def test_intermediate_continuation_value_uses_pure_other_cost_and_conservative_sales(self):
        data = data_with([
            recipe(1, 2, [(1, 1)]),
            recipe(2, 3, [(2, 2), (4, 1)]),
        ], {1: {"p": 100}, 2: {"p": 250}, 3: {"p": 1000, "qty": 4}, 4: {"p": 50}})
        self.load(data)
        self.data_rows = self.lua.globals().WuxianCraftData["rows"]
        metric = self.recipe_metric(2)
        self.assertEqual(metric["fullChainCost"], 250)
        continuation = metric["continuations"][1]
        self.assertEqual(continuation["item"], 2)
        self.assertAlmostEqual(continuation["directNet"], 250 * 0.95 * 0.95)
        self.assertAlmostEqual(continuation["continuationValue"], (1000 * 0.95 * 0.95 - 50) / 2)
        self.assertAlmostEqual(continuation["uplift"], continuation["continuationValue"] - continuation["directNet"])
        self.assertTrue(continuation["staticCandidate"])

        self.lua.globals().WuxianCraftData["markets"]["horde"]["items"][4]["p"] = 0
        self.ns.OnReload()
        self.data_rows = self.lua.globals().WuxianCraftData["rows"]
        incomplete = self.recipe_metric(2)
        self.assertIsNone(incomplete["fullChainCost"])
        self.assertEqual(len(incomplete["continuations"]), 0)

    def test_downstream_of_unknown_cycle_and_invalid_recipe_are_not_misleading(self):
        data = data_with([
            recipe(1, 1, [(2, 1)]),
            recipe(2, 2, [(1, 1)]),
            recipe(3, 4, [(1, 1), (3, 1)]),
            {"item": 5, "name": "非法配方", "recipe": "空配方", "sk": 171, "prof": "炼金术",
             "out": 1, "reags": [], "prods": [[5, 1]]},
        ], {1: {"p": 100}, 2: {"p": 200}, 3: {"p": 50}, 4: {"p": 500}, 5: {"p": 100}})
        self.load(data)
        rows = self.lua.globals().WuxianCraftData["rows"]
        downstream = self.item(4)
        self.assertIsNone(downstream["pure"])
        self.assertEqual(downstream["reasonCode"], "unknown_cycle")
        self.assertIn("环", downstream["reason"])
        self.assertIsNone(self.ns.Chain.EvaluateRecipe(self.chain(), rows[4], self.ns.GetPriceMap("horde")))

    def test_chain_cache_reuses_price_version_and_invalidates_on_house_or_price_change(self):
        data = data_with([recipe(1, 2, [(1, 1)])],
                         {1: {"p": 100}, 2: {"p": 500}},
                         {1: {"p": 200}, 2: {"p": 600}})
        self.load(data)
        self.ns.SelectAuctionHouse("horde")
        first = self.chain()
        second = self.chain()
        self.assertTrue(self.lua.eval("rawequalRef(...)", first, second))
        self.ns.SelectAuctionHouse("alliance")
        alliance = self.chain("alliance")
        self.assertFalse(self.lua.eval("rawequalRef(...)", first, alliance))
        self.assertEqual(alliance["ah"], "alliance")
        self.assertEqual(self.ns.Chain.Get(alliance, 2)["pure"], 200)
        self.ns.SelectAuctionHouse("horde")
        self.ns.RecordLive(1, 125, 4, 130, "horde")
        changed = self.chain()
        self.assertFalse(self.lua.eval("rawequalRef(...)", first, changed))
        self.assertEqual(self.ns.Chain.Get(changed, 2)["pure"], 125)

    def test_inventory_report_and_tooltip_include_exposure_identity_listing_and_leaf_share(self):
        data = data_with([
            recipe(1, 200, [(13468, 2)]),
            recipe(2, 300, [(200, 1)]),
        ], {13468: {"p": 100, "qty": 20}, 200: {"p": 1000, "qty": 5}, 300: {"p": 2000, "qty": 4}})
        self.load(data, inventory=True)
        self.ns.SelectAuctionHouse("horde")
        report = self.ns.GetInventoryReport()
        row = report["items"][1]
        self.assertEqual(row["chainKind"], "叶子")
        self.assertEqual(row["downstreamCount"], 2)
        self.assertEqual(row["listedQty"], 20)
        self.assertEqual(row["bestAcquisitionCost"], 100)
        self.assertEqual(len(row["downstreamExamples"]), 2)
        self.assertEqual(len(row["leafShares"]), 2)
        self.assertAlmostEqual(row["leafShares"][1]["costSharePct"], 100)

        self.lua.globals().SlashCmdList["WUXIANCRAFT"]("库存")
        inventory_row = self.ns.window["inventoryFrame"]["rows"][1]
        inventory_row["GetScript"](inventory_row, "OnEnter")(inventory_row)
        card = self.ns.card
        self.assertIsNotNone(card, "inventory hover should use the shared graphical card")
        texts = [card.title.GetText(card.title)]
        for index in range(1, int(card._ti or 0) + 1):
            texts.append(card.texts[index].fs.GetText(card.texts[index].fs))
        text = "\n".join(texts)
        self.assertIn("结构下游 2", text)
        self.assertIn("叶子", text)
        self.assertIn("当前在售 20", text)
        self.assertIn("成本占比", text)
        self.assertEqual(len(self.ns.window["inventoryFrame"]["rows"]), 15)
        self.assertEqual(self.ns.window["_w"], 1010)
        self.assertEqual(self.ns.window["_h"], 546)

    def test_craft_hover_card_contains_chain_costs_leaves_and_static_candidate_warning(self):
        data = data_with([
            recipe(1, 2, [(1, 1)]),
            recipe(2, 3, [(2, 1)]),
        ], {1: {"p": 100, "qty": 10}, 2: {"p": 500, "qty": 5}, 3: {"p": 1000, "qty": 3}})
        self.load(data)
        pm = self.ns.GetPriceMap("horde")
        evaluations = self.ns.EvalAll(pm, "horde")
        target = None
        for index in range(1, len(evaluations) + 1):
            if evaluations[index]["r"]["item"] == 3:
                target = evaluations[index]
        self.assertIsNotNone(target)
        self.ns.ShowRowTooltip(self.ns.window["rows"][1], target, pm)
        card = self.ns.card
        texts = [card["texts"][index]["fs"]["GetText"](card["texts"][index]["fs"])
                 for index in range(1, len(card["texts"]) + 1)]
        joined = "\n".join(texts)
        self.assertIn("产业链", joined)
        self.assertIn("纯自制", joined)
        self.assertIn("混合取得", joined)
        self.assertIn("叶子成本", joined)
        self.assertIn("静态候选", joined)

    def test_read_only_chain_expose_and_versions(self):
        data = data_with([recipe(1, 2, [(1, 1)])], {1: {"p": 100}, 2: {"p": 500}})
        self.load(data, inventory=True)
        exposed = self.lua.globals().exposes["chain"](self.lua.table(item=2, ah="horde"))
        self.assertTrue(exposed["readOnly"])
        self.assertEqual(exposed["ah"], "horde")
        self.assertEqual(exposed["item"]["pure"], 100)
        self.assertIsNone(self.lua.globals().exposes["chain_write"])
        self.assertEqual(self.ns.window["_craftVer"], "0.17.2")
        self.assertEqual(self.ns.window["_inventoryVer"], "0.17.2")
        with io.open(TOC_PATH, "r", encoding="utf-8") as handle:
            toc = handle.read()
        self.assertIn("## Version: 0.17.2", toc)
        self.assertLess(toc.index("WuxianCraft.lua"), toc.index("Inventory.lua"))

    def test_real_snapshot_converges_and_matches_prototype_landmarks(self):
        self.lua = LuaRuntime(unpack_returned_tuples=True)
        self.lua.execute(STUBS)
        with io.open(DATA_PATH, "r", encoding="utf-8-sig") as handle:
            self.lua.execute(handle.read())
        self.lua.globals().WuxianCraftDB = self.lua.table()
        with io.open(MAIN_PATH, "r", encoding="utf-8") as handle:
            self.lua.execute(handle.read(), "WuxianCraft", self.lua.table())
        self.ns = self.lua.globals().WoWBridgeNS["WuxianCraft"]
        chain = self.chain("horde")
        self.assertTrue(chain["converged"])
        self.assertEqual(chain["nodeCount"], 2699)
        self.assertEqual(chain["recipeCount"], 2301)
        self.assertLessEqual(chain["iterations"], 10)
        self.assertEqual(self.ns.Chain.Get(chain, 13468)["downstreamCount"], 20)
        gold = self.ns.Chain.Get(chain, 3577)
        self.assertAlmostEqual(gold["alternatives"]["cheapestCost"], 222, places=3)
        self.assertAlmostEqual(gold["alternatives"]["secondCost"], 844, places=3)
        self.assertIsNone(self.ns.Chain.Get(chain, 7076)["pure"])


if __name__ == "__main__":
    unittest.main()
