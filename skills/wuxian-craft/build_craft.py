#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""为“已学专业”的制造配方生成 WuxianCraft（无限千金）插件的数据文件。

数据源：
  - 配方/材料：无限图鉴 https://wuxianwow.com/data/page/recipes.json（2596 条配方）
  - 兜底行情：skills/wuxian-market/data/market_{horde,alliance,neutral}.json（三个独立咕咕快照）
  - 实时价在游戏里由插件自己取（见 WuxianCraft.lua）：
      1) 有当前拍卖行标签的无限副本手册扫描快照
      2) 玩家在当前拍卖行搜索物品时 C_AuctionHouse 的返回结果
    Auctionator 的本地键会混合同阵营与中立价格，不作为任何拍卖行的价格来源。
    本脚本只产出“配方结构 + 物品元数据 + 三市场独立兜底价”，缺失市场不借用其他市场。

输出：
  - skills/wuxian-craft/data/craft.json
  - <AddOns>/WuxianCraft/WuxianCraft_Data.lua

用法：
  python build_craft.py [--skills 171,165,...] [--fee 0.05] [--refresh-recipes]（默认全部专业）
"""
import argparse
import io
import json
import os
import shutil
import subprocess
import sys
import time
from datetime import datetime, timedelta, timezone

HERE = os.path.dirname(os.path.abspath(__file__))
DATA_DIR = os.path.join(HERE, "data")
MARKET_JSON = os.path.normpath(os.path.join(HERE, "..", "wuxian-market", "data", "market.json"))
AUCTION_HOUSES = {
    "horde": "forever.pvp.horde.cn",
    "alliance": "forever.pvp.alliance.cn",
    "neutral": "forever.pvp.neutral.cn",
}
MARKET_TO_AH = {v: k for k, v in AUCTION_HOUSES.items()}
DEFAULT_ADDONS = r"D:\World of Warcraft\_forever_\Interface\AddOns"
RECIPES_URL = "https://wuxianwow.com/data/page/recipes.json?v=1.60.1.71619-b0c0afd984"
PROFESSIONS_URL = "https://wuxianwow.com/data/page/professions.json?v=1.60.1.71619-b0c0afd984"
UA = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 Chrome/120 Safari/537.36"
CURL = shutil.which("curl") or r"C:\Windows\System32\curl.exe"
CST = timezone(timedelta(hours=8))

# 全部专业（来自无限图鉴 professions.json；角色已学：炼金术 300、制皮 300、烹饪 300）
PROFESSIONS = {
    171: "炼金术", 165: "制皮", 197: "裁缝", 164: "锻造", 202: "工程学", 333: "附魔",
    185: "烹饪", 129: "急救", 40: "毒药", 186: "采矿", 182: "草药学", 393: "剥皮",
    356: "钓鱼", 3012: "理解",
}
# 角色已学的专业（只对这些专业按已知专精过滤；没学的专业保留全部专精配方，游戏里「只看我会做」再筛）
KNOWN_PROFESSIONS = {171, 165, 185}
# 专业标签顺序：主制造专业在前，采集/次要专业在后
PROF_ORDER = [171, 165, 197, 164, 202, 333, 185, 129, 40, 186, 182, 393, 356, 3012]
# 商人套利种子：成本原价按图鉴 sell×4 估算；实际折后价由游戏内只读采集覆盖。
VENDOR_SEED_IDS = [8925, 14341, 3371, 3372, 4291, 8343, 2320, 2321, 2604, 2605, 6260, 4340]
# 制皮专精：游戏里 IsPlayerSpell(10656)=true → 龙鳞制皮（部族/元素未学，对应配方不可做）
KNOWN_SPEC_SPELLS = {10656}


def clean(v):
    s = "" if v is None else str(v)
    return s.replace("\\", "\\\\").replace('"', '\\"').replace("\n", " ").replace("\r", " ")


def fetch_cached(name, url, refresh=False, max_age_hours=168, min_size=1000):
    path = os.path.join(DATA_DIR, name)
    need = refresh
    if not os.path.exists(path):
        need = True
    elif max_age_hours and (time.time() - os.path.getmtime(path)) > max_age_hours * 3600:
        need = True
    if need:
        os.makedirs(DATA_DIR, exist_ok=True)
        tmp = path + ".tmp"
        print("下载无限图鉴 %s …" % name, file=sys.stderr)
        p = subprocess.run([CURL, "-sS", "-m", "60", "-A", UA, "-o", tmp, "-w", "%{http_code}", url],
                           capture_output=True, text=True)
        code = (p.stdout or "").strip()
        if code != "200" or not os.path.exists(tmp) or os.path.getsize(tmp) < min_size:
            if os.path.exists(tmp):
                os.remove(tmp)
            if os.path.exists(path):
                print("  下载失败(HTTP %s)，用旧缓存" % code, file=sys.stderr)
            else:
                raise SystemExit("无法下载 %s：HTTP %s %s" % (name, code, (p.stderr or "")[:200]))
        else:
            os.replace(tmp, path)
            print("  已保存 %s (%.1f KB)" % (path, os.path.getsize(path) / 1024.0), file=sys.stderr)
    with io.open(path, "r", encoding="utf-8") as f:
        return json.load(f)


def load_recipes(refresh=False, max_age_hours=168):
    return fetch_cached("recipes.json", RECIPES_URL, refresh, max_age_hours, min_size=100000)["tables"]


def load_spec_map(refresh=False, max_age_hours=168):
    """recipe id -> (专精名, 专精法术ID)，只统计有专精的专业（如制皮）。"""
    try:
        guide = fetch_cached("professions.json", PROFESSIONS_URL, refresh, max_age_hours)["tables"]["guide"]
    except Exception as e:  # noqa: BLE001
        print("  读不到 professions.json，跳过专精过滤: %s" % e, file=sys.stderr)
        return {}
    out = {}
    for prof in guide or []:
        for spec in prof.get("specs") or []:
            name = spec.get("name") or ""
            spell = int(spec.get("spell") or 0)
            for rid in (spec.get("recipes") or []) + (spec.get("trainer_recipes") or []):
                out[int(rid)] = (name, spell)
    return out


def load_market_files(paths, opener=None):
    """读取三市场 JSON；旧单文件只按文件内 market key 归属，绝不按路径猜成部落。"""
    opener = opener or (lambda path: json.load(io.open(path, "r", encoding="utf-8")))
    markets = {}
    for path in paths:
        data = opener(path)
        ah = MARKET_TO_AH.get(data.get("market"))
        if not ah:
            raise ValueError("未知咕咕市场 %r：%s" % (data.get("market"), path))
        markets[ah] = data
    return markets


def load_turnover_cache(ah="horde"):
    """读取指定市场的 24h 成交缓存；旧 turnover_cache.json 只可用于部落。"""
    if ah not in AUCTION_HOUSES:
        return {}
    name = "turnover_cache.json" if ah == "horde" else "turnover_cache_%s.json" % ah
    path = os.path.join(DATA_DIR, name)
    if ah == "horde" and not os.path.exists(path):
        path = os.path.join(DATA_DIR, "turnover_cache_horde.json")
    try:
        with io.open(path, "r", encoding="utf-8") as f:
            tc = json.load(f)
        if tc.get("market") not in (None, AUCTION_HOUSES[ah]):
            return {}
        out = {}
        for k, v in (tc.get("items") or {}).items():
            if isinstance(v, dict) and v.get("amount") is not None:
                out[int(k)] = v
        return out
    except Exception:  # noqa: BLE001
        return {}


def build(tables, market_data, skills, fee_rate, spec_map=None):
    """返回共享物品元数据、配方结构，以及三个互不借用的市场桶。"""
    if isinstance((market_data or {}).get("items"), list):
        ah = MARKET_TO_AH.get(market_data.get("market"))
        market_data = {ah: market_data} if ah else {}
    markets_in = market_data or {}
    mkt_by_ah = {}
    for ah in AUCTION_HOUSES:
        source = markets_in.get(ah) or {}
        mkt = {}
        for it in source.get("items") or []:
            mkt[int(it["id"])] = it
        mkt_by_ah[ah] = mkt
    turnovers = {ah: load_turnover_cache(ah) for ah in AUCTION_HOUSES}
    wk_items = {}
    for k, v in (tables.get("items") or {}).items():
        wk_items[int(k)] = v
    recs = tables.get("recipes") or []
    spec_map = spec_map or {}

    def any_market_item(iid):
        for ah in AUCTION_HOUSES:
            m = mkt_by_ah[ah].get(iid)
            if m:
                return m
        return {}

    def has_any_price(iid):
        return any((mkt_by_ah[ah].get(iid) or {}).get("price", 0) > 0 for ah in AUCTION_HOUSES)

    rows = []
    excluded = {"no_product": 0, "no_reagent": 0, "unnamed": 0, "other_spec": 0, "unpriced_kept": 0}
    seen = set()
    for r in recs:
        sk = r.get("skill")
        if sk not in skills:
            continue
        name = r.get("name") or ""
        products = r.get("products") or []
        reagents = r.get("reagents") or []
        if not name or name.startswith("未命名"):
            excluded["unnamed"] += 1
            continue
        if not products:
            excluded["no_product"] += 1
            continue
        if not reagents:
            excluded["no_reagent"] += 1
            continue
        spec_name = ""
        sp = spec_map.get(int(r.get("id") or 0))
        if not sp and r.get("spec"):
            rs = r.get("spec")
            sp = ((str(rs[1]) if len(rs) > 1 else str(rs[0])), int(rs[0]) if len(rs) > 0 else 0)
        if sp:
            if sk in KNOWN_PROFESSIONS and sp[1] not in KNOWN_SPEC_SPELLS:
                excluded["other_spec"] += 1
                continue
            spec_name = sp[0]
        sig = (sk, tuple(tuple(p) for p in products), tuple(tuple(x) for x in reagents))
        if sig in seen:
            continue
        seen.add(sig)

        reags = []
        nogp = 0
        for pair in reagents:
            iid, n = int(pair[0]), int(pair[1])
            if not has_any_price(iid):
                nogp += 1
            reags.append([iid, n])
        prods = []
        first_id, first_n = int(products[0][0]), int(products[0][1])
        for pair in products:
            pid, pn = int(pair[0]), int(pair[1])
            if not has_any_price(pid):
                nogp += 1
            prods.append([pid, pn])
        if nogp > 0:
            excluded["unpriced_kept"] += 1

        pm = any_market_item(first_id)
        wkit = wk_items.get(first_id) or {}
        triv = r.get("trivial") or [0, 0]
        q = wkit.get("q", pm.get("quality", 1))
        try:
            q = int(q)
        except (TypeError, ValueError):
            q = 1
        rows.append({
            "item": first_id,
            "name": pm.get("name") or wkit.get("name") or str(first_id),
            "recipe": name,
            "q": q,
            "skill": sk,
            "prof": PROFESSIONS.get(sk, str(sk)),
            "yellow": int(triv[0] or 0) if len(triv) > 0 else 0,
            "gray": int(triv[1] or 0) if len(triv) > 1 else 0,
            "out": first_n,
            "spec": spec_name,
            "sp": int(r.get("spell") or 0),
            "reags": reags,
            "prods": prods,
        })

    rows.sort(key=lambda x: x["item"])
    item_ids = set()
    for r in rows:
        for p in r["reags"]:
            item_ids.add(p[0])
        for p in r["prods"]:
            item_ids.add(p[0])
    item_ids.update(VENDOR_SEED_IDS)
    items = {}
    markets = {}
    for ah, market_key in AUCTION_HOUSES.items():
        source = markets_in.get(ah) or {}
        markets[ah] = {
            "market": market_key,
            "observed": source.get("observed"),
            "observedCst": source.get("observedCst"),
            "snapshot": source.get("snapshot"),
            "complete": bool(source) and bool(source.get("complete")),
            "pages": int(source.get("pages") or 0),
            "pagesTotal": int(source.get("pagesTotal") or 0),
            "missing": not bool(source),
            "items": {},
        }
    for iid in sorted(item_ids):
        w = wk_items.get(iid) or {}
        first = any_market_item(iid)
        try:
            q = int(w.get("q", first.get("quality", 1)) or 1)
        except (TypeError, ValueError):
            q = 1
        items[str(iid)] = {
            "name": first.get("name") or w.get("name") or str(iid),
            "q": q,
            "ilvl": int(w.get("ilvl") or 0),
        }
        for ah in AUCTION_HOUSES:
            if markets[ah]["missing"]:
                continue
            m = mkt_by_ah[ah].get(iid) or {}
            item = {
                "p": round(float(m.get("price", 0) or 0), 1),
                "qty": int(m.get("qty", 0) or 0),
                "ch": round(float(m.get("change", 0) or 0), 2),
                "ref": round(float(m.get("reference", 0) or 0), 1),
                "mv": int(round(float(m.get("marketValue", 0) or 0))),
                "tr": round(float(m.get("turnoverRank", 0) or 0), 2),
            }
            tv = turnovers[ah].get(iid)
            if tv is not None:
                item["tv"] = int(round(float(tv.get("amount") or 0)))
            markets[ah]["items"][str(iid)] = item

    vendors = []
    for iid in VENDOR_SEED_IDS:
        w = wk_items[iid]
        sell = int(w.get("sell") or 0)
        vendors.append({
            "item": iid,
            "name": items[str(iid)]["name"],
            "q": items[str(iid)]["q"],
            "icon": int(w.get("icon") or 0),
            "stack": max(1, int(w.get("stack") or 1)),
            "sell": sell,
            "original": sell * 4,
        })

    return {
        "schemaVersion": 2,
        "generatedCst": datetime.now(CST).strftime("%Y-%m-%d %H:%M"),
        "feeRate": fee_rate,
        "professions": [{"id": k, "name": v} for k, v in skills_map(skills)],
        "excluded": excluded,
        "items": items,
        "markets": markets,
        "rows": rows,
        "vendors": vendors,
    }


def skills_map(skills):
    order = [int(x) for x in skills]
    rank = {k: i for i, k in enumerate(PROF_ORDER)}
    order.sort(key=lambda k: (rank.get(k, 999), k))
    return [(k, PROFESSIONS.get(k, str(k))) for k in order]


def eval_rows(data, ah="horde"):
    """用指定市场的咕咕兜底价算一遍（仅命令行展示用；游戏里实时重算）。"""
    items = data["markets"][ah]["items"]
    out = []
    fee = data["feeRate"]
    for r in data["rows"]:
        cost = 0.0
        for iid, n in r["reags"]:
            cost += items[str(iid)]["p"] * n
        rev = 0.0
        for pid, pn in r["prods"]:
            rev += items[str(pid)]["p"] * pn
        profit = rev * (1 - fee) - cost
        out.append({
            "r": r,
            "cost": cost,
            "price": items[str(r["item"])]["p"],
            "profit": profit,
            "roi": (profit / cost * 100.0) if cost > 0 else 0.0,
            "qty": items[str(r["item"])]["qty"],
        })
    out.sort(key=lambda x: x["profit"], reverse=True)
    return out


def write_lua(data, addons_dir):
    addon_dir = os.path.join(addons_dir, "WuxianCraft")
    os.makedirs(addon_dir, exist_ok=True)
    path = os.path.join(addon_dir, "WuxianCraft_Data.lua")
    if os.path.exists(path):
        try:
            shutil.copyfile(path, path + ".bak")
        except OSError:
            pass

    items = data["items"]
    rows = data["rows"]
    w = []
    w.append("-- 无限千金 · 数据（自动生成，请勿手改）")
    w.append("-- 生成于 %s (UTC+8) · 三市场独立咕咕快照 · 来源: 无限图鉴配方 + 咕咕交易所" % data["generatedCst"])
    w.append("-- 已排除/保留统计 %s" % json.dumps(data["excluded"], ensure_ascii=False))
    w.append("-- 实时价只取当前拍卖行搜索或带该行标签的扫描；本文件的 markets[ah] 只给同一拍卖行兜底")
    w.append("WuxianCraftData = {")
    w.append("\tschemaVersion = 2,")
    w.append('\tgeneratedCst = "%s",' % clean(data["generatedCst"]))
    w.append("\tfeeRate = %s," % repr(float(data["feeRate"])))
    w.append("\t-- items 只放共享元数据：name=名, q=品质, ilvl=物品等级；行情全在 markets[ah].items")
    w.append("\titems = {")
    for k in sorted(items, key=lambda x: int(x)):
        it = items[k]
        w.append('\t\t[%s]={name="%s",q=%d,ilvl=%d},' % (k, clean(it["name"]), it["q"], it["ilvl"]))
    w.append("\t},")
    w.append("\t-- markets[horde|alliance|neutral]: 独立 p/qty/ch/ref/mv/tr/tv；缺市场或缺 tv 均为空，不借用他行")
    w.append("\tmarkets = {")
    for ah in ("horde", "alliance", "neutral"):
        market = data["markets"][ah]
        w.append('\t\t%s = {market="%s",observedCst="%s",complete=%s,missing=%s,' % (
            ah, clean(market["market"]), clean(market.get("observedCst")),
            "true" if market.get("complete") else "false", "true" if market.get("missing") else "false"))
        w.append('\t\t\titems = {')
        for k in sorted(market["items"], key=lambda x: int(x)):
            it = market["items"][k]
            extra = ",tr=%s" % it["tr"]
            if it.get("tv") is not None:
                extra += ",tv=%d" % it["tv"]
            w.append('\t\t\t\t[%s]={p=%s,qty=%d,ch=%s,ref=%s,mv=%d%s},' % (
                k, it["p"], it["qty"], it["ch"], it["ref"], it["mv"], extra))
        w.append("\t\t\t},")
        w.append("\t\t},")
    w.append("\t},")
    w.append("\t-- rows: 配方: item=主产物ID, name=产物名, recipe=配方名, q=品质, sk=专业ID, prof=专业名, sp=配方法术ID(IsPlayerSpell 判会不会做),")
    w.append("\t--   y=变黄技能, g=变灰技能, out=每次产出主产物数量, spec=专精名,")
    w.append("\t--   reags={{材料ID,数量},...}, prods={{产物ID,数量},...}")
    w.append("\trows = {")
    for r in rows:
        reags = ",".join("{%d,%d}" % (i, n) for i, n in r["reags"])
        prods = ",".join("{%d,%d}" % (i, n) for i, n in r["prods"])
        w.append(
            '\t\t{item=%d,name="%s",recipe="%s",q=%d,sk=%d,prof="%s",sp=%d,y=%d,g=%d,out=%d,spec="%s",'
            "reags={%s},prods={%s}}," % (
                r["item"], clean(r["name"]), clean(r["recipe"]), r["q"], r["skill"], clean(r["prof"]),
                r.get("sp", 0), r["yellow"], r["gray"], r["out"], clean(r["spec"]), reags, prods))
    w.append("\t},")
    w.append("\t-- vendors: 商人套利种子, sell=原始卖店价, original=sell×4 估算原价, stack=购买组大小")
    w.append("\t-- 运行时折扣、实测商人折后价和限量库存不写死在这里")
    w.append("\tvendors = {")
    for v in data["vendors"]:
        w.append('\t\t{item=%d,name="%s",q=%d,icon=%d,stack=%d,sell=%d,original=%d},' % (
            v["item"], clean(v["name"]), v["q"], v["icon"], v["stack"], v["sell"], v["original"]))
    w.append("\t},")
    w.append("}")
    with io.open(path, "w", encoding="utf-8") as f:
        f.write("\n".join(w) + "\n")
    return path, os.path.getsize(path)


def fmt_money(c):
    c = float(c)
    if c >= 10000:
        return "%.2f金" % (c / 10000.0)
    if c >= 100:
        return "%.2f银" % (c / 100.0)
    return "%d铜" % round(c)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--skills", default=",".join(str(x) for x in PROF_ORDER),
                    help="专业 ID 列表（默认全部：171 炼金术/165 制皮/197 裁缝/164 锻造/202 工程学/333 附魔/185 烹饪/129 急救/40 毒药/186 采矿/182 草药学/393 剥皮/356 钓鱼/3012 理解）")
    ap.add_argument("--fee", type=float, default=0.05, help="拍卖行手续费率（默认 0.05）")
    ap.add_argument("--market-json", action="append",
                    help="市场 JSON 路径，可重复三次；默认读取 market_{horde,alliance,neutral}.json，旧 market.json 仅按其 key 归属")
    ap.add_argument("--addons", default=DEFAULT_ADDONS)
    ap.add_argument("--refresh-recipes", action="store_true")
    args = ap.parse_args()

    skills = [int(s) for s in args.skills.split(",") if s.strip()]
    tables = load_recipes(refresh=args.refresh_recipes)
    spec_map = load_spec_map(refresh=args.refresh_recipes)
    if args.market_json:
        paths = args.market_json
    else:
        market_dir = os.path.dirname(MARKET_JSON)
        paths = [os.path.join(market_dir, "market_%s.json" % ah) for ah in AUCTION_HOUSES]
        paths = [p for p in paths if os.path.exists(p)]
        if not paths and os.path.exists(MARKET_JSON):
            paths = [MARKET_JSON]
    if not paths:
        raise SystemExit("没有市场 JSON：先运行 sync_market.py 抓取三市场目录")
    market = load_market_files(paths)
    data = build(tables, market, skills, args.fee, spec_map=spec_map)
    os.makedirs(DATA_DIR, exist_ok=True)
    jpath = os.path.join(DATA_DIR, "craft.json")
    with io.open(jpath, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False)
    lpath, lsize = write_lua(data, args.addons)

    ev = eval_rows(data)
    pos = [x for x in ev if x["profit"] > 0]
    print("三市场兜底行情 · 配方 %d 条（部落参考盈利 %d）· 物品 %d 种" % (
        len(ev), len(pos), len(data["items"])))
    for ah in AUCTION_HOUSES:
        bucket = data["markets"][ah]
        tv_n = sum(1 for item in bucket["items"].values() if "tv" in item)
        print(" %s: %s · 目录 %d/%d 页 · 关注物品 %d · tv %d · 缺市场=%s" % (
            ah, bucket.get("observedCst") or "未抓", bucket["pages"], bucket["pagesTotal"],
            len(bucket["items"]), tv_n, bucket["missing"]))
    for prof_id, prof_name in skills_map(skills):
        sub = [x for x in ev if x["r"]["skill"] == prof_id]
        print(" %s: %d 条，盈利 %d 条" % (prof_name, len(sub), len([x for x in sub if x["profit"] > 0])))
    print(" 排除: %s" % json.dumps(data["excluded"], ensure_ascii=False))
    print("按咕咕兜底价前 10（游戏里会用实时价重算）:")
    for x in pos[:10]:
        r = x["r"]
        print("  %-12s 技能灰%-3d 成本 %-9s 售价 %-9s 利润 %-9s 利润率 %+.1f%% 在售 %d" % (
            r["name"], r["gray"], fmt_money(x["cost"]), fmt_money(x["price"]), fmt_money(x["profit"]),
            x["roi"], x["qty"]))
    print("写入 %s" % jpath)
    print("写入 %s (%d KB)" % (lpath, lsize // 1024))


if __name__ == "__main__":
    main()
