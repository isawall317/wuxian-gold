import io
import os
import time as py_time
import unittest

try:
    from lupa import LuaRuntime
except ImportError:
    LuaRuntime = None

from test_auction_house_separation import STUBS
from test_inventory_p0 import FIXTURES
from test_inventory_ux import GEOMETRY_STUBS
from test_workshop_lua_errors import TIMER_STUBS

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
ADDON = os.path.join(ROOT, "AddOns", "WuxianCraft")
NOW = 24 * 86400 + 12 * 3600
TODAY = 24 * 86400
RECENT_START = TODAY - 6 * 86400
PREVIOUS_START = TODAY - 13 * 86400


@unittest.skipIf(LuaRuntime is None, "install lupa to execute Lua")
class ProductionDashboardTests(unittest.TestCase):
    def setUp(self):
        self.lua = LuaRuntime(unpack_returned_tuples=True)
        self.lua.execute(STUBS)
        self.lua.execute(FIXTURES)
        self.lua.globals().testNow = NOW
        self.lua.execute(r"""
            date = function(fmt, value)
                local day = math.floor(value / 86400) + 1
                local seconds = value % 86400
                if fmt == "*t" then
                    return {year=1970, month=1, day=day, hour=math.floor(seconds/3600),
                        min=math.floor(seconds%3600/60), sec=seconds%60}
                end
                if fmt == "%m-%d %H:%M" then
                    return ("01-%02d %02d:%02d"):format(day, math.floor(seconds/3600), math.floor(seconds%3600/60))
                end
                return ("01-%02d"):format(day)
            end
            time = function(value)
                if type(value) == "table" then
                    return (value.day-1)*86400 + (value.hour or 0)*3600 + (value.min or 0)*60 + (value.sec or 0)
                end
                return testNow
            end
        """)
        self.lua.globals().WuxianCraftDB = self.lua.table()
        for name in ("WuxianCraft.lua", "Inventory.lua", "Business.lua"):
            with io.open(os.path.join(ADDON, name), encoding="utf-8") as handle:
                namespace = self.lua.table() if name == "WuxianCraft.lua" else self.lua.globals().WoWBridgeNS["WuxianCraft"]
                self.lua.execute(handle.read(), "WuxianCraft", namespace)
        self.ns = self.lua.globals().WoWBridgeNS["WuxianCraft"]
        self.lua.globals().ns = self.ns
        self.business = self.ns.Business

    def make_run(self, lot_id=1, item_id=200, quantity=2, at=NOW-3600, total=200,
            known=None, remaining=2, remaining_cost=200, operation=10, recipe=500,
            evidence=True, unit="auto", crit=False, multicraft=0, bonus=False):
        if unit == "auto":
            unit = total / quantity if total is not None else None
        ev = None
        if evidence:
            ev = self.lua.table(type="craft_result", recipeID=recipe, operationID=operation,
                                itemGUID="Item-1-0-1", knownConsumedCost=known,
                                costComplete=total is not None, isCrit=crit,
                                multicraft=multicraft, bonusCraft=bonus)
        return self.lua.table(id=lot_id, itemID=item_id, quantity=quantity, remaining=remaining,
                              time=at, source="crafted", unitCost=unit, totalCost=total,
                              remainingCost=remaining_cost, evidence=ev)

    def consume(self, entry_id=1, item_id=13468, quantity=2, at=NOW-3600, known=200,
                total=None, complete=True, operation=10, recipe=500, output=200,
                output_quantity=2):
        return self.lua.table(id=entry_id, type="craft_consume", itemID=item_id, quantity=quantity,
                              knownCost=known, totalCost=total, costComplete=complete,
                              time=at, craftOperationID=operation,
                              evidence=self.lua.table(type="craft_consumption", recipeID=recipe,
                                  operationID=operation, outputItemID=output, outputQuantity=output_quantity))

    def report(self, runs=(), consumes=(), now=NOW):
        char = self.lua.table(lots=self.lua.table(*runs), entries=self.lua.table(*consumes))
        return self.business.ProductionReport(char, now)

    def test_report_keeps_all_valid_crafted_runs_and_exact_cost_semantics(self):
        complete = self.make_run(lot_id=1, remaining=0, remaining_cost=0, crit=True)
        incomplete = self.make_run(lot_id=2, item_id=300, total=None, known=75, remaining=1,
                              remaining_cost=None, operation=11)
        legacy = self.make_run(lot_id=3, item_id=400, total=400, remaining=0, remaining_cost=0,
                          operation=None, evidence=False)
        bonus = self.make_run(lot_id=4, item_id=600, total=300, multicraft=2, operation=12)
        manual = self.make_run(lot_id=5, item_id=200)
        manual["source"] = "manual"
        dirty_item = self.make_run(lot_id=6, item_id=None)
        dirty_quantity = self.make_run(lot_id=7, quantity=0, unit=None)
        report = self.report((complete, incomplete, legacy, bonus, manual, dirty_item, dirty_quantity))
        self.assertEqual(len(report["runs"]), 4)
        first = report["runs"][1]
        self.assertEqual((first["id"], first["remaining"], first["knownCost"]), (1, 0, 200))
        self.assertEqual((first["recipeID"], first["operationID"], first["itemGUID"]), (500, 10, "Item-1-0-1"))
        self.assertTrue(first["costComplete"])
        self.assertTrue(first["isCrit"])
        self.assertFalse(first["bonus"])
        second = report["runs"][2]
        self.assertFalse(second["costComplete"])
        self.assertEqual(second["knownCost"], 75)
        self.assertIsNone(second["unitCost"])
        self.assertIsNone(second["remainingCost"])
        self.assertTrue(report["runs"][3]["costComplete"], "old crafted lots without evidence remain valid")
        self.assertTrue(report["runs"][4]["bonus"])
        self.assertEqual(report["runs"][1]["name"], "成品甲")
        self.assertIn("只读", report["readOnly"] and "只读" or "")

    def test_instock_metric_includes_known_remaining_cost_and_unknown_batches(self):
        report = self.report((
            self.make_run(lot_id=1, quantity=4, total=400, remaining=3, remaining_cost=300),
            self.make_run(lot_id=2, item_id=300, total=None, known=50, remaining=2, remaining_cost=None, operation=11),
            self.make_run(lot_id=3, item_id=400, total=100, remaining=0, remaining_cost=0, operation=12),
        ))
        metric = self.business.ProductionMetric(report)
        self.assertEqual(metric["total"]["count"], 3)
        self.assertEqual(metric["knownCost"], 550)
        self.assertEqual(metric["instock"]["count"], 2)
        self.assertEqual(metric["instock"]["quantity"], 5)
        self.assertEqual(metric["instock"]["knownCost"], 300)
        self.assertEqual(metric["instock"]["unknownCount"], 1)
        self.assertEqual(metric["counts"]["incomplete"], 1)

    def test_operation_match_uses_recipe_output_and_quantity_not_operation_alone(self):
        runs = (
            self.make_run(lot_id=1, item_id=200, quantity=2, operation=99, recipe=500),
            self.make_run(lot_id=2, item_id=300, quantity=1, operation=99, recipe=501,
                     at=NOW-3599, total=100, remaining=1),
        )
        consumes = (
            self.consume(entry_id=1, item_id=13468, operation=99, recipe=500, output=200, output_quantity=2, known=120),
            self.consume(entry_id=2, item_id=300, operation=99, recipe=501, output=300, output_quantity=1, known=80),
        )
        report = self.report(runs, consumes)
        first, second = report["runs"][1], report["runs"][2]
        self.assertEqual(first["materialsMatched"], 1)
        self.assertEqual(first["materials"][1]["itemID"], 13468)
        self.assertEqual(first["materialsSum"], 120)
        self.assertEqual(second["materials"][1]["itemID"], 300)
        self.assertEqual(second["materialsSum"], 80)
        self.assertEqual(report["unmatchedConsumeCount"], 0)

    def test_legacy_same_second_match_is_greedy_and_each_consume_has_one_run(self):
        run1 = self.make_run(lot_id=1, operation=None, at=NOW-500, total=200)
        run2 = self.make_run(lot_id=2, operation=None, at=NOW-500, total=200)
        run2["evidence"]["operationID"] = None
        run1["evidence"]["operationID"] = None
        consume = self.consume(entry_id=8, operation=None, at=NOW-500, known=120)
        consume["craftOperationID"] = None
        consume["evidence"]["operationID"] = None
        report = self.report((run2, run1), (consume,))
        ordered = sorted(report["runs"].values(), key=lambda row: row["id"])
        self.assertEqual(ordered[0]["materialsMatched"], 1)
        self.assertEqual(ordered[1]["materialsMatched"], 0)
        self.assertTrue(ordered[1]["materialsMissing"])
        self.assertEqual(report["unmatchedConsumeCount"], 0)

    def test_zero_operation_batches_only_match_same_second_consumes(self):
        runs = (
            self.make_run(lot_id=1, at=NOW-3600, total=180, operation=0),
            self.make_run(lot_id=2, at=NOW-3000, total=90, operation=0),
            self.make_run(lot_id=3, at=NOW-2400, total=60, operation=0),
            self.make_run(lot_id=4, at=NOW-1800, total=40, operation=0),
        )
        consumes = (
            self.consume(entry_id=1, item_id=13468, at=NOW-3600, known=100, operation=0),
            self.consume(entry_id=2, item_id=13469, at=NOW-3600, known=50, operation=0),
            self.consume(entry_id=3, item_id=13470, at=NOW-3600, known=30, operation=0),
            self.consume(entry_id=4, item_id=13468, at=NOW-3000, known=70, operation=0),
            self.consume(entry_id=5, item_id=13469, at=NOW-3000, known=20, operation=0),
            self.consume(entry_id=6, item_id=13468, at=NOW-2400, known=10, operation=0),
            self.consume(entry_id=7, item_id=13469, at=NOW-2400, known=20, operation=0),
            self.consume(entry_id=8, item_id=13470, at=NOW-2400, known=30, operation=0),
            self.consume(entry_id=9, item_id=13468, at=NOW-1800, known=40, operation=0),
        )
        report = self.report(runs, consumes)
        expected = {1: (3, 180), 2: (2, 90), 3: (3, 60), 4: (1, 40)}
        by_id = {run["id"]: run for run in report["runs"].values()}
        for run_id, (matched, total) in expected.items():
            run = by_id[run_id]
            self.assertIsNone(run["operationID"])
            self.assertEqual(run["materialsMatched"], matched)
            self.assertEqual(run["materialsSum"], total)
            self.assertEqual(run["materialsCostDelta"], 0)
            self.assertFalse(run["materialsMismatch"])
            self.assertFalse(run["materialsMissing"])
        self.assertEqual(report["unmatchedConsumeCount"], 0)
        assigned = {entry["matchedRunID"] for entry in report["consumes"].values()}
        self.assertEqual(assigned, {1, 2, 3, 4})

    def test_invalid_operation_ids_are_treated_as_missing_for_runs_and_consumes(self):
        for raw in (0, "0", " 0 ", -1, "-5", "", "   ", None):
            with self.subTest(operation=raw):
                early = self.make_run(lot_id=1, at=NOW-500, total=100, operation=raw)
                late = self.make_run(lot_id=2, at=NOW-400, total=100, operation=raw)
                same = self.consume(entry_id=1, at=NOW-500, known=100, operation=raw)
                later = self.consume(entry_id=2, at=NOW-300, known=50, operation=raw)
                report = self.report((early, late), (same, later))
                first, second = report["runs"][1], report["runs"][2]
                self.assertIsNone(first["operationID"])
                self.assertIsNone(second["operationID"])
                self.assertEqual(first["materialsMatched"], 1)
                self.assertEqual(first["materialsSum"], 100)
                self.assertEqual(first["materialsCostDelta"], 0)
                self.assertEqual(second["materialsMatched"], 0)
                self.assertTrue(second["materialsMissing"])
                self.assertEqual(report["unmatchedConsumeCount"], 1)
                self.assertEqual(report["consumes"][1]["matchedRunID"], 1)
                self.assertIsNone(report["consumes"][2]["matchedRunID"])

    def test_positive_and_non_numeric_string_operation_ids_remain_valid(self):
        too_long = "x" * 129
        runs = (
            self.make_run(lot_id=1, at=NOW-500, total=200, operation=42),
            self.make_run(lot_id=2, at=NOW-500, total=150, operation="craft-op-abc"),
            self.make_run(lot_id=3, at=NOW-500, total=120, operation="7"),
            self.make_run(lot_id=4, at=NOW-500, total=110, operation=8),
            self.make_run(lot_id=5, at=NOW-500, total=100, operation=too_long),
        )
        consumes = (
            self.consume(entry_id=1, item_id=13468, at=NOW-900, known=200, operation=42),
            self.consume(entry_id=2, item_id=13469, at=NOW-900, known=150, operation="craft-op-abc"),
            self.consume(entry_id=3, item_id=13470, at=NOW-900, known=120, operation=7),
            self.consume(entry_id=4, item_id=13471, at=NOW-900, known=110, operation="8"),
            self.consume(entry_id=5, item_id=13472, at=NOW-900, known=100, operation=too_long),
        )
        report = self.report(runs, consumes)
        by_id = {run["id"]: run for run in report["runs"].values()}
        self.assertEqual(by_id[1]["operationID"], 42)
        self.assertEqual(by_id[2]["operationID"], "craft-op-abc")
        self.assertEqual(by_id[3]["operationID"], 7)
        self.assertEqual(by_id[4]["operationID"], 8)
        self.assertIsNone(by_id[5]["operationID"])
        for run_id in (1, 2, 3, 4):
            self.assertEqual(by_id[run_id]["materialsMatched"], 1)
            self.assertEqual(by_id[run_id]["materialsCostDelta"], 0)
        self.assertEqual(by_id[5]["materialsMatched"], 0)
        self.assertTrue(by_id[5]["materialsMissing"])
        self.assertEqual(report["unmatchedConsumeCount"], 1)

    def test_batch_226_shape_does_not_swallow_many_legacy_consumes(self):
        batch_226 = self.make_run(lot_id=226, at=NOW-4000, total=1829, operation=0,
                                  recipe=600, item_id=300, quantity=1, remaining=0, remaining_cost=0)
        batch_308 = self.make_run(lot_id=308, at=NOW-3000, total=1375, operation=0,
                                  recipe=600, item_id=300, quantity=1, remaining=0, remaining_cost=0)
        legacy = [
            self.consume(entry_id=index, item_id=13468, quantity=1, at=NOW-8000 + index * 7,
                         known=900 + index, operation=0, recipe=600, output=300, output_quantity=1)
            for index in range(1, 41)
        ]
        same_second = [
            self.consume(entry_id=41, item_id=13468, quantity=1, at=NOW-3000, known=1180,
                         operation=0, recipe=600, output=300, output_quantity=1),
            self.consume(entry_id=42, item_id=13469, quantity=1, at=NOW-3000, known=155,
                         operation=0, recipe=600, output=300, output_quantity=1),
            self.consume(entry_id=43, item_id=13470, quantity=1, at=NOW-3000, known=40,
                         operation=0, recipe=600, output=300, output_quantity=1),
        ]
        report = self.report((batch_226, batch_308), legacy + same_second)
        by_id = {run["id"]: run for run in report["runs"].values()}
        broken = by_id[226]
        self.assertEqual(broken["materialsMatched"], 0)
        self.assertTrue(broken["materialsMissing"])
        self.assertIsNone(broken["materialsSum"])
        self.assertIsNone(broken["materialsCostDelta"])
        fixed = by_id[308]
        self.assertEqual(fixed["materialsMatched"], 3)
        self.assertEqual(fixed["materialsSum"], 1375)
        self.assertEqual(fixed["materialsCostDelta"], 0)
        self.assertFalse(fixed["materialsMismatch"])
        self.assertEqual(report["unmatchedConsumeCount"], 40)

    def test_unmatched_consumes_stay_in_global_mix_and_batch_cost_wins_delta(self):
        run = self.make_run(lot_id=1, total=1000, known=1000)
        matched = self.consume(entry_id=1, quantity=1, known=600)
        second = self.consume(entry_id=2, item_id=300, quantity=1, known=200)
        unmatched = self.consume(entry_id=3, item_id=500, quantity=4, at=NOW-400, known=300,
                                 operation=999, output=400)
        report = self.report((run,), (matched, second, unmatched))
        built = report["runs"][1]
        self.assertEqual(built["materialsMatched"], 2)
        self.assertEqual(built["materialsSum"], 800)
        self.assertEqual(built["materialsCostDelta"], 200)
        self.assertTrue(built["materialsMismatch"])
        self.assertEqual(report["unmatchedConsumeCount"], 1)
        mix = self.business.ProductionMix(report, NOW)
        self.assertEqual(mix["knownCost"], 1100)
        self.assertEqual([row["itemID"] for row in mix["rows"].values()], [13468, 500, 300])

    def test_calendar_boundaries_daily_order_and_weighted_trend(self):
        runs = (
            self.make_run(lot_id=1, at=RECENT_START, quantity=2, total=400),
            self.make_run(lot_id=2, at=TODAY+86399, quantity=2, total=200, operation=11),
            self.make_run(lot_id=3, at=TODAY+86400, quantity=1, total=999, operation=12),
            self.make_run(lot_id=4, at=PREVIOUS_START, quantity=2, total=200, operation=13),
            self.make_run(lot_id=5, at=RECENT_START-1, quantity=2, total=None, known=200, operation=14),
            self.make_run(lot_id=6, at=PREVIOUS_START-1, quantity=1, total=999, operation=15),
        )
        report = self.report(runs)
        windows = self.business.ProductionWindows(NOW)
        self.assertEqual(windows["todayStart"], TODAY)
        self.assertEqual(windows["recentStart"], RECENT_START)
        self.assertEqual(windows["recentEnd"], TODAY+86400)
        self.assertEqual(windows["previousStart"], PREVIOUS_START)
        self.assertEqual(windows["previousEnd"], RECENT_START)
        metric = self.business.ProductionMetric(report)
        self.assertEqual(metric["recent"]["count"], 2)
        self.assertEqual(metric["previous"]["count"], 2)
        self.assertEqual(metric["previous"]["incomplete"], 1)
        daily = self.business.ProductionDaily(report, NOW)
        self.assertEqual(len(daily["days"]), 7)
        self.assertEqual(daily["days"][1]["start"], RECENT_START)
        self.assertEqual(daily["days"][7]["start"], TODAY)
        self.assertTrue(daily["days"][7]["today"])
        self.assertEqual(daily["days"][1]["count"], 1)
        self.assertEqual(daily["days"][7]["count"], 1)
        self.assertEqual(daily["days"][1]["label"], "01-19")
        trend = self.business.ProductionTrend(report, NOW)
        self.assertAlmostEqual(trend["currentUnit"], 150)
        self.assertAlmostEqual(trend["previousUnit"], 100)
        self.assertAlmostEqual(trend["pct"], 50)
        self.assertEqual(trend["direction"], "up")

    def test_trend_excludes_incomplete_and_reports_insufficient_samples(self):
        current = self.make_run(lot_id=1, at=NOW-100, quantity=2, total=200)
        previous = self.make_run(lot_id=2, at=PREVIOUS_START, quantity=2, total=None, known=100, operation=11)
        trend = self.business.ProductionTrend(self.report((current, previous)), NOW)
        self.assertEqual(trend["currentUnit"], 100)
        self.assertIsNone(trend["previousUnit"])
        self.assertIsNone(trend["pct"])
        self.assertTrue(trend["insufficient"])
        empty = self.business.ProductionTrend(self.report(), NOW)
        self.assertTrue(empty["insufficient"])

    def test_row_change_uses_previous_complete_run_of_same_item_and_id_tiebreak(self):
        runs = (
            self.make_run(lot_id=1, at=100, quantity=1, total=100),
            self.make_run(lot_id=2, at=200, quantity=1, total=None, known=80, operation=11),
            self.make_run(lot_id=3, at=200, quantity=1, total=90, operation=12),
            self.make_run(lot_id=4, at=200, quantity=1, total=95, operation=13),
            self.make_run(lot_id=5, item_id=300, at=300, quantity=1, total=1, operation=14),
        )
        report = self.report(runs)
        by_id = {row["id"]: row for row in report["runs"].values()}
        self.assertEqual(by_id[3]["previousRun"]["id"], 1)
        self.assertAlmostEqual(by_id[3]["changePct"], -10)
        self.assertEqual(by_id[3]["changeDirection"], "down")
        self.assertEqual(by_id[4]["previousRun"]["id"], 3)
        self.assertEqual(by_id[2]["previousRun"]["id"], 1)
        self.assertIsNone(by_id[2]["changePct"])
        self.assertIsNone(by_id[5]["previousRun"])
        conclusion = self.business.ProductionRowConclusion(by_id[3], by_id[1])
        self.assertIn("↓10.0%", conclusion["text"])
        self.assertEqual(conclusion["tone"], "good")

    def test_mix_top_five_other_sort_ties_share_and_incomplete_count(self):
        costs = (500, 400, 300, 200, 100, 100, 50)
        consumes = []
        for index, cost in enumerate(costs, 1):
            consumes.append(self.consume(entry_id=index, item_id=100+index, quantity=index,
                                         known=cost, operation=1000+index,
                                         complete=index != 7))
        mix = self.business.ProductionMix(self.report((), consumes), NOW)
        self.assertEqual(mix["knownCost"], 1650)
        self.assertEqual(mix["incompleteCount"], 1)
        self.assertEqual(mix["completeCount"], 6)
        self.assertEqual(len(mix["rows"]), 6)
        self.assertEqual([row["itemID"] for row in list(mix["rows"].values())[:5]], [101, 102, 103, 104, 105])
        other = mix["rows"][6]
        self.assertTrue(other["other"])
        self.assertEqual(other["knownCost"], 150)
        self.assertEqual(other["quantity"], 13)
        self.assertAlmostEqual(mix["rows"][1]["sharePct"], 500/1650*100)
        five = self.business.ProductionMix(self.report((), consumes[:5]), NOW)
        self.assertEqual(len(five["rows"]), 5)
        self.assertFalse(any(row["other"] for row in five["rows"].values()))
        zero = self.business.ProductionMix(self.report((), (self.consume(known=0, complete=False),)), NOW)
        self.assertEqual(zero["knownCost"], 0)
        self.assertEqual(len(zero["rows"]), 0)
        self.assertEqual(zero["incompleteCount"], 1)

    def test_view_counts_filters_and_sold_out_history(self):
        runs = (
            self.make_run(lot_id=1, at=NOW-100, remaining=0, remaining_cost=0),
            self.make_run(lot_id=2, at=NOW-200, item_id=300, total=None, known=50, remaining=2,
                     remaining_cost=None, operation=11),
            self.make_run(lot_id=3, at=PREVIOUS_START, item_id=400, remaining=1, operation=12),
        )
        view = self.business.ProductionView(self.report(runs), self.lua.table(filter="all", sort="time", desc=True, page=1))
        self.assertEqual(view["counts"]["all"], 3)
        self.assertEqual(view["counts"]["recent"], 2)
        self.assertEqual(view["counts"]["incomplete"], 1)
        self.assertEqual(view["counts"]["instock"], 2)
        self.assertEqual([row["id"] for row in view["rows"].values()], [1, 2, 3])
        incomplete = self.business.ProductionView(self.report(runs), self.lua.table(filter="incomplete", sort="time", desc=True, page=9))
        self.assertEqual(incomplete["total"], 1)
        self.assertEqual(incomplete["page"], 1)
        self.assertEqual(incomplete["counts"]["all"], 3)
        instock = self.business.ProductionView(self.report(runs), self.lua.table(filter="instock"))
        self.assertEqual([row["id"] for row in instock["rows"].values()], [2, 3])

    def test_view_sort_nil_last_direction_total_remaining_and_deterministic_ties(self):
        runs = (
            self.make_run(lot_id=1, at=100, quantity=1, total=100, remaining=2),
            self.make_run(lot_id=2, at=200, quantity=1, total=None, known=50, remaining=0, operation=11),
            self.make_run(lot_id=3, at=200, quantity=1, total=300, remaining=1, operation=12),
            self.make_run(lot_id=4, at=200, quantity=1, total=300, remaining=1, operation=13),
        )
        report = self.report(runs)
        for desc in (True, False):
            with self.subTest(desc=desc):
                view = self.business.ProductionView(report, self.lua.table(sort="unitCost", desc=desc))
                self.assertEqual([row["id"] for row in view["rows"].values()],
                                 [4, 3, 1, 2] if desc else [1, 4, 3, 2], "nil unit cost is always last")
        total = self.business.ProductionView(report, self.lua.table(sort="totalCost", desc=True))
        self.assertEqual([row["id"] for row in total["rows"].values()], [4, 3, 1, 2])
        remaining = self.business.ProductionView(report, self.lua.table(sort="remaining", desc=False))
        self.assertEqual([row["id"] for row in remaining["rows"].values()], [2, 4, 3, 1])
        time_view = self.business.ProductionView(report, self.lua.table(sort="time", desc=True))
        self.assertEqual([row["id"] for row in time_view["rows"].values()], [4, 3, 2, 1])
        asc = self.business.ProductionView(report, self.lua.table(sort="totalCost", desc=False))
        self.assertEqual(asc["rows"][1]["knownCost"], 50)

    def test_view_seven_rows_per_page_clamps_and_has_filter_empty_text(self):
        runs = [self.make_run(lot_id=index, at=index, operation=index) for index in range(1, 23)]
        report = self.report(runs)
        view = self.business.ProductionView(report, self.lua.table(page=99, sort="time", desc=True))
        self.assertEqual(view["pageCount"], 4)
        self.assertEqual(view["page"], 4)
        self.assertEqual(len(view["rows"]), 1)
        self.assertEqual((view["from"], view["to"]), (22, 22))
        first = self.business.ProductionView(report, self.lua.table(page=1))
        self.assertEqual(len(first["rows"]), 7)
        for filter_key, phrase in (("all", "暂无制作记录"), ("recent", "近7日暂无制作记录"),
                                   ("incomplete", "暂无成本未完整批次"), ("instock", "暂无剩余在库制作批次")):
            with self.subTest(filter=filter_key):
                empty = self.business.ProductionView(self.report(), self.lua.table(filter=filter_key))
                self.assertEqual(empty["pageCount"], 1)
                self.assertIn(phrase, empty["emptyText"])

    def test_conclusion_empty_incomplete_insufficient_and_historical_branches(self):
        empty = self.business.ProductionConclusion(self.report(), NOW)
        self.assertEqual(empty["title"], "暂无制作记录")
        self.assertEqual(empty["tone"], "warning")
        incomplete = self.business.ProductionConclusion(self.report((
            self.make_run(lot_id=1, total=None, known=50),
        )), NOW)
        self.assertIn("1 次成本未完整", incomplete["title"])
        self.assertIn("不计入单件趋势", incomplete["detail"])
        self.assertEqual(incomplete["tone"], "warning")
        insufficient = self.business.ProductionConclusion(self.report((
            self.make_run(lot_id=1, total=100),
        )), NOW)
        self.assertIn("单件成本趋势 —", insufficient["title"])
        self.assertEqual(insufficient["detail"], "完整批次不足，无法比较单件成本")
        historical = self.business.ProductionConclusion(self.report((
            self.make_run(lot_id=1, at=PREVIOUS_START, total=100),
        )), NOW)
        self.assertIn("近7日无制作 · 累计 1 次", historical["title"])
        self.assertIn("不生成生产计划", historical["detail"])
        self.assertEqual(historical["tone"], "net")

    def test_conclusion_and_kpis_cover_down_up_flat_and_no_records(self):
        for current_total, expected_arrow, expected_tone in ((90, "↓10.0%", "good"),
                                                              (110, "↑10.0%", "serious"),
                                                              (100, "→0.0%", "net")):
            with self.subTest(total=current_total):
                report = self.report((
                    self.make_run(lot_id=1, at=NOW-100, quantity=1, total=current_total),
                    self.make_run(lot_id=2, at=PREVIOUS_START, quantity=1, total=100, operation=11),
                ), (self.consume(entry_id=1, known=current_total),))
                conclusion = self.business.ProductionConclusion(report, NOW)
                self.assertIn(expected_arrow, conclusion["title"])
                self.assertEqual(conclusion["tone"], expected_tone)
                self.assertIn("在库制作成本", conclusion["detail"])
                kpis = self.business.ProductionKPIs(report, NOW)
                self.assertEqual(kpis[1]["value"], "1 次 · 1 件")
                self.assertIn("累计2次", kpis[1]["sub"])
                self.assertIn("完整1/未完整0 · 未知不按0", kpis[2]["sub"])
                self.assertEqual(kpis[3]["value"], expected_arrow)
                self.assertIn("近7日", kpis[3]["sub"])
                self.assertIn("剩余2批", kpis[4]["sub"])
        no_records = self.business.ProductionKPIs(self.report(), NOW)
        self.assertEqual(no_records[1]["value"], "—")
        self.assertEqual(no_records[1]["sub"], "暂无记录")
        self.assertEqual(no_records[3]["sub"], "完整批次不足")

    def test_report_and_view_are_read_only_without_get_inventory_char(self):
        self.lua.execute("ns.GetInventoryChar = function() error('must not initialize inventory') end")
        before = self.lua.eval("WuxianCraftDB.inventory")
        self.assertIsNone(before)
        report = self.ns.GetProductionReadOnlyReport(NOW)
        self.assertEqual(len(report["runs"]), 0)
        self.business.ProductionView(report, self.lua.table())
        self.assertIsNone(self.lua.eval("WuxianCraftDB.inventory"))

    def test_300_runs_900_consumes_report_and_view_stay_inside_budget(self):
        self.lua.execute(r"""
            local lots, entries = {}, {}
            for index = 1, 300 do
                local at = testNow - (index % 20) * 3600
                lots[index] = {id=index,itemID=200,quantity=2,remaining=index%3,time=at,source="crafted",
                    unitCost=100,totalCost=200,remainingCost=100,evidence={type="craft_result",recipeID=500,
                    operationID=index,costComplete=true,knownConsumedCost=200}}
                for reagent = 1, 3 do
                    local id = (index-1)*3+reagent
                    entries[id] = {id=id,type="craft_consume",itemID=13468+reagent,quantity=1,knownCost=50,
                        costComplete=true,time=at,craftOperationID=index,evidence={recipeID=500,operationID=index,
                        outputItemID=200,outputQuantity=2}}
                end
            end
            budgetChar = {lots=lots,entries=entries}
            local started = os.clock()
            budgetReport = ns.Business.ProductionReport(budgetChar, testNow)
            budgetView = ns.Business.ProductionView(budgetReport, {filter="all",sort="time",desc=true,page=1})
            productionElapsed = os.clock() - started
        """)
        self.assertEqual(len(self.lua.globals().budgetReport["runs"]), 300)
        self.assertEqual(len(self.lua.globals().budgetView["rows"]), 7)
        self.assertLess(self.lua.globals().productionElapsed, .100)

    def test_300_zero_operation_runs_and_900_consumes_stay_inside_budget(self):
        self.lua.execute(r"""
            local lots, entries = {}, {}
            for index = 1, 300 do
                local at = testNow - index * 60
                lots[index] = {id=index,itemID=200,quantity=2,remaining=0,time=at,source="crafted",
                    unitCost=150,totalCost=300,remainingCost=0,evidence={type="craft_result",recipeID=500,
                    operationID=0,costComplete=true,knownConsumedCost=300}}
                for reagent = 1, 3 do
                    local id = (index-1)*3+reagent
                    entries[id] = {id=id,type="craft_consume",itemID=13468+reagent,quantity=1,knownCost=100,
                        costComplete=true,time=at,craftOperationID=0,evidence={recipeID=500,operationID=0,
                        outputItemID=200,outputQuantity=2}}
                end
            end
            local legacyChar = {lots=lots,entries=entries}
            local started = os.clock()
            legacyReport = ns.Business.ProductionReport(legacyChar, testNow)
            legacyView = ns.Business.ProductionView(legacyReport, {filter="all",sort="time",desc=true,page=1})
            legacyElapsed = os.clock() - started
            legacyMatchedRuns, legacyUnmatched = 0, legacyReport.unmatchedConsumeCount
            for _, run in ipairs(legacyReport.runs) do
                if run.materialsMatched == 3 and run.materialsSum == 300 and run.materialsCostDelta == 0 then
                    legacyMatchedRuns = legacyMatchedRuns + 1
                end
            end
        """)
        self.assertEqual(len(self.lua.globals().legacyReport["runs"]), 300)
        self.assertEqual(len(self.lua.globals().legacyView["rows"]), 7)
        self.assertEqual(self.lua.globals().legacyMatchedRuns, 300)
        self.assertEqual(self.lua.globals().legacyUnmatched, 0)
        self.assertLess(self.lua.globals().legacyElapsed, .100)


