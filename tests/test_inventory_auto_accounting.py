import io
import os
import unittest

try:
    from lupa import LuaRuntime
except ImportError:  # pragma: no cover - documented local test dependency
    LuaRuntime = None

from test_auction_house_separation import STUBS
from test_inventory_p0 import FIXTURES
from test_workshop_lua_errors import TIMER_STUBS


ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
MAIN_PATH = os.path.join(ROOT, "AddOns", "WuxianCraft", "WuxianCraft.lua")
INVENTORY_PATH = os.path.join(ROOT, "AddOns", "WuxianCraft", "Inventory.lua")
TOC_PATH = os.path.join(ROOT, "AddOns", "WuxianCraft", "WuxianCraft.toc")


@unittest.skipIf(LuaRuntime is None, "install lupa to execute the Lua regression suite")
class InventoryAutoAccountingTests(unittest.TestCase):
    def setUp(self):
        self.lua = LuaRuntime(unpack_returned_tuples=True)
        self.lua.execute(STUBS)
        self.lua.execute(FIXTURES)
        self.lua.execute(TIMER_STUBS)
        self.lua.execute(r"""
            currentRecipeID = 4321
            schematicReadError = false
            C_TradeSkillUI = {
                GetRecipeSchematic = function(recipeID, isRecraft)
                    assert(recipeID == currentRecipeID and isRecraft == false)
                    if schematicReadError then error("recipe read denied") end
                    return {
                        reagentSlotSchematics = {
                            { required = true, reagentType = 1, quantityRequired = 2,
                              reagents = { { itemID = 13468 } } },
                            { required = true, reagentType = 1, quantityRequired = 1,
                              reagents = { { itemID = 300 } } },
                        },
                    }
                end,
            }
        """)
        with io.open(MAIN_PATH, "r", encoding="utf-8") as handle:
            self.lua.execute(handle.read(), "WuxianCraft", self.lua.table())
        self.ns = self.lua.globals().WoWBridgeNS["WuxianCraft"]
        self.lua.globals().ns = self.ns
        with io.open(INVENTORY_PATH, "r", encoding="utf-8") as handle:
            self.lua.execute(handle.read(), "WuxianCraft", self.ns)
        self.inv = self.ns.Inventory
        self.event = self.ns.inventoryEventFrame.GetScript(self.ns.inventoryEventFrame, "OnEvent")
        self.context = self.lua.table(key="Player-1-TESTGUID", character="Tester", realm="TestRealm")
        self.journalator = self.lua.table()
        state = self.lua.table()
        logs = self.lua.table()
        logs["Invoices"] = self.lua.table()
        state["Logs"] = logs
        self.journalator["State"] = state
        self.lua.globals().Journalator = self.journalator

    def invoice(self, **changes):
        base = dict(invoiceType="buyer", itemLink="|Hitem:13468:0|h[黑莲花]|h",
                    itemName="黑莲花", count=3, value=600, time=12345,
                    source=self.lua.table(character="Tester", realm="TestRealm"))
        base.update(changes)
        return self.lua.table(**base)

    def craft_result(self, **changes):
        base = dict(itemID=200, quantity=2, itemGUID="Item-1-OUTPUT", operationID=101,
                    isCrit=False, bonusCraft=False, multicraft=0, hyperlink="|Hitem:200:0|h[成品甲]|h")
        base.update(changes)
        return self.lua.table(**base)

    def seed_materials(self):
        self.ns.AddInventoryWatch(300)
        self.ns.RecordManualPurchase(13468, 5, 100, None, "horde")
        self.ns.RecordManualPurchase(300, 3, 50, None, "horde")

    def test_auto_mapping_accepts_unwatched_item_and_filters_owner(self):
        context = self.lua.table(key="Player-1-TESTGUID", character="Tester", realm="TestRealm", autoWatch=True)
        invoices = self.lua.table(
            self.invoice(itemLink="|Hitem:8839:0|h[盲目草]|h", itemName="盲目草", count=80, value=188003),
            self.invoice(source=self.lua.table(character="Other", realm="TestRealm")),
            self.invoice(source=self.lua.table(character="Tester", realm="OtherRealm")),
            self.invoice(invoiceType="seller"),
        )
        result = self.inv.MapInvoices(invoices, self.lua.table(), self.lua.table(), context)
        self.assertEqual(len(result["candidates"]), 1)
        candidate = result["candidates"][1]
        self.assertEqual((candidate["itemID"], candidate["quantity"], candidate["totalCost"]), (8839, 80, 188003))
        self.assertEqual(candidate["unitCost"], 2350)
        self.assertEqual(candidate["time"], 12345)
        reasons = [result["skipped"][i]["reason"] for i in range(1, len(result["skipped"]) + 1)]
        self.assertEqual(reasons, ["other_character", "other_realm"])

    def test_auto_sync_backfills_new_watch_then_incrementally_dedupes(self):
        invoices = self.journalator.State.Logs.Invoices
        invoices[1] = self.invoice(itemLink="|Hitem:8839:0|h[盲目草]|h", itemName="盲目草", count=80,
                                   value=188003, time=100)
        invoices[2] = self.invoice(count=3, value=600, time=101)
        invoices[3] = self.invoice(source=self.lua.table(character="Other", realm="TestRealm"), time=102)
        first = self.ns.SyncJournalatorPurchases("test_backfill")
        self.assertTrue(first["ok"])
        self.assertEqual((first["added"], first["watched"]), (2, 1))
        char = self.ns.GetInventoryChar()
        self.assertEqual(len(char["lots"]), 2)
        watched = self.lua.eval("WuxianCraftDB.inventory.chars['Player-1-TESTGUID'].watch[2].itemID")
        self.assertEqual(watched, 8839)
        self.assertEqual(char["lots"][1]["time"], 100)
        self.assertEqual(char["lots"][1]["evidence"]["trigger"], "test_backfill")
        invoices[4] = self.invoice(count=39, value=26536, time=103)
        invoices[5] = self.invoice(count=3, value=600, time=101)
        second = self.ns.SyncJournalatorPurchases("test_increment")
        self.assertEqual((second["added"], second["watched"]), (1, 0))
        self.assertGreaterEqual(second["duplicates"], 1)
        self.assertEqual(len(char["lots"]), 3)
        third = self.ns.SyncJournalatorPurchases("test_again")
        self.assertEqual((third["added"], third["watched"]), (0, 0))

    def test_manual_import_keeps_explicit_watch_scope(self):
        self.journalator.State.Logs.Invoices[1] = self.invoice(itemLink="|Hitem:8839:0|h[盲目草]|h")
        result = self.ns.ImportJournalator()
        self.assertTrue(result["ok"])
        self.assertEqual(result["added"], 0)
        self.assertEqual(len(self.ns.GetInventoryChar()["lots"]), 0)
        self.assertEqual(len(self.ns.GetInventoryChar()["watch"]), 1)

    def test_login_mail_events_debounce_sync_without_polling(self):
        self.journalator.State.Logs.Invoices[1] = self.invoice()
        self.event(None, "PLAYER_LOGIN")
        self.event(None, "MAIL_INBOX_UPDATE")
        self.event(None, "MAIL_CLOSED")
        active = self.lua.eval("(function() local n = 0 for _, t in ipairs(timers) do if not t.cancelled then n = n + 1 end end return n end)()")
        self.assertEqual(active, 1)
        self.lua.execute("drainTimers()")
        self.assertEqual(len(self.ns.GetInventoryChar()["lots"]), 1)

    def test_journalator_full_character_and_realm_domain_match_live_shape(self):
        self.lua.execute(r"""
            UnitName = function() return "Tester", "RealmOne" end
            GetRealmName = function() return "" end
            GetNormalizedRealmName = function() return "" end
        """)
        self.journalator.State.Source = self.lua.table(character="Tester RealmOne", realm="PvE", faction="Horde")
        self.journalator.State.Logs.Invoices[1] = self.invoice(
            source=self.lua.table(character="Tester RealmOne", realm="PvE"))
        self.journalator.State.Logs.Invoices[2] = self.invoice(
            source=self.lua.table(character="Tester RealmTwo", realm="PvE"), time=12346)
        self.journalator.State.Logs.Invoices[3] = self.invoice(
            source=self.lua.table(character="Tester RealmOne", realm="PvP"), time=12347)
        result = self.ns.SyncJournalatorPurchases("live_identity_shape")
        self.assertEqual(result["added"], 1)
        char = self.ns.GetInventoryChar()
        self.assertEqual(char["identity"]["character"], "Tester RealmOne")
        self.assertEqual(char["identity"]["unitRealm"], "RealmOne")
        self.assertEqual(char["lots"][1]["evidence"]["realm"], "PvE")
        self.assertEqual(result["skipped"], 2)

    def test_journalator_late_load_and_character_change_use_current_identity(self):
        self.journalator.State.Logs.Invoices[1] = self.invoice(
            source=self.lua.table(character="Other", realm="TestRealm"))
        self.event(None, "ADDON_LOADED", "Journalator")
        self.lua.execute("drainTimers()")
        self.assertEqual(len(self.ns.GetInventoryChar()["lots"]), 0)
        self.lua.execute('UnitGUID = function() return "Player-1-OTHER" end')
        self.lua.execute('UnitName = function() return "Other" end')
        self.event(None, "PLAYER_ENTERING_WORLD", False, False)
        self.lua.execute("drainTimers()")
        self.assertEqual(len(self.ns.GetInventoryChar()["lots"]), 1)
        self.lua.execute('UnitGUID = function() return "Player-1-TESTGUID" end')
        self.assertEqual(len(self.ns.GetInventoryChar()["lots"]), 0)

    def test_craft_result_consumes_fifo_and_archives_actual_output(self):
        self.seed_materials()
        self.event(None, "TRADE_SKILL_CRAFT_BEGIN", 4321)
        self.event(None, "TRADE_SKILL_ITEM_CRAFTED_RESULT", self.craft_result(isCrit=True, multicraft=1))
        char = self.ns.GetInventoryChar()
        materials = self.inv.SummarizeLots(char["lots"], 13468)
        self.assertEqual((materials["quantity"], materials["holdingCost"]), (3, 300))
        other = self.inv.SummarizeLots(char["lots"], 300)
        self.assertEqual((other["quantity"], other["holdingCost"]), (2, 100))
        output = self.inv.SummarizeLots(char["lots"], 200)
        self.assertEqual((output["quantity"], output["holdingCost"]), (2, 250))
        self.assertEqual(char["lots"][3]["source"], "crafted")
        self.assertEqual(char["lots"][3]["unitCost"], 125)
        self.assertTrue(char["lots"][3]["evidence"]["isCrit"])
        self.assertEqual(char["lots"][3]["evidence"]["multicraft"], 1)
        self.assertEqual(char["lots"][3]["evidence"]["recipeID"], 4321)
        self.assertTrue(char["lots"][3]["evidence"]["outputExact"])
        self.assertEqual(char["watch"][3]["itemID"], 200)
        self.assertEqual(char["entries"][3]["type"], "craft_consume")
        self.assertEqual(char["entries"][4]["type"], "craft_consume")
        self.assertEqual(char["entries"][5]["type"], "craft_output")
        self.assertEqual(char["entries"][5]["craftOperationID"], 101)

    def test_consecutive_crafts_and_duplicate_delivery_are_safe(self):
        self.seed_materials()
        self.event(None, "TRADE_SKILL_CRAFT_BEGIN", 4321)
        self.event(None, "TRADE_SKILL_ITEM_CRAFTED_RESULT", self.craft_result(quantity=1, operationID=201))
        self.event(None, "TRADE_SKILL_ITEM_CRAFTED_RESULT", self.craft_result(quantity=1, operationID=201))
        char = self.ns.GetInventoryChar()
        self.assertEqual(self.inv.SummarizeLots(char["lots"], 200)["quantity"], 1)
        self.assertEqual(self.inv.SummarizeLots(char["lots"], 13468)["quantity"], 3)
        self.event(None, "TRADE_SKILL_ITEM_CRAFTED_RESULT", self.craft_result(quantity=1, operationID=202))
        self.assertEqual(self.inv.SummarizeLots(char["lots"], 200)["quantity"], 2)
        self.assertEqual(self.inv.SummarizeLots(char["lots"], 13468)["quantity"], 1)
        self.assertEqual(self.inv.SummarizeLots(char["lots"], 300)["quantity"], 1)

    def test_shortage_is_an_atomic_skip_without_negative_lots(self):
        self.seed_materials()
        self.ns.StocktakeInventory(13468, 1, None, None)
        before = self.lua.eval("WuxianCraftDB.inventory.chars['Player-1-TESTGUID'].lots[1].remaining")
        self.event(None, "TRADE_SKILL_CRAFT_BEGIN", 4321)
        self.event(None, "TRADE_SKILL_ITEM_CRAFTED_RESULT", self.craft_result())
        char = self.ns.GetInventoryChar()
        result = self.ns.inventoryLastCraftResult
        self.assertFalse(result["ok"])
        self.assertEqual(result["reason"], "ledger_shortage")
        self.assertEqual(result["itemID"], 13468)
        self.assertEqual(result["shortage"], 1)
        self.assertEqual(char["lots"][1]["remaining"], before)
        self.assertEqual(self.inv.SummarizeLots(char["lots"], 200)["quantity"], 0)
        self.assertGreaterEqual(char["lots"][1]["remaining"], 0)

    def test_unwatched_or_invalid_recipe_never_consumes_or_creates_output(self):
        self.ns.RecordManualPurchase(13468, 5, 100, None, "horde")
        self.ns.RecordManualPurchase(300, 3, 50, None, "horde")
        self.event(None, "TRADE_SKILL_CRAFT_BEGIN", 4321)
        self.event(None, "TRADE_SKILL_ITEM_CRAFTED_RESULT", self.craft_result())
        self.assertEqual(self.ns.inventoryLastCraftResult["reason"], "not_watched")
        self.assertEqual(self.ns.inventoryLastCraftResult["itemID"], 300)
        self.assertEqual(self.inv.SummarizeLots(self.ns.GetInventoryChar()["lots"], 13468)["quantity"], 5)
        self.assertEqual(self.inv.SummarizeLots(self.ns.GetInventoryChar()["lots"], 200)["quantity"], 0)
        self.event(None, "TRADE_SKILL_CLOSE")
        self.event(None, "TRADE_SKILL_ITEM_CRAFTED_RESULT", self.craft_result(operationID=202))
        self.assertEqual(self.ns.inventoryLastCraftResult["reason"], "no_recipe")

    def test_skipped_required_choices_are_explicit_and_output_cost_is_unknown(self):
        self.lua.execute(r"""
            C_TradeSkillUI.GetRecipeSchematic = function()
                return { reagentSlotSchematics = {
                    { required = true, quantityRequired = 2, reagents = { { itemID = 13468 } } },
                    { required = true, quantityRequired = 1, reagents = { { itemID = 300 }, { itemID = 500 } } },
                } }
            end
        """)
        self.ns.RecordManualPurchase(13468, 5, 100, None, "horde")
        self.event(None, "TRADE_SKILL_CRAFT_BEGIN", 4321)
        self.event(None, "TRADE_SKILL_ITEM_CRAFTED_RESULT", self.craft_result())
        result = self.ns.inventoryLastCraftResult
        self.assertTrue(result["ok"])
        self.assertFalse(result["costComplete"])
        self.assertEqual(result["skippedMultiple"], 1)
        output = self.ns.GetInventoryChar()["lots"][2]
        self.assertIsNone(output["totalCost"])
        self.assertIsNone(output["remainingCost"])
        self.assertEqual(output["evidence"]["knownConsumedCost"], 200)

    def test_recipe_read_failure_and_invalid_output_are_safe(self):
        self.seed_materials()
        self.lua.globals().schematicReadError = True
        self.event(None, "TRADE_SKILL_CRAFT_BEGIN", 4321)
        self.event(None, "TRADE_SKILL_ITEM_CRAFTED_RESULT", self.craft_result())
        self.assertEqual(self.ns.inventoryLastCraftResult["reason"], "read_failed")
        self.lua.globals().schematicReadError = False
        self.event(None, "TRADE_SKILL_CRAFT_BEGIN", 4321)
        self.event(None, "TRADE_SKILL_ITEM_CRAFTED_RESULT", self.craft_result(itemID=0, operationID=202))
        self.assertEqual(self.ns.inventoryLastCraftResult["reason"], "invalid_item")
        self.assertEqual(self.inv.SummarizeLots(self.ns.GetInventoryChar()["lots"], 13468)["quantity"], 5)
        self.assertEqual(self.inv.SummarizeLots(self.ns.GetInventoryChar()["lots"], 200)["quantity"], 0)

    def test_automatic_invoice_without_character_evidence_is_skipped(self):
        context = self.lua.table(key="Player-1-TESTGUID", character="Tester", realm="TestRealm", autoWatch=True)
        invoice = self.invoice(source=self.lua.table(realm="TestRealm"))
        result = self.inv.MapInvoices(self.lua.table(invoice), self.lua.table(), self.lua.table(), context)
        self.assertEqual(len(result["candidates"]), 0)
        self.assertEqual(result["skipped"][1]["reason"], "missing_character")

    def test_repeated_reagent_slots_are_aggregated_before_fifo_commit(self):
        self.seed_materials()
        self.lua.execute(r"""
            C_TradeSkillUI.GetRecipeSchematic = function()
                return { reagentSlotSchematics = {
                    { required = true, quantityRequired = 2, reagents = { { itemID = 13468 } } },
                    { required = true, quantityRequired = 2, reagents = { { itemID = 13468 } } },
                    { required = true, quantityRequired = 1, reagents = { { itemID = 300 } } },
                } }
            end
        """)
        self.event(None, "TRADE_SKILL_CRAFT_BEGIN", 4321)
        self.event(None, "TRADE_SKILL_ITEM_CRAFTED_RESULT", self.craft_result(quantity=1))
        char = self.ns.GetInventoryChar()
        self.assertTrue(self.ns.inventoryLastCraftResult["ok"])
        self.assertEqual(self.inv.SummarizeLots(char["lots"], 13468)["quantity"], 1)
        self.assertEqual(self.inv.SummarizeLots(char["lots"], 200)["holdingCost"], 450)
        self.assertGreaterEqual(char["lots"][1]["remaining"], 0)

    def test_unknown_material_cost_is_preserved_in_crafted_output(self):
        self.ns.StocktakeInventory(13468, 5, None, None)
        self.ns.AddInventoryWatch(300)
        self.ns.RecordManualPurchase(300, 3, 50, None, "horde")
        self.event(None, "TRADE_SKILL_CRAFT_BEGIN", 4321)
        self.event(None, "TRADE_SKILL_ITEM_CRAFTED_RESULT", self.craft_result(quantity=1))
        result = self.ns.inventoryLastCraftResult
        self.assertTrue(result["ok"])
        self.assertFalse(result["costComplete"])
        self.assertEqual(result["knownCost"], 50)
        output = self.ns.GetInventoryChar()["lots"][3]
        self.assertIsNone(output["totalCost"])
        self.assertIsNone(output["remainingCost"])
        self.assertEqual(output["evidence"]["knownConsumedCost"], 50)

    def test_existing_legacy_save_keeps_shape_and_manual_features(self):
        self.lua.execute(r"""
            WuxianCraftDB = { inventory = { version = 1, chars = {
                ["Player-1-TESTGUID"] = {
                    initialized = true,
                    identity = { key = "Player-1-TESTGUID", character = "Tester", realm = "TestRealm" },
                    watch = { { itemID = 13468, pinned = true, addedAt = 12 } },
                    lots = {}, entries = {}, imported = {}, nextLot = 0, nextEntry = 0,
                },
            } } }
        """)
        self.journalator.State.Logs.Invoices[1] = self.invoice()
        result = self.ns.SyncJournalatorPurchases("legacy_test")
        self.assertEqual(result["added"], 1)
        char = self.ns.GetInventoryChar()
        self.assertTrue(char["identity"]["key"] == "Player-1-TESTGUID")
        self.assertTrue(char["watch"][1]["pinned"])
        self.assertEqual(char["watch"][1]["addedAt"], 12)
        self.assertEqual(self.lua.globals().WuxianCraftDB["inventory"]["version"], 1)


class InventoryAutoAccountingStaticTests(unittest.TestCase):
    def test_version_and_safety_constraints(self):
        with io.open(INVENTORY_PATH, "r", encoding="utf-8") as handle:
            source = handle.read()
        with io.open(MAIN_PATH, "r", encoding="utf-8") as handle:
            main = handle.read()
        with io.open(TOC_PATH, "r", encoding="utf-8") as handle:
            toc = handle.read()
        self.assertTrue('UI_VER = "0.21.0"' in source, "inventory UI must be 0.21.0")
        self.assertTrue('WINDOW_VER = "0.21.0"' in main, "main window must be 0.21.0")
        self.assertTrue("## Version: 0.21.0" in toc, "toc must be 0.21.0")
        for forbidden in ("C_Timer.NewTicker", 'SetScript("OnUpdate"', "hooksecurefunc",
                          "ChatEdit_InsertLink", "C_TradeSkillUI.CraftRecipe", "C_TradeSkillUI.RecraftRecipe"):
            self.assertNotIn(forbidden, source)


if __name__ == "__main__":
    unittest.main()
