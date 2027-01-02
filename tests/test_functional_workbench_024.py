import io
import os
import re
import unittest

try:
    from lupa import LuaRuntime
except ImportError:
    LuaRuntime = None

from test_workflow_real_geometry import RealFontWorkflowGeometryTests

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
ADDON = os.path.join(ROOT, "AddOns", "WuxianCraft")


@unittest.skipIf(LuaRuntime is None, "install lupa to execute Lua")
class FunctionalWorkbench024Tests(unittest.TestCase):
    setUp = RealFontWorkflowGeometryTests.setUp
    command = RealFontWorkflowGeometryTests.command
    same = RealFontWorkflowGeometryTests.same
    values = staticmethod(RealFontWorkflowGeometryTests.values)
    rect = RealFontWorkflowGeometryTests.rect
    overlap = staticmethod(RealFontWorkflowGeometryTests.overlap)
    effectively_visible = RealFontWorkflowGeometryTests.effectively_visible
    in_dashboard = RealFontWorkflowGeometryTests.in_dashboard
    controls = RealFontWorkflowGeometryTests.controls
    assert_complete_static_text = RealFontWorkflowGeometryTests.assert_complete_static_text
    assertSelfSummaryFit = RealFontWorkflowGeometryTests.assertSelfSummaryFit
    install_production_geometry_fixture = RealFontWorkflowGeometryTests.install_production_geometry_fixture

    @staticmethod
    def text(obj):
        value = obj.GetText(obj) if obj is not None else ""
        return value.decode("utf-8") if isinstance(value, bytes) else value

    def click(self, button):
        button.GetScript(button, "OnClick")(button)

    def enter(self, frame):
        frame.GetScript(frame, "OnEnter")(frame)

    def leave(self, frame):
        frame.GetScript(frame, "OnLeave")(frame)

    def install_clock_and_reports(self, sales=None, inventory=None):
        sales = sales or []
        self.lua.globals().salesFixture = self.lua.table(*sales)
        self.lua.execute(r"""
            prints = {}
            tooltipLines = {}
            tooltipShown = false
            ahSearchCalls = {}
            recipeCalls = {}
            prodCalls, busCalls, invCalls, chainCalls = 0, 0, 0, 0
            testNow = 2000000
            difftime = function(a, b) return a - b end
            date = function(fmt, value)
                if fmt == "*t" then
                    return {year=1970, month=1, day=math.floor(value / 86400) + 1, hour=0, min=0, sec=0}
                end
                if fmt == "%Y-%m-%d %H:%M" then return ("1970-01-%02d 12:34"):format(math.floor(value / 86400) + 1) end
                if fmt == "%m-%d %H:%M" then return ("01-%02d 12:34"):format(math.floor(value / 86400) + 1) end
                return ("01-%02d"):format(math.floor(value / 86400) + 1)
            end
            time = function(value)
                if type(value) == "table" then return (value.day - 1) * 86400 end
                return testNow
            end
            GameTooltip = {
                SetOwner = function() end,
                AddLine = function(_, text) tooltipLines[#tooltipLines + 1] = tostring(text) end,
                Show = function() tooltipShown = true end,
                Hide = function() tooltipShown = false end,
            }
        """)
        self.lua.execute(r"""
            local function summary(period)
                return ns.Business.SummarizeSales(salesFixture, period, testNow)
            end
            businessFixture = {
                version=1, generatedAt=testNow, today=summary("today"), week=summary("week"), all=summary("all"),
                sales=salesFixture, saleOut={}, skus=ns.Business.SKUReport(salesFixture),
                inventory={}, staleDays=30, depositIncluded=false, readOnly=true,
            }
            ns.GetBusinessReadOnlyReport = function() return businessFixture end
            ns.GetBusinessReport = function() return businessFixture end
        """)
        if inventory is None:
            inventory = []
        self.lua.globals().inventoryFixture = self.lua.table(items=self.lua.table(*inventory))
        self.lua.execute(r"""
            local originalInventoryReport = ns.GetInventoryReadOnlyReport
            ns.GetInventoryReadOnlyReport = function(options) return inventoryFixture end
        """)

    def install_spies(self):
        self.lua.execute(r"""
            searchFixture = nil
            recipeFixture = nil
            ahSearchCalls, recipeCalls = {}, {}
            local originalSearch = ns.SearchInAH
            ns.SearchInAH = function(name)
                ahSearchCalls[#ahSearchCalls + 1] = tostring(name)
                if searchFixture then return searchFixture(name) end
                return originalSearch(name)
            end
            C_TradeSkillUI = {
                OpenRecipe = function(sp) recipeCalls[#recipeCalls + 1] = tostring(sp); return recipeOpenResult end,
                OpenTradeSkill = function(sk) recipeCalls[#recipeCalls + 1] = "trade:" .. tostring(sk); return recipeTradeResult end,
                GetRecipeInfo = function(sp) return { recipeID = sp } end,
            }
            recipeOpenResult, recipeTradeResult = true, true
            ProfessionsFrame = nil
            AuctionHouseFrame = nil
        """)
        # Search/recipe calls occur through file-local wrappers; spy at the protected APIs.
        self.lua.execute(r"""
            protectedCalls = {}
            local f = {
                IsShown = function() return true end,
                SetSearchText = function(_, text) ahSearchCalls[#ahSearchCalls + 1] = tostring(text) end,
                GetDisplayMode = function() return 1 end,
                SetDisplayMode = function() end,
            }
            AuctionHouseFrame = f
            protectedCalls[#protectedCalls + 1] = "frame-installed"
        """)

    def assert_window_geometry(self, mode, allow_overlay=False):
        outer = self.rect(self.ns.window)
        self.assertEqual((outer[2] - outer[0], outer[3] - outer[1]), (1010, 546))
        controls = self.controls(mode)
        rectangles = []
        for name, obj in controls:
            rect = self.rect(obj)
            self.assertGreaterEqual(rect[0], outer[0] - .01, name)
            self.assertGreaterEqual(rect[1], outer[1] - .01, name)
            self.assertLessEqual(rect[2], outer[2] + .01, name)
            self.assertLessEqual(rect[3], outer[3] + .01, name)
            if obj._kind == "FontString" and obj._w:
                self.assertLessEqual(float(obj.GetStringWidth(obj)), float(obj._w) + .01, name + ": " + self.text(obj))
            rectangles.append((name, rect))
        collisions = []
        for index, (first_name, first) in enumerate(rectangles):
            for second_name, second in rectangles[index + 1:]:
                if allow_overlay:
                    first_overlay = "DrawerChild" in first_name or "MenuChild" in first_name
                    second_overlay = "DrawerChild" in second_name or "MenuChild" in second_name
                    if first_overlay != second_overlay:
                        continue
                if self.overlap(first, second):
                    collisions.append((first_name, second_name))
        self.assertEqual(collisions, [])

    def test_shell_header_summary_tooltips_and_ah_fallback_hint(self):
        self.install_clock_and_reports()
        expected = {
            "今日": ("today", False),
            "制造": ("craft", True),
            "商人": ("vendor", True),
            "备料": ("inventory", True),
            "生产": ("produce", True),
            "销售": ("business", True),
            "复盘": ("review", False),
        }
        for command, (mode, has_summary) in expected.items():
            with self.subTest(mode=mode):
                self.command(command)
                w = self.ns.window
                self.assertIsNone(w.workflowStatus, "0.24.0 unified shell removes global status bar")
                sub = self.text(w.sub)
                self.assertTrue(sub)
                self.assertNotIn("查看：", sub)
                if mode in ("craft", "vendor"):
                    self.assertEqual(w.pickTabs["craft"].GetText(w.pickTabs["craft"]), "制造配方")
                    self.assertEqual(w.pickTabs["vendor"].GetText(w.pickTabs["vendor"]), "商人套利")
                self.assertEqual(bool(w.pageSummary.IsShown(w.pageSummary)), has_summary, mode)
                if has_summary:
                    self.assertSelfSummaryFit(w)
                    tip = w.pageSummaryTip
                    self.assertIsNotNone(tip)
                    self.assertTrue(tip.title)
                    self.assertGreaterEqual(len(list(tip.lines.values())), 1)
                    self.lua.execute("tooltipLines = {}; tooltipShown = false")
                    self.enter(w.pageSummaryHit)
                    self.assertTrue(self.lua.globals().tooltipShown)
                    lines = self.lua.eval("tooltipLines")
                    self.assertGreaterEqual(len(list(lines.values())), 2)
                    self.leave(w.pageSummaryHit)
                    self.assertFalse(self.lua.globals().tooltipShown)
                # AH selector remains a three-button switch with identity/location tooltips.
                for ah in ("horde", "alliance", "neutral"):
                    self.assertIsNotNone(w.ahButtons[ah])
                    self.lua.execute("tooltipLines = {}; tooltipShown = false")
                    self.enter(w.ahButtons[ah])
                    self.assertTrue(self.lua.globals().tooltipShown)
                    joined = "\n".join(str(x) for x in self.values(self.lua.eval("tooltipLines")))
                    self.assertIn("查看", joined)
                    self.assertIn("当前识别", joined)
                    self.leave(w.ahButtons[ah])

        # Compact AH anomaly hint: only visible for fallback/unknown identification.
        self.lua.execute(r"""
            ns.auctionHouse = { ah = "alliance", source = "fallback", detail = "Alliance" }
            ns.RenderAHSelector()
        """)
        hint = self.ns.window.ahHint
        self.assertTrue(hint.IsShown(hint))
        hint_text = self.text(hint)
        self.assertIn("位置未知", hint_text)
        self.assertIn("回退联盟", hint_text)
        self.assertNotIn("…", hint_text)
        self.lua.execute(r"""
            ns.auctionHouse = { source = "unknown" }
            ns.RenderAHSelector()
        """)
        self.assertTrue(hint.IsShown(hint))
        self.assertIn("拍卖行未识别", self.text(hint))
        self.lua.execute(r"""
            ns.auctionHouse = { ah = "horde", source = "zone", detail = "奥格瑞玛" }
            ns.RenderAHSelector()
        """)
        self.assertFalse(hint.IsShown(hint))
        self.assertEqual(self.text(hint), "")

    def test_pick_craft_table_selection_and_action_bar_never_auto_calls(self):
        self.install_clock_and_reports()
        self.command("制造")
        w = self.ns.window
        expected_headers = ["物品", "成本", "售价", "利润", "利润率", "在售", "活跃", "保守日利"]
        keys = ["name", "cost", "price", "profit", "roi", "qty", "active", "consDaily"]
        headers = []
        for key in keys:
            text = re.sub(r"\s*[↑↓]$", "", self.text(w.headers[key].fs))
            headers.append(text)
            self.assertTrue(w.headers[key].IsShown(w.headers[key]))
            self.assertIsNotNone(w.headers[key].GetScript(w.headers[key], "OnClick"))
        self.assertEqual(headers, expected_headers)
        self.assertIsNone(w.srcHeader)
        row = next(r for r in self.values(w.rows) if r.eval and r.eval.r and r.eval.r.name == "成品甲")
        self.assertTrue(row.IsShown(row))
        for key in keys:
            self.assertTrue(row.fs[key].IsShown(row.fs[key]), key)
        self.assertFalse(row.fs.trend.IsShown(row.fs.trend), "trend moved to hover card")
        self.assertIsNone(row.fs.src, "source column removed from craft table")

        self.install_spies()
        self.lua.execute("prints = {} ; tooltipLines = {}")
        self.click(row)
        self.assertTrue(row.selected)
        self.assertTrue(row.selBg.IsShown(row.selBg))
        self.assertEqual(self.ns.pickSelection.craft, row.pickKey)
        self.assertTrue(w.pickActionBar.IsShown(w.pickActionBar))
        self.assertTrue(w.pickSearchButton.IsShown(w.pickSearchButton))
        self.assertTrue(w.pickRecipeButton.IsShown(w.pickRecipeButton))
        self.assertIn("已选：", self.text(w.pickSelectionLabel))
        self.assertEqual(list(self.lua.eval("ahSearchCalls").values()), [], "row click only selects")
        self.assertEqual(list(self.lua.eval("recipeCalls").values()), [], "row click never opens recipe")
        self.assertEqual(list(self.lua.eval("prints").values()), [])
        # Hovering the clipped selection label reveals the full name.
        self.enter(w.pickActionBar.labelHit)
        self.assertTrue(self.lua.globals().tooltipShown)
        self.leave(w.pickActionBar.labelHit)

        self.click(row)
        self.assertFalse(row.selected)
        self.assertFalse(w.pickActionBar.IsShown(w.pickActionBar))
        self.assertTrue(self.ns.pickSelection.craft is None)

        self.click(row)
        # Search button is a real click entry point; AH must still be open externally.
        self.click(w.pickSearchButton)
        self.assertEqual(list(self.lua.eval("ahSearchCalls").values()), ["成品甲"])
        self.assertEqual(list(self.lua.eval("recipeCalls").values()), [])
        # Recipe button is the only path to OpenRecipe/OpenTradeSkill.
        row.eval.r.sp = 321
        row.eval.known = True
        self.click(w.pickRecipeButton)
        calls = list(self.lua.eval("recipeCalls").values())
        self.assertEqual(calls, ["321"])

        # Clicking a header, a filter, a paging button, another mode, or closing clears selection.
        self.click(w.headers["profit"])
        self.assertIsNone(self.ns.pickSelection.craft)
        self.assertFalse(w.pickActionBar.IsShown(w.pickActionBar))
        row = next(r for r in self.values(w.rows) if r.eval and r.eval.r and r.eval.r.name == "成品甲")
        self.click(row)
        self.click(w.filter)
        self.assertIsNone(self.ns.pickSelection.craft)
        row = next(r for r in self.values(w.rows) if r.eval and r.eval.r and r.eval.r.name == "成品甲")
        self.click(row)
        self.ns.view.page = 2
        self.click(w.prev)
        self.assertIsNone(self.ns.pickSelection.craft)
        self.assertFalse(w.pickActionBar.IsShown(w.pickActionBar))
        row = next(r for r in self.values(w.rows) if r.eval and r.eval.r and r.eval.r.name == "成品甲")
        self.click(row)
        self.command("备料")
        self.assertIsNone(self.ns.pickSelection.craft)

    def test_pick_vendor_selection_bar_search_and_card_evidence(self):
        self.install_clock_and_reports()
        self.lua.execute(r"""
            WuxianCraftData.vendors = {
                { item = 13468, name = "黑莲花", q = 4, stack = 20, sell = 999999999, original = 3999999999 },
            }
            ns.vendorRevision = (ns.vendorRevision or 0) + 1
        """)
        self.command("商人")
        w = self.ns.window
        expected_headers = ["物品(估/实·限)", "折后/原价", "最低/贴边", "单件净利", "ROI",
                            "保本/安全垫%", "保守日销/在售", "保守日利", "批量风险"]
        headers = [self.text(w.vendorHeaders[key].fs) for key in
                   ("name", "cost", "price", "profit", "roi", "padding", "units", "consDaily", "batch")]
        self.assertEqual(headers, expected_headers)
        row = next(r for r in self.values(w.rows) if r.eval and r.vendor)
        self.assertIsNotNone(row)
        self.install_spies()
        self.lua.execute("prints = {}")
        self.click(row)
        self.assertTrue(row.selected)
        self.assertTrue(w.pickActionBar.IsShown(w.pickActionBar))
        self.assertTrue(w.pickSearchButton.IsShown(w.pickSearchButton))
        self.assertFalse(w.pickRecipeButton.IsShown(w.pickRecipeButton))
        self.assertEqual(list(self.lua.eval("ahSearchCalls").values()), [])
        self.assertEqual(list(self.lua.eval("recipeCalls").values()), [])
        self.click(w.pickSearchButton)
        self.assertEqual(list(self.lua.eval("ahSearchCalls").values()), ["黑莲花"])
        # Vendor filter checkbox also clears selection and re-renders without protected calls.
        self.click(w.vendorFilters["onlyDoable"])
        self.assertIsNone(self.ns.pickSelection.vendor)
        # Hover card shows full vendor fields plus trend/history without ellipsis on key values.
        row = next(r for r in self.values(w.rows) if r.eval and r.vendor)
        self.lua.execute("tooltipLines = {}")
        self.enter(row)
        self.assertTrue(self.ns.card.IsShown(self.ns.card))
        card_texts = []
        for index in range(1, int(self.ns.card._ti) + 1):
            obj = self.ns.card.texts[index].fs
            card_texts.append(self.text(obj))
            if obj._w:
                self.assertLessEqual(float(obj.GetStringWidth(obj)), float(obj._w) + .01, self.text(obj))
        joined = "\n".join(card_texts)
        self.assertIn("趋势 / 历史", joined)
        self.assertIn("风险说明", joined)
        self.leave(row)
        self.assertFalse(self.ns.card.IsShown(self.ns.card))

    def test_pick_action_bar_failure_modes_and_recipe_guards(self):
        self.install_clock_and_reports()
        self.command("制造")
        w = self.ns.window
        self.install_spies()
        self.lua.execute(r"""
            function pickCraftRow()
                for _, r in ipairs(ns.window.rows) do
                    if r.eval and r.eval.r and r.eval.r.name == "成品甲" then return r end
                end
            end
            function runSearch()
                ns.window.pickSearchButton:GetScript("OnClick")()
            end
            function runRecipe()
                ns.window.pickRecipeButton:GetScript("OnClick")()
            end
            function printsText() return table.concat(prints, "\n") end
            function clearPrints() prints = {} end
            function setClosedAH()
                AuctionHouseFrame = { IsShown = function() return false end }
            end
            function setOpenAuctionator()
                AuctionHouseFrame = { IsShown = function() return true end }
                Auctionator = { API = { v1 = { MultiSearchExact = function(_, payload)
                    ahSearchCalls[#ahSearchCalls + 1] = payload[1]
                    return true
                end } } }
            end
        """)
        row = self.lua.eval("pickCraftRow()")
        self.click(row)
        # Closed AH -> clear tip, no search recorded.
        self.lua.execute("clearPrints(); setClosedAH(); runSearch()")
        self.assertIn("拍卖行没打开", self.lua.eval("printsText()"))
        self.assertEqual(list(self.lua.eval("ahSearchCalls").values()), [])
        # Open AH -> exact name search through Auctionator, only on button click.
        self.lua.execute("clearPrints(); setOpenAuctionator(); runSearch()")
        self.assertEqual(list(self.lua.eval("ahSearchCalls").values()), ["成品甲"])
        self.assertNotIn("没打开", self.lua.eval("printsText()"))
        # sp<=0.
        self.lua.execute("clearPrints(); row = pickCraftRow(); row.eval.r.sp = 0; runRecipe()")
        self.assertIn("没有配方 ID", self.lua.eval("printsText()"))
        calls = list(self.lua.eval("recipeCalls").values())
        self.assertEqual(calls, [])
        # not learned from eval.known.
        self.lua.execute("clearPrints(); row = pickCraftRow(); row.eval.r.sp = 321; row.eval.known = false; runRecipe()")
        self.assertIn("还没学会", self.lua.eval("printsText()"))
        self.assertEqual(list(self.lua.eval("recipeCalls").values()), [])
        # IsPlayerSpell false still guards inside OpenCraftRecipe.
        self.lua.execute(r"""
            clearPrints()
            row = pickCraftRow(); row.eval.r.sp = 321; row.eval.known = true
            IsPlayerSpell = function() return false end
            runRecipe()
        """)
        self.assertIn("还没学会", self.lua.eval("printsText()"))
        self.assertEqual(list(self.lua.eval("recipeCalls").values()), [])
        # Open failure.
        self.lua.execute(r"""
            clearPrints()
            IsPlayerSpell = function() return true end
            recipeOpenResult, recipeTradeResult = false, nil
            C_TradeSkillUI.OpenTradeSkill = nil
            runRecipe()
        """)
        self.assertIn("打开制作面板失败", self.lua.eval("printsText()"))
        self.assertEqual(list(self.lua.eval("recipeCalls").values()), ["321"])
        # Success records a real OpenRecipe call; no row hover/selection triggers it.
        self.lua.execute(r"""
            clearPrints()
            recipeCalls = {}
            recipeOpenResult = true
            runRecipe()
        """)
        self.assertEqual(list(self.lua.eval("recipeCalls").values()), ["321"])
        # Unresolved item name never searches or opens recipe.
        self.lua.execute(r"""
            clearPrints()
            ahSearchCalls = {}
            row = pickCraftRow(); row.eval.r.item = 99999; row.eval.r.name = "物品 #99999"
            runSearch()
            runRecipe()
        """)
        self.assertIn("物品名称尚未解析", self.lua.eval("printsText()"))
        self.assertEqual(list(self.lua.eval("ahSearchCalls").values()), [])

    def test_sales_compact_table_hover_full_fields_and_drawer_click(self):
        start = 0
        long_name = "非常非常长的成交物品名称用于验证表格省略号与悬停卡完整显示不会丢失"
        long_note = "这是一段很长的成交备注用于验证悬停卡与详情完整保留全部文字而不截断"
        self.lua.execute("WuxianCraftData.items[200].name = %r" % long_name)
        sales = [
            self.lua.table(time=start, itemID=200, quantity=123456789, gross=123456789012345,
                fee=1234567890123, net=123456788780000, knownCOGS=99999999999999,
                unknownQuantity=0, knownProfit=23456788878001, profit=23456788878001,
                costComplete=True, operationID="OP-LONG-1234567890", note=long_note,
                feeSource="tsm_inferred", feeRate=0.05, source="tsm", ah="horde",
                ahInferred=True, tsmUnitNet=1000),
            self.lua.table(time=start - 86400, itemID=13468, quantity=4, gross=500, fee=25, net=475,
                knownCOGS=120, unknownQuantity=2, knownProfit=355, profit=None,
                costComplete=False, operationID="OP-UNKNOWN-2", note="未知成本两件",
                feeSource="estimated_rate", feeRate=0.05, source="manual", ah="alliance"),
        ]
        self.install_clock_and_reports(sales)
        self.command("销售")
        frame = self.ns.window.businessFrame
        self.assertIsNone(frame.daily)
        self.assertIsNone(frame.summary)
        self.assertIsNone(frame.goal)
        expected_titles = ["时间", "物品", "数量", "净回款", "已匹配成本", "实现利润", "成本覆盖", "AH", "来源"]
        headers = [self.text(frame.headers[key]) for key in
                   ("time", "name", "quantity", "net", "cogs", "profit", "coverage", "ah", "source")]
        self.assertEqual(headers, expected_titles)
        self.assertFalse(any(obj.IsShown(obj) for obj in self.values(self.ns.window.businessInputs)))
        rows = [r for r in self.values(frame.rows) if r.IsShown(r)]
        self.assertEqual(len(rows), 2)
        first, second = rows
        self.assertEqual(self.text(first.fs["time"]), "1970-01-01 12:34")
        self.assertNotIn("…", self.text(first.fs["time"]))
        self.assertTrue(self.text(first.fs["name"]).endswith("…"))
        self.assertEqual(first.nameFull, long_name)
        for key in ("quantity", "net", "cogs", "profit", "coverage", "ah", "source"):
            text = self.text(first.fs[key])
            self.assertNotIn("…", text, key)
            self.assertLessEqual(float(first.fs[key].GetStringWidth(first.fs[key])),
                                 float(first.fs[key]._w) + .01, "%s=%s" % (key, text))
        self.assertNotIn("0", self.text(second.fs["profit"]), "unknown profit is not faked as zero")
        self.assertIn("未知", self.text(second.fs["cogs"]))
        self.assertIn("未知", self.text(second.fs["profit"]))
        for key in ("quantity", "net", "cogs", "profit", "coverage"):
            self.assertNotIn("…", self.text(second.fs[key]))
            self.assertLessEqual(float(second.fs[key].GetStringWidth(second.fs[key])),
                                 float(second.fs[key]._w) + .01)

        self.install_spies()
        # Hover first row: custom card carries all original fields, full long note, TSM fee explanation.
        self.lua.execute("tooltipLines = {}; tooltipShown = false")
        self.enter(first)
        card = self.ns.card
        self.assertTrue(card.IsShown(card))
        texts = []
        for index in range(1, int(card._ti) + 1):
            obj = card.texts[index].fs
            text_value = self.text(obj)
            texts.append(text_value)
            self.assertNotIn("…", text_value, "sales hover card text must not truncate: " + text_value)
            if obj._w:
                self.assertLessEqual(float(obj.GetStringWidth(obj)), float(obj._w) + .01, text_value)
        joined = "\n".join(texts)
        compact_join = "".join(texts)
        self.assertIn(long_name, compact_join)
        self.assertIn("OP-LONG-1234567890", joined)
        self.assertIn("TSM 净额反推", joined)
        self.assertIn("成本覆盖", joined)
        foot = self.text(card.foot)
        self.assertIn("备注：" + long_note, foot)
        self.assertIn("TSM* 推导", foot)
        self.assertIn("未知成本不按0", foot)
        self.assertTrue(self.lua.globals().tooltipShown, "truncated name hover also exposes full name")
        self.leave(first)
        self.assertFalse(card.IsShown(card))

        # Hover unknown-cost row: explicit unknown semantics, not zero.
        self.enter(second)
        card = self.ns.card
        texts = [self.text(card.texts[i].fs) for i in range(1, int(card._ti) + 1)]
        joined = "\n".join(texts)
        self.assertIn("成本未知不按0", joined)
        self.assertIn("OP-UNKNOWN-2", joined)
        self.assertIn("已知利润", joined)
        self.leave(second)

        # Row click only selects item and opens the drawer; never searches.
        self.click(first)
        self.assertEqual(self.ns.businessView.selected, 200)
        self.assertEqual(self.text(self.ns.window.businessInputs.item), "200")
        self.assertTrue(frame.saleDrawer.IsShown(frame.saleDrawer))
        self.assertTrue(frame.compact)
        self.assertFalse(frame.headers["ah"].IsShown(frame.headers["ah"]))
        self.assertFalse(frame.headers["source"].IsShown(frame.headers["source"]))
        self.assertEqual(list(self.lua.eval("ahSearchCalls").values()), [])
        self.assertEqual(list(self.lua.eval("recipeCalls").values()), [])

        self.assert_window_geometry("business", allow_overlay=True)
        self.ns.CloseSaleDrawer()
        self.assertFalse(frame.saleDrawer.IsShown(frame.saleDrawer))
        self.assertFalse(frame.compact)
        # More menu is read-only status/summary/fee口径; auto-sync status remains visible in footer.
        self.click(frame.moreButton)
        self.assertTrue(frame.moreMenu.IsShown(frame.moreMenu))
        self.assertIn("自动同步", self.text(frame.moreSyncLabel))
        self.assertIn("今日", self.text(frame.moreSummaryLabel))
        self.assertIn("成本覆盖", self.text(frame.moreFeeLabel))
        self.assertIn("TSM*", self.text(frame.moreNoteLabel))
        self.assertIn("不搜索", self.text(frame.moreNoteLabel))
        self.assertIn("自动同步", self.text(frame.moreSyncLabel))
        self.assertIn("已选成交流水物品", self.text(self.ns.window.businessStatus))
        self.assertTrue(self.effectively_visible(self.ns.window.businessStatus))
        self.assert_window_geometry("business", allow_overlay=True)
        self.click(frame.moreButton)
        self.assertFalse(frame.moreMenu.IsShown(frame.moreMenu))
        self.assert_window_geometry("business")

    def install_custom_production_report(self, report_lua):
        self.lua.execute(r"""
            customizedProductionReport = nil
            productionReportCalls = 0
            ns.GetProductionReadOnlyReport = function()
                productionReportCalls = productionReportCalls + 1
                return customizedProductionReport
            end
        """)
        self.lua.execute(report_lua)

    def test_review_production_subtab_is_read_only_and_keeps_chart_semantics(self):
        self.install_clock_and_reports()
        self.lua.execute(r"""
            local day = 86400
            customizedProductionReport = {
                generatedAt = testNow, readOnly = true, unmatchedConsumeCount = 0,
                runs = {
                    { id = 1, itemID = 200, name = "产物", quality = 2, quantity = 2, remaining = 1,
                      time = testNow, knownCost = 123456789012345, totalCost = 123456789012345,
                      unitCost = 61728394506172, remainingCost = 61728394506172, costComplete = true,
                      recipeID = 500, operationID = 1, materialsMatched = 1, materialsMissing = false,
                      materialsKnownComplete = true, materialsMismatch = false,
                      materials = {} },
                    { id = 2, itemID = 200, name = "产物", quality = 2, quantity = 1, remaining = 1,
                      time = testNow - 60, knownCost = 0, totalCost = nil,
                      unitCost = nil, remainingCost = nil, costComplete = false,
                      recipeID = 500, operationID = 2, materialsMatched = 0, materialsMissing = true,
                      materialsKnownComplete = false, materialsMismatch = false,
                      materials = {} },
                },
                consumes = {
                    { id = 1, itemID = 13468, name = "非常长非常长的原料名称用于验证成本构成图标签安全截断", quantity = 2,
                      knownCost = 123456789012345, costComplete = true, time = testNow,
                      operationID = 1, recipeID = 500, outputItemID = 200, outputQuantity = 2,
                      matchedRunID = 1 },
                },
            }
            productionReportCalls = 0
            ns.GetProductionReadOnlyReport = function()
                productionReportCalls = productionReportCalls + 1
                return customizedProductionReport
            end
        """)
        self.lua.execute(r"""
            local originalBusiness = ns.GetBusinessReadOnlyReport
            local originalInventory = ns.GetInventoryReadOnlyReport
            ns.GetBusinessReadOnlyReport = function(...)
                busCalls = busCalls + 1
                return originalBusiness(...)
            end
            ns.GetInventoryReadOnlyReport = function(...)
                invCalls = invCalls + 1
                return originalInventory(...)
            end
        """)
        self.command("复盘")
        w = self.ns.window
        frame = w.reviewFrame
        self.assertEqual([w.reviewTabs[k].GetText(w.reviewTabs[k]) for k in ("business", "production")],
                         ["经营", "生产"])
        self.assertTrue(frame.productionPanel is not None)
        self.assertFalse(frame.productionPanel.IsShown(frame.productionPanel))
        self.assertTrue(frame.conclusion.IsShown(frame.conclusion))
        self.lua.execute("prodCalls, busCalls, invCalls, chainCalls = 0, 0, 0, 0")
        self.click(w.reviewTabs["production"])
        self.assertEqual(self.ns.reviewTab, "production")
        self.assertTrue(frame.productionPanel.IsShown(frame.productionPanel))
        self.assertFalse(frame.conclusion.IsShown(frame.conclusion))
        self.assertFalse(frame.kpis[1].IsShown(frame.kpis[1]))
        self.assertFalse(frame.daily.IsShown(frame.daily))
        self.assertEqual(self.lua.eval("busCalls"), 0, "production subtab reads only production report")
        self.assertEqual(self.lua.eval("invCalls"), 0, "production subtab never scans inventory report")
        self.assertEqual(self.lua.eval("chainCalls"), 0)
        prod_summary = self.text(frame.productionSummary)
        self.assertIn("近7日已知制作成本", prod_summary)
        self.assertIn("在库制作成本", prod_summary)
        self.assertNotIn("…", prod_summary)
        self.assertLessEqual(float(frame.productionSummary.GetStringWidth(frame.productionSummary)), 970)
        self.assertIn("成本不完整", prod_summary)
        self.assertEqual(self.lua.eval("productionReportCalls"), 1)
        # Daily bar chart has 7 day slots, known costs and no zeroed unknown.
        daily = frame.productionDaily
        self.assertTrue(self.effectively_visible(daily))
        self.assertEqual(len([d for d in self.values(daily.bars) if d.date.IsShown(d.date)]), 7)
        shown_values = [self.text(d.value) for d in self.values(daily.bars) if d.value.IsShown(d.value)]
        self.assertEqual(len(shown_values), 7)
        for value in shown_values:
            self.assertNotIn("…", value)
        self.assertNotIn("…", self.text(daily.subtitle))
        mix = frame.productionMix
        self.assertTrue(self.effectively_visible(mix))
        mix_rows = [r for r in self.values(mix.rows) if r.label.IsShown(r.label)]
        self.assertEqual(len(mix_rows), 1)
        self.assertTrue(self.text(mix_rows[0].label).endswith("…"), "long material name safely elided")
        self.assertNotIn("…", self.text(mix_rows[0].value))
        self.assertIn("100.0%", self.text(mix_rows[0].value))
        self.assertIn("非常长非常长的原料名称", str(mix_rows[0].hit.detail))
        self.assert_window_geometry("review")
        # Switching back restores business content and report reads.
        self.lua.execute("busCalls, invCalls = 0, 0")
        self.click(w.reviewTabs["business"])
        self.assertEqual(self.ns.reviewTab, "business")
        self.assertFalse(frame.productionPanel.IsShown(frame.productionPanel))
        self.assertTrue(frame.conclusion.IsShown(frame.conclusion))
        self.assertEqual(self.lua.eval("busCalls"), 1)
        self.assertEqual(self.lua.eval("invCalls"), 1)
        # Empty production report renders explicit empty states and no bars/rows.
        self.lua.execute(r"""
            customizedProductionReport = ns.Business.ProductionReport({}, testNow)
            ns.SetReviewTab("production")
        """)
        self.assertTrue(frame.productionPanel.IsShown(frame.productionPanel))
        for chart in (frame.productionDaily, frame.productionMix):
            self.assertTrue(chart.empty.IsShown(chart.empty))
        self.assert_window_geometry("review")
        self.assertEqual(self.lua.eval("busCalls"), 1)
        self.assertEqual(self.lua.eval("invCalls"), 1)

    def test_produce_summary_table_and_large_values_fit_with_12_rows(self):
        self.install_clock_and_reports()
        self.install_custom_production_report(r"""
            local longName = "非常非常长的生产产物名称用于验证表格省略号与悬停卡完整显示"
            local runs, consumes = {}, {}
            for index = 1, 65 do
                local complete = index % 9 ~= 0
                local remaining = index % 3
                local at = testNow - (index % 14) * 86400
                local cost = index == 1 and 123456789012345 or (complete and 200 or nil)
                runs[index] = { id = index, itemID = 200, name = index == 1 and longName or "产物",
                    quality = 2, quantity = 123456789, remaining = index == 1 and 987654321 or remaining,
                    time = at, source = "crafted", knownCost = cost or 0, totalCost = cost,
                    unitCost = index == 1 and 999999999999999 or (cost and (cost / 123456789) or nil),
                    remainingCost = index == 1 and 98765432101234 or (remaining > 0 and complete and remaining * 100 or nil),
                    costComplete = complete, recipeID = 500, operationID = index,
                    materials = {}, materialsMatched = 0, materialsMissing = true,
                    materialsKnownComplete = false, materialsMismatch = false }
            end
            customizedProductionReport = { generatedAt = testNow, readOnly = true, runs = runs,
                consumes = consumes, unmatchedConsumeCount = 0 }
        """)
        self.command("生产")
        w = self.ns.window
        frame = w.produceFrame
        self.assertIsNone(frame.kpis)
        self.assertIsNone(frame.conclusion)
        self.assertIsNone(frame.daily)
        self.assertIsNone(frame.mix)
        self.assertSelfSummaryFit(w)
        summary = self.text(w.pageSummary)
        self.assertIn("近7日已知制作成本", summary)
        self.assertIn("在库制作成本", summary)
        self.assertIn("成本不完整", summary)
        self.assertNotIn("…", summary)
        self.assertNotIn("全部", summary, "summary must not repeat chip counts")
        self.assertNotIn("未完整", summary, "summary must not repeat chip counts")
        self.assertNotIn("在库 ", summary, "summary must not repeat chip counts")
        visible = [row for row in self.values(frame.rows) if row.IsShown(row)]
        self.assertEqual(len(visible), 12)
        for row in visible:
            for key in ("time", "quantity", "unitCost", "totalCost", "status", "remaining"):
                cell = row.fs[key]
                text = self.text(cell)
                self.assertNotIn("…", text, key)
                self.assertLessEqual(float(cell.GetStringWidth(cell)), float(cell._w) - 1.99,
                                     "%s %s" % (key, text))
            self.assertLessEqual(float(row.fs.name.GetStringWidth(row.fs.name)), float(row.fs.name._w))
            for index, first in enumerate([self.rect(row.fs[k]) for k in
                                           ("time", "quantity", "unitCost", "totalCost", "status", "remaining")]):
                for second in [self.rect(row.fs[k]) for k in
                               ("time", "quantity", "unitCost", "totalCost", "status", "remaining")][index + 1:]:
                    self.assertFalse(self.overlap(first, second))
        long_row = next(row for row in visible if row.productionRun and row.productionRun.name and
                        row.productionRun.name.startswith("非常非常长"))
        self.assertTrue(self.text(long_row.fs.name).endswith("…"))
        self.assertNotIn("…", self.text(long_row.fs.unitCost))
        self.assertNotIn("…", self.text(long_row.fs.totalCost))
        # Hover card carries full long name and fits within card width.
        self.enter(long_row)
        card = self.ns.card
        self.assertTrue(card.IsShown(card))
        card_texts = [self.text(card.texts[i].fs) for i in range(1, int(card._ti) + 1)]
        for index in range(1, int(card._ti) + 1):
            obj = card.texts[index].fs
            if obj._w:
                self.assertLessEqual(float(obj.GetStringWidth(obj)), float(obj._w) + .01, self.text(obj))
        self.assertIn("非常非常长的生产产物名称", "".join(card_texts))
        self.leave(long_row)
        self.assert_window_geometry("produce")

    def test_inventory_summary_has_no_chip_counts_and_large_values_geometry(self):
        self.install_clock_and_reports()
        self.lua.execute(r"""
            inventoryFixture = { items = {
                { itemID = 13468, name = "黑莲花", quality = 4, pinned = true,
                  ledger = 15, physical = nil, difference = nil, physicalComplete = false,
                  knownCost = 123456789012345, holdingCost = 123456789012345, costComplete = true,
                  unknownCostQuantity = 0, weightedAverage = 99999999999, currentPrice = 99999999999,
                  target = 99999999998, targetSource = "craft", craftCount = 123456789,
                  status = "实盘待观测", physicalReason = "bank_component_not_loaded",
                  conservativeValue = 123456789999999, lots = {}, components = {}, reasons = {},
                  targets = { targetRate = 0.10 }, valuation = {} },
                { itemID = 13469, name = "未知成本长名称原料用于验证简表", quality = 1,
                  ledger = 3, physical = nil, difference = nil, physicalComplete = false,
                  knownCost = nil, holdingCost = nil, costComplete = false, unknownCostQuantity = 3,
                  weightedAverage = nil, currentPrice = nil, target = nil, targetSource = "none",
                  craftCount = 0, status = "实盘待观测", conservativeValue = nil,
                  lots = {}, components = {}, reasons = {}, targets = { targetRate = 0.10 }, valuation = {} },
            } }
        """)
        self.command("备料")
        w = self.ns.window
        frame = w.inventoryFrame
        summary = self.text(w.pageSummary)
        self.assertTrue(summary.startswith("库存 18 件 · 占用 "))
        self.assertIn("成本不完整", summary)
        self.assertIn("实盘未观测", summary)
        for chip in ("全部", "可买", "待核对", "成本未知"):
            self.assertNotIn(chip, summary, "summary must not repeat chip counts")
        self.assertIsNone(frame.kpis)
        self.assertIsNone(frame.conclusion)
        self.assertEqual(len(frame.rows), 12)
        self.assertSelfSummaryFit(w)
        tip = "\n".join(self.values(w.pageSummaryTip.lines))
        for expected in ("成本覆盖", "已知占用", "保守估值", "浮盈"):
            self.assertIn(expected, tip)
        self.assertNotIn("部分0铜", tip)
        self.assert_window_geometry("inventory")


if __name__ == "__main__":
    unittest.main()
