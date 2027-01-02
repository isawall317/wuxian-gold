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
            reportCalls = { businessReadOnly = 0, inventoryReadOnly = 0, business = 0, inventory = 0,
                            chain = 0, inventoryLight = 0 }
            local function counted(name, key)
                local original = ns[name]
                ns[name] = function(...)
                    reportCalls[key] = reportCalls[key] + 1
                    return original(...)
                end
            end
            counted("GetBusinessReadOnlyReport", "businessReadOnly")
            counted("GetBusinessReport", "business")
            counted("GetInventoryReport", "inventory")
            if ns.GetChain then counted("GetChain", "chain") end
            -- 轻量库存摘要与完整只读报告共用入口，靠 skipChain 区分计数。
            local readOnly = ns.GetInventoryReadOnlyReport
            ns.GetInventoryReadOnlyReport = function(args)
                if type(args) == "table" and args.skipChain == true then
                    reportCalls.inventoryLight = reportCalls.inventoryLight + 1
                else
                    reportCalls.inventoryReadOnly = reportCalls.inventoryReadOnly + 1
                end
                return readOnly(args)
            end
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
        expected = {
            "today": (1, 1),
            "produce": (0, 0),
            "review": (1, 1),
        }
        for command, (business_count, inventory_count) in expected.items():
            with self.subTest(mode=command):
                self.command(command)
                self.reset_calls()
                self.ns.Render(True)
                self.assertEqual(self.calls("businessReadOnly"), business_count)
                self.assertEqual(self.calls("inventoryLight"), inventory_count)
                self.assertEqual(self.calls("inventoryReadOnly"), 0)
                self.assertEqual(self.calls("business"), 0)
                self.assertEqual(self.calls("inventory"), 0)
                self.assertIsNone(self.ns.window.workflowStatus,
                                  "0.24.0 has no global two-line status bar")
                self.ns.Render(True)
                self.assertEqual(self.calls("businessReadOnly"), business_count * 2,
                                 "a later Render must not reuse a stale cross-event report")
                self.assertEqual(self.calls("inventoryLight"), inventory_count * 2)

    def test_non_inventory_modes_never_build_the_full_chain(self):
        self.command("今日")
        expected = {"今日": 1, "produce": 0, "review": 1, "销售": 0, "选品": 0}
        for command, inventory_count in expected.items():
            with self.subTest(mode=command):
                self.command(command)
                self.reset_calls()
                self.ns.Render(True)
                self.assertEqual(self.calls("chain"), 0,
                                 "非库存页面不得触发完整产业链计算")
                self.assertEqual(self.calls("inventoryLight"), inventory_count)
                self.assertEqual(self.calls("inventoryReadOnly"), 0)
                self.assertEqual(self.calls("inventory"), 0)

    def test_inventory_mode_uses_the_light_report_without_building_the_chain(self):
        self.command("备料")
        self.reset_calls()
        self.ns.Render(True)
        self.assertEqual(self.calls("inventory"), 0)
        self.assertEqual(self.calls("inventoryLight"), 1)
        self.assertEqual(self.calls("inventoryReadOnly"), 0)
        self.assertEqual(self.calls("chain"), 0)

    def test_direct_inventory_render_without_a_shared_report_is_also_light(self):
        self.command("今日")
        self.reset_calls()
        self.ns.RenderInventory(self.ns.window)
        self.assertEqual(self.calls("inventory"), 0)
        self.assertEqual(self.calls("inventoryLight"), 1)
        self.assertEqual(self.calls("inventoryReadOnly"), 0)
        self.assertEqual(self.calls("chain"), 0)

    def test_light_inventory_summary_keeps_the_fields_the_status_bar_reads(self):
        self.command("今日")
        full = self.ns.GetInventoryReadOnlyReport()
        light = self.ns.GetInventoryReadOnlyReport(self.lua.table(skipChain=True))
        self.assertEqual(light["total"], full["total"])
        for index in range(1, int(full["total"]) + 1):
            full_row, light_row = full["items"][index], light["items"][index]
            for key in ("itemID", "name", "physical", "difference", "knownCost", "holdingCost",
                        "costComplete", "ledger"):
                self.assertEqual(light_row[key], full_row[key], key)
            self.assertEqual(len(light_row["lots"]), len(full_row["lots"]))
        self.assertIsNone(light["items"][1]["chainKind"])
        self.assertEqual(len(light["items"][1]["leafShares"]), 0)

    def test_inventory_and_business_status_reuse_their_page_reports(self):
        cases = (
            ("备料", "inventoryLight", 1, "businessReadOnly", 0, "business", 0),
            ("销售", "inventoryLight", 0, "businessReadOnly", 0, "business", 1),
        )
        for command, inv_key, inv_count, biz_ro_key, biz_ro_count, biz_key, biz_count in cases:
            with self.subTest(mode=command):
                self.command(command)
                self.reset_calls()
                self.ns.Render(True)
                self.assertEqual(self.calls("inventory"), 0)
                self.assertEqual(self.calls(inv_key), inv_count)
                self.assertEqual(self.calls(biz_ro_key), biz_ro_count)
                self.assertEqual(self.calls(biz_key), biz_count)
                self.assertEqual(self.calls("chain"), 0)

    def test_set_mode_performs_one_report_round(self):
        self.command("今日")
        self.reset_calls()
        self.ns.SetMode("review")
        self.assertEqual(self.calls("businessReadOnly"), 1)
        self.assertEqual(self.calls("inventoryLight"), 1)
        self.assertEqual(self.calls("inventoryReadOnly"), 0)
        self.assertEqual(self.calls("business"), 0)
        self.assertEqual(self.calls("inventory"), 0)
        self.assertEqual(self.calls("chain"), 0)
        self.ns.SetReviewTab("production")
        self.reset_calls()
        self.ns.Render(True)
        self.assertEqual(self.calls("businessReadOnly"), 0,
                         "复盘·生产子页只读取生产归档，不额外构建经营/库存报告")
        self.assertEqual(self.calls("inventoryLight"), 0)
        self.ns.SetReviewTab("business")
    def test_main_hot_reload_rebuilds_a_0_18_0_window_and_reports_once(self):
        self.command("今日")
        old_window = self.ns.window
        old_window._craftVer = "0.18.0"
        old_window.Show(old_window)
        with io.open(os.path.join(ADDON, "WuxianCraft.lua"), encoding="utf-8") as handle:
            self.lua.execute(handle.read(), "WuxianCraft", self.ns)
        self.assertFalse(self.lua.eval("rawequalRef(...)", old_window, self.ns.window))
        self.assertFalse(old_window.IsShown(old_window))
        self.assertEqual(self.ns.window._craftVer, "0.25.0")
        self.reset_calls()
        self.ns.Render(True)
        self.assertEqual(self.calls("businessReadOnly"), 1)
        self.assertEqual(self.calls("inventoryLight"), 1)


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


