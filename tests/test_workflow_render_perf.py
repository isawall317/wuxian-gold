import io
import os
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


@unittest.skipIf(LuaRuntime is None, "install lupa to execute Lua")
class RenderReportReuseTests(unittest.TestCase):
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
        self.lua.execute(r"""
            reportCalls = { businessReadOnly = 0, inventoryReadOnly = 0, business = 0, inventory = 0 }
            local function counted(name, key)
                local original = ns[name]
                ns[name] = function(...)
                    reportCalls[key] = reportCalls[key] + 1
                    return original(...)
                end
            end
            counted("GetBusinessReadOnlyReport", "businessReadOnly")
            counted("GetInventoryReadOnlyReport", "inventoryReadOnly")
            counted("GetBusinessReport", "business")
            counted("GetInventoryReport", "inventory")
        """)

    def command(self, text):
        self.lua.globals().SlashCmdList["WUXIANCRAFT"](text)

    def reset_calls(self):
        for key in self.lua.globals().reportCalls.keys():
            self.lua.globals().reportCalls[key] = 0

    def calls(self, key):
        return self.lua.globals().reportCalls[key]

    def test_workflow_render_builds_each_read_only_report_once_and_expires_context(self):
        self.command("今日")
        for command in ("today", "produce", "review"):
            with self.subTest(mode=command):
                self.command(command)
                self.reset_calls()
                self.ns.Render(True)
                self.assertEqual(self.calls("businessReadOnly"), 1)
                self.assertEqual(self.calls("inventoryReadOnly"), 1)
                self.assertEqual(self.calls("business"), 0)
                self.assertEqual(self.calls("inventory"), 0)
                status = self.ns.window.workflowStatus.GetText(self.ns.window.workflowStatus)
                self.assertIn("今日净回款", status)
                self.ns.Render(True)
                self.assertEqual(self.calls("businessReadOnly"), 2,
                                 "a later Render must not reuse a stale cross-event report")
                self.assertEqual(self.calls("inventoryReadOnly"), 2)

    def test_inventory_and_business_status_reuse_their_page_reports(self):
        cases = (
            ("备料", "inventory", "inventoryReadOnly"),
            ("销售", "business", "businessReadOnly"),
        )
        for command, page_key, read_only_key in cases:
            with self.subTest(mode=command):
                self.command(command)
                self.reset_calls()
                self.ns.Render(True)
                self.assertEqual(self.calls(page_key), 1)
                self.assertEqual(self.calls(read_only_key), 0)
                if page_key == "inventory":
                    self.assertEqual(self.calls("businessReadOnly"), 1)
                    self.assertEqual(self.calls("business"), 0)
                else:
                    self.assertEqual(self.calls("inventoryReadOnly"), 1)
                    self.assertEqual(self.calls("inventory"), 0)

    def test_set_mode_performs_one_report_round(self):
        self.command("今日")
        self.reset_calls()
        self.ns.SetMode("review")
        self.assertEqual(self.calls("businessReadOnly"), 1)
        self.assertEqual(self.calls("inventoryReadOnly"), 1)
        self.assertEqual(self.calls("business"), 0)
        self.assertEqual(self.calls("inventory"), 0)
    def test_main_hot_reload_rebuilds_a_0_18_0_window_and_reports_once(self):
        self.command("今日")
        old_window = self.ns.window
        old_window._craftVer = "0.18.0"
        old_window.Show(old_window)
        with io.open(os.path.join(ADDON, "WuxianCraft.lua"), encoding="utf-8") as handle:
            self.lua.execute(handle.read(), "WuxianCraft", self.ns)
        self.assertFalse(self.lua.eval("rawequalRef(...)", old_window, self.ns.window))
        self.assertFalse(old_window.IsShown(old_window))
        self.assertEqual(self.ns.window._craftVer, "0.19.0")
        self.reset_calls()
        self.ns.Render(True)
        self.assertEqual(self.calls("businessReadOnly"), 1)
        self.assertEqual(self.calls("inventoryReadOnly"), 1)


