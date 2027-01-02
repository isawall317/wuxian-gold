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
        self.assertEqual(len(self.ns.window["inventoryFrame"]["rows"]), 12)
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

    def test_chain_items_requirements_and_leaf_shares_are_computed_per_queried_item(self):
        data = data_with([
            recipe(1, 10, [(1, 2)], out=2),
            recipe(2, 10, [(2, 3)], skill=164, prof="锻造"),
            recipe(3, 11, [(1, 1), (2, 1)]),
            recipe(4, 12, [(10, 1), (11, 1)]),
            recipe(5, 21, [(22, 2)]),
            recipe(6, 20, [(21, 1)]),
            recipe(7, 21, [(20, 1)]),
        ], {1: {"p": 100, "qty": 9}, 2: {"p": 50, "qty": 8}, 22: {"p": 30, "qty": 5}, 12: {"p": 400}})
        self.load(data)
        self.lua.globals().ns = self.ns
        self.lua.execute(r"""
            local function snapshot(value)
                if type(value) ~= "table" then return value end
                local out = {}
                for key, item in pairs(value) do out[key] = snapshot(item) end
                return out
            end
            probe = {}
            local chain = ns.GetChain(ns.GetPriceMap("horde"), "horde")
            probe.itemsBefore = rawget(chain.items, 12) ~= nil
            probe.requirementsBefore = rawget(chain.requirements, 12) ~= nil
            probe.exposureBefore = rawget(chain.topology.exposure, 1) ~= nil
            local product = ns.Chain.Get(chain, 12)
            probe.itemsAfter = rawget(chain.items, 12) ~= nil
            probe.neighbourAfter = rawget(chain.items, 11) ~= nil
            probe.farAfter = rawget(chain.items, 20) ~= nil
            probe.nodeCount, probe.recipeCount = chain.nodeCount, chain.recipeCount
            probe.converged, probe.iterations = chain.converged, chain.iterations
            probe.product = snapshot(product)
            probe.sharesOfOne = snapshot(ns.Chain.LeafShares(chain, 1, 3))
            probe.sharesOfTwentyTwo = snapshot(ns.Chain.LeafShares(chain, 22, 3))
            probe.farAfterShares = rawget(chain.items, 20) ~= nil
        """)
        probe = self.lua.globals().probe
        self.assertFalse(probe["itemsBefore"], "未被查询的物品不得在 GetChain 时预计算")
        self.assertFalse(probe["requirementsBefore"], "requirements 展开必须按需计算")
        self.assertFalse(probe["exposureBefore"], "结构下游曝光必须按需计算")
        self.assertTrue(probe["itemsAfter"])
        self.assertFalse(probe["neighbourAfter"], "查询 12 不应顺带构建未被查询的 11")
        self.assertEqual(probe["nodeCount"], 8)
        self.assertEqual(probe["recipeCount"], 7)
        self.assertTrue(probe["converged"])

        product = probe["product"]
        self.assertEqual(product["pure"], 250)
        self.assertEqual(product["best"], 250)
        self.assertEqual(product["choice"], "craft")
        self.assertEqual(product["depth"], 2)
        self.assertEqual(list(product["downstream"].values()), [])
        self.assertEqual([(leaf["item"], leaf["quantity"]) for leaf in product["leaves"].values()],
                         [(1, 2), (2, 1)])
        self.assertAlmostEqual(product["leaves"][1]["costSharePct"], 80)
        self.assertAlmostEqual(product["leaves"][2]["costSharePct"], 20)

        shares = list(probe["sharesOfOne"].values())
        self.assertEqual([row["product"] for row in shares], [10, 12, 11],
                         "叶子占比按 costSharePct 降序、并列按 product 升序")
        self.assertAlmostEqual(shares[0]["costSharePct"], 100)
        self.assertAlmostEqual(shares[1]["costSharePct"], 80)
        self.assertAlmostEqual(shares[2]["costSharePct"], 100 / 150 * 100)
        self.assertEqual(shares[1]["quantity"], 2)

        ring = list(probe["sharesOfTwentyTwo"].values())
        self.assertEqual([row["product"] for row in ring], [20, 21])
        self.assertAlmostEqual(ring[0]["costSharePct"], 100)
        self.assertAlmostEqual(ring[1]["costSharePct"], 100)
        self.assertTrue(probe["farAfterShares"], "叶子占比会按需构建其覆盖的产品节点")

    def test_lazy_chain_results_do_not_depend_on_the_query_order(self):
        data = data_with([
            recipe(1, 10, [(1, 2)], out=2),
            recipe(2, 10, [(2, 3)], skill=164, prof="锻造"),
            recipe(3, 11, [(1, 1), (2, 1)]),
            recipe(4, 12, [(10, 1), (11, 1)]),
            recipe(5, 21, [(22, 2)]),
            recipe(6, 20, [(21, 1)]),
            recipe(7, 21, [(20, 1)]),
        ], {1: {"p": 100, "qty": 9}, 2: {"p": 50, "qty": 8}, 22: {"p": 30, "qty": 5}, 12: {"p": 400}})
        self.load(data)
        self.lua.globals().ns = self.ns
        self.lua.execute(r"""
            local function snapshot(value)
                if type(value) ~= "table" then return value end
                local out = {}
                for key, item in pairs(value) do out[key] = snapshot(item) end
                return out
            end
            local function deepEqual(a, b)
                if type(a) ~= type(b) then return false end
                if type(a) ~= "table" then return a == b end
                for key, value in pairs(a) do
                    if not deepEqual(value, b[key]) then return false end
                end
                for key in pairs(b) do
                    if a[key] == nil then return false end
                end
                return true
            end
            local order = { 12, 11, 10, 20, 21 }
            local forward = ns.GetChain(ns.GetPriceMap("horde"), "horde")
            forwardSnapshot = {}
            for _, id in ipairs(order) do forwardSnapshot[id] = snapshot(ns.Chain.Get(forward, id)) end
            forwardSnapshot.shares = snapshot(ns.Chain.LeafShares(forward, 1, 3))
            forwardSnapshot.ringShares = snapshot(ns.Chain.LeafShares(forward, 22, 3))
            forwardSnapshot.metric = snapshot(ns.Chain.EvaluateRecipe(forward, WuxianCraftData.rows[4],
                ns.GetPriceMap("horde")))
            -- 价格失效后重建，再按相反顺序查询；惰性缓存不得改变任何字段。
            ns.SelectAuctionHouse("horde", "test_invalidate")
            local backward = ns.GetChain(ns.GetPriceMap("horde"), "horde")
            backwardSnapshot = {}
            for index = #order, 1, -1 do
                local id = order[index]
                backwardSnapshot[id] = snapshot(ns.Chain.Get(backward, id))
            end
            backwardSnapshot.shares = snapshot(ns.Chain.LeafShares(backward, 1, 3))
            backwardSnapshot.ringShares = snapshot(ns.Chain.LeafShares(backward, 22, 3))
            backwardSnapshot.metric = snapshot(ns.Chain.EvaluateRecipe(backward, WuxianCraftData.rows[4],
                ns.GetPriceMap("horde")))
            orderMismatches = {}
            for key, value in pairs(forwardSnapshot) do
                if not deepEqual(value, backwardSnapshot[key]) then
                    orderMismatches[#orderMismatches + 1] = tostring(key)
                end
            end
            alternative = forwardSnapshot[10].alternatives
        """)
        self.assertEqual(list(self.lua.globals().orderMismatches.values()), [])
        alternative = self.lua.globals().alternative
        self.assertEqual(alternative["cheapestCost"], 100)
        self.assertEqual(alternative["secondCost"], 150)
        self.assertEqual(alternative["cheapestProf"], "炼金术")
        self.assertEqual(alternative["secondProf"], "锻造")
        self.assertEqual(alternative["knownRoutes"], 2)
        self.assertEqual(alternative["allRoutes"], 2)
        self.assertEqual(self.lua.globals().forwardSnapshot[20]["depth"], 2)
        self.assertEqual(self.lua.globals().forwardSnapshot[21]["depth"], 1)
        self.assertEqual(self.lua.globals().forwardSnapshot[21]["routeCount"], 2)
        self.assertEqual(self.lua.globals().forwardSnapshot[20]["reasonCode"], "craft_only")

    def test_deep_chain_requirements_expand_without_recursion_limits(self):
        depth = 400
        rows = [recipe(index, index + 1, [(index, 1)]) for index in range(1, depth + 1)]
        data = data_with(rows, {1: {"p": 100}})
        self.load(data)
        item = self.item(depth + 1)
        self.assertEqual(item["pure"], 100)
        self.assertEqual(item["depth"], depth)
        self.assertEqual(len(item["leaves"]), 1)
        self.assertEqual(item["leaves"][1]["item"], 1)
        self.assertEqual(item["leaves"][1]["quantity"], 1)
        shares = self.ns.Chain.LeafShares(self.chain(), 1, 3)
        self.assertEqual(len(shares), 3)
        self.assertAlmostEqual(shares[1]["costSharePct"], 100)

    def test_read_only_chain_expose_and_versions(self):
        data = data_with([recipe(1, 2, [(1, 1)])], {1: {"p": 100}, 2: {"p": 500}})
        self.load(data, inventory=True)
        exposed = self.lua.globals().exposes["chain"](self.lua.table(item=2, ah="horde"))
        self.assertTrue(exposed["readOnly"])
        self.assertEqual(exposed["ah"], "horde")
        self.assertEqual(exposed["item"]["pure"], 100)
        self.assertIsNone(self.lua.globals().exposes["chain_write"])
        self.assertEqual(self.ns.window["_craftVer"], "0.25.0")
        self.assertEqual(self.ns.window["_inventoryVer"], "0.25.0")
        with io.open(TOC_PATH, "r", encoding="utf-8") as handle:
            toc = handle.read()
        self.assertIn("## Version: 0.25.0", toc)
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
        node_count = self.lua.eval(
            "(function() local n = 0 for _ in pairs(WuxianCraftData.items) do n = n + 1 end return n end)()")
        recipe_count = self.lua.eval("(#WuxianCraftData.rows)")
        self.assertEqual(chain["nodeCount"], node_count)
        self.assertEqual(chain["recipeCount"], recipe_count)
        self.assertLessEqual(chain["iterations"], 10)
        self.assertGreaterEqual(self.ns.Chain.Get(chain, 13468)["downstreamCount"], 10)
        gold = self.ns.Chain.Get(chain, 3577)
        self.assertAlmostEqual(gold["alternatives"]["cheapestCost"], 224, places=3)
        self.assertAlmostEqual(gold["alternatives"]["secondCost"], 770, places=3)
        self.assertIsNone(self.ns.Chain.Get(chain, 7076)["pure"])


if __name__ == "__main__":
    unittest.main()
