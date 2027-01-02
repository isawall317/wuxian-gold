import io
import os
import re
import unittest

try:
    from lupa import LuaRuntime
except ImportError:
    LuaRuntime = None

from test_auction_house_separation import STUBS
from test_inventory_p0 import FIXTURES
from test_workshop_lua_errors import TIMER_STUBS

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
ADDON = os.path.join(ROOT, "AddOns", "WuxianCraft")
HEADER = "itemString,stackSize,quantity,price,otherPlayer,player,time,source"


def load_addon(lua, names):
    for name in names:
        with io.open(os.path.join(ADDON, name), encoding="utf-8") as handle:
            namespace = lua.table() if name == "WuxianCraft.lua" else lua.globals().WoWBridgeNS["WuxianCraft"]
            lua.execute(handle.read(), "WuxianCraft", namespace)


@unittest.skipIf(LuaRuntime is None, "install lupa to execute Lua")
class AutomaticSalesTests(unittest.TestCase):
    def setUp(self):
        self.lua = LuaRuntime(unpack_returned_tuples=True)
        self.lua.execute(STUBS)
        self.lua.execute(FIXTURES)
        self.lua.execute(TIMER_STUBS)
        self.lua.execute(r'''
            newTimerCalls, afterTimerCalls = 0, 0
            local cancellableNewTimer = C_Timer.NewTimer
            C_Timer.NewTimer = function(delay, fn)
                newTimerCalls = newTimerCalls + 1
                return cancellableNewTimer(delay, fn)
            end
            C_Timer.After = function(delay, fn)
                afterTimerCalls = afterTimerCalls + 1
                newTestTimer(delay, fn)
                return nil -- 真实客户端 After 无返回值。
            end
        ''')
        self.lua.execute("""testNow = 2000000
            time = function(value) if type(value) == "table" then return os.time(value) end return testNow end
            date = function(fmt, at) if at == nil then at = testNow end return os.date(fmt, at) end""")
        load_addon(self.lua, ("WuxianCraft.lua", "Inventory.lua", "Business.lua"))
        self.ns = self.lua.globals().WoWBridgeNS["WuxianCraft"]
        self.lua.globals().ns = self.ns
        self.business = self.ns.Business
        self.event = self.ns.inventoryEventFrame.GetScript(self.ns.inventoryEventFrame, "OnEvent")

    def seller(self, **changes):
        values = dict(invoiceType="seller", itemName="黑莲花", count=1, value=1000,
                      consignment=50, deposit=10, time=12345,
                      source=self.lua.table(character="Tester", realm="TestRealm", faction="Horde"))
        values.update(changes)
        return self.lua.table(**values)

    def set_journalator(self, *invoices):
        self.lua.globals().Journalator = self.lua.table(State=self.lua.table(
            Logs=self.lua.table(Invoices=self.lua.table(*invoices))))

    @staticmethod
    def row(item=13468, quantity=1, price=950, at=12345, source="Auction", player="Tester",
            stack=1, other="Buyer"):
        return "%s,%s,%s,%s,%s,%s,%s,%s" % (
            "i:%s" % item if isinstance(item, int) or str(item).isdigit() else item,
            stack, quantity, price, other, player, at, source)

    def set_tsm(self, text, realm="TestRealm"):
        key = "r@%s@internalData@csvSales" % realm
        self.lua.globals().TradeSkillMasterDB = self.lua.table(**{key: text})

    def sales(self):
        return self.ns.GetBusinessChar()["sales"]

    def test_seller_name_index_scans_once_and_preserves_resolution_semantics(self):
        self.lua.execute(r'''
            WuxianCraftData.items = {}
            for id = 1, 3000 do WuxianCraftData.items[id] = {name = "填充材料" .. id} end
            WuxianCraftData.items[71001] = {name = "索引目标"}
            WuxianCraftData.items["71001"] = {name = " 索引目标 "} -- 同 ID 同名不是歧义。
            WuxianCraftData.items[71011] = {name = "歧义"}
            WuxianCraftData.items[71012] = {name = " 歧义 "}
            itemPairsScans = 0
            local originalPairs = pairs
            pairs = function(value)
                if rawequal(value, WuxianCraftData.items) then itemPairsScans = itemPairsScans + 1 end
                return originalPairs(value)
            end
            indexedItems = WuxianCraftData.items
        ''')
        records = [self.seller(itemName="索引目标", time=13000 + index) for index in range(20)]
        records.append(self.seller(itemName="索引目标", time=13000))
        records.extend((
            self.seller(itemName="歧义", time=13100),
            self.seller(itemName="未收录", time=13101),
            self.seller(itemLink="|Hitem:13468:0|h[链接]|h", itemID=71099,
                        itemName="歧义", time=13102),
            self.seller(itemID=71003, itemName="未收录", time=13103),
            self.seller(itemName="索引目标", time=13104,
                        source=self.lua.table(character="Tester", realm="OtherRealm", faction="Horde")),
        ))
        context = self.lua.table(character="Tester", realm="TestRealm")
        mapped = self.business.MapSellerInvoices(self.lua.table(*records), self.lua.table(), context)
        self.assertEqual(len(mapped["candidates"]), 22)
        self.assertEqual(mapped["duplicates"], 1)
        reasons = [mapped["skipped"][index]["reason"] for index in range(1, len(mapped["skipped"]) + 1)]
        self.assertEqual(set(reasons), {"ambiguous_item_name", "unresolved_item_name", "other_realm"})
        sources = [mapped["candidates"][index]["evidence"]["itemIDSource"]
                   for index in range(1, len(mapped["candidates"]) + 1)]
        self.assertEqual((sources.count("unique_name"), sources.count("item_link"), sources.count("item_id")),
                         (20, 1, 1))
        self.assertEqual(self.lua.globals().itemPairsScans, 1)
        self.assertTrue(self.lua.eval("rawequal(WuxianCraftData.items, indexedItems)"))

        again = self.business.MapSellerInvoices(self.lua.table(*records), self.lua.table(), context)
        self.assertEqual(len(again["candidates"]), 22)
        self.assertEqual(self.lua.globals().itemPairsScans, 1, "same items reference should reuse runtime index")
        self.lua.execute('WuxianCraftData.items = {[71002] = {name = "新索引目标"}}')
        refreshed = self.business.MapSellerInvoices(self.lua.table(
            self.seller(itemName="新索引目标", time=13200)), self.lua.table(), context)
        self.assertEqual(refreshed["candidates"][1]["itemID"], 71002)
        self.assertEqual(self.lua.globals().itemPairsScans, 2, "new items reference must invalidate the index")

    def test_tsm_csv_parser_accepts_header_crlf_and_headerless_rows(self):
        parsed = self.business.ParseTSMCSV(HEADER + "\r\n" + self.row() + "\r\n" + self.row(at=12346))
        self.assertEqual(parsed["total"], 2)
        self.assertEqual(len(parsed["records"]), 2)
        self.assertEqual(parsed["records"][1]["itemString"], "i:13468")
        self.assertEqual(parsed["records"][2]["time"], "12346")
        bad = self.business.ParseTSMCSV("bad,header\n" + self.row() + ",extra\n\n")
        self.assertEqual(bad["total"], 2)
        self.assertEqual(len(bad["records"]), 0)
        self.assertEqual(len(bad["skipped"]), 2)
        invalid, reason = self.business.ParseTSMCSV(self.lua.table())
        self.assertIsNone(invalid)
        self.assertEqual(reason, "invalid_csv")

    def test_tsm_import_infers_financial_fields_and_commits_fifo(self):
        self.ns.RecordManualPurchase(13468, 5, 100, None, "horde")
        self.set_tsm(HEADER + "\n" + self.row(quantity=2, price=950))
        result = self.ns.ImportTSMSales("test")
        self.assertTrue(result["ok"])
        self.assertEqual(result["added"], 1)
        sale = self.sales()[1]
        self.assertEqual((sale["quantity"], sale["gross"], sale["fee"], sale["net"]), (2, 2000, 100, 1900))
        self.assertEqual((sale["source"], sale["feeSource"], sale["feeEstimated"]), ("tsm", "tsm_inferred", True))
        self.assertEqual((sale["ah"], sale["ahSource"], sale["ahInferred"]), ("horde", "character_faction", True))
        self.assertNotEqual(sale["feeSource"], "actual")
        self.assertEqual((sale["knownCOGS"], sale["unknownQuantity"], sale["profit"]), (200, 0, 1700))
        self.assertTrue(sale["dedupeKey"].startswith("tsm:"))
        self.assertEqual(self.ns.GetInventoryChar()["lots"][1]["remaining"], 3)
        again = self.ns.ImportTSMSales("test_repeat")
        self.assertEqual((again["added"], again["duplicates"]), (0, 1))
        self.assertEqual(len(self.sales()), 1)

    def test_tsm_forever_game_rules_realm_matches_real_client_probe(self):
        self.lua.execute(r'''
            UnitName = function() return "盲眼", "萨法" end
            GetRealmName = function() return "" end
            GetNormalizedRealmName = function() return "" end
            Enum = {GameRule = {HardcoreRuleset = "HardcoreRuleset", RPRuleset = "RPRuleset", PvPRuleset = "PvPRuleset"}}
            C_GameRules = {IsGameRuleActive = function() return false end}
        ''')
        self.lua.globals().Journalator = self.lua.table(State=self.lua.table(
            Source=self.lua.table(realm="PvE"), Logs=self.lua.table(Invoices=self.lua.table())))
        self.set_tsm(HEADER + "\n" + self.row(player="盲眼 萨法"), "Normal")
        self.assertEqual(self.ns.PeekInventoryChar()["identity"]["realm"], "unknown-realm")
        result = self.ns.ImportTSMSales("real_client_probe")
        self.assertTrue(result["ok"])
        self.assertEqual((result["realm"], result["added"]), ("Normal", 1))
        self.assertEqual(self.sales()[1]["net"], 950)

    def test_tsm_forever_game_rules_cover_all_ruleset_combinations(self):
        self.lua.execute(r'''
            GetRealmName = function() return "" end
            GetNormalizedRealmName = function() return "" end
            Journalator = nil
            Enum = {GameRule = {HardcoreRuleset = "HardcoreRuleset", RPRuleset = "RPRuleset", PvPRuleset = "PvPRuleset"}}
            C_GameRules = {IsGameRuleActive = function(rule) return rulesetState[rule] == true end}
        ''')
        combinations = (
            ("Hardcore", True, False, False),
            ("Roleplay PvP", False, True, True),
            ("Roleplay", False, True, False),
            ("PvP", False, False, True),
            ("Normal", False, False, False),
        )
        for index, (realm, hardcore, roleplay, pvp) in enumerate(combinations):
            with self.subTest(realm=realm):
                self.lua.globals().rulesetState = self.lua.table(
                    HardcoreRuleset=hardcore, RPRuleset=roleplay, PvPRuleset=pvp)
                self.set_tsm(self.row(at=12345 + index), realm)
                result = self.ns.ImportTSMSales("ruleset_" + realm)
                self.assertTrue(result["ok"])
                self.assertEqual((result["realm"], result["added"]), (realm, 1))
        self.assertEqual(len(self.sales()), len(combinations))

    def test_tsm_game_rules_missing_or_failing_preserve_safe_fallbacks(self):
        self.lua.execute(r'''
            GetRealmName = function() return "TestRealm" end
            GetNormalizedRealmName = function() return "" end
            C_GameRules = nil
            Enum = nil
        ''')
        self.set_tsm(self.row(), "Normal")
        result = self.ns.ImportTSMSales("missing_game_rules")
        self.assertEqual((result["ok"], result["reason"]), (False, "no_records"))
        self.lua.globals().Journalator = self.lua.table(State=self.lua.table(Source=self.lua.table(realm="PvE")))
        self.set_tsm(self.row(), "PvE")
        result = self.ns.ImportTSMSales("journalator_realm_fallback")
        self.assertEqual((result["ok"], result["realm"], result["added"]), (True, "PvE", 1))
        self.lua.execute(r'''
            Journalator = nil
            Enum = {GameRule = {HardcoreRuleset = 1, RPRuleset = 2, PvPRuleset = 3}}
            C_GameRules = {IsGameRuleActive = function() error("unavailable") end}
        ''')
        self.set_tsm(self.row(at=12346), "Normal")
        result = self.ns.ImportTSMSales("failing_game_rules")
        self.assertEqual((result["ok"], result["reason"]), (False, "no_records"))

    def test_tsm_never_uses_unknown_realm_placeholder(self):
        self.lua.execute(r'''
            GetRealmName = function() return "unknown-realm" end
            GetNormalizedRealmName = function() return "unknown-realm" end
            Journalator = nil
            C_GameRules = nil
            Enum = nil
        ''')
        self.set_tsm(self.row(), "unknown-realm")
        result = self.ns.ImportTSMSales("placeholder_realm")
        self.assertEqual((result["ok"], result["reason"]), (False, "realm_unverifiable"))
        self.assertIsNone(self.lua.eval("WuxianCraftDB.business"))

    def test_tsm_unit_net_inference_matches_rounded_fee_and_forces_net(self):
        gross, fee, exact = self.business.InferTSMGross(1456, 0.05)
        self.assertEqual((gross, fee, gross - fee, exact), (1533, 77, 1456, True))
        gross, fee, exact = self.business.InferTSMGross(30396, 0.05)
        self.assertEqual((gross, fee, gross - fee, exact), (31996, 1600, 30396, True))
        for rate in (0, 0.05, 0.2, 0.9):
            for net in range(1, 80):
                gross, fee, exact = self.business.InferTSMGross(net, rate)
                self.assertIsNotNone(gross)
                self.assertEqual(gross - fee, net)
                self.assertGreaterEqual(fee, 0)

    def test_tsm_filters_realms_characters_sources_and_bad_rows(self):
        rows = [
            self.row(),
            self.row(at=12346, source="Vendor"),
            self.row(at=12347, source="Trade"),
            self.row(at=12348, player="Other"),
            self.row(item="p:13468", at=12349),
            self.row(at=12350, quantity=0),
            self.row(at=12351, price=0),
            self.row(at=0),
            self.row(at=12352, stack=0),
            "too,few,columns",
        ]
        self.set_tsm(HEADER + "\n" + "\n".join(rows))
        key = "r@OtherRealm@internalData@csvSales"
        self.lua.globals().TradeSkillMasterDB[key] = self.row(at=99999)
        result = self.ns.ImportTSMSales("filters")
        self.assertTrue(result["ok"])
        self.assertEqual(result["added"], 1)
        self.assertEqual(result["ignored"], 2)
        self.assertGreaterEqual(result["skipped"], 8)
        reasons = [result["skippedReasons"][i]["reason"] for i in range(1, len(result["skippedReasons"]) + 1)]
        for expected in ("non_auction", "other_character", "invalid_item", "invalid_quantity",
                         "invalid_price", "invalid_time", "invalid_stack_size", "invalid_columns"):
            self.assertIn(expected, reasons)
        self.assertEqual(len(self.sales()), 1)

    def test_tsm_neutral_or_unknown_character_faction_is_not_an_ah(self):
        self.set_tsm(HEADER + "\n" + self.row())
        self.lua.execute('UnitFactionGroup = function() return "Neutral" end')
        result = self.ns.ImportTSMSales("neutral")
        self.assertEqual((result["added"], result["skipped"]), (0, 1))
        self.assertEqual(result["skippedReasons"][1]["reason"], "ah_unverifiable")
        self.assertEqual(len(self.sales()), 0)
        self.lua.execute('UnitFactionGroup = function() return nil end')
        result = self.ns.ImportTSMSales("unknown")
        self.assertEqual(result["added"], 0)
        self.assertEqual(result["skippedReasons"][1]["reason"], "ah_unverifiable")

    def test_tsm_validate_rejects_actual_or_inconsistent_evidence(self):
        context = self.lua.table(character="Tester", realm="TestRealm", ah="horde", feeRate=0.05)
        candidate = self.business.MapTSMSales(self.row(), self.lua.table(), context)["candidates"][1]
        for changes in ({"feeSource": "actual"}, {"feeEstimated": False}, {"ahInferred": False},
                        {"ahSource": "selected_house"}, {"ah": "neutral"}, {"fee": 51},
                        {"gross": 1001}, {"dedupeKey": "bad"}, {"tsmUnitNet": 951}):
            values = {key: candidate[key] for key in candidate.keys()}
            values.update(changes)
            self.lua.globals().candidate = self.lua.table(**values)
            result = self.lua.eval("ns.Business.CommitSale(ns.GetBusinessChar(), ns.GetInventoryChar(), candidate)")
            self.assertFalse(result["ok"], str(changes))
        self.assertEqual(len(self.sales()), 0)

    def test_tsm_commit_uses_existing_rollback(self):
        self.ns.RecordManualPurchase(13468, 5, 100, None, "horde")
        context = self.lua.table(character="Tester", realm="TestRealm", ah="horde", feeRate=0.05)
        candidate = self.business.MapTSMSales(self.row(quantity=2), self.lua.table(), context)["candidates"][1]
        self.lua.globals().candidate = candidate
        result = self.lua.eval("ns.Business.CommitSale(ns.GetBusinessChar(), ns.GetInventoryChar(), candidate, 'saleOut')")
        self.assertFalse(result["ok"])
        lot = self.ns.GetInventoryChar()["lots"][1]
        self.assertEqual((lot["remaining"], lot["remainingCost"]), (5, 500))
        self.assertEqual(len(self.sales()), 0)
        self.assertIsNone(self.ns.GetBusinessChar()["imported"][candidate["dedupeKey"]])

    def test_tsm_without_stock_preserves_unknown_cost(self):
        self.set_tsm(self.row())
        result = self.ns.ImportTSMSales("unknown_cost")
        sale = result["sale"] if "sale" in result.keys() else self.sales()[1]
        self.assertEqual(sale["unknownQuantity"], 1)
        self.assertIsNone(sale["profit"])
        self.assertIsNone(sale["totalCOGS"])
        self.assertFalse(sale["costComplete"])

    def test_journalator_first_then_tsm_is_idempotent(self):
        self.set_journalator(self.seller())
        first = self.ns.ImportJournalatorSales("journalator_first")
        self.assertEqual(first["added"], 1)
        self.set_tsm(self.row())
        second = self.ns.ImportTSMSales("tsm_second")
        self.assertEqual((second["added"], second["duplicates"], second["crossSourceDuplicates"]), (0, 1, 1))
        self.assertEqual(len(self.sales()), 1)
        third = self.ns.SyncAutomaticSales("repeat")
        self.assertEqual(third["added"], 0)
        self.assertEqual(len(self.sales()), 1)

    def test_tsm_first_then_journalator_does_not_rewrite_or_duplicate(self):
        self.set_tsm(self.row())
        self.assertEqual(self.ns.ImportTSMSales("tsm_first")["added"], 1)
        original = self.sales()[1]
        self.set_journalator(self.seller())
        result = self.ns.ImportJournalatorSales("journalator_second")
        self.assertEqual((result["added"], result["duplicates"], result["crossSourceDuplicates"]), (0, 1, 1))
        self.assertEqual(len(self.sales()), 1)
        self.assertEqual(self.sales()[1]["source"], "tsm")
        self.assertEqual(self.sales()[1]["feeSource"], "tsm_inferred")
        self.assertEqual(self.sales()[1]["gross"], original["gross"])

    def test_tsm_aggregate_matches_multiple_journalator_rows(self):
        self.set_journalator(
            self.seller(time=10000),
            self.seller(time=10100),
        )
        self.assertEqual(self.ns.ImportJournalatorSales("two_invoices")["added"], 2)
        self.set_tsm(self.row(quantity=2, price=950, at=10050))
        result = self.ns.ImportTSMSales("aggregate")
        self.assertEqual((result["added"], result["crossSourceDuplicates"]), (0, 1))
        self.assertEqual(len(self.sales()), 2)

    def test_journalator_rows_reverse_match_one_tsm_aggregate(self):
        self.set_tsm(self.row(quantity=2, price=950, at=10050))
        self.assertEqual(self.ns.ImportTSMSales("aggregate_first")["added"], 1)
        self.set_journalator(self.seller(time=10000), self.seller(time=10100))
        result = self.ns.ImportJournalatorSales("reverse_aggregate")
        self.assertEqual((result["added"], result["crossSourceDuplicates"]), (0, 2))
        self.assertEqual(len(self.sales()), 1)

    def test_reverse_matching_cannot_consume_the_same_tsm_quantity_twice(self):
        self.set_tsm(self.row(quantity=1, price=950, at=10000))
        self.ns.ImportTSMSales("single_first")
        self.set_journalator(self.seller(time=10000), self.seller(time=10001))
        result = self.ns.ImportJournalatorSales("capacity")
        self.assertEqual((result["added"], result["crossSourceDuplicates"]), (1, 1))
        self.assertEqual(len(self.sales()), 2)
        repeat = self.ns.ImportJournalatorSales("capacity_repeat")
        self.assertEqual((repeat["added"], repeat["crossSourceDuplicates"]), (0, 1))
        self.assertEqual(len(self.sales()), 2)

    def test_cross_source_time_amount_quantity_and_item_boundaries(self):
        candidate = self.business.MapTSMSales(self.row(at=10350), self.lua.table(), self.lua.table(
            character="Tester", realm="TestRealm", ah="horde", feeRate=0.05))["candidates"][1]
        existing = self.lua.table(self.lua.table(id=1, itemID=13468, quantity=1, net=950,
                                                 time=10000, source="journalator"))
        duplicates = self.business.CrossSourceDuplicates(self.lua.table(candidate), existing, "tsm")
        self.assertTrue(duplicates[candidate["dedupeKey"]])
        candidate["time"] = 10351
        self.assertEqual(self.business.CrossSourceDuplicates(self.lua.table(candidate), existing, "tsm")["count"], 0)
        candidate["time"] = 10350
        existing[1]["net"] = 949
        self.assertEqual(self.business.CrossSourceDuplicates(self.lua.table(candidate), existing, "tsm")["count"], 1)
        existing[1]["net"] = 948
        self.assertEqual(self.business.CrossSourceDuplicates(self.lua.table(candidate), existing, "tsm")["count"], 0)
        existing[1]["net"] = 950
        existing[1]["quantity"] = 2
        self.assertEqual(self.business.CrossSourceDuplicates(self.lua.table(candidate), existing, "tsm")["count"], 0)
        existing[1]["quantity"] = 1
        existing[1]["itemID"] = 200
        self.assertEqual(self.business.CrossSourceDuplicates(self.lua.table(candidate), existing, "tsm")["count"], 0)

        aggregate = self.business.MapTSMSales(self.row(quantity=2, at=10050), self.lua.table(), self.lua.table(
            character="Tester", realm="TestRealm", ah="horde", feeRate=0.05))["candidates"][1]
        existing = self.lua.table(
            self.lua.table(id=1, itemID=13468, quantity=1, net=949, time=10000, source="journalator"),
            self.lua.table(id=2, itemID=13468, quantity=1, net=949, time=10100, source="journalator"))
        self.assertEqual(self.business.CrossSourceDuplicates(self.lua.table(aggregate), existing, "tsm")["count"], 1)
        existing[1]["net"], existing[2]["net"] = 948, 948
        self.assertEqual(self.business.CrossSourceDuplicates(self.lua.table(aggregate), existing, "tsm")["count"], 0)

    def test_event_chain_auto_imports_without_clicks_and_uses_one_timer(self):
        self.set_journalator(self.seller())
        self.set_tsm(self.row())
        self.lua.execute(r'''
            salesSyncCalls = 0
            local automaticSales = ns.SyncAutomaticSales
            ns.SyncAutomaticSales = function(trigger)
                salesSyncCalls = salesSyncCalls + 1
                return automaticSales(trigger)
            end
            newTimerCalls, afterTimerCalls = 0, 0
        ''')
        for event, arg in (("ADDON_LOADED", "WuxianCraft"), ("PLAYER_LOGIN", None),
                           ("PLAYER_ENTERING_WORLD", None), ("MAIL_INBOX_UPDATE", None),
                           ("MAIL_CLOSED", None), ("AUCTION_HOUSE_CLOSED", None)):
            self.event(None, event, arg)
        active = self.lua.eval("(function() local n=0 for _,t in ipairs(timers) do if not t.cancelled then n=n+1 end end return n end)()")
        self.assertEqual(active, 1)
        self.assertEqual(len(self.sales()), 0)
        self.assertEqual(self.lua.globals().salesSyncCalls, 0, "cancelled callbacks must not sync or write")
        self.lua.execute("drainTimers()")
        self.assertEqual(self.lua.globals().salesSyncCalls, 1)
        self.assertEqual((self.lua.globals().newTimerCalls, self.lua.globals().afterTimerCalls), (6, 0))
        self.assertEqual(len(self.sales()), 1)
        self.assertEqual(self.sales()[1]["source"], "journalator")
        summary = self.ns.businessAutoSync
        self.assertEqual((summary["journalator"]["added"], summary["tsm"]["added"]), (1, 0))
        self.assertEqual(summary["tsm"]["crossSourceDuplicates"], 1)
        self.event(None, "MAIL_INBOX_UPDATE")
        self.lua.execute("drainTimers()")
        self.assertEqual(self.lua.globals().salesSyncCalls, 2)
        self.assertEqual(self.lua.globals().newTimerCalls, 7)
        self.assertEqual(self.lua.globals().afterTimerCalls, 0)
        self.assertEqual(len(self.sales()), 1)
        self.assertEqual(len(self.ns.GetInventoryChar()["entries"]), 1)

    def test_journalator_sync_falls_back_to_cancellable_after_when_new_timer_is_missing(self):
        self.lua.execute(r'''
            C_Timer.NewTimer = nil
            C_Timer.After = function(delay, fn) return newTestTimer(delay, fn) end
            salesSyncCalls = 0
            local automaticSales = ns.SyncAutomaticSales
            ns.SyncAutomaticSales = function(trigger)
                salesSyncCalls = salesSyncCalls + 1
                return automaticSales(trigger)
            end
        ''')
        self.set_journalator(self.seller())
        for event in ("PLAYER_LOGIN", "MAIL_INBOX_UPDATE", "MAIL_CLOSED", "AUCTION_HOUSE_CLOSED"):
            self.event(None, event)
        active = self.lua.eval("(function() local n=0 for _,t in ipairs(timers) do if not t.cancelled then n=n+1 end end return n end)()")
        self.assertEqual(active, 1)
        self.lua.execute("drainTimers()")
        self.assertEqual(self.lua.globals().salesSyncCalls, 1)
        self.assertEqual(len(self.sales()), 1)

    def test_absent_empty_and_failing_sources_are_safe_noops(self):
        result = self.ns.SyncAutomaticSales("absent")
        self.assertTrue(result["ok"])
        self.assertEqual(result["added"], 0)
        self.assertIsNone(self.lua.eval("WuxianCraftDB.business"))
        self.lua.globals().Journalator = self.lua.table(State=self.lua.table(
            Logs=self.lua.table(Invoices=self.lua.table())))
        self.lua.globals().TradeSkillMasterDB = self.lua.table(
            **{"r@TestRealm@internalData@csvSales": self.lua.table()})
        result = self.ns.SyncAutomaticSales("empty_and_bad")
        self.assertEqual(result["added"], 0)
        self.assertEqual(result["journalator"]["reason"], "no_records")
        self.assertEqual(result["tsm"]["reason"], "invalid_csv")
        self.lua.globals().Journalator = self.lua.table(Archiving=self.lua.table(
            GetRange=lambda: (_ for _ in ()).throw(RuntimeError("read failed"))))
        # Replace the Python-raised fixture with a native Lua error function.
        self.lua.execute("Journalator.Archiving.GetRange = function() error('read failed') end")
        result = self.ns.SyncAutomaticSales("read_failed")
        self.assertEqual(result["journalator"]["reason"], "read_failed")
        self.assertEqual(result["added"], 0)

    def test_visible_window_schedules_once_and_hidden_window_never_renders(self):
        load_addon(self.lua, ("BusinessUI.lua",))
        self.lua.execute("renderSchedules = 0; ns.ScheduleRender = function() renderSchedules = renderSchedules + 1 end")
        self.ns.SyncAutomaticSales("hidden")
        self.assertEqual(self.lua.globals().renderSchedules, 0)
        self.lua.globals().SlashCmdList["WUXIANCRAFT"]("销售")
        self.lua.execute("renderSchedules = 0")
        result = self.ns.SyncAutomaticSales("visible")
        self.assertEqual(self.lua.globals().renderSchedules, 1)
        self.assertIn("自动同步：Journalator +0 · TSM +0", self.ns.businessStatus)
        self.assertFalse(result["journalator"]["ok"])

    def test_auto_sync_updates_sales_today_and_review_without_opening_the_window(self):
        load_addon(self.lua, ("BusinessUI.lua", "Workflow.lua"))
        window = self.ns.window
        self.assertFalse(window.IsShown(window))
        self.set_tsm(self.row(at=1999999))
        result = self.ns.SyncAutomaticSales("report_refresh")
        self.assertEqual(result["added"], 1)
        self.assertFalse(window.IsShown(window), "automatic sync must never open the window")
        self.lua.globals().SlashCmdList["WUXIANCRAFT"]("销售")
        row = window.businessFrame.rows[1]
        self.assertEqual(row.fs["source"].GetText(row.fs["source"]), "TSM*")
        self.assertEqual(self.ns.GetBusinessReport()["today"]["count"], 1)
        self.lua.globals().SlashCmdList["WUXIANCRAFT"]("复盘")
        review = window.reviewFrame
        self.assertIn("成交 1 笔", review.summaries[1].GetText(review.summaries[1]))
        self.assertIn("TSM 手续费与 AH 为推导值", review.note.GetText(review.note))

    def test_sync_never_replaces_or_mutates_third_party_tables(self):
        invoice = self.seller()
        self.set_journalator(invoice)
        self.set_tsm(self.row())
        self.lua.execute("beforeDB = TradeSkillMasterDB; beforeJournalator = Journalator")
        before_csv = self.lua.globals().TradeSkillMasterDB["r@TestRealm@internalData@csvSales"]
        self.ns.SyncAutomaticSales("read_only")
        self.assertTrue(self.lua.eval("rawequalRef(TradeSkillMasterDB, beforeDB)"))
        self.assertTrue(self.lua.eval("rawequalRef(Journalator, beforeJournalator)"))
        self.assertEqual(self.lua.globals().TradeSkillMasterDB["r@TestRealm@internalData@csvSales"], before_csv)
        self.assertEqual(self.lua.globals().Journalator["State"]["Logs"]["Invoices"][1]["value"], 1000)
        self.assertEqual(len(self.lua.globals().Journalator["State"]["Logs"]["Invoices"]), 1)


