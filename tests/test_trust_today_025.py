import io
import os
import time as pytime
import unittest

try:
    from lupa import LuaRuntime
except ImportError:  # pragma: no cover - documented local test dependency
    LuaRuntime = None

from test_inventory_p0 import FIXTURES
from test_inventory_ux import GEOMETRY_STUBS
from test_workshop_lua_errors import TIMER_STUBS

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
ADDON = os.path.join(ROOT, "AddOns", "WuxianCraft")


def local_ts(year, month, day, hour=0, minute=0, second=0):
    return int(pytime.mktime((year, month, day, hour, minute, second, 0, 0, -1)))


def first(value):
    return value[0] if isinstance(value, tuple) else value


def as_text(value):
    return value.decode("utf-8") if isinstance(value, bytes) else value


@unittest.skipIf(LuaRuntime is None, "install lupa to execute the Lua regression suite")
class TrustToday025Tests(unittest.TestCase):
    """0.25.0 P0：统一价格可信度、备料目标封顶/独立信号、今日机会与可观测性。"""

    def setUp(self):
        self.lua = LuaRuntime(unpack_returned_tuples=True)
        self.lua.execute(GEOMETRY_STUBS)
        self.lua.execute(FIXTURES)
        self.lua.execute(TIMER_STUBS)
        self.base_now = local_ts(2026, 12, 27, 12, 0, 0)
        self.today_start = local_ts(2026, 12, 27, 0, 0, 0)
        self.lua.execute(r"""
            testNow = 0
            date = function(fmt, at)
                if at == nil then at = testNow end
                return os.date(fmt, at)
            end
            time = function(value)
                if type(value) == "table" then return os.time(value) end
                return testNow
            end
        """)
        self.lua.globals().testNow = self.base_now
        self.lua.globals().WuxianCraftDB = self.lua.table()
        for name in ("WuxianCraft.lua", "Inventory.lua", "Business.lua", "BusinessUI.lua", "Workflow.lua"):
            with io.open(os.path.join(ADDON, name), encoding="utf-8") as handle:
                namespace = (self.lua.table() if name == "WuxianCraft.lua"
                             else self.lua.globals().WoWBridgeNS["WuxianCraft"])
                self.lua.execute(handle.read(), "WuxianCraft", namespace)
        self.ns = self.lua.globals().WoWBridgeNS["WuxianCraft"]
        self.inv = self.ns.Inventory
        self.lua.globals().ns = self.ns
        self.lua.globals().inv = self.inv

    def command(self, text):
        self.lua.globals().SlashCmdList["WUXIANCRAFT"](text)

    @staticmethod
    def click(button):
        button.GetScript(button, "OnClick")(button)

    @staticmethod
    def text(obj):
        return as_text(obj.GetText(obj))

    def lua_has(self, table, key):
        return self.lua.eval("function(t, k) return type(t) == 'table' and t[k] ~= nil end")(table, key)

    def record(self, **values):
        return self.lua.table(**values)

    # 1) fresh/stale/outlier 与 age 文案
    def test_price_quality_fresh_stale_outlier_and_human_age(self):
        ns = self.ns
        now = self.base_now
        fresh = ns.PriceQuality(self.record(p=100, src="scan", t=now - 2 * 3600), now)
        self.assertEqual((fresh["state"], fresh["usable"], fresh["fresh"]), ("fresh", True, True))
        self.assertEqual(fresh["ageText"], "2 小时前")
        self.assertEqual(fresh["shortAge"], "2时")
        self.assertEqual(fresh["sourceName"], "扫描")
        self.assertEqual(fresh["sourceLabel"], "扫描 · 2 小时前")

        own_stale = ns.PriceQuality(self.record(p=100, src="scan", t=now - 25 * 3600), now)
        self.assertEqual((own_stale["state"], own_stale["usable"], own_stale["stale"]),
                         ("stale", False, True))
        self.assertEqual(own_stale["ageText"], "1 天前")
        self.assertEqual(own_stale["sourceLabel"], "旧价 · 扫描 · 1 天前")

        gg_fresh = ns.PriceQuality(self.record(p=238662, src="gg", observedCst="2026-12-27 11:00:00"), now)
        self.assertEqual((gg_fresh["state"], gg_fresh["usable"]), ("fresh", True))
        self.assertEqual(gg_fresh["sourceName"], "快照")
        self.assertEqual(gg_fresh["ageText"], "1 小时前")

        gg_stale = ns.PriceQuality(self.record(p=238662, src="gg", observedCst="2026-12-19 12:00:00"), now)
        self.assertEqual((gg_stale["state"], gg_stale["usable"]), ("stale", False))
        self.assertEqual(gg_stale["ageText"], "8 天前")
        self.assertTrue(gg_stale["sourceLabel"].startswith("旧价 · 快照 · 8 天前"))

        gg_no_time = ns.PriceQuality(self.record(p=238662, src="gg"), now)
        self.assertEqual((gg_no_time["state"], gg_no_time["usable"]), ("stale", False))
        self.assertEqual(gg_no_time["ageText"], "时间未知")
        self.assertEqual(gg_no_time["sourceLabel"], "旧价 · 快照 · 时间未知")

        high = ns.PriceQuality(self.record(p=400, ref=100, src="scan", t=now), now)
        self.assertEqual((high["state"], high["outlier"], high["usable"]), ("outlier", True, False))
        self.assertEqual(high["sourceLabel"], "异常价 · 扫描 · 刚刚")
        low = ns.PriceQuality(self.record(p=33, ref=100, src="scan", t=now), now)
        self.assertEqual((low["state"], low["outlier"]), ("outlier", True))
        allowed = ns.PriceQuality(self.record(p=300, ref=100, src="scan", t=now), now)
        self.assertEqual(allowed["state"], "fresh")

        for seconds, expected in ((0, "刚刚"), (120, "2 分钟前"), (7200, "2 小时前"), (90000, "1 天前")):
            self.assertEqual(ns.PriceAgeText(seconds), expected)
        self.assertEqual(ns.PriceAgeText(None), "时间未知")
        self.assertEqual(ns.PriceAgeShort(90000), "1天")
        self.assertEqual(ns.PriceSourceLabel("scan", now - 7200, now), "扫描 · 2 小时前")
        self.assertEqual(ns.PriceSourceLabel("none", now, now), "缺价")

        self.lua.execute(r"""
            stalePM1 = { [400] = { p = 100, src = "scan", t = testNow - 25 * 3600 } }
            freshPM1 = { [401] = { p = 100, src = "scan", t = testNow - 60 } }
        """)
        price, rec, quality = ns.UsablePrice(self.lua.globals().stalePM1, 400, now)
        self.assertIsNone(price)
        self.assertEqual(quality["state"], "stale")
        price, _, quality = ns.UsablePrice(self.lua.globals().freshPM1, 401, now)
        self.assertEqual((price, quality["state"]), (100, "fresh"))

    # 2) 极端下游报价 + 1.5× 参考封顶
    def test_abnormal_downstream_quotes_are_capped_and_excluded(self):
        now = self.base_now
        self.lua.execute(r"""
            local now = testNow
            local pm = {
                [14342] = { p = 238662, q = 20, src = "scan", t = now, ref = 238662 },
                [279270] = { p = 39000000000, q = 1, src = "scan", t = now },
                [2589] = { p = 15, q = 100, src = "scan", t = now },
                [2847] = { p = 32600, q = 5, src = "scan", t = now },
                [12359] = { p = 1031, q = 100, src = "scan", t = now },
                [12360] = { p = 135000, q = 5, src = "scan", t = now },
                [8925] = { p = 444, q = 100, src = "scan", t = now },
                [13447] = { p = 5157, q = 5, src = "scan", t = now },
            }
            local rows = {
                { item = 279270, name = "天地披风", recipe = "天地披风", out = 1, reags = { {14342, 1} }, prods = { {279270, 1} } },
                { item = 2847, name = "铜质短剑", recipe = "铜质短剑", out = 1, reags = { {2589, 2} }, prods = { {2847, 1} } },
                { item = 12360, name = "奥金锭", recipe = "转化：奥金", out = 1, reags = { {12359, 1} }, prods = { {12360, 1} } },
                { item = 13447, name = "先知药剂", recipe = "先知药剂", out = 1, reags = { {8925, 1} }, prods = { {13447, 1} } },
            }
            mooncloth = inv.ComputeTargets(14342, pm, rows, 0.05, 0.1, 20, nil, nil)
            linen = inv.ComputeTargets(2589, pm, rows, 0.05, 0.1, 100, nil, 20)
            thorium = inv.ComputeTargets(12359, pm, rows, 0.05, 0.1, 100, nil, 1000)
            vial = inv.ComputeTargets(8925, pm, rows, 0.05, 0.1, 100, nil, 443)
        """)
        cases = [
            ("mooncloth", 238662, "ref"),
            ("linen", 20, "cost"),
            ("thorium", 1000, "cost"),
            ("vial", 443, "cost"),
        ]
        for name, base, base_source in cases:
            with self.subTest(name=name):
                result = self.lua.globals()[name]
                self.assertGreaterEqual(result["excludedAbnormal"], 1)
                self.assertAlmostEqual(result["cap"], base * 1.5)
                self.assertEqual(result["capSource"], base_source)
                self.assertIsNone(result["craftTarget"])
                self.assertTrue(any(t["target"] > t["cap"] for t in result["abnormalTargets"].values()))
                if result["target"] is not None:
                    self.assertLessEqual(result["target"], result["cap"] + 1e-6)
                self.assertNotEqual(result["target"], 3900000000)
        self.assertEqual(self.lua.globals().vial["targetSource"], "resale")
        self.assertIsNotNone(self.lua.globals().vial["resaleTarget"])

        # 正常封顶内的自制目标仍可用，并保留独立的转卖目标。
        self.lua.execute(r"""
            normalPM = {
                [100] = { p = 1000, q = 20, src = "scan", t = testNow, ref = 1500 },
                [901] = { p = 2400, q = 10, src = "scan", t = testNow },
            }
            normalRows = {
                { item = 901, name = "正常成品", recipe = "正常成品", out = 1, reags = { {100, 2} }, prods = { {901, 1} } },
            }
            normalTargets = inv.ComputeTargets(100, normalPM, normalRows, 0.05, 0.1, 20)
        """)
        normal = self.lua.globals().normalTargets
        self.assertAlmostEqual(normal["resaleTarget"], 812.25)
        self.assertAlmostEqual(normal["craftTarget"], 974.7)
        self.assertAlmostEqual(normal["target"], 974.7)
        self.assertEqual(normal["targetSource"], "craft")
        self.assertEqual(normal["capSource"], "ref")

        # 下游产物旧价/异常价不参与目标；stale 或 outlier 配方直接跳过。
        self.lua.execute(r"""
            blockedPM = {
                [300] = { p = 1000, q = 20, src = "scan", t = testNow, ref = 1000 },
                [902] = { p = 50000, q = 10, src = "scan", t = testNow - 25 * 3600 },
                [903] = { p = 50000, q = 10, src = "scan", t = testNow, ref = 1000 },
            }
            blockedRows = {
                { item = 902, name = "旧价成品", recipe = "旧价成品", out = 1, reags = { {300, 1} }, prods = { {902, 1} } },
                { item = 903, name = "异常成品", recipe = "异常成品", out = 1, reags = { {300, 1} }, prods = { {903, 1} } },
            }
            blockedTargets = inv.ComputeTargets(300, blockedPM, blockedRows, 0.05, 0.1, 10)
        """)
        blocked = self.lua.globals().blockedTargets
        self.assertIsNone(blocked["craftTarget"])
        self.assertEqual(blocked["skipped"], 2)

    # 3) 备料信号独立、无裸“可买/降本”矛盾
    def test_inventory_signals_are_independent_and_never_bare_buy(self):
        inv = self.inv
        fresh = {
            "currentPriceState": "fresh", "weightedAverage": 100, "currentPrice": 80,
            "target": 90, "resaleTarget": 95, "targetSource": "craft",
        }
        combo = self.row(1, "组合", **fresh)
        signals = inv.Signals(combo)
        self.assertTrue(signals["lower"])
        self.assertTrue(signals["restock"])
        self.assertTrue(signals["resale"])
        self.assertEqual(signals["buyLabel"], "可降本")
        cells = inv.DecisionCells(combo)
        self.assertEqual(cells["targetSub"], "自制·低于成本 10%·可降本")
        self.assertIn("[可降本][可补货][可倒卖]", cells["badges"])
        self.assertNotIn("可买", cells["badges"])
        self.assertIn("可倒卖", inv.RowConclusion(combo)["text"])

        raise_row = self.row(2, "抬成本", currentPriceState="fresh", weightedAverage=80,
                             currentPrice=90, target=100, resaleTarget=110, targetSource="craft")
        s2 = inv.Signals(raise_row)
        self.assertFalse(s2["lower"])
        self.assertTrue(s2["restock"])
        self.assertEqual(s2["restockLabel"], "补货·抬成本 12%")
        self.assertNotIn("可买", s2["buyLabel"])
        c2 = inv.DecisionCells(raise_row)
        self.assertEqual(c2["targetSub"], "自制·高于成本 25%·抬成本")
        self.assertIn("[补货·抬成本 12%]", c2["badges"])
        self.assertNotIn("可买", c2["badges"])

        equal_row = self.row(3, "相等", currentPriceState="fresh", weightedAverage=100,
                             currentPrice=100, target=100, targetSource="craft")
        equal_cells = inv.DecisionCells(equal_row)
        self.assertEqual(equal_cells["targetSub"], "自制·等于成本·不降本")
        self.assertNotIn("可买", equal_cells["badges"])

        tiny = inv.Signals(self.row(4, "不足一铜", currentPriceState="fresh", weightedAverage=100.4,
                                    currentPrice=100, target=101, targetSource="craft"))
        self.assertFalse(tiny["lower"], "降本必须至少省 1 铜")

        unknown_row = self.row(5, "成本未知", currentPriceState="fresh", weightedAverage=None,
                               currentPrice=80, target=90, resaleTarget=None, targetSource="craft",
                               costComplete=False, holdingCost=None, knownCost=None,
                               unknownCostQuantity=2)
        unknown_signals = inv.Signals(unknown_row)
        self.assertFalse(unknown_signals["lower"])
        self.assertTrue(unknown_signals["restock"])
        self.assertEqual(unknown_signals["restockLabel"], "可补货·成本未知")
        self.assertTrue(unknown_signals["costUnknown"])
        self.assertEqual(inv.DecisionCells(unknown_row)["targetSub"], "自制·成本未知·不判降本")

        stale_row = self.row(6, "旧价", currentPriceState="stale", weightedAverage=100,
                             currentPrice=80, target=90, resaleTarget=95)
        stale_signals = inv.Signals(stale_row)
        self.assertEqual(stale_signals["buyLabel"], "旧价")
        self.assertFalse(stale_signals["lower"] or stale_signals["restock"] or stale_signals["resale"])
        stale_cells = inv.DecisionCells(stale_row)
        self.assertIn("[旧价]", stale_cells["badges"])
        self.assertNotIn("可降本", stale_cells["badges"])
        self.assertIn("先开拍卖行刷新行情", inv.RowConclusion(stale_row)["text"])

        outlier_row = self.row(7, "异常价", currentPriceState="outlier", weightedAverage=100,
                               currentPrice=80, target=90, resaleTarget=95)
        outlier_signals = inv.Signals(outlier_row)
        self.assertEqual(outlier_signals["buyLabel"], "异常价")
        self.assertFalse(outlier_signals["lower"] or outlier_signals["restock"] or outlier_signals["resale"])
        self.assertIn("[异常价]", inv.DecisionCells(outlier_row)["badges"])

        missing_row = self.row(8, "缺价", currentPriceState="missing", currentPrice=None,
                               weightedAverage=100, target=90)
        self.assertEqual(inv.Signals(missing_row)["buyLabel"], "缺价")

        # 水晶瓶场景：封顶后的转卖目标低于现价，不再出现裸可买；旧目标 2150 不会驱动补货。
        vial = self.row(9, "水晶瓶", currentPriceState="fresh", weightedAverage=443,
                        currentPrice=444, target=360.9, resaleTarget=360.9,
                        targetSource="resale", targetExcludedAbnormal=1)
        vial_signals = inv.Signals(vial)
        self.assertFalse(vial_signals["restock"])
        self.assertFalse(vial_signals["lower"])
        self.assertNotIn("可买", inv.DecisionCells(vial)["badges"])
        self.assertIn("异常已排除", inv.TargetCells(vial)["sub"])
        self.assertNotIn("追价抬成本", inv.TargetCells(vial)["sub"])

        # 可补货只用 craftTarget：仅 resaleTarget 达标时只出可倒卖，不得混出可补货。
        resale_only = self.row(10, "仅转卖达标", currentPriceState="fresh", weightedAverage=80,
                               currentPrice=90, craftTarget=80, resaleTarget=120,
                               target=120, targetSource="resale")
        resale_signals = inv.Signals(resale_only)
        self.assertFalse(resale_signals["restock"])
        self.assertTrue(resale_signals["resale"])
        self.assertEqual(resale_signals["buyLabel"], "可倒卖")
        resale_cells = inv.DecisionCells(resale_only)
        self.assertIn("[可倒卖]", resale_cells["badges"])
        self.assertNotIn("可补货", resale_cells["badges"])

    @staticmethod
    def row(item_id, name, **changes):
        return TrustToday025Tests.lua_table_row(item_id, name, **changes)

    @staticmethod
    def lua_table_row(item_id, name, **changes):
        # 通过当前实例的动态 helper 创建：保留在测试实例上的 lua 引用由 row_for 提供。
        raise NotImplementedError

    # 4) 旧价/异常价不进入备料机会或今日 Top3
    def test_stale_and_outlier_prices_do_not_generate_inventory_or_today_opportunities(self):
        self.lua.execute(r"""
            basePM = {
                ah = "horde",
                meta = { snapshotText = "2026-12-19 12:00:00", snapshotAt = testNow - 8 * 86400,
                    snapshotFresh = false,
                    counts = { total = 3, priced = 3, usable = 0, stale = 1, outlier = 0, missing = 0 } },
                [13468] = { p = 1000, q = 20, src = "scan", t = testNow },
                [300] = { p = 200, q = 20, src = "scan", t = testNow },
                [200] = { p = 5000, q = 10, src = "scan", t = testNow - 25 * 3600 },
            }
            invFresh = { items = {
                { itemID = 13468, name = "黑莲花", physical = 10, ledger = 10, difference = 0,
                  costComplete = true, weightedAverage = 100, holdingCost = 1000 },
                { itemID = 300, name = "其他材料", physical = 10, ledger = 10, difference = 0,
                  costComplete = true, weightedAverage = 100, holdingCost = 1000 },
            } }
            staleResult = ns.TodayOpportunities(basePM, invFresh, { now = testNow })
        """)
        stale = self.lua.globals().staleResult
        self.assertTrue(stale["empty"])
        self.assertEqual(stale["count"], 0)
        self.assertEqual(stale["reason"], "stale")
        self.assertIn("先开拍卖行刷新行情", stale["message"])
        self.assertIn("快照时间", stale["message"])
        self.assertIn("8 天前", stale["message"])

        self.lua.execute(r"""
            outlierPM = {
                ah = "horde",
                meta = { snapshotText = "2026-12-27 11:00:00", snapshotAt = testNow - 3600,
                    snapshotFresh = true,
                    counts = { total = 3, priced = 3, usable = 0, stale = 0, outlier = 1, missing = 0 } },
                [13468] = { p = 1000, q = 20, src = "scan", t = testNow },
                [300] = { p = 200, q = 20, src = "scan", t = testNow },
                [200] = { p = 5000, q = 10, src = "scan", t = testNow, ref = 100 },
            }
            outlierResult = ns.TodayOpportunities(outlierPM, invFresh, { now = testNow })
        """)
        outlier = self.lua.globals().outlierResult
        self.assertTrue(outlier["empty"])
        self.assertEqual(outlier["reason"], "outlier")
        self.assertIn("异常价", outlier["message"])
        self.assertIn("先开拍卖行刷新行情", outlier["message"])

        # 全部库存成本覆盖时，原料旧价不阻塞机会；未覆盖的缺料仍要求新鲜非旧价市价。
        self.lua.execute(r"""
            WuxianCraftData = {
                schemaVersion = 2, feeRate = 0.05,
                items = { [910] = { name = "覆盖成品", q = 2 }, [911] = { name = "覆盖原料", q = 1 } },
                markets = {
                    horde = { market = "forever.pvp.horde.cn", observedCst = "2026-12-27 11:00:00", items = {
                        [910] = { p = 5000, qty = 10, tv = 100000, tr = 90 },
                        [911] = { p = 1000, qty = 20, tr = 90 },
                    } },
                    alliance = { market = "forever.pvp.alliance.cn", observedCst = "2026-12-27 11:00:00", items = {} },
                    neutral = { market = "forever.pvp.neutral.cn", observedCst = "2026-12-27 11:00:00", items = {} },
                },
                rows = {
                    { item = 910, name = "覆盖成品", recipe = "覆盖成品", q = 2, sk = 171, prof = "炼金术",
                      sp = 0, y = 1, g = 2, out = 1, spec = "", reags = { {911, 2} }, prods = { {910, 1} } },
                },
                vendors = {},
            }
            reagentStalePM = {
                ah = "horde",
                meta = { snapshotText = "2026-12-27 11:00:00", snapshotAt = testNow - 3600,
                    snapshotFresh = true,
                    counts = { total = 2, priced = 2, usable = 1, stale = 1, outlier = 0, missing = 0 } },
                [910] = { p = 5000, q = 10, src = "scan", t = testNow },
                [911] = { p = 1000, q = 20, src = "scan", t = testNow - 25 * 3600 },
            }
            invFullCover = { items = {
                { itemID = 911, name = "覆盖原料", physical = 10, ledger = 10, difference = 0,
                  costComplete = true, weightedAverage = 100, holdingCost = 1000 },
            } }
            invShortCover = { items = {
                { itemID = 911, name = "覆盖原料", physical = 1, ledger = 1, difference = 0,
                  costComplete = true, weightedAverage = 100, holdingCost = 100 },
            } }
            coveredStaleResult = ns.TodayOpportunities(reagentStalePM, invFullCover, { now = testNow })
            shortStaleResult = ns.TodayOpportunities(reagentStalePM, invShortCover, { now = testNow })
        """)
        covered = self.lua.globals().coveredStaleResult
        self.assertEqual((covered["count"], covered["trustedCount"]), (1, 1))
        covered_item = covered["items"][1]
        self.assertEqual(covered_item["name"], "覆盖成品")
        self.assertEqual(covered_item["confidence"], "trusted")
        self.assertTrue(covered_item["trusted"])
        self.assertFalse(covered_item["lowConfidence"])
        self.assertEqual(covered_item["costBasis"], "按现有库存成本")
        self.assertEqual(covered_item["focusItemID"], 911)
        self.assertAlmostEqual(covered_item["unitCost"], 200)
        self.assertAlmostEqual(covered_item["unitProfit"], 4550)
        self.assertIsNone(covered_item["marketReplacementCost"])
        self.assertIsNone(covered_item["missingText"])
        short = self.lua.globals().shortStaleResult
        self.assertTrue(short["empty"])
        self.assertEqual(short["count"], 0)
        self.assertEqual(short["reason"], "stale")
        self.assertIn("先开拍卖行刷新行情", short["message"])

    # 5) 今日 Top3：跨职业、库存可做 N 件、缺料/未跟踪、trial 补位与空状态
    def install_today_fixture(self, trial_mode=False):
        self.lua.execute(r"""
            WuxianCraftData = {
                schemaVersion = 2, feeRate = 0.05,
                items = {
                    [101] = { name = "成品甲", q = 2 }, [102] = { name = "成品乙", q = 2 },
                    [103] = { name = "成品丙", q = 2 }, [104] = { name = "成品丁", q = 2 },
                    [105] = { name = "成品戊", q = 2 },
                    [201] = { name = "材料A", q = 1 }, [202] = { name = "材料B", q = 1 },
                    [203] = { name = "材料C", q = 1 }, [204] = { name = "材料D", q = 1 },
                    [205] = { name = "材料E", q = 1 },
                },
                markets = {
                    horde = { market = "forever.pvp.horde.cn", observedCst = "2026-12-27 11:00:00", items = {
                        [101] = { p = 1000, qty = 1000, tv = 100000, tr = 100 },
                        [102] = { p = 2000, qty = 1000, tv = 100000, tr = 100 },
                        [103] = { p = 2500, qty = 1000, tv = 100000, tr = 100 },
                        [105] = { p = 800, qty = 1000, tv = 100000, tr = 100 },
                    } },
                    alliance = { market = "forever.pvp.alliance.cn", observedCst = "2026-12-27 11:00:00", items = {} },
                    neutral = { market = "forever.pvp.neutral.cn", observedCst = "2026-12-27 11:00:00", items = {} },
                },
                rows = {
                    { item = 101, name = "成品甲", recipe = "配方甲", q = 2, sk = 171, prof = "炼金术", sp = 1001,
                      y = 1, g = 2, out = 2, spec = "", reags = { {201, 2} }, prods = { {101, 2} } },
                    { item = 102, name = "成品乙", recipe = "配方乙", q = 2, sk = 197, prof = "裁缝", sp = 1002,
                      y = 1, g = 2, out = 1, spec = "", reags = { {201, 1}, {202, 1}, {203, 1} }, prods = { {102, 1} } },
                    { item = 103, name = "成品丙", recipe = "配方丙", q = 2, sk = 164, prof = "锻造", sp = 1003,
                      y = 1, g = 2, out = 1, spec = "", reags = { {204, 1} }, prods = { {103, 1} } },
                    { item = 104, name = "成品丁", recipe = "配方丁", q = 2, sk = 171, prof = "炼金术", sp = 1004,
                      y = 1, g = 2, out = 1, spec = "", reags = { {201, 1} }, prods = { {104, 1} } },
                    { item = 105, name = "成品戊", recipe = "配方戊", q = 2, sk = 333, prof = "附魔", sp = 1005,
                      y = 1, g = 2, out = 1, spec = "", reags = { {205, 1} }, prods = { {105, 1} } },
                },
                vendors = {},
            }
            todayPM = {
                ah = "horde",
                meta = { snapshotText = "2026-12-27 11:00:00", snapshotAt = testNow - 3600,
                    snapshotFresh = true,
                    counts = { total = 10, priced = 10, usable = 10, stale = 0, outlier = 0, missing = 0 } },
                [101] = { p = 1000, q = 1000, src = "scan", t = testNow },
                [102] = { p = 2000, q = 1000, src = "scan", t = testNow },
                [103] = { p = 2500, q = 1000, src = "scan", t = testNow },
                [104] = { p = 1500, q = 1000, src = "scan", t = testNow },
                [105] = { p = 800, q = 1000, src = "scan", t = testNow },
                [201] = { p = 300, q = 1000, src = "scan", t = testNow },
                [202] = { p = 100, q = 1000, src = "scan", t = testNow },
                [203] = { p = 50, q = 1000, src = "scan", t = testNow },
                [204] = { p = 150, q = 1000, src = "scan", t = testNow },
                [205] = { p = 100, q = 1000, src = "scan", t = testNow },
            }
            todayInv = { items = {
                { itemID = 201, name = "材料A", physical = 10, ledger = 10, difference = 0,
                  costComplete = true, weightedAverage = 100, holdingCost = 1000 },
                { itemID = 202, name = "材料B", physical = 0, ledger = 0, difference = 0,
                  costComplete = true, weightedAverage = 50, holdingCost = 0 },
                { itemID = 204, name = "材料D", physical = 5, ledger = 5, difference = 0,
                  costComplete = true, weightedAverage = 200, holdingCost = 1000 },
            } }
        """)
        if trial_mode:
            self.lua.execute(r"""
                WuxianCraftData.markets.horde.items[102].tv = nil
                WuxianCraftData.markets.horde.items[105].tv = nil
            """)

    def test_today_top3_cross_professions_stock_pieces_missing_and_untracked(self):
        self.install_today_fixture(trial_mode=False)
        self.lua.execute("top3 = ns.TodayOpportunities(todayPM, todayInv, { now = testNow })")
        result = self.lua.globals().top3
        self.assertEqual(result["count"], 3)
        self.assertEqual(result["trustedCount"], 3)
        self.assertEqual(result["trialCount"], 0)
        self.assertEqual(result["snapshotAgeText"], "1 小时前")
        items = [result["items"][i] for i in range(1, 4)]
        self.assertEqual([item["name"] for item in items], ["成品丙", "成品甲", "成品乙"])
        self.assertEqual([item["profName"] for item in items], ["锻造", "炼金术", "裁缝"])
        self.assertEqual([item["confidence"] for item in items], ["trusted", "trusted", "trusted"])
        self.assertEqual([item["stockDoable"] for item in items], [True, True, False])
        # 去备料定位：优先第一条缺料（202），否则第一条库存已跟踪原料（204/201）。
        self.assertEqual([item["focusItemID"] for item in items], [204, 201, 202])

        metal, potion, cloth = items
        self.assertEqual((metal["craftable"], metal["craftOps"]), (5, 5))
        self.assertEqual(metal["costBasis"], "按现有库存成本")
        self.assertEqual(metal["marketReplacementCost"], 150)
        self.assertAlmostEqual(metal["unitProfit"], 2175)
        self.assertAlmostEqual(metal["batchProfit"], 2175 * 5)
        self.assertEqual((metal["price"], metal["priceAgeText"]), (2500, "刚刚"))
        self.assertIn("扫描", metal["priceSourceLabel"])

        self.assertEqual((potion["craftable"], potion["craftOps"]), (10, 5))
        self.assertEqual(potion["costBasis"], "按现有库存成本")
        self.assertEqual(potion["marketReplacementCost"], 300)
        self.assertAlmostEqual(potion["unitProfit"], 850)
        self.assertAlmostEqual(potion["batchProfit"], 850 * 5 * 2)

        self.assertEqual(cloth["stockDoable"], False)
        self.assertEqual((cloth["craftable"], cloth["craftOps"]), (0, 0))
        self.assertEqual(cloth["costBasis"], "按现有库存成本 + 补料市价")
        self.assertEqual(cloth["marketReplacementCost"], 450)
        self.assertAlmostEqual(cloth["unitProfit"], 1650)
        missing = {m["name"]: (m["need"], m["tracked"]) for m in cloth["missing"].values()}
        self.assertEqual(missing, {"材料B": (1, True), "材料C": (1, False)})
        self.assertEqual([name for name in cloth["untracked"].values()], ["材料C"])
        self.assertIn("材料C", cloth["missingText"])
        self.assertIn("材料C", cloth["untrackedText"])

        # 第 4 条可信（成品戊）与低置信度试单（成品丁）都不挤进 3 条。
        selected_names = [item["name"] for item in items]
        self.assertNotIn("成品戊", selected_names)
        self.assertNotIn("成品丁", selected_names)

        # 卡片文案：可做 N 件、缺料/未跟踪、市价重置/现价/年龄。
        self.lua.execute(r"""
            reportFixture = {
                today = { count = 0, quantity = 0, net = 0, knownProfit = 0, costComplete = true },
                week = { count = 0, quantity = 0, net = 0, knownProfit = 0, costComplete = true },
                all = { count = 0, quantity = 0, net = 0, knownProfit = 0, costComplete = true },
                sales = {}, skus = {}, inventory = {}, staleDays = 30,
                costCoverage = { knownQuantity = 0, unknownQuantity = 0, pct = nil },
                unknownCostSkus = {}, unknownCostSkuCount = 0,
                salesSync = { available = false, source = "—", text = "最近自动同步：本次会话尚未同步" },
            }
            invEmpty = { items = {} }
            ns.GetBusinessReadOnlyReport = function() return reportFixture end
            ns.GetInventoryReadOnlyReport = function() return invEmpty end
            ns.GetProductionReadOnlyReport = function() return { runs = {} } end
            ns.TodayOpportunities = function() return top3 end
        """)
        self.command("today")
        frame = self.ns.window.todayFrame
        title = self.text(frame.cards[1].title)
        line1 = self.text(frame.cards[1].line1)
        line2 = self.text(frame.cards[1].line2)
        line3 = self.text(frame.cards[1].line3)
        self.assertIn("[可信] 成品丙", title)
        self.assertIn("可做 5 件", line1)
        self.assertIn("按现有库存成本", line1)
        self.assertIn("单件净利", line2)
        self.assertIn("市价重置", line3)
        self.assertIn("现价", line3)
        self.assertIn("扫", line3)
        self.assertEqual(metal["priceAgeText"], "刚刚")
        third1 = self.text(frame.cards[3].line1)
        self.assertIn("可做 0 件", third1)
        self.assertIn("缺料：", third1)
        self.assertIn("材料", third1)
        self.assertEqual(cloth["untrackedText"], "未跟踪：材料C")
        self.assertIn("材料C×1", cloth["missingText"])

        # 卡片「去备料」必须传入 opportunity 的 focusItemID，而不是产物 itemID。
        self.lua.execute(r"""
            focusCalls = {}
            ns.FocusInventoryItem = function(id) focusCalls[#focusCalls + 1] = id; return true end
        """)
        self.click(frame.cards[1].stock)
        self.click(frame.cards[3].stock)
        self.assertEqual(list(self.lua.globals().focusCalls.values()), [204, 202])

    def test_today_trial_filler_and_stale_outlier_empty_state(self):
        self.install_today_fixture(trial_mode=True)
        self.lua.execute("trial3 = ns.TodayOpportunities(todayPM, todayInv, { now = testNow })")
        result = self.lua.globals().trial3
        self.assertEqual(result["count"], 3)
        self.assertEqual(result["trustedCount"], 2)
        self.assertEqual(result["trialCount"], 1)
        names = [result["items"][i]["name"] for i in range(1, 4)]
        self.assertEqual(names, ["成品丙", "成品甲", "成品丁"])
        trial = result["items"][3]
        self.assertEqual(trial["confidence"], "trial")
        self.assertFalse(trial["trusted"])
        self.assertTrue(trial["lowConfidence"])

        # 低置信度不足 3 条的试单不会被伪装成可信；空状态给出快照年龄与下一步。
        self.lua.execute(r"""
            stalePM2 = {
                ah = "horde",
                meta = { snapshotText = "2026-12-19 12:00:00", snapshotAt = testNow - 8 * 86400,
                    snapshotFresh = false,
                    counts = { total = 9, priced = 9, usable = 0, stale = 9, outlier = 0, missing = 0 } },
            }
            for id, rec in pairs(todayPM) do
                if type(id) == "number" then
                    stalePM2[id] = { p = rec.p, q = rec.q, src = "gg", observedCst = "2026-12-19 12:00:00" }
                end
            end
            stale2 = ns.TodayOpportunities(stalePM2, todayInv, { now = testNow })
            outlierPM2 = {
                ah = "horde",
                meta = { snapshotText = "2026-12-27 11:00:00", snapshotAt = testNow - 3600,
                    snapshotFresh = true,
                    counts = { total = 9, priced = 9, usable = 0, stale = 0, outlier = 9, missing = 0 } },
            }
            for id, rec in pairs(todayPM) do
                if type(id) == "number" then
                    outlierPM2[id] = { p = rec.p * 1000, q = rec.q, src = "scan", t = testNow, ref = rec.p }
                end
            end
            outlier2 = ns.TodayOpportunities(outlierPM2, todayInv, { now = testNow })
        """)
        stale = self.lua.globals().stale2
        self.assertTrue(stale["empty"])
        self.assertEqual(stale["reason"], "stale")
        self.assertEqual(stale["message"].count("先开拍卖行刷新行情"), 1)
        self.assertIn("8 天前", stale["message"])
        self.assertIn("快照时间", stale["message"])
        outlier = self.lua.globals().outlier2
        self.assertTrue(outlier["empty"])
        self.assertEqual(outlier["reason"], "outlier")
        self.assertIn("异常价", outlier["message"])

    # 6) 最赚/低可信口径一致
    def test_most_profitable_and_low_confidence_are_consistent(self):
        ns = self.ns
        missing_tv = ns.CalculateConservative(self.record(
            cost=100, revenue=1000, price=1000, qty=1000, out=1, fee=0.05,
            du=100, stock=1000, rank=100, known=True))
        self.assertFalse(missing_tv["trusted"])
        self.assertTrue(missing_tv["lowConfidence"])
        self.assertIsNone(missing_tv["daily"])
        self.assertEqual(missing_tv["trial"], 1)

        zero_tv = ns.CalculateConservative(self.record(
            cost=100, revenue=1000, price=1000, qty=1000, out=1, fee=0.05,
            du=None, stock=1000, rank=100, tv=0, known=True))
        self.assertTrue(zero_tv["lowConfidence"])
        self.assertEqual(zero_tv["trial"], 0)
        self.assertEqual(zero_tv["reason"], "咕咕24h无成交")

        trusted = ns.CalculateConservative(self.record(
            cost=100, revenue=1000, price=1000, qty=1000, out=1, fee=0.05,
            du=100, stock=1000, rank=100, tv=100000, known=True))
        self.assertTrue(trusted["trusted"])
        self.assertFalse(trusted["lowConfidence"])
        self.assertGreater(trusted["daily"], 0)

        summary = ns.Dashboard.CraftSummary(self.lua.table(
            self.record(name="低可信高利润", trusted=False, lowConfidence=True, profit=999999, consDaily=888888),
            self.record(name="trusted但低可信", trusted=True, lowConfidence=True, profit=999999, consDaily=888888),
            self.record(name="可信", trusted=True, lowConfidence=False, profit=500, consDaily=100),
        ))
        self.assertEqual(summary["trustedCount"], 1)
        self.assertEqual(summary["profitBest"]["name"], "可信")
        self.assertEqual(summary["dailyBest"]["name"], "可信")
        self.assertEqual(summary["maxDaily"], 100)
        empty = ns.Dashboard.CraftSummary(self.lua.table(
            self.record(name="低可信", trusted=False, lowConfidence=True, profit=900, consDaily=None)))
        self.assertIsNone(empty["profitBest"])
        self.assertIsNone(empty["dailyBest"])
        self.assertEqual(empty["trustedCount"], 0)

        # 低可信行在悬停卡片中统一显示“数据不足”，不出现“保守日利 —”。
        self.lua.execute(r"""
            lowRow = { trusted = false, lowConfidence = true, profit = 900, consDaily = nil,
                consReason = "缺咕咕成交数据", trial = 1, trialItems = 1,
                cost = 100, revenue = 1100, price = 1000, qty = 100, tv = nil, rank = 0,
                consUnits = 1, consPrice = 1000, consProfit = 100, r = {
                    item = 999, name = "低可信", recipe = "低可信", prof = "炼金术", out = 1,
                    reags = {}, prods = { {999, 1} } }, ah = "horde", known = true, bad = false,
                priceQuality = { state = "fresh", sourceName = "扫描", sourceLabel = "扫描 · 刚刚", ageText = "刚刚" },
            }
            lowSummary = ns.Dashboard.CraftSummary({ lowRow })
            ns.ShowRowTooltip({}, lowRow, {})
            local c = ns.card
            local parts = {}
            for i = 1, (c._ti or 0) do parts[#parts + 1] = c.texts[i].fs:GetText() end
            lowTooltip = table.concat(parts, "\n")
        """)
        self.assertIsNone(self.lua.globals().lowSummary["profitBest"])
        low_tooltip = as_text(self.lua.globals().lowTooltip)
        self.assertIn("数据不足", low_tooltip)
        self.assertNotIn("保守日利 —", low_tooltip)

    # 7) 138 条待核对合并为 1 条待处理动作；今日目标可改并持久化
    def test_today_merges_138_stock_todos_and_target_persists(self):
        rows = []
        for index in range(1, 139):
            rows.append(self.lua.table(
                itemID=index, name="原料%d" % index, physical=None, ledger=0, difference=None,
                costComplete=False, holdingCost=None, knownCost=None, conservativeValue=None,
                unknownCostQuantity=0, weightedAverage=None, quality=1))
        self.lua.globals().inventoryFixture = self.lua.table(items=self.lua.table(*rows), total=138)
        self.lua.execute("ns.GetInventoryReadOnlyReport = function() return inventoryFixture end")
        self.lua.execute("ns.inventoryBankLoaded = false")
        self.assertEqual(self.ns.GetTodayTarget(), 10000000)

        self.command("today")
        frame = self.ns.window.todayFrame
        row1 = self.text(frame.todoRows[1].label)
        self.assertIn("打开银行完成实盘核对（138 项）", row1)
        self.assertIn("合并为 1 条可执行动作", row1)
        self.assertEqual(self.text(frame.todoRows[1].button), "去备料")
        self.assertEqual(len(frame.todoRows), 3, "138 items must not become 138 rows")
        self.assertNotIn("138 项", self.text(frame.todoCount))
        self.assertIn("可执行动作 2 项", self.text(frame.todoCount))

        self.lua.execute("ns.inventoryBankLoaded = true")
        self.ns.Render()
        row1b = self.text(frame.todoRows[1].label)
        self.assertIn("核对实盘差异（138 项）", row1b)
        self.assertIn("合并为 1 条", row1b)

        # 目标默认 1000 金；可编辑、校验、持久化到 DB，并驱动进度 KPI。
        frame = self.ns.window.todayFrame
        self.assertEqual(self.text(frame.targetInput), "1000")
        frame.targetInput.SetText(frame.targetInput, "2500.5")
        self.click(frame.targetButton)
        frame = self.ns.window.todayFrame
        self.assertEqual(self.ns.GetTodayTarget(), 25005000)
        self.assertEqual(self.ns.GetDB()["todayTarget"], 25005000)
        self.assertIn("今日净回款 · 目标2500金50银", self.text(frame.kpis[1].title))
        self.assertEqual(self.text(frame.targetInput), "2500.5")
        bad = self.ns.SetTodayTargetGold("abc")
        self.assertFalse(first(bad))
        self.assertEqual(self.ns.GetTodayTarget(), 25005000)
        too_small = self.ns.SetTodayTarget(50)
        self.assertFalse(first(too_small))
        self.assertEqual(self.ns.GetTodayTarget(), 25005000)

        # 目标输入框有焦点时，Render 不得覆盖玩家正在输入的内容。
        self.lua.execute(r"""
            local frame = ns.window.todayFrame
            frame.targetInput.SetText(frame.targetInput, "777")
            frame.targetInput.HasFocus = function() return true end
        """)
        self.ns.Render()
        self.assertEqual(self.text(self.ns.window.todayFrame.targetInput), "777")
        self.lua.execute("ns.window.todayFrame.targetInput.HasFocus = nil")
        self.ns.Render()
        self.assertEqual(self.text(self.ns.window.todayFrame.targetInput), "2500.5")

    # 8) 周口径统一 + 7 天趋势时间窗/文案 + ref 使用
    def test_natural_week_and_trend_window_and_ref_display(self):
        s_today = local_ts(2026, 12, 27, 1, 0, 0)
        s_yesterday = local_ts(2026, 12, 26, 23, 30, 0)
        s_six_days = local_ts(2026, 12, 21, 0, 30, 0)
        s_seven_days = local_ts(2026, 12, 20, 23, 30, 0)
        s_tomorrow = local_ts(2026, 12, 28, 0, 30, 0)
        for name, value in (("sToday", s_today), ("sYesterday", s_yesterday), ("sSix", s_six_days),
                            ("sSeven", s_seven_days), ("sTomorrow", s_tomorrow)):
            self.lua.globals()[name] = value
        self.lua.execute(r"""
            sales = {
                { time = sToday, quantity = 1, gross = 1100, fee = 100, net = 1000, knownCOGS = 500, unknownQuantity = 0 },
                { time = sYesterday, quantity = 1, gross = 1200, fee = 100, net = 1100, knownCOGS = 500, unknownQuantity = 0 },
                { time = sSix, quantity = 1, gross = 1300, fee = 100, net = 1200, knownCOGS = 500, unknownQuantity = 0 },
                { time = sSeven, quantity = 1, gross = 1400, fee = 100, net = 1300, knownCOGS = 500, unknownQuantity = 0 },
                { time = sTomorrow, quantity = 1, gross = 1500, fee = 100, net = 1400, knownCOGS = 500, unknownQuantity = 0 },
            }
            todaySum = ns.Business.SummarizeSales(sales, "today", testNow)
            weekSum = ns.Business.SummarizeSales(sales, "week", testNow)
            calendar = ns.Business.CalendarReport(sales, testNow, 7)
        """)
        today = self.lua.globals().todaySum
        week = self.lua.globals().weekSum
        calendar = self.lua.globals().calendar
        self.assertEqual((today["count"], today["net"]), (1, 1000))
        self.assertEqual((week["count"], week["net"], week["quantity"]), (3, 3300, 3))
        self.assertEqual((calendar["week"]["count"], calendar["week"]["net"]), (3, 3300))
        self.assertEqual(calendar["previousWeek"]["count"], 1)
        self.assertTrue(calendar["days"][7]["today"])

        # TrendOf：仅使用最近 7×24h 时间窗样本；旧样本不混入。
        now = self.base_now
        self.lua.execute(r"""
            local db = ns.GetDB()
            local bucket = db.hist.horde
            if type(bucket) ~= "table" then bucket = {}; db.hist.horde = bucket end
            bucket[555] = {
                { t = testNow - 9 * 86400, p = 100, q = 10 },
                { t = testNow - 8 * 86400, p = 110, q = 10 },
                { t = testNow - 6 * 86400, p = 120, q = 10 },
                { t = testNow - 2 * 86400, p = 130, q = 12 },
                { t = testNow - 3600, p = 140, q = 14 },
            }
            trend555 = ns.TrendOf(555, "horde", testNow)
            bucket[556] = {
                { t = testNow - 9 * 86400, p = 100, q = 10 },
                { t = testNow - 8 * 86400, p = 110, q = 10 },
                { t = testNow - 3600, p = 140, q = 14 },
            }
            oldOnlyTrend = ns.TrendOf(556, "horde", testNow)
            exposedTrend = exposes.trend({ item = 555, ah = "horde" })
        """)
        trend = self.lua.globals().trend555
        self.assertEqual((trend["windowCount"], trend["scanCount"], trend["n"]), (3, 5, 2))
        self.assertEqual(trend["windowDays"], 7)
        self.assertEqual(trend["windowStart"], now - 7 * 86400)
        self.assertEqual([s["p"] for s in trend["samples"].values()], [120, 130, 140])
        self.assertAlmostEqual(trend["priceChg"], (140 - 130) / 130 * 100)
        self.assertAlmostEqual(trend["priceVsAvg"], (140 - 125) / 125 * 100)
        self.assertIsNone(self.lua.globals().oldOnlyTrend)
        exposed = self.lua.globals().exposedTrend
        self.assertEqual((exposed["trend"]["windowCount"], exposed["trend"]["scanCount"]), (3, 5))
        self.assertEqual(len(list(exposed["trend"]["samples"].values())), 3)

        # 7 日参考 ref 与时间窗样本进入悬停卡。
        self.lua.execute(r"""
            WuxianCraftData = {
                schemaVersion = 2, feeRate = 0.05,
                items = { [108] = { name = "参考测试", q = 2 }, [208] = { name = "参考材料", q = 1 } },
                markets = {
                    horde = { market = "forever.pvp.horde.cn", observedCst = "2026-12-27 11:00:00", items = {
                        [108] = { p = 1000, qty = 100, ref = 900, tv = 100000, tr = 100 },
                        [208] = { p = 100, qty = 100, ref = 90, tv = 100000, tr = 100 },
                    } },
                    alliance = { market = "forever.pvp.alliance.cn", observedCst = "2026-12-27 11:00:00", items = {} },
                    neutral = { market = "forever.pvp.neutral.cn", observedCst = "2026-12-27 11:00:00", items = {} },
                },
                rows = {
                    { item = 108, name = "参考测试", recipe = "参考测试", q = 2, sk = 171, prof = "炼金术",
                      sp = 1001, y = 1, g = 2, out = 1, spec = "", reags = { {208, 1} }, prods = { {108, 1} } },
                },
                vendors = {},
            }
            local db = ns.GetDB()
            local bucket = db.hist.horde
            if type(bucket) ~= "table" then bucket = {}; db.hist.horde = bucket end
            bucket[108] = {
                { t = testNow - 9 * 86400, p = 700, q = 10 },
                { t = testNow - 8 * 86400, p = 750, q = 10 },
                { t = testNow - 2 * 86400, p = 800, q = 10 },
                { t = testNow - 3600, p = 900, q = 12 },
            }
            local pm = ns.GetPriceMap("horde")
            local ev = ns.EvalAll(pm, "horde")
            local target
            for _, item in ipairs(ev) do if item.r.item == 108 then target = item end end
            ns.ShowRowTooltip({}, target, pm)
            local c = ns.card
            local parts = { c.title:GetText() }
            for i = 1, (c._ti or 0) do parts[#parts + 1] = c.texts[i].fs:GetText() end
            refTooltip = table.concat(parts, "\n")
            refValue = target.ref
        """)
        tooltip = as_text(self.lua.globals().refTooltip)
        self.assertEqual(self.lua.globals().refValue, 900)
        self.assertIn("7日参考", tooltip)
        self.assertIn("9银", tooltip)
        self.assertIn("近7天趋势 · 2 次扫描（总 4 次）", tooltip)
        self.assertIn("最近同步", tooltip)

    # 9) 销售同步时间/结果、成本覆盖、未知成本 SKU Top3
    def test_sales_sync_observation_coverage_and_unknown_sku_top(self):
        self.lua.execute(r"""
            WuxianCraftData.items[1001] = { name = "未知甲", q = 2 }
            WuxianCraftData.items[1002] = { name = "未知乙", q = 2 }
            WuxianCraftData.items[1003] = { name = "未知丙", q = 2 }
            WuxianCraftData.items[1004] = { name = "未知丁", q = 2 }
            local char = ns.GetBusinessChar()
            local sales = char.sales
            local function sale(itemID, quantity, gross, fee, net, knownCOGS, unknown)
                return { itemID = itemID, quantity = quantity, gross = gross, fee = fee, net = net,
                    knownCOGS = knownCOGS, unknownQuantity = unknown, time = testNow,
                    costComplete = unknown == 0, profit = unknown == 0 and (net - knownCOGS) or nil,
                    knownProfit = net - knownCOGS }
            end
            sales[1] = sale(13468, 4, 110000, 10000, 100000, 60000, 0)
            sales[2] = sale(1001, 2, 50100, 100, 50000, 0, 2)
            sales[3] = sale(1002, 3, 40100, 100, 40000, 0, 3)
            sales[4] = sale(1003, 1, 30100, 100, 30000, 0, 1)
            sales[5] = sale(1004, 5, 20100, 100, 20000, 0, 5)
            ns.businessAutoSync = {
                at = testNow - 1800, ok = true, source = "Journalator+TSM", trigger = "event",
                added = 1, failed = 0,
                journalator = { ok = true, added = 1 }, tsm = { ok = true, added = 0 },
            }
            ns.businessAutoSyncText = "自动同步成功"
            reportFixture = ns.GetBusinessReadOnlyReport()
        """)
        report = self.lua.globals().reportFixture
        sync = report["salesSync"]
        self.assertTrue(sync["available"])
        self.assertTrue(sync["ok"])
        self.assertEqual(sync["timeText"], "12-27 11:30")
        self.assertEqual(sync["ageText"], "30 分钟前")
        self.assertEqual(sync["source"], "Journalator+TSM")
        self.assertEqual(report["costCoverage"]["knownQuantity"], 4)
        self.assertEqual(report["costCoverage"]["unknownQuantity"], 11)
        self.assertAlmostEqual(report["costCoverage"]["pct"], 4 / 15 * 100)
        self.assertEqual(report["unknownCostSkuCount"], 4)
        self.assertEqual([row["name"] for row in report["unknownCostSkus"].values()],
                         ["未知甲", "未知乙", "未知丙", "未知丁"])
        self.assertTrue(all(row["label"] == "成本未知" for row in report["unknownCostSkus"].values()))

        self.lua.execute(r"""
            invEmpty = { items = {} }
            ns.GetInventoryReadOnlyReport = function() return invEmpty end
            ns.GetBusinessReadOnlyReport = function() return reportFixture end
            ns.GetBusinessReport = function() return reportFixture end
        """)
        self.command("today")
        today = self.ns.window.todayFrame
        status = self.text(today.status)
        self.assertIn("最近自动同步 12-27 11:30", status)
        self.assertIn("成功", status)
        self.assertIn("Journalator+TSM", status)
        todo3 = self.text(today.todoRows[3].label)
        self.assertIn("成本覆盖 26.7%（已知4/未知11件）", todo3)
        self.assertIn("未知成本SKU 4个", todo3)
        self.assertIn("未知甲", todo3)
        self.assertIn("未知乙", todo3)
        self.assertIn("未知丙", todo3)
        self.assertIn("成本未知", todo3)
        self.assertNotIn("未知丁", todo3)

        self.command("review")
        review = self.ns.window.reviewFrame
        self.assertIn("近7自然日净回款", self.text(review.kpis[1].title))
        self.assertIn("近7自然日", self.text(review.summaries[1]))
        self.assertIn("最近自动同步 12-27 11:30", self.text(review.status))
        quality = self.text(review.quality)
        self.assertIn("数据质量", quality)
        self.assertIn("成本覆盖 26.7%（已知4/未知11件）", quality)
        self.assertIn("未知成本SKU 4个", quality)
        self.assertIn("Top：", quality)
        self.assertIn("成本未知", quality)
        self.assertNotIn("未知丁", quality)

    # 11) 选品悬停库存/最近FIFO成本/最近销售/亏损与成本警告；商人种子/实测/旧价降级
    def test_craft_insight_and_vendor_seed_measured_stale_states(self):
        self.lua.execute(r"""
            prodFixture = { runs = {
                { id = 1, itemID = 200, time = testNow - 7200, quantity = 2,
                  unitCost = 6000, costComplete = true },
                { id = 2, itemID = 200, time = testNow - 600, quantity = 1,
                  unitCost = nil, costComplete = false },
            } }
            bizFixture = { sales = {
                { itemID = 200, time = testNow - 1800, quantity = 2, gross = 1000,
                  net = 950, profit = -50, costComplete = true },
            } }
            invFixture = { items = {
                { itemID = 13468, name = "黑莲花", physical = 10, ledger = 10,
                  costComplete = true, weightedAverage = 100 },
                { itemID = 300, name = "其他材料", physical = 10, ledger = 10,
                  costComplete = true, weightedAverage = 100 },
            } }
            ns.GetProductionReadOnlyReport = function() return prodFixture end
            ns.GetBusinessReadOnlyReport = function() return bizFixture end
            ns.GetInventoryReadOnlyReport = function() return invFixture end
            local r = WuxianCraftData.rows[1]
            insight = ns.CraftInsight(200, { p = 5000 }, { r = r, price = 5000 })
            local pm = ns.GetPriceMap("horde")
            local target
            for _, e in ipairs(ns.EvalAll(pm, "horde")) do
                if e.r.item == 200 then target = e end
            end
            ns.ShowRowTooltip({}, target, pm)
            local c = ns.card
            local parts = {}
            for i = 1, (c._ti or 0) do parts[#parts + 1] = c.texts[i].fs:GetText() end
            insightTooltip = table.concat(parts, "\n")
        """)
        insight = self.lua.globals().insight
        self.assertEqual((insight["craftable"], insight["craftOps"]), (3, 3))
        self.assertEqual(insight["latestRun"]["id"], 2)
        self.assertEqual(insight["latestCompleteRun"]["id"], 1)
        self.assertEqual(insight["latestCompleteRunAgeText"], "2 小时前")
        self.assertEqual(insight["lastSaleAgeText"], "30 分钟前")
        self.assertTrue(insight["warnCost"])
        self.assertTrue(insight["warnLoss"])
        tooltip = as_text(self.lua.globals().insightTooltip)
        self.assertIn("库存可做 3 件", tooltip)
        self.assertIn("最近完整制作", tooltip)
        self.assertIn("6银", tooltip)
        self.assertIn("成本警告：高于当前扣费净价 47银50铜", tooltip)
        self.assertIn("最近销售", tooltip)
        self.assertIn("亏损警告：最近成交亏损 -50铜", tooltip)

        # 商人：种子估算显示估算源且不编造可做；实测记录带最近实测年龄；旧价不生成机会。
        self.lua.execute(r"""
            WuxianCraftData.vendors = {
                { item = 13468, name = "黑莲花", q = 4, stack = 20, sell = 100, original = 400 },
            }
            ns.vendorRevision = (ns.vendorRevision or 0) + 1
            seedPM = ns.GetPriceMap("horde")
            seedEval = ns.GetVendorEval(seedPM, ns.GetVendorSettings(), "horde")
            local db = ns.GetDB()
            db.vendors = { items = { [13468] = {
                price = 100, observedAt = testNow - 1800, limited = false,
                sell = 100, original = 400, name = "黑莲花", q = 4, stack = 20,
            } } }
            ns.RefreshVendorCatalog()
            measuredEval = ns.GetVendorEval(seedPM, ns.GetVendorSettings(), "horde")
            stalePM = { ah = "horde", [13468] = {
                p = 100, q = 10, src = "scan", t = testNow - 25 * 3600,
            } }
            staleVendor = ns.GetVendorEval(stalePM, ns.GetVendorSettings(), "horde")
        """)
        seed_eval = self.lua.globals().seedEval
        self.assertEqual(seed_eval["rows"][1]["source"], "estimate")
        self.assertEqual(seed_eval["summary"]["measured"], 0)
        measured = self.lua.globals().measuredEval
        self.assertEqual(measured["rows"][1]["source"], "measured")
        self.assertEqual(measured["summary"]["measured"], 1)
        stale = self.lua.globals().staleVendor
        self.assertEqual(stale["summary"]["doable"], 0)
        self.assertEqual(stale["rows"][1]["risk"], "red")
        self.assertIsNone(stale["rows"][1]["daily"])
        self.assertEqual(stale["rows"][1]["reason"], "旧价，不生成机会")
        self.assertTrue(str(stale["rows"][1]["priceNote"]).startswith("旧价"))

    # 10) 0.24.0 行为回归冒烟
    def test_024_regression_smoke_exposures_commands_and_compat_fields(self):
        exposes = self.lua.globals().exposes
        for name in ("toggle", "report", "live", "sync", "chain", "trend", "active",
                     "conservative", "vendor", "inventory", "business"):
            self.assertIsNotNone(exposes[name], name)

        self.ns.SelectAuctionHouse("horde")
        inventory = self.ns.GetInventoryReadOnlyReport()
        for key in ("version", "ah", "character", "targetRate", "items", "total",
                    "snapshotAgeText", "snapshotFresh"):
            self.assertIsNotNone(inventory[key], key)
        self.assertTrue(self.lua_has(inventory, "snapshotText"))
        self.assertEqual(inventory["ah"], "horde")
        self.assertGreaterEqual(inventory["total"], 1)
        item = inventory["items"][1]
        for key in ("itemID", "name", "ledger", "holdingCost",
                    "costComplete", "currentPrice", "currentPriceState", "priceQuality",
                    "target", "targetSource", "craftTarget", "resaleTarget",
                    "targetExcludedAbnormal", "valuation", "status"):
            self.assertTrue(self.lua_has(item, key), key)

        business = self.ns.GetBusinessReadOnlyReport()
        for key in ("version", "today", "week", "all", "skus", "sales", "inventory",
                    "salesSync", "costCoverage", "unknownCostSkus", "unknownCostSkuCount"):
            self.assertTrue(self.lua_has(business, key), key)

        for command, mode in (("今日", "today"), ("选品", "craft"), ("商人", "vendor"),
                              ("备料", "inventory"), ("生产", "produce"), ("复盘", "review")):
            with self.subTest(command=command):
                self.command(command)
                self.assertEqual(self.ns.mode, mode)
                self.assertTrue(self.ns.window.IsShown(self.ns.window))
        self.assertIsNone(self.ns.window.workflowStatus)

        # 0.25.0 小修：Lua 源码不再包含缺字字形；toc/UI 版本一致。
        for name in ("WuxianCraft.lua", "Inventory.lua", "Business.lua", "BusinessUI.lua", "Workflow.lua"):
            with io.open(os.path.join(ADDON, name), encoding="utf-8") as handle:
                source = handle.read()
            self.assertNotIn("⚠", source, name)
            self.assertNotIn("▾", source, name)
        with io.open(os.path.join(ADDON, "WuxianCraft.toc"), encoding="utf-8") as handle:
            toc = handle.read()
        self.assertIn("## Version: 0.25.0", toc)
        self.assertIn("0.25.0", toc)


