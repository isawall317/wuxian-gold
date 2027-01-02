import hashlib
import importlib.util
import io
import json
import math
import os
import unittest
from contextlib import redirect_stderr, redirect_stdout


ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DATA_PATH = os.path.join(ROOT, "AddOns", "WuxianCraft", "WuxianCraft_Data.lua")


def load_module(name, relative):
    spec = importlib.util.spec_from_file_location(name, os.path.join(ROOT, relative))
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


industry_graph = load_module("industry_graph", "skills/wuxian-craft/industry_graph.py")


def recipe(index, item, reags, out=1, prods=None, skill=171, prof="炼金术"):
    return {
        "item": item,
        "name": "物品%d" % item,
        "recipe": "配方%d" % index,
        "sk": skill,
        "prof": prof,
        "out": out,
        "reags": [list(pair) for pair in reags],
        "prods": [list(pair) for pair in (prods or [(item, out)])],
        "y": 1,
        "g": 2,
        "sp": index,
        "spec": "",
    }


def data_with(rows, market_items, alliance_items=None):
    item_ids = {1, 2, 3, 4, 5, 6}
    for row in rows:
        item_ids.add(row["item"])
        item_ids.update(pair[0] for pair in row["reags"])
        item_ids.update(pair[0] for pair in row["prods"])
    return {
        "schemaVersion": 2,
        "generatedCst": "test",
        "feeRate": 0.05,
        "items": {item_id: {"name": "物品%d" % item_id} for item_id in sorted(item_ids)},
        "rows": rows,
        "markets": {
            "horde": {"observedCst": "h", "items": market_items},
            "alliance": {"observedCst": "a", "items": alliance_items or {}},
            "neutral": {"observedCst": "n", "items": {}},
        },
    }


class GraphConstructionTests(unittest.TestCase):
    def test_build_graph_preserves_hyperedge_and_vendor_only_nodes(self):
        data = data_with([
            recipe(1, 3, [(1, 2), (2, 3)], prods=[(3, 2), (4, 1)], skill=164, prof="锻造"),
        ], {1: {"p": 100}, 2: {"p": 50}})
        data["items"][99] = {"name": "仅商人目录"}

        graph = industry_graph.build_graph(data)

        self.assertIn(99, graph.node_ids)
        self.assertEqual(len(graph.recipes), 1)
        edge = graph.recipes[0]
        self.assertEqual(edge.reags, ((1, 2), (2, 3)))
        self.assertEqual(edge.prods, ((3, 2), (4, 1)))
        self.assertEqual(edge.out, 1)  # out is independent from secondary products
        self.assertEqual(graph.producers[3], [edge])
        self.assertEqual(graph.consumers[1], [edge])
        self.assertEqual(graph.consumers[2], [edge])

    def test_scc_reports_cycles_and_self_loop_without_recursion(self):
        graph = industry_graph.build_graph(data_with([
            recipe(1, 1, [(2, 1)]),
            recipe(2, 2, [(1, 1)]),
            recipe(3, 3, [(3, 1)]),
            recipe(4, 4, [(1, 1)]),
        ], {}))

        components = industry_graph.cyclic_components(graph)

        self.assertIn((1, 2), components)
        self.assertIn((3,), components)
        self.assertNotIn((4,), components)


