import io
import os
import unittest

try:
    from lupa import LuaRuntime
except ImportError:
    LuaRuntime = None

from test_inventory_p0 import FIXTURES
from test_inventory_ux import GEOMETRY_STUBS
from test_workshop_lua_errors import TIMER_STUBS

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
ADDON = os.path.join(ROOT, "AddOns", "WuxianCraft")


REAL_FONT_GEOMETRY_STUBS = ("uiFontStrings = {}\nuiTextures = {}\n" + GEOMETRY_STUBS).replace(
    "function o:GetStringWidth() return #self._text * 6 end",
    r"""function o:GetStringWidth()
        local measured = {
            ["只看我会做"] = 78.77, ["只看盈利"] = 61.54, ["只看活跃"] = 63.18,
            ["制造配方"] = 61.54, ["AH来源"] = 52.5128,
            ["数量"] = 32.01, ["单价"] = 32.01, ["总价"] = 32.01,
            ["手续费固定5%"] = 96.8205, ["批量风险"] = 63.1795,
            ["只看可做"] = 63.1795, ["只看实测且不限量"] = 124.72,
            ["只看操作量可控"] = 109.13, ["保守估值/浮盈"] = 99.2821,
            ["本金(G)"] = 52.51, ["安全垫(铜)"] = 73.03,
            ["物品ID/链接"] = 82.87, ["实盘(背/银/材/账)"] = 121.44,
            ["物品(估/实·限)"] = 109.95, ["保本/安全垫%"] = 95.18,
            ["保守日销/在售"] = 97.64, ["保守日利"] = 61.54,
            ["单件净利"] = 61.54, ["折后/原价"] = 68.92,
            ["最低/贴边"] = 67.28, ["折扣"] = 30.36,
            ["选中行操作 · 数量=实盘目标 · 成本可空(未知)"] = 332.31,
            ["填入光标物品"] = 93.54,
            -- 1.60.1.71619 / 2560×1440 / ARKai_T 15px 的实机测量。
            ["全部 114 ●"] = 76, ["待核对 114 ●"] = 92,
            ["可买 0 ●"] = 62, ["成本未知 114 ●"] = 107,
            ["全部 9999"] = 70, ["近7日 9999"] = 78,
            ["未完整 9999"] = 86, ["在库 9999"] = 70,
            ["全部 9999 ●"] = 83, ["近7日 9999 ●"] = 91,
            ["未完整 9999 ●"] = 99, ["在库 9999 ●"] = 83,
            ["待核对 9999 ●"] = 99,
            ["可买 9999 ●"] = 83, ["成本未知 9999 ●"] = 114,
            ["时间"] = 32, ["产物"] = 32, ["产出"] = 32,
            ["单件成本"] = 62, ["总成本"] = 48, ["状态"] = 32, ["剩余/产出"] = 78,
            ["时间 ↑"] = 47, ["时间 ↓"] = 47,
            ["单件成本 ↑"] = 78, ["单件成本 ↓"] = 78,
            ["总成本 ↑"] = 62, ["总成本 ↓"] = 62,
            ["剩余/产出 ↑"] = 84, ["剩余/产出 ↓"] = 84,
            ["01-25 12:34"] = 81, ["1金23银 ↓3.2%"] = 98,
            ["已知 1金23银 · 未完整"] = 151, ["完整 · 暴击 · 额外"] = 137,
            ["9999/9999"] = 62,
            -- Issue #62 生产悬停卡「本次原料成本构成」实机测量：88px 会截断并丢掉占比。
            ["11银80铜 · 58.1%"] = 101.74, ["1银55铜 · 11.3%"] = 95.18,
            ["2金35银 · 100.0%"] = 103.38, ["9金99银 · 9.9%"] = 91.08,
            ["可做(次)"] = 57, ["可做(次) ↑"] = 72, ["可做(次) ↓"] = 72,
            ["可做 ↑"] = 47, ["可做 ↓"] = 47,
            ["原料 ↑"] = 47, ["原料 ↓"] = 47,
            ["实盘/台账 ↑"] = 84, ["实盘/台账 ↓"] = 84,
            ["状态 ↑"] = 47, ["状态 ↓"] = 47,
            ["当前价→目标买价 ↑"] = 140, ["当前价→目标买价 ↓"] = 140,
            ["持仓成本 ↑"] = 78, ["持仓成本 ↓"] = 78,
            ["采购：单价/总价二选一；支持 金/g、铜/c"] = 289,
            ["盘点：数量=当前实盘目标；成本可空=未知"] = 299,
            ["增加建期初批次，减少按 FIFO；不按 0 成本"] = 299,
        }
        if measured[self._text] then return measured[self._text] end
        local width, index = 0, 1
        while index <= #self._text do
            local byte = string.byte(self._text, index)
            width = width + (byte >= 128 and 15.38 or 7.69)
            index = index + (byte >= 240 and 4 or byte >= 224 and 3 or byte >= 192 and 2 or 1)
        end
        return width
    end""",
).replace(
    "return lines * 12",
    "return lines * 14.769",
).replace(
    """function o:CreateFontString(...)
        local f = object()
        f._parent, f._kind = self, "FontString"
        return f
    end""",
    """function o:CreateFontString(...)
        local f = object()
        f._parent, f._kind = self, "FontString"
        uiFontStrings[#uiFontStrings + 1] = f
        return f
    end""",
).replace(
    """function o:GetFontString()
        if not self._fontString then self._fontString = object() end
        return self._fontString
    end""",
    """function o:GetFontString()
        if not self._fontString then
            self._fontString = object()
            self._fontString._parent, self._fontString._kind = self, "FontString"
            uiFontStrings[#uiFontStrings + 1] = self._fontString
        end
        return self._fontString
    end""",
).replace(
    "function o:Show() self._shown = true end",
    "function o:Show() self._shown = true; self._visibilitySet = true end",
).replace(
    "function o:Hide() self._shown = false end",
    "function o:Hide() self._shown = false; self._visibilitySet = true end",
).replace(
    "function o:GetParent() return nil end",
    "function o:GetParent() return self._parent end",
).replace(
    'f._parent, f._kind = self, "Texture"',
    'f._parent, f._kind = self, "Texture"; uiTextures[#uiTextures + 1] = f',
)


