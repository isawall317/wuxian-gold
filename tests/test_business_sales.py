import copy
import io
import os
import unittest

try:
    from lupa import LuaRuntime
except ImportError:
    LuaRuntime = None

from test_auction_house_separation import STUBS
from test_inventory_p0 import FIXTURES

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
ADDON = os.path.join(ROOT, "AddOns", "WuxianCraft")


@unittest.skipIf(LuaRuntime is None, "install lupa to execute Lua")
class BusinessSalesTests(unittest.TestCase):
    def setUp(self):
        self.lua = LuaRuntime(unpack_returned_tuples=True)
        self.lua.execute(STUBS)
        self.lua.execute(FIXTURES)
        self.lua.execute("testNow = 2000000; time = function() return testNow end; difftime = function(a, b) return a - b end")
        self.lua.execute(r"""
            date = function(_, value)
                return { year = 1970, month = 1, day = math.floor(value / 86400) + 1 }
            end
            time = function(value)
                if type(value) == "table" then return (value.day - 1) * 86400 end
                return testNow
            end
        """)
        for name in ("WuxianCraft.lua", "Inventory.lua", "Business.lua"):
            with io.open(os.path.join(ADDON, name), encoding="utf-8") as handle:
                self.lua.execute(handle.read(), "WuxianCraft", self.lua.table() if name == "WuxianCraft.lua" else self.lua.globals().WoWBridgeNS["WuxianCraft"])
        self.ns = self.lua.globals().WoWBridgeNS["WuxianCraft"]
        self.lua.globals().ns = self.ns
        self.business = self.ns.Business

    def sale(self, **changes):
        values = dict(operationID="manual-1", itemID=13468, quantity=2, total=1000,
                      ah="horde", note="synthetic")
        values.update(changes)
        return self.lua.table(**values)

    def test_manual_sale_rounds_fee_and_deducts_multiple_lots(self):
        self.ns.RecordManualPurchase(13468, 1, 100, None, "horde")
        self.ns.RecordManualPurchase(13468, 4, None, 800, "horde")
        result = self.ns.RecordManualSale(self.sale(quantity=3))
        self.assertTrue(result["ok"])
        sale = result["sale"]
        self.assertEqual((sale["gross"], sale["fee"], sale["net"]), (1000, 50, 950))
        self.assertEqual((sale["feeSource"], sale["feeRate"]), ("estimated_rate", 0.05))
        self.assertEqual((sale["knownCOGS"], sale["unknownQuantity"]), (500, 0))
        self.assertEqual((sale["profit"], sale["costComplete"]), (450, True))
        self.assertEqual(len(sale["allocations"]), 2)
        self.assertEqual(self.lua.eval("#WuxianCraftDB.business.chars['Player-1-TESTGUID'].sales"), 1)
        self.assertEqual(self.lua.eval("#WuxianCraftDB.business.chars['Player-1-TESTGUID'].saleOut"), 1)
        lots = self.ns.GetInventoryChar()["lots"]
        self.assertEqual((lots[1]["remaining"], lots[1]["remainingCost"]), (0, 0))
        self.assertEqual((lots[2]["remaining"], lots[2]["remainingCost"]), (2, 400))
        self.assertEqual(self.ns.GetInventoryChar()["entries"][3]["type"], "sale_out")
        self.assertEqual(self.ns.GetInventoryChar()["entries"][3]["operationID"], "manual-1")

    def test_explicit_actual_fee_zero_and_unit_price_are_supported(self):
        result = self.ns.RecordManualSale(self.sale(total=None, unitPrice=500, fee=0))
        sale = result["sale"]
        self.assertEqual((sale["gross"], sale["fee"], sale["net"]), (1000, 0, 1000))
        self.assertEqual(sale["feeSource"], "actual")
        self.assertIsNone(sale["feeRate"])

    def test_unknown_cost_and_shortage_are_not_zero_or_negative(self):
        self.ns.RecordManualPurchase(13468, 2, 100, None, "horde")
        self.ns.StocktakeInventory(13468, 3, None, None, "horde")
        result = self.ns.RecordManualSale(self.sale(quantity=5))
        sale = result["sale"]
        self.assertEqual(sale["knownCOGS"], 200)
        self.assertEqual(sale["unknownQuantity"], 3)
        self.assertIsNone(sale["totalCOGS"])
        self.assertIsNone(sale["profit"])
        self.assertEqual(sale["knownProfit"], 750)
        self.assertFalse(sale["costComplete"])
        self.assertEqual(self.business.SummarizeLots(self.ns.GetInventoryChar()["lots"], 13468)["quantity"], 0)
        unknown = self.ns.RecordManualSale(self.sale(operationID="no-stock", quantity=1))
        self.assertEqual(unknown["sale"]["unknownQuantity"], 1)
        self.assertIsNone(unknown["sale"]["profit"])

    def test_invalid_input_and_double_click_never_write(self):
        self.ns.RecordManualPurchase(13468, 5, 100, None, "horde")
        for changes in ({}, {"quantity": 0}, {"quantity": 1.5}, {"quantity": "1/0"},
                        {"total": -1}, {"total": 0}, {"ah": "unknown"}, {"operationID": "  "},
                        {"fee": 1001}, {"fee": -1}, {"unitPrice": 500}, {"note": "x" * 300}):
            values = dict(changes)
            if not changes:
                values = {"operationID": "manual-1", "itemID": 0}
            with self.subTest(changes=changes):
                before = self.lua.eval("WuxianCraftDB.inventory.chars['Player-1-TESTGUID'].lots[1].remaining")
                result = self.ns.RecordManualSale(self.sale(**values))
                self.assertFalse(result["ok"])
                self.assertEqual(self.lua.eval("WuxianCraftDB.inventory.chars['Player-1-TESTGUID'].lots[1].remaining"), before)
        self.assertEqual(self.lua.eval("#WuxianCraftDB.business.chars['Player-1-TESTGUID'].sales"), 0)
        first = self.ns.RecordManualSale(self.sale())
        second = self.ns.RecordManualSale(self.sale())
        self.assertTrue(first["ok"])
        self.assertFalse(second["ok"])
        self.assertEqual(second["reason"], "duplicate_operation")
        self.assertEqual(self.lua.eval("#WuxianCraftDB.business.chars['Player-1-TESTGUID'].sales"), 1)
        self.assertEqual(self.lua.eval("WuxianCraftDB.inventory.chars['Player-1-TESTGUID'].lots[1].remaining"), 3)

    def test_failed_sales_append_rolls_back_every_mutation(self):
        self.ns.RecordManualPurchase(13468, 5, 100, None, "horde")
        self.ns.EnsureBusinessDB()
        self.ns.GetBusinessChar()
        self.lua.globals().testBusinessChar = self.lua.eval("WuxianCraftDB.business.chars['Player-1-TESTGUID']")
        self.lua.globals().testInventoryChar = self.ns.GetInventoryChar()
        self.lua.globals().testSaleInput = self.sale()
        result = self.lua.eval("(function() return WoWBridgeNS['WuxianCraft'].Business.CommitSale(testBusinessChar, testInventoryChar, testSaleInput, 'saleOut') end)()")
        self.assertFalse(result["ok"])
        self.assertEqual(self.lua.eval("#WuxianCraftDB.business.chars['Player-1-TESTGUID'].sales"), 0)
        self.assertEqual(self.lua.eval("#WuxianCraftDB.business.chars['Player-1-TESTGUID'].saleOut"), 0)
        self.assertEqual(self.lua.eval("#WuxianCraftDB.inventory.chars['Player-1-TESTGUID'].entries"), 1)
        lot = self.lua.eval("WuxianCraftDB.inventory.chars['Player-1-TESTGUID'].lots[1]")
        self.assertEqual((lot["remaining"], lot["remainingCost"]), (5, 500))
        self.assertIsNone(self.lua.eval("WuxianCraftDB.business.chars['Player-1-TESTGUID'].imported['manual-1']"))
        self.assertEqual(self.lua.eval("WuxianCraftDB.business.chars['Player-1-TESTGUID'].nextSale"), 0)
        self.assertEqual(self.lua.eval("WuxianCraftDB.inventory.chars['Player-1-TESTGUID'].nextEntry"), 1)

    def test_real_table_write_failure_rolls_back_lots_and_counters(self):
        self.ns.RecordManualPurchase(13468, 5, 100, None, "horde")
        self.lua.execute(r"""
            local char = ns.GetBusinessChar()
            local failing = {}
            setmetatable(failing, { __newindex = function() error("injected table write") end })
            char.saleOut = failing
            rollbackResult = ns.RecordManualSale({ operationID = "rollback-real", itemID = 13468,
                quantity = 2, total = 1000, ah = "horde" })
        """)
        self.assertFalse(self.lua.eval("rollbackResult.ok"))
        self.assertEqual(self.lua.eval("WuxianCraftDB.business.chars['Player-1-TESTGUID'].nextSale"), 0)
        self.assertEqual(self.lua.eval("#WuxianCraftDB.business.chars['Player-1-TESTGUID'].sales"), 0)
        self.assertEqual(self.lua.eval("WuxianCraftDB.inventory.chars['Player-1-TESTGUID'].lots[1].remaining"), 5)
        self.assertEqual(self.lua.eval("WuxianCraftDB.inventory.chars['Player-1-TESTGUID'].lots[1].remainingCost"), 500)
        self.assertEqual(self.lua.eval("#WuxianCraftDB.inventory.chars['Player-1-TESTGUID'].entries"), 1)

    def test_corrupt_business_fields_are_recovered_without_losing_inventory(self):
        self.lua.execute(r"""
            WuxianCraftDB.business = { version = 1, chars = { ["Player-1-TESTGUID"] = {
                sales = "broken", saleOut = false, imported = 42, nextSale = 1,
            } } }
        """)
        char = self.ns.GetBusinessChar()
        self.assertEqual(len(char["sales"]), 0)
        self.assertEqual(len(char["saleOut"]), 0)
        self.assertIsNotNone(self.lua.eval("WuxianCraftDB.legacy.business_recovered['Player-1-TESTGUID'].sales"))
        self.assertEqual(self.lua.eval("WuxianCraftDB.inventory.version"), 1)

    def test_invalid_import_quantity_house_and_metadata_never_write(self):
        valid = dict(operationID="import-test", dedupeKey="import-test", itemID=13468,
                     quantity=2, gross=1000, fee=50, ah="horde", time=12345,
                     source="journalator", feeSource="journalator_consignment")
        for changes in ({"quantity": 0}, {"quantity": "1/0"}, {"ah": "unknown"},
                        {"operationID": "short", "dedupeKey": "short"},
                        {"dedupeKey": "other"}):
            input_data = dict(valid)
            input_data.update(changes)
            self.lua.globals().importInput = self.lua.table(**input_data)
            result = self.lua.eval("WoWBridgeNS['WuxianCraft'].Business.CommitSale(ns.GetBusinessChar(), ns.GetInventoryChar(), importInput)")
            self.assertFalse(result["ok"], str(changes))

    def test_journalator_mapping_filters_and_dedupes_sellers_only(self):
        context = self.lua.table(character="Tester", realm="TestRealm", ah="horde")
        valid = self.lua.table(invoiceType="seller", itemLink="|Hitem:13468:0|h[黑莲花]|h", count=2,
                               value=1000, consignment=50, deposit=10, time=12345,
                               source=self.lua.table(character="Tester", realm="TestRealm", faction="Horde"))
        records = self.lua.table(valid,
            self.lua.table(invoiceType="buyer", itemLink="|Hitem:13468:0|h[x]|h", count=2, value=1000,
                           consignment=50, deposit=10, time=12346, source=valid["source"]),
            self.lua.table(invoiceType="seller", itemLink="|Hitem:13468:0|h[x]|h", count=2, value=1000,
                           consignment=50, deposit=10, time=12347,
                           source=self.lua.table(character="Other", realm="TestRealm", faction="Horde")),
            self.lua.table(invoiceType="seller", itemLink="|Hitem:13468:0|h[x]|h", count=2, value=1000,
                           consignment=None, deposit=10, time=12348, source=valid["source"]),
            valid)
        mapped = self.business.MapSellerInvoices(records, self.lua.table(), context)
        self.assertEqual(len(mapped["candidates"]), 1)
        candidate = mapped["candidates"][1]
        self.assertEqual((candidate["gross"], candidate["fee"], candidate["ah"]), (1000, 50, "horde"))
        self.assertEqual(candidate["feeSource"], "journalator_consignment")
        self.assertEqual(candidate["timeSource"], "mail_processed")
        self.assertEqual(mapped["duplicates"], 1)
        self.assertGreaterEqual(mapped["ignored"], 1)
        reasons = [mapped["skipped"][i]["reason"] for i in range(1, len(mapped["skipped"]) + 1)]
        self.assertIn("other_character", reasons)
        self.assertIn("missing_consignment", reasons)
        self.assertIn("TestRealm", candidate["dedupeKey"])
        unknown_deposit = self.business.MapSellerInvoices(self.lua.table(
            self.lua.table(invoiceType="seller", itemLink="|Hitem:13468:0|h[x]|h", count=1,
                           value=500, consignment=25, deposit=None, time=12349, source=valid["source"])),
            self.lua.table(), context)["candidates"][1]
        self.assertTrue(unknown_deposit["dedupeKey"].endswith(":unknown"), unknown_deposit["dedupeKey"])

    def test_faction_evidence_not_selected_house_controls_seller_ah(self):
        valid = self.lua.table(invoiceType="seller", itemLink="|Hitem:13468:0|h[黑莲花]|h", count=2,
                               value=1000, consignment=50, deposit=10, time=12345,
                               source=self.lua.table(character="Tester", realm="TestRealm", faction="Horde"))
        records = self.lua.table(valid,
            self.lua.table(invoiceType="seller", itemLink=valid["itemLink"], count=1, value=500,
                           consignment=25, time=12346,
                           source=self.lua.table(character="Tester", realm="TestRealm", faction="Neutral")),
            self.lua.table(invoiceType="seller", itemLink=valid["itemLink"], count=1, value=500,
                           consignment=25, time=12347,
                           source=self.lua.table(character="Tester", realm="TestRealm")))
        for selected in ("neutral", "alliance"):
            mapped = self.business.MapSellerInvoices(records, self.lua.table(), self.lua.table(
                character="Tester", realm="TestRealm", ah=selected))
            self.assertEqual(len(mapped["candidates"]), 1)
            self.assertEqual(mapped["candidates"][1]["ah"], "horde")
            self.assertEqual(mapped["skipped"][1]["reason"], "ah_unverifiable")
            self.assertEqual(mapped["skipped"][2]["reason"], "ah_unverifiable")

        self.lua.globals().Journalator = self.lua.table(State=self.lua.table(
            Logs=self.lua.table(Invoices=records)))
        self.ns.SelectAuctionHouse("neutral", "test")
        result = self.ns.ImportJournalatorSales()
        self.assertEqual((result["added"], result["skipped"]), (1, 2))
        self.assertEqual(self.ns.GetBusinessChar()["sales"][1]["ah"], "horde")
        self.assertEqual(self.ns.GetSelectedAH(), "neutral")

    def test_seller_without_link_uses_unique_metadata_name_and_preserves_faction_fee(self):
        self.lua.execute(r"""
            WuxianCraftData.items[71001] = { name = "合成唯一成交物" }
            Journalator = { State = { Logs = { Invoices = {
                { invoiceType = "seller", itemName = "合成唯一成交物", count = 3,
                    value = 1500, consignment = 75, deposit = 10, time = 12355,
                    source = { character = "Tester", realm = "TestRealm", faction = "Horde" } },
            } } } }
        """)
        self.ns.SelectAuctionHouse("neutral", "test")
        result = self.ns.ImportJournalatorSales()
        self.assertTrue(result["ok"])
        self.assertEqual((result["added"], result["skipped"]), (1, 0))
        sale = self.ns.GetBusinessChar()["sales"][1]
        self.assertEqual(sale["itemID"], 71001)
        self.assertEqual((sale["quantity"], sale["gross"], sale["fee"], sale["net"]), (3, 1500, 75, 1425))
        self.assertEqual(sale["ah"], "horde")
        self.assertEqual(sale["feeSource"], "journalator_consignment")
        self.assertEqual(sale["evidence"]["itemIDSource"], "unique_name")

    def test_unresolved_and_ambiguous_names_are_counted_without_writes(self):
        self.lua.execute(r"""
            WuxianCraftData.items[71002] = { name = "合成同名物" }
            WuxianCraftData.items[71003] = { name = "合成同名物" }
            local source = { character = "Tester", realm = "TestRealm", faction = "Alliance" }
            Journalator = { State = { Logs = { Invoices = {
                { invoiceType = "seller", itemName = "合成未收录物", count = 1, value = 500,
                    consignment = 25, deposit = 10, time = 12356, source = source },
                { invoiceType = "seller", itemName = "合成同名物", count = 1, value = 500,
                    consignment = 25, deposit = 10, time = 12357, source = source },
            } } } }
        """)
        result = self.ns.ImportJournalatorSales()
        self.assertTrue(result["ok"])
        self.assertEqual((result["added"], result["skipped"]), (0, 2))
        reasons = [result["skippedReasons"][i]["reason"] for i in range(1, 3)]
        self.assertEqual(reasons, ["unresolved_item_name", "ambiguous_item_name"])
        self.assertEqual(len(self.ns.GetBusinessChar()["sales"]), 0)
        self.assertEqual(len(self.ns.GetInventoryChar()["entries"]), 0)
        self.assertEqual(result["skippedReasons"][1]["itemName"], "合成未收录物")
        self.assertEqual(result["skippedReasons"][2]["itemName"], "合成同名物")

    def test_seller_item_link_and_explicit_item_id_precede_name_resolution(self):
        self.lua.execute(r"""
            WuxianCraftData.items[71004] = { name = "链接优先错误名称" }
            WuxianCraftData.items[71005] = { name = "显式ID优先错误名称" }
        """)
        context = self.lua.table(character="Tester", realm="TestRealm")
        source = self.lua.table(character="Tester", realm="TestRealm", faction="Alliance")
        linked = self.lua.table(invoiceType="seller", itemLink="|Hitem:13468:0|h[链接]|h",
            itemID=71004, itemName="不存在的物品名", count=1, value=500, consignment=25,
            deposit=10, time=12358, source=source)
        explicit = self.lua.table(invoiceType="seller", itemID=71005, itemName="不存在的物品名",
            count=1, value=500, consignment=25, deposit=10, time=12359, source=source)
        mapped = self.business.MapSellerInvoices(self.lua.table(linked, explicit), self.lua.table(), context)
        self.assertEqual(len(mapped["candidates"]), 2)
        self.assertEqual(mapped["candidates"][1]["itemID"], 13468)
        self.assertEqual(mapped["candidates"][2]["itemID"], 71005)
        self.assertEqual(mapped["candidates"][1]["evidence"]["itemIDSource"], "item_link")
        self.assertEqual(mapped["candidates"][2]["evidence"]["itemIDSource"], "item_id")
        self.assertEqual(mapped["candidates"][2]["ah"], "alliance")

    def test_journalator_explicit_import_dedupes_and_preserves_inventory(self):
        self.ns.RecordManualPurchase(13468, 5, 100, None, "horde")
        self.lua.globals().Journalator = self.lua.table(State=self.lua.table(
            Logs=self.lua.table(Invoices=self.lua.table(self.lua.table(
                invoiceType="seller", itemLink="|Hitem:13468:0|h[黑莲花]|h", count=2,
                value=1000, consignment=50, deposit=10, time=12345,
                source=self.lua.table(character="Tester", realm="TestRealm", faction="Horde"))))))
        result = self.ns.ImportJournalatorSales()
        self.assertTrue(result["ok"])
        self.assertEqual(result["added"], 1)
        again = self.ns.ImportJournalatorSales()
        self.assertEqual((again["added"], again["duplicates"]), (0, 1))
        self.assertEqual(self.lua.eval("#WuxianCraftDB.business.chars['Player-1-TESTGUID'].sales"), 1)
        self.assertEqual(self.lua.eval("WuxianCraftDB.inventory.version"), 1)

    def test_aggregation_reports_known_profit_but_suppresses_full_profit_with_unknown(self):
        self.ns.RecordManualPurchase(13468, 2, 100, None, "horde")
        self.ns.RecordManualSale(self.sale(time=1999000, operationID="known"))
        self.ns.RecordManualSale(self.sale(time=1900000, operationID="unknown", quantity=1, total=500))
        report = self.ns.GetBusinessReport()
        self.assertEqual(report["all"]["quantity"], 3)
        self.assertEqual(report["all"]["gross"], 1500)
        self.assertEqual(report["all"]["fee"], 75)
        self.assertEqual(report["all"]["net"], 1425)
        self.assertEqual(report["all"]["knownCOGS"], 200)
        self.assertEqual(report["all"]["knownProfit"], 1225)
        self.assertEqual(report["all"]["unknownQuantity"], 1)
        self.assertIsNone(report["all"]["profit"])
        self.assertIsNone(report["all"]["marginPct"])
        self.assertEqual(report["today"]["quantity"], 3)
        self.assertEqual(report["week"]["quantity"], 3)
        sku = report["skus"][1]
        self.assertEqual((sku["itemID"], sku["avgGross"]), (13468, 500))
        self.assertAlmostEqual(sku["costCoveragePct"], 200 / 3)
        self.assertEqual(sku["name"], "黑莲花")

    def test_age_turnover_and_insufficient_samples(self):
        now = 10 * 86400 + 100
        self.lua.execute("testNow = %d" % now)
        lots = self.lua.table(self.lua.table(id=1, itemID=13468, remaining=10, remainingCost=500, time=now - 40 * 86400),
                              self.lua.table(id=2, itemID=13468, remaining=2, remainingCost=None, time=None))
        inventory = self.business.InventoryFeedback(lots, self.lua.table())
        self.assertEqual(inventory[1]["ageDays"], 40)
        self.assertTrue(inventory[1]["stale"])
        self.assertEqual(inventory[1]["knownCost"], 500)
        self.assertIsNone(inventory[1]["turnoverDays"])
        sales = self.lua.table()
        for i, day in enumerate((1, 3, 5), 1):
            sales[i] = self.lua.table(itemID=13468, quantity=2, time=day * 86400)
        feedback = self.business.InventoryFeedback(lots, sales)[1]
        self.assertEqual(feedback["dailySold"], 1.2)
        self.assertAlmostEqual(feedback["turnoverDays"], 10 / 1.2)
        self.assertEqual(self.business.InventoryFeedback(self.lua.table(), self.lua.table())[1], None)


if __name__ == "__main__":
    unittest.main()