class FullChainCostTests(unittest.TestCase):
    def test_output_quantity_and_cheapest_alternative_recipe(self):
        data = data_with([
            recipe(1, 3, [(1, 2), (2, 1)], out=2),
            recipe(2, 3, [(1, 4)], out=2),
        ], {1: {"p": 100}, 2: {"p": 50}})
        graph = industry_graph.build_graph(data)

        result = industry_graph.full_chain_costs(graph, data["markets"]["horde"]["items"], 0.05)

        self.assertEqual(result.unit_cost[3], 125.0)
        self.assertEqual(result.selected_recipe[3], 0)
        self.assertEqual(result.depth[3], 1)
        self.assertEqual(result.unit_cost[1], 100.0)
        self.assertTrue(result.converged)

    def test_missing_leaf_price_stays_unknown_not_zero(self):
        data = data_with([recipe(1, 3, [(1, 2), (2, 1)])], {1: {"p": 100}, 2: {"p": 0}})
        graph = industry_graph.build_graph(data)

        result = industry_graph.full_chain_costs(graph, data["markets"]["horde"]["items"], 0.05)

        self.assertIsNone(result.unit_cost[2])
        self.assertIsNone(result.unit_cost[3])
        self.assertIsNone(result.selected_recipe[3])

    def test_cycle_without_priced_leaf_is_unknown_and_terminates(self):
        data = data_with([
            recipe(1, 1, [(2, 1)]),
            recipe(2, 2, [(1, 1)]),
        ], {1: {"p": 100}, 2: {"p": 100}})
        graph = industry_graph.build_graph(data)

        result = industry_graph.full_chain_costs(graph, data["markets"]["horde"]["items"], 0.05)

        self.assertIsNone(result.unit_cost[1])
        self.assertIsNone(result.unit_cost[2])
        self.assertTrue(result.converged)
        self.assertLessEqual(result.iterations, len(graph.node_ids) + 1)

    def test_cycle_with_external_base_recipe_uses_well_founded_route(self):
        data = data_with([
            recipe(1, 1, [(2, 1)]),
            recipe(2, 2, [(1, 1)]),
            recipe(3, 2, [(3, 2)]),
        ], {3: {"p": 40}})
        graph = industry_graph.build_graph(data)

        result = industry_graph.full_chain_costs(graph, data["markets"]["horde"]["items"], 0.05)

        self.assertEqual(result.unit_cost[2], 80.0)
        self.assertEqual(result.unit_cost[1], 80.0)
        self.assertEqual(result.selected_recipe[2], 2)
        self.assertEqual(result.selected_recipe[1], 0)
        self.assertEqual(result.depth[1], 2)
        self.assertTrue(result.converged)

    def test_markets_never_borrow_prices_from_each_other(self):
        data = data_with(
            [recipe(1, 3, [(1, 1)])],
            {1: {"p": 100}, 3: {"p": 500}},
            {1: {"p": 200}, 3: {"p": 800}},
        )
        graph = industry_graph.build_graph(data)

        horde = industry_graph.full_chain_costs(graph, data["markets"]["horde"]["items"], 0.05)
        alliance = industry_graph.full_chain_costs(graph, data["markets"]["alliance"]["items"], 0.05)
        neutral = industry_graph.full_chain_costs(graph, data["markets"]["neutral"]["items"], 0.05)

        self.assertEqual(horde.unit_cost[3], 100)
        self.assertEqual(alliance.unit_cost[3], 200)
        self.assertIsNone(neutral.unit_cost[3])

    def test_produced_item_market_price_does_not_seed_pure_craft_cost(self):
        data = data_with([recipe(1, 3, [(1, 1), (2, 1)])], {
            1: {"p": 100}, 2: {"p": 0}, 3: {"p": 10},
        })
        graph = industry_graph.build_graph(data)

        pure = industry_graph.full_chain_costs(graph, data["markets"]["horde"]["items"], 0.05)
        best = industry_graph.best_acquisition_costs(
            graph, data["markets"]["horde"]["items"], pure)

        self.assertIsNone(pure.unit_cost[3])
        self.assertEqual(best[3], 10)

    def test_productive_cycle_stops_unconverged_and_analysis_refuses_it(self):
        data = data_with([
            recipe(1, 1, [(2, 1)]),
            recipe(2, 2, [(1, 1)], out=2),
            recipe(3, 1, [(3, 1)]),
        ], {3: {"p": 10}})
        graph = industry_graph.build_graph(data)

        result = industry_graph.full_chain_costs(graph, data["markets"]["horde"]["items"], 0.05)

        self.assertFalse(result.converged)
        self.assertLessEqual(result.iterations, len(graph.node_ids) + 1)
        with self.assertRaises(RuntimeError):
            industry_graph.analyze_data(data, ("horde",), top=5)

    def test_equal_cost_uses_lower_depth_then_source_order(self):
        data = data_with([
            recipe(1, 4, [(3, 1)]),
            recipe(2, 3, [(1, 1)]),
            recipe(3, 4, [(1, 1)]),
        ], {1: {"p": 100}})
        graph = industry_graph.build_graph(data)

        result = industry_graph.full_chain_costs(graph, data["markets"]["horde"]["items"], 0.05)

        self.assertEqual(result.unit_cost[4], 100)
        self.assertEqual(result.selected_recipe[4], 2)
        self.assertEqual(result.depth[4], 1)


