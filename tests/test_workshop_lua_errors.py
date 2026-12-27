import importlib.util
import os
import unittest

try:
    from lupa import LuaRuntime
except ImportError:  # pragma: no cover - documented local test dependency
    LuaRuntime = None


ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
GOLDRADAR_PATH = os.path.join(ROOT, "AddOns", "GoldRadar", "GoldRadar.lua")
WUXIANCRAFT_PATH = os.path.join(ROOT, "AddOns", "WuxianCraft", "WuxianCraft.lua")


def load_craft_stubs():
    path = os.path.join(ROOT, "tests", "test_auction_house_separation.py")
    spec = importlib.util.spec_from_file_location("wuxian_craft_test_stubs", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module.STUBS


CRAFT_STUBS = load_craft_stubs()


GOLDRADAR_STUBS = r"""
timers = {}
gold_exposes = {}
keyCalls = {}
itemNames = { [42] = "已有", [77] = "目标" }
rawequalRef = function(a, b) return rawequal(a, b) end

local function object()
    local o = { _shown = false, _text = "", _scripts = {} }
    function o:SetSize(...) end
    function o:SetPoint(...) end
    function o:ClearAllPoints() end
    function o:SetMovable(...) end
    function o:EnableMouse(...) end
    function o:RegisterForDrag(...) end
    function o:SetScript(k, fn) self._scripts[k] = fn end
    function o:GetScript(k) return self._scripts[k] end
    function o:SetClampedToScreen(...) end
    function o:StartMoving() end
    function o:StopMovingOrSizing() end
    function o:SetJustifyH(...) end
    function o:SetHeight(...) end
    function o:SetText(v) self._text = tostring(v or "") end
    function o:SetTextColor(...) end
    function o:CreateFontString(...) return object() end
    function o:Show() self._shown = true end
    function o:Hide() self._shown = false end
    function o:IsShown() return self._shown end
    function o:SetShown(v) self._shown = not not v end
    function o:RegisterEvent(...) end
    function o:UnregisterAllEvents() end
    return o
end

UIParent = object()
AuctionHouseFrame = object()
AuctionHouseFrame._shown = true
CreateFrame = function(...) return object() end
C_Timer = {
    After = function(delay, fn)
        local timer = { delay = delay, fn = fn, cancelled = false }
        function timer:Cancel() self.cancelled = true end
        timers[#timers + 1] = timer
        return timer
    end,
}
WoWBridge = { Bind = function()
    return {
        Emit = function() return true end,
        Listening = function() return false end,
        Expose = function(_, name, fn) gold_exposes[name] = fn end,
        Request = function(_, _, _, cb) cb(nil, "unavailable") end,
    }
end }
WoWBridgeNS = {}
SlashCmdList = {}
GetServerTime = function() return 1000 end
C_Item = { GetItemNameByID = function(id) return itemNames[id] end }
C_AuctionHouse = {
    MakeItemKey = function(id) return { itemID = id } end,
    SendBrowseQuery = function() end,
    SendSearchQuery = function() end,
    GetBrowseResults = function() return browseResults end,
    GetItemKeyInfo = function(key)
        if type(key) ~= "table" or type(key.itemID) ~= "number" or not (key.itemID > 0) then
            error("bad argument #2 to GetItemKeyInfo (Current Field: [itemID])")
        end
        keyCalls[#keyCalls + 1] = key.itemID
        if key.failInfo then error("item info unavailable") end
        local name = itemNames[key.itemID]
        if name then return { itemName = name, isCommodity = true } end
        return nil
    end,
    GetNumCommoditySearchResults = function() return commodityCount or 0 end,
    GetCommoditySearchResultInfo = function()
        return commodityResult or { unitPrice = 100, quantity = 2 }
    end,
    GetNumItemSearchResults = function() return 0 end,
    GetItemSearchResultInfo = function() return nil end,
}
"""


TIMER_STUBS = r"""
timers = {}
protectedCalls = {}
prints = {}
recipeReads = 0
print = function(...)
    local parts = {}
    for i = 1, select("#", ...) do parts[#parts + 1] = tostring(select(i, ...)) end
    prints[#prints + 1] = table.concat(parts, " ")
end
function record(value) protectedCalls[#protectedCalls + 1] = value end
function newTestTimer(delay, fn)
    local timer = { delay = delay, fn = fn, cancelled = false }
    function timer:Cancel() self.cancelled = true end
    timers[#timers + 1] = timer
    return timer
end
C_Timer.NewTimer = function(delay, fn)
    return newTestTimer(delay, fn)
end
C_Timer.After = function(delay, fn)
    return newTestTimer(delay, fn)
end
C_Timer.NewTicker = function(delay, fn)
    local timer = { delay = delay, fn = fn, cancelled = false }
    function timer:Cancel() self.cancelled = true end
    return timer
end
function drainTimers()
    local count = 0
    while #timers > 0 and count < 100 do
        local timer = table.remove(timers, 1)
        if not timer.cancelled then timer.fn() end
        count = count + 1
    end
    timerCallbacksRun = count
    assert(#timers == 0, "timer callback loop did not settle")
end
function callsText() return table.concat(protectedCalls, "|") end
"""


@unittest.skipIf(LuaRuntime is None, "install lupa to execute the Lua regression suite")
class GoldRadarLuaTests(unittest.TestCase):
    def setUp(self):
        self.lua = LuaRuntime(unpack_returned_tuples=True)
        self.lua.execute(GOLDRADAR_STUBS)
        self.ns = self.lua.table()
        self.lua.globals().ns = self.ns
        with open(GOLDRADAR_PATH, "r", encoding="utf-8") as f:
            self.lua.execute(f.read(), "GoldRadar", self.ns)

    def set_saved_db(self):
        self.lua.execute(r"""
            savedNames = { "已有" }
            savedIDs = { ["已有"] = 42 }
            savedHistory = { [42] = { { t = 900, low = 5, qty = 1, n = 1 } } }
            GoldRadarDB = { names = savedNames, ids = savedIDs, history = savedHistory }
            ns.db = nil
        """)

    def test_start_cycle_recovers_nil_db_and_builds_default_buckets(self):
        self.lua.execute("GoldRadarDB = nil; ns.db = nil")
        self.lua.execute("startOK, startError = pcall(ns.StartCycle)")
        self.assertTrue(self.lua.globals().startOK, self.lua.globals().startError)
        self.assertTrue(self.lua.eval("rawequalRef(ns.db, GoldRadarDB)"))
        self.assertEqual(self.lua.eval("#GoldRadarDB.names"), 8)
        self.assertEqual(self.lua.eval("type(GoldRadarDB.ids)"), "table")
        self.assertEqual(self.lua.eval("type(GoldRadarDB.history)"), "table")
        self.assertEqual(self.ns.scan["state"], "running")

    def test_start_cycle_restores_db_even_when_a_cycle_is_already_running(self):
        self.lua.execute(r"""
            GoldRadarDB = nil
            ns.db = nil
            ns.scan.state = "running"
            startOK, startError = pcall(ns.StartCycle)
        """)
        self.assertTrue(self.lua.globals().startOK, self.lua.globals().startError)
        self.assertEqual(self.lua.eval("type(GoldRadarDB)"), "table")
        self.assertTrue(self.lua.eval("rawequalRef(ns.db, GoldRadarDB)"))
        self.assertEqual(self.lua.eval("#GoldRadarDB.names"), 8)

    def test_start_and_refresh_preserve_existing_names_ids_and_history(self):
        self.set_saved_db()
        self.lua.execute("startOK, startError = pcall(ns.StartCycle)")
        self.assertTrue(self.lua.globals().startOK, self.lua.globals().startError)
        self.lua.execute("ns.db = nil; refreshOK, refreshError = pcall(ns.RefreshWindow)")
        self.assertTrue(self.lua.globals().refreshOK, self.lua.globals().refreshError)
        self.assertTrue(self.lua.eval("rawequalRef(GoldRadarDB.names, savedNames)"))
        self.assertTrue(self.lua.eval("rawequalRef(GoldRadarDB.ids, savedIDs)"))
        self.assertTrue(self.lua.eval("rawequalRef(GoldRadarDB.history, savedHistory)"))
        self.assertTrue(self.lua.eval("rawequalRef(ns.db, GoldRadarDB)"))
        self.assertEqual(self.lua.eval('#GoldRadarDB.names'), 1)
        self.assertEqual(self.lua.eval('GoldRadarDB.ids["已有"]'), 42)
        self.assertEqual(self.lua.eval("GoldRadarDB.history[42][1].low"), 5)

    def assert_invalid_browse_results_do_not_interrupt_match(self, event):
        self.lua.execute(r"""
            GoldRadarDB = { names = { "目标" }, ids = {}, history = {} }
            ns.db = GoldRadarDB
            assert(pcall(ns.StartCycle))
            browseResults = {
                { itemName = "目标" },
                {},
                123,
                { itemKey = 99 },
                { itemKey = { itemID = 0 } },
                { itemKey = { itemID = 66, itemLevel = "invalid" } },
                { itemKey = { itemID = 66, failInfo = true } },
                { itemKey = { itemID = 77, itemLevel = 80, itemSuffix = 0, battlePetSpeciesID = 0 } },
            }
            onGoldRadarEvent = ns.events:GetScript("OnEvent")
        """)
        self.lua.globals().goldEvent = event
        self.lua.execute("browseOK, browseError = pcall(onGoldRadarEvent, nil, goldEvent)")
        self.assertTrue(self.lua.globals().browseOK, self.lua.globals().browseError)
        self.assertEqual(self.lua.eval('GoldRadarDB.ids["目标"]'), 77)
        self.assertEqual(self.lua.eval("table.concat(keyCalls, ',')"), "66,77")
        self.assertEqual(self.ns.scan["current"]["kind"], "scan")
        self.assertEqual(self.ns.scan["current"]["id"], 77)

    def test_browse_results_skip_invalid_item_keys_and_continue_to_match(self):
        self.assert_invalid_browse_results_do_not_interrupt_match("AUCTION_HOUSE_BROWSE_RESULTS_UPDATED")

    def test_item_info_received_uses_the_same_item_key_validation(self):
        self.assert_invalid_browse_results_do_not_interrupt_match("ITEM_KEY_ITEM_INFO_RECEIVED")

    def test_history_capture_recovers_nil_db_without_losing_prior_samples(self):
        self.set_saved_db()
        self.lua.execute(r"""
            ns.db = GoldRadarDB
            assert(pcall(ns.StartCycle))
            ns.db = nil
            commodityCount = 1
            onGoldRadarEvent = ns.events:GetScript("OnEvent")
            captureOK, captureError = pcall(onGoldRadarEvent, nil, "COMMODITY_SEARCH_RESULTS_UPDATED", 42)
        """)
        self.assertTrue(self.lua.globals().captureOK, self.lua.globals().captureError)
        self.assertEqual(self.lua.eval("#GoldRadarDB.history[42]"), 2)
        self.assertEqual(self.lua.eval("GoldRadarDB.history[42][1].low"), 5)
        self.assertEqual(self.lua.eval("GoldRadarDB.history[42][2].low"), 100)
        self.assertTrue(self.lua.eval("rawequalRef(GoldRadarDB.history, savedHistory)"))


@unittest.skipIf(LuaRuntime is None, "install lupa to execute the Lua regression suite")
class WuxianCraftProtectedCallTests(unittest.TestCase):
    def setUp(self):
        self.lua = LuaRuntime(unpack_returned_tuples=True)
        self.lua.execute(CRAFT_STUBS)
        self.lua.execute(TIMER_STUBS)
        self.ns = self.lua.table()
        self.lua.globals().ns = self.ns
        with open(WUXIANCRAFT_PATH, "r", encoding="utf-8") as f:
            self.lua.execute(f.read(), "WuxianCraft", self.ns)

    def click_craft_row(self):
        row = self.lua.table()
        row["r"] = self.lua.table(item=1, name="测试物品", sk=171, sp=321)
        row["known"] = True
        self.ns.ClickRow(None, row)

    def test_delayed_recipe_confirmation_does_not_call_select_or_open_trade_skill(self):
        self.lua.execute(r"""
            currentRecipeID = 0
            ProfessionsFrame = CreateFrame("Frame")
            ProfessionsFrame:Hide()
            ProfessionsFrame.CraftingPage = CreateFrame("Frame")
            ProfessionsFrame.CraftingPage.SchematicForm = {
                GetRecipeInfo = function()
                    recipeReads = recipeReads + 1
                    return { recipeID = currentRecipeID }
                end,
            }
            ProfessionsFrame.CraftingPage.SelectRecipe = function()
                record("SelectRecipe")
            end
            C_TradeSkillUI = {
                GetRecipeInfo = function(sp) return { recipeID = sp } end,
                OpenRecipe = function() record("OpenRecipe") end,
                OpenTradeSkill = function() record("OpenTradeSkill") end,
            }
        """)
        self.click_craft_row()
        before = self.lua.eval("callsText()")
        self.lua.execute("drainTimers()")
        self.assertGreater(self.lua.globals().timerCallbacksRun, 0)
        self.assertEqual(self.lua.eval("callsText()"), before)
        self.assertNotIn("OpenTradeSkill", before)
        self.assertNotIn("SelectRecipe", before)

    def test_real_click_selects_visible_recipe_synchronously_without_later_writes(self):
        self.lua.execute(r"""
            currentRecipeID = 0
            ProfessionsFrame = CreateFrame("Frame")
            ProfessionsFrame:Hide()
            ProfessionsFrame.CraftingPage = CreateFrame("Frame")
            ProfessionsFrame.CraftingPage.SchematicForm = {
                GetRecipeInfo = function() return { recipeID = currentRecipeID } end,
            }
            ProfessionsFrame.CraftingPage.SelectRecipe = function(_, info)
                record("SelectRecipe")
                currentRecipeID = info.recipeID
            end
            C_TradeSkillUI = {
                GetRecipeInfo = function(sp) return { recipeID = sp } end,
                OpenRecipe = function()
                    record("OpenRecipe")
                    ProfessionsFrame._shown = true
                end,
                OpenTradeSkill = function() record("OpenTradeSkill") end,
            }
        """)
        self.click_craft_row()
        before = self.lua.eval("callsText()")
        self.lua.execute("drainTimers()")
        self.assertEqual(self.lua.eval("callsText()"), before)
        self.assertEqual(self.lua.globals().currentRecipeID, 321)
        self.assertIn("SelectRecipe", before)

    def test_explicit_search_failure_is_reported_without_a_timer_retry(self):
        self.lua.execute(r"""
            AuctionHouseFrame = CreateFrame("Frame")
            AuctionHouseFrame._shown = true
            AuctionHouseFrameDisplayMode = { Buy = "Buy" }
            AuctionHouseFrame.GetDisplayMode = function() return "Buy" end
            AuctionHouseFrame.SearchBar = CreateFrame("Frame")
            AuctionHouseFrame.SearchBar.SearchBox = CreateFrame("Frame")
            AuctionHouseFrame.SearchBar.StartSearch = function()
                record("StartSearch")
                return false
            end
            DF_NS = { DungeonDG = { AHSearchName = function() record("DFSearch") end } }
        """)
        entry = self.lua.table(item=1, name="测试物品")
        result = self.ns.ClickVendorRow(None, entry)
        before = self.lua.eval("callsText()")
        self.lua.execute("drainTimers()")
        self.assertEqual(result[0], False)
        self.assertEqual(result[1], "ah_fail")
        self.assertEqual(self.lua.eval("callsText()"), before)
        self.assertNotIn("DFSearch", before)

    def test_failed_auctionator_search_falls_back_synchronously_to_native_search(self):
        self.lua.execute(r"""
            Auctionator = { API = { v1 = { MultiSearchExact = function()
                record("Auctionator")
                return false
            end } } }
            AuctionHouseFrame = CreateFrame("Frame")
            AuctionHouseFrame._shown = true
            AuctionHouseFrameDisplayMode = { Buy = "Buy" }
            AuctionHouseFrame.GetDisplayMode = function() return "Buy" end
            AuctionHouseFrame.SearchBar = CreateFrame("Frame")
            AuctionHouseFrame.SearchBar.SearchBox = CreateFrame("Frame")
            AuctionHouseFrame.SearchBar.StartSearch = function() record("StartSearch") end
        """)
        entry = self.lua.table(item=1, name="测试物品")
        result = self.ns.ClickVendorRow(None, entry)
        self.assertEqual(result[0], True)
        self.assertEqual(result[1], "ah_start")
        self.assertEqual(self.lua.eval("callsText()"), "Auctionator|StartSearch")

    def test_failed_display_mode_switch_stops_before_starting_search(self):
        self.lua.execute(r"""
            AuctionHouseFrame = CreateFrame("Frame")
            AuctionHouseFrame._shown = true
            AuctionHouseFrameDisplayMode = { Buy = "Buy" }
            AuctionHouseFrame.GetDisplayMode = function() return "Other" end
            AuctionHouseFrame.SetDisplayMode = function()
                record("SetDisplayMode")
                return false
            end
            AuctionHouseFrame.SearchBar = CreateFrame("Frame")
            AuctionHouseFrame.SearchBar.SearchBox = CreateFrame("Frame")
            AuctionHouseFrame.SearchBar.StartSearch = function() record("StartSearch") end
        """)
        entry = self.lua.table(item=1, name="测试物品")
        result = self.ns.ClickVendorRow(None, entry)
        self.assertEqual(result[0], False)
        self.assertEqual(result[1], "ah_mode_failed")
        self.assertEqual(self.lua.eval("callsText()"), "SetDisplayMode")

    def test_click_row_reports_a_synchronous_search_failure(self):
        self.lua.execute(r"""
            AuctionHouseFrame = CreateFrame("Frame")
            AuctionHouseFrame._shown = true
            AuctionHouseFrameDisplayMode = { Buy = "Buy" }
            AuctionHouseFrame.GetDisplayMode = function() return "Other" end
            AuctionHouseFrame.SetDisplayMode = function()
                record("SetDisplayMode")
                return false
            end
            AuctionHouseFrame.SearchBar = CreateFrame("Frame")
            AuctionHouseFrame.SearchBar.SearchBox = CreateFrame("Frame")
            AuctionHouseFrame.SearchBar.StartSearch = function() record("StartSearch") end
        """)
        entry = self.lua.table(known=False)
        entry["r"] = self.lua.table(item=1, name="测试物品", sk=0, sp=0)
        self.ns.ClickRow(None, entry)
        self.assertEqual(self.lua.eval("callsText()"), "SetDisplayMode")
        self.assertIn("拍卖行搜索没触发", self.lua.eval("table.concat(prints, '\\n')"))

    def test_delayed_native_search_fallback_does_not_call_external_search(self):
        self.lua.execute(r"""
            AuctionHouseFrame = CreateFrame("Frame")
            AuctionHouseFrame._shown = true
            AuctionHouseFrameDisplayMode = { Buy = "Buy" }
            AuctionHouseFrame.GetDisplayMode = function() return "Other" end
            AuctionHouseFrame.SetDisplayMode = function() record("SetDisplayMode") end
            AuctionHouseFrame.SearchBar = CreateFrame("Frame")
            AuctionHouseFrame.SearchBar.SearchBox = CreateFrame("Frame")
            AuctionHouseFrame.SearchBar.StartSearch = function() record("StartSearch") end
            DF_NS = { DungeonDG = { AHSearchName = function() record("DFSearch") end } }
        """)
        entry = self.lua.table(item=1, name="测试物品")
        self.ns.ClickVendorRow(None, entry)
        before = self.lua.eval("callsText()")
        self.lua.execute("drainTimers()")
        self.assertEqual(self.lua.eval("callsText()"), before)
        self.assertNotIn("DFSearch", before)


if __name__ == "__main__":
    unittest.main()
