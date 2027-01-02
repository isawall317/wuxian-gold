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
class ChartPageTests(unittest.TestCase):
    def setUp(self):
        self.lua = LuaRuntime(unpack_returned_tuples=True)
        self.lua.execute(GEOMETRY_STUBS)
        self.lua.execute(FIXTURES)
        self.lua.execute(TIMER_STUBS)
        self.lua.execute(r"""
            testNow = 2000000
            difftime = function(a,b) return a-b end
            date = function(fmt, value)
                if fmt == "*t" then return {year=1970,month=1,day=math.floor(value/86400)+1} end
                return ("01-%02d"):format(math.floor(value/86400)+1)
            end
            time = function(value)
                if type(value)=="table" then return (value.day-1)*86400 end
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

    def command(self, text):
        self.lua.globals().SlashCmdList["WUXIANCRAFT"](text)

    @staticmethod
    def text(obj):
        value = obj.GetText(obj)
        return value.decode("utf-8") if isinstance(value, bytes) else value

    def install_report(self, sales, inventory_items=None):
        sales = sales or []
        self.lua.globals().salesFixture = self.lua.table(*sales)
        self.lua.execute(r"""
            local function summary(period)
                return ns.Business.SummarizeSales(salesFixture, period, testNow)
            end
            businessFixture = {
                version=1, generatedAt=testNow, today=summary("today"), week=summary("week"), all=summary("all"),
                sales=salesFixture, saleOut={}, skus=ns.Business.SKUReport(salesFixture),
                inventory={}, staleDays=30, depositIncluded=false, readOnly=true,
            }
            ns.GetBusinessReadOnlyReport = function() return businessFixture end
            ns.GetBusinessReport = function() return businessFixture end
        """)
        self.lua.globals().inventoryFixture = self.lua.table(items=self.lua.table(*(inventory_items or [])))
        self.lua.execute("ns.GetInventoryReadOnlyReport = function() return inventoryFixture end")

    def sale(self, at, net, cogs, unknown=0, item=1):
        quantity = 2
        return self.lua.table(time=at, itemID=item, name="物品", quantity=quantity,
            gross=net + 100, fee=100, net=net, knownCOGS=cogs, unknownQuantity=unknown,
            knownProfit=net-cogs, profit=unknown == 0 and net-cogs or None,
            costComplete=unknown == 0)

    def test_empty_today_has_three_blocks_and_explicit_empty_states(self):
        self.install_report([])
        self.lua.execute("WuxianCraftData.rows = {}")
        self.command("today")
        frame = self.ns.window.todayFrame
        self.assertEqual(len(frame.kpis), 3)
        self.assertIsNone(frame.conclusion)
        self.assertIsNone(frame.daily)
        self.assertIn("今日机会", self.text(frame.oppTitle))
        self.assertIn("行情快照", self.text(frame.snapshot))
        self.assertIn("今日净回款", self.text(frame.kpis[1].title))
        self.assertIn("覆盖 — · 暂无成交", self.text(frame.kpis[2].sub))
        self.assertIn("暂无成交", self.text(frame.kpis[3].sub))
        self.assertIsNotNone(frame.targetInput)
        self.assertIsNotNone(frame.targetButton)
        self.assertEqual(len(frame.todoRows), 3)
        self.assertIn("实盘核对：已完成", self.text(frame.todoRows[1].label))
        self.assertIn("成本覆盖", self.text(frame.todoRows[3].label))
        self.assertTrue(frame.oppEmpty.IsShown(frame.oppEmpty))
        self.assertIn("当前没有扣 5% 手续费后仍盈利的新鲜可信机会", self.text(frame.oppEmpty))
        self.assertIn("快照时间", self.text(frame.oppEmpty))
        self.assertNotIn("必须手工", self.text(frame.note))

    def test_business_expose_preserves_original_fields_but_hides_internal_generated_at(self):
        start = self.lua.eval("time({year=1970,month=1,day=24,hour=0,min=0,sec=0})")
        self.install_report([self.sale(start, 1000, 400)])
        exposed = self.lua.globals().exposes["business"]()
        internal = self.lua.globals().businessFixture
        same_keys = self.lua.eval(r"""
            function(exposed, internal)
                for key in pairs(internal) do
                    if key ~= "generatedAt" and exposed[key] == nil then return false end
                end
                for key in pairs(exposed) do
                    if key == "generatedAt" or internal[key] == nil then return false end
                end
                return true
            end
        """)(exposed, internal)
        self.assertTrue(same_keys)
        self.assertIsNone(exposed["generatedAt"])
        self.assertEqual(internal["generatedAt"], self.lua.globals().testNow)
        for key in ("version", "staleDays", "depositIncluded", "readOnly"):
            self.assertEqual(exposed[key], internal[key], key)
        for key in ("today", "week", "all", "skus", "sales", "saleOut", "inventory"):
            self.assertTrue(self.lua.globals().rawequalRef(exposed[key], internal[key]), key)

    def test_goal_target_is_shared_and_sales_render_uses_the_same_value(self):
        self.assertEqual(self.ns.Dashboard["TARGET_COPPER"], 10000000)
        with io.open(os.path.join(ADDON, "BusinessUI.lua"), encoding="utf-8") as handle:
            business_ui = handle.read()
        self.assertIn("ns.Dashboard.TARGET_COPPER", business_ui)
        self.assertNotIn("10000000", business_ui)
        start = self.lua.eval("time({year=1970,month=1,day=24,hour=0,min=0,sec=0})")
        self.install_report([self.sale(start, 12500000, 5000000)])
        self.command("business")
        self.assertIn("125.0%", self.text(self.ns.window.businessFrame.moreSummaryLabel))

    def test_today_progress_after_sales_preserves_unknown_cost_and_unknown_skus(self):
        start = self.lua.eval("time({year=1970,month=1,day=24,hour=0,min=0,sec=0})")
        self.install_report([self.sale(start, 12500000, 5000000, 1)])
        self.command("today")
        frame = self.ns.window.todayFrame
        self.assertIn("今日净回款", self.text(frame.kpis[1].title))
        self.assertIn("125.0%", self.text(frame.kpis[1].sub))
        self.assertIn("已超额", self.text(frame.kpis[1].sub))
        self.assertIn("成本未完整", self.text(frame.kpis[2].sub))
        self.assertIn("成本未完整", self.text(frame.kpis[3].sub))
        self.assertEqual(len(frame.todoRows), 3)
        self.assertIn("成本未知", self.text(frame.todoRows[3].label))
        self.assertEqual(self.text(frame.todoRows[3].button), "去销售")

    def test_today_no_todo_has_a_real_empty_state(self):
        start = self.lua.eval("time({year=1970,month=1,day=24,hour=0,min=0,sec=0})")
        self.install_report([self.sale(start, 1000, 400)])
        self.command("today")
        frame = self.ns.window.todayFrame
        self.assertIn("暂无待处理动作", self.text(frame.todoEmpty))
        self.assertIn("可执行动作 0 项", self.text(frame.todoCount))

    def test_review_has_chart_evidence_and_explicit_empty_previous_period_and_sample(self):
        start = self.lua.eval("time({year=1970,month=1,day=24,hour=0,min=0,sec=0})")
        self.install_report([self.sale(start, 1000, 400)])
        self.lua.execute(r"""
            businessFixture.inventory = {
                {lotID=1,itemID=1,name='旧批次',remaining=2,ageDays=31,knownCost=800,dailySold=nil,turnoverDays=nil,stale=true},
            }
        """)
        self.command("review")
        frame = self.ns.window.reviewFrame
        for name in ("daily", "composition", "ranking", "age", "conclusion"):
            self.assertIsNotNone(frame[name])
        self.assertEqual(len(frame.kpis), 4)
        self.assertIn("前7日无记录", self.text(frame.kpis[1].sub))
        self.assertIn("样本不足", self.text(frame.kpis[4].sub))
        self.assertIn("数据质量", self.text(frame.quality))

    def test_review_risk_conclusion_also_summarizes_cumulative_performance(self):
        start = self.lua.eval("time({year=1970,month=1,day=24,hour=0,min=0,sec=0})")
        self.install_report([self.sale(start, 1000, 400)])
        self.lua.execute(r"""
            businessFixture.inventory = {
                {lotID=1,itemID=1,name='旧批次',remaining=2,ageDays=31,knownCost=800,dailySold=1,turnoverDays=2,stale=true},
            }
        """)
        self.command("review")
        conclusion = self.ns.window.reviewFrame.conclusion
        self.assertIn("近7自然日净回款", self.text(conclusion.title))
        self.assertIn("累计净回款", self.text(conclusion.title))
        self.assertIn("长库龄", self.text(conclusion.title))

    def test_production_summarizes_only_crafted_remaining_lots_without_zeroing_unknown(self):
        self.install_report([])
        self.lua.globals().productionLots = self.lua.table(
            self.lua.table(id=1, itemID=1, quantity=5, remaining=3, time=100, totalCost=600,
                remainingCost=300, source="crafted"),
            self.lua.table(id=2, itemID=1, quantity=2, remaining=2, time=90, totalCost=None,
                remainingCost=None, source="crafted"),
            self.lua.table(id=3, itemID=1, quantity=1, remaining=1, time=80, totalCost=200,
                remainingCost=200, source="manual"))
        self.lua.execute(r"""
            local char = ns.PeekInventoryChar()
            char.lots, char.entries = productionLots, {}
            ns.PeekInventoryChar = function() return char end
        """)
        self.command("produce")
        frame = self.ns.window.produceFrame
        self.assertIsNone(frame.kpis, "0.24.0 removes the 4 production KPI cards")
        summary = self.text(self.ns.window.pageSummary)
        self.assertIn("近7日已知制作成本", summary)
        self.assertIn("在库制作成本", summary)
        self.assertIn("成本不完整", summary)
        tip = "\n".join(self.ns.window.pageSummaryTip.lines.values())
        self.assertIn("近7日 0 次 · 完整 0 / 未完整 0", tip)
        self.assertIn("在库剩余 2 批 / 5 件 · 已知成本 3银 · 未完整 1 批", tip)
        visible = [row for row in frame.rows.values() if row.IsShown(row)]
        self.assertEqual(len(visible), 2, "manual lots stay excluded while all crafted lots remain visible")

    def test_production_with_no_price_has_unknown_recovery_not_zero(self):
        self.install_report([])
        self.lua.globals().productionLots = self.lua.table(
            self.lua.table(id=1, itemID=1, quantity=2, remaining=2, time=2000000,
                totalCost=None, remainingCost=300, source="crafted"))
        self.lua.execute(r"""
            local char = ns.PeekInventoryChar()
            char.lots, char.entries = productionLots, {}
            ns.PeekInventoryChar = function() return char end
        """)
        self.command("produce")
        frame = self.ns.window.produceFrame
        self.assertIsNone(frame.kpis)
        self.assertIsNone(frame.daily, "0.24.0 moves production charts to 复盘 · 生产")
        summary = self.text(self.ns.window.pageSummary)
        self.assertIn("近7日已知制作成本", summary)
        self.assertIn("在库制作成本 3银", summary)
        self.assertIn("成本不完整", summary)
        tip = "\n".join(self.ns.window.pageSummaryTip.lines.values())
        self.assertIn("近7日 1 次 · 完整 0 / 未完整 1", tip)
        self.assertIn("在库剩余 1 批 / 2 件 · 已知成本 3银", tip)
        self.assertNotIn("缺价", summary + tip, "production reports never read the price table")

    def test_today_progress_and_inventory_estimate_distinguish_missing_from_zero(self):
        self.install_report([], [self.lua.table(itemID=1, name="原料", knownCost=100,
            holdingCost=100, costComplete=True, physical=2, difference=0, conservativeValue=None,
            unknownCostQuantity=0, ledger=2, lots=self.lua.table())])
        self.command("today")
        frame = self.ns.window.todayFrame
        self.assertIn("今日成交", self.text(frame.kpis[3].title))
        self.assertNotIn("部分0铜", self.text(frame.kpis[3].sub))
        self.command("inventory")
        tip = "\n".join(self.ns.window.pageSummaryTip.lines.values())
        self.assertIn("保守估值 —", tip)
        self.assertNotIn("部分0铜", tip)

    def test_inventory_health_uses_existing_light_report_and_preserves_table_origin(self):
        self.install_report([], [self.lua.table(itemID=1, name="原料", knownCost=100,
            holdingCost=100, costComplete=True, physical=2, difference=0, conservativeValue=150,
            unknownCostQuantity=0, ledger=2, quality=1,
            components=self.lua.table(bag=2, bank=0, reagentBank=0, accountBank=0), physicalComplete=True,
            valuation=self.lua.table(profit=50, conservativeValue=150), currentPrice=100,
            currentPriceSource="ah", weightedAverage=50, target=50, targetSource="craft", craftCount=1,
            status="可买/偏低", pinned=False,
            lots=self.lua.table())])
        self.command("inventory")
        frame = self.ns.window.inventoryFrame
        self.assertIsNone(frame.conclusion, "0.24.0 removes the inventory conclusion bar")
        self.assertIsNone(frame.kpis, "0.24.0 removes the inventory KPI cards")
        self.assertIn("库存 2 件", self.text(self.ns.window.pageSummary))
        self.assertIn("占用", self.text(self.ns.window.pageSummary))
        tip = "\n".join(self.ns.window.pageSummaryTip.lines.values())
        for expected in ("成本覆盖", "已知占用", "保守估值", "浮盈"):
            self.assertIn(expected, tip)
        self.assertEqual(frame.rows[1]._points[1].y, -112)

    def test_sales_has_shared_daily_mini_chart_and_goal_progress_without_losing_controls(self):
        start = self.lua.eval("time({year=1970,month=1,day=24,hour=0,min=0,sec=0})")
        self.install_report([self.sale(start, 10000000, 5000000)])
        self.command("business")
        frame = self.ns.window.businessFrame
        self.assertIsNone(frame.daily, "0.24.0 removes the sales mini 7-day chart")
        self.assertIsNone(frame.goal, "0.24.0 compresses goal progress into the summary/more panel")
        self.assertIsNone(frame.summary, "0.24.0 removes the today/7d/cumulative summary bar")
        self.assertIsNotNone(frame.openSaleButton)
        self.assertIsNotNone(frame.importButton)
        self.assertIsNotNone(frame.moreButton)
        self.assertIsNotNone(frame.moreMenu)
        summary = self.text(self.ns.window.pageSummary)
        self.assertIn("成交 1 笔", summary)
        self.assertIn("净回款", summary)
        self.assertIn("100.0%", self.text(frame.moreSummaryLabel))
        self.assertEqual(frame.rows[1]._points[1].y, -116)

    def test_craft_summary_reuses_eval_rows_and_adds_conservative_ratio_marks(self):
        self.lua.execute("local it = WuxianCraftData.markets.horde.items[200]\n"
                         "it.tv = 100000; it.qty = 100; it.tr = 90")
        self.command("craft")
        window = self.ns.window
        self.assertIsNotNone(window.craftSummary)
        self.assertIn("最赚", self.text(window.craftSummary))
        self.assertIsNotNone(window.rows[1].consBar)
        self.assertEqual(window.rows[1]._points[1].y, -138)

    def test_craft_headline_does_not_mix_profit_winner_with_daily_winner(self):
        self.command("craft")
        self.lua.execute(r"""
            ns.Dashboard.CraftSummary = function()
                return {
                    profitBest={r={name="利润冠军"},profit=1000,roi=10,consDaily=100,trialItems=1},
                    dailyBest={r={name="日利冠军"},profit=100,roi=1,consDaily=900,trialItems=3},
                    maxDaily=900,
                }
            end
            ns.Render(true)
        """)
        summary = self.text(self.ns.window.craftSummary)
        self.assertIn("最赚 利润冠军", summary)
        self.assertIn("保守日利 1银", summary)
        self.assertIn("可试 1件", summary)
        self.assertNotIn("保守日利 9银", summary)
        self.assertNotIn("可试 3件", summary)


if __name__ == "__main__":
    unittest.main()