class ProfitTests(unittest.TestCase):
    def test_one_layer_and_full_chain_share_conservative_net_revenue(self):
        data = data_with([
            recipe(1, 2, [(1, 2)]),
            recipe(2, 3, [(2, 1)], prods=[(3, 1), (4, 2)]),
        ], {1: {"p": 100}, 2: {"p": 500}, 3: {"p": 1000}, 4: {"p": 50}})
        graph = industry_graph.build_graph(data)
        market = data["markets"]["horde"]["items"]
        costs = industry_graph.full_chain_costs(graph, market, 0.05)

        rows = industry_graph.recipe_profits(graph, market, 0.05, costs)

        target = rows[1]
        expected_revenue = (1000 + 2 * 50) * 0.95 * 0.95
        self.assertTrue(math.isclose(target["revenue_net"], expected_revenue))
        self.assertEqual(target["one_layer_cost"], 500)
        self.assertEqual(target["full_chain_cost"], 200)
        self.assertTrue(math.isclose(target["one_layer_profit"], expected_revenue - 500))
        self.assertTrue(math.isclose(target["full_chain_profit"], expected_revenue - 200))
        self.assertTrue(math.isclose(target["conservative_factor"], 0.95 * 0.95))

    def test_best_acquisition_profit_can_buy_cheaper_intermediate(self):
        data = data_with([
            recipe(1, 2, [(1, 1)]),
            recipe(2, 3, [(2, 1)]),
        ], {1: {"p": 100}, 2: {"p": 50}, 3: {"p": 500}})
        graph = industry_graph.build_graph(data)
        market = data["markets"]["horde"]["items"]
        costs = industry_graph.full_chain_costs(graph, market, 0.05)

        row = industry_graph.recipe_profits(graph, market, 0.05, costs)[1]

        self.assertEqual(row["one_layer_cost"], 50)
        self.assertEqual(row["full_chain_cost"], 100)
        self.assertEqual(row["best_acquisition_cost"], 50)
        self.assertTrue(math.isclose(row["best_acquisition_profit"], 500 * 0.95 * 0.95 - 50))

    def test_missing_product_or_material_price_skips_profit(self):
        data = data_with([
            recipe(1, 3, [(1, 1)]),
            recipe(2, 4, [(2, 1)]),
        ], {1: {"p": 100}, 2: {"p": 0}, 3: {"p": 0}, 4: {"p": 500}})
        graph = industry_graph.build_graph(data)
        market = data["markets"]["horde"]["items"]
        costs = industry_graph.full_chain_costs(graph, market, 0.05)

        rows = industry_graph.recipe_profits(graph, market, 0.05, costs)

        self.assertIsNone(rows[0]["revenue_net"])
        self.assertIsNone(rows[0]["one_layer_profit"])
        self.assertIsNone(rows[1]["one_layer_cost"])
        self.assertIsNone(rows[1]["full_chain_cost"])
        self.assertIsNone(rows[1]["full_chain_profit"])


