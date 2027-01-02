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
class WorkflowCockpitTests(unittest.TestCase):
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

    def command(self, text):
        self.lua.globals().SlashCmdList["WUXIANCRAFT"](text)

    @staticmethod
    def click(button):
        button.GetScript(button, "OnClick")(button)

    @staticmethod
    def values(table):
        return list(table.values())

    def text(self, frame):
        return "\n".join(obj.GetText(obj) for obj in self.values(frame.texts))

    def rect(self, obj, seen=None):
        seen = set() if seen is None else seen
        if id(obj) in seen:
            raise AssertionError("cyclic anchor")
        seen.add(id(obj))
        width, height = float(obj._w or 0), float(obj._h or 0)
        if width <= 0:
            width = float(obj.GetStringWidth(obj) or 0)
        if height <= 0:
            height = float(obj.GetStringHeight(obj) or 0)
        points = self.values(obj._points)
        if not points:
            if obj._allPoints and obj._parent is not None:
                return self.rect(obj._parent, seen)
            return (0, 0, width, height)
        point = points[0]
        relative = point.relative or obj._parent
        left, top, right, bottom = self.rect(relative, seen) if relative is not None else (0, 0, 0, 0)
        anchor = point.relativePoint or point.point
        x = right if "RIGHT" in anchor else ((left + right) / 2 if anchor in ("CENTER", "TOP", "BOTTOM") else left)
        y = bottom if "BOTTOM" in anchor else ((top + bottom) / 2 if anchor in ("LEFT", "RIGHT", "CENTER") else top)
        dx, dy = float(point.x or 0), float(point.y or 0)
        if point.point == "TOPLEFT":
            left, top = x + dx, y - dy
        elif point.point == "TOPRIGHT":
            left, top = x + dx - width, y - dy
        elif point.point == "LEFT":
            left, top = x + dx, y - dy - height / 2
        elif point.point == "RIGHT":
            left, top = x + dx - width, y - dy - height / 2
        elif point.point == "BOTTOMLEFT":
            left, top = x + dx, y - dy - height
        elif point.point == "BOTTOMRIGHT":
            left, top = x + dx - width, y - dy - height
        elif point.point == "BOTTOM":
            left, top = x + dx - width / 2, y - dy - height
        else:
            left, top = x + dx - width / 2, y - dy - height / 2
        return (left, top, left + width, top + height)

    @staticmethod
    def overlap(first, second):
        return (max(first[0], second[0]) < min(first[2], second[2]) - .01
                and max(first[1], second[1]) < min(first[3], second[3]) - .01)

    def test_six_stage_top_bar_and_status_are_bounded_and_do_not_overlap(self):
        for command in ("今日", "制造", "商人", "备料", "生产", "销售", "复盘"):
            with self.subTest(command=command):
                self.command(command)
                window = self.ns.window
                controls = [("title", window.title), ("sub", window.sub)]
                if window.pageSummary and window.pageSummary.IsShown(window.pageSummary):
                    controls.append(("summary", window.pageSummary))
                if window.ahHint and window.ahHint.IsShown(window.ahHint):
                    controls.append(("ahHint", window.ahHint))
                controls += [("stage:" + key, window.modeButtons[key])
                             for key in ("today", "pick", "inventory", "produce", "business", "review")]
                controls += [("ah:" + key, window.ahButtons[key]) for key in ("horde", "alliance", "neutral")]
                if self.ns.mode in ("craft", "vendor"):
                    controls += [("pick:" + key, button) for key, button in window.pickTabs.items()]
                if self.ns.mode == "review":
                    controls += [("review:" + key, button) for key, button in window.reviewTabs.items()]
                self.assertIsNone(window.workflowStatus, "0.24.0 removes the global two-line status bar")
                outer = self.rect(window)
                self.assertEqual((outer[2] - outer[0], outer[3] - outer[1]), (1010, 546))
                rectangles = []
                for name, obj in controls:
                    rect = self.rect(obj)
                    for index, edge in enumerate((outer[0], outer[1], outer[2], outer[3])):
                        if index < 2:
                            self.assertGreaterEqual(rect[index], edge - .01, name)
                        else:
                            self.assertLessEqual(rect[index], edge + .01, name)
                    if name.startswith("stage:"):
                        self.assertNotIn("…", obj.GetText(obj))
                    rectangles.append((name, rect))
                collisions = []
                for index, (first_name, first) in enumerate(rectangles):
                    for second_name, second in rectangles[index + 1:]:
                        if self.overlap(first, second):
                            collisions.append((first_name, second_name))
                self.assertEqual(collisions, [])

    def test_default_toggle_and_all_stage_commands(self):
        self.assertFalse(self.ns.window.IsShown(self.ns.window), "the window must never open automatically")
        self.command("")
        self.assertEqual(self.ns.mode, "today")
        self.assertTrue(self.ns.window.IsShown(self.ns.window))
        self.command("")
        self.assertFalse(self.ns.window.IsShown(self.ns.window))
        cases = {
            "今日": "today", "home": "today", "today": "today",
            "选品": "craft", "pick": "craft",
            "制造": "craft", "craft": "craft",
            "商人": "vendor", "vendor": "vendor",
            "库存": "inventory", "inventory": "inventory",
            "备料": "inventory", "stock": "inventory",
            "生产": "produce", "produce": "produce",
            "销售": "business", "经营": "business",
            "business": "business", "sales": "business",
            "复盘": "review", "review": "review",
        }
        for command, mode in cases.items():
            with self.subTest(command=command):
                self.command(command)
                self.assertEqual(self.ns.mode, mode)
                if mode == "craft" or mode == "vendor":
                    self.assertEqual(self.ns.pickTab, mode)
                self.assertTrue(self.ns.window.IsShown(self.ns.window))

    def test_pick_subtabs_preserve_the_original_table_controls(self):
        self.command("选品")
        window = self.ns.window
        self.assertEqual([window.pickTabs[key].GetText(window.pickTabs[key]) for key in ("craft", "vendor")],
                         ["制造配方", "商人套利"])
        self.assertTrue(window.tabBar.IsShown(window.tabBar))
        self.click(window.pickTabs["vendor"])
        self.assertEqual(self.ns.mode, "vendor")
        self.assertTrue(window.vendorControls[1].IsShown(window.vendorControls[1]))
        self.click(window.pickTabs["craft"])
        self.assertTrue(window.tabBar.IsShown(window.tabBar))
        self.command("备料")
        self.assertTrue(window.inventoryFrame.IsShown(window.inventoryFrame))
        self.assertEqual(window.inventoryInputs["watch"]._points[1].y, -44)

    def test_empty_today_and_production_do_not_invent_counts(self):
        self.command("today")
        today = self.text(self.ns.window.todayFrame)
        for expected in ("今日机会", "行情快照", "今日进度", "待处理", "实盘核对", "待复盘", "成本覆盖"):
            self.assertIn(expected, today)
        for forbidden in ("待备料 0", "待生产 0", "待记销售 0", "待复盘 0"):
            self.assertNotIn(forbidden, today)
        self.command("produce")
        production = self.text(self.ns.window.produceFrame)
        self.assertIn("暂无制作记录", production)
        self.assertIn("去选品", self.ns.window.produceFrame.pickButton.GetText(self.ns.window.produceFrame.pickButton))
        self.click(self.ns.window.produceFrame.pickButton)
        self.assertEqual(self.ns.mode, "craft")

    def test_today_todo_buttons_have_complete_labels_and_route_to_their_stages(self):
        report = self.lua.table(
            today=self.lua.table(count=1, quantity=2, net=1900, knownCOGS=900, knownProfit=1000,
                                 unknownQuantity=1, profit=None, costComplete=False),
            week=self.lua.table(count=1, quantity=2, net=1900, knownCOGS=900, knownProfit=1000,
                                unknownQuantity=1, profit=None, costComplete=False),
            all=self.lua.table(count=1, quantity=2, net=1900, knownCOGS=900, knownProfit=1000,
                               unknownQuantity=1, profit=None, costComplete=False),
            sales=self.lua.table(), skus=self.lua.table(self.lua.table(
                itemID=13468, name="黑莲花", quantity=2, net=1900, knownCOGS=900,
                knownProfit=1000, unknownQuantity=1, profit=None, costComplete=False)),
            inventory=self.lua.table(), staleDays=30)
        inventory = self.lua.table(items=self.lua.table(self.lua.table(
            itemID=13468, name="黑莲花", ledger=4, holdingCost=None, knownCost=300,
            costComplete=False, physical=None, difference=None)))
        self.lua.globals().businessFixture = report
        self.lua.globals().inventoryFixture = inventory
        self.lua.execute("ns.GetBusinessReadOnlyReport = function() return businessFixture end; ns.GetInventoryReadOnlyReport = function() return inventoryFixture end")
        self.command("today")
        rows = self.ns.window.todayFrame.todoRows
        expected = [("去备料", "inventory"), ("去复盘", "review"), ("去销售", "business")]
        for index, (label, mode) in enumerate(expected, 1):
            with self.subTest(label=label):
                self.assertEqual(self.text_row_button(rows[index].button), label)
                self.assertTrue(rows[index].button.IsShown(rows[index].button))
                self.click(rows[index].button)
                self.assertEqual(self.ns.mode, mode)
                if mode == "business":
                    self.assertTrue(self.ns.window.businessFrame.saleDrawer.IsShown(
                        self.ns.window.businessFrame.saleDrawer))
                self.command("today")

    @staticmethod
    def text_row_button(button):
        value = button.GetText(button)
        return value.decode("utf-8") if isinstance(value, bytes) else value

    def test_workflow_rebuild_hides_stale_status_and_pick_tab_controls(self):
        for entry in ("apply", "status", "render"):
            with self.subTest(entry=entry):
                self.command("选品")
                window = self.ns.window
                window.workflowStatus = None
                self.assertIsNone(window.workflowStatus)
                old_status = self.lua.eval("CreateFrame('Frame', nil, ns.window)")
                window.workflowStatus = old_status
                old_tabs = window.pickTabs
                old_status:Show()
                for button in self.values(old_tabs):
                    button.Show(button)
                window._workflowVer = "0.18.0"
                if entry == "apply":
                    self.ns.ApplyWorkflowMode(window, "craft")
                elif entry == "status":
                    self.ns.RenderWorkflowStatus(window)
                else:
                    self.ns.RenderWorkflow(window)
                self.assertFalse(old_status.IsShown(old_status))
                for button in self.values(old_tabs):
                    self.assertFalse(button.IsShown(button))
                self.assertEqual(window._workflowVer, "0.25.0")

    def test_status_and_workflow_pages_never_initialize_saved_variables(self):
        for command in ("今日", "生产", "复盘"):
            with self.subTest(command=command):
                self.lua.globals().WuxianCraftDB = self.lua.table()
                self.command(command)
                self.ns.Render()
                self.assertIsNone(self.lua.eval("WuxianCraftDB.business"),
                                  "workflow status must use the read-only business report")
                self.assertIsNone(self.lua.eval("WuxianCraftDB.inventory"),
                                  "workflow status must use the read-only inventory report")

    def test_status_and_review_preserve_known_and_unknown_values(self):
        report = self.lua.table(
            today=self.lua.table(count=1, quantity=2, net=1900, knownCOGS=900, knownProfit=1000,
                                 unknownQuantity=1, profit=None, costComplete=False),
            week=self.lua.table(count=1, quantity=2, net=1900, knownCOGS=900, knownProfit=1000,
                                unknownQuantity=1, profit=None, costComplete=False),
            all=self.lua.table(count=1, quantity=2, net=1900, knownCOGS=900, knownProfit=1000,
                               unknownQuantity=1, profit=None, costComplete=False),
            sales=self.lua.table(), skus=self.lua.table(self.lua.table(
                itemID=13468, name="很长的合成物品名称用于截断", quantity=2, net=1900,
                knownCOGS=900, knownProfit=1000, unknownQuantity=1, profit=None,
                costComplete=False, costCoveragePct=50)),
            inventory=self.lua.table(self.lua.table(itemID=13468, name="黑莲花", remaining=3,
                ageDays=None, knownCost=None, dailySold=None, turnoverDays=None, stale=False)),
            staleDays=30)
        inventory = self.lua.table(items=self.lua.table(self.lua.table(
            itemID=13468, name="黑莲花", ledger=4, holdingCost=None, knownCost=300,
            costComplete=False, physical=None, difference=None)))
        self.lua.globals().businessFixture = report
        self.lua.globals().inventoryFixture = inventory
        self.lua.execute("ns.GetBusinessReadOnlyReport = function() return businessFixture end; ns.GetInventoryReadOnlyReport = function() return inventoryFixture end")
        self.command("today")
        self.assertIsNone(self.ns.window.workflowStatus, "global status bar removed in 0.24.0")
        self.assertFalse(self.ns.window.pageSummary.IsShown(self.ns.window.pageSummary),
                         "today keeps its own KPIs and does not add a global two-line status bar")
        self.command("review")
        frame = self.ns.window.reviewFrame
        text = self.text(frame)
        for expected in ("今日", "近7自然日", "累计", "SKU", "库龄/周转", "数据质量", "未知成本", "样本不足",
                         "实现利润=净回款-已匹配FIFO成本"):
            self.assertIn(expected, text)
        self.assertNotIn("−", text)
        self.assertNotIn("库龄0天", text)
        for obj in self.values(self.lua.globals().uiObjects):
            if obj._parent is not None and self.lua.eval("rawequalRef(...)", obj._parent, frame):
                self.assertNotEqual(obj._kind, "EditBox")

    def test_production_lists_only_real_crafted_lots(self):
        self.lua.execute("ns.GetBusinessReadOnlyReport = function() return { today={count=0,net=0,knownProfit=0,costComplete=true}, inventory={} } end")
        self.lua.execute(r"""
            local char = ns.PeekInventoryChar()
            char.lots = {
                {id=9,itemID=200,quantity=5,remaining=3,time=12345,totalCost=nil,remainingCost=nil,source='crafted'},
                {id=10,itemID=200,quantity=2,remaining=0,time=12344,totalCost=200,remainingCost=0,source='crafted'},
                {id=11,itemID=200,quantity=1,remaining=1,time=12343,totalCost=100,remainingCost=100,source='manual'},
            }
            char.entries = {}
            ns.PeekInventoryChar = function() return char end
        """)
        self.command("produce")
        frame = self.ns.window.produceFrame
        self.assertIn("成品甲", frame.rows[1].fs["name"].GetText(frame.rows[1].fs["name"]))
        self.assertIn("3/5", frame.rows[1].fs["remaining"].GetText(frame.rows[1].fs["remaining"]))
        self.assertIn("未完整", frame.rows[1].fs["status"].GetText(frame.rows[1].fs["status"]))
        self.assertEqual(frame.rows[2].productionRun["id"], 10, "sold-out crafted runs remain in history")
        self.assertFalse(frame.rows[3].IsShown(frame.rows[3]), "manual lots are not production runs")
        self.assertNotIn("计划生产", self.text(frame))


class WorkflowStaticTests(unittest.TestCase):
    def test_workflow_module_is_read_only_except_explicit_sales_and_inventory_ui(self):
        with io.open(os.path.join(ADDON, "Workflow.lua"), encoding="utf-8") as handle:
            source = handle.read()
        for forbidden in ("C_Timer", "NewTicker", 'SetScript("OnUpdate"', "hooksecurefunc", "ChatEdit_InsertLink",
                          "BuyAuctionItem", "PlaceAuctionBid", "PostAuction", "PostItem", "PostCommodity",
                          "CraftRecipe", "RecraftRecipe", "SendMail", "SendChatMessage", "RecordManualSale(",
                          "RecordManualPurchase(", "StocktakeInventory("):
            self.assertNotIn(forbidden, source)


if __name__ == "__main__":
    unittest.main()
