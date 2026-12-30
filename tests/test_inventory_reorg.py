import io
import os
import unittest

try:
    from lupa import LuaRuntime
except ImportError:  # pragma: no cover - local Lua dependency
    LuaRuntime = None

from test_inventory_p0 import FIXTURES
from test_inventory_ux import GEOMETRY_STUBS
from test_workshop_lua_errors import TIMER_STUBS

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
ADDON = os.path.join(ROOT, "AddOns", "WuxianCraft")

REORG_STUBS = GEOMETRY_STUBS.replace(
    "function o:Click() end",
    """function o:Click()
        local fn = self:GetScript("OnClick")
        if fn then fn(self) end
    end
    function o:Disable() self._enabled = false end
    function o:Enable() self._enabled = true end
    function o:IsEnabled() return self._enabled ~= false end""",
)


@unittest.skipIf(LuaRuntime is None, "install lupa to execute Lua")
class InventoryReorgTests(unittest.TestCase):
    def setUp(self):
        self.lua = LuaRuntime(unpack_returned_tuples=True)
        self.lua.execute(REORG_STUBS)
        self.lua.execute(FIXTURES)
        self.lua.execute(TIMER_STUBS)
        self.lua.globals().WuxianCraftDB = self.lua.table()
        for name in ("WuxianCraft.lua", "Inventory.lua", "Business.lua", "BusinessUI.lua", "Workflow.lua"):
            with io.open(os.path.join(ADDON, name), encoding="utf-8") as handle:
                namespace = self.lua.table() if name == "WuxianCraft.lua" else self.lua.globals().WoWBridgeNS["WuxianCraft"]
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
        current = changes.pop("currentPrice", 100)
        target = changes.pop("target", 120)
        status = changes.pop("status", "可买/偏低")
        conservative = changes.pop("conservativeValue", 1500)
        values = dict(
            itemID=item_id, name=name, quality=2, pinned=False,
            physical=physical, ledger=ledger, difference=difference,
            physicalComplete=physical is not None, components=self.lua.table(),
            knownCost=known, holdingCost=holding, costComplete=complete,
            unknownCostQuantity=0 if complete else 2, weightedAverage=100,
            currentPrice=current, target=target, targetSource="craft", craftCount=5,
            status=status, conservativeValue=conservative, lots=self.lua.table(), reasons=self.lua.table(),
        )
        values.update(changes)
        values["valuation"] = self.lua.table(
            physical=physical, difference=difference, holdingCost=holding,
            conservativeValue=conservative, profit=(conservative - holding) if conservative is not None and holding is not None and difference == 0 else None,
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

    def test_conclusion_priority_empty_todo_incomplete_buy_and_healthy(self):
        empty = self.ns.Inventory.PageConclusion(self.lua.table(items=self.lua.table()),
                                                 self.ns.Dashboard.InventoryHealth(self.lua.table(items=self.lua.table())))
        self.assertIn("尚无关注原料", empty["title"])
        self.assertIn("更多", empty["detail"])

        todo_row = self.row(1, physical=None, difference=None, status="实盘待观测", holdingCost=None,
                            costComplete=False, conservativeValue=None)
        buy_row = self.row(2)
        report = self.lua.table(items=self.lua.table(todo_row, buy_row))
        health = self.ns.Dashboard.InventoryHealth(report)
        todo = self.ns.Inventory.PageConclusion(report, health)
        self.assertIn("建议先核对 1 种实盘", todo["title"])
        self.assertEqual(todo["tone"], "warning")

        incomplete_report = self.lua.table(items=self.lua.table(
            self.row(1, holdingCost=None, knownCost=500, costComplete=False, status="成本未知", difference=0)))
        incomplete = self.ns.Inventory.PageConclusion(incomplete_report,
                                                       self.ns.Dashboard.InventoryHealth(incomplete_report))
        self.assertIn("成本未完整", incomplete["title"])
        self.assertIn("不代表完整", incomplete["detail"])

        buy_report = self.lua.table(items=self.lua.table(self.row(1), self.row(2)))
        buy = self.ns.Inventory.PageConclusion(buy_report, self.ns.Dashboard.InventoryHealth(buy_report))
        self.assertIn("2 种低于目标买价", buy["title"])

        healthy_report = self.lua.table(items=self.lua.table(self.row(1, status="不建议追价", currentPrice=200)))
        healthy = self.ns.Inventory.PageConclusion(healthy_report,
                                                    self.ns.Dashboard.InventoryHealth(healthy_report))
        self.assertIn("实盘与台账一致", healthy["title"])
        self.assertIn("暂无待核对", healthy["title"])

    def test_kpis_share_health_and_preserve_incomplete_and_zero_ledger(self):
        rows = [
            self.row(1, physical=None, difference=None, holdingCost=None, knownCost=500,
                     costComplete=False, conservativeValue=None, status="实盘待观测", ledger=0),
            self.row(2, ledger=0, physical=0, difference=0, holdingCost=0, knownCost=0,
                     costComplete=True, conservativeValue=None, status="缺价", currentPrice=None, target=None),
        ]
        self.install_rows(rows)
        frame = self.open_inventory()
        health = self.ns.Dashboard.InventoryHealth(self.lua.globals().inventoryFixture)
        self.assertIsNone(health.costCoveragePct)
        self.assertEqual(health.stockTodos, 1)
        self.assertTrue(health.incomplete)
        self.assertTrue(health.valueIncomplete)
        self.assertIn("部分", self.text(frame.kpis[1].sub))
        self.assertEqual(self.text(frame.kpis[2].value), "—")
        self.assertIn("浮盈 —", self.text(frame.kpis[2].sub))
        self.assertEqual(self.text(frame.kpis[3].value), "—")
        self.assertEqual(self.text(frame.kpis[4].value), "1")
        self.assertTrue(frame.reviewNext.IsEnabled(frame.reviewNext))
        self.assertEqual(self.text(frame.reviewNext), "核对下一项")

    def test_six_decision_cells_format_badges_space_and_unknowns(self):
        matched = self.ns.Inventory.DecisionCells(self.row(1, physical=279, ledger=279, difference=0,
                                                           currentPrice=12, target=15))
        self.assertEqual(matched["physical"], "279/279 平")
        self.assertEqual(matched["status"], "●可买")
        self.assertEqual(matched["price"], "12铜 → 15铜 ▲20%")
        self.assertEqual(matched["craft"], "5 次")
        self.assertEqual(matched["holding"], "10银")
        self.assertAlmostEqual(matched["spacePct"], 20)

        unobserved = self.ns.Inventory.DecisionCells(self.row(2, physical=None, ledger=279, difference=None,
                                                              status="实盘待观测"))
        self.assertEqual(unobserved["physical"], "—/279 未盘")
        self.assertEqual(unobserved["status"], "●待核对")
        mismatch = self.ns.Inventory.DecisionCells(self.row(3, physical=281, ledger=279, difference=2,
                                                            status="待盘点", currentPrice=16, target=15,
                                                            statusText="不建议追价"))
        self.assertEqual(mismatch["physical"], "281/279 +2")
        self.assertAlmostEqual(mismatch["spacePct"], 100 / 15)
        self.assertIn("高7%", mismatch["price"])

        unknown = self.ns.Inventory.DecisionCells(self.row(4, holdingCost=None, knownCost=20,
                                                           costComplete=False, unknownCostQuantity=2,
                                                           status="成本未知", currentPrice=None, target=15))
        self.assertEqual(unknown["holding"], "未知")
        self.assertEqual(unknown["price"], "— → 15铜")
        partial = self.ns.Inventory.DecisionCells(self.row(5, holdingCost=840, knownCost=840,
                                                           costComplete=False, unknownCostQuantity=1,
                                                           status="成本未知"))
        self.assertEqual(partial["holding"], "8银40铜 *")
        missing = self.ns.Inventory.DecisionCells(self.row(6, craftCount=None, currentPrice=None, target=None,
                                                           status="缺价"))
        self.assertEqual(missing["craft"], "—")
        self.assertEqual(missing["status"], "●缺价")

    def test_attention_order_is_stable_and_filters_have_exact_counts(self):
        rows = [
            self.row(1, "普通", status="不建议追价", currentPrice=200),
            self.row(2, "可买甲"),
            self.row(3, "待核对", physical=None, difference=None, status="实盘待观测"),
            self.row(4, "未知", holdingCost=None, costComplete=False, status="成本未知"),
            self.row(5, "缺价", currentPrice=None, target=None, status="缺价"),
            self.row(6, "置顶", pinned=True, status="不建议追价", currentPrice=200),
            self.row(7, "可买乙"),
        ]
        report = self.lua.table(items=self.lua.table(*rows))
        view = self.lua.table(page=1, filter="all", sort="attention", desc=False)
        model = self.ns.Inventory.DecisionView(report, view, 12)
        self.assertEqual([row.itemID for row in model["rows"].values()],
                         [6, 3, 2, 7, 4, 5, 1])
        self.assertEqual((model["counts"]["all"], model["counts"]["todo"],
                          model["counts"]["buy"], model["counts"]["unknown"]), (7, 1, 2, 1))
        again = self.ns.Inventory.DecisionView(report, view, 12)
        self.assertEqual([row.itemID for row in again["rows"].values()],
                         [row.itemID for row in model["rows"].values()])

        view.filter = "unknown"
        unknown = self.ns.Inventory.DecisionView(report, view, 12)
        self.assertEqual([row.itemID for row in unknown["rows"].values()], [4])

    def test_chips_reset_page_and_select_first_visible_without_search_or_chain(self):
        rows = [self.row(index, status="不建议追价", currentPrice=200) for index in range(1, 30)]
        rows[0].physical = None
        rows[0].difference = None
        rows[0].status = "实盘待观测"
        self.install_rows(rows)
        frame = self.open_inventory()
        self.ns.inventoryView.page = 3
        self.ns.inventoryView.selected = 29
        self.lua.execute("searchCalls, chainCalls = 0, 0; ns.SearchInAH = function() searchCalls=searchCalls+1 end; ns.GetChain=function() chainCalls=chainCalls+1 end")
        self.click(frame.chips["todo"])
        self.assertEqual(self.ns.inventoryView.page, 1)
        self.assertEqual(self.ns.inventoryView.selected, 1)
        self.assertEqual(self.visible_ids(), [1])
        self.assertEqual((self.lua.globals().searchCalls, self.lua.globals().chainCalls), (0, 0))
        self.click(frame.chips["buy"])
        self.assertIsNone(self.ns.inventoryView.selected)
        self.assertIn("没有符合当前筛选", self.text(frame.selectionSummary))

    def test_header_sort_toggles_and_explicit_attention_reset(self):
        rows = [self.row(1, "乙", craftCount=2), self.row(2, "甲", craftCount=9),
                self.row(3, "丙", craftCount=None)]
        self.install_rows(rows)
        frame = self.open_inventory()
        self.click(frame.headers["craft"])
        self.assertEqual(self.visible_ids(), [1, 2, 3], "unknown values stay last, never become zero")
        self.click(frame.headers["craft"])
        self.assertEqual(self.visible_ids(), [2, 1, 3])
        self.click(frame.headers["name"])
        self.assertEqual(self.ns.inventoryView.sort, "name")
        self.click(frame.sortReset)
        self.assertEqual(self.ns.inventoryView.sort, "attention")
        self.assertEqual(self.ns.inventoryView.page, 1)
        self.assertIn("注意力", self.text(frame.sortReset))

    def test_twelve_row_paging_clamps_and_next_review_cycles_without_side_effects(self):
        rows = []
        for index in range(1, 30):
            rows.append(self.row(index, physical=None, difference=None, status="实盘待观测"))
        self.install_rows(rows)
        frame = self.open_inventory()
        self.assertEqual(len(frame.rows), 12)
        self.assertEqual(self.ns.inventoryView.pages, 3)
        self.assertEqual(len(self.visible_ids()), 12)
        self.lua.execute("searchCalls, chainCalls, writeCalls = 0, 0, 0; ns.SearchInAH=function() searchCalls=searchCalls+1 end; ns.GetChain=function() chainCalls=chainCalls+1 end; ns.RecordManualPurchase=function() writeCalls=writeCalls+1 end")
        self.click(frame.reviewNext)
        self.assertEqual((self.ns.inventoryView.selected, self.ns.inventoryView.page), (2, 1))
        for _ in range(11):
            self.click(frame.reviewNext)
        self.assertEqual((self.ns.inventoryView.selected, self.ns.inventoryView.page), (13, 2))
        for _ in range(16):
            self.click(frame.reviewNext)
        self.assertEqual((self.ns.inventoryView.selected, self.ns.inventoryView.page), (29, 3))
        self.click(frame.reviewNext)
        self.assertEqual((self.ns.inventoryView.selected, self.ns.inventoryView.page), (1, 1))
        self.assertEqual((self.lua.globals().searchCalls, self.lua.globals().chainCalls,
                          self.lua.globals().writeCalls), (0, 0, 0))
        self.click(self.ns.window.next)
        self.assertEqual(self.ns.inventoryView.page, 2)
        self.install_rows(rows[:1])
        self.ns.Render(True)
        self.assertEqual(self.ns.inventoryView.page, 1)

    def test_next_review_disabled_when_everything_is_reconciled(self):
        self.install_rows([self.row(1)])
        frame = self.open_inventory()
        self.assertFalse(frame.reviewNext.IsEnabled(frame.reviewNext))
        self.assertEqual(self.text(frame.reviewNext), "已全部核对")
        self.lua.execute("renderCalls=0; local old=ns.Render; ns.Render=function(...) renderCalls=renderCalls+1; return old(...) end")
        self.click(frame.reviewNext)
        self.assertEqual(self.lua.globals().renderCalls, 0)

    def test_row_conclusion_labels_cover_every_hover_state(self):
        cases = [
            (self.row(1, physical=None, difference=None, status="实盘待观测"), "待核对 · 实盘未观测"),
            (self.row(2, physical=12, ledger=10, difference=2, status="待盘点"), "待核对 · 差异 +2"),
            (self.row(3, holdingCost=None, costComplete=False, status="成本未知"), "成本未知 · 不按 0 计"),
            (self.row(4, currentPrice=None, target=None, status="缺价"), "缺价"),
            (self.row(5, currentPrice=12, target=15), "可买 · 当前价低于目标 20%"),
            (self.row(6, currentPrice=16, target=15, status="不建议追价"), "不建议追价"),
        ]
        for row, expected in cases:
            with self.subTest(expected=expected):
                self.assertIn(expected, self.ns.Inventory.RowConclusion(row)["text"])

    def test_more_menu_is_explicit_and_closes_on_mode_change(self):
        frame = self.open_inventory()
        self.lua.execute("importCalls=0; ns.ImportJournalator=function() importCalls=importCalls+1; return {ok=false,reason='not_loaded',added=0,duplicates=0,skipped=0} end")
        self.assertFalse(frame.moreMenu.IsShown(frame.moreMenu))
        self.assertEqual(self.lua.globals().importCalls, 0)
        self.click(frame.moreButton)
        self.assertTrue(frame.moreMenu.IsShown(frame.moreMenu))
        self.click(frame.importButton)
        self.assertEqual(self.lua.globals().importCalls, 1)
        self.assertFalse(frame.moreMenu.IsShown(frame.moreMenu))
        self.assertIn("Journalator 未加载", self.ns.inventoryStatus)
        self.click(frame.moreButton)
        self.ns.SetMode("today")
        self.assertFalse(frame.moreMenu.IsShown(frame.moreMenu))

    def test_selection_actions_call_existing_watch_functions(self):
        self.install_rows([self.row(13468, "黑莲花")])
        frame = self.open_inventory()
        self.lua.execute("pinCalls, removeCalls = {}, {}; ns.ToggleInventoryPin=function(id) pinCalls[#pinCalls+1]=id; return true,true end; ns.RemoveInventoryWatch=function(id) removeCalls[#removeCalls+1]=id; return true end")
        self.click(frame.pinButton)
        self.click(frame.removeButton)
        self.assertEqual(list(self.lua.globals().pinCalls.values()), [13468])
        self.assertEqual(list(self.lua.globals().removeCalls.values()), [13468])
        self.assertIn("已从关注移除", self.ns.inventoryStatus)

    def open_drawer(self, kind="purchase"):
        self.ns.GetInventoryReadOnlyReport = self.real_inventory_getter
        frame = self.open_inventory()
        self.ns.inventoryView.selected = 13468
        self.assertTrue(self.ns.OpenInventoryDrawer(kind))
        return frame

    def set_drawer_inputs(self, quantity, unit=None, total=None, ah="部落"):
        inputs = self.ns.window.inventoryInputs
        inputs["quantity"].SetText(inputs["quantity"], quantity)
        inputs["unit"].SetText(inputs["unit"], "" if unit is None else unit)
        inputs["total"].SetText(inputs["total"], "" if total is None else total)
        inputs["ah"].SetText(inputs["ah"], ah)

    def test_purchase_drawer_matches_direct_write_and_closes_on_success(self):
        frame = self.open_drawer("purchase")
        self.lua.execute(r"""
            local char = ns.GetInventoryChar()
            ns.RecordManualPurchase(13468, "5", "2金", nil, "部落")
            expectedLots, expectedEntries = deepCopy(char.lots), deepCopy(char.entries)
            char.lots, char.entries, char.nextLot, char.nextEntry = {}, {}, 0, 0
        """)
        self.set_drawer_inputs("5", unit="2金")
        self.click(frame.confirmDrawerButton)
        self.lua.execute("purchaseEqual = deepEqual(expectedLots, ns.GetInventoryChar().lots) and deepEqual(expectedEntries, ns.GetInventoryChar().entries)")
        self.assertTrue(self.lua.globals().purchaseEqual)
        self.assertFalse(frame.inventoryDrawer.IsShown(frame.inventoryDrawer))
        self.assertIsNone(self.ns.inventoryView.drawer)
        self.assertIn("已记采购：5", self.ns.inventoryStatus)

    def test_purchase_drawer_failure_matches_direct_reason_and_does_not_write(self):
        frame = self.open_drawer("purchase")
        direct = self.lua.eval("{ ns.RecordManualPurchase(13468, '5', '2金', '10金', '部落') }")
        self.assertIsNone(direct[1])
        self.assertEqual(direct[2], "ambiguous_cost")
        self.set_drawer_inputs("5", unit="2金", total="10金")
        self.click(frame.confirmDrawerButton)
        self.assertEqual(len(self.ns.GetInventoryChar().lots), 0)
        self.assertTrue(frame.inventoryDrawer.IsShown(frame.inventoryDrawer))
        self.assertIn("未写库：ambiguous_cost", self.ns.inventoryStatus)
        self.assertIn("ambiguous_cost", self.text(frame.drawerStatus))

    def test_stocktake_drawer_matches_direct_unknown_cost_and_esc_cancel(self):
        frame = self.open_drawer("stocktake")
        self.lua.execute(r"""
            local char = ns.GetInventoryChar()
            ns.StocktakeInventory(13468, "12", nil, nil, "部落")
            expectedLots, expectedEntries = deepCopy(char.lots), deepCopy(char.entries)
            char.lots, char.entries, char.nextLot, char.nextEntry = {}, {}, 0, 0
        """)
        self.set_drawer_inputs("12")
        self.click(frame.confirmDrawerButton)
        self.lua.execute("stocktakeEqual = deepEqual(expectedLots, ns.GetInventoryChar().lots) and deepEqual(expectedEntries, ns.GetInventoryChar().entries)")
        self.assertTrue(self.lua.globals().stocktakeEqual)
        self.assertIsNone(self.ns.GetInventoryChar().lots[1].remainingCost)
        self.assertIn("未知成本不会按 0 入账", self.ns.inventoryStatus)

        self.assertTrue(self.ns.OpenInventoryDrawer("stocktake"))
        box = self.ns.window.inventoryInputs["quantity"]
        box.GetScript(box, "OnEscapePressed")(box)
        self.assertFalse(frame.inventoryDrawer.IsShown(frame.inventoryDrawer))
        self.assertIsNone(self.ns.inventoryView.drawer)

    def test_drawer_failure_cancel_and_window_close_clean_transient_state(self):
        frame = self.open_drawer("stocktake")
        self.set_drawer_inputs("not-a-number")
        self.click(frame.confirmDrawerButton)
        self.assertTrue(frame.inventoryDrawer.IsShown(frame.inventoryDrawer))
        self.assertEqual(len(self.ns.GetInventoryChar().lots), 0)
        self.assertIn("盘点未写库：invalid_quantity", self.ns.inventoryStatus)
        self.click(frame.cancelDrawerButton)
        self.assertIsNone(self.ns.inventoryView.drawer)
        self.ns.OpenInventoryDrawer("purchase")
        self.click(frame.moreButton)
        self.ns.ToggleWindow(False)
        self.assertIsNone(self.ns.inventoryView.drawer)
        self.assertFalse(frame.inventoryDrawer.IsShown(frame.inventoryDrawer))
        self.assertFalse(frame.moreMenu.IsShown(frame.moreMenu))

    def test_repeated_view_actions_reuse_fixed_ui_objects(self):
        rows = [self.row(index, physical=None, difference=None, status="实盘待观测") for index in range(1, 20)]
        self.install_rows(rows)
        frame = self.open_inventory()
        self.lua.execute("chainCalls=0; ns.GetChain=function() chainCalls=chainCalls+1 end")
        count = len(self.lua.globals().uiObjects)
        for _ in range(3):
            self.click(frame.chips["todo"])
            self.click(frame.headers["craft"])
            self.click(frame.sortReset)
            self.click(self.ns.window.next)
            self.click(self.ns.window.prev)
        self.assertEqual(len(self.lua.globals().uiObjects), count)
        self.assertEqual(self.lua.globals().chainCalls, 0)


if __name__ == "__main__":
    unittest.main()