class AnalysisTests(unittest.TestCase):
    def test_downstream_exposure_handles_diamond_and_cycle(self):
        graph = industry_graph.build_graph(data_with([
            recipe(1, 3, [(1, 1)]),
            recipe(2, 4, [(1, 1)]),
            recipe(3, 5, [(3, 1), (4, 1)]),
            recipe(4, 1, [(5, 1)]),
        ], {}))

        exposure = industry_graph.downstream_exposure(graph)

        self.assertEqual(exposure[3], {5, 1, 4})
        self.assertEqual(exposure[4], {5, 1, 3})
        self.assertEqual(exposure[5], {1, 3, 4})
        self.assertNotIn(3, exposure[3])

    def test_leaf_requirements_respect_output_and_selected_path(self):
        data = data_with([
            recipe(1, 3, [(1, 2)], out=2),
            recipe(2, 4, [(3, 3), (2, 1)]),
        ], {1: {"p": 100}, 2: {"p": 50}})
        graph = industry_graph.build_graph(data)
        costs = industry_graph.full_chain_costs(graph, data["markets"]["horde"]["items"], 0.05)

        leaves = industry_graph.leaf_requirements(graph, costs)

        self.assertEqual(leaves[3], {1: 1.0})
        self.assertEqual(leaves[4], {1: 3.0, 2: 1.0})

    def test_alternatives_and_intermediate_uplift_are_numeric(self):
        data = data_with([
            recipe(1, 3, [(1, 2)]),
            recipe(2, 3, [(1, 3)], skill=164, prof="锻造"),
            recipe(3, 4, [(3, 1)], prods=[(4, 1)]),
        ], {1: {"p": 100}, 3: {"p": 250}, 4: {"p": 1000}})
        graph = industry_graph.build_graph(data)
        market = data["markets"]["horde"]["items"]
        costs = industry_graph.full_chain_costs(graph, market, 0.05)
        rows = industry_graph.recipe_profits(graph, market, 0.05, costs)

        alternatives = industry_graph.alternative_routes(graph, costs)
        uplift = industry_graph.intermediate_uplift(graph, market, rows, costs, 0.05)

        self.assertEqual(alternatives[0]["item"], 3)
        self.assertEqual(alternatives[0]["cheapest_cost"], 200)
        self.assertEqual(alternatives[0]["second_cost"], 300)
        self.assertEqual(alternatives[0]["gap"], 100)
        self.assertTrue(alternatives[0]["multi_profession"])
        expected_continuation = 1000 * 0.95 * 0.95
        self.assertEqual(uplift[0]["continuation_value"], expected_continuation)
        self.assertAlmostEqual(uplift[0]["direct_net"], 250 * 0.95 * 0.95)
        self.assertTrue(uplift[0]["cross_profession"])

    def test_cycle_details_include_same_market_cost_status(self):
        data = data_with([
            recipe(1, 1, [(2, 1)]),
            recipe(2, 2, [(1, 1)]),
        ], {1: {"p": 100}, 2: {"p": 200}})

        market = industry_graph.analyze_data(data, ("horde",), top=5)["markets"]["horde"]

        cycle = market["cycles"][0]
        self.assertEqual([(row["item"], row["direct_market_price"], row["pure_craft_unit_cost"])
                          for row in cycle["items"]], [
                              (1, 100.0, None), (2, 200.0, None),
                          ])

    def test_bottlenecks_exclude_leaves_as_finished_products(self):
        data = data_with([recipe(1, 3, [(1, 1)])], {
            1: {"p": 100, "qty": 10}, 3: {"p": 500, "qty": 5},
        })

        market = industry_graph.analyze_data(data, ("horde",), top=10)["markets"]["horde"]

        self.assertEqual([(row["product"], row["leaf"]) for row in market["bottlenecks"]],
                         [(3, 1)])

    def test_signals_require_real_turnover_and_use_listed_supply(self):
        rows = [recipe(1, 3, [(1, 1)]), recipe(2, 4, [(2, 1)])]
        market = {
            1: {"p": 120, "ref": 100, "qty": 5, "tr": 95, "tv": 1200},
            2: {"p": 500, "ref": 100, "qty": 2, "tr": 0},
            3: {"p": 100, "ref": 100, "qty": 1, "tr": 95, "tv": 10000},
            4: {"p": 100, "ref": 100, "qty": 10, "tr": 0},
        }
        graph = industry_graph.build_graph(data_with(rows, market))

        signals = industry_graph.quantity_price_signals(graph, market, top=10)

        self.assertEqual([x["item"] for x in signals["active_low_supply"]], [3])
        self.assertEqual(signals["active_low_supply"][0]["confidence"], "external_estimate")
        self.assertNotIn(2, [x["item"] for x in signals["high_price_weak_turnover"]])
        tight = signals["tight_upstream_quiet_downstream"]
        self.assertEqual([(x["upstream"], x["downstream"]) for x in tight], [(2, 4), (1, 3)])
        self.assertEqual(tight[0]["confidence"], "low")
        self.assertEqual(tight[1]["confidence"], "external_estimate")

    def test_analyze_data_is_deterministic_and_isolates_markets(self):
        data = data_with([recipe(1, 3, [(1, 1)])], {
            1: {"p": 100, "ref": 100, "qty": 10, "tr": 20, "tv": 1000},
            3: {"p": 500, "ref": 400, "qty": 5, "tr": 90, "tv": 5000},
        }, {
            1: {"p": 200, "ref": 200, "qty": 20, "tr": 20},
            3: {"p": 800, "ref": 800, "qty": 8, "tr": 90},
        })

        first = industry_graph.analyze_data(data, ("horde", "alliance"), top=5, item_ids=(3,))
        second = industry_graph.analyze_data(data, ("horde", "alliance"), top=5, item_ids=(3,))

        encoded = json.dumps(first, ensure_ascii=False, sort_keys=True, allow_nan=False)
        self.assertEqual(encoded, json.dumps(second, ensure_ascii=False, sort_keys=True, allow_nan=False))
        self.assertEqual(first["markets"]["horde"]["observedCst"], "h")
        self.assertEqual(first["markets"]["alliance"]["observedCst"], "a")
        self.assertEqual(first["markets"]["horde"]["topology"]["nodes"], len(data["items"]))
        self.assertEqual(first["markets"]["horde"]["topology"]["recipes"], 1)
        self.assertEqual(first["markets"]["horde"]["focus_items"][0]["direct_market_price"], 500)
        self.assertEqual(first["markets"]["alliance"]["focus_items"][0]["direct_market_price"], 800)
        self.assertNotIn("one_layer_profit_sum", first["markets"]["horde"]["profit_summary"])

    def test_cli_validates_arguments_and_emits_real_horde_json(self):
        stderr = io.StringIO()
        with redirect_stderr(stderr), self.assertRaises(SystemExit):
            industry_graph.main(["--market", "unknown"])
        with redirect_stderr(stderr), self.assertRaises(SystemExit):
            industry_graph.main(["--top", "0"])
        try:
            import lupa  # noqa: F401
        except ImportError:
            self.skipTest("install lupa for CLI integration")
        output = io.StringIO()
        with redirect_stdout(output):
            result = industry_graph.main(["--market", "horde", "--top", "2", "--json"])
        self.assertEqual(result, 0)
        payload = json.loads(output.getvalue())
        self.assertEqual(list(payload["markets"]), ["horde"])
        expected = industry_graph.load_lua_data(DATA_PATH)
        self.assertEqual(payload["markets"]["horde"]["topology"]["recipes"], len(expected["rows"]))
        self.assertEqual(len(payload["source"]["sha256"]), 64)
        self.assertLessEqual(len(payload["markets"]["horde"]["profit_traps"]), 2)


class RealDataTests(unittest.TestCase):
    def test_real_lua_loads_read_only_with_expected_source_counts(self):
        try:
            import lupa  # noqa: F401
        except ImportError:
            self.skipTest("install lupa to load the real Lua snapshot")
        with open(DATA_PATH, "rb") as handle:
            before = hashlib.sha256(handle.read()).hexdigest()

        data = industry_graph.load_lua_data(DATA_PATH)
        graph = industry_graph.build_graph(data)

        self.assertRegex(data["generatedCst"], r"^\d{4}-\d{2}-\d{2} \d{2}:\d{2}$")
        self.assertGreater(len(data["items"]), 0)
        self.assertGreater(len(data["rows"]), 0)
        self.assertEqual(graph.node_ids, set(data["items"]))
        self.assertEqual(set(data["markets"]), {"horde", "alliance", "neutral"})
        self.assertGreater(data["markets"]["horde"]["items"][13468]["p"], 0)
        with open(DATA_PATH, "rb") as handle:
            self.assertEqual(hashlib.sha256(handle.read()).hexdigest(), before)


if __name__ == "__main__":
    unittest.main()