# row helper needs the instance's lua table; bind it here so tests read naturally.
def _row(self, item_id, name, **changes):
    physical = changes.pop("physical", 10)
    ledger = changes.pop("ledger", 10)
    difference = changes.pop("difference", 0 if physical is not None else None)
    holding = changes.pop("holdingCost", 1000)
    known = changes.pop("knownCost", holding if holding is not None else 500)
    complete = changes.pop("costComplete", holding is not None)
    unknown = changes.pop("unknownCostQuantity", 0 if complete else 2)
    average = changes.pop("weightedAverage", 100)
    current = changes.pop("currentPrice", 100)
    target = changes.pop("target", 120)
    values = dict(
        itemID=item_id, name=name, quality=2, pinned=False,
        physical=physical, ledger=ledger, difference=difference,
        physicalComplete=physical is not None, components=self.lua.table(),
        knownCost=known, holdingCost=holding, costComplete=complete,
        unknownCostQuantity=unknown, weightedAverage=average,
        currentPrice=current, target=target, targetSource="craft",
        status="待核对", conservativeValue=1500, lots=self.lua.table(),
        reasons=self.lua.table(), targetExcludedAbnormal=0,
    )
    values.update(changes)
    return self.lua.table(**values)


TrustToday025Tests.row = _row


if __name__ == "__main__":
    unittest.main()
