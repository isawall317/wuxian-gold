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
ADDON_DIR = os.path.join(ROOT, "AddOns", "WuxianCraft")
MAIN_PATH = os.path.join(ADDON_DIR, "WuxianCraft.lua")
INVENTORY_PATH = os.path.join(ADDON_DIR, "Inventory.lua")
TOC_PATH = os.path.join(ADDON_DIR, "WuxianCraft.toc")


# The shared stub deliberately ignores anchors.  This suite records them so the
# real Lua layout can be checked without opening a Blizzard panel in the game.
GEOMETRY_STUBS = STUBS.replace(
    "local o = { _shown = false, _text = \"\", _scripts = {} }",
    "local o = { _shown = false, _text = \"\", _scripts = {}, _w = 0, _h = 0, _points = {} }",
).replace(
    "function o:Show() self._shown = true end",
    """function o:Show() self._shown = true end
    function o:Disable() self._enabled = false end
    function o:Enable() self._enabled = true end
    function o:IsEnabled() return self._enabled ~= false end""",
).replace(
    "function o:SetPoint(...) end",
    """function o:SetPoint(point, relative, relativePoint, x, y)
        self._points[#self._points + 1] = {
            point = point, relative = relative, relativePoint = relativePoint,
            x = x or 0, y = y or 0,
        }
    end""",
).replace(
    "function o:ClearAllPoints() end",
    "function o:ClearAllPoints() self._points = {} end",
).replace(
    "function o:SetAllPoints() end",
    "function o:SetAllPoints() self._allPoints = true end",
).replace(
    "function o:GetStringHeight() return 12 end",
    """function o:GetStringHeight()
        local lines = 1
        if self._wordWrap and self._w > 0 then
            lines = math.max(1, math.ceil(self:GetStringWidth() / self._w))
        end
        return lines * 12
    end""",
).replace(
    "function o:SetWordWrap(...) end",
    "function o:SetWordWrap(value) self._wordWrap = value end",
).replace(
    "function o:SetClampedToScreen(...) end\n    function o:SetClampedToScreen(...) end",
    "function o:SetClampedToScreen(value) self._clamped = value end",
).replace(
    "function o:CreateFontString(...) local f = object(); return f end",
    """function o:CreateFontString(...)
        local f = object()
        f._parent, f._kind = self, "FontString"
        return f
    end""",
).replace(
    "function o:CreateTexture(...) return object() end",
    """function o:CreateTexture(...)
        local f = object()
        f._parent, f._kind = self, "Texture"
        return f
    end""",
).replace(
    "CreateFrame = function(...) return object() end",
    """uiObjects = {}
    CreateFrame = function(kind, name, parent, ...)
        local f = object()
        f._kind, f._name, f._parent = kind, name, parent
        uiObjects[#uiObjects + 1] = f
        return f
    end""",
)