@unittest.skipIf(LuaRuntime is None, "install lupa to execute Lua")
class InventoryTargetIndexTests(unittest.TestCase):
    def setUp(self):
        self.lua = LuaRuntime(unpack_returned_tuples=True)
        self.lua.execute(STUBS)
        self.lua.execute(FIXTURES)
        self.lua.globals().WuxianCraftDB = self.lua.table()
        for name in ("WuxianCraft.lua", "Inventory.lua"):
            with io.open(os.path.join(ADDON, name), encoding="utf-8") as handle:
                namespace = self.lua.table() if name == "WuxianCraft.lua" else self.lua.globals().WoWBridgeNS["WuxianCraft"]
                self.lua.execute(handle.read(), "WuxianCraft", namespace)
        self.ns = self.lua.globals().WoWBridgeNS["WuxianCraft"]
        self.lua.globals().ns = self.ns
        self.lua.execute(r"""
            function deepEqual(a, b)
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
        """)

    def test_report_targets_match_the_public_legacy_calculation(self):
        self.ns.SelectAuctionHouse("horde")
        report = self.ns.GetInventoryReadOnlyReport()
        legacy = self.ns.Inventory.ComputeTargets(13468, self.ns.GetPriceMap("horde"),
                                                  self.lua.globals().WuxianCraftData["rows"], 0.05, 0.10,
                                                  report["items"][1]["physical"])
        self.assertTrue(self.lua.eval("deepEqual(...)", report["items"][1]["targets"], legacy))

    def test_mixed_ids_raw_price_keys_order_and_unknowns_match_legacy(self):
        self.lua.execute(r"""
            local char = ns.GetInventoryChar()
            char.watch = {
                { itemID = 1001, pinned = true, addedAt = 1 },
                { itemID = 2001, pinned = false, addedAt = 2 },
            }
            char.lots = {}
            local rows = {
                { item = 4001, name = "数字目标", recipe = "数字目标", sk = "x", out = 1,
                  reags = { { 1001, 2 }, { 9001, 3 } }, prods = { { 4001, 1 } } },
                { item = 4002, name = "字符串目标", recipe = "字符串目标", sk = "x", out = 2,
                  reags = { { "1001", 1 }, { "item:1001", 2 }, { 9001, 1 } }, prods = { { 4002, 2 } } },
                -- 原始字符串键与不同金额保留材料顺序，索引不能先按解析 ID 改写价格键或重排。
                { item = 4003, name = "原始价格键", recipe = "原始价格键", sk = "x", out = 1,
                  reags = { { 1001, 1 }, { "9001", 7 }, { 9001, 11 } }, prods = { { 4003, 1 } } },
                { item = 4004, name = "未知其他材料", recipe = "未知其他材料", sk = "x", out = 1,
                  reags = { { 1001, 1 }, { "not-an-item", 1 } }, prods = { { 4004, 1 } } },
                { item = 4005, name = "非法目标回退", recipe = "非法目标回退", sk = "x", out = 1,
                  reags = { { "not-an-item", 1 }, { 9001, 1 } }, prods = { { 4005, 1 } } },
                { item = 4006, name = "零用量", recipe = "零用量", sk = "x", out = 1,
                  reags = { { 1001, 0 }, { 9001, 1 } }, prods = { { 4006, 1 } } },
                { item = 4007, name = "未知当前价", recipe = "未知当前价", sk = "x", out = 1,
                  reags = { { 2001, 1 }, { 9001, 1 } }, prods = { { 4007, 1 } } },
            }
            WuxianCraftData.rows = rows
            local items = {}
            for id, price in pairs({ [1001] = 1000, [9001] = 100,
                    [4001] = 5000, [4002] = 6000, [4003] = 7000, [4004] = 8000,
                    [4005] = 9000, [4006] = 10000, [4007] = 11000 }) do
                items[id] = { p = price, qty = 10, tr = 90 }
            end
            -- 与数字 9001 故意不同的原始字符串价格，验证没有改用解析 ID 查询原料价。
            items["9001"] = { p = 300, qty = 10, tr = 90 }
            WuxianCraftData.markets.horde.items = items
            for id in pairs(items) do WuxianCraftData.items[id] = { name = "混合物品" .. tostring(id), q = 1 } end
            WuxianCraftData.items[1001] = { name = "混合原料", q = 1 }
            WuxianCraftData.items[2001] = { name = "未知价原料", q = 1 }
            ns.SelectAuctionHouse("horde")
        """)
        report = self.ns.GetInventoryReadOnlyReport()
        pm = self.ns.GetPriceMap("horde")
        rows = self.lua.globals().WuxianCraftData["rows"]
        self.lua.globals().mixedReport = report
        self.lua.globals().mixedPm = pm
        self.lua.globals().mixedRows = rows
        self.lua.execute(r"""
            mixedMismatches = {}
            for _, row in ipairs(mixedReport.items) do
                local legacy = ns.Inventory.ComputeTargets(row.itemID, mixedPm, mixedRows, 0.05, 0.10, row.physical)
                if not deepEqual(row.targets, legacy) then mixedMismatches[#mixedMismatches + 1] = row.itemID end
            end
            mixedValidRecipes = #mixedReport.items[1].targets.recipes
            mixedUnknownPrice = mixedReport.items[2].currentPrice
            mixedInvalid = ns.Inventory.ComputeTargets("not-an-id", mixedPm, mixedRows, 0.05, 0.10, 10)
            mixedInvalidRecipes = #mixedInvalid.recipes
        """)
        self.assertEqual(list(self.lua.globals().mixedMismatches.values()), [])
        self.assertGreaterEqual(self.lua.globals().mixedValidRecipes, 3,
                                "equivalence must include successful craft-target recipes, not only skipped rows")
        self.assertIsNone(self.lua.globals().mixedUnknownPrice)
        self.assertGreaterEqual(self.lua.globals().mixedInvalidRecipes, 1,
                                "invalid IDs must retain the legacy nil-target scan behavior")

    def test_large_watch_and_recipe_set_is_indexed_and_equivalent(self):
        self.lua.execute(r"""
            local char = ns.GetInventoryChar()
            char.watch, char.lots = {}, {}
            WuxianCraftData.rows = {}
            WuxianCraftData.markets.horde.items = {}
            for id = 1001, 1028 do
                char.watch[#char.watch + 1] = { itemID = id, pinned = false, addedAt = id }
                WuxianCraftData.markets.horde.items[id] = { p = 1000, qty = 10, tr = 90 }
                WuxianCraftData.items[id] = { name = "原料" .. id, q = 1 }
            end
            for index = 1, 2301 do
                local itemID = 1001 + (index - 1) % 28
                local productID = 3000 + index
                local otherID = 9000 + index % 5
                WuxianCraftData.rows[index] = {
                    item = productID, name = "成品" .. productID, recipe = "成品" .. productID,
                    sk = "x", prof = "合成配方", out = 1, reags = { { itemID, 1 }, { otherID, 2 } },
                    prods = { { productID, 1 } },
                }
                WuxianCraftData.markets.horde.items[productID] = { p = 5000, qty = 10, tr = 90 }
                WuxianCraftData.markets.horde.items[otherID] = { p = 100, qty = 10, tr = 90 }
                WuxianCraftData.items[productID] = { name = "成品" .. productID, q = 1 }
                WuxianCraftData.items[otherID] = { name = "辅料" .. otherID, q = 1 }
            end
            ns.SelectAuctionHouse("horde")
            local originalParse = ns.Inventory.ParseItemID
            parseCalls = 0
            ns.Inventory.ParseItemID = function(...)
                parseCalls = parseCalls + 1
                return originalParse(...)
            end
        """)
        report = self.ns.GetInventoryReadOnlyReport()
        self.assertEqual(report["total"], 28)
        self.assertIsNotNone(report["items"][1]["targets"]["craftTarget"],
                             "the large fixture must exercise non-empty successful calculations")
        self.lua.globals().reportParseCalls = self.lua.globals().parseCalls
        self.assertLess(self.lua.globals().reportParseCalls, 12000,
                        "28 watched items must not each rescan all 2301 recipes and reagents")
        self.lua.globals().reportForComparison = report
        self.lua.execute(r"""
            targetMismatches = {}
            local pm = ns.GetPriceMap("horde")
            for _, row in ipairs(reportForComparison.items) do
                local legacy = ns.Inventory.ComputeTargets(row.itemID, pm, WuxianCraftData.rows,
                    WuxianCraftData.feeRate, 0.10, row.physical)
                if not deepEqual(row.targets, legacy) then
                    targetMismatches[#targetMismatches + 1] = row.itemID
                end
            end
        """)
        self.assertEqual(list(self.lua.globals().targetMismatches.values()), [])


if __name__ == "__main__":
    unittest.main()
