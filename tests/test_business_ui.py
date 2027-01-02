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


@unittest.skipIf(LuaRuntime is None, "install lupa to execute Lua")
class BusinessUITests(unittest.TestCase):
    def setUp(self):
        self.lua = LuaRuntime(unpack_returned_tuples=True)
        self.lua.execute(GEOMETRY_STUBS)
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

    def values(self, table):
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
        p = points[0]
        relative = p.relative or obj._parent
        pl, pt, pr, pb = self.rect(relative, seen) if relative is not None else (0, 0, 0, 0)
        anchor = p.relativePoint or p.point
        x = pr if "RIGHT" in anchor else ((pl + pr) / 2 if anchor in ("CENTER", "TOP", "BOTTOM") else pl)
        y = pb if "BOTTOM" in anchor else ((pt + pb) / 2 if anchor in ("LEFT", "RIGHT", "CENTER") else pt)
        dx, dy = float(p.x or 0), float(p.y or 0)
        if p.point == "TOPLEFT":
            left, top = x + dx, y - dy
        elif p.point == "TOPRIGHT":
            left, top = x + dx - width, y - dy
        elif p.point == "LEFT":
            left, top = x + dx, y - dy - height / 2
        elif p.point == "RIGHT":
            left, top = x + dx - width, y - dy - height / 2
        elif p.point == "BOTTOMLEFT":
            left, top = x + dx, y - dy - height
        elif p.point == "BOTTOMRIGHT":
            left, top = x + dx - width, y - dy - height
        elif p.point == "BOTTOM":
            left, top = x + dx - width / 2, y - dy - height
        else:
            left, top = x + dx - width / 2, y - dy - height / 2
        return (left, top, left + width, top + height)

    @staticmethod
    def overlap(a, b):
        return max(a[0], b[0]) < min(a[2], b[2]) - .01 and max(a[1], b[1]) < min(a[3], b[3]) - .01

    @staticmethod
    def click(button):
        button.GetScript(button, "OnClick")(button)

    @staticmethod
    def edit_input(inputs, key, value):
        inputs[key].SetText(inputs[key], value)
        changed = inputs[key].GetScript(inputs[key], "OnTextChanged")
        if changed:
            changed(inputs[key])

    def test_sales_page_hides_the_form_by_default_and_opens_a_drawer_on_demand(self):
        self.command("经营")
        frame = self.ns.window.businessFrame
        self.assertEqual(self.ns.mode, "business")
        self.assertTrue(frame.IsShown(frame))
        self.assertFalse(frame.saleDrawer.IsShown(frame.saleDrawer))
        self.assertEqual(frame.openSaleButton.GetText(frame.openSaleButton), "记成交")
        self.assertEqual(frame.importButton.GetText(frame.importButton), "导入卖家成交")
        self.assertFalse(any(obj.IsShown(obj) for obj in self.values(self.ns.window.businessInputs)))
        self.click(frame.openSaleButton)
        self.assertTrue(frame.saleDrawer.IsShown(frame.saleDrawer))
        self.assertEqual(set(self.ns.window.businessInputs.keys()),
                         {"item", "quantity", "total", "unit", "ah", "fee", "note", "operation"})
        self.click(frame.closeButton)
        self.assertFalse(frame.saleDrawer.IsShown(frame.saleDrawer))

    def test_drawer_labels_are_complete_and_drawer_controls_do_not_overlap(self):
        self.command("销售")
        frame = self.ns.window.businessFrame
        self.click(frame.openSaleButton)
        expected = {
            "item": ("物品ID", 60, 46.77), "quantity": ("数量", 38, 31.18),
            "total": ("总价", 38, 32.00), "unit": ("单价", 38, 32.00),
            "ah": ("AH", 24, 22.16), "fee": ("实际费", 56, 45.95),
            "note": ("备注", 38, 31.18), "operation": ("操作ID", 58, 44.0),
        }
        controls = [("title", frame.drawerTitle), ("close", frame.closeButton),
                    ("record", frame.recordButton), ("fill", frame.fillButton),
                    ("feeNote", frame.feeNote), ("feeNote2", frame.feeNote2), ("drawerStatus", frame.drawerStatus)]
        for key, (text, width, client_width) in expected.items():
            with self.subTest(control=key):
                label = frame.inputLabels[key]
                box = self.ns.window.businessInputs[key]
                self.assertEqual(label.GetText(label), text)
                self.assertNotIn("…", label.GetText(label))
                self.assertEqual(label._w, width)
                self.assertLess(client_width, label._w, "leave room beyond measured client width")
                self.assertGreaterEqual(box._w, 200)
                controls.extend((("label:" + key, label), ("input:" + key, box)))
        drawer = self.rect(frame.saleDrawer)
        rectangles = []
        for name, obj in controls:
            rect = self.rect(obj)
            self.assertGreaterEqual(rect[0], drawer[0] - .01, name)
            self.assertGreaterEqual(rect[1], drawer[1] - .01, name)
            self.assertLessEqual(rect[2], drawer[2] + .01, name)
            self.assertLessEqual(rect[3], drawer[3] + .01, name)
            rectangles.append((name, rect))
        collisions = []
        for index, (first_name, first) in enumerate(rectangles):
            for second_name, second in rectangles[index + 1:]:
                if self.overlap(first, second):
                    collisions.append((first_name, second_name))
        self.assertEqual(collisions, [])
        self.assertIn("默认手续费", frame.feeNote.GetText(frame.feeNote))
        self.assertIn("押金/上架费未计", frame.feeNote2.GetText(frame.feeNote2))

    def test_changed_sale_fields_renew_only_the_automatic_operation_id(self):
        self.command("经营")
        frame = self.ns.window.businessFrame
        self.click(frame.openSaleButton)
        inputs = self.ns.window.businessInputs
        first_id = inputs["operation"].GetText(inputs["operation"])
        self.assertRegex(first_id, r"^manual-")
        for key, value in (("item", "13468"), ("quantity", "2"), ("total", "1000"), ("ah", "部落")):
            self.edit_input(inputs, key, value)
        self.assertEqual(inputs["operation"].GetText(inputs["operation"]), first_id)
        self.click(frame.recordButton)
        self.assertEqual(len(self.ns.GetBusinessChar()["sales"]), 1)
        self.assertFalse(frame.saleDrawer.IsShown(frame.saleDrawer), "a successful write closes the drawer")
        self.click(frame.recordButton)
        self.assertEqual(len(self.ns.GetBusinessChar()["sales"]), 1, "unchanged double-click must dedupe")
        self.assertIn("重复", self.ns.businessStatus)
        self.assertEqual(inputs["operation"].GetText(inputs["operation"]), first_id)

        self.edit_input(inputs, "quantity", "3")
        renewed_id = inputs["operation"].GetText(inputs["operation"])
        self.assertNotEqual(renewed_id, first_id)
        self.click(frame.recordButton)
        self.assertEqual(len(self.ns.GetBusinessChar()["sales"]), 2)
        self.assertEqual(self.ns.GetBusinessChar()["sales"][2]["operationID"], renewed_id)
        self.click(frame.recordButton)
        self.assertEqual(len(self.ns.GetBusinessChar()["sales"]), 2)
        self.assertIn("重复", self.ns.businessStatus)

        inputs["operation"].SetText(inputs["operation"], "player-chosen-next")
        self.edit_input(inputs, "total", "3000")
        self.assertEqual(inputs["operation"].GetText(inputs["operation"]), "player-chosen-next")

    def test_failed_write_keeps_the_drawer_and_values_and_success_can_reopen(self):
        self.command("销售")
        frame = self.ns.window.businessFrame
        self.click(frame.openSaleButton)
        inputs = self.ns.window.businessInputs
        for key, value in (("operation", "ui-operation"), ("item", "13468"), ("quantity", "0"),
                           ("total", "1000"), ("ah", "部落")):
            inputs[key].SetText(inputs[key], value)
        self.click(frame.recordButton)
        self.assertEqual(len(self.ns.GetBusinessChar()["sales"]), 0)
        self.assertIn("未写库", self.ns.businessStatus)
        self.assertTrue(frame.saleDrawer.IsShown(frame.saleDrawer))
        self.assertEqual(inputs["quantity"].GetText(inputs["quantity"]), "0")
        inputs["quantity"].SetText(inputs["quantity"], "2")
        self.click(frame.recordButton)
        self.assertEqual(len(self.ns.GetBusinessChar()["sales"]), 1)
        self.assertFalse(frame.saleDrawer.IsShown(frame.saleDrawer))
        self.click(frame.openSaleButton)
        self.assertTrue(frame.saleDrawer.IsShown(frame.saleDrawer))

    def test_import_is_explicit_and_keeps_read_only_counters(self):
        self.command("销售")
        frame = self.ns.window.businessFrame
        self.lua.execute("""
            importCalls = 0
            ns.ImportJournalatorSales = function()
                importCalls = importCalls + 1
                return { ok = true, scanned = 7, added = 2, duplicates = 3, ignored = 1, skipped = 1 }
            end
        """)
        self.assertEqual(self.lua.globals().importCalls, 0)
        self.click(frame.importButton)
        self.assertEqual(self.lua.globals().importCalls, 1)
        self.assertIn("扫描 7", self.ns.businessStatus)
        self.assertIn("新增 2", self.ns.businessStatus)
        self.assertIn("重复 3", self.ns.businessStatus)
        self.assertIn("忽略 1", self.ns.businessStatus)
        self.assertIn("跳过 1", self.ns.businessStatus)
        self.assertFalse(frame.saleDrawer.IsShown(frame.saleDrawer), "import must not open the form")

    def test_main_table_keeps_rows_and_the_drawer_never_covers_visible_key_fields(self):
        self.command("销售")
        frame = self.ns.window.businessFrame
        for index in range(1, 14):
            self.ns.RecordManualSale(self.lua.table(operationID="ui-%d" % index, itemID=13468,
                                                    quantity=1, total=1000 + index, ah="horde"))
        self.ns.Render()
        self.assertEqual(len(frame.rows), 12)
        self.assertEqual(self.ns.businessView.pages, 2)
        self.lua.eval("ns.window.next.GetScript(ns.window.next, 'OnClick')()")
        self.assertEqual(self.ns.businessView.page, 2)
        self.assertIsNotNone(frame.rows[1].report, "the second page must render its remaining row")
        drawer = self.rect(frame.saleDrawer)
        for key in ("time", "name", "quantity", "net", "cogs", "profit", "coverage"):
            self.assertFalse(self.overlap(self.rect(frame.headers[key]), drawer), key)
            self.assertFalse(self.overlap(self.rect(frame.rows[1].fs[key]), drawer), key)
        self.click(frame.openSaleButton)
        drawer = self.rect(frame.saleDrawer)
        for index in range(1, len(frame.rows) + 1):
            row = frame.rows[index]
            if row.report:
                self.assertLessEqual(self.rect(row)[2], drawer[0], "compact table must yield space to the drawer")
        self.assertIn("成本覆盖", frame.headers["coverage"].GetText(frame.headers["coverage"]))
        self.assertIsNone(frame.summary, "0.24.0 moves today/7d/cumulative summary into 更多")
        self.assertIsNotNone(frame.moreMenu)
        self.assertIn("今日", frame.moreSummaryLabel.GetText(frame.moreSummaryLabel))

    def stale_business_frame(self):
        self.command("经营")
        window = self.ns.window
        old_frame = window.businessFrame
        old_frame.inputLabels = None
        window._businessVer = "0.17.2"
        old_frame.Show(old_frame)
        return window, old_frame

    def assert_rebuilt_business_frame(self, window, old_frame):
        frame = window.businessFrame
        self.assertFalse(self.lua.eval("rawequalRef(...)", frame, old_frame))
        self.assertEqual(window._businessVer, "0.25.0")
        self.assertFalse(old_frame.IsShown(old_frame))
        self.assertIsNotNone(frame.inputLabels)
        self.assertFalse(frame.saleDrawer.IsShown(frame.saleDrawer))

    def test_apply_business_mode_rebuilds_a_stale_hot_loaded_frame(self):
        window, old_frame = self.stale_business_frame()
        self.ns.ApplyBusinessMode(window, True)
        self.assert_rebuilt_business_frame(window, old_frame)
        self.assertTrue(window.businessFrame.IsShown(window.businessFrame))

    def test_render_business_rebuilds_a_stale_hot_loaded_frame(self):
        window, old_frame = self.stale_business_frame()
        self.ns.RenderBusiness(window)
        self.assert_rebuilt_business_frame(window, old_frame)

    def test_row_click_only_selects_item_opens_drawer_and_never_searches(self):
        self.lua.execute("WuxianCraftDB.business = nil")
        self.lua.eval("exposes['business']()")
        self.assertIsNone(self.lua.eval("WuxianCraftDB.business"))
        self.command("business")
        self.ns.RecordManualSale(self.lua.table(operationID="click-only", itemID=13468,
                                                quantity=1, total=1000, ah="horde"))
        self.ns.Render()
        frame = self.ns.window.businessFrame
        row = frame.rows[1]
        self.lua.execute("ns.SearchInAH = function() error('sales row must not search') end")
        self.click(row)
        self.assertEqual(self.ns.window.businessInputs["item"].GetText(self.ns.window.businessInputs["item"]), "13468")
        self.assertTrue(frame.saleDrawer.IsShown(frame.saleDrawer))
        self.assertIn("未触发搜索", self.ns.businessStatus)

    def test_first_sale_after_empty_drawer_restores_every_column_and_full_width(self):
        self.command("销售")
        frame = self.ns.window.businessFrame
        self.click(frame.openSaleButton)
        inputs = self.ns.window.businessInputs
        for key, value in (("operation", "first-after-empty"), ("item", "13468"), ("quantity", "2"),
                           ("total", "1000"), ("ah", "部落"), ("note", "首笔")):
            inputs[key].SetText(inputs[key], value)
        self.click(frame.recordButton)
        self.assertFalse(frame.saleDrawer.IsShown(frame.saleDrawer))
        row = frame.rows[1]
        self.assertIsNotNone(row.report)
        expected = {"ah": "部落", "source": "手工"}
        for key, text in expected.items():
            with self.subTest(column=key):
                self.assertEqual(row.fs[key].GetText(row.fs[key]), text)
                self.assertTrue(row.fs[key].IsShown(row.fs[key]))
        self.assertIsNone(row.fs["operation"], "operation ID moves into the hover card")
        self.assertIsNone(row.fs["note"], "note moves into the hover card")
        self.assertEqual(row._w, 994)

    def test_existing_rows_keep_compact_column_visibility_across_render_and_paging(self):
        for index in range(1, 14):
            self.ns.RecordManualSale(self.lua.table(operationID="compact-%d" % index, itemID=13468,
                                                    quantity=1, total=1000 + index, ah="horde"))
        self.command("销售")
        frame = self.ns.window.businessFrame
        for row in self.values(frame.rows):
            for fs in self.values(row.fs):
                fs.Show(fs)  # FontStrings are visible by default in the real client.
        self.click(frame.openSaleButton)
        for _ in range(2):
            self.lua.eval("ns.window.next.GetScript(ns.window.next, 'OnClick')()")
            self.ns.Render()
            for index in range(1, len(frame.rows) + 1):
                row = frame.rows[index]
                if not row.report:
                    continue
                self.assertEqual(row._w, 690)
                for key in ("ah", "source"):
                    self.assertFalse(row.fs[key].IsShown(row.fs[key]))
                self.assertIsNone(row.fs["operation"])
                self.assertIsNone(row.fs["note"])
                for key in ("time", "name", "quantity", "net", "cogs", "profit", "coverage"):
                    self.assertTrue(row.fs[key].IsShown(row.fs[key]))
        self.click(frame.closeButton)
        for index in range(1, len(frame.rows) + 1):
            row = frame.rows[index]
            if row.report:
                self.assertEqual(row._w, 994)
                for fs in self.values(row.fs):
                    self.assertTrue(fs.IsShown(fs))

    def test_review_keeps_the_ascii_profit_formula(self):
        self.command("复盘")
        frame = self.ns.window.reviewFrame
        note = frame.note.GetText(frame.note)
        self.assertIn("实现利润=净回款-已匹配FIFO成本", note)
        self.assertNotIn("−", note)


