import io
import os
import unittest

try:
    from lupa import LuaRuntime
except ImportError:
    LuaRuntime = None

from test_inventory_p0 import FIXTURES
from test_inventory_ux import GEOMETRY_STUBS
from test_workshop_lua_errors import TIMER_STUBS

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
ADDON = os.path.join(ROOT, "AddOns", "WuxianCraft")


@unittest.skipIf(LuaRuntime is None, "install lupa to execute Lua")
class DashboardModelTests(unittest.TestCase):
    def setUp(self):
        self.lua = LuaRuntime(unpack_returned_tuples=True)
        self.lua.execute(GEOMETRY_STUBS)
        self.lua.execute(FIXTURES)
        self.lua.execute(TIMER_STUBS)
        self.lua.execute(r"""
            testNow = (27 - 1) * 86400 + 43200
            difftime = function(a, b) return a - b end
            date = function(fmt, value)
                if fmt == "*t" then return { year = 2026, month = 12, day = math.floor(value / 86400) + 1 } end
                return ("12-%02d"):format(math.floor(value / 86400) + 1)
            end
            time = function(value)
                if type(value) == "table" then return (value.day - 1) * 86400 end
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

    @staticmethod
    def text(value):
        return value.decode("utf-8") if isinstance(value, bytes) else value

    def test_calendar_buckets_use_natural_day_boundaries_and_keep_unknown_profit(self):
        self.lua.execute(r"""
            local noon = time({year=2026, month=12, day=27, hour=12, min=0, sec=0})
            local today = time({year=2026, month=12, day=27, hour=0, min=0, sec=0})
            calendarFixture = {
                {time=today-1, itemID=1, quantity=2, net=700, gross=800, fee=100,
                 knownCOGS=300, unknownQuantity=0, costComplete=true},
                {time=today, itemID=2, quantity=2, net=1000, gross=1100, fee=100,
                 knownCOGS=400, unknownQuantity=1, costComplete=false},
                {time=today-86400, itemID=3, quantity=1, net=200, gross=220, fee=20,
                 knownCOGS=50, unknownQuantity=0, costComplete=true},
                {time=today-6*86400+1, itemID=4, quantity=1, net=300, gross=330, fee=30,
                 knownCOGS=100, unknownQuantity=0, costComplete=true},
                {time=today-7*86400+1, itemID=5, quantity=1, net=400, gross=440, fee=40,
                 knownCOGS=100, unknownQuantity=0, costComplete=true},
                {time=today-13*86400+1, itemID=6, quantity=1, net=500, gross=550, fee=50,
                 knownCOGS=100, unknownQuantity=0, costComplete=true},
                {time=today-14*86400+1, itemID=7, quantity=1, net=9999, gross=10000, fee=1,
                 knownCOGS=1, unknownQuantity=0, costComplete=true},
            }
            model = ns.Business.CalendarReport(calendarFixture, noon, 7)
        """)
        model = self.lua.globals().model
        self.assertEqual([self.text(model["days"][i]["label"]) for i in range(1, 8)],
                         ["12-21", "12-22", "12-23", "12-24", "12-25", "12-26", "12-27"])
        self.assertNotIn("—", [self.text(model["days"][i]["label"]) for i in range(1, 8)])
        self.assertEqual(model["week"]["count"], 4)
        self.assertEqual(model["week"]["net"], 2200)
        self.assertEqual(model["week"]["unknownQuantity"], 1)
        self.assertFalse(model["week"]["costComplete"])
        self.assertIsNone(model["week"]["profit"])
        self.assertEqual(model["days"][7]["count"], 1)
        self.assertEqual(model["days"][7]["net"], 1000)
        self.assertEqual(model["days"][7]["knownProfit"], 600)
        self.assertEqual(model["days"][1]["count"], 1)
        self.assertIsNone(model["days"][7]["profit"])
        self.assertEqual(model["previousWeek"]["count"], 2)
        self.assertEqual(model["previousWeek"]["net"], 900)

    def test_week_semantics_are_unified_as_seven_natural_days_including_today(self):
        self.lua.execute(r"""
            local noon = time({year=2026, month=12, day=27, hour=12, min=0, sec=0})
            local start = time({year=2026, month=12, day=21, hour=0, min=0, sec=0})
            local sales = {
                {time=start, itemID=1, quantity=1, net=100, gross=110, fee=10,
                 knownCOGS=20, unknownQuantity=0, costComplete=true},
                {time=start-1, itemID=2, quantity=1, net=900, gross=990, fee=90,
                 knownCOGS=20, unknownQuantity=0, costComplete=true},
            }
            rolling = ns.Business.SummarizeSales(sales, "week", noon)
            natural = ns.Business.CalendarReport(sales, noon, 7)
        """)
        self.assertEqual(self.lua.globals().rolling["count"], 1)
        self.assertEqual(self.lua.globals().natural["week"]["count"], 1)
        self.assertEqual(self.lua.globals().natural["week"]["net"], 100)
        self.assertEqual(self.lua.globals().rolling["net"], 100)

    def test_no_sale_conclusion_has_priority_over_goal_and_never_requires_manual_entry(self):
        result = self.business.TodayConclusion(self.lua.table(count=0, net=0, costComplete=True), 10000000)
        self.assertEqual(result["kind"], "empty")
        self.assertIn("等待自动同步", self.text(result["title"]))
        self.assertIn("首单入账", self.text(result["detail"]))
        self.assertIn("手工入口仍可兜底", self.text(result["detail"]))
        self.assertNotIn("必须手工", self.text(result["detail"]))

    def test_goal_conclusions_keep_real_over_completion_gap_and_unknown_cost(self):
        met = self.business.TodayConclusion(self.lua.table(
            count=2, net=12500000, knownProfit=100, costComplete=False), 10000000)
        self.assertEqual(met["kind"], "met")
        self.assertIn("超额", self.text(met["title"]))
        self.assertIn("125.0%", self.text(met["detail"]))
        self.assertIn("成本未完整", self.text(met["detail"]))
        missing = self.business.TodayConclusion(self.lua.table(
            count=1, net=2500000, knownProfit=100, costComplete=True), 10000000)
        self.assertEqual(missing["kind"], "below")
        self.assertEqual(missing["gap"], 7500000)
        self.assertIn("25.0%", self.text(missing["detail"]))
        self.assertNotIn("还需", self.text(missing["detail"]), "without elapsed-time evidence do not forecast a deadline")

    def test_goal_progress_clamps_only_the_drawn_ratio(self):
        over = self.business.GoalProgress(150, 100)
        self.assertEqual(over["pct"], 150)
        self.assertEqual(over["ratio"], 1)
        self.assertTrue(over["exceeded"])
        self.assertEqual(over["gap"], 0)
        below = self.business.GoalProgress(-20, 100)
        self.assertEqual(below["ratio"], 0)
        self.assertEqual(below["pct"], -20)
        self.assertEqual(below["gap"], 120)
        empty = self.business.GoalProgress(1, 0)
        self.assertIsNone(empty["pct"])
        self.assertEqual(empty["ratio"], 0)

    def test_profit_composition_only_uses_complete_sales_and_coverage_counts_units(self):
        self.lua.execute(r"""
            composition = ns.Business.ProfitComposition({
                {itemID=1, quantity=4, gross=1000, fee=100, net=900, knownCOGS=500,
                 unknownQuantity=0, costComplete=true},
                {itemID=2, quantity=2, gross=500, fee=50, net=450, knownCOGS=150,
                 unknownQuantity=1, costComplete=false},
                {itemID=3, quantity=2, gross=500, fee=50, net=450, knownCOGS=150,
                 unknownQuantity=0, costComplete=true},
            })
        """)
        comp = self.lua.globals().composition
        self.assertEqual(comp["count"], 2)
        self.assertEqual(comp["knownCOGS"], 650)
        self.assertEqual(comp["fee"], 150)
        self.assertEqual(comp["knownProfit"], 700)
        self.assertEqual(comp["gross"], 1500)
        self.assertAlmostEqual(comp["segments"][1]["pct"], 650 / 1500 * 100)
        self.assertAlmostEqual(comp["segments"][2]["pct"], 10)
        self.assertAlmostEqual(comp["segments"][3]["pct"], 700 / 1500 * 100)
        self.assertEqual(comp["coverage"]["knownQuantity"], 7)
        self.assertEqual(comp["coverage"]["unknownQuantity"], 1)
        self.assertEqual(comp["coverage"]["pct"], 87.5)

    def test_negative_known_profit_is_retained_not_given_a_negative_bar_width(self):
        comp = self.business.ProfitComposition(self.lua.table(self.lua.table(
            itemID=1, quantity=1, gross=100, fee=10, net=90, knownCOGS=120,
            unknownQuantity=0, costComplete=True)))
        self.assertEqual(comp["knownProfit"], -30)
        self.assertTrue(comp["hasLoss"])
        self.assertEqual(comp["segments"], None)

    def test_sku_rank_excludes_unknown_cost_and_preserves_sign_ties_and_shares(self):
        rows = self.lua.table(
            self.lua.table(itemID=3, name="亏损", quantity=1, knownProfit=-50, profit=-50, costComplete=True),
            self.lua.table(itemID=2, name="并列乙", quantity=1, knownProfit=100, profit=100, costComplete=True),
            self.lua.table(itemID=1, name="并列甲", quantity=1, knownProfit=100, profit=100, costComplete=True),
            self.lua.table(itemID=4, name="未知", quantity=2, knownProfit=500, profit=None, costComplete=False))
        ranking = self.business.SKUProfitRanking(rows, 6)
        self.assertEqual([ranking["rows"][i]["itemID"] for i in (1, 2, 3)], [1, 2, 3])
        self.assertEqual(ranking["rows"][1]["value"], 100)
        self.assertEqual(ranking["rows"][3]["value"], -50)
        self.assertEqual(ranking["rows"][1]["sharePct"], 40)
        self.assertEqual(ranking["unknownCount"], 1)
        self.assertEqual(self.business.SKUProfitRanking(self.lua.table(rows[4]), 6)["rows"][1], None)

    def test_age_buckets_are_disjoint_at_existing_7_30_60_day_boundaries(self):
        lots = self.lua.table(*[
            self.lua.table(lotID=i + 1, ageDays=age, knownCost=cost, remaining=1)
            for i, (age, cost) in enumerate(((0, 1), (7, 2), (8, 4), (30, 8), (31, 16), (60, 32), (61, 64)))
        ] + [self.lua.table(lotID=9, ageDays=45, knownCost=None, remaining=2),
             self.lua.table(lotID=10, ageDays=None, knownCost=100, remaining=1)])
        dist = self.business.AgeDistribution(lots, 30)
        # The 8–30 day distribution bucket includes age=30; staleCost independently
        # retains the original ageDays>=30 risk threshold, so that lot is in both.
        self.assertEqual([dist["buckets"][i]["cost"] for i in range(1, 5)], [3, 12, 48, 64])
        self.assertEqual(dist["knownCost"], 127)
        self.assertEqual(dist["staleCost"], 8 + 16 + 32 + 64)
        self.assertEqual(dist["unknownCostLots"], 1)
        self.assertEqual(dist["unknownAgeLots"], 1)
        self.assertEqual(dist["buckets"][4]["label"], "61+天")


@unittest.skipIf(LuaRuntime is None, "install lupa to execute Lua")
class DashboardWidgetTests(unittest.TestCase):
    @staticmethod
    def text(value):
        return value.decode("utf-8") if isinstance(value, bytes) else value

    def setUp(self):
        self.lua = LuaRuntime(unpack_returned_tuples=True)
        self.lua.execute("uiTextures = {}\n" + GEOMETRY_STUBS.replace(
            'f._parent, f._kind = self, "Texture"',
            'f._parent, f._kind = self, "Texture"; uiTextures[#uiTextures + 1] = f'))
        self.lua.execute(FIXTURES)
        self.lua.execute(TIMER_STUBS)
        self.lua.execute(r"""
            testNow = (27 - 1) * 86400 + 43200
            difftime = function(a, b) return a - b end
            date = function(fmt, value)
                if fmt == "*t" then return { year = 2026, month = 12, day = math.floor(value / 86400) + 1 } end
                return ("12-%02d"):format(math.floor(value / 86400) + 1)
            end
            time = function(value)
                if type(value) == "table" then return (value.day - 1) * 86400 end
                return testNow
            end
        """)
        self.lua.globals().WuxianCraftDB = self.lua.table()
        for name in ("WuxianCraft.lua", "Inventory.lua", "Business.lua", "BusinessUI.lua", "Workflow.lua"):
            with io.open(os.path.join(ADDON, name), encoding="utf-8") as handle:
                namespace = self.lua.table() if name == "WuxianCraft.lua" else self.lua.globals().WoWBridgeNS["WuxianCraft"]
                self.lua.execute(handle.read(), "WuxianCraft", namespace)
        self.ns = self.lua.globals().WoWBridgeNS["WuxianCraft"]
        self.lua.globals().ns = self.ns

    def test_daily_chart_scales_to_actual_values_and_does_not_squash_for_large_target(self):
        self.lua.execute(r"""
            chart = ns.DashboardUI.DailyBars(ns.window.todayFrame, 16, -160, 470, 124)
            local days = {}
            for i = 1, 7 do days[i] = { start=i, label=tostring(i), net=i*100, knownProfit=i*50, count=1 } end
            model = { days=days, week={net=2800,count=7}, target=100000 }
            chart:Render(model, {target=100000})
            ratio = chart.plotWidth / chart.totalWidth
            targetShown = chart.goalShown
        """)
        self.assertEqual(self.lua.globals().ratio, 1)
        self.assertFalse(self.lua.globals().targetShown)
        self.assertIn("目标", self.lua.globals().chart["subtitle"].GetText(self.lua.globals().chart["subtitle"]))

    def test_daily_chart_renders_calendar_dates_in_labels_and_hover_details(self):
        self.lua.execute(r"""
            chart = ns.DashboardUI.DailyBars(ns.window.todayFrame, 16, -160, 470, 124)
            calendar = ns.Business.CalendarReport({}, testNow, 7)
            chart:Render(calendar)
        """)
        chart = self.lua.globals().chart
        expected = ["12-21", "12-22", "12-23", "12-24", "12-25", "12-26", "12-27"]
        actual = [self.text(chart["bars"][i]["date"].GetText(chart["bars"][i]["date"]))
                  for i in range(1, 8)]
        self.assertEqual(actual, expected)
        for index, label in enumerate(expected, 1):
            self.assertIn(label, self.text(chart["bars"][index]["hit"]["detail"]))

    def test_craft_summary_daily_best_uses_same_trusted_row_filter_as_profit_best(self):
        summary = self.ns.Dashboard.CraftSummary(self.lua.table(
            self.lua.table(name="bad", bad=True, trusted=True, consDaily=900, profit=999),
            self.lua.table(name="untrusted", bad=False, trusted=False, consDaily=800, profit=800),
            self.lua.table(name="low", bad=False, trusted=True, lowConfidence=True, consDaily=700, profit=700),
            self.lua.table(name="valid", bad=False, trusted=True, consDaily=100, profit=200)))
        self.assertEqual(self.text(summary["dailyBest"]["name"]), "valid")
        self.assertEqual(self.text(summary["profitBest"]["name"]), "valid")
        self.assertEqual(summary["trustedCount"], 1)
        empty = self.ns.Dashboard.CraftSummary(self.lua.table(
            self.lua.table(name="untrusted", bad=False, trusted=False, consDaily=800, profit=800)))
        self.assertIsNone(empty["profitBest"])
        self.assertIsNone(empty["dailyBest"])

    def test_daily_chart_highest_day_uses_net_not_profit(self):
        self.lua.execute(r"""
            chart = ns.DashboardUI.DailyBars(ns.window.todayFrame, 16, -160, 470, 124)
            chart:Render({days={
                {label="前日",net=100,knownProfit=900,count=1,costComplete=true},
                {label="今日",net=300,knownProfit=200,count=1,costComplete=true,today=true},
            },week={net=400,count=2,costComplete=true}})
            subtitle = chart.subtitle:GetText()
        """)
        self.assertIn("最高日 3银", self.text(self.lua.globals().subtitle))
        self.assertNotIn("最高日 9银", self.text(self.lua.globals().subtitle))

    def test_mini_daily_negative_net_stays_inside_chart_and_uses_zero_baseline(self):
        self.lua.execute(r"""
            chart = ns.DashboardUI.MiniDaily(ns.window.businessFrame, 806, -57, 190, 42)
            chart:Render({days={
                {label="前日",net=-100,count=1}, {label="今日",net=100,count=1,today=true},
            }})
            first, second = chart.bars[1], chart.bars[2]
            negativeY, negativeHeight = first._points[1].y, first._h
            positiveY, positiveHeight = second._points[1].y, second._h
        """)
        negative_bottom = self.lua.globals().negativeY - self.lua.globals().negativeHeight
        self.assertGreaterEqual(negative_bottom, -42)
        self.assertEqual(-self.lua.globals().positiveY + self.lua.globals().positiveHeight,
                         -self.lua.globals().negativeY)

    def test_daily_chart_signed_bars_share_a_zero_baseline_inside_plot(self):
        self.lua.execute(r"""
            chart = ns.DashboardUI.DailyBars(ns.window.todayFrame, 16, -160, 470, 124)
            chart:Render({days={
                {label="前日",net=-100,knownProfit=0,count=1,costComplete=true},
                {label="今日",net=100,knownProfit=0,count=1,costComplete=true,today=true},
            },week={net=0,count=2,costComplete=true}})
            negativeY, negativeHeight = chart.bars[1].net._points[1].y, chart.bars[1].net._h
            positiveY, positiveHeight = chart.bars[2].net._points[1].y, chart.bars[2].net._h
        """)
        self.assertEqual(-self.lua.globals().negativeY + self.lua.globals().negativeHeight, 64)
        self.assertEqual(-self.lua.globals().positiveY + self.lua.globals().positiveHeight,
                         -self.lua.globals().negativeY)

    def test_populated_charts_reshow_labels_after_initial_empty_render(self):
        self.lua.execute(r"""
            local parent = ns.window.todayFrame
            daily = ns.DashboardUI.DailyBars(parent, 0, 0, 470, 124)
            daily:Render({days={{label="今日",net=100,knownProfit=50,count=1,today=true}},week={net=100,count=1}})
            rank = ns.DashboardUI.RankBars(parent, 0, -130, 470, 106)
            rank:Render({rows={{itemID=1,name="物品",value=100,sharePct=100}},unknownCount=0})
            stacked = ns.DashboardUI.StackedBar(parent, 0, -240, 470)
            stacked:Render({gross=1000,knownProfit=400,count=1,segments={
                {label="成本",value=500,pct=50},{label="费用",value=100,pct=10},{label="已知利润",value=400,pct=40}}})
            age = ns.DashboardUI.AgeBars(parent, 0, -310, 470, 106)
            age:Render({knownCost=100,staleCost=0,buckets={{label="0–7天",cost=100,lots=1}}})
        """)
        g = self.lua.globals()
        for chart, fields in ((g.daily, ("bars[1].value", "bars[1].date")),
                              (g.rank, ("rows[1].label", "rows[1].value")),
                              (g.stacked, ("segments[1].label",)),
                              (g.age, ("rows[1].label", "rows[1].value"))):
            for path in fields:
                obj = self.lua.eval("function(chart) return chart." + path + " end")(chart)
                self.assertTrue(obj.IsShown(obj), path)

    def test_loss_composition_does_not_claim_there_are_no_complete_sales(self):
        self.lua.execute(r"""
            chart = ns.DashboardUI.StackedBar(ns.window.reviewFrame, 0, 0, 470)
            chart:Render({count=1,gross=100,knownProfit=-30,hasLoss=true,segments=nil})
        """)
        empty = self.text(self.lua.globals().chart["empty"].GetText(self.lua.globals().chart["empty"]))
        self.assertIn("亏损", empty)
        self.assertNotIn("暂无成本完整成交", empty)

    def test_widgets_do_not_grow_object_count_and_empty_state_has_text(self):
        self.lua.execute(r"""
            local f = ns.window.todayFrame
            chart = ns.DashboardUI.RankBars(f, 16, -290, 470, 106)
            beforeObjects, beforeTextures = #uiObjects, #uiTextures
            chart:Render({rows={},unknownCount=0})
            chart:Render({rows={},unknownCount=2})
            for i=1,5 do chart:Render({rows={{itemID=1,name='甲',value=100,sharePct=60}, {itemID=2,name='乙',value=-50,sharePct=40}}}) end
            afterObjects, afterTextures = #uiObjects, #uiTextures
        """)
        self.assertEqual(self.lua.globals().beforeObjects, self.lua.globals().afterObjects)
        self.assertEqual(self.lua.globals().beforeTextures, self.lua.globals().afterTextures)
        self.assertIn("无已知利润", self.lua.globals().chart["empty"].GetText(self.lua.globals().chart["empty"]))


if __name__ == "__main__":
    unittest.main()
