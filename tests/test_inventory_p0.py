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

FIXTURES = r"""
UnitGUID = function(unit) return "Player-1-TESTGUID" end
UnitName = function(unit) return "Tester" end
GetRealmName = function() return "TestRealm" end
C_Item = {
    GetItemInfo = function(id)
        if tonumber(id) == 13468 then return "黑莲花", nil, 2 end
        return nil
    end,
    GetItemInfoInstant = function(id) return tonumber(id) end,
    GetItemCount = function(id, includeBank, includeUses, includeReagentBank, includeAccountBank)
        if tonumber(id) ~= 13468 then return 0 end
        local count = 10
        if includeBank then count = count + 5 end
        if includeReagentBank then count = count + 2 end
        if includeAccountBank then count = count + 1 end
        return count
    end,
}
Enum = {
    BagIndex = { ReagentBag = 5, CharacterBankTab_1 = 6, CharacterBankTab_9 = 14,
                 AccountBankTab_1 = 15, AccountBankTab_9 = 23 },
    BankType = { Character = 0, Guild = 1, Account = 2 },
}
C_Container = { GetContainerNumSlots = function(index) return index >= 5 and 98 or 0 end }
C_Bank = { FetchViewableBankTypes = function() return { 0, 2 } end }
WuxianCraftData = {
    schemaVersion = 2,
    feeRate = 0.05,
    items = {
        [13468] = { name = "黑莲花", q = 2, ilvl = 60 },
        [200] = { name = "成品甲", q = 2, ilvl = 60 },
        [300] = { name = "其他材料", q = 1, ilvl = 50 },
        [400] = { name = "缺料成品", q = 2, ilvl = 60 },
        [500] = { name = "无价材料", q = 1, ilvl = 50 },
        [600] = { name = "单料成品", q = 2, ilvl = 60 },
    },
    markets = {
        horde = { market = "forever.pvp.horde.cn", observedCst = "2026-12-27 06:00:00", items = {
            [13468] = { p = 1000, qty = 20, tr = 90 },
            [200] = { p = 5000, qty = 10, tr = 90 },
            [300] = { p = 200, qty = 10, tr = 90 },
            [400] = { p = 7000, qty = 10, tr = 90 },
            [500] = { p = 0, qty = 0, tr = 0 },
            [600] = { p = 1000, qty = 10, tr = 90 },
        } },
        alliance = { market = "forever.pvp.alliance.cn", observedCst = "2026-12-27 06:00:00", items = {
            [13468] = { p = 2000, qty = 20, tr = 90 },
            [200] = { p = 8000, qty = 10, tr = 90 },
            [300] = { p = 400, qty = 10, tr = 90 },
            [400] = { p = 9000, qty = 10, tr = 90 },
            [500] = { p = 0, qty = 0, tr = 0 },
            [600] = { p = 2000, qty = 10, tr = 90 },
        } },
        neutral = { market = "forever.pvp.neutral.cn", observedCst = "2026-12-27 06:00:00", items = {} },
    },
    rows = {
        { item = 200, name = "成品甲", recipe = "成品甲", q = 2, sk = 171, prof = "炼金术",
          sp = 0, y = 1, g = 2, out = 1, spec = "", reags = { {13468, 2}, {300, 3} }, prods = { {200, 1} } },
        { item = 400, name = "缺料成品", recipe = "缺料成品", q = 2, sk = 171, prof = "炼金术",
          sp = 0, y = 1, g = 2, out = 1, spec = "", reags = { {13468, 1}, {500, 1} }, prods = { {400, 1} } },
        { item = 600, name = "单料成品", recipe = "单料成品", q = 2, sk = 171, prof = "炼金术",
          sp = 0, y = 1, g = 2, out = 1, spec = "", reags = { {13468, 4} }, prods = { {600, 1} } },
    },
    vendors = {},
}
"""


def lua_table(lua, **values):
    return lua.table(**values)


