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


@unittest.skipIf(LuaRuntime is None, "install lupa to execute the Lua regression suite")
class InventoryLinkageTests(unittest.TestCase):
    def setUp(self):
        self.lua = LuaRuntime(unpack_returned_tuples=True)
        self.lua.execute(STUBS)
        self.lua.execute(FIXTURES)
        self.lua.execute(TIMER_STUBS)
        self.lua.execute(r"""
            browseReadCalls = 0
            C_AuctionHouse = {
                GetBrowseResults = function()
                    browseReadCalls = browseReadCalls + 1
                    return browseResults or {}
                end,
            }
            forbiddenCalls = 0
            local function forbidden()
                forbiddenCalls = forbiddenCalls + 1
                error("inventory linkage must not perform protected actions")
            end
            C_TradeSkillUI = {
                GetRecipeSchematic = function() return nil end,
                OpenRecipe = forbidden,
                OpenTradeSkill = forbidden,
            }
            C_AuctionHouse.SendBrowseQuery = forbidden
            C_AuctionHouse.SendSearchQuery = forbidden
        """)
        with io.open(MAIN_PATH, "r", encoding="utf-8") as handle:
            self.lua.execute(handle.read(), "WuxianCraft", self.lua.table())
        self.ns = self.lua.globals().WoWBridgeNS["WuxianCraft"]
        with io.open(INVENTORY_PATH, "r", encoding="utf-8") as handle:
            self.lua.execute(handle.read(), "WuxianCraft", self.ns)
        self.browse_event = self.ns._ahEvtFrame.GetScript(self.ns._ahEvtFrame, "OnEvent")
        self.inventory_event = self.ns.inventoryEventFrame.GetScript(self.ns.inventoryEventFrame, "OnEvent")
        self.lua.execute("WuxianCraftDB = {}")

    def test_browse_updated_writes_physical_live_and_debounces_without_history(self):
        self.lua.execute(r"""
            ns = WoWBridgeNS["WuxianCraft"]
            ns.SelectAuctionHouse("alliance")
            ns.AddInventoryWatch(7777)
            renderCalls = 0
            ns.Render = function() renderCalls = renderCalls + 1 end
            ns.window:Show()
            browseResults = {
                { itemKey = { itemID = 7777 }, minPrice = 321, totalQuantity = 9 },
                { itemKey = { itemID = 7777 }, minPrice = 321, totalQuantity = 9 },
                { itemKey = { itemID = 13468 }, minPrice = 888, totalQuantity = 2 },
                { itemKey = { itemID = 9999 }, minPrice = 100, totalQuantity = 1 },
            }
        """)
        self.browse_event(None, "AUCTION_HOUSE_BROWSE_RESULTS_UPDATED")
        db = self.ns.GetDB()
        self.assertIsNotNone(db["live"]["horde"][7777], "valid browse result should write live")
        self.assertEqual((db["live"]["horde"][7777]["p"], db["live"]["horde"][7777]["q"]), (321, 9))
        self.assertIsNone(db["live"]["horde"][7777]["p2"])
        self.assertEqual(db["live"]["horde"][13468]["p"], 888)
        self.assertIsNone(db["live"]["alliance"][7777])
        self.assertIsNone(db["live"]["horde"][9999])
        self.assertIsNone(self.lua.eval("next(WuxianCraftDB.hist.horde)"))
        self.assertIsNone(self.lua.globals().WuxianCraftDB["scanTags"][1])
        self.assertEqual(self.lua.globals().browseReadCalls, 1)
        self.assertEqual(self.lua.globals().renderCalls, 0)
        self.assertEqual(self.lua.globals().timers[1]["delay"], 0.75)
        self.lua.execute("drainTimers()")
        self.assertEqual(self.lua.globals().renderCalls, 1)
        self.assertEqual(self.lua.globals().forbiddenCalls, 0)

    def test_browse_added_uses_payload_and_rejects_invalid_or_untracked(self):
        self.lua.execute(r"""
            C_AuctionHouse.GetBrowseResults = function() error("ADDED must use its payload") end
            ns = WoWBridgeNS["WuxianCraft"]
            ns.AddInventoryWatch(7777)
            added = {
                123,
                {},
                { itemKey = 7777, minPrice = 10, totalQuantity = 1 },
                { itemKey = { itemID = 0 }, minPrice = 10, totalQuantity = 1 },
                { itemKey = { itemID = 1.5 }, minPrice = 10, totalQuantity = 1 },
                { itemKey = { itemID = 7777 }, minPrice = 0, totalQuantity = 1 },
                { itemKey = { itemID = 7777 }, minPrice = -1, totalQuantity = 1 },
                { itemKey = { itemID = 7777 }, minPrice = 0/0, totalQuantity = 1 },
                { itemKey = { itemID = 7777 }, minPrice = 1/0, totalQuantity = 1 },
                { itemKey = { itemID = 7777 }, minPrice = 10 },
                { itemKey = { itemID = 7777 }, minPrice = 10, totalQuantity = -1 },
                { itemKey = { itemID = 7777 }, minPrice = 10, totalQuantity = 1.5 },
                { itemKey = { itemID = 9999 }, minPrice = 10, totalQuantity = 1 },
                { itemKey = { itemID = 7777 }, minPrice = 456, totalQuantity = 7 },
            }
        """)
        self.browse_event(None, "AUCTION_HOUSE_BROWSE_RESULTS_ADDED", self.lua.globals().added)
        record = self.ns.GetDB()["live"]["horde"][7777]
        self.assertIsNotNone(record, "valid ADDED payload should write live")
        self.assertEqual((record["p"], record["q"]), (456, 7))
        self.assertIsNone(self.ns.GetDB()["live"]["horde"][9999])
        self.assertEqual(self.lua.globals().browseReadCalls, 0)
        self.assertEqual(self.lua.globals().forbiddenCalls, 0)

    def test_hidden_browse_does_not_render_and_open_rebuilds_new_price(self):
        self.lua.execute(r"""
            ns = WoWBridgeNS["WuxianCraft"]
            ns.AddInventoryWatch(7777)
            renderCalls = 0
            ns.Render = function() renderCalls = renderCalls + 1 end
            added = { { itemKey = { itemID = 7777 }, minPrice = 654, totalQuantity = 4 } }
        """)
        self.assertFalse(self.ns.window.IsShown(self.ns.window))
        self.browse_event(None, "AUCTION_HOUSE_BROWSE_RESULTS_ADDED", self.lua.globals().added)
        self.lua.execute("drainTimers()")
        self.assertEqual(self.lua.globals().renderCalls, 0)
        self.assertIsNone(self.ns.cache["priceMap"])
        price = self.ns.GetPriceMap("horde")[7777]
        self.assertIsNotNone(price, "new watch should be included in the price map")
        self.assertEqual(price["p"], 654)

    def test_new_and_legacy_watches_are_tracked_without_schema_change(self):
        self.lua.execute(r"""
            WuxianCraftDB = { inventory = { version = 1, chars = {
                ["Player-1-TESTGUID"] = {
                    watch = { { itemID = 4242, pinned = true, addedAt = 12 } },
                    lots = {}, entries = {}, imported = {}, nextLot = 0, nextEntry = 0,
                },
            } } }
            inventoryEvent = WoWBridgeNS["WuxianCraft"].inventoryEventFrame:GetScript("OnEvent")
            inventoryEvent(nil, "ADDON_LOADED", "WuxianCraft")
        """)
        self.assertTrue(self.ns.RecordLive(4242, 222, 3, None, "horde"))
        self.assertEqual(self.ns.GetPriceMap("horde")[4242]["p"], 222)
        entry = self.lua.globals().WuxianCraftDB["inventory"]["chars"]["Player-1-TESTGUID"]["watch"][1]
        self.assertEqual((entry["itemID"], entry["pinned"], entry["addedAt"]), (4242, True, 12))
        self.assertEqual(self.lua.globals().WuxianCraftDB["inventory"]["version"], 1)
        self.assertEqual(self.lua.eval("type(WuxianCraftDB.inventory.chars['Player-1-TESTGUID'].watch[1].group)"), "nil")

        added = self.ns.AddInventoryWatch(7777)
        self.assertEqual(added["itemID"], 7777)
        self.assertTrue(self.ns.tracked[7777])
        self.assertTrue(self.ns.RecordLive(7777, 333, 2, None, "horde"))
        report = self.ns.GetInventoryReport(self.lua.table(item=7777))
        self.assertEqual(report["items"][1]["currentPrice"], 333)

    def make_auctionator_frames(self):
        self.lua.execute(r"""
            AuctionatorBuyCommodityFrame = CreateFrame("Frame")
            AuctionatorBuyItemFrame = CreateFrame("Frame")
            commodityClicks = 0
            itemClicks = 0
            AuctionatorBuyCommodityFrame:SetScript("OnClick", function() commodityClicks = commodityClicks + 1 end)
            AuctionatorBuyItemFrame:SetScript("OnClick", function() itemClicks = itemClicks + 1 end)
            inventoryEvent = WoWBridgeNS["WuxianCraft"].inventoryEventFrame:GetScript("OnEvent")
            inventoryEvent(nil, "AUCTION_HOUSE_SHOW")
        """)

    def test_auctionator_buttons_add_current_item_once(self):
        self.make_auctionator_frames()
        commodity = self.lua.globals().AuctionatorBuyCommodityFrame
        item = self.lua.globals().AuctionatorBuyItemFrame
        commodity["itemKey"] = self.lua.table(itemID=7777)
        commodity["expectedItemID"] = 7777
        item["expectedItemKey"] = self.lua.table(itemID=8888)
        commodity_button = commodity["WuxianCraftInventoryWatchButton"]
        item_button = item["WuxianCraftInventoryWatchButton"]
        self.assertIsNotNone(commodity_button, "commodity frame should gain WuxianCraft's own button")
        self.assertIsNotNone(item_button, "item frame should gain WuxianCraft's own button")
        self.assertEqual(commodity_button.GetText(commodity_button), "加入库存关注")
        commodity_button.GetScript(commodity_button, "OnClick")(commodity_button)
        commodity_button.GetScript(commodity_button, "OnClick")(commodity_button)
        item_button.GetScript(item_button, "OnClick")(item_button)
        watched = self.lua.eval("table.concat({WuxianCraftDB.inventory.chars['Player-1-TESTGUID'].watch[2].itemID, WuxianCraftDB.inventory.chars['Player-1-TESTGUID'].watch[3].itemID}, ',')")
        self.assertEqual(watched, "7777,8888")
        self.assertEqual(self.lua.eval("#WuxianCraftDB.inventory.chars['Player-1-TESTGUID'].watch"), 3)
        self.assertIn("已加入库存关注：7777", self.lua.eval(r"table.concat(prints, '\n')"))
        self.assertIn("已经关注：7777", self.lua.eval(r"table.concat(prints, '\n')"))
        self.assertEqual((self.lua.globals().commodityClicks, self.lua.globals().itemClicks), (0, 0))
        self.assertEqual(self.lua.globals().forbiddenCalls, 0)

    def test_auctionator_buttons_report_missing_or_invalid_fields(self):
        self.make_auctionator_frames()
        commodity = self.lua.globals().AuctionatorBuyCommodityFrame
        button = commodity["WuxianCraftInventoryWatchButton"]
        self.assertIsNotNone(button, "commodity frame should gain WuxianCraft's own button")
        button.GetScript(button, "OnClick")(button)
        commodity["expectedItemID"] = 0
        button.GetScript(button, "OnClick")(button)
        self.assertIsNone(self.lua.globals().WuxianCraftDB["inventory"])
        self.assertIn("未加入库存关注", self.lua.eval(r"table.concat(prints, '\n')"))
        self.assertEqual(self.lua.globals().forbiddenCalls, 0)

    def test_recipe_reagent_parser_skips_optional_and_multiple_choices(self):
        schematic = self.lua.eval(r"""{
            reagentSlotSchematics = {
                { quantityRequired = 2, reagents = { { itemID = 7001 } } },
                { quantityRequired = 1, reagents = { { itemID = 7001 } } },
                { optional = true, quantityRequired = 1, reagents = { { itemID = 7002 } } },
                { quantityRequired = 1, reagents = { { itemID = 7003 }, { itemID = 7004 } } },
                { quantityRequired = 0, reagents = { { itemID = 7005 } } },
                { quantityRequired = 1, reagents = {} },
            }
        }""")
        collect = self.ns.Inventory.CollectRequiredReagents
        self.assertTrue(callable(collect), "required-reagent parser is missing")
        result = collect(schematic)
        self.assertEqual(len(result["items"]), 2)
        self.assertEqual(result["items"][1]["itemID"], 7001)
        self.assertEqual(result["items"][1]["quantity"], 2)
        self.assertEqual(result["skippedOptional"], 1)
        self.assertEqual(result["skippedMultiple"], 2)
        self.assertEqual(result["skippedInvalid"], 1)

    def test_recipe_reagent_parser_honors_explicit_required_flag_and_basic_type(self):
        self.lua.execute("Enum = { CraftingReagentType = { Basic = 1 } }")
        schematic = self.lua.eval(r"""{
            reagentSlotSchematics = {
                { required = false, reagentType = 1, quantityRequired = 1,
                  reagents = { { itemID = 7006 } } },
                { required = true, reagentType = 1, quantityRequired = 3,
                  reagents = { { itemID = 7007 } } },
                { required = true, reagentType = 2, quantityRequired = 1,
                  reagents = { { itemID = 7008 } } },
                { required = true, reagentType = 1, quantityRequired = 1,
                  reagents = { { itemID = 7009 }, { itemID = 7010 } } },
                { required = true, reagentType = 1, quantityRequired = 1, reagents = {} },
                { required = true, reagentType = 1, quantityRequired = 0,
                  reagents = { { itemID = 7011 } } },
            }
        }""")
        result = self.ns.Inventory.CollectRequiredReagents(schematic)
        self.assertEqual(len(result["items"]), 1)
        self.assertEqual(result["items"][1]["itemID"], 7007)
        self.assertEqual(result["items"][1]["quantity"], 3)
        self.assertEqual(result["skippedOptional"], 2)
        self.assertEqual(result["skippedMultiple"], 2)
        self.assertEqual(result["skippedInvalid"], 1)

    def make_professions_frame(self):
        self.lua.execute(r"""
            currentRecipeID = 4321
            ProfessionsFrame = CreateFrame("Frame")
            ProfessionsFrame.CraftingPage = CreateFrame("Frame")
            ProfessionsFrame.CraftingPage.SelectRecipe = function()
                forbiddenCalls = forbiddenCalls + 1
                error("must not select a recipe")
            end
            ProfessionsFrame.CraftingPage.SchematicForm = {
                GetRecipeInfo = function() return { recipeID = currentRecipeID } end,
            }
            C_TradeSkillUI.GetRecipeSchematic = function(recipeID, isRecraft)
                assert(recipeID == 4321 and isRecraft == false)
                return {
                    reagentSlotSchematics = {
                        { quantityRequired = 2, reagents = { { itemID = 7001 } } },
                        { quantityRequired = 1, reagents = { { itemID = 7002 } } },
                        { optional = true, quantityRequired = 1, reagents = { { itemID = 7003 } } },
                        { quantityRequired = 1, reagents = { { itemID = 7004 }, { itemID = 7005 } } },
                    },
                }
            end
            inventoryEvent = WoWBridgeNS["WuxianCraft"].inventoryEventFrame:GetScript("OnEvent")
            inventoryEvent(nil, "TRADE_SKILL_SHOW")
        """)

    def test_professions_button_adds_only_unique_required_reagents(self):
        self.make_professions_frame()
        page = self.lua.globals().ProfessionsFrame["CraftingPage"]
        button = page["WuxianCraftInventoryReagentsButton"]
        self.assertIsNotNone(button, "professions page should gain WuxianCraft's own button")
        self.assertEqual(button.GetText(button), "关注当前配方必需材料")
        button.GetScript(button, "OnClick")(button)
        self.assertEqual(self.lua.eval("#WuxianCraftDB.inventory.chars['Player-1-TESTGUID'].watch"), 3)
        self.assertEqual(self.lua.eval("WuxianCraftDB.inventory.chars['Player-1-TESTGUID'].watch[2].itemID"), 7001)
        self.assertEqual(self.lua.eval("WuxianCraftDB.inventory.chars['Player-1-TESTGUID'].watch[3].itemID"), 7002)
        text = self.lua.eval(r"table.concat(prints, '\n')")
        self.assertIn("新增 2", text)
        self.assertIn("跳过可选/多选 2", text)
        self.assertEqual(self.lua.globals().forbiddenCalls, 0)

    def test_professions_button_handles_missing_recipe_and_api(self):
        self.make_professions_frame()
        page = self.lua.globals().ProfessionsFrame["CraftingPage"]
        button = page["WuxianCraftInventoryReagentsButton"]
        self.assertIsNotNone(button, "professions page should gain WuxianCraft's own button")
        self.lua.globals().currentRecipeID = 0
        button.GetScript(button, "OnClick")(button)
        self.lua.globals().currentRecipeID = 4321
        self.lua.execute("C_TradeSkillUI.GetRecipeSchematic = nil")
        button.GetScript(button, "OnClick")(button)
        self.lua.execute("C_TradeSkillUI.GetRecipeSchematic = function() error('read denied') end")
        button.GetScript(button, "OnClick")(button)
        self.assertIsNone(self.lua.globals().WuxianCraftDB["inventory"])
        self.assertEqual(self.lua.globals().forbiddenCalls, 0)
        self.assertIn("未加入配方材料", self.lua.eval(r"table.concat(prints, '\n')"))

    def test_external_button_creation_does_not_open_search_or_craft(self):
        self.make_auctionator_frames()
        self.make_professions_frame()
        self.assertIsNone(self.lua.globals().WuxianCraftDB["inventory"])
        self.assertEqual(self.lua.globals().forbiddenCalls, 0)
        self.assertFalse(self.ns.window.IsShown(self.ns.window))


if __name__ == "__main__":
    unittest.main()
