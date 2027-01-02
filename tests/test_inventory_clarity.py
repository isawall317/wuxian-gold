import io
import os
import unittest

try:
    from lupa import LuaRuntime
except ImportError:  # pragma: no cover - documented local test dependency
    LuaRuntime = None

from test_inventory_p0 import FIXTURES
from test_inventory_ux import GEOMETRY_STUBS
from test_workshop_lua_errors import TIMER_STUBS

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
ADDON = os.path.join(ROOT, "AddOns", "WuxianCraft")


@unittest.skipIf(LuaRuntime is None, "install lupa to execute the Lua regression suite")
class InventoryClarityTests(unittest.TestCase):
    """0.23.0 备料页清晰化：五列派生信号、降本/价差规则、未知不按 0 与交互无副作用。"""

    def setUp(self):
        self.lua = LuaRuntime(unpack_returned_tuples=True)
        self.lua.execute(GEOMETRY_STUBS)
        self.lua.execute(FIXTURES)
        self.lua.execute(TIMER_STUBS)
        self.lua.globals().WuxianCraftDB = self.lua.table()
        for name in ("WuxianCraft.lua", "Inventory.lua", "Business.lua", "BusinessUI.lua", "Workflow.lua"):
            with io.open(os.path.join(ADDON, name), encoding="utf-8") as handle:
                namespace = (self.lua.table() if name == "WuxianCraft.lua"
                             else self.lua.globals().WoWBridgeNS["WuxianCraft"])
                self.lua.execute(handle.read(), "WuxianCraft", namespace)
        self.ns = self.lua.globals().WoWBridgeNS["WuxianCraft"]
        self.lua.globals().ns = self.ns
        self.real_inventory_getter = self.ns.GetInventoryReadOnlyReport
        self.lua.execute(r"""
            function deepCopy(value, seen)
                if type(value) ~= "table" then return value end
                seen = seen or {}
                if seen[value] then return seen[value] end
                local out = {}
                seen[value] = out
                for key, item in pairs(value) do out[deepCopy(key, seen)] = deepCopy(item, seen) end
                return out
            end
            function deepEqual(a, b)
                if type(a) ~= type(b) then return false end
                if type(a) ~= "table" then return a == b end
                for key, value in pairs(a) do if not deepEqual(value, b[key]) then return false end end
                for key in pairs(b) do if a[key] == nil then return false end end
                return true
            end
        """)

    @staticmethod
    def text(obj):
        value = obj.GetText(obj)
        return value.decode("utf-8") if isinstance(value, bytes) else value

    @staticmethod
    def click(obj):
        fn = obj.GetScript(obj, "OnClick")
        if not callable(fn):
            raise AssertionError("control has no OnClick")
        fn(obj)

    def row(self, item_id=1, name="原料", **changes):
        physical = changes.pop("physical", 10)
        ledger = changes.pop("ledger", 10)
        difference = changes.pop("difference", 0 if physical is not None else None)
        holding = changes.pop("holdingCost", 1000)
        known = changes.pop("knownCost", holding if holding is not None else 500)
        complete = changes.pop("costComplete", holding is not None)
        unknown = changes.pop("unknownCostQuantity", 0 if complete else 2)
        average = changes.pop("weightedAverage", 100)
        current = changes.pop("currentPrice", 100)
        target = changes.pop("target", 120)
        conservative = changes.pop("conservativeValue", 1500)
        values = dict(
            itemID=item_id, name=name, quality=2, pinned=False,
            physical=physical, ledger=ledger, difference=difference,
            physicalComplete=physical is not None, components=self.lua.table(),
            knownCost=known, holdingCost=holding, costComplete=complete,
            unknownCostQuantity=unknown, weightedAverage=average,
            currentPrice=current, target=target, targetSource="craft", craftCount=5,
            status="待核对", conservativeValue=conservative,
            lots=self.lua.table(), reasons=self.lua.table(),
        )
        values.update(changes)
        values["valuation"] = self.lua.table(
            physical=physical, difference=difference, holdingCost=holding,
            conservativeValue=conservative,
            profit=(conservative - holding) if conservative is not None and holding is not None and difference == 0 else None,
        )
        values["targets"] = self.lua.table(currentPrice=current, target=target, targetRate=0.10)
        return self.lua.table(**values)

    def install_rows(self, rows):
        self.lua.globals().inventoryFixture = self.lua.table(items=self.lua.table(*rows), total=len(rows))
        self.lua.execute("ns.GetInventoryReadOnlyReport = function() return inventoryFixture end")

    def open_inventory(self):
        self.lua.globals().SlashCmdList["WUXIANCRAFT"]("备料")
        return self.ns.window.inventoryFrame

    def visible_ids(self):
        frame = self.ns.window.inventoryFrame
        result = []
        for index in range(1, len(frame.rows) + 1):
            row = frame.rows[index]
            if row.IsShown(row) and row.report is not None:
                result.append(row.report.itemID)
        return result

    def test_buy_stock_cost_signals_are_decoupled_and_drive_chips_and_kpis(self):
        rows = [
            self.row(1, "甲", physical=None, difference=None, ledger=0, holdingCost=1000,
                     costComplete=True, currentPrice=90, target=100),
            self.row(2, "乙", physical=5, ledger=5, difference=0, holdingCost=None, knownCost=500,
                     costComplete=False, currentPrice=200, target=100),
            self.row(3, "丙", physical=None, difference=None, ledger=0, holdingCost=None, knownCost=500,
                     costComplete=False, currentPrice=90, target=100),
            self.row(4, "丁", physical=5, ledger=5, difference=0, holdingCost=1000,
                     costComplete=True, currentPrice=None, target=100),
            self.row(5, "戊", physical=5, ledger=5, difference=0, holdingCost=1000,
                     costComplete=True, currentPrice=90, target=None, weightedAverage=50),
        ]
        self.assertTrue(self.ns.Inventory.IsBuy(rows[0]))
        self.assertTrue(self.ns.Inventory.IsStockTodo(rows[0]))
        self.assertFalse(self.ns.Inventory.IsCostUnknown(rows[0]))
        self.assertFalse(self.ns.Inventory.IsBuy(rows[1]))
        self.assertFalse(self.ns.Inventory.IsStockTodo(rows[1]))
        self.assertTrue(self.ns.Inventory.IsCostUnknown(rows[1]))
        # 三个信号可同时成立，互不覆盖。
        self.assertTrue(self.ns.Inventory.IsBuy(rows[2]))
        self.assertTrue(self.ns.Inventory.IsStockTodo(rows[2]))
        self.assertTrue(self.ns.Inventory.IsCostUnknown(rows[2]))
        self.assertEqual(self.ns.Inventory.BuyLabel(self.ns.Inventory.BuySignal(rows[3])), "缺价")
        self.assertEqual(self.ns.Inventory.BuyLabel(self.ns.Inventory.BuySignal(rows[4])), "无目标")
        self.assertEqual(self.ns.Inventory.BuyLabel(self.ns.Inventory.BuySignal(rows[1])), "无信号")

        self.install_rows(rows)
        frame = self.open_inventory()
        self.assertEqual(self.text(frame.chips["all"].GetFontString(frame.chips["all"])), "全部 5 ●")
        self.assertEqual(self.text(frame.chips["todo"].GetFontString(frame.chips["todo"])), "待核对 2")
        self.assertEqual(self.text(frame.chips["lower"].GetFontString(frame.chips["lower"])), "可降本 2")
        self.assertEqual(self.text(frame.chips["restock"].GetFontString(frame.chips["restock"])), "可补货 2")
        self.assertEqual(self.text(frame.chips["unknown"].GetFontString(frame.chips["unknown"])), "成本未知 2")
        self.assertNotIn("可买", self.text(frame.chips["lower"].GetFontString(frame.chips["lower"])))
        self.assertIsNone(frame.kpis, "0.24.0 removes the 4 inventory KPI cards")
        self.assertIsNone(frame.conclusion, "0.24.0 removes the top conclusion bar")
        summary = self.text(self.ns.window.pageSummary)
        self.assertTrue(summary.startswith("库存 15 件 · 占用 "), summary)
        self.assertIn("成本不完整", summary)
        for forbidden in ("可买", "待核对", "成本未知"):
            self.assertNotIn(forbidden, summary, "counts live only in filter chips")

        record = self.lua.table()
        self.lua.globals().tooltipLines = record
        self.lua.execute("""
            function recordTooltipLine(self, text) tooltipLines[#tooltipLines + 1] = text end
            GameTooltip.AddLine = recordTooltipLine
            hit = ns.window.pageSummaryHit
            hit:GetScript("OnEnter")(hit)
        """)
        tooltip = "\n".join(record.values())
        self.assertIn("成本覆盖", tooltip)
        self.assertIn("保守估值", tooltip)
        self.assertIn("浮盈", tooltip)
        self.assertIn("实盘已观测 3/5 项", tooltip)

        # 可降本筛选只按新鲜的现价<综合成本信号，即使实盘未观测也必须 > 0。
        self.click(frame.chips["lower"])
        self.assertEqual(self.visible_ids(), [1, 3])
        self.assertEqual(self.ns.inventoryView.selected, 1)
        self.assertEqual(self.text(frame.chips["lower"].GetFontString(frame.chips["lower"])), "可降本 2 ●")
        self.lua.execute("GameTooltip.AddLine = function(...) end")

    def test_cost_judgement_lower_higher_equal_missing_and_unknown_average(self):
        lower = self.ns.Inventory.CostJudgement(self.row(1, weightedAverage=100, target=80))
        self.assertEqual(lower["kind"], "lower")
        self.assertEqual(lower["direction"], "lower")
        self.assertEqual(lower["tone"], "good")
        self.assertAlmostEqual(lower["pct"], 20)
        self.assertEqual(lower["text"], "低于综合成本 20%·可降本")

        higher = self.ns.Inventory.CostJudgement(self.row(1, weightedAverage=100, target=125))
        self.assertEqual(higher["kind"], "raise")
        self.assertEqual(higher["direction"], "raise")
        self.assertEqual(higher["tone"], "warning")
        self.assertAlmostEqual(higher["pct"], 25)
        self.assertEqual(higher["text"], "高于综合成本 25%·追价抬成本")

        equal = self.ns.Inventory.CostJudgement(self.row(1, weightedAverage=100, target=100))
        self.assertEqual(equal["kind"], "equal")
        self.assertEqual(equal["tone"], "warning")
        self.assertEqual(equal["pct"], 0)
        self.assertEqual(equal["text"], "等于综合成本·不降本")

        missing = self.ns.Inventory.CostJudgement(self.row(1, weightedAverage=100, target=None))
        self.assertEqual(missing["kind"], "missing_target")
        self.assertEqual(missing["text"], "缺目标价")

        no_average = self.ns.Inventory.CostJudgement(self.row(1, weightedAverage=None, target=80))
        self.assertEqual(no_average["kind"], "cost_unknown")
        self.assertEqual(no_average["text"], "成本未知，无法判断降本")
        zero_average = self.ns.Inventory.CostJudgement(self.row(1, weightedAverage=0, target=80))
        self.assertEqual(zero_average["kind"], "cost_unknown")
        negative_average = self.ns.Inventory.CostJudgement(self.row(1, weightedAverage=-5, target=80))
        self.assertEqual(negative_average["kind"], "cost_unknown")

        missing_cells = self.ns.Inventory.TargetCells(self.row(1, weightedAverage=100, target=None))
        self.assertEqual(missing_cells["main"], "—")
        self.assertEqual(missing_cells["sub"], "缺目标价")
        zero_target = self.ns.Inventory.TargetCells(self.row(1, weightedAverage=100, target=0))
        self.assertEqual(zero_target["main"], "—", "zero target is invalid, never a real price")

    def test_price_relation_below_above_equal_and_missing(self):
        below = self.ns.Inventory.PriceRelation(self.row(1, currentPrice=80, target=100))
        self.assertEqual(below["kind"], "below")
        self.assertEqual(below["direction"], "buy")
        self.assertAlmostEqual(below["pct"], 20)
        self.assertEqual(below["text"], "低于目标 20%")

        above = self.ns.Inventory.PriceRelation(self.row(1, currentPrice=125, target=100))
        self.assertEqual(above["kind"], "above")
        self.assertEqual(above["direction"], "high")
        self.assertAlmostEqual(above["pct"], 25)
        self.assertEqual(above["text"], "高于目标 25%")

        equal = self.ns.Inventory.PriceRelation(self.row(1, currentPrice=100, target=100))
        self.assertEqual(equal["kind"], "equal")
        self.assertEqual(equal["direction"], "buy")
        self.assertEqual(equal["pct"], 0)
        self.assertEqual(equal["text"], "等于目标")

        missing_target = self.ns.Inventory.PriceRelation(self.row(1, currentPrice=80, target=None))
        self.assertEqual(missing_target["kind"], "missing_target")
        self.assertEqual(missing_target["text"], "无目标价")
        missing_price = self.ns.Inventory.PriceRelation(self.row(1, currentPrice=None, target=100))
        self.assertEqual(missing_price["kind"], "missing_price")
        self.assertEqual(missing_price["text"], "缺价")
        invalid_price = self.ns.Inventory.PriceRelation(self.row(1, currentPrice=0, target=100))
        self.assertEqual(invalid_price["kind"], "missing_price")
        invalid_target = self.ns.Inventory.PriceRelation(self.row(1, currentPrice=80, target=0))
        self.assertEqual(invalid_target["kind"], "missing_target")

        cells = self.ns.Inventory.PriceCells(self.row(1, currentPrice=None, target=100))
        self.assertEqual(cells["main"], "缺价")
        self.assertEqual(cells["sub"], "缺价")
        self.assertEqual(cells["relation"]["kind"], "missing_price")

    def test_cell_money_omits_zero_silver_with_gold_and_copper(self):
        target = self.ns.Inventory.TargetCells(self.row(1, target=10005))
        self.assertEqual(target["main"], "1金5铜")
        with_silver = self.ns.Inventory.TargetCells(self.row(1, target=10105))
        self.assertEqual(with_silver["main"], "1金1银5铜")
        no_copper = self.ns.Inventory.TargetCells(self.row(1, target=10100))
        self.assertEqual(no_copper["main"], "1金1银")
        gold_only = self.ns.Inventory.TargetCells(self.row(1, target=10000))
        self.assertEqual(gold_only["main"], "1金")
        cost = self.ns.Inventory.CostCells(self.row(
            1, weightedAverage=10005, holdingCost=20005, costComplete=True, unknownCostQuantity=0))
        self.assertEqual(cost["main"], "1金5铜/件")
        self.assertEqual(cost["sub"], "占用 2金5铜")

    def test_quantity_and_cost_cells_never_treat_unknown_as_zero(self):
        zero_ledger = self.ns.Inventory.QuantityCells(self.row(1, ledger=0, physical=None, difference=None))
        self.assertEqual(zero_ledger["main"], "台账 0 件")
        self.assertEqual(zero_ledger["sub"], "实盘未观测")
        self.assertEqual(zero_ledger["state"], "unobserved")
        reasoned = self.ns.Inventory.QuantityCells(self.row(
            1, physical=None, difference=None, physicalReason="bank_component_not_loaded"))
        self.assertEqual(reasoned["sub"], "实盘未观测·银行未载")
        unknown_reason = self.ns.Inventory.QuantityCells(self.row(
            1, physical=None, difference=None, physicalReason="something_new"))
        self.assertEqual(unknown_reason["sub"], "实盘未观测")
        unknown_without_diff = self.ns.Inventory.QuantityCells(self.row(
            1, physical=5, difference=None))
        self.assertEqual(unknown_without_diff["sub"], "实盘未观测")
        matched = self.ns.Inventory.QuantityCells(self.row(1, physical=0, ledger=0, difference=0))
        self.assertEqual(matched["sub"], "实盘 0 · 平")
        self.assertEqual(matched["state"], "match")
        positive = self.ns.Inventory.QuantityCells(self.row(1, physical=279, ledger=277, difference=2))
        self.assertEqual(positive["sub"], "实盘 279 · 差 +2")
        self.assertEqual(positive["state"], "diff")
        negative = self.ns.Inventory.QuantityCells(self.row(1, physical=7, ledger=10, difference=-3))
        self.assertEqual(negative["sub"], "实盘 7 · 差 -3")

        known = self.ns.Inventory.CostCells(self.row(1, weightedAverage=100, holdingCost=1000,
                                                     costComplete=True, unknownCostQuantity=0))
        self.assertEqual(known["main"], "1银/件")
        self.assertEqual(known["sub"], "占用 10银")
        self.assertEqual(known["state"], "known")
        unknown = self.ns.Inventory.CostCells(self.row(1, weightedAverage=None, holdingCost=None,
                                                       costComplete=False))
        self.assertEqual(unknown["main"], "成本未知")
        self.assertEqual(unknown["sub"], "占用未知")
        self.assertEqual(unknown["state"], "unknown")
        holding_unknown = self.ns.Inventory.CostCells(self.row(1, weightedAverage=100, holdingCost=None,
                                                               costComplete=False))
        self.assertEqual(holding_unknown["main"], "部分未知")
        self.assertEqual(holding_unknown["sub"], "占用未知")
        self.assertEqual(holding_unknown["state"], "partial")
        quantity_unknown = self.ns.Inventory.CostCells(self.row(1, weightedAverage=100, holdingCost=840,
                                                                costComplete=False, unknownCostQuantity=1))
        self.assertEqual(quantity_unknown["main"], "部分未知")
        self.assertEqual(quantity_unknown["sub"], "占用 8银40铜")
        self.assertEqual(quantity_unknown["state"], "partial")
        complete_flag_false = self.ns.Inventory.CostCells(self.row(
            1, weightedAverage=443, holdingCost=11518, costComplete=False, unknownCostQuantity=0))
        self.assertEqual(complete_flag_false["main"], "部分未知")
        self.assertEqual(complete_flag_false["state"], "partial")
        nil_average_known_holding = self.ns.Inventory.CostCells(self.row(
            1, weightedAverage=None, holdingCost=1000, costComplete=True, unknownCostQuantity=0))
        self.assertEqual(nil_average_known_holding["main"], "成本未知")
        self.assertEqual(nil_average_known_holding["sub"], "占用 10银")

    def test_sample_rows_match_issue_values_and_never_truncate_unknowns(self):
        sample = [
            self.row(13468, "黑莲花", pinned=True, quality=4, ledger=15, physical=None, difference=None,
                     holdingCost=1426452, knownCost=1426452, costComplete=True, unknownCostQuantity=0,
                     weightedAverage=95096.8, currentPrice=85400, target=76719.4,
                     physicalReason="bank_component_not_loaded", craftCount=3),
            self.row(13469, "水晶瓶", quality=1, ledger=26, physical=26, difference=0,
                     holdingCost=11518, knownCost=11518, costComplete=True, unknownCostQuantity=0,
                     weightedAverage=443, currentPrice=443, target=2105.3),
            self.row(13470, "梦叶草", quality=1, ledger=397, physical=397, difference=0,
                     holdingCost=344630, knownCost=344630, costComplete=True, unknownCostQuantity=0,
                     weightedAverage=868.0856, currentPrice=898, target=1077.9535),
            self.row(13471, "太阳草", quality=1, ledger=245, physical=245, difference=0,
                     holdingCost=143156, knownCost=143156, costComplete=True, unknownCostQuantity=0,
                     weightedAverage=584.31, currentPrice=516, target=1330.665),
        ]
        cells = {row["itemID"]: self.ns.Inventory.DecisionCells(row) for row in sample}
        lotus = cells[13468]
        self.assertEqual(lotus["name"], "★黑莲花")
        self.assertEqual(lotus["nameFull"], "黑莲花")
        self.assertEqual(lotus["badges"], "[可降本][待核对]")
        self.assertEqual(lotus["qtyMain"], "台账 15 件")
        self.assertEqual(lotus["qtySub"], "实盘未观测·银行未载")
        self.assertEqual(lotus["costMain"], "9金50银97铜/件")
        self.assertEqual(lotus["costSub"], "占用 142金64银52铜")
        self.assertEqual(lotus["targetMain"], "7金67银19铜")
        self.assertEqual(lotus["targetSub"], "自制·低于成本 19%·可降本")
        self.assertEqual(lotus["priceMain"], "8金54银")
        self.assertEqual(lotus["priceSub"], "搜索·刚刚·高11%")

        vial = cells[13469]
        self.assertEqual(vial["badges"], "[可补货][已盘]")
        self.assertEqual(vial["qtyMain"], "台账 26 件")
        self.assertEqual(vial["qtySub"], "实盘 26 · 平")
        self.assertEqual(vial["costMain"], "4银43铜/件")
        self.assertEqual(vial["costSub"], "占用 1金15银18铜")
        self.assertEqual(vial["targetMain"], "21银5铜")
        self.assertEqual(vial["targetSub"], "自制·高于成本 375%·抬成本")
        self.assertEqual(vial["priceMain"], "4银43铜")
        self.assertEqual(vial["priceSub"], "搜索·刚刚·低79%")

        dream = cells[13470]
        self.assertEqual(dream["badges"], "[补货·抬成本 3%][已盘]")
        self.assertEqual(dream["qtyMain"], "台账 397 件")
        self.assertEqual(dream["qtySub"], "实盘 397 · 平")
        self.assertEqual(dream["costMain"], "8银68铜/件")
        self.assertEqual(dream["costSub"], "占用 34金46银30铜")
        self.assertEqual(dream["targetMain"], "10银78铜")
        self.assertEqual(dream["targetSub"], "自制·高于成本 24%·抬成本")
        self.assertEqual(dream["priceMain"], "8银98铜")
        self.assertEqual(dream["priceSub"], "搜索·刚刚·低17%")

        sun = cells[13471]
        self.assertEqual(sun["badges"], "[可降本][可补货][已盘]")
        self.assertEqual(sun["qtyMain"], "台账 245 件")
        self.assertEqual(sun["qtySub"], "实盘 245 · 平")
        self.assertEqual(sun["costMain"], "5银84铜/件")
        self.assertEqual(sun["costSub"], "占用 14金31银56铜")
        self.assertEqual(sun["targetMain"], "13银31铜")
        self.assertEqual(sun["targetSub"], "自制·高于成本 128%·抬成本")
        self.assertEqual(sun["priceMain"], "5银16铜")
        self.assertEqual(sun["priceSub"], "搜索·刚刚·低61%")

        conclusions = {row["itemID"]: self.ns.Inventory.RowConclusion(row) for row in sample}
        self.assertEqual(conclusions[13468]["text"], "可降本 10%（省 96银97铜） · 待核对(实盘未观测·银行未载)")
        self.assertEqual(conclusions[13469]["text"], "可补货")
        self.assertEqual(conclusions[13470]["text"], "补货·抬成本 3%")
        self.assertEqual(conclusions[13471]["text"], "可降本 12%（省 68铜） · 可补货")

        # 原始报告行不被派生展示修改。
        self.assertEqual(sample[0]["weightedAverage"], 95096.8)
        self.assertEqual(sample[0]["holdingCost"], 1426452)
        self.assertIsNone(sample[0]["physical"])
        self.assertEqual(sample[1]["target"], 2105.3)

    def test_quality_colors_match_wow_quality_for_name_column(self):
        q2 = self.ns.Inventory.QualityColor(2)
        self.assertEqual((q2[1], q2[2], q2[3]), (0.12, 1, 0))
        q3 = self.ns.Inventory.QualityColor(3)
        self.assertEqual((q3[1], q3[2], q3[3]), (0, 0.44, 0.87))
        q4 = self.ns.Inventory.QualityColor(4)
        self.assertEqual((q4[1], q4[2], q4[3]), (0.64, 0.21, 0.93))
        q5 = self.ns.Inventory.QualityColor(5)
        self.assertEqual((q5[1], q5[2], q5[3]), (1, 0.5, 0))
        fallback = self.ns.Inventory.QualityColor(None)
        self.assertEqual((fallback[1], fallback[2], fallback[3]), (1, 1, 1))
        poor = self.ns.Inventory.QualityColor(0)
        self.assertEqual((poor[1], poor[2], poor[3]), (0.62, 0.62, 0.62))

    def test_page_conclusion_prioritizes_actionable_opportunities_and_todo(self):
        rows = [
            self.row(1, name="可降本", currentPrice=90, target=110, weightedAverage=150),
            self.row(2, name="抬成本", currentPrice=90, target=110, weightedAverage=80),
        ]
        report = self.lua.table(items=self.lua.table(*rows))
        health = self.ns.Dashboard.InventoryHealth(report)
        buy = self.ns.Inventory.PageConclusion(report, health)
        self.assertIn("可降本 1 种", buy["title"])
        self.assertIn("可降本 1 · 可补货 2", buy["detail"])

        todo_rows = [
            self.row(1, name="待核对甲", physical=None, difference=None, currentPrice=90, target=110,
                     weightedAverage=150),
            rows[1],
            self.row(3, name="待核对乙", physical=None, difference=None, currentPrice=200, target=110),
        ]
        todo_report = self.lua.table(items=self.lua.table(*todo_rows))
        todo = self.ns.Inventory.PageConclusion(todo_report, self.ns.Dashboard.InventoryHealth(todo_report))
        self.assertIn("建议先核对 2 种实盘", todo["title"])
        self.assertIn("可降本 1 · 可补货 2", todo["detail"])
        self.assertIn("首个：待核对甲", todo["detail"])
        self.assertIn("占用", todo["detail"])

        incomplete_rows = [
            self.row(1, currentPrice=90, target=110, weightedAverage=150),
            self.row(2, holdingCost=None, costComplete=False, currentPrice=200, target=110),
        ]
        incomplete_report = self.lua.table(items=self.lua.table(*incomplete_rows))
        incomplete = self.ns.Inventory.PageConclusion(
            incomplete_report, self.ns.Dashboard.InventoryHealth(incomplete_report))
        self.assertIn("成本未完整", incomplete["title"])
        self.assertIn("可降本 1 · 可补货 1", incomplete["detail"])
        self.assertIn("未知不按 0", incomplete["detail"])

        healthy_rows = [self.row(1, currentPrice=90, target=110, weightedAverage=150)]
        healthy_report = self.lua.table(items=self.lua.table(*healthy_rows))
        healthy = self.ns.Inventory.PageConclusion(
            healthy_report, self.ns.Dashboard.InventoryHealth(healthy_report))
        self.assertIn("可降本 1 种", healthy["title"])
        self.assertIn("可降本 1 · 可补货 1", healthy["detail"])

    def test_sort_keys_paging_and_selection_cover_five_columns(self):
        rows = [
            self.row(1, "b", ledger=5, physical=1, difference=-4, weightedAverage=200, holdingCost=1000,
                     currentPrice=100, target=250),
            self.row(2, "a", ledger=20, physical=20, difference=0, weightedAverage=None, holdingCost=None,
                     costComplete=False, unknownCostQuantity=2, currentPrice=None, target=None),
            self.row(3, "c", ledger=5, physical=5, difference=0, weightedAverage=100, holdingCost=500,
                     currentPrice=80, target=90),
            self.row(4, "d", ledger=20, physical=None, difference=None, weightedAverage=50, holdingCost=500,
                     currentPrice=100, target=120),
        ]
        report = self.lua.table(items=self.lua.table(*rows))

        def ordered(sort, desc=False, filter="all", page=1, selected=None):
            view = self.lua.table(sort=sort, desc=desc, filter=filter, page=page, selected=selected)
            model = self.ns.Inventory.DecisionView(report, view, 10)
            return [row.itemID for row in model["rows"].values()], model

        self.assertEqual(ordered("name")[0], [2, 1, 3, 4])
        self.assertEqual(ordered("qty")[0], [1, 3, 2, 4])
        self.assertEqual(ordered("cost")[0], [4, 3, 1, 2])
        self.assertEqual(ordered("target")[0], [3, 4, 1, 2])
        self.assertEqual(ordered("price")[0], [3, 4, 1, 2])
        invalid_ids, invalid_model = ordered("not-a-column")
        self.assertEqual(invalid_model["sort"], "attention")
        self.assertEqual(invalid_model["perPage"], 10)
        self.assertEqual(invalid_model["pages"], 1)
        ids, model = ordered("name", page=99, selected=999)
        self.assertEqual(ids, [2, 1, 3, 4])
        self.assertEqual(model["page"], 1)
        self.assertEqual(model["selected"], 2)
        selected_ids, selected_model = ordered("name", selected=3)
        self.assertEqual(selected_ids, [2, 1, 3, 4])
        self.assertEqual(selected_model["selected"], 3)

        many = self.lua.table(items=self.lua.table(*[self.row(index, "原料%d" % index)
                                                     for index in range(1, 26)]))
        view = self.lua.table(sort="attention", filter="all", page=1)
        paged = self.ns.Inventory.DecisionView(many, view, 10)
        self.assertEqual(paged["pages"], 3)
        view.page = 4
        clamped = self.ns.Inventory.DecisionView(many, view, 10)
        self.assertEqual(clamped["page"], 3)

    def test_view_interactions_are_light_and_leave_report_untouched(self):
        rows = [
            self.row(index, "原料%d" % index, physical=None, difference=None, currentPrice=90, target=110,
                     weightedAverage=150 if index % 2 == 0 else 80)
            for index in range(1, 26)
        ]
        self.install_rows(rows)
        frame = self.open_inventory()
        self.lua.execute(r"""
            searchCalls, chainCalls, writeCalls = 0, 0, 0
            ns.SearchInAH = function() searchCalls = searchCalls + 1 end
            ns.GetChain = function() chainCalls = chainCalls + 1 end
            ns.RecordManualPurchase = function() writeCalls = writeCalls + 1 end
            originalReport = deepCopy(inventoryFixture)
        """)
        timers = len(self.lua.globals().timers)
        objects = len(self.lua.globals().uiObjects)
        for key in ("name", "qty", "cost", "target", "price"):
            self.click(frame.headers[key])
            self.click(frame.headers[key])
            self.click(frame.sortReset)
        for key in ("todo", "lower", "restock", "unknown", "all"):
            self.click(frame.chips[key])
        self.click(self.ns.window.next)
        self.click(self.ns.window.prev)
        self.click(frame.reviewNext)
        self.assertEqual(self.lua.globals().searchCalls, 0)
        self.assertEqual(self.lua.globals().chainCalls, 0)
        self.assertEqual(self.lua.globals().writeCalls, 0)
        self.assertEqual(len(self.lua.globals().timers), timers)
        self.assertEqual(len(self.lua.globals().uiObjects), objects)
        self.assertEqual(self.ns.inventoryView.drawer, None)
        self.assertTrue(self.lua.eval("deepEqual(originalReport, inventoryFixture)"))
        self.assertFalse(frame.moreMenu.IsShown(frame.moreMenu))
        self.assertFalse(frame.inventoryDrawer.IsShown(frame.inventoryDrawer))


if __name__ == "__main__":
    unittest.main()
