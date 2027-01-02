import os
import unittest

try:
    from lupa import LuaRuntime
except ImportError:  # pragma: no cover - documented local test dependency
    LuaRuntime = None


ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
LUA_PATH = os.path.join(ROOT, "AddOns", "WuxianCraft", "WuxianCraft.lua")


STUBS = r"""
exposes = {}
rawequalRef = function(a, b) return rawequal(a, b) end
local function object()
    local o = { _shown = false, _text = "", _scripts = {} }
    function o:SetSize(w, h) self._w, self._h = w, h end
    function o:SetWidth(w) self._w = w end
    function o:SetHeight(h) self._h = h end
    function o:SetPoint(...) end
    function o:ClearAllPoints() end
    function o:SetAllPoints() end
    function o:SetText(v) self._text = tostring(v or "") end
    function o:GetText() return self._text end
    function o:GetStringWidth() return #self._text * 6 end
    function o:GetStringHeight() return 12 end
    function o:GetFont() return "font", 12, "" end
    function o:SetFont(...) end
    function o:SetFontObject(...) end
    function o:SetTextColor(...) end
    function o:SetJustifyH(...) end
    function o:SetWordWrap(...) end
    function o:SetAlpha(...) end
    function o:SetColorTexture(...) end
    function o:SetTexture(...) end
    function o:Show() self._shown = true end
    function o:Hide() self._shown = false end
    function o:IsShown() return self._shown end
    function o:SetScript(k, fn) self._scripts[k] = fn end
    function o:GetScript(k) return self._scripts[k] end
    function o:RegisterEvent(...) end
    function o:UnregisterAllEvents() end
    function o:RegisterForDrag(...) end
    function o:RegisterForClicks(...) end
    function o:EnableMouse(...) end
    function o:EnableMouseWheel(...) end
    function o:SetMovable(...) end
    function o:SetFrameStrata(...) end
    function o:SetFrameLevel(...) end
    function o:GetFrameLevel() return 1 end
    function o:SetClampedToScreen(...) end
    function o:SetClampedToScreen(...) end
    function o:CreateFontString(...) local f = object(); return f end
    function o:CreateTexture(...) return object() end
    function o:GetFontString()
        if not self._fontString then self._fontString = object() end
        return self._fontString
    end
    function o:GetParent() return nil end
    function o:SetChecked(v) self._checked = v end
    function o:GetChecked() return self._checked end
    function o:SetAutoFocus(...) end
    function o:ClearFocus() end
    function o:SetHighlightTexture(...) end
    function o:StartMoving() end
    function o:StopMovingOrSizing() end
    function o:Click() end
    return o
end
UIParent = object()
GameTooltip = object()
GameTooltip.SetOwner = function(...) end
GameTooltip.AddLine = function(...) end
GameFontNormalLarge = object()
GameFontNormalHuge = object()
GameFontNormal = object()
GameFontNormalSmall = object()
GameFontHighlight = object()
GameFontHighlightSmall = object()
CreateFrame = function(...) return object() end
C_Timer = {
    After = function(...) return { Cancel = function() end } end,
    NewTicker = function(...) return { Cancel = function() end } end,
}
WoWBridge = { Bind = function()
    return {
        Emit = function() return true end,
        Listening = function() return false end,
        Expose = function(_, name, fn) exposes[name] = fn end,
        Request = function(_, _, _, cb) cb(nil, "unavailable") end,
    }
end }
WoWBridgeNS = {}
SlashCmdList = {}
time = function() return 100000 end
IsPlayerSpell = function() return true end
UnitFactionGroup = function() return "Horde" end
GetZoneText = function() return "奥格瑞玛" end
GetRealZoneText = function() return "奥格瑞玛" end
GetSubZoneText = function() return "力量谷" end
GetMinimapZoneText = function() return "力量谷" end
C_Map = { GetBestMapForUnit = function() return 1454 end }
WuxianCraftData = {
    schemaVersion = 2,
    feeRate = 0.05,
    items = { [1] = { name = "测试物品", q = 1, ilvl = 1 } },
    markets = {
        horde = { market = "forever.pvp.horde.cn", observedCst = "2026-12-27 06:00:00",
            items = { [1] = { p = 100, qty = 100, ch = 0, ref = 90, mv = 10000, tr = 90, tv = 10000 } } },
        alliance = { market = "forever.pvp.alliance.cn", observedCst = "2026-12-27 06:00:00",
            items = { [1] = { p = 200, qty = 80, ch = 0, ref = 190, mv = 16000, tr = 80 } } },
        neutral = { market = "forever.pvp.neutral.cn", observedCst = "2026-12-27 06:00:00", items = {} },
    },
    rows = { { item = 1, name = "测试物品", recipe = "测试配方", q = 1, sk = 171,
        prof = "炼金术", sp = 0, y = 1, g = 2, out = 1, spec = "", reags = {}, prods = { {1, 1} } } },
    vendors = { { item = 1, name = "测试物品", q = 1, icon = 0, stack = 1, sell = 10, original = 40 } },
}
"""


