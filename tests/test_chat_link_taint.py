import glob
import io
import os
import unittest

try:
    from lupa import LuaRuntime
except ImportError:  # pragma: no cover - documented local test dependency
    LuaRuntime = None

from test_auction_house_separation import STUBS
from test_inventory_p0 import FIXTURES


ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
ADDON_DIR = os.path.join(ROOT, "AddOns", "WuxianCraft")
MAIN_PATH = os.path.join(ADDON_DIR, "WuxianCraft.lua")
INVENTORY_PATH = os.path.join(ADDON_DIR, "Inventory.lua")
SKILL_PATH = os.path.join(ROOT, "skills", "wuxian-craft", "SKILL.md")


class ChatLinkStaticTests(unittest.TestCase):
    def test_addon_lua_has_no_blizzard_secure_hooks(self):
        paths = glob.glob(os.path.join(ADDON_DIR, "*.lua"))
        self.assertTrue(paths)
        for path in paths:
            with self.subTest(path=os.path.basename(path)):
                with io.open(path, "r", encoding="utf-8-sig") as handle:
                    source = handle.read()
                self.assertNotIn("ChatEdit_InsertLink", source)
                self.assertNotIn("hooksecurefunc", source)
                self.assertNotIn("_inventoryLinkHooked", source)

    def test_skill_documents_safe_cursor_fill_without_shift_promise(self):
        with io.open(SKILL_PATH, "r", encoding="utf-8") as handle:
            skill = handle.read()
        self.assertIn("0.14.0", skill)
        self.assertIn("填入光标物品", skill)
        self.assertIn("GetCursorInfo", skill)
        self.assertIn("ChatEdit_InsertLink", skill)
        self.assertNotIn("Shift 点击/粘贴物品", skill)


@unittest.skipIf(LuaRuntime is None, "install lupa to execute the Lua regression suite")
class CursorFillTests(unittest.TestCase):
    def setUp(self):
        self.lua = LuaRuntime(unpack_returned_tuples=True)
        self.lua.execute(STUBS)
        self.lua.execute(FIXTURES)
        with io.open(MAIN_PATH, "r", encoding="utf-8") as handle:
            self.lua.execute(handle.read(), "WuxianCraft", self.lua.table())
        self.ns = self.lua.globals().WoWBridgeNS["WuxianCraft"]
        with io.open(INVENTORY_PATH, "r", encoding="utf-8") as handle:
            self.lua.execute(handle.read(), "WuxianCraft", self.ns)
        self.window = self.ns.window
        self.box = self.window.inventoryInputs.watch
        self.button = self.window.inventoryCursorButton
        self.box.SetText(self.box, "keep")
        self.lua.globals().WuxianCraftDB.inventory = self.lua.table(sentinel="unchanged")
        self.lua.execute(r"""
            forbiddenCalls = 0
            local function forbidden()
                forbiddenCalls = forbiddenCalls + 1
                error("cursor fill must not call item/cursor mutation or extra item queries")
            end
            ClearCursor = forbidden
            UseContainerItem = forbidden
            PickupContainerItem = forbidden
            PickupItem = forbidden
            UseItemByName = forbidden
            C_Item.GetItemInfo = forbidden
            C_Item.GetItemInfoInstant = forbidden
            C_Item.GetItemCount = forbidden
            C_Container.UseContainerItem = forbidden
            C_Container.PickupContainerItem = forbidden
        """)

    def set_cursor(self, returned_values):
        self.lua.execute(
            "cursorCalls = 0\n"
            "GetCursorInfo = function()\n"
            "    cursorCalls = cursorCalls + 1\n"
            "    return " + returned_values + "\n"
            "end"
        )

    def click(self):
        self.assertIsNotNone(self.button, "inventory UI should expose its cursor-fill button")
        on_click = self.button.GetScript(self.button, "OnClick")
        self.assertTrue(callable(on_click))
        on_click(self.button)

    def assert_no_writes_or_actions(self):
        self.assertEqual(self.lua.globals().forbiddenCalls, 0)
        inventory = self.lua.globals().WuxianCraftDB.inventory
        self.assertEqual(inventory.sentinel, "unchanged")
        self.assertEqual(list(inventory.keys()), ["sentinel"])

    def test_cursor_item_fills_only_watch_input_with_item_id(self):
        self.set_cursor('"item", 13468, "|Hitem:13468:0|h[黑莲花]|h"')
        self.click()
        self.assertEqual(self.box.GetText(self.box), "13468")
        self.assertEqual(self.lua.globals().cursorCalls, 1)
        self.assertIn("13468", self.ns.inventoryStatus)
        self.assertIn("未使用或移动物品", self.ns.inventoryStatus)
        self.assert_no_writes_or_actions()

    def test_empty_cursor_keeps_input_and_database_unchanged(self):
        self.set_cursor("nil")
        self.click()
        self.assertEqual(self.box.GetText(self.box), "keep")
        self.assertIn("未填入", self.ns.inventoryStatus)
        self.assertEqual(self.lua.globals().cursorCalls, 1)
        self.assert_no_writes_or_actions()

    def test_unsupported_invalid_and_failed_cursor_reads_are_safe_noops(self):
        cases = (
            ('"spell", 123', "unsupported cursor type"),
            ('"item", 0', "zero item ID"),
            ('"item", -1', "negative item ID"),
            ('"item", "bad"', "non-numeric item ID"),
            ('"item", 1/0', "infinite item ID"),
            ('error("read denied")', "failed read"),
        )
        for returned_values, label in cases:
            with self.subTest(case=label):
                self.box.SetText(self.box, "keep")
                self.set_cursor(returned_values)
                self.click()
                self.assertEqual(self.box.GetText(self.box), "keep")
                self.assertIn("未填入", self.ns.inventoryStatus)
                self.assert_no_writes_or_actions()

    def test_cursor_button_tooltip_describes_manual_read_only_usage(self):
        self.assertIsNotNone(self.button, "inventory UI should expose its cursor-fill button")
        self.lua.execute(r"""
            tooltipLines = {}
            GameTooltip.AddLine = function(_, text, ...)
                tooltipLines[#tooltipLines + 1] = tostring(text)
            end
        """)
        on_enter = self.button.GetScript(self.button, "OnEnter")
        self.assertTrue(callable(on_enter))
        on_enter(self.button)
        text = self.lua.eval("table.concat(tooltipLines, '\\n')")
        self.assertIn("手动拿起背包物品后点此", text)
        self.assertIn("只读取物品ID", text)
        self.assertIn("不会使用/移动物品", text)


if __name__ == "__main__":
    unittest.main()
