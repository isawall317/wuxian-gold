#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""同步《魔兽世界：无限》国服拍卖行行情，生成 无限行情(WuxianMarket) 插件的数据文件。

数据源：
  1. 咕咕交易所 行情台  https://www.guguah.com/api/market-terminal/page
     - 全市场逐页目录（60 条/页，约 89 页 / 5284 件）：现价 / 当前 P25 / 当前中位价 / 7日参考中位价 /
       在售库存 / 24h 涨跌% / 日成交额
     - filters 是 JSON 字符串；第 2 页起必须带第 1 页的 revision（否则 409 "目录已更新"）
     - 有速率限制：太快会 429（Retry-After 可能十几分钟）。所以逐页缓存到 data/pages_cache.json，
       每次只补一部分（--max-pages），被限流就停下，下次接着补。
  2. 千岛 魔兽世界:无限拍卖行  https://qiandao.com/wow-auction-web/v1/seo/pages/<pageKey>
     - hub:crafting  制造利润榜（周度快照）
     - hub:leveling  各专业 1-300 冲级参考成本

输出：
  - skills/wuxian-market/data/market.json         规整后的行情（给其它脚本/Agent 用）
  - <AddOns>/WuxianMarket/WuxianMarket_Data.lua   插件读的 Lua 数据（上一份备份为 .bak）

用法：
  python sync_market.py [--market forever.pvp.horde.cn] [--addons "<Interface/AddOns 路径>"]
                        [--max-pages 20] [--pace 1.6] [--cache-only]