@unittest.skipIf(LuaRuntime is None, "install lupa to execute Lua")
class RealSnapshotRenderBudgetTests(unittest.TestCase):
    """真实数据快照上的结构性预算：用调用次数与物化节点数代替脆弱的墙钟断言。"""

    def setUp(self):
        self.lua = LuaRuntime(unpack_returned_tuples=True)
        self.lua.execute(GEOMETRY_STUBS)
        self.lua.execute(FIXTURES)
        self.lua.execute(TIMER_STUBS)
        with io.open(os.path.join(ADDON, "WuxianCraft_Data.lua"), encoding="utf-8-sig") as handle:
            self.lua.execute(handle.read())
        self.lua.globals().WuxianCraftDB = self.lua.table()
        for name in ("WuxianCraft.lua", "Inventory.lua", "Business.lua", "BusinessUI.lua", "Workflow.lua"):
            with io.open(os.path.join(ADDON, name), encoding="utf-8") as handle:
                namespace = self.lua.table() if name == "WuxianCraft.lua" else self.lua.globals().WoWBridgeNS["WuxianCraft"]
                self.lua.execute(handle.read(), "WuxianCraft", namespace)
        self.ns = self.lua.globals().WoWBridgeNS["WuxianCraft"]
        self.lua.globals().ns = self.ns
        self.lua.execute(r"""
            chainCalls = 0
            local original = ns.GetChain
            ns.GetChain = function(...)
                chainCalls = chainCalls + 1
                return original(...)
            end
            function materializedChainItems()
                local chain = ns.GetChain(ns.GetPriceMap("horde"), "horde")
                local count = 0
                for _ in pairs(chain.items) do count = count + 1 end
                return count, chain.nodeCount
            end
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
            chainFields = { chainKind = true, downstreamCount = true, downstreamExamples = true,
                listedQty = true, pureCraftCost = true, bestAcquisitionCost = true,
                acquisitionChoice = true, acquisitionReason = true, alternatives = true, leafShares = true }
            evalRecipeCalls, lastRecipeMetric = 0, nil
            local evaluateRecipe = ns.Chain.EvaluateRecipe
            ns.Chain.EvaluateRecipe = function(...)
                evalRecipeCalls = evalRecipeCalls + 1
                lastRecipeMetric = evaluateRecipe(...)
                return lastRecipeMetric
            end
        """)
        # 真实快照固定 28 关注：共享下游、多替代路线、未知环、缺失纯链成本与高频叶子/中间品。
        self.lua.execute(r"""
            local counts, produced = {}, {}
            for _, row in ipairs(WuxianCraftData.rows) do
                produced[row.item] = true
                for _, pair in ipairs(row.reags or {}) do
                    counts[pair[1]] = (counts[pair[1]] or 0) + 1
                end
            end
            local leaves, intermediates = {}, {}
            for id in pairs(WuxianCraftData.items) do
                if counts[id] then
                    local target = produced[id] and intermediates or leaves
                    target[#target + 1] = { id = id, count = counts[id] }
                end
            end
            local function byCount(a, b)
                if a.count == b.count then return a.id < b.id end
                return a.count > b.count
            end
            table.sort(leaves, byCount)
            table.sort(intermediates, byCount)
            local char = ns.GetInventoryChar()
            char.watch, char.lots = {}, {}
            local seen = {}
            local function add(id)
                if id and not seen[id] and #char.watch < 28 then
                    seen[id] = true
                    char.watch[#char.watch + 1] = {
                        itemID = id, pinned = #char.watch == 0, addedAt = #char.watch,
                    }
                end
            end
            add(13468)
            add(3577)
            add(7076)
            for _, entry in ipairs(leaves) do
                if #char.watch < 15 then add(entry.id) end
            end
            for _, entry in ipairs(intermediates) do add(entry.id) end
        """)
        # 只同步关注列表，不渲染页面：由各个用例自己决定冷启动后的第一步。
        self.ns.SyncInventoryTracking()
        self.assertEqual(len(self.ns.GetInventoryChar()["watch"]), 28)

    def test_cold_chain_build_materializes_nothing_before_a_query(self):
        self.assertEqual(self.lua.globals().chainCalls, 0)
        self.lua.execute("budgetCount, budgetNodes = materializedChainItems()")
        self.assertEqual(self.lua.globals().budgetCount, 0,
                         "冷启动建链不得为全部节点预计算明细")
        expected_nodes = self.lua.eval(
            "(function() local n = 0 for _ in pairs(WuxianCraftData.items) do n = n + 1 end return n end)()")
        self.assertEqual(self.lua.globals().budgetNodes, expected_nodes)

    def test_full_inventory_report_only_materializes_queried_items(self):
        report = self.ns.GetInventoryReadOnlyReport()
        self.assertEqual(report["total"], 28)
        self.lua.execute("budgetCount, budgetNodes = materializedChainItems()")
        materialized, nodes = self.lua.globals().budgetCount, self.lua.globals().budgetNodes
        self.assertGreater(materialized, 28, "28 关注的完整报告必须真实展开共享下游与叶子占比")
        self.assertLess(materialized, nodes, "完整公开报告也不应物化全部节点")
        self.lua.execute(r"""
            local full = ns.GetInventoryReadOnlyReport()
            local byID = {}
            for _, row in ipairs(full.items) do byID[row.itemID] = row end
            fixtureLeaf = byID[13468]
            fixtureAlternatives = byID[3577].alternatives
            fixtureCycle = byID[7076]
        """)
        self.assertEqual(self.lua.globals().fixtureLeaf["chainKind"], "叶子")
        self.assertGreaterEqual(self.lua.globals().fixtureLeaf["downstreamCount"], 10)
        self.assertGreater(len(self.lua.globals().fixtureLeaf["leafShares"]), 1,
                           "共享原料的完整报告应包含多个下游叶子占比")
        self.assertIsNotNone(self.lua.globals().fixtureAlternatives)
        kinds = {row["chainKind"] for row in report["items"].values()}
        self.assertIn("中间品", kinds)
        self.assertIsNone(self.lua.globals().fixtureCycle["pureCraftCost"])
        self.assertIn("环", self.lua.globals().fixtureCycle["acquisitionReason"])

    def test_inventory_cold_and_invalidated_renders_never_build_the_chain(self):
        self.lua.globals().chainCalls = 0
        self.lua.globals().SlashCmdList["WUXIANCRAFT"]("备料")
        self.assertEqual(self.lua.globals().chainCalls, 0)
        self.assertEqual(self.ns.window["inventoryFrame"]["rows"][1]["report"]["itemID"], 13468)
        self.assertIsNone(self.ns.window["inventoryFrame"]["rows"][1]["report"]["chainKind"])
        self.ns.SelectAuctionHouse("horde", "test_invalidate")
        self.lua.globals().chainCalls = 0
        self.ns.Render(True)
        self.assertEqual(self.lua.globals().chainCalls, 0,
                         "库存页在价格失效后的下一次 Render 也不得建链")

    def test_real_light_and_full_inventory_rows_match_every_non_chain_field(self):
        self.lua.globals().fullReport = self.ns.GetInventoryReadOnlyReport()
        self.lua.globals().lightReport = self.ns.GetInventoryReadOnlyReport(
            self.lua.table(skipChain=True))
        self.lua.execute(r"""
            local fullByID = {}
            for _, row in ipairs(fullReport.items) do fullByID[row.itemID] = row end
            nonChainMismatches = {}
            for _, light in ipairs(lightReport.items) do
                local full = fullByID[light.itemID]
                for key, value in pairs(full) do
                    if not chainFields[key] and not deepEqual(value, light[key]) then
                        nonChainMismatches[#nonChainMismatches + 1] = tostring(light.itemID) .. ":" .. tostring(key)
                    end
                end
            end
        """)
        self.assertEqual(list(self.lua.globals().nonChainMismatches.values()), [])

    def test_real_inventory_hover_hydrates_exact_chain_fields_and_caches_by_price_map(self):
        self.lua.execute(r"""
            local full = ns.GetInventoryReport()
            expectedHover = full.items[1]
            local light = ns.GetInventoryReadOnlyReport({ skipChain = true })
            ns.MakeInventoryUI(ns.window)
            hoverRow = ns.window.inventoryFrame.rows[1]
            hoverRow.report = light.items[1]
            chainGetCalls, leafShareCalls = 0, 0
            local chainGet, leafShares = ns.Chain.Get, ns.Chain.LeafShares
            ns.Chain.Get = function(...)
                chainGetCalls = chainGetCalls + 1
                return chainGet(...)
            end
            ns.Chain.LeafShares = function(...)
                leafShareCalls = leafShareCalls + 1
                return leafShares(...)
            end
            chainCalls = 0
            local enter = hoverRow:GetScript("OnEnter")
            enter(hoverRow)
            enter(hoverRow)
            hoverMismatches = {}
            for key in pairs(chainFields) do
                if not deepEqual(expectedHover[key], hoverRow.report[key]) then
                    hoverMismatches[#hoverMismatches + 1] = key
                end
            end
            cachedGetCalls, cachedLeafCalls = chainGetCalls, leafShareCalls
            ns.SelectAuctionHouse("horde", "hover_invalidate")
            enter(hoverRow)
            invalidatedGetCalls, invalidatedLeafCalls = chainGetCalls, leafShareCalls
        """)
        self.assertEqual(list(self.lua.globals().hoverMismatches.values()), [],
                         "轻量行悬停后必须与完整报告的全部产业链字段完全相同")
        self.assertEqual(self.lua.globals().cachedGetCalls, 1, "同一价格表的重复悬停应复用补水结果")
        self.assertEqual(self.lua.globals().cachedLeafCalls, 1)
        self.assertEqual(self.lua.globals().chainCalls, 2)
        self.assertGreater(self.lua.globals().invalidatedGetCalls, self.lua.globals().cachedGetCalls,
                           "价格失效后悬停必须按新价格表重算而不是使用旧行缓存")
        self.assertEqual(self.lua.globals().invalidatedLeafCalls, 2)

    def test_real_inventory_hover_matches_leaf_alternative_and_cycle_rows(self):
        self.lua.execute(r"""
            local full = ns.GetInventoryReport()
            local light = ns.GetInventoryReadOnlyReport({ skipChain = true })
            local expected, lightweight = {}, {}
            for _, item in ipairs(full.items) do expected[item.itemID] = item end
            for _, item in ipairs(light.items) do lightweight[item.itemID] = item end
            ns.MakeInventoryUI(ns.window)
            hoverRow = ns.window.inventoryFrame.rows[1]
            representativeMismatches = {}
            for _, id in ipairs({ 13468, 3577, 7076 }) do
                hoverRow.report = lightweight[id]
                ns.ShowRowTooltip(hoverRow, hoverRow.report, nil)
                for key in pairs(chainFields) do
                    if not deepEqual(expected[id][key], hoverRow.report[key]) then
                        representativeMismatches[#representativeMismatches + 1] = tostring(id) .. ":" .. key
                    end
                end
                if id == 7076 then
                    cycleTexts = { ns.card.title:GetText(ns.card.title) }
                    for index = 1, ns.card._ti do
                        cycleTexts[#cycleTexts + 1] = ns.card.texts[index].fs:GetText(ns.card.texts[index].fs)
                    end
                    cycleCardText = table.concat(cycleTexts, "\n")
                end
            end
        """)
        self.assertEqual(list(self.lua.globals().representativeMismatches.values()), [])
        self.assertIn("中间品", self.lua.globals().cycleCardText)
        self.assertIn("纯自制 —", self.lua.globals().cycleCardText,
                      "未知纯链成本必须保持 —，不能显示为 0")
        self.assertIn("环", self.lua.globals().cycleCardText)

    def test_non_inventory_render_never_builds_the_chain_even_after_price_invalidation(self):
        for command in ("今日", "复盘", "销售", "produce"):
            with self.subTest(mode=command):
                self.lua.globals().chainCalls = 0
                self.lua.globals().SlashCmdList["WUXIANCRAFT"](command)
                self.assertEqual(self.lua.globals().chainCalls, 0)
                self.ns.Render(True)
                self.assertEqual(self.lua.globals().chainCalls, 0)
                self.ns.SelectAuctionHouse("horde", "test_invalidate")
                self.lua.globals().chainCalls = 0
                self.ns.Render(True)
                self.assertEqual(self.lua.globals().chainCalls, 0,
                                 "InvalidatePrices 后的状态栏渲染也不得重建产业链")

    def test_evalall_does_not_build_or_evaluate_recipe_chains(self):
        with io.open(os.path.join(ADDON, "WuxianCraft.lua"), encoding="utf-8") as handle:
            source = handle.read()
        body = source.split("local function EvalAll(pm, ah)", 1)[1].split("ns.EvalAll = EvalAll", 1)[0]
        self.assertNotIn("GetChain(", body)
        self.assertNotIn("Chain.EvaluateRecipe", body)
        self.lua.globals().evalRecipeCalls = 0
        evaluations = self.ns.EvalAll(self.ns.GetPriceMap("horde"), "horde")
        self.assertEqual(len(evaluations), self.lua.eval("(#WuxianCraftData.rows)"))
        self.assertEqual(self.lua.globals().evalRecipeCalls, 0)
        self.assertTrue(all(row["chain"] is None for row in evaluations.values()),
                        "EvalAll 只生成基础行；制造链指标留到悬停按需计算")

    def test_craft_cold_and_invalidated_renders_do_not_evaluate_all_recipe_chains(self):
        self.lua.globals().evalRecipeCalls = 0
        self.lua.globals().SlashCmdList["WUXIANCRAFT"]("制造")
        self.assertEqual(self.lua.globals().evalRecipeCalls, 0)
        self.ns.SelectAuctionHouse("horde", "craft_invalidate")
        self.lua.globals().evalRecipeCalls = 0
        self.ns.Render(True)
        self.assertEqual(self.lua.globals().evalRecipeCalls, 0)

    def test_public_eval_exposes_are_chain_free_after_every_invalidation(self):
        for name in ("report", "live", "active", "conservative"):
            with self.subTest(expose=name):
                self.ns.SelectAuctionHouse("horde", "expose_invalidate_" + name)
                self.lua.globals().evalRecipeCalls = 0
                result = self.lua.globals().exposes[name](self.lua.table())
                self.assertTrue(result["data"])
                self.assertEqual(self.lua.globals().evalRecipeCalls, 0)

    def test_real_craft_hover_computes_the_identical_metric_on_demand(self):
        self.lua.execute(r"""
            local pm = ns.GetPriceMap("horde")
            local evaluations = ns.EvalAll(pm, "horde")
            for _, e in ipairs(evaluations) do
                if e.r.item == 3577 then hoverEval = e; break end
            end
            expectedRecipeMetric = ns.Chain.EvaluateRecipe(ns.GetChain(pm, "horde"), hoverEval.r, pm)
            evalRecipeCalls, lastRecipeMetric = 0, nil
            ns.ShowRowTooltip(ns.window.rows[1], hoverEval, pm)
            recipeMetricMatches = deepEqual(expectedRecipeMetric, lastRecipeMetric)
        """)
        self.assertTrue(self.lua.globals().recipeMetricMatches,
                        "制造悬停必须现场得到与完整 EvaluateRecipe 相同的全部字段")
        self.assertEqual(self.lua.globals().evalRecipeCalls, 1,
                         "只有被悬停配方需要 EvaluateRecipe，不能复用 EvalAll 的 2301 行预计算")

    def test_exposed_inventory_report_stays_complete_and_ignores_skip_chain(self):
        report = self.lua.globals().exposes["inventory"](self.lua.table(skipChain=True))
        row = report["items"][1]
        self.assertEqual(report["total"], 28)
        self.assertEqual(row["chainKind"], "叶子")
        self.assertGreater(row["downstreamCount"], 0)
        self.assertGreater(len(row["leafShares"]), 0)
        self.assertIsNotNone(row["bestAcquisitionCost"])
        self.lua.globals().exposedFull = report
        self.lua.globals().publicFull = self.ns.GetInventoryReadOnlyReport()
        self.lua.execute(r"""
            local publicByID = {}
            for _, item in ipairs(publicFull.items) do publicByID[item.itemID] = item end
            exposedChainMismatches = {}
            for _, exposed in ipairs(exposedFull.items) do
                local public = publicByID[exposed.itemID]
                for key in pairs(chainFields) do
                    if not deepEqual(public[key], exposed[key]) then
                        exposedChainMismatches[#exposedChainMismatches + 1] = tostring(exposed.itemID) .. ":" .. key
                    end
                end
            end
        """)
        self.assertEqual(list(self.lua.globals().exposedChainMismatches.values()), [])


if __name__ == "__main__":
    unittest.main()
