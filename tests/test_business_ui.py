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
        for name in ("WuxianCraft.lua", "Inventory.lua", "Business.lua", "BusinessUI.lua"):
            with io.open(os.path.join(ADDON, name), encoding="utf-8") as handle:
                self.lua.execute(handle.read(), "WuxianCraft", self.lua.table() if name == "WuxianCraft.lua" else self.lua.globals().WoWBridgeNS["WuxianCraft"])
        self.ns = self.lua.globals().WoWBridgeNS["WuxianCraft"]
        self.lua.globals().ns = self.ns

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
        elif p.point == "CENTER":
            left, top = x + dx - width / 2, y - dy - height / 2
        else:
            raise AssertionError(p.point)
        return (left, top, left + width, top + height)

    @staticmethod
    def overlap(a, b):
        return max(a[0], b[0]) < min(a[2], b[2]) - .01 and max(a[1], b[1]) < min(a[3], b[3]) - .01

    def test_shared_top_bar_does_not_overlap_in_any_mode(self):
        for command in ("制造", "商人", "库存", "经营"):
            with self.subTest(mode=command):
                self.lua.globals().SlashCmdList["WUXIANCRAFT"](command)
                window = self.ns.window
                controls = [("title", window.title), ("sub", window.sub)]
                controls += [("mode:" + key, window.modeButtons[key])
                             for key in ("craft", "vendor", "inventory", "business")]
                controls += [("ah:" + key, window.ahButtons[key]) for key in ("horde", "alliance", "neutral")]
                if command == "制造":
                    controls.append(("tabBar", window.tabBar))
                    for key in ("filter", "filterLabel", "filterActive", "filterActiveLabel",
                                "filterMine", "filterMineLabel", "filterTrial", "filterTrialLabel"):
                        controls.append((key, window[key]))
                outer = self.rect(window)
                self.assertEqual((outer[2] - outer[0], outer[3] - outer[1]), (1010, 546))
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

    @staticmethod
    def edit_input(inputs, key, value):
        inputs[key].SetText(inputs[key], value)
        changed = inputs[key].GetScript(inputs[key], "OnTextChanged")
        if changed:
            changed(inputs[key])

    def test_changed_sale_fields_renew_only_the_automatic_operation_id(self):
        self.lua.globals().SlashCmdList["WUXIANCRAFT"]("经营")
        inputs = self.ns.window.businessInputs
        first_id = inputs["operation"].GetText(inputs["operation"])
        self.assertRegex(first_id, r"^manual-")
        for key, value in (("item", "13468"), ("quantity", "2"), ("total", "1000"), ("ah", "部落")):
            self.edit_input(inputs, key, value)
        self.assertEqual(inputs["operation"].GetText(inputs["operation"]), first_id,
                         "changes before the first successful sale must not churn IDs")
        button = self.ns.window.businessFrame.recordButton
        button.GetScript(button, "OnClick")(button)
        self.assertEqual(len(self.ns.GetBusinessChar()["sales"]), 1)
        button.GetScript(button, "OnClick")(button)
        self.assertEqual(len(self.ns.GetBusinessChar()["sales"]), 1, "unchanged double-click must dedupe")
        self.assertIn("重复", self.ns.businessStatus)
        self.assertEqual(inputs["operation"].GetText(inputs["operation"]), first_id)

        self.edit_input(inputs, "quantity", "3")
        renewed_id = inputs["operation"].GetText(inputs["operation"])
        self.assertNotEqual(renewed_id, first_id)
        button.GetScript(button, "OnClick")(button)
        self.assertEqual(len(self.ns.GetBusinessChar()["sales"]), 2)
        self.assertEqual(self.ns.GetBusinessChar()["sales"][2]["operationID"], renewed_id)
        button.GetScript(button, "OnClick")(button)
        self.assertEqual(len(self.ns.GetBusinessChar()["sales"]), 2)
        self.assertIn("重复", self.ns.businessStatus)

        inputs["operation"].SetText(inputs["operation"], "player-chosen-next")
        self.edit_input(inputs, "total", "3000")
        self.assertEqual(inputs["operation"].GetText(inputs["operation"]), "player-chosen-next")

    def test_fourth_mode_and_manual_button_validate_write_and_fill_rows(self):
        self.lua.globals().SlashCmdList["WUXIANCRAFT"]("经营")
        self.assertEqual(self.ns.mode, "business")
        frame = self.ns.window.businessFrame
        self.assertTrue(frame.IsShown(frame))
        inputs = self.ns.window.businessInputs
        for key, value in (("operation", "ui-operation"), ("item", "13468"), ("quantity", "2"),
                           ("total", "1000"), ("ah", "部落"), ("note", "synthetic UI")):
            inputs[key].SetText(inputs[key], value)
        button = frame.recordButton
        button.GetScript(button, "OnClick")(button)
        self.assertEqual(len(self.ns.GetBusinessChar()["sales"]), 1)
        self.assertIn("已记成交", self.ns.businessStatus)
        self.assertEqual(frame.rows[1].report["gross"], 1000)
        button.GetScript(button, "OnClick")(button)
        self.assertEqual(len(self.ns.GetBusinessChar()["sales"]), 1)
        self.assertIn("重复", self.ns.businessStatus)
        inputs["operation"].SetText(inputs["operation"], "invalid")
        inputs["quantity"].SetText(inputs["quantity"], "0")
        button.GetScript(button, "OnClick")(button)
        self.assertEqual(len(self.ns.GetBusinessChar()["sales"]), 1)
        self.assertIn("未写库", self.ns.businessStatus)
        for mode in ("制造", "商人", "库存"):
            self.lua.globals().SlashCmdList["WUXIANCRAFT"](mode)
            self.assertFalse(frame.IsShown(frame))
        self.assertEqual({b.GetText(b) for b in self.values(self.ns.window.modeButtons)},
                         {"制造配方", "商人套利", "原料库存", "经营账本"})

    def test_manual_sale_labels_are_complete_and_controls_do_not_overlap(self):
        self.lua.globals().SlashCmdList["WUXIANCRAFT"]("经营")
        frame = self.ns.window.businessFrame
        inputs = self.ns.window.businessInputs
        # GameFontNormalSmall widths measured in the client for Issue #37.
        expected = {
            "item": ("物品ID", 60, 46.77, 38),
            "quantity": ("数量", 38, 31.18, 44),
            "total": ("总价", 38, 32.00, 58),
            "unit": ("单价", 38, 32.00, 58),
            "ah": ("AH", 24, 22.16, 48),
            "fee": ("实际费", 56, 45.95, 58),
            "note": ("备注", 38, 31.18, 90),
        }
        outer = self.rect(frame)
        first_row = []
        for key, (text, width, client_width, min_input_width) in expected.items():
            with self.subTest(control=key):
                label = frame.inputLabels[key]
                box = inputs[key]
                self.assertEqual(label.GetText(label), text)
                self.assertNotIn("…", label.GetText(label))
                self.assertEqual(label._w, width)
                self.assertLessEqual(label.GetStringWidth(label), label._w)
                self.assertLess(client_width, label._w, "leave room beyond measured client width")
                self.assertGreaterEqual(box._w, min_input_width)
                first_row.extend((("label:" + key, self.rect(label)),
                                  ("input:" + key, self.rect(box))))
        self.assertGreaterEqual(frame.recordButton._w, 70)
        first_row.append(("record", self.rect(frame.recordButton)))
        self.assertLessEqual(first_row[-1][1][2], 996)

        second_row = [("label:operation", frame.operationLabel),
                      ("input:operation", inputs["operation"]),
                      ("import", frame.importButton), ("fill", frame.fillButton),
                      ("feeNote", frame.feeNote)]
        rectangles = first_row + [(name, self.rect(obj)) for name, obj in second_row]
        for name, rect in rectangles:
            self.assertGreaterEqual(rect[0], outer[0] - .01, name)
            self.assertGreaterEqual(rect[1], outer[1] - .01, name)
            self.assertLessEqual(rect[2], outer[2] + .01, name)
            self.assertLessEqual(rect[3], outer[3] + .01, name)
        for row in (first_row, rectangles[len(first_row):]):
            collisions = []
            for index, (first_name, first) in enumerate(row):
                for second_name, second in row[index + 1:]:
                    if self.overlap(first, second):
                        collisions.append((first_name, second_name))
            self.assertEqual(collisions, [])

    def stale_business_frame(self):
        self.lua.globals().SlashCmdList["WUXIANCRAFT"]("经营")
        window = self.ns.window
        old_frame = window.businessFrame
        old_frame.inputLabels = None
        window._businessVer = "0.17.0"
        old_frame.Show(old_frame)
        return window, old_frame

    def assert_rebuilt_business_frame(self, window, old_frame):
        frame = window.businessFrame
        self.assertFalse(self.lua.eval("rawequalRef(...)", frame, old_frame))
        self.assertEqual(window._businessVer, "0.17.2")
        self.assertFalse(old_frame.IsShown(old_frame))
        self.assertIsNotNone(frame.inputLabels)
        expected = {
            "item": "物品ID", "quantity": "数量", "total": "总价", "unit": "单价",
            "ah": "AH", "fee": "实际费", "note": "备注",
        }
        for key, text in expected.items():
            with self.subTest(label=key):
                actual = frame.inputLabels[key].GetText(frame.inputLabels[key])
                self.assertEqual(actual, text)
                self.assertNotIn("…", actual)

    def test_apply_business_mode_rebuilds_a_stale_hot_loaded_frame(self):
        window, old_frame = self.stale_business_frame()
        self.ns.ApplyBusinessMode(window, True)
        self.assert_rebuilt_business_frame(window, old_frame)
        self.assertTrue(window.businessFrame.IsShown(window.businessFrame))

    def test_render_business_rebuilds_a_stale_hot_loaded_frame(self):
        window, old_frame = self.stale_business_frame()
        self.ns.RenderBusiness(window)
        self.assert_rebuilt_business_frame(window, old_frame)
        review = window.businessFrame.review[3].GetText(window.businessFrame.review[3])
        self.assertIn("实现利润=净回款-已匹配FIFO成本", review)

    def test_review_profit_formula_uses_an_ascii_minus(self):
        self.lua.globals().SlashCmdList["WUXIANCRAFT"]("经营")
        review = self.ns.window.businessFrame.review[3].GetText(self.ns.window.businessFrame.review[3])
        self.assertIn("实现利润=净回款-已匹配FIFO成本", review)
        self.assertNotIn("−", review)

    def test_page_rows_and_review_are_bounded_and_never_zero_unknowns(self):
        self.lua.globals().SlashCmdList["WUXIANCRAFT"]("销售")
        for index in range(1, 10):
            self.ns.RecordManualSale(self.lua.table(operationID="ui-%d" % index, itemID=13468,
                                                    quantity=1, total=1000 + index, ah="horde"))
        self.ns.Render()
        frame = self.ns.window.businessFrame
        self.assertEqual(len(frame.rows), 8)
        self.assertEqual(self.ns.businessView.pages, 2)
        self.lua.eval("ns.window.next.GetScript(ns.window.next, 'OnClick')()")
        self.assertEqual(self.ns.businessView.page, 2)
        controls = []
        for obj in self.values(self.lua.globals().uiObjects):
            if (obj._parent is not None and self.lua.eval("rawequalRef(...)", obj._parent, frame)
                    and obj._kind in ("Button", "EditBox", "FontString")):
                controls.append(obj)
        outer = self.rect(frame)
        rectangles = []
        for obj in controls:
            rect = self.rect(obj)
            self.assertGreaterEqual(rect[0], outer[0] - .01, obj.GetText(obj))
            self.assertGreaterEqual(rect[1], outer[1] - .01, obj.GetText(obj))
            self.assertLessEqual(rect[2], outer[2] + .01, obj.GetText(obj))
            self.assertLessEqual(rect[3], outer[3] + .01, obj.GetText(obj))
            if obj._kind == "FontString" and obj._w:
                self.assertLessEqual(obj.GetStringWidth(obj), obj._w + .01, obj.GetText(obj))
            if obj.GetText(obj):
                rectangles.append((obj.GetText(obj), rect))
        collisions = []
        for i, (first, a) in enumerate(rectangles):
            for second, b in rectangles[i + 1:]:
                if self.overlap(a, b):
                    collisions.append((first, second))
        self.assertEqual(collisions, [])
        self.assertIn("未计押金/上架费", frame.review[4].GetText(frame.review[4]))

    def test_row_click_only_selects_item_and_expose_does_not_initialize_save(self):
        self.lua.execute("WuxianCraftDB.business = nil")
        self.lua.eval("exposes['business']()")
        self.assertIsNone(self.lua.eval("WuxianCraftDB.business"))
        self.lua.globals().SlashCmdList["WUXIANCRAFT"]("business")
        self.ns.RecordManualSale(self.lua.table(operationID="click-only", itemID=13468,
                                                quantity=1, total=1000, ah="horde"))
        self.ns.Render()
        row = self.ns.window.businessFrame.rows[1]
        self.lua.execute("ns.SearchInAH = function() error('sales row must not search') end")
        row.GetScript(row, "OnClick")(row)
        self.assertEqual(self.ns.window.businessInputs["item"].GetText(self.ns.window.businessInputs["item"]), "13468")


class BusinessStaticTests(unittest.TestCase):
    def test_versions_toc_and_no_new_background_or_protected_actions(self):
        source = ""
        for name in ("Business.lua", "BusinessUI.lua"):
            with io.open(os.path.join(ADDON, name), encoding="utf-8") as handle:
                source += handle.read()
        with io.open(os.path.join(ADDON, "WuxianCraft.toc"), encoding="utf-8") as handle:
            toc = handle.read()
        self.assertIn('UI_VER = "0.17.2"', source)
        self.assertIn("## Version: 0.17.2", toc)
        self.assertNotIn("−", source)
        self.assertLess(toc.index("Inventory.lua"), toc.index("Business.lua"))
        for forbidden in ("C_Timer", "NewTicker", 'SetScript("OnUpdate"', "hooksecurefunc", "ChatEdit_InsertLink",
                          "BuyAuctionItem", "PlaceAuctionBid", "PostAuction", "PostItem", "PostCommodity",
                          "CraftRecipe", "RecraftRecipe", "SendMail", "SendChatMessage"):
            self.assertNotIn(forbidden, source)


if __name__ == "__main__":
    unittest.main()