@unittest.skipIf(LuaRuntime is None, "install lupa to execute the Lua regression suite")
class AuctionHouseLuaTests(unittest.TestCase):
    def setUp(self):
        self.lua = LuaRuntime(unpack_returned_tuples=True)
        self.lua.execute(STUBS)
        with open(LUA_PATH, "r", encoding="utf-8") as f:
            source = f.read()
        self.ns = self.lua.table()
        self.lua.execute(source, "WuxianCraft", self.ns)

    def test_identification_uses_zone_map_then_explicit_faction_fallback(self):
        self.lua.execute('GetZoneText = function() return "藏宝海湾" end')
        detected = self.ns.DetectAuctionHouse()
        self.assertEqual(detected["ah"], "neutral")
        self.assertEqual(detected["source"], "zone")
        self.lua.execute('GetZoneText = function() return "Booty Bay" end')
        self.assertEqual(self.ns.DetectAuctionHouse()["ah"], "neutral")
        self.lua.execute('''
            GetZoneText = function() return "" end
            GetRealZoneText = function() return "" end
            GetSubZoneText = function() return "" end
            GetMinimapZoneText = function() return "" end
            C_Map.GetBestMapForUnit = function() return 1453 end
        ''')
        detected = self.ns.DetectAuctionHouse()
        self.assertEqual((detected["ah"], detected["source"]), ("alliance", "map"))
        self.lua.execute('C_Map.GetBestMapForUnit = function() return 0 end')
        detected = self.ns.DetectAuctionHouse()
        self.assertEqual((detected["ah"], detected["source"], detected["fallback"]),
                         ("horde", "fallback", True))

    def test_flat_live_and_hist_are_backed_up_not_attributed(self):
        self.lua.execute('''
            WuxianCraftDB = {
                live = { [1] = { p = 111, q = 2, t = 99999 } },
                hist = { [1] = { { p = 110, q = 2, t = 99990 } } },
            }
        ''')
        db = self.ns.GetDB()
        self.assertEqual(db["legacy"]["live"][1]["p"], 111)
        self.assertEqual(db["legacy"]["hist"][1][1]["p"], 110)
        self.assertIsNone(db["live"]["horde"][1])
        self.assertIsNone(db["hist"]["alliance"][1])
        self.assertEqual(db["schemaVersion"], 2)

    def test_live_and_history_buckets_are_isolated(self):
        self.lua.execute("WuxianCraftDB = {}")
        self.ns.RecordLive(1, 100, 10, 110, "horde")
        self.ns.RecordLive(1, 200, 20, 220, "alliance")
        db = self.ns.GetDB()
        self.assertEqual(db["live"]["horde"][1]["p"], 100)
        self.assertEqual(db["live"]["alliance"][1]["p"], 200)
        self.assertIsNone(db["live"]["neutral"][1])
        pm_h = self.lua.table(horde=True)
        # Build the actual price-map shape without relying on table constructor key conversion.
        pm_h = self.lua.table()
        pm_h["ah"] = "horde"
        df_h = self.lua.table()
        df_h[1] = self.lua.table(t=1000, p=100, q=10)
        pm_h["df"] = df_h
        self.assertTrue(self.ns.UpdateHistory(pm_h, "horde"))
        pm_a = self.lua.table()
        pm_a["ah"] = "alliance"
        df_a = self.lua.table()
        df_a[1] = self.lua.table(t=1001, p=200, q=20)
        pm_a["df"] = df_a
        self.assertTrue(self.ns.UpdateHistory(pm_a, "alliance"))
        self.assertEqual(db["hist"]["horde"][1][1]["p"], 100)
        self.assertEqual(db["hist"]["alliance"][1][1]["p"], 200)
        self.assertEqual(self.ns.TrendOf(1, "horde"), None)

    def test_scan_tags_reject_untagged_cross_house_and_retargeting(self):
        self.lua.execute('''
            WuxianCraftDB = {}
            DF_NS = { ProfAuctionScanner = {
                GetAuctionQuote = function(id)
                    return 500, 5, { prices = {500, 600} }, true, { observedAt = 2000 }
                end,
            } }
        ''')
        untagged = self.ns.BuildPriceMap("horde")
        self.assertEqual(untagged[1]["p"], 100)
        self.assertEqual(untagged[1]["src"], "gg")
        self.assertEqual(untagged["meta"]["rejectedScan"]["reason"], "untagged")
        self.ns.TagScanSnapshot(2000, "horde", "test")
        horde = self.ns.BuildPriceMap("horde")
        self.assertEqual((horde[1]["p"], horde[1]["src"], horde[1]["p2"]), (500, "scan", 600))
        alliance = self.ns.BuildPriceMap("alliance")
        self.assertEqual((alliance[1]["p"], alliance[1]["src"]), (200, "gg"))
        self.assertEqual(alliance["meta"]["rejectedScan"]["actual"], "horde")
        self.assertFalse(self.ns.TagScanSnapshot(2000, "alliance", "test"))
        self.assertEqual(self.ns.GetDB()["scanTags"]["2000"]["ah"], "horde")

    def test_selected_house_drives_prices_eval_vendor_and_exposes(self):
        self.lua.execute("WuxianCraftDB = {}")
        self.ns.SelectAuctionHouse("horde")
        horde = self.ns.GetPriceMap()
        self.assertEqual((horde["ah"], horde[1]["p"]), ("horde", 100))
        self.ns.SelectAuctionHouse("alliance")
        alliance = self.ns.GetPriceMap()
        self.assertEqual((alliance["ah"], alliance[1]["p"]), ("alliance", 200))
        self.assertIsNot(horde, alliance)
        ev = self.ns.EvalAll(alliance, "alliance")[1]
        self.assertEqual((ev["price"], ev["tv"]), (200, None))
        vendor = self.ns.GetVendorEval(alliance, None, "alliance")
        self.assertEqual(vendor["ah"], "alliance")
        self.assertEqual(vendor["rows"][1]["guguPrice"], 200)
        active = self.lua.globals().exposes["active"](self.lua.table(ah="alliance", limit=1))
        self.assertEqual((active["ah"], active["top"][1]["price"]), ("alliance", 200))
        neutral = self.lua.globals().exposes["vendor"](self.lua.table(ah="neutral"))
        self.assertEqual(neutral["ah"], "neutral")
        self.assertIsNone(neutral["top"][1]["tv"])

    def test_auto_sync_freshness_is_per_physical_house(self):
        self.lua.execute('''
            WuxianCraftDB = {}
            AuctionHouseFrame = { IsShown = function() return true end }
            scanStarts = 0
            DF_NS = { ProfAuctionScanner = {
                CanStartScan = function() return true end,
                StartScan = function() scanStarts = scanStarts + 1; return true end,
                FullScanStatus = function() return { status = "complete", observedAt = 99990 } end,
                GetAuctionQuote = function() return nil, nil, nil, false, nil end,
            } }
        ''')
        self.ns.TagScanSnapshot(99990, "horde", "test")
        started, reason = self.ns.AutoSyncNow(False)
        self.assertFalse(started)
        self.assertEqual(reason, "fresh")
        self.lua.execute('''
            GetZoneText = function() return "加基森" end
            GetRealZoneText = function() return "加基森" end
        ''')
        started = self.ns.AutoSyncNow(False)
        self.assertTrue(started)
        self.assertEqual(self.lua.globals().scanStarts, 1)
        pending = self.ns.scanPending
        self.assertEqual(pending["ah"], "neutral")

    def test_terminal_scan_states_clear_pending_before_a_new_house_scan(self):
        self.lua.execute('''
            WuxianCraftDB = {}
            scanState = { status = "ready" }
            DF_NS = { ProfAuctionScanner = {
                FullScanStatus = function() return scanState end,
                GetAuctionQuote = function() return nil, nil, nil, false, nil end,
            } }
            GetZoneText = function() return "奥格瑞玛" end
            GetRealZoneText = function() return "奥格瑞玛" end
        ''')
        terminals = ("failed", "cancelled", "noresponse", "unavailable", "incomplete", "unverified", "ready")
        for index, terminal in enumerate(terminals):
            with self.subTest(terminal=terminal):
                self.ns.scanPending = None
                self.lua.execute("WuxianCraftDB = {}")
                self.lua.execute('GetZoneText = function() return "奥格瑞玛" end')
                self.lua.globals().scanState = self.lua.table(status="scanning", startedAt=1000 + index)
                self.ns.OnScannerChanged(None, "scan-status")
                self.assertEqual(self.ns.scanPending["ah"], "horde")
                self.lua.globals().scanState = self.lua.table(status=terminal)
                self.ns.OnScannerChanged(None, "scan-status")
                self.assertIsNone(self.ns.scanPending)
                self.assertEqual(self.ns.GetDB()["syncStatus"]["horde"]["reason"], terminal)

                self.lua.execute('GetZoneText = function() return "加基森" end')
                self.lua.globals().scanState = self.lua.table(status="scanning", startedAt=2000 + index)
                self.ns.OnScannerChanged(None, "scan-status")
                self.assertEqual(self.ns.scanPending["ah"], "neutral")
                observed_at = 3000 + index
                self.lua.globals().scanState = self.lua.table(status="complete", observedAt=observed_at)
                self.ns.OnScannerChanged(None, "scan-status")
                self.assertIsNone(self.ns.scanPending)
                self.assertEqual(self.ns.GetDB()["scanTags"][str(observed_at)]["ah"], "neutral")

    def test_late_replicate_with_old_complete_does_not_arm_or_retag(self):
        self.lua.execute('''
            WuxianCraftDB = {}
            scanState = { status = "scanning", startedAt = 4100 }
            DF_NS = { ProfAuctionScanner = {
                FullScanStatus = function() return scanState end,
                GetAuctionQuote = function() return nil, nil, nil, false, nil end,
            } }
            GetZoneText = function() return "奥格瑞玛" end
            GetRealZoneText = function() return "奥格瑞玛" end
        ''')
        self.ns.OnScannerChanged(None, "scan-status")
        self.lua.globals().scanState = self.lua.table(status="complete", observedAt=4200)
        self.ns.OnScannerChanged(None, "scan-status")
        self.assertIsNone(self.ns.scanPending)
        original = self.ns.GetDB()["scanTags"]["4200"]
        self.assertEqual(original["ah"], "horde")

        # 玩家已经走到中立拍卖行，迟到的复制事件才到：扫描器状态仍是上一次的 complete。
        self.lua.execute('''
            GetZoneText = function() return "加基森" end
            GetRealZoneText = function() return "加基森" end
        ''')
        on_event = self.ns.events["GetScript"](self.ns.events, "OnEvent")
        on_event(None, "REPLICATE_ITEM_LIST_UPDATE")
        self.assertIsNone(self.ns.scanPending)
        self.ns.OnScannerChanged(None, "scan-status")
        self.assertIsNone(self.ns.scanPending)
        self.assertTrue(self.lua.globals().rawequalRef(self.ns.GetDB()["scanTags"]["4200"], original))
        self.assertEqual(self.ns.GetDB()["scanTags"]["4200"]["ah"], "horde")
        self.assertIsNone(self.ns.GetDB()["syncStatus"]["neutral"])
        self.assertEqual(self.ns.GetDB()["syncStatus"]["horde"]["reason"], "complete")

    def test_new_started_at_replaces_stale_pending_and_auto_pending_is_retained(self):
        self.lua.execute('''
            WuxianCraftDB = {}
            AuctionHouseFrame = { IsShown = function() return true end }
            scanState = { status = "ready" }
            DF_NS = { ProfAuctionScanner = {
                CanStartScan = function() return true end,
                StartScan = function() return true end,
                FullScanStatus = function() return scanState end,
                GetAuctionQuote = function() return nil, nil, nil, false, nil end,
            } }
            GetZoneText = function() return "奥格瑞玛" end
            GetRealZoneText = function() return "奥格瑞玛" end
        ''')
        self.lua.globals().result = self.lua.table(self.ns.AutoSyncNow(False))
        started = self.lua.globals().result[1]
        self.assertTrue(started)
        automatic = self.ns.scanPending
        self.assertIsNone(automatic["startedAt"])
        self.lua.globals().scanState = self.lua.table(status="scanning", startedAt=5100)
        self.ns.OnScannerChanged(None, "scan-status")
        self.assertTrue(self.lua.globals().rawequalRef(self.ns.scanPending, automatic))
        self.assertEqual(automatic["startedAt"], 5100)
        self.assertEqual(automatic["origin"], "auto")

        self.lua.execute('GetZoneText = function() return "加基森" end')
        self.lua.globals().scanState = self.lua.table(status="scanning", startedAt=5200)
        self.ns.OnScannerChanged(None, "scan-status")
        replacement = self.ns.scanPending
        self.assertFalse(self.lua.globals().rawequalRef(replacement, automatic))
        self.assertEqual((replacement["ah"], replacement["startedAt"], replacement["origin"]),
                         ("neutral", 5200, "external"))
        self.lua.globals().scanState = self.lua.table(status="complete", observedAt=5300)
        self.ns.OnScannerChanged(None, "scan-status")
        self.assertEqual(self.ns.GetDB()["scanTags"]["5300"]["ah"], "neutral")
        self.assertIsNone(self.ns.scanPending)


if __name__ == "__main__":
    unittest.main()