@unittest.skipIf(LuaRuntime is None, "install lupa to execute the Lua regression suite")
class InventoryPureCalculationTests(unittest.TestCase):
    def setUp(self):
        self.lua = LuaRuntime(unpack_returned_tuples=True)
        self.lua.execute(STUBS)
        self.lua.execute(FIXTURES)
        with open(MAIN_PATH, "r", encoding="utf-8") as f:
            self.lua.execute(f.read(), "WuxianCraft", self.lua.table())
        self.ns = self.lua.globals().WoWBridgeNS["WuxianCraft"]
        with open(INVENTORY_PATH, "r", encoding="utf-8") as f:
            self.lua.execute(f.read(), "WuxianCraft", self.ns)
        self.inv = self.ns.Inventory

    def lot(self, item_id, remaining, total_cost, at, lot_id):
        return self.lua.table(
            id=lot_id, itemID=item_id, quantity=remaining, remaining=remaining,
            totalCost=total_cost, remainingCost=total_cost,
            unitCost=(total_cost / remaining if total_cost is not None else None),
            time=at, source="manual", ah="unknown",
        )

    def test_copper_quantity_and_item_link_parsing(self):
        cases = (("1.5金", 15000), ("2g", 20000), ("125铜", 125), ("125", 125),
                 ("0", 0), ("-1", None), ("abc", None), ("1银", None))
        for text, expected in cases:
            with self.subTest(text=text):
                self.assertEqual(self.inv.ParseCopper(text), expected)
        self.assertEqual(self.inv.ParseQuantity("12"), 12)
        self.assertIsNone(self.inv.ParseQuantity("1.5"))
        self.assertIsNone(self.inv.ParseQuantity("0"))
        link = "|Hitem:13468:0:0:0|h[黑莲花]|h"
        self.assertEqual(self.inv.ParseItemID(link), 13468)
        self.assertEqual(self.inv.ParseItemID(" 13468 "), 13468)
        self.assertIsNone(self.inv.ParseItemID("item:abc"))

    def test_default_watch_character_isolation_and_invalid_purchase(self):
        char = self.ns.GetInventoryChar()
        self.assertEqual(char["watch"][1]["itemID"], 13468)
        self.assertTrue(char["watch"][1]["pinned"])
        before = len(char["lots"])
        self.lua.execute("ns = WoWBridgeNS['WuxianCraft']")
        values = self.lua.eval("{ ns.RecordManualPurchase(13468, '1.5', 100, nil, 'horde') }")
        self.assertIsNone(values[1])
        self.assertEqual(values[2], "invalid_quantity")
        self.assertEqual(len(char["lots"]), before)
        self.lua.execute('UnitGUID = function() return "Player-1-OTHER" end')
        other = self.ns.GetInventoryChar()
        self.assertEqual(len(other["lots"]), 0)
        self.assertIsNot(other, char)

    def test_manual_lots_weighted_cost_fifo_and_stocktake(self):
        first = self.ns.RecordManualPurchase(13468, 5, 100, None, "horde")
        second = self.ns.RecordManualPurchase(13468, 5, None, 1000, "alliance")
        self.assertEqual(first["totalCost"], 500)
        self.assertEqual(second["unitCost"], 200)
        char = self.ns.GetInventoryChar()
        summary = self.inv.SummarizeLots(char["lots"], 13468)
        self.assertEqual(summary["quantity"], 10)
        self.assertEqual(summary["holdingCost"], 1500)
        self.assertEqual(summary["weightedAverage"], 150)
        allocation = self.inv.AllocateFIFO(char["lots"], 13468, 7)
        self.assertEqual(allocation["totalCost"], 900)
        self.assertEqual(allocation["allocations"][1]["quantity"], 5)
        self.assertEqual(allocation["allocations"][2]["quantity"], 2)
        adjusted = self.ns.StocktakeInventory(13468, 8, None, None)
        self.assertTrue(adjusted["ok"])
        self.assertEqual(adjusted["difference"], -2)
        self.assertEqual(char["lots"][1]["remaining"], 3)
        self.assertEqual(char["lots"][1]["remainingCost"], 300)
        self.assertEqual(char["entries"][len(char["entries"])]["type"], "stocktake")

    def test_unknown_cost_is_not_zero_and_fifo_is_incomplete(self):
        lots = self.lua.table(self.lot(13468, 5, 500, 10, 1), self.lot(13468, 3, None, 20, 2))
        summary = self.inv.SummarizeLots(lots, 13468)
        self.assertEqual(summary["quantity"], 8)
        self.assertEqual(summary["knownQuantity"], 5)
        self.assertEqual(summary["unknownQuantity"], 3)
        self.assertEqual(summary["knownCost"], 500)
        self.assertIsNone(summary["holdingCost"])
        self.assertFalse(summary["costComplete"])
        allocation = self.inv.AllocateFIFO(lots, 13468, 7)
        self.assertIsNone(allocation["totalCost"])
        self.assertEqual(allocation["knownCost"], 500)
        self.assertFalse(allocation["complete"])
        char = self.ns.GetInventoryChar()
        self.ns.StocktakeInventory(13468, 3, None, None)
        self.assertEqual(char["lots"][1]["quantity"], 3)
        self.assertIsNone(char["lots"][1]["totalCost"])
        self.assertIsNone(char["lots"][1]["unitCost"])

    def test_targets_use_selected_house_and_skip_missing_other_material(self):
        self.ns.SelectAuctionHouse("horde")
        horde = self.inv.ComputeTargets(13468, self.ns.GetPriceMap("horde"),
                                        self.lua.globals().WuxianCraftData["rows"], 0.05, 0.10, 10)
        self.assertAlmostEqual(horde["craftTarget"], 1730.625)
        self.assertAlmostEqual(horde["craftBreakEven"], 1956.25)
        self.assertAlmostEqual(horde["resaleTarget"], 812.25)
        self.assertAlmostEqual(horde["target"], 1730.625)
        self.assertEqual(horde["targetSource"], "craft")
        self.assertEqual(horde["craftCount"], 5)
        self.assertEqual(len(horde["recipes"]), 2)
        self.assertEqual(horde["skipped"], 1)
        self.assertEqual(horde["recipes"][1]["name"], "成品甲")
        self.assertEqual(horde["recipes"][1]["otherCost"], 600)
        alliance = self.inv.ComputeTargets(13468, self.ns.GetPriceMap("alliance"),
                                           self.lua.globals().WuxianCraftData["rows"], 0.05, 0.10, 10)
        self.assertAlmostEqual(alliance["craftTarget"], 2649)
        self.assertAlmostEqual(alliance["resaleTarget"], 1624.5)
        neutral = self.inv.ComputeTargets(13468, self.ns.GetPriceMap("neutral"),
                                          self.lua.globals().WuxianCraftData["rows"], 0.05, 0.10, 10)
        self.assertIsNone(neutral["target"])
        self.assertIsNone(neutral["resaleTarget"])

    def test_valuation_suppresses_profit_for_unknown_or_mismatched_inventory(self):
        ledger = self.lua.table(quantity=10, holdingCost=1500, costComplete=True)
        good = self.inv.ComputeValuation(self.lua.table(
            physical=10, ledger=ledger, currentPrice=1000, conservativeNet=900))
        self.assertEqual(good["replacementCost"], 10000)
        self.assertEqual(good["conservativeValue"], 9000)
        self.assertEqual(good["profit"], 7500)
        self.assertFalse(good["lowConfidence"])
        mismatch = self.inv.ComputeValuation(self.lua.table(
            physical=12, ledger=ledger, currentPrice=1000, conservativeNet=900))
        self.assertIsNone(mismatch["profit"])
        self.assertEqual(mismatch["difference"], 2)
        self.assertTrue(mismatch["lowConfidence"])
        unknown = self.inv.ComputeValuation(self.lua.table(
            physical=10, ledger=self.lua.table(quantity=10, knownCost=500, costComplete=False),
            currentPrice=1000, conservativeNet=900))
        self.assertIsNone(unknown["profit"])
        self.assertIsNone(unknown["holdingCost"])
        missing = self.inv.ComputeValuation(self.lua.table(
            physical=None, ledger=ledger, currentPrice=1000, conservativeNet=900))
        self.assertIsNone(missing["replacementCost"])
        self.assertIsNone(missing["difference"])