"""
import argparse
import io
import json
import os
import shutil
import subprocess
import sys
import time
import urllib.parse
from datetime import datetime, timedelta, timezone

HERE = os.path.dirname(os.path.abspath(__file__))
DEFAULT_ADDONS = r"D:\World of Warcraft\_forever_\Interface\AddOns"
DEFAULT_MARKET = "forever.pvp.horde.cn"
AUCTION_HOUSES = {
    "horde": "forever.pvp.horde.cn",
    "alliance": "forever.pvp.alliance.cn",
    "neutral": "forever.pvp.neutral.cn",
}
MARKET_TO_AH = {v: k for k, v in AUCTION_HOUSES.items()}
UA = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 Chrome/120 Safari/537.36"

GUGU_PAGE_API = "https://www.guguah.com/api/market-terminal/page"
QIANDAO_SEO_API = "https://qiandao.com/wow-auction-web/v1/seo/pages/"

QUALITY = {"POOR": 0, "COMMON": 1, "UNCOMMON": 2, "RARE": 3, "EPIC": 4, "LEGENDARY": 5}
CURL = shutil.which("curl") or r"C:\Windows\System32\curl.exe"


class Http409(Exception):
    """咕咕交易所：目录（快照）已更新，从第 1 页重来。"""


class Http429(Exception):
    """咕咕交易所：请求过于频繁。"""


def market_key(market):
    market = (market or "").strip().lower()
    if market in AUCTION_HOUSES:
        return AUCTION_HOUSES[market]
    if market in MARKET_TO_AH:
        return market
    raise ValueError("market 必须是 horde/alliance/neutral 或完整咕咕 key")


def market_house(market):
    return MARKET_TO_AH[market_key(market)]


def cache_path_for(base_path, market):
    root, _ = os.path.splitext(base_path)
    return "%s_%s.json" % (root, market_house(market))


def output_path_for(base_path, market):
    return cache_path_for(base_path, market)


def curl_text(args):
    p = subprocess.run([CURL, "-sS", "-m", "25", "-A", UA] + args,
                       capture_output=True, text=True, encoding="utf-8", errors="replace")
    return p.stdout or ""


def http_json(url, tries=3):
    """用 curl 取 JSON（Windows 上 Python urllib 的 HTTPS 请求每次卡 ~20 秒，curl 是 0.3 秒）。"""
    last = None
    for i in range(tries):
        try:
            out = curl_text(["-H", "Accept: application/json", "-w", "\n%{http_code}", url])
            body, _, code = out.rpartition("\n")
            code = code.strip()
            if code == "409":
                raise Http409(body)
            if code == "429":
                raise Http429(body)
            if code != "200":
                raise RuntimeError("HTTP %s: %s" % (code, body[:200]))
            return json.loads(body)
        except (Http409, Http429):
            raise
        except Exception as e:  # noqa: BLE001
            last = e
            time.sleep(1.0 * (i + 1))
    raise last


def num(v, default=0):
    if v is None:
        return default
    if isinstance(v, (int, float)):
        return v
    try:
        return float(v)
    except (TypeError, ValueError):
        return default


def clean(v):
    """Lua 字符串里不能有裸引号/换行。"""
    s = "" if v is None else str(v)
    return s.replace("\\", "\\\\").replace('"', '\\"').replace("\n", " ").replace("\r", " ")


# ------------------------------------------------------------------ 咕咕交易所

def page_url(market, page, revision):
    filters = {
        "market": market, "search": "", "quality": "", "category": "all",
        "sort": "index", "page": page, "revision": revision,
    }
    return GUGU_PAGE_API + "?" + urllib.parse.urlencode(
        {"filters": json.dumps(filters, separators=(",", ":"))})


def load_cache(cache_path, market):
    try:
        with io.open(cache_path, "r", encoding="utf-8") as f:
            c = json.load(f)
    except Exception:  # noqa: BLE001
        c = None
    if not c or c.get("market") != market:
        c = {"market": market, "snapshot": 0, "revision": "", "observed": "", "pages_total": 0, "pages": {}}
    return c


def save_cache(cache_path, c):
    os.makedirs(os.path.dirname(cache_path), exist_ok=True)
    tmp = cache_path + ".tmp"
    with io.open(tmp, "w", encoding="utf-8") as f:
        json.dump(c, f, ensure_ascii=False)
    os.replace(tmp, cache_path)


def fetch_gugu_market(market, cache_path, max_pages=20, pace=1.6, cache_only=False):
    """补全逐页缓存。返回 (cache, complete, fetched_now)。被限流/快照更新时返回已完成的部分。"""
    cache = load_cache(cache_path, market)
    if cache_only:
        pages_total = int(cache.get("pages_total") or 0)
        have = len(cache.get("pages", {}))
        return cache, (pages_total > 0 and have >= pages_total), 0

    # 第 1 页每次都重新取：拿到当前快照号和 revision，判断缓存是否还有效
    first = http_json(page_url(market, 1, ""))
    snapshot = first.get("snapshot_id")
    revision = first.get("revision", "")
    observed = first.get("observed_at_utc", "")
    pages_total = int(first.get("pages") or 0)
    if cache.get("snapshot") != snapshot:
        print("  新快照 %s（旧 %s），清空缓存重新开始" % (snapshot, cache.get("snapshot")), file=sys.stderr)
        cache = {"market": market, "snapshot": snapshot, "revision": revision,
                 "observed": observed, "pages_total": pages_total, "pages": {}}
    cache["revision"] = revision
    cache["observed"] = observed
    cache["pages_total"] = pages_total
    cache["pages"]["1"] = first.get("rows") or []
    save_cache(cache_path, cache)

    fetched = 0
    complete = True
    for page in range(2, pages_total + 1):
        if str(page) in cache["pages"]:
            continue
        if max_pages and fetched >= max_pages:
            complete = False
            break
        time.sleep(pace)
        try:
            d = http_json(page_url(market, page, revision))
        except Http429:
            print("  被限流（429），本次已补 %d 页，下次再继续" % fetched, file=sys.stderr)
            complete = False
            break
        except Http409:
            print("  快照已更新，本轮停止；重跑会从新快照第 1 页开始", file=sys.stderr)
            complete = False
            break
        cache["pages"][str(page)] = d.get("rows") or []
        fetched += 1
        save_cache(cache_path, cache)
        if page % 10 == 0:
            print("  … 已到第 %d/%d 页（本次补 %d 页）" % (page, pages_total, fetched), file=sys.stderr)

    have = sum(1 for p in range(1, pages_total + 1) if str(p) in cache["pages"])
    if have < pages_total:
        complete = False
    return cache, complete, fetched


def gugu_rows(cache):
    rows = []
    for p in range(1, int(cache.get("pages_total") or 0) + 1):
        rows.extend(cache.get("pages", {}).get(str(p), []))
    return rows


# ------------------------------------------------------------------ 千岛

def fetch_qiandao_pages(keys):
    out = {}
    for key in keys:
        try:
            d = http_json(QIANDAO_SEO_API + urllib.parse.quote(key, safe=""))
            if d.get("code") == 0 and d.get("data"):
                out[key] = d["data"]
        except Exception as e:  # noqa: BLE001
            print("  千岛 %s 拉取失败: %s" % (key, e), file=sys.stderr)
    return out


# ------------------------------------------------------------------ 组装

def build(market, cache_path, max_pages, pace, cache_only=False):
    print("咕咕交易所行情 (%s)…" % market)
    cache, complete, fetched = fetch_gugu_market(
        market, cache_path, max_pages=max_pages, pace=pace, cache_only=cache_only)
    rows = gugu_rows(cache)
    have_pages = len(cache.get("pages", {}))
    pages_total = int(cache.get("pages_total") or 0)
    print("  本次补 %d 页，已有 %d/%d 页，共 %d 件物品" % (fetched, have_pages, pages_total, len(rows)))

    cols = ["item_id", "name", "quality", "icon_url", "price", "quantity", "p25", "current_median",
            "requiredLevel", "raw_fields", "itemClass", "itemSubclass", "change", "reference",
            "market_value", "turnover_rank"]
    items = []
    seen = set()
    for row in rows:
        if not isinstance(row, list) or len(row) < len(cols):
            continue
        r = dict(zip(cols, row))
        iid = num(r.get("item_id"))
        if not iid or not r.get("name") or iid in seen:
            continue
        seen.add(iid)
        q = r.get("quality")
        qn = QUALITY.get(q, 1) if isinstance(q, str) else int(num(q, 1))
        items.append({
            "id": int(iid), "name": str(r["name"]), "quality": qn,
            "price": num(r.get("price")), "p25": num(r.get("p25")), "median": num(r.get("current_median")),
            "qty": int(num(r.get("quantity"))), "change": round(num(r.get("change")), 2),
            "reference": num(r.get("reference")), "marketValue": num(r.get("market_value")),
            "turnoverRank": round(num(r.get("turnover_rank")), 2),
            "reqLevel": int(num(r.get("requiredLevel"))),
            "class": str(r.get("itemClass") or ""), "subclass": str(r.get("itemSubclass") or ""),
        })
    items.sort(key=lambda x: x["id"])

    print("千岛行情快照（制造利润 / 冲级路线）…")
    hubs = fetch_qiandao_pages(["hub:crafting", "hub:leveling"])

    crafting = []
    for s in (hubs.get("hub:crafting") or {}).get("sections", []):
        for r in s.get("rows", []) or []:
            if r.get("profitCopper") is not None or r.get("itemId"):
                crafting.append({
                    "id": int(num(r.get("itemId"))), "name": str(r.get("name", "")),
                    "category": str(r.get("category", "")), "price": num(r.get("priceCopper")),
                    "profit": num(r.get("profitCopper")), "meta": str(r.get("meta", "")),
                })
    leveling = []
    for s in (hubs.get("hub:leveling") or {}).get("sections", []):
        for r in s.get("rows", []) or []:
            leveling.append({
                "name": str(r.get("name", "")), "category": str(r.get("category", "")),
                "cost": num(r.get("priceCopper")), "meta": str(r.get("meta", "")),
            })

    cst = timezone(timedelta(hours=8))
    observed = cache.get("observed", "")
    try:
        obs_dt = datetime.strptime(observed, "%Y-%m-%dT%H:%M:%S%z") if observed else None
    except ValueError:
        obs_dt = None
    observed_cst = obs_dt.astimezone(cst).strftime("%Y-%m-%d %H:%M") if obs_dt else observed
    generated_cst = datetime.now(cst).strftime("%Y-%m-%d %H:%M")

    data = {
        "market": market, "observed": observed, "observedCst": observed_cst,
        "generatedCst": generated_cst, "snapshot": cache.get("snapshot", 0),
        "complete": complete, "pages": have_pages, "pagesTotal": pages_total,
        "items": items, "crafting": crafting, "leveling": leveling,
    }
    return data


def write_lua(data, addons_dir):
    addon_dir = os.path.join(addons_dir, "WuxianMarket")
    os.makedirs(addon_dir, exist_ok=True)
    path = os.path.join(addon_dir, "WuxianMarket_Data.lua")
    if os.path.exists(path):
        try:
            shutil.copyfile(path, path + ".bak")
        except OSError:
            pass

    lines = []
    w = lines.append
    w("-- 无限行情 · 行情数据（自动生成，请勿手改）")
    w("-- 生成于 %s (UTC+8) · 行情时间 %s · 来源: guguah.com 行情台 + qiandao.com 行情" % (data["generatedCst"], data["observedCst"]))
    w("-- 覆盖: %d 件物品%s · 刷新: 在电脑上运行 skills/wuxian-market/sync_market.py 后在游戏里 /reload"
      % (len(data["items"]), "" if data["complete"] else "（部分，%d/%d 页）" % (data["pages"], data["pagesTotal"])))
    w("WuxianMarketData = {")
    w('\tmarket = "%s",' % clean(data["market"]))
    w('\tobservedCst = "%s",' % clean(data["observedCst"]))
    w('\tgeneratedCst = "%s",' % clean(data["generatedCst"]))
    w("\tsnapshot = %d," % data["snapshot"])
    w("\t-- 每项: { 物品ID, 名称, 品质(0-5), 现价, 当前P25, 当前中位价, 在售库存, 24h涨跌%, 7日参考中位价, 日成交额, 需求等级, 类型, 子类 }")
    w("\titems = {")
    for it in data["items"]:
        w('\t\t{%d,"%s",%d,%s,%s,%s,%d,%s,%s,%s,%d,"%s","%s"},' % (
            it["id"], clean(it["name"]), it["quality"],
            num(it["price"]), num(it["p25"]), num(it["median"]), it["qty"],
            num(it["change"]), num(it["reference"]), num(it["marketValue"]),
            it["reqLevel"], clean(it["class"]), clean(it["subclass"])))
    w("\t},")
    w("\t-- 制造利润榜: { 物品ID, 名称, 专业, 售价, 利润, 说明 }")
    w("\tcrafting = {")
    for c in data["crafting"]:
        w('\t\t{%d,"%s","%s",%s,%s,"%s"},' % (
            c["id"], clean(c["name"]), clean(c["category"]), num(c["price"]), num(c["profit"]), clean(c["meta"])))
    w("\t},")
    w("\t-- 各专业 1-300 冲级参考成本: { 名称, 专业, 成本, 说明 }")
    w("\tleveling = {")
    for l in data["leveling"]:
        w('\t\t{"%s","%s",%s,"%s"},' % (
            clean(l["name"]), clean(l["category"]), num(l["cost"]), clean(l["meta"])))
    w("\t},")
    w("}")
    with io.open(path, "w", encoding="utf-8") as f:
        f.write("\n".join(lines) + "\n")
    return path, os.path.getsize(path)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--market", default="all",
                    help="all（默认三市场）或 horde/alliance/neutral/完整咕咕 key")
    ap.add_argument("--addons", default=DEFAULT_ADDONS)
    ap.add_argument("--max-pages", type=int, default=20, help="每市场本次最多新补几页；0=不限（默认 20）")
    ap.add_argument("--pace", type=float, default=1.6, help="翻页间隔秒数（默认 1.6）")
    ap.add_argument("--cache-only", action="store_true", help="只用现有缓存生成输出，不发任何请求")
    ap.add_argument("--no-lua", action="store_true", help="只写 data/market_*.json，不动插件 Lua 数据文件")
    args = ap.parse_args()

    houses = list(AUCTION_HOUSES) if args.market == "all" else [market_house(args.market)]
    data_dir = os.path.join(HERE, "data")
    os.makedirs(data_dir, exist_ok=True)
    failed = False
    for ah in houses:
        market = AUCTION_HOUSES[ah]
        cache_path = cache_path_for(os.path.join(data_dir, "pages_cache.json"), ah)
        try:
            data = build(market, cache_path, args.max_pages, args.pace, cache_only=args.cache_only)
        except (Http409, Http429) as e:
            failed = True
            print("%s 本轮停止（%s）；缓存已保留，稍后重跑可续传" % (ah, type(e).__name__), file=sys.stderr)
            continue
        jpath = output_path_for(os.path.join(data_dir, "market.json"), ah)
        with io.open(jpath, "w", encoding="utf-8") as f:
            json.dump(data, f, ensure_ascii=False)
        print("写入 %s (%d 件, 完整=%s, %d/%d 页)" % (
            jpath, len(data["items"]), data["complete"], data["pages"], data["pagesTotal"]))
        if ah == "horde":
            # 旧消费者仍读 market.json；它始终明确是部落，不会随最后抓取而变。
            with io.open(os.path.join(data_dir, "market.json"), "w", encoding="utf-8") as f:
                json.dump(data, f, ensure_ascii=False)
            if not args.no_lua:
                lpath, lsize = write_lua(data, args.addons)
                print("写入 %s (%d KB；WuxianMarket 旧单市场插件仅保留部落)" % (lpath, lsize // 1024))
        if not data["complete"]:
            failed = True
    return 2 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