class BusinessStaticTests(unittest.TestCase):
    def test_versions_toc_and_no_new_background_or_protected_actions(self):
        source = ""
        for name in ("Business.lua", "BusinessUI.lua", "Workflow.lua"):
            with io.open(os.path.join(ADDON, name), encoding="utf-8") as handle:
                source += handle.read()
        with io.open(os.path.join(ADDON, "WuxianCraft.toc"), encoding="utf-8") as handle:
            toc = handle.read()
        self.assertIn('UI_VER = "0.25.0"', source)
        self.assertNotIn('Label(f.saleDrawer, "记成交", 12, -10, 204, 250)', source)
        self.assertIn("## Version: 0.25.0", toc)
        self.assertNotIn("−", source)
        self.assertLess(toc.index("Inventory.lua"), toc.index("Business.lua"))
        self.assertLess(toc.index("BusinessUI.lua"), toc.index("Workflow.lua"))
        for forbidden in ("C_Timer", "NewTicker", 'SetScript("OnUpdate"', "hooksecurefunc", "ChatEdit_InsertLink",
                          "BuyAuctionItem", "PlaceAuctionBid", "PostAuction", "PostItem", "PostCommodity",
                          "CraftRecipe", "RecraftRecipe", "SendMail", "SendChatMessage"):
            self.assertNotIn(forbidden, source)


if __name__ == "__main__":
    unittest.main()