class AutomaticSalesStaticTests(unittest.TestCase):
    def test_read_only_third_party_data_and_no_new_timer_or_schema(self):
        with io.open(os.path.join(ADDON, "Business.lua"), encoding="utf-8") as handle:
            business = handle.read()
        with io.open(os.path.join(ADDON, "Inventory.lua"), encoding="utf-8") as handle:
            inventory = handle.read()
        with io.open(os.path.join(ADDON, "WuxianCraft.toc"), encoding="utf-8") as handle:
            toc = handle.read()
        self.assertNotRegex(business, r"(?m)^\s*TradeSkillMasterDB(?:\[|\.)")
        self.assertNotRegex(business, r"(?m)^\s*Journalator(?:\[|\.)")
        self.assertEqual(inventory.count("timers.NewTimer("), 1)
        self.assertEqual(inventory.count("timers.After("), 1)
        self.assertNotIn("C_Timer.NewTicker", inventory)
        self.assertNotIn('SetScript("OnUpdate"', inventory)
        self.assertIn("local BUSINESS_VERSION = 1", business)
        self.assertIn("local INVENTORY_VERSION = 1", inventory)
        self.assertIn("## SavedVariables: WuxianCraftDB", toc)
        self.assertNotIn("TradeSkillMasterDB", toc)
        self.assertNotIn("JournalatorDB", toc)
        for forbidden in ("hooksecurefunc", "ChatEdit_InsertLink", "SendMail", "SendChatMessage",
                          "BuyAuctionItem", "PlaceAuctionBid", "PostAuction"):
            self.assertNotIn(forbidden, business)


if __name__ == "__main__":
    unittest.main()