@unittest.skipIf(LuaRuntime is None, "install lupa to execute the Lua regression suite")
class JournalatorAndIntegrationTests(unittest.TestCase):
    def setUp(self):
        self.lua = LuaRuntime(unpack_returned_tuples=True)
        self.lua.execute(STUBS)
        self.lua.execute(FIXTURES)
        with open(MAIN_PATH, "r", encoding="utf-8") as f:
            self.lua.execute(f.read(), "WuxianCraft", self.lua.table())
        self.ns = self.lua.globals().WoWBridgeNS["WuxianCraft"]
        with open(INVENTORY_PATH, "r", encoding="utf-8") as f:
            self.lua.execute(f.read(), "WuxianCraft", self.ns)
        self.inv = self.ns.Inventory
        self.context = self.lua.table(key="Player-1-TESTGUID", character="Tester", realm="TestRealm")
        self.journalator = self.lua.table()
        state = self.lua.table()
        logs = self.lua.table()
        logs["Invoices"] = self.lua.table()
        state["Logs"] = logs
        self.journalator["State"] = state
        self.lua.globals().Journalator = self.journalator
        self.watched = self.lua.table()
        self.watched[13468] = "黑莲花"

    def invoice(self, **changes):
        base = dict(invoiceType="buyer", itemLink="|Hitem:13468:0|h[黑莲花]|h",
                    itemName="黑莲花", count=3, value=600, time=12345,
                    source=self.lua.table(character="Tester", realm="TestRealm"))
        base.update(changes)
        return self.lua.table(**base)

    def test_invoice_mapping_fields_evidence_and_dedupe(self):
        invoices = self.lua.table(self.invoice(), self.invoice())
        result = self.inv.MapInvoices(invoices, self.watched, self.lua.table(), self.context)
        self.assertEqual(len(result["candidates"]), 1)
        self.assertEqual(len(result["duplicates"]), 1)
        lot = result["candidates"][1]
        self.assertEqual(lot["itemID"], 13468)
        self.assertEqual(lot["quantity"], 3)
        self.assertEqual(lot["unitCost"], 200)
        self.assertEqual(lot["totalCost"], 600)
        self.assertEqual(lot["source"], "journalator")
        self.assertEqual(lot["ah"], "unknown")
        self.assertEqual(lot["timeSource"], "mail_processed")
        self.assertIn("Tester", lot["dedupeKey"])
        self.assertIn("TestRealm", lot["dedupeKey"])
        existing = self.lua.table()
        existing[lot["dedupeKey"]] = True
        again = self.inv.MapInvoices(self.lua.table(self.invoice()), self.watched, existing, self.context)
        self.assertEqual(len(again["candidates"]), 0)
        self.assertEqual(len(again["duplicates"]), 1)

    def test_invoice_name_fallback_and_required_fields(self):
        fallback = self.invoice(itemLink="|Hunknown:0|h[黑莲花]|h")
        mapped = self.inv.MapInvoices(self.lua.table(fallback), self.watched, self.lua.table(), self.context)
        self.assertEqual(mapped["candidates"][1]["itemID"], 13468)
        invalid = self.lua.table(
            self.invoice(itemLink=None), self.invoice(count=0), self.invoice(value=None),
            self.invoice(itemLink="|Hitem:300:0|h[其他]|h"),
            self.invoice(invoiceType="seller"),
        )
        result = self.inv.MapInvoices(invalid, self.watched, self.lua.table(), self.context)
        self.assertEqual(len(result["candidates"]), 0)
        self.assertEqual(result["ignored"], 2)  # seller and non-watched item
        self.assertEqual(len(result["skipped"]), 3)

    def test_invoice_character_mismatch_is_not_imported(self):
        other = self.invoice(source=self.lua.table(character="Other", realm="TestRealm"))
        result = self.inv.MapInvoices(self.lua.table(other), self.watched, self.lua.table(), self.context)
        self.assertEqual(len(result["candidates"]), 0)
        self.assertEqual(result["skipped"][1]["reason"], "other_character")

    def test_import_preserves_invoice_mail_time_and_is_idempotent(self):
        self.journalator.State.Logs.Invoices[1] = self.invoice()
        first = self.ns.ImportJournalator()
        self.assertTrue(first["ok"])
        self.assertEqual(first["added"], 1)
        char = self.ns.GetInventoryChar()
        self.assertEqual(len(char["lots"]), 1)
        lot = char["lots"][1]
        self.assertEqual(lot["time"], 12345)
        self.assertEqual(lot["evidence"]["timeSource"], "mail_processed")
        self.assertEqual(lot["source"], "journalator")
        self.assertEqual(lot["ah"], "unknown")
        second = self.ns.ImportJournalator()
        self.assertTrue(second["ok"])
        self.assertEqual(second["added"], 0)
        self.assertEqual(second["duplicates"], 1)
        self.assertEqual(len(char["lots"]), 1)

    def test_empty_journalator_reports_monitor_hint_without_affecting_manual_ledger(self):
        result = self.ns.ImportJournalator()
        self.assertFalse(result["ok"])
        self.assertEqual(result["reason"], "no_records")
        self.assertEqual(len(self.ns.GetInventoryChar()["lots"]), 0)

    def test_expose_does_not_initialize_player_inventory(self):
        self.assertIsNone(self.lua.globals().WuxianCraftDB["inventory"])
        report = self.lua.globals().exposes["inventory"](self.lua.table())
        self.assertEqual(report["total"], 1)
        self.assertIsNone(self.lua.globals().WuxianCraftDB["inventory"])

    def test_read_only_expose_uses_current_house_and_reports_components(self):
        self.ns.inventoryBankLoaded = True
        self.ns.SelectAuctionHouse("horde")
        expose = self.lua.globals().exposes["inventory"]
        report = expose(self.lua.table(item=13468))
        self.assertEqual(report["ah"], "horde")
        self.assertEqual(report["total"], 1)
        row = report["items"][1]
        self.assertEqual(row["physical"], 18)
        self.assertEqual(row["components"]["bag"], 10)
        self.assertEqual(row["components"]["bank"], 5)
        self.assertEqual(row["components"]["reagentBank"], 2)
        self.assertEqual(row["components"]["accountBank"], 1)
        self.assertEqual(row["physicalScope"], "bags+bank+reagentBank+accountBank")
        self.assertEqual(row["currentPrice"], 1000)
        self.assertEqual(row["ledger"], 0)
        self.assertEqual(row["difference"], 18)
        self.lua.execute("C_Bank.FetchViewableBankTypes = function() return { 0 } end")
        withoutAccount = expose(self.lua.table(item=13468))["items"][1]
        self.assertEqual(withoutAccount["physical"], 17)
        self.assertIsNone(withoutAccount["components"]["accountBank"])
        self.assertEqual(withoutAccount["physicalScope"], "bags+bank+reagentBank")
        self.assertEqual(withoutAccount["difference"], 17)
        self.ns.SelectAuctionHouse("alliance")
        self.assertEqual(expose(self.lua.table(item=13468))["items"][1]["currentPrice"], 2000)
        self.ns.SelectAuctionHouse("neutral")
        self.assertIsNone(expose(self.lua.table(item=13468))["items"][1]["currentPrice"])
        self.lua.execute("C_Container.GetContainerNumSlots = function() return 0 end")
        unloaded = expose(self.lua.table(item=13468))["items"][1]
        self.assertIsNone(unloaded["physical"])
        self.assertIsNone(unloaded["components"]["bank"])
        self.assertEqual(unloaded["physicalReason"], "bank_component_not_loaded")
        self.assertIsNone(self.lua.globals().exposes["inventory_purchase"])

    def test_third_mode_command_and_old_modes_share_hidden_window(self):
        self.assertFalse(self.ns.window.IsShown(self.ns.window))
        self.lua.globals().SlashCmdList["WUXIANCRAFT"]("库存")
        self.assertEqual(self.ns.mode, "inventory")
        self.assertTrue(self.ns.window.IsShown(self.ns.window))
        self.assertTrue(self.ns.window.inventoryFrame.IsShown(self.ns.window.inventoryFrame))
        self.lua.globals().SlashCmdList["WUXIANCRAFT"]("制造")
        self.assertEqual(self.ns.mode, "craft")
        self.assertFalse(self.ns.window.inventoryFrame.IsShown(self.ns.window.inventoryFrame))
        self.lua.globals().SlashCmdList["WUXIANCRAFT"]("商人")
        self.assertEqual(self.ns.mode, "vendor")
        self.assertFalse(self.ns.window.inventoryFrame.IsShown(self.ns.window.inventoryFrame))
        self.ns.ToggleWindow(False)


if __name__ == "__main__":
    unittest.main()