@unittest.skipIf(LuaRuntime is None, "install lupa to execute Lua")
class RealFontWorkflowGeometryTests(unittest.TestCase):
    def setUp(self):
        self.lua = LuaRuntime(unpack_returned_tuples=True)
        self.lua.execute(REAL_FONT_GEOMETRY_STUBS)
        self.lua.execute(FIXTURES)
        self.lua.execute(TIMER_STUBS)
        self.lua.globals().WuxianCraftDB = self.lua.table()
        for name in ("WuxianCraft.lua", "Inventory.lua", "Business.lua", "BusinessUI.lua", "Workflow.lua"):
            with io.open(os.path.join(ADDON, name), encoding="utf-8") as handle:
                namespace = self.lua.table() if name == "WuxianCraft.lua" else self.lua.globals().WoWBridgeNS["WuxianCraft"]
                self.lua.execute(handle.read(), "WuxianCraft", namespace)
        self.ns = self.lua.globals().WoWBridgeNS["WuxianCraft"]
        self.lua.globals().ns = self.ns

    def command(self, text):
        self.lua.globals().SlashCmdList["WUXIANCRAFT"](text)

    def same(self, first, second):
        if first is None or second is None:
            return False
        return self.lua.eval("rawequalRef(...)", first, second)

    @staticmethod
    def values(table):
        return list(table.values())

    def rect(self, obj, seen=None):
        seen = set() if seen is None else seen
        if id(obj) in seen:
            raise AssertionError("cyclic anchor")
        seen.add(id(obj))
        width, height = float(obj._w or 0), float(obj._h or 0)
        if width <= 0:
            width = float(obj.GetStringWidth(obj) or 0)
        if height <= 0:
            height = float(obj.GetStringHeight(obj) or 0)
        points = self.values(obj._points)
        if not points:
            if obj._allPoints and obj._parent is not None:
                return self.rect(obj._parent, seen)
            return (0, 0, width, height)
        point = points[0]
        relative = point.relative or obj._parent
        left, top, right, bottom = self.rect(relative, seen) if relative is not None else (0, 0, 0, 0)
        anchor = point.relativePoint or point.point
        x = right if "RIGHT" in anchor else ((left + right) / 2 if anchor in ("CENTER", "TOP", "BOTTOM") else left)
        y = bottom if "BOTTOM" in anchor else ((top + bottom) / 2 if anchor in ("LEFT", "RIGHT", "CENTER") else top)
        dx, dy = float(point.x or 0), float(point.y or 0)
        if point.point == "TOPLEFT":
            left, top = x + dx, y - dy
        elif point.point == "TOPRIGHT":
            left, top = x + dx - width, y - dy
        elif point.point == "LEFT":
            left, top = x + dx, y - dy - height / 2
        elif point.point == "RIGHT":
            left, top = x + dx - width, y - dy - height / 2
        elif point.point == "BOTTOMLEFT":
            left, top = x + dx, y - dy - height
        elif point.point == "BOTTOMRIGHT":
            left, top = x + dx - width, y - dy - height
        elif point.point == "BOTTOM":
            left, top = x + dx - width / 2, y - dy - height
        else:
            left, top = x + dx - width / 2, y - dy - height / 2
        return (left, top, left + width, top + height)

    @staticmethod
    def overlap(first, second):
        return (max(first[0], second[0]) < min(first[2], second[2]) - .01
                and max(first[1], second[1]) < min(first[3], second[3]) - .01)

    def effectively_visible(self, obj):
        current = obj
        while current is not None:
            if current._visibilitySet and not current._shown:
                return False
            current = current._parent
        return True

    def in_dashboard(self, obj, frame):
        current, dashboard = obj, False
        while current is not None:
            if current.dashboard:
                dashboard = True
            if self.same(current, frame):
                return dashboard
            current = current._parent
        return False

    def controls(self, mode):
        window = self.ns.window
        controls = []

        def add(name, obj):
            if obj is None or not self.effectively_visible(obj):
                return
            for _, existing in controls:
                if self.same(existing, obj):
                    return
            controls.append((name, obj))

        add("title", window.title)
        for key, button in window.modeButtons.items():
            add("stage:" + key, button)
        for key, button in window.ahButtons.items():
            add("ah:" + key, button)
        add("sub", window.sub)
        add("ahHint", window.ahHint)
        add("pageSummary", window.pageSummary)
        if mode in ("craft", "vendor"):
            for key, button in window.pickTabs.items():
                add("pick:" + key, button)
            bar = window.pickActionBar
            if bar is not None and bar.IsShown(bar):
                add("pickActionBar", bar)
                add("pickActionLabel", bar.label)
                add("pickActionSearch", bar.search)
                add("pickActionRecipe", bar.recipe)
        if mode == "review":
            for key, button in window.reviewTabs.items():
                add("review:" + key, button)
        if mode in ("craft", "vendor", "inventory", "business"):
            for name in ("prev", "next", "pageText", "note"):
                add(name, window[name])
        if mode == "craft":
            for index, button in window.tabs.items():
                add("profession:%s" % index, button)
            for name in ("filter", "filterLabel", "filterActive", "filterActiveLabel",
                         "filterMine", "filterMineLabel", "filterTrial", "filterTrialLabel"):
                add(name, window[name])
            for key, header in window.headers.items():
                add("craftHeader:" + key, header)
            add("srcHeader", window.srcHeader)
            for index, row in window.rows.items():
                add("craftRow:%s" % index, row)
        elif mode == "vendor":
            for index, control in window.vendorControls.items():
                add("vendorControl:%s" % index, control)
            for key, checkbox in window.vendorFilters.items():
                add("vendorFilterLabel:" + key, checkbox.label)
            for key, header in window.vendorHeaders.items():
                add("vendorHeader:" + key, header)
            for index, row in window.rows.items():
                add("vendorRow:%s" % index, row)
        elif mode in ("inventory", "business"):
            frame = window.inventoryFrame if mode == "inventory" else window.businessFrame
            for obj in self.values(self.lua.globals().uiObjects) + self.values(self.lua.globals().uiFontStrings):
                if self.same(obj._parent, frame) and obj._kind in ("Button", "EditBox", "FontString"):
                    add(mode + "Child", obj)
            drawer = frame.saleDrawer if mode == "business" else frame.inventoryDrawer
            if drawer is not None and drawer.IsShown(drawer):
                for obj in self.values(self.lua.globals().uiObjects) + self.values(self.lua.globals().uiFontStrings):
                    if self.same(obj._parent, drawer) and obj._kind in ("Button", "EditBox", "FontString"):
                        add(mode + "DrawerChild", obj)
            menu = frame.moreMenu
            if menu is not None and menu.IsShown(menu):
                for obj in self.values(self.lua.globals().uiObjects) + self.values(self.lua.globals().uiFontStrings):
                    if self.same(obj._parent, menu) and obj._kind in ("Button", "EditBox", "FontString"):
                        add(mode + "MenuChild", obj)
        else:
            frame = window[{"today": "todayFrame", "produce": "produceFrame", "review": "reviewFrame"}[mode]]
            for index, text in frame.texts.items():
                add(mode + "Text:%s" % index, text)
            for obj in self.values(self.lua.globals().uiObjects):
                if self.same(obj._parent, frame) and obj._kind == "Button":
                    add(mode + "Button", obj)
                elif obj._kind == "Button" and self.in_dashboard(obj, frame):
                    label = obj.GetText(obj)
                    if label:
                        add(mode + "DashboardButton:" + str(label), obj)
        page = window if mode in ("craft", "vendor") else window[{
            "today": "todayFrame", "produce": "produceFrame", "review": "reviewFrame",
            "inventory": "inventoryFrame", "business": "businessFrame",
        }[mode]]
        for obj in self.values(self.lua.globals().uiFontStrings):
            if self.in_dashboard(obj, page):
                add(mode + "DashboardText:" + obj.GetText(obj), obj)
        if mode == "craft":
            add("craftSummary", window.craftSummary)
        return controls

    def assert_complete_static_text(self, mode):
        window = self.ns.window
        texts = []
        if mode == "craft":
            texts += [window[name] for name in ("filterLabel", "filterActiveLabel", "filterMineLabel", "filterTrialLabel")]
            texts += [header.fs for header in self.values(window.headers)]
            if window.srcHeader is not None:
                texts.append(window.srcHeader)
        elif mode == "vendor":
            texts += [checkbox.label for checkbox in self.values(window.vendorFilters)]
            texts += [header.fs for header in self.values(window.vendorHeaders)]
            texts += [control for control in self.values(window.vendorControls) if control._kind == "FontString"]
        elif mode == "inventory":
            frame = window.inventoryFrame
            texts += [obj for obj in self.values(self.lua.globals().uiFontStrings)
                      if self.same(obj._parent, frame) and not self.same(obj, window.inventoryStatus)]
        elif mode == "business":
            texts += list(self.values(window.businessFrame.headers))
        else:
            frame = window[{"today": "todayFrame", "produce": "produceFrame", "review": "reviewFrame"}[mode]]
            dynamic = {id(frame[key]) for key in ("summary", "status", "quality", "note") if frame[key] is not None}
            dynamic.update(id(line) for key in ("lines", "skus", "lots") if frame[key] is not None
                           for line in self.values(frame[key]))
            texts += [text for text in self.values(frame.texts) if id(text) not in dynamic]
        for index, text in enumerate(texts, 1):
            if self.effectively_visible(text):
                detail = "%s #%d width=%s points=%s" % (text.GetText(text), index, text._w,
                                                          [(p.point, p.x, p.y) for p in self.values(text._points)])
                self.assertNotIn("…", text.GetText(text), detail)

    def assert_inventory_table_cells(self, frame, outer):
        rectangles = []
        for row in self.values(frame.rows):
            collections = [row.fs]
            if row.sub is not None:
                collections.append(row.sub)
            for collection in collections:
                for key, text in collection.items():
                    if not self.effectively_visible(text):
                        continue
                    rect = self.rect(text)
                    self.assertGreaterEqual(rect[0], outer[0] - .01, "inventory cell left")
                    self.assertGreaterEqual(rect[1], outer[1] - .01, "inventory cell top")
                    self.assertLessEqual(rect[2], outer[2] + .01, "inventory cell right")
                    self.assertLessEqual(rect[3], outer[3] + .01, "inventory cell bottom")
                    self.assertLessEqual(float(text.GetStringWidth(text)), float(text._w) + .01,
                                         "inventory %s cell: %s" % (key, text.GetText(text)))
                    rectangles.append((key, rect))
        for header in self.values(frame.headers):
            if not self.effectively_visible(header):
                continue
            text = header.fs
            rect = self.rect(text)
            self.assertLessEqual(float(text.GetStringWidth(text)), float(text._w) + .01,
                                 "inventory header: " + text.GetText(text))
            rectangles.append(("header", rect))
        for index, (first_name, first) in enumerate(rectangles):
            for second_name, second in rectangles[index + 1:]:
                self.assertFalse(self.overlap(first, second),
                                 "inventory text overlap: %s / %s" % (first_name, second_name))

    def assertSelfSummaryFit(self, window):
        summary = window.pageSummary
        self.assertIsNotNone(summary)
        self.assertTrue(self.effectively_visible(summary), "page summary must be visible")
        self.assertNotIn("…", summary.GetText(summary))
        self.assertLessEqual(float(summary.GetStringWidth(summary)), float(summary._w) + .01)
        rect = self.rect(summary)
        outer = self.rect(window)
        self.assertGreaterEqual(rect[0], outer[0] - .01)
        self.assertLessEqual(rect[2], outer[2] + .01)

    def test_real_client_font_metrics_have_no_overlap_or_overflow_on_any_stage(self):
        for command, mode in (("今日", "today"), ("制造", "craft"), ("商人", "vendor"),
                              ("备料", "inventory"), ("生产", "produce"), ("销售", "business"), ("复盘", "review")):
            with self.subTest(stage=mode):
                self.command(command)
                window = self.ns.window
                if mode in ("craft", "vendor"):
                    # 合成夹具可能没有该页数据；这里只验证 15 行槽位的真实布局。
                    for row in self.values(window.rows):
                        row.Show(row)
                outer = self.rect(window)
                self.assertEqual((outer[2] - outer[0], outer[3] - outer[1]), (1010, 546))
                controls = self.controls(mode)
                for texture in self.values(self.lua.globals().uiTextures):
                    if self.in_dashboard(texture, window) and self.effectively_visible(texture):
                        rect = self.rect(texture)
                        self.assertGreaterEqual(rect[0], outer[0] - .01, "dashboard texture left")
                        self.assertGreaterEqual(rect[1], outer[1] - .01, "dashboard texture top")
                        self.assertLessEqual(rect[2], outer[2] + .01, "dashboard texture right")
                        self.assertLessEqual(rect[3], outer[3] + .01, "dashboard texture bottom")
                        self.assertGreaterEqual(rect[2] - rect[0], 0, "texture width cannot be negative")
                self.assertTrue(any(name.startswith(("craftRow", "vendorRow")) for name, _ in controls)
                                if mode in ("craft", "vendor") else True, "fixture must expose table rows")
                rectangles = []
                for name, obj in controls:
                    rect = self.rect(obj)
                    self.assertGreaterEqual(rect[0], outer[0] - .01, name)
                    self.assertGreaterEqual(rect[1], outer[1] - .01, name)
                    self.assertLessEqual(rect[2], outer[2] + .01, name)
                    self.assertLessEqual(rect[3], outer[3] + .01, name)
                    if obj._kind == "Button":
                        try:
                            text = obj.GetText(obj)
                        except UnicodeDecodeError:
                            self.fail("button text is not valid UTF-8: " + name)
                        if text:
                            self.assertLessEqual(float(obj.GetStringWidth(obj)), float(obj._w) + .01, name)
                        if text not in ("记采购…", "期初/盘点…"):
                            self.assertNotIn("…", text, name)
                    rectangles.append((name, rect))
                collisions = []
                for index, (first_name, first) in enumerate(rectangles):
                    for second_name, second in rectangles[index + 1:]:
                        if self.overlap(first, second):
                            collisions.append((first_name, second_name))
                self.assertEqual(collisions, [])
                self.assert_complete_static_text(mode)
                if mode == "inventory":
                    frame = window.inventoryFrame
                    self.assertEqual(window.inventoryInputs["ah"]._points[1].x, 74)
                    self.assertEqual(window.inventoryInputs["ah"]._w, 206)
                    self.assertEqual(window.inventoryCursorButton._w, 184)
                    self.assertEqual(len(frame.rows), 12)
                    self.assertIsNone(frame.kpis, "0.24.0 removes inventory KPI cards")
                    self.assertIsNone(frame.conclusion, "0.24.0 removes inventory conclusion bar")
                    self.assertFalse(frame.inventoryDrawer.IsShown(frame.inventoryDrawer))
                    widths = {text.GetText(text): text._w for text in self.values(self.lua.globals().uiFontStrings)
                              if self.same(text._parent, frame)}
                    self.assertEqual(widths["添加原料"], 64)
                    self.assertTrue(window.pageSummary.IsShown(window.pageSummary))
                    self.assertSelfSummaryFit(window)
                    self.assert_inventory_table_cells(frame, outer)
                elif mode == "vendor":
                    self.assertEqual(window.vendorHeaders["batch"]._w, 68)
                    widths = {text.GetText(text): text._w for text in self.values(self.lua.globals().uiFontStrings)
                              if self.same(text._parent, self.ns.window)}
                    self.assertEqual(widths["手续费固定5%"], 100)
                    self.assertEqual(widths["本金(G)"], 56)

    def test_inventory_drawer_menu_and_large_cells_real_font_geometry(self):
        self.command("备料")
        self.lua.execute(r"""
            local original = ns.GetInventoryReadOnlyReport
            ns.GetInventoryReadOnlyReport = function(options)
                local report = original(options)
                local row = report.items[1]
                row.name = "黑莲花·非常长的原料名称用于验证备料抽屉标题和六列单元格安全截断"
                row.physical, row.ledger, row.difference = 123456789, 123456788, 1
                row.holdingCost, row.knownCost = 1234567890123, 1234567890123
                row.currentPrice, row.target = 1234567890, 1234567891
                row.craftCount = 123456789
                return report
            end
        """)
        self.ns.Render(True)
        frame = self.ns.window.inventoryFrame
        self.assertTrue(self.ns.OpenInventoryDrawer("purchase"))
        self.assertTrue(frame.compact)
        for key in ("target", "price"):
            self.assertFalse(frame.headers[key].IsShown(frame.headers[key]))
        for key in ("name", "qty", "cost"):
            self.assertTrue(frame.headers[key].IsShown(frame.headers[key]))

        for overlay in ("drawer", "menu"):
            with self.subTest(overlay=overlay):
                if overlay == "menu":
                    self.ns.CloseInventoryDrawer()
                    click = frame.moreButton.GetScript(frame.moreButton, "OnClick")
                    click(frame.moreButton)
                    self.assertTrue(frame.moreMenu.IsShown(frame.moreMenu))
                outer = self.rect(self.ns.window)
                controls = self.controls("inventory")
                rectangles = []
                for name, obj in controls:
                    rect = self.rect(obj)
                    self.assertGreaterEqual(rect[0], outer[0] - .01, name)
                    self.assertGreaterEqual(rect[1], outer[1] - .01, name)
                    self.assertLessEqual(rect[2], outer[2] + .01, name)
                    self.assertLessEqual(rect[3], outer[3] + .01, name)
                    if obj._kind == "FontString" and obj._w:
                        self.assertLessEqual(float(obj.GetStringWidth(obj)), float(obj._w) + .01, name)
                    rectangles.append((name, rect))
                collisions = []
                for index, (first_name, first) in enumerate(rectangles):
                    for second_name, second in rectangles[index + 1:]:
                        first_overlay = "DrawerChild" in first_name or "MenuChild" in first_name
                        second_overlay = "DrawerChild" in second_name or "MenuChild" in second_name
                        if first_overlay != second_overlay:
                            continue  # 菜单/抽屉是有意覆盖层；其内部及非遮挡控件仍做完整碰撞检查。
                        if self.overlap(first, second):
                            collisions.append((first_name, second_name))
                self.assertEqual(collisions, [])
                self.assert_inventory_table_cells(frame, outer)

    def test_inventory_active_chips_fit_four_digit_counts_with_real_font(self):
        self.command("备料")
        self.lua.execute(r"""
            function SetInventoryCountFixture(count)
                local rows = {}
                for itemID = 1, count do
                    rows[itemID] = {
                        itemID = itemID, name = "原料", physical = nil, ledger = 0, difference = nil,
                        status = "可买/偏低", currentPrice = 90, target = 100, craftCount = 1,
                        weightedAverage = 200, holdingCost = nil, knownCost = 0, costComplete = false,
                    }
                end
                inventoryCountFixture = {items = rows}
            end
            ns.GetInventoryReadOnlyReport = function() return inventoryCountFixture end
        """)
        frame = self.ns.window.inventoryFrame
        specs = {
            "all": ("全部", 302, 90), "lower": ("可降本", 396, 116),
            "restock": ("可补货", 516, 116), "todo": ("待核对", 636, 116),
            "unknown": ("成本未知", 756, 130),
        }
        self.assertEqual(frame.moreButton._points[1].x, 902)
        for count in (114, 9999):
            self.lua.globals().SetInventoryCountFixture(count)
            self.ns.Render(True)
            for key, (title, x, width) in specs.items():
                with self.subTest(count=count, chip=key):
                    chip = frame.chips[key]
                    chip.GetScript(chip, "OnClick")(chip)
                    text = chip.GetFontString(chip)
                    self.assertEqual(text.GetText(text), "%s %d ●" % (title, count))
                    self.assertNotIn("…", text.GetText(text))
                    self.assertLessEqual(float(text.GetStringWidth(text)), float(chip.fitWidth))
                    self.assertEqual(chip._points[1].x, x)
                    self.assertEqual(chip._w, width)

    def test_inventory_sort_headers_fit_arrows_with_real_font(self):
        self.command("备料")
        frame = self.ns.window.inventoryFrame
        self.assertEqual([frame.headers[key].fs.GetText(frame.headers[key].fs)
                          for key in ("name", "qty", "cost", "target", "price")],
                         ["原料", "库存数量", "综合成本", "目标买价", "当前价"])
        target = frame.headers["target"]
        for suffix in (" ↑", " ↓"):
            with self.subTest(header="target", suffix=suffix):
                target.GetScript(target, "OnClick")(target)
                self.assertEqual(target.fs.GetText(target.fs), "目标买价" + suffix)
                self.assertLessEqual(float(target.fs.GetStringWidth(target.fs)), float(target._w))
        for key, header in frame.headers.items():
            with self.subTest(header=key):
                header.GetScript(header, "OnClick")(header)
                self.assertNotIn("…", header.fs.GetText(header.fs))
                self.assertLessEqual(float(header.fs.GetStringWidth(header.fs)), float(header._w))

    def test_inventory_five_column_sample_rows_and_large_values_fit_real_font(self):
        self.command("备料")
        self.lua.execute(r"""
            longInventoryName = "黑莲花·非常长的原料名称用于验证五列主表名称列在真实字体下安全截断并可悬停查看完整名称"
            longUnknownName = "另一个很长很长的未知原料名称用于验证缺价成本未知同时展示时徽标互不遮挡"
            local function item(itemID, name, fields)
                local row = {
                    itemID = itemID, name = name, quality = 1, pinned = false,
                    physicalComplete = true, components = {}, lots = {}, reasons = {},
                    targets = { targetRate = 0.10 }, valuation = {},
                }
                for key, value in pairs(fields) do row[key] = value end
                return row
            end
            inventorySampleFixture = { items = {
                item(13468, "黑莲花", {
                    quality = 4, pinned = true, ledger = 15, physical = nil, difference = nil,
                    physicalComplete = false, knownCost = 1426452, holdingCost = 1426452,
                    costComplete = true, unknownCostQuantity = 0, weightedAverage = 95096.8,
                    currentPrice = 85400, target = 76719.4, targetSource = "craft", craftCount = 3,
                    status = "实盘待观测", physicalReason = "bank_component_not_loaded",
                    conservativeValue = 800000,
                }),
                item(13469, "水晶瓶", {
                    ledger = 26, physical = 26, difference = 0, knownCost = 11518,
                    holdingCost = 11518, costComplete = true, unknownCostQuantity = 0,
                    weightedAverage = 443, currentPrice = 443, target = 2105.3,
                    targetSource = "craft", craftCount = 2, status = "可买/偏低",
                    conservativeValue = 12000,
                }),
                item(13470, "梦叶草", {
                    ledger = 397, physical = 397, difference = 0, knownCost = 344630,
                    holdingCost = 344630, costComplete = true, unknownCostQuantity = 0,
                    weightedAverage = 868.0856, currentPrice = 898, target = 1077.9535,
                    targetSource = "craft", craftCount = 4, status = "可买/偏低",
                    conservativeValue = 360000,
                }),
                item(13471, "太阳草", {
                    ledger = 245, physical = 245, difference = 0, knownCost = 143156,
                    holdingCost = 143156, costComplete = true, unknownCostQuantity = 0,
                    weightedAverage = 584.31, currentPrice = 516, target = 1330.665,
                    targetSource = "craft", craftCount = 5, status = "可买/偏低",
                    conservativeValue = 150000,
                }),
                item(13472, longInventoryName, {
                    quality = 4, ledger = 123456788, physical = 123456789, difference = 1,
                    knownCost = 1234567890123, holdingCost = 1234567890123, costComplete = true,
                    unknownCostQuantity = 0, weightedAverage = 987654321, currentPrice = 987654321,
                    target = 1185185185.2, targetSource = "craft", craftCount = 123456789,
                    status = "待盘点", conservativeValue = 1300000000000,
                }),
                item(13473, longUnknownName, {
                    ledger = 0, physical = nil, difference = nil, physicalComplete = false,
                    knownCost = 0, holdingCost = nil, costComplete = false,
                    unknownCostQuantity = 0, weightedAverage = nil, currentPrice = nil,
                    target = nil, targetSource = "none", craftCount = 0, status = "实盘待观测",
                    conservativeValue = nil,
                }),
                item(13474, "原料甲", {
                    ledger = 1, physical = 1, difference = 0, knownCost = 1000,
                    holdingCost = 1000, costComplete = true, unknownCostQuantity = 0,
                    weightedAverage = 100, currentPrice = 90, target = 110,
                    targetSource = "craft", craftCount = 1, status = "可买/偏低",
                    conservativeValue = 1500,
                }),
                item(13475, "原料乙", {
                    ledger = 1, physical = 1, difference = 0, knownCost = 1000,
                    holdingCost = 1000, costComplete = true, unknownCostQuantity = 0,
                    weightedAverage = 100, currentPrice = 90, target = 110,
                    targetSource = "craft", craftCount = 1, status = "可买/偏低",
                    conservativeValue = 1500,
                }),
                item(13476, "原料丙", {
                    ledger = 1, physical = 1, difference = 0, knownCost = 1000,
                    holdingCost = 1000, costComplete = true, unknownCostQuantity = 0,
                    weightedAverage = 100, currentPrice = 90, target = 110,
                    targetSource = "craft", craftCount = 1, status = "可买/偏低",
                    conservativeValue = 1500,
                }),
                item(13477, "原料丁", {
                    ledger = 1, physical = 1, difference = 0, knownCost = 1000,
                    holdingCost = 1000, costComplete = true, unknownCostQuantity = 0,
                    weightedAverage = 100, currentPrice = 90, target = 110,
                    targetSource = "craft", craftCount = 1, status = "可买/偏低",
                    conservativeValue = 1500,
                }),
            } }
            ns.GetInventoryReadOnlyReport = function() return inventorySampleFixture end
        """)
        self.ns.Render(True)
        frame = self.ns.window.inventoryFrame
        headers = [frame.headers[key].fs.GetText(frame.headers[key].fs)
                   for key in ("name", "qty", "cost", "target", "price")]
        self.assertEqual(headers, ["原料", "库存数量", "综合成本", "目标买价", "当前价"])
        rows = {}
        for index in range(1, len(frame.rows) + 1):
            row = frame.rows[index]
            if row.report is not None:
                rows[row.report.itemID] = row
        self.assertEqual(sorted(rows), [13468, 13469, 13470, 13471, 13472, 13473, 13474, 13475, 13476, 13477])

        def cells(row):
            return ({key: row.fs[key].GetText(row.fs[key]) for key in ("name", "qty", "cost", "target", "price")},
                    {key: row.sub[key].GetText(row.sub[key]) for key in ("name", "qty", "cost", "target", "price")})

        main, sub = cells(rows[13468])
        self.assertEqual(main, {"name": "★黑莲花", "qty": "台账 15 件", "cost": "9金50银97铜/件",
                                "target": "7金67银19铜", "price": "8金54银"})
        self.assertEqual(sub, {"name": "[可降本][待核对]", "qty": "实盘未观测·银行未载",
                               "cost": "占用 142金64银52铜", "target": "自制·低于成本 19%·可降本",
                               "price": "搜索·刚刚·高11%"})
        self.assertFalse(rows[13468].nameTruncated)
        self.assertEqual(rows[13468].nameFull, "黑莲花")

        main, sub = cells(rows[13469])
        self.assertEqual(main, {"name": "水晶瓶", "qty": "台账 26 件", "cost": "4银43铜/件",
                                "target": "21银5铜", "price": "4银43铜"})
        self.assertEqual(sub, {"name": "[可补货][已盘]", "qty": "实盘 26 · 平",
                               "cost": "占用 1金15银18铜", "target": "自制·高于成本 375%·抬成本",
                               "price": "搜索·刚刚·低79%"})

        main, sub = cells(rows[13470])
        self.assertEqual(main, {"name": "梦叶草", "qty": "台账 397 件", "cost": "8银68铜/件",
                                "target": "10银78铜", "price": "8银98铜"})
        self.assertEqual(sub, {"name": "[补货·抬成本 3%][已盘]", "qty": "实盘 397 · 平",
                               "cost": "占用 34金46银30铜", "target": "自制·高于成本 24%·抬成本",
                               "price": "搜索·刚刚·低17%"})

        main, sub = cells(rows[13471])
        self.assertEqual(main, {"name": "太阳草", "qty": "台账 245 件", "cost": "5银84铜/件",
                                "target": "13银31铜", "price": "5银16铜"})
        self.assertEqual(sub, {"name": "[可降本][可补货][已盘]", "qty": "实盘 245 · 平",
                               "cost": "占用 14金31银56铜", "target": "自制·高于成本 128%·抬成本",
                               "price": "搜索·刚刚·低61%"})

        main, sub = cells(rows[13472])
        self.assertTrue(main["name"].startswith("黑莲花") and main["name"].endswith("…"))
        self.assertTrue(rows[13472].nameTruncated)
        self.assertEqual(rows[13472].nameFull, "黑莲花·非常长的原料名称用于验证五列主表名称列在真实字体下安全截断并可悬停查看完整名称")
        self.assertEqual(sub["name"], "[可补货][待核对]")
        self.assertEqual(main["qty"], "台账 1.2亿 件")
        self.assertEqual(sub["qty"], "实盘 1.2亿 · 差 +1")
        self.assertEqual(main["cost"], "9.9万金/件")
        self.assertEqual(sub["cost"], "占用 1.2亿金")
        self.assertEqual(main["target"], "11.9万金")
        self.assertEqual(sub["target"], "自制·高于成本 20%·抬成本")
        self.assertEqual(main["price"], "9.9万金")
        self.assertEqual(sub["price"], "搜索·刚刚·低17%")

        main, sub = cells(rows[13473])
        self.assertTrue(main["name"].endswith("…"))
        self.assertEqual(sub["name"], "[缺价][待核对][成本未知]")
        self.assertEqual(main["qty"], "台账 0 件")
        self.assertEqual(sub["qty"], "实盘未观测")
        self.assertEqual(main["cost"], "成本未知")
        self.assertEqual(sub["cost"], "占用未知")
        self.assertEqual(main["target"], "—")
        self.assertEqual(sub["target"], "成本未知，无法判断降本")
        self.assertEqual(main["price"], "缺价")
        self.assertEqual(sub["price"], "缺价")

        for item_id, row in rows.items():
            main, sub = cells(row)
            for key in ("qty", "cost", "target", "price"):
                for text in (main[key], sub[key]):
                    self.assertNotIn("…", text, "key numeric cell truncated: %s/%s" % (item_id, key))

        outer = self.rect(self.ns.window)
        self.assert_inventory_table_cells(frame, outer)
        controls = self.controls("inventory")
        rectangles = []
        for name, obj in controls:
            rect = self.rect(obj)
            self.assertGreaterEqual(rect[0], outer[0] - .01, name)
            self.assertGreaterEqual(rect[1], outer[1] - .01, name)
            self.assertLessEqual(rect[2], outer[2] + .01, name)
            self.assertLessEqual(rect[3], outer[3] + .01, name)
            rectangles.append((name, rect))
        collisions = []
        for index, (first_name, first) in enumerate(rectangles):
            for second_name, second in rectangles[index + 1:]:
                if self.overlap(first, second):
                    collisions.append((first_name, second_name))
        self.assertEqual(collisions, [])
        self.assert_complete_static_text("inventory")

        # 悬停被截断的长名称行：显示完整名称（不依赖卡片），未截断行不弹额外提示。
        self.lua.globals().nameTooltipLines = self.lua.table()
        self.lua.execute(r"""
            ns.ShowRowTooltip = function() end
            GameTooltip.AddLine = function(self, text, ...)
                nameTooltipLines[#nameTooltipLines + 1] = text
            end
            local frame = ns.window.inventoryFrame
            for _, row in ipairs(frame.rows) do
                if row.report and row.report.itemID == 13472 then
                    row.GetScript(row, "OnEnter")(row)
                    row.GetScript(row, "OnLeave")(row)
                end
            end
        """)
        lines = list(self.lua.globals().nameTooltipLines.values())
        self.assertIn("黑莲花·非常长的原料名称用于验证五列主表名称列在真实字体下安全截断并可悬停查看完整名称", lines)
        self.lua.globals().nameTooltipLines = self.lua.table()
        self.lua.execute(r"""
            local frame = ns.window.inventoryFrame
            for _, row in ipairs(frame.rows) do
                if row.report and row.report.itemID == 13468 then
                    row.GetScript(row, "OnEnter")(row)
                    row.GetScript(row, "OnLeave")(row)
                end
            end
        """)
        self.assertEqual(list(self.lua.globals().nameTooltipLines.values()), [])

    def test_inventory_drawer_hints_fit_with_real_font_margin(self):
        self.command("备料")
        frame = self.ns.window.inventoryFrame
        expected = {
            "purchase": ("单价/总价二选一；金/g、铜/c", "AH 可留空或填 部落/联盟/中立"),
            "stocktake": ("数量=实盘目标；成本可空=未知", "增减按 FIFO；未知成本不按 0"),
        }
        for kind, hints in expected.items():
            self.assertTrue(self.ns.OpenInventoryDrawer(kind))
            for field, hint in zip((frame.drawerHint, frame.drawerHint2), hints):
                with self.subTest(drawer=kind, hint=hint):
                    self.assertEqual(field.GetText(field), hint)
                    self.assertNotIn("…", field.GetText(field))
                    width = float(field.GetStringWidth(field))
                    self.assertLessEqual(width, 250)
                    self.assertLessEqual(width, float(field._w) - 18)
            self.ns.CloseInventoryDrawer()

    def test_populated_dashboard_has_no_real_font_overlap_or_overflow(self):
        self.lua.execute(r"""
            testNow = 2000000
            difftime = function(a,b) return a-b end
            date = function(fmt, value)
                local day = math.floor(value/86400)+1
                if fmt == "*t" then return {year=1970,month=1,day=day} end
                if fmt == "%Y-%m-%d %H:%M" then return ("1970-01-%02d 12:34"):format(day) end
                if fmt == "%m-%d %H:%M" then return ("01-%02d 12:34"):format(day) end
                return ("01-%02d"):format(day)
            end
            time = function(value)
                if type(value)=="table" then return (value.day-1)*86400 end
                return testNow
            end
            local start = time({year=1970,month=1,day=24,hour=0,min=0,sec=0})
            salesFixture = {
                {time=start,itemID=1,quantity=4,gross=1500,fee=100,net=1400,knownCOGS=650,
                 unknownQuantity=0,knownProfit=750,profit=750,costComplete=true},
                {time=start-86400,itemID=2,quantity=2,gross=500,fee=50,net=450,knownCOGS=150,
                 unknownQuantity=1,knownProfit=300,profit=nil,costComplete=false},
                {time=start-2*86400,itemID=3,quantity=1,gross=100,fee=10,net=90,knownCOGS=140,
                 unknownQuantity=0,knownProfit=-50,profit=-50,costComplete=true},
            }
            local function summary(period) return ns.Business.SummarizeSales(salesFixture,period,testNow) end
            businessFixture = {generatedAt=testNow,today=summary("today"),week=summary("week"),all=summary("all"),
                sales=salesFixture,skus={
                    {itemID=1,name="很长但会正常截断的完整物品名称",quantity=4,net=1400,knownCOGS=650,knownProfit=750,profit=750,costComplete=true},
                    {itemID=2,name="未知成本物品",quantity=2,net=450,knownCOGS=150,knownProfit=300,profit=nil,costComplete=false},
                    {itemID=3,name="亏损物品",quantity=1,net=90,knownCOGS=140,knownProfit=-50,profit=-50,costComplete=true},
                },inventory={
                    {lotID=1,itemID=1,name="旧批次",remaining=2,ageDays=30,knownCost=800,dailySold=nil,turnoverDays=nil,stale=true},
                    {lotID=2,itemID=2,name="新批次",remaining=3,ageDays=7,knownCost=400,dailySold=1,turnoverDays=3,stale=false},
                },staleDays=30}
            inventoryFixture = {items={}}
            ns.GetBusinessReadOnlyReport = function() return businessFixture end
            ns.GetBusinessReport = function() return businessFixture end
            ns.GetInventoryReadOnlyReport = function() return inventoryFixture end
        """)
        for command, mode in (("今日", "today"), ("复盘", "review"), ("销售", "business"), ("生产", "produce")):
            with self.subTest(stage=mode):
                self.command(command)
                outer = self.rect(self.ns.window)
                controls = self.controls(mode)
                rectangles = []
                for name, obj in controls:
                    rect = self.rect(obj)
                    self.assertGreaterEqual(rect[0], outer[0] - .01, name)
                    self.assertGreaterEqual(rect[1], outer[1] - .01, name)
                    self.assertLessEqual(rect[2], outer[2] + .01, name)
                    self.assertLessEqual(rect[3], outer[3] + .01, name)
                    rectangles.append((name, rect))
                collisions = []
                for index, (first_name, first) in enumerate(rectangles):
                    for second_name, second in rectangles[index + 1:]:
                        if self.overlap(first, second):
                            collisions.append((first_name, second_name))
                self.assertEqual(collisions, [])
                if mode == "review":
                    frame = self.ns.window.reviewFrame
                    daily = frame.daily
                    for swatch, labels in ((daily.legendNet,
                                            (daily.legendNetText, daily.title, daily.subtitle)),
                                           (daily.legendProfit,
                                            (daily.legendProfitText, daily.title, daily.subtitle))):
                        self.assertTrue(self.effectively_visible(swatch), "daily legend swatch must be visible")
                        swatch_rect = self.rect(swatch)
                        self.assertGreaterEqual(swatch_rect[0], outer[0])
                        self.assertLessEqual(swatch_rect[2], outer[2])
                        for label in labels:
                            label_rect = self.rect(label)
                            self.assertFalse(self.overlap(swatch_rect, label_rect),
                                             "daily legend swatch must not cover title or legend text")
                        label_rect = self.rect(labels[0])
                        self.assertGreaterEqual(label_rect[0] - swatch_rect[2], 2)
                    frame.composition.Render(frame.composition, self.lua.table(
                        count=1, gross=1000, knownProfit=400,
                        segments=self.lua.table(
                            self.lua.table(label="成本", value=500, pct=50),
                            self.lua.table(label="费用", value=100, pct=10),
                            self.lua.table(label="已知利润", value=400, pct=40))))
                    for slot in self.values(frame.composition.segments):
                        self.assertTrue(self.effectively_visible(slot.swatch),
                                        "composition swatch must be visible for every segment")
                        swatch_rect, label_rect = self.rect(slot.swatch), self.rect(slot.label)
                        self.assertFalse(self.overlap(swatch_rect, label_rect),
                                         "composition swatch must not cover its label")
                        self.assertGreaterEqual(swatch_rect[0], outer[0])
                        self.assertLessEqual(swatch_rect[2], outer[2])
                        self.assertGreaterEqual(label_rect[0] - swatch_rect[2], 2)
                    for metric in self.values(frame.kpis):
                        for field in (metric.value, metric.sub):
                            self.assertNotIn("…", field.GetText(field), "KPI key values must not be truncated: " + field.GetText(field))
                    self.assertNotIn("…", frame.conclusion.title.GetText(frame.conclusion.title))
                elif mode == "today":
                    frame = self.ns.window.todayFrame
                    for metric in self.values(frame.kpis):
                        for field in (metric.value, metric.sub):
                            self.assertNotIn("…", field.GetText(field), "KPI key values must not be truncated: " + field.GetText(field))

    def install_production_geometry_fixture(self):
        self.command("生产")
        self.lua.execute(r"""
            testNow = 2000000
            date = function(fmt, value)
                local day = math.floor(value/86400)+1
                if fmt == "*t" then return {year=1970,month=1,day=day,hour=0,min=0,sec=0} end
                if fmt == "%m-%d %H:%M" then return ("01-%02d 12:34"):format(day) end
                return ("01-%02d"):format(day)
            end
            time = function(value)
                if type(value) == "table" then return (value.day-1)*86400 end
                return testNow
            end
            local lots, entries = {}, {}
            for index = 1, 65 do
                local complete = index % 9 ~= 0
                local remaining = index % 3
                local at = testNow - (index % 14) * 86400
                lots[index] = {id=index,itemID=200,quantity=2,remaining=remaining,time=at,source="crafted",
                    unitCost=complete and 100 or nil,totalCost=complete and 200 or nil,
                    remainingCost=complete and remaining*100 or nil,
                    evidence={type="craft_result",recipeID=500,operationID=index,costComplete=complete,
                        knownConsumedCost=complete and 200 or 50,isCrit=index%14==0,multicraft=index%14==0 and 1 or 0}}
                entries[index] = {id=index,type="craft_consume",itemID=13468+((index+4)%6),quantity=2,
                    knownCost=complete and 200 or 50,costComplete=complete,time=at,craftOperationID=index,
                    evidence={recipeID=500,operationID=index,outputItemID=200,outputQuantity=2}}
            end
            local char = ns.PeekInventoryChar()
            char.lots, char.entries = lots, entries
            ns.PeekInventoryChar = function() return char end
        """)
        self.ns.Render(True)

    def test_production_labels_kpis_charts_rows_and_footnote_fit_real_font(self):
        self.install_production_geometry_fixture()
        frame = self.ns.window.produceFrame
        outer = self.rect(self.ns.window)
        self.assertIsNone(frame.conclusion, "0.24.0 production page has no conclusion bar")
        self.assertIsNone(frame.kpis, "0.24.0 production page has no KPI cards")
        self.assertIsNone(frame.daily, "daily cost chart moved to 复盘 · 生产")
        self.assertIsNone(frame.mix, "material Top5 chart moved to 复盘 · 生产")
        self.assertSelfSummaryFit(self.ns.window)
        for text in (frame.note, frame.status, self.ns.window.pageSummary):
            with self.subTest(text=text.GetText(text)):
                self.assertNotIn("…", text.GetText(text))
                limit = float(text._w) - 2 if not self.same(text, self.ns.window.pageSummary) else float(text._w) + .01
                self.assertLessEqual(float(text.GetStringWidth(text)), limit)
        for header in self.values(frame.headers):
            for _ in range(2 if header.spec.sortable else 1):
                if header.spec.sortable:
                    header.GetScript(header, "OnClick")(header)
                text = header.fs.GetText(header.fs)
                with self.subTest(header=text):
                    self.assertNotIn("…", text)
                    self.assertLessEqual(float(header.fs.GetStringWidth(header.fs)), float(header.fs._w) - 2)
        visible = 0
        for row in self.values(frame.rows):
            if not row.IsShown(row):
                continue
            visible += 1
            rectangles = []
            for key, text in row.fs.items():
                with self.subTest(column=key, text=text.GetText(text)):
                    self.assertNotIn("…", text.GetText(text))
                    self.assertLessEqual(float(text.GetStringWidth(text)), float(text._w) - 2)
                    rect = self.rect(text)
                    self.assertGreaterEqual(rect[0], outer[0])
                    self.assertLessEqual(rect[2], outer[2])
                    rectangles.append(rect)
            for index, first in enumerate(rectangles):
                for second in rectangles[index+1:]:
                    self.assertFalse(self.overlap(first, second), "production cells must not overlap")
        self.assertEqual(visible, 12, "production page renders 12 rows in 1010x546")
        frame.sortReset.GetScript(frame.sortReset, "OnClick")(frame.sortReset)
        self.assertEqual(frame.rows[1].fs["status"].GetText(frame.rows[1].fs["status"]), "完整 · 暴击 · 额外")
        self.assertEqual(frame.pageText.GetText(frame.pageText), "1/6")

    def test_production_four_digit_chips_and_render_use_fixed_controls(self):
        self.install_production_geometry_fixture()
        frame = self.ns.window.produceFrame
        self.lua.execute(r"""
            local original = ns.Business.ProductionView
            ns.Business.ProductionView = function(report, state)
                local model = original(report, state)
                model.counts = {all=9999,recent=9999,incomplete=9999,instock=9999}
                return model
            end
        """)
        expected = {"all": "全部", "recent": "近7日", "incomplete": "未完整", "instock": "在库"}
        before = tuple(len(self.values(self.lua.globals()[name])) for name in ("uiObjects", "uiFontStrings", "uiTextures"))
        for active, title in expected.items():
            chip = frame.chips[active]
            chip.GetScript(chip, "OnClick")(chip)
            for key, label in expected.items():
                button = frame.chips[key]
                text = button.GetFontString(button)
                value = text.GetText(text)
                wanted = "%s 9999%s" % (label, " ●" if key == active else "")
                with self.subTest(active=active, chip=key, text=value):
                    self.assertEqual(value, wanted)
                    self.assertNotIn("…", value)
                    self.assertLessEqual(float(text.GetStringWidth(text)), float(frame.chips[key].fitWidth) - 2)
        frame.sortReset.GetScript(frame.sortReset, "OnClick")(frame.sortReset)
        for _ in range(4):
            self.ns.Render(True)
        after = tuple(len(self.values(self.lua.globals()[name])) for name in ("uiObjects", "uiFontStrings", "uiTextures"))
        self.assertEqual(after, before, "Render must only mutate preallocated row controls")
        self.assertIsNone(frame.daily)
        self.assertIsNone(frame.mix)

    def test_production_hover_card_real_font_fields_stay_inside_their_slots(self):
        self.install_production_geometry_fixture()
        frame = self.ns.window.produceFrame
        row = frame.rows[1]
        self.lua.globals().targetProductionRow = row
        self.lua.execute(r"""
            -- Issue #62 实机形态的最大文本：金额 + 占比，含长名称与多位数量。
            targetProductionRow.productionRun = {
                id=308, itemID=200, name="自由行动药剂", quality=2, costComplete=true,
                knownCost=23500, unitCost=23500, remaining=1, quantity=1, remainingCost=23500,
                materialsMatched=5, materialsMissing=false, materialsKnownComplete=true,
                materialsMismatch=false, time=testNow-60, recipeID=500,
                materialRows = {
                    {name="黑口鱼油", quantity=2, knownCost=1180, sharePct=58.1, costComplete=true},
                    {name="荆棘藻", quantity=1, knownCost=155, sharePct=11.3, costComplete=true},
                    {name="铅瓶", quantity=1, knownCost=40, sharePct=2.9, costComplete=true},
                    {name="强效巨魔药水", quantity=12, knownCost=23500, sharePct=100.0, costComplete=true},
                    {name="魔化皮革", quantity=9, knownCost=99900, sharePct=9.9, costComplete=true},
                },
            }
        """)
        row.GetScript(row, "OnEnter")(row)
        card = self.ns.card
        self.assertEqual(card._w, 480)
        self.assertNotIn("…", card.title.GetText(card.title))
        self.assertNotIn("…", card.badges.GetText(card.badges))
        objects = [card.title, card.foot]
        objects += [card.texts[index].fs for index in range(1, int(card._ti)+1)]
        for text in objects:
            if text._w and text.IsShown(text):
                self.assertLessEqual(float(text.GetStringWidth(text)), float(text._w) + .01,
                                     text.GetText(text))
        card_rect = self.rect(card)
        labels, values = [], []
        self.assertGreaterEqual(int(card._bi), 5)
        for index in range(1, int(card._bi)+1):
            b = card.bars[index]
            lbl = b.lbl.GetText(b.lbl)
            val = b.val.GetText(b.val)
            labels.append(lbl)
            values.append(val)
            with self.subTest(bar=index, label=lbl, value=val):
                self.assertNotIn("…", lbl)
                self.assertNotIn("…", val)
                self.assertEqual(b.lbl._w, 150)
                self.assertEqual(b.val._w, 118)
                self.assertEqual(b.track._w, 172)
                self.assertLessEqual(float(b.lbl.GetStringWidth(b.lbl)), float(b.lbl._w) + .01)
                self.assertLessEqual(float(b.val.GetStringWidth(b.val)), float(b.val._w) + .01)
                lbl_rect, track_rect, val_rect = self.rect(b.lbl), self.rect(b.track), self.rect(b.val)
                for rect in (lbl_rect, track_rect, val_rect):
                    self.assertGreaterEqual(rect[0], card_rect[0] - .01)
                    self.assertGreaterEqual(rect[1], card_rect[1] - .01)
                    self.assertLessEqual(rect[2], card_rect[2] + .01)
                    self.assertLessEqual(rect[3], card_rect[3] + .01)
                self.assertGreaterEqual(track_rect[0], lbl_rect[2] - .01)
                self.assertLessEqual(track_rect[2], val_rect[0] - 7.99)
        self.assertIn("黑口鱼油 ×2", labels)
        self.assertIn("强效巨魔药水 ×12", labels)
        self.assertIn("11银80铜 · 58.1%", values)
        self.assertIn("1银55铜 · 11.3%", values)
        self.assertIn("2金35银 · 100.0%", values)
        self.assertIn("9金99银 · 9.9%", values)
        self.assertNotIn("黑莲花", "".join(labels))
        self.assertIn("制作完成自动归档", card.foot.GetText(card.foot))
        row.GetScript(row, "OnLeave")(row)
        self.assertFalse(card.IsShown(card))

    def test_open_sales_drawer_has_no_real_font_overlap_or_overflow(self):
        self.command("销售")
        frame = self.ns.window.businessFrame
        frame.openSaleButton.GetScript(frame.openSaleButton, "OnClick")(frame.openSaleButton)
        outer = self.rect(self.ns.window)
        controls = self.controls("business")
        self.assertTrue(any(name == "businessDrawerChild" for name, _ in controls))
        rectangles = []
        for name, obj in controls:
            rect = self.rect(obj)
            self.assertGreaterEqual(rect[0], outer[0] - .01, name)
            self.assertGreaterEqual(rect[1], outer[1] - .01, name)
            self.assertLessEqual(rect[2], outer[2] + .01, name)
            self.assertLessEqual(rect[3], outer[3] + .01, name)
            rectangles.append((name, rect))
        collisions = []
        for index, (first_name, first) in enumerate(rectangles):
            for second_name, second in rectangles[index + 1:]:
                if self.overlap(first, second):
                    collisions.append((first_name, second_name))
        self.assertEqual(collisions, [])
        for obj in self.values(self.lua.globals().uiFontStrings):
            if self.same(obj._parent, frame.saleDrawer) and not self.same(obj, frame.drawerStatus):
                self.assertNotIn("…", obj.GetText(obj))


if __name__ == "__main__":
    unittest.main()