@unittest.skipIf(LuaRuntime is None, "install lupa to execute Lua")
class ProductionWorkflowTests(unittest.TestCase):
    def setUp(self):
        self.lua = LuaRuntime(unpack_returned_tuples=True)
        self.lua.execute(GEOMETRY_STUBS)
        self.lua.execute(FIXTURES)
        self.lua.execute(TIMER_STUBS)
        self.lua.globals().WuxianCraftDB = self.lua.table()
        for name in ("WuxianCraft.lua", "Inventory.lua", "Business.lua", "BusinessUI.lua", "Workflow.lua"):
            with io.open(os.path.join(ADDON, name), encoding="utf-8") as handle:
                namespace = self.lua.table() if name == "WuxianCraft.lua" else self.lua.globals().WoWBridgeNS["WuxianCraft"]
                self.lua.execute(handle.read(), "WuxianCraft", namespace)
        self.ns = self.lua.globals().WoWBridgeNS["WuxianCraft"]
        self.lua.globals().ns = self.ns
        self.lua.globals().testNow = NOW
        self.lua.execute(r"""
            time = function(value)
                if type(value) == "table" then return (value.day-1)*86400 end
                return testNow
            end
            date = function(fmt, value)
                local day = math.floor(value/86400)+1
                if fmt == "*t" then return {year=1970,month=1,day=day,hour=0,min=0,sec=0} end
                if fmt == "%m-%d %H:%M" then return ("01-%02d 12:00"):format(day) end
                return ("01-%02d"):format(day)
            end
            local lots, entries = {}, {}
            for index = 1, 15 do
                local complete = index ~= 2
                lots[index] = {id=index,itemID=200,quantity=2,remaining=index==3 and 0 or 1,
                    time=testNow-index*60,source="crafted",unitCost=complete and 100 or nil,
                    totalCost=complete and 200 or nil,remainingCost=complete and 100 or nil,
                    evidence={type="craft_result",recipeID=500,operationID=index,costComplete=complete,
                        knownConsumedCost=complete and 200 or 50,isCrit=index==1,multicraft=index==1 and 1 or 0}}
                entries[index] = {id=index,type="craft_consume",itemID=13468,quantity=2,knownCost=complete and 200 or 50,
                    costComplete=complete,time=testNow-index*60,craftOperationID=index,
                    evidence={recipeID=500,operationID=index,outputItemID=200,outputQuantity=2}}
            end
            productionChar = ns.PeekInventoryChar()
            productionChar.lots, productionChar.entries = lots, entries
            ns.PeekInventoryChar = function() return productionChar end
        """)

    def command(self, text):
        self.lua.globals().SlashCmdList["WUXIANCRAFT"](text)

    @staticmethod
    def click(button):
        button.GetScript(button, "OnClick")(button)

    def test_production_ui_filters_sorts_paginates_and_shows_all_history(self):
        self.command("生产")
        frame = self.ns.window.produceFrame
        self.assertEqual(len(frame.rows), 12)
        self.assertEqual(len(list(frame.chips.values())), 4)
        self.assertEqual(frame.pageText.GetText(frame.pageText), "1/2")
        self.assertEqual(frame.rows[1].productionRun["id"], 1)
        self.assertIn("暴击", frame.rows[1].fs["status"].GetText(frame.rows[1].fs["status"]))
        self.assertIn("额外", frame.rows[1].fs["status"].GetText(frame.rows[1].fs["status"]))
        self.click(frame.next)
        self.assertEqual(self.ns.productionView["page"], 2)
        self.assertEqual(frame.pageText.GetText(frame.pageText), "2/2")
        self.click(frame.chips["incomplete"])
        self.assertEqual(self.ns.productionView["page"], 1)
        self.assertEqual(frame.rows[1].productionRun["id"], 2)
        self.assertEqual(frame.pageText.GetText(frame.pageText), "1/1")
        self.assertIn("—", frame.rows[1].fs["unitCost"].GetText(frame.rows[1].fs["unitCost"]))
        self.click(frame.headers["totalCost"])
        self.assertEqual(self.ns.productionView["sort"], "totalCost")
        self.assertTrue(self.ns.productionView["desc"])
        self.click(frame.headers["totalCost"])
        self.assertFalse(self.ns.productionView["desc"])
        self.click(frame.sortReset)
        self.assertEqual(self.ns.productionView["sort"], "time")
        self.assertTrue(self.ns.productionView["desc"])
        self.click(frame.chips["all"])
        self.ns.productionView["page"] = 99
        self.ns.Render()
        self.assertEqual(self.ns.productionView["page"], 2)
        self.click(frame.pickButton)
        self.assertEqual(self.ns.mode, "craft")

    def test_production_hover_card_has_materials_badges_delta_and_read_only_lifecycle(self):
        self.command("生产")
        frame = self.ns.window.produceFrame
        before = self.lua.eval("#productionChar.entries")
        row = frame.rows[1]
        row.GetScript(row, "OnEnter")(row)
        card = self.ns.card
        self.assertTrue(card.IsShown(card))
        self.assertIn("成品甲", card.title.GetText(card.title))
        self.assertIn("成本完整", card.badges.GetText(card.badges))
        texts = [card.texts[index].fs.GetText(card.texts[index].fs) for index in range(1, int(card._ti)+1)]
        texts += [card.bars[index].lbl.GetText(card.bars[index].lbl) for index in range(1, int(card._bi)+1)]
        texts += [card.bars[index].val.GetText(card.bars[index].val) for index in range(1, int(card._bi)+1)]
        joined = "\n".join(texts)
        self.assertIn("本次原料成本构成", joined)
        self.assertIn("黑莲花", joined)
        self.assertIn("制作完成自动归档", card.foot.GetText(card.foot))
        self.assertEqual(self.lua.eval("#productionChar.entries"), before)
        row.GetScript(row, "OnLeave")(row)
        self.assertFalse(card.IsShown(card))
        row.GetScript(row, "OnEnter")(row)
        self.click(frame.next)
        self.assertFalse(card.IsShown(card))
        self.ns.window.Hide(self.ns.window)
        self.assertFalse(card.IsShown(card))


class ProductionStaticTests(unittest.TestCase):
    def test_no_new_persistence_events_or_protected_actions(self):
        with io.open(os.path.join(ADDON, "WuxianCraft.toc"), encoding="utf-8") as handle:
            toc = handle.read()
        self.assertEqual(toc.count("## SavedVariables:"), 1)
        self.assertIn("## SavedVariables: WuxianCraftDB", toc)
        with io.open(os.path.join(ADDON, "Workflow.lua"), encoding="utf-8") as handle:
            workflow = handle.read()
        production = workflow.split("local function MakeProduce()", 1)[1].split("local function MakeReview()", 1)[0]
        self.assertNotIn("GetInventoryChar(", production)
        self.assertNotIn("GetInventoryReadOnlyReport(", production)
        for forbidden in ('RegisterEvent(', 'C_Timer', 'NewTicker', 'SetScript("OnUpdate"',
                          'CraftRecipe', 'RecraftRecipe', 'SendChatMessage', 'SendMail'):
            self.assertNotIn(forbidden, production)


if __name__ == "__main__":
    unittest.main()