@unittest.skipIf(LuaRuntime is None, "install lupa to execute the Lua regression suite")
class InventoryUXTests(unittest.TestCase):
    def setUp(self):
        self.lua = LuaRuntime(unpack_returned_tuples=True)
        self.lua.execute(GEOMETRY_STUBS)
        self.lua.execute(FIXTURES)
        self.lua.execute(TIMER_STUBS)
        self.lua.globals().WuxianCraftDB = self.lua.table()
        with io.open(MAIN_PATH, "r", encoding="utf-8") as handle:
            self.lua.execute(handle.read(), "WuxianCraft", self.lua.table())
        self.ns = self.lua.globals().WoWBridgeNS["WuxianCraft"]
        with io.open(INVENTORY_PATH, "r", encoding="utf-8") as handle:
            self.lua.execute(handle.read(), "WuxianCraft", self.ns)
        self.lua.execute(r"""
            actionCalls = {}
            local function forbidden(name)
                return function()
                    actionCalls[#actionCalls + 1] = name
                    error("inventory row click must not call " .. name)
                end
            end
            C_TradeSkillUI = {
                OpenRecipe = forbidden("OpenRecipe"),
                OpenTradeSkill = forbidden("OpenTradeSkill"),
                CraftRecipe = forbidden("CraftRecipe"),
                RecraftRecipe = forbidden("RecraftRecipe"),
            }
            BuyAuctionItem = forbidden("BuyAuctionItem")
            PlaceAuctionBid = forbidden("PlaceAuctionBid")
            PostAuction = forbidden("PostAuction")
            C_AuctionHouse = { SendBrowseQuery = forbidden("SendBrowseQuery") }
        """)

    def open_inventory(self):
        self.ns.inventoryBankLoaded = True
        self.lua.globals().SlashCmdList["WUXIANCRAFT"]("库存")
        return self.ns.window.inventoryFrame.rows[1]

    @staticmethod
    def click(row):
        on_click = row.GetScript(row, "OnClick")
        if not callable(on_click):
            raise AssertionError("inventory row has no OnClick handler")
        on_click(row)

    def test_inventory_row_uses_auctionator_exact_search_without_other_actions_or_timers(self):
        row = self.open_inventory()
        self.lua.execute(r"""
            searchCalls = {}
            AuctionHouseFrame = CreateFrame("Frame")
            AuctionHouseFrame:Show()
            AuctionHouseFrame.SearchBar = CreateFrame("Frame")
            AuctionHouseFrame.SearchBar.StartSearch = function()
                searchCalls[#searchCalls + 1] = "native"
            end
            Auctionator = { API = { v1 = { MultiSearchExact = function(caller, names)
                searchCalls[#searchCalls + 1] = caller .. ":" .. names[1]
                return true
            end } } }
            ns = WoWBridgeNS["WuxianCraft"]
            ns.ClickRow = function() error("inventory must not open a craft recipe") end
            ns.ClickVendorRow = function() error("inventory must not use vendor click") end
        """)
        timer_count = len(self.lua.globals().timers)
        self.click(row)
        self.assertEqual(list(self.lua.globals().searchCalls.values()), ["WuxianCraft:黑莲花"])
        self.assertEqual(self.ns.inventoryView.selected, 13468)
        self.assertEqual(len(self.lua.globals().actionCalls), 0)
        self.assertEqual(len(self.lua.globals().timers), timer_count)
        self.lua.execute("drainTimers()")
        self.assertEqual(list(self.lua.globals().searchCalls.values()), ["WuxianCraft:黑莲花"])

    def test_inventory_row_falls_back_to_native_search_synchronously(self):
        row = self.open_inventory()
        self.lua.execute(r"""
            searchCalls = {}
            Auctionator = { API = { v1 = { MultiSearchExact = function()
                searchCalls[#searchCalls + 1] = "auctionator"
                return false
            end } } }
            AuctionHouseFrame = CreateFrame("Frame")
            AuctionHouseFrame:Show()
            AuctionHouseFrameDisplayMode = { Buy = "Buy" }
            AuctionHouseFrame.GetDisplayMode = function() return "Buy" end
            AuctionHouseFrame.SearchBar = CreateFrame("Frame")
            AuctionHouseFrame.SearchBar.SearchBox = CreateFrame("Frame")
            AuctionHouseFrame.SearchBar.StartSearch = function(self)
                searchCalls[#searchCalls + 1] = "native"
            end
        """)
        timer_count = len(self.lua.globals().timers)
        self.click(row)
        self.assertEqual(list(self.lua.globals().searchCalls.values()), ["auctionator", "native"])
        self.assertIn("名称搜索", self.ns.inventoryStatus)
        self.assertNotIn("精确搜索", self.ns.inventoryStatus)
        self.assertEqual(len(self.lua.globals().actionCalls), 0)
        self.assertEqual(len(self.lua.globals().timers), timer_count)

    def test_inventory_row_reports_closed_house_and_search_failure(self):
        row = self.open_inventory()
        self.lua.execute("AuctionHouseFrame = nil; AuctionFrame = nil")
        self.click(row)
        self.assertIn("拍卖行没打开", self.ns.inventoryStatus)
        self.assertIn("拍卖行没打开", self.lua.eval("table.concat(prints, '\\n')"))
        self.assertEqual(self.ns.inventoryView.selected, 13468)
        self.assertEqual(len(self.lua.globals().actionCalls), 0)

        self.lua.execute(r"""
            AuctionHouseFrame = CreateFrame("Frame")
            AuctionHouseFrame:Show()
            AuctionHouseFrameDisplayMode = { Buy = "Buy" }
            AuctionHouseFrame.GetDisplayMode = function() return "Buy" end
            AuctionHouseFrame.SearchBar = CreateFrame("Frame")
            AuctionHouseFrame.SearchBar.SearchBox = CreateFrame("Frame")
            AuctionHouseFrame.SearchBar.StartSearch = function() return false end
            C_AuctionHouse.SendBrowseQuery = function() return false end
        """)
        self.click(row)
        self.assertIn("拍卖行搜索没触发", self.ns.inventoryStatus)
        self.assertEqual(len(self.lua.globals().actionCalls), 0)

    def test_inventory_row_rejects_an_unresolved_placeholder_name(self):
        row = self.open_inventory()
        row.report.name = "物品 #13468"
        row.report.nameSource = "fallback"
        self.lua.execute(r"""
            searchCalls = {}
            AuctionHouseFrame = CreateFrame("Frame")
            AuctionHouseFrame:Show()
            Auctionator = { API = { v1 = { MultiSearchExact = function(caller, names)
                searchCalls[#searchCalls + 1] = names[1]
                return true
            end } } }
        """)
        self.click(row)
        self.assertEqual(len(self.lua.globals().searchCalls), 0)
        self.assertIn("物品名称尚未加载", self.ns.inventoryStatus)
        self.assertIn("13468", self.ns.inventoryStatus)
        self.assertEqual(len(self.lua.globals().actionCalls), 0)

    def make_graphic_card(self):
        self.ns.RecordManualPurchase(13468, 5, 100, None, "horde")
        self.ns.StocktakeInventory(13468, 8, None, None, "horde")
        self.lua.execute(r"""
            longItemName = "黑莲花·用于验证很长中文原料名称在四百八十像素卡片中安全截断的测试后缀"
            C_Item.GetItemInfo = function(id)
                if tonumber(id) == 13468 then return longItemName, nil, 2 end
                return nil
            end
            WuxianCraftData.items[13468].name = longItemName
        """)
        row = self.open_inventory()
        row.GetScript(row, "OnEnter")(row)
        return self.ns.card

    @staticmethod
    def lua_values(table):
        return list(table.values()) if table is not None else []

    def card_text_objects(self, card):
        objects = [card.title, card.badges, card.foot]
        for index in range(1, int(card._ti or 0) + 1):
            objects.append(card.texts[index].fs)
        for index in range(1, int(card._bi or 0) + 1):
            objects.extend((card.bars[index].lbl, card.bars[index].val))
        return objects

    def rect(self, obj, seen=None):
        seen = set() if seen is None else seen
        marker = id(obj)
        if marker in seen:
            raise AssertionError("cyclic UI anchor")
        seen.add(marker)
        width = float(obj._w or 0)
        height = float(obj._h or 0)
        if width <= 0:
            width = float(obj.GetStringWidth(obj) or 0)
        if height <= 0:
            height = float(obj.GetStringHeight(obj) or 0)
        points = self.lua_values(obj._points)
        if not points:
            if obj._allPoints and obj._parent is not None:
                return self.rect(obj._parent, seen)
            return (0.0, 0.0, width, height)
        point = points[0]
        relative = point.relative or obj._parent
        if relative is None:
            parent = (0.0, 0.0, 0.0, 0.0)
        else:
            parent = self.rect(relative, seen)
        pl, pt, pr, pb = parent
        anchor = point.relativePoint or point.point
        if "RIGHT" in anchor:
            base_x = pr
        elif anchor == "CENTER" or anchor == "TOP" or anchor == "BOTTOM":
            base_x = (pl + pr) / 2
        else:
            base_x = pl
        if "BOTTOM" in anchor:
            base_y = pb
        elif anchor == "LEFT" or anchor == "RIGHT" or anchor == "CENTER":
            base_y = (pt + pb) / 2
        else:
            base_y = pt
        x, y = float(point.x or 0), float(point.y or 0)
        name = point.point
        if name == "TOPLEFT":
            left, top = base_x + x, base_y - y
        elif name == "TOPRIGHT":
            left, top = base_x + x - width, base_y - y
        elif name == "LEFT":
            left, top = base_x + x, base_y - y - height / 2
        elif name == "BOTTOMLEFT":
            left, top = base_x + x, base_y - y - height
        elif name == "BOTTOMRIGHT":
            left, top = base_x + x - width, base_y - y - height
        elif name == "CENTER":
            left, top = base_x + x - width / 2, base_y - y - height / 2
        else:
            raise AssertionError("unsupported test anchor: %s" % name)
        return (left, top, left + width, top + height)

    @staticmethod
    def overlaps(first, second):
        return (max(first[0], second[0]) < min(first[2], second[2]) - 0.01
                and max(first[1], second[1]) < min(first[3], second[3]) - 0.01)

    def assert_card_geometry(self, card, max_height=700):
        card_rect = self.rect(card)
        self.assertLessEqual(card._h, max_height)
        text_rects = []
        for obj in self.card_text_objects(card):
            rect = self.rect(obj)
            text_rects.append((obj.GetText(obj), rect))
            self.assertGreaterEqual(rect[0], card_rect[0] - 0.01, obj.GetText(obj))
            self.assertGreaterEqual(rect[1], card_rect[1] - 0.01, obj.GetText(obj))
            self.assertLessEqual(rect[2], card_rect[2] + 0.01, obj.GetText(obj))
            self.assertLessEqual(rect[3], card_rect[3] + 0.01, obj.GetText(obj))
            if obj._w and obj._w > 0 and not obj._wordWrap:
                self.assertLessEqual(obj.GetStringWidth(obj), obj._w + 0.01, obj.GetText(obj))
        collisions = []
        for index, (first_text, first) in enumerate(text_rects):
            for second_text, second in text_rects[index + 1:]:
                if self.overlaps(first, second):
                    collisions.append((first_text, second_text))
        self.assertEqual(collisions, [])

    def test_inventory_hover_is_a_graphic_480_card_with_unknowns_and_truncation(self):
        card = self.make_graphic_card()
        self.assertIsNotNone(card, "inventory hover should use the graphical craft-card renderer")
        self.assertEqual(card._w, 480)
        self.assertTrue(card._clamped)
        self.assertGreaterEqual(int(card._tli or 0), 3)
        self.assertGreaterEqual(int(card._bi or 0), 2)
        self.assertGreaterEqual(int(card._spi or 0), 2, "batch/share bars should be graphical")
        self.assertGreaterEqual(int(card._sti or 0), 1, "batch table should use zebra striping")
        texts = [obj.GetText(obj) for obj in self.card_text_objects(card)]
        joined = "\n".join(texts)
        first_line = card.texts[1].fs.GetText(card.texts[1].fs)
        self.assertIn("可买", first_line, "the first inventory detail line must be the row conclusion")
        self.assertIn("现价低于目标", first_line)
        self.assertIn("按目标买会抬高综合成本", first_line)
        for expected in ("实盘 / 台账", "差异", "目标买价", "可做次数", "成本完整",
                         "批次结构", "产业链", "叶子", "成本占比", "未知",
                         "最优成品", "成品甲", "#13468", "待核对"):
            self.assertIn(expected, joined)
        self.assertTrue(any(text.endswith("…") for text in texts), "long item name should be truncated")
        self.assertNotIn("成本占比 0.0%", joined, "missing share must not become zero")
        self.assert_card_geometry(card)
        for index in range(1, int(card._bi or 0) + 1):
            self.assertEqual(card.bars[index].lbl._w, 52, "non-production bar keeps default label width")
            self.assertEqual(card.bars[index].val._w, 88, "non-production bar keeps default value width")

    def test_hover_uses_numeric_string_lots_and_the_report_target_rate(self):
        self.make_graphic_card()
        row = self.ns.window.inventoryFrame.rows[1]
        report = row.report
        report.lots = self.lua.table(self.lua.table(
            id=7, itemID=13468, quantity="5", remaining="5", unitCost="100",
            totalCost="500", remainingCost="500", source="opening"))
        report.targets.targetRate = 0.20
        row.GetScript(row, "OnEnter")(row)
        joined = "\n".join(obj.GetText(obj) for obj in self.card_text_objects(self.ns.card))
        self.assertIn("1 个有效批次", joined)
        self.assertNotIn("0 个有效批次", joined)
        self.assertIn("期初/盘点", joined)
        self.assertIn("净利率 20%", joined)

    def test_hover_worst_case_stays_bounded_and_never_fakes_missing_share(self):
        self.make_graphic_card()
        row = self.ns.window.inventoryFrame.rows[1]
        report = row.report
        report.physical = None
        report.difference = None
        report.accountIncluded = False
        report.physicalComplete = False
        report.physicalReason = "bank_component_not_loaded"
        report.target = 1e14
        report.currentPrice = 1e14
        report.alternatives = self.lua.table(
            cheapestProf="炼金术", cheapestRecipe="非常长的替代路线名称",
            secondProf="锻造", secondRecipe="另一条非常长的替代路线名称", premiumPct=None)
        report.lots[len(report.lots) + 1] = self.lua.table(
            id=3, itemID=13468, quantity=2, remaining=2, unitCost=None,
            totalCost=None, remainingCost=None, source="opening")
        report.leafShares[2].costSharePct = None
        report.leafShares[2].quantity = None
        report.leafShares[len(report.leafShares) + 1] = self.lua.table(
            product=999999, name="缺价叶子·长名称用于截断验证", quantity=None,
            costSharePct=None, listedQty=None)
        row.GetScript(row, "OnEnter")(row)
        card = self.ns.card
        joined = "\n".join(obj.GetText(obj) for obj in self.card_text_objects(card))
        self.assertIn("替代路线", joined)
        self.assertIn("未知", joined)
        self.assertIn("bank_component_not_loaded", joined, "the physical-observation reason must survive truncation")
        self.assertIn("其余—", joined, "incomplete physical observations must not expose rejected components")
        self.assertTrue(card.bars[1]._indeterminate, "an unknown match ratio is not a measured zero")
        self.assertNotIn("成本占比 0.0%", joined)
        self.assertNotIn("用量 0", joined)
        self.assert_card_geometry(card)

    def test_hover_prefers_the_left_side_when_the_right_has_no_room(self):
        self.make_graphic_card()
        row = self.ns.window.inventoryFrame.rows[1]
        self.lua.execute(r"""
            row = WoWBridgeNS["WuxianCraft"].window.inventoryFrame.rows[1]
            row.GetLeft = function() return 720 end
            row.GetRight = function() return 1200 end
            UIParent.GetWidth = function() return 1366 end
        """)
        row.GetScript(row, "OnEnter")(row)
        point = self.lua_values(self.ns.card._points)[0]
        self.assertEqual((point.point, point.relativePoint), ("TOPRIGHT", "TOPLEFT"))
        self.assertEqual(point.x, -10)

    def stale_inventory_frame(self):
        self.open_inventory()
        window = self.ns.window
        old_frame = window.inventoryFrame
        window._inventoryVer = "0.17.0"
        old_frame.Show(old_frame)
        return window, old_frame

    def assert_rebuilt_inventory_frame(self, window, old_frame):
        self.assertFalse(self.lua.eval("rawequalRef(...)", window.inventoryFrame, old_frame))
        self.assertEqual(window._inventoryVer, "0.23.0")
        self.assertFalse(old_frame.IsShown(old_frame))
        self.assertEqual(len(window.inventoryFrame.rows), 10)

    def test_apply_inventory_mode_rebuilds_a_stale_hot_loaded_frame(self):
        window, old_frame = self.stale_inventory_frame()
        self.ns.ApplyInventoryMode(window, True)
        self.assert_rebuilt_inventory_frame(window, old_frame)
        self.assertTrue(window.inventoryFrame.IsShown(window.inventoryFrame))

    def test_render_inventory_rebuilds_a_stale_hot_loaded_frame(self):
        window, old_frame = self.stale_inventory_frame()
        self.ns.RenderInventory(window)
        self.assert_rebuilt_inventory_frame(window, old_frame)

    def test_inventory_decision_bands_and_ten_rows_do_not_overlap_or_overflow(self):
        self.open_inventory()
        frame = self.ns.window.inventoryFrame
        status = self.ns.window.inventoryStatus
        point = self.lua_values(status._points)[0]
        self.assertEqual(point.x, 14)
        self.assertEqual(point.y, -471)
        self.assertEqual(status._w, 982)
        self.assertEqual(len(frame.rows), 10)
        self.assertEqual(frame.rows[1]._h, 29.62)
        first_row_point = self.lua_values(frame.rows[1]._points)[0]
        second_row_point = self.lua_values(frame.rows[2]._points)[0]
        self.assertEqual(first_row_point.y, -174)
        self.assertAlmostEqual(first_row_point.y - second_row_point.y, 29.62)
        self.assertEqual(len(list(frame.rows[1].sub.values())), 5,
                         "each row carries a main and sub line for all five columns")

        controls = []
        for obj in self.lua_values(self.lua.globals().uiObjects):
            if (self.lua.eval("rawequalRef(...)", obj._parent, frame)
                    and obj._kind in ("Button", "EditBox", "FontString")
                    and not self.lua.eval("rawequalRef(...)", obj, frame.empty)):
                controls.append(obj)
        frame_rect = self.rect(frame)
        rectangles = []
        for obj in controls:
            rect = self.rect(obj)
            rectangles.append(rect)
            self.assertGreaterEqual(rect[0], frame_rect[0] - 0.01)
            self.assertGreaterEqual(rect[1], frame_rect[1] - 0.01)
            self.assertLessEqual(rect[2], frame_rect[2] + 0.01, obj.GetText(obj))
            self.assertLessEqual(rect[3], frame_rect[3] + 0.01, obj.GetText(obj))
            if obj._kind == "FontString" and obj._w and obj.GetText(obj):
                self.assertLessEqual(obj.GetStringWidth(obj), obj._w + 0.01, obj.GetText(obj))
        collisions = []
        for index, first in enumerate(rectangles):
            for second in rectangles[index + 1:]:
                if self.overlaps(first, second):
                    collisions.append((first, second))
        self.assertEqual(collisions, [])

        button_texts = {obj.GetText(obj) for obj in controls if obj._kind == "Button"}
        for expected in ("添加", "移除", "置顶", "记采购…", "期初/盘点…", "更多 ▾"):
            self.assertIn(expected, button_texts)
        self.assertEqual(self.ns.window.inventoryCursorButton.GetText(self.ns.window.inventoryCursorButton),
                         "填入光标物品")
        self.assertEqual(frame.importButton.GetText(frame.importButton), "导入 Journalator")
        self.assertEqual({button.GetText(button) for button in self.lua_values(self.ns.window.ahButtons)},
                         {"部落", "联盟", "中立"})
        self.assertEqual({button.GetText(button) for button in self.lua_values(self.ns.window.modeButtons)},
                         {"今日经营", "选品", "备料", "生产", "销售", "复盘"})


class InventoryUXStaticTests(unittest.TestCase):
    def test_version_and_inventory_click_safety(self):
        with io.open(INVENTORY_PATH, "r", encoding="utf-8") as handle:
            inventory = handle.read()
        with io.open(MAIN_PATH, "r", encoding="utf-8") as handle:
            main = handle.read()
        with io.open(TOC_PATH, "r", encoding="utf-8") as handle:
            toc = handle.read()
        self.assertIn('UI_VER = "0.23.0"', inventory)
        self.assertIn('WINDOW_VER = "0.23.0"', main)
        self.assertIn("## Version: 0.23.0", toc)
        self.assertIn("0.23.0", toc.split("\n", 4)[2])
        self.assertIn("function ns.ClickInventoryRow", inventory)
        click_source = inventory.split("function ns.ClickInventoryRow", 1)[1].split("\nfunction ", 1)[0]
        for forbidden in ("C_Timer", "OpenRecipe", "OpenTradeSkill", "CraftRecipe", "RecraftRecipe",
                          "BuyAuctionItem", "PlaceAuctionBid", "PostAuction", "hooksecurefunc"):
            self.assertNotIn(forbidden, click_source)


if __name__ == "__main__":
    unittest.main()
