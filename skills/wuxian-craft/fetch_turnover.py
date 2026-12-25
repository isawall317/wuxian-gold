#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""抓咕咕交易所每件关注物品的 24h 成交（turnover）数据，缓存到 data/turnover_cache.json。

接口：GET https://www.guguah.com/api/market-terminal/item/<id>?market_key=<mkt>&part=turnover&snapshot_id=<snap>
  → {turnover: {turnover_index, turnover_rank, turnover_amount(铜，24h成交额), turnover_pairs, turnover_window, ...}}
snapshot_id 来自目录第 1 页（https://www.guguah.com/api/market-terminal/page?filters=...）。
成交额会变（每小时快照更新），所以缓存按物品保存；--refresh 清掉重抓，默认断点续传（已抓的跳过）。
429 限流：保存进度退出，稍后重跑接着抓。

用法：
  python fetch_turnover.py --market horde|alliance|neutral [--pace 1.4] [--max 0] [--refresh]
  每个市场使用独立断点缓存；旧 turnover_cache.json 仅属于部落。
"""
import argparse
import io
import json
import os
import subprocess
import sys
import time
import urllib.parse

HERE = os.path.dirname(os.path.abspath(__file__))
DATA_DIR = os.path.join(HERE, "data")
CRAFT_JSON = os.path.join(DATA_DIR, "craft.json")
CACHE_PATH = os.path.join(DATA_DIR, "turnover_cache.json")
MARKET = "forever.pvp.horde.cn"
AUCTION_HOUSES = {
    "horde": "forever.pvp.horde.cn",
    "alliance": "forever.pvp.alliance.cn",
    "neutral": "forever.pvp.neutral.cn",
}
MARKET_TO_AH = {v: k for k, v in AUCTION_HOUSES.items()}
PAGE_API = "https://www.guguah.com/api/market-terminal/page"
ITEM_API = "https://www.guguah.com/api/market-terminal/item/"
UA = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 Chrome/120 Safari/537.36"
CURL = "curl"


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


def curl_json(url, timeout=25):
    """返回 (http_code, dict|None)。"""
    p = subprocess.run([CURL, "-sS", "-m", str(timeout), "-A", UA, "-H", "Accept: application/json",
                        "-w", "\n%{http_code}", url], capture_output=True, text=True, encoding="utf-8", errors="replace")
    out = p.stdout or ""
    body, _, code = out.rpartition("\n")
    code = code.strip() or "000"
    try:
        return code, json.loads(body) if body.strip() else None
    except ValueError:
        return code, None


def page1(market):
    filters = {"market": market, "search": "", "quality": "", "category": "all",
               "sort": "index", "page": 1, "revision": ""}
    url = PAGE_API + "?" + urllib.parse.urlencode({"filters": json.dumps(filters, separators=(",", ":"))})
    code, d = curl_json(url, timeout=30)
    if code != "200" or not isinstance(d, dict):
        raise SystemExit("取目录第 1 页失败 HTTP %s: %s" % (code, str(d)[:200]))
    return d.get("snapshot_id"), d.get("revision", ""), d.get("observed_at_utc", ""), d.get("total")


def item_ids(ah):
    with io.open(CRAFT_JSON, "r", encoding="utf-8") as f:
        c = json.load(f)
    market_items = ((c.get("markets") or {}).get(ah) or {}).get("items")
    if market_items is None:
        # 旧 craft.json 只有单一部落 items；其他市场绝不能从它取待抓物品。
        market_items = c.get("items", {}) if ah == "horde" else {}
    # 只抓该市场咕咕有价（p>0）的物品：没有该市场价的物品不借其他市场。
    priced = set()
    for k, v in market_items.items():
        if float(v.get("p") or 0) > 0:
            priced.add(int(k))
    prod_order = []
    seen = set()
    for r in c.get("rows", []):
        pid = int(r.get("item") or 0)
        if pid in priced and pid not in seen:
            seen.add(pid)
            prod_order.append(pid)
    rest = [i for i in priced if i not in seen]
    return prod_order + rest


def load_cache(path, market):
    try:
        with io.open(path, "r", encoding="utf-8") as f:
            c = json.load(f)
        if isinstance(c, dict) and isinstance(c.get("items"), dict) and c.get("market") in (None, market):
            c["market"] = market
            return c
    except Exception:  # noqa: BLE001
        pass
    return {"market": market, "items": {}}


def save_cache(path, c):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    tmp = path + ".tmp"
    with io.open(tmp, "w", encoding="utf-8") as f:
        json.dump(c, f, ensure_ascii=False)
    os.replace(tmp, path)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--market", default="horde", help="horde/alliance/neutral 或完整咕咕 key")
    ap.add_argument("--pace", type=float, default=1.4, help="每个物品间隔秒数（默认 1.4）")
    ap.add_argument("--max", type=int, default=0, help="本次最多抓几个（0=不限）")
    ap.add_argument("--refresh", action="store_true", help="清空该市场缓存全部重抓")
    ap.add_argument("--cache", help="覆盖默认缓存路径")
    args = ap.parse_args()

    ah = market_house(args.market)
    market = AUCTION_HOUSES[ah]
    # 保留已有部落旧缓存路径；联盟/中立始终使用带市场名的独立文件。
    default_path = CACHE_PATH if ah == "horde" else os.path.join(
        DATA_DIR, "turnover_cache_%s.json" % ah)
    cache_path = args.cache or default_path
    ids = item_ids(ah)
    cache = load_cache(cache_path, market)
    if args.refresh:
        cache = {"market": market, "items": {}}
    cache.setdefault("items", {})
    try:
        snap, rev, observed, total = page1(market)
    except SystemExit as e:
        print(str(e), file=sys.stderr)
        sys.exit(1)
    cache["market"] = market
    cache["snapshot"] = snap
    cache["revision"] = rev
    cache["observed"] = observed
    print("%s 快照 %s (%s) · 目录 %s 件 · 关注物品 %d 个 · 已缓存 %d 个" % (
        ah, snap, observed, total, len(ids), sum(1 for i in ids if str(i) in cache["items"])), flush=True)

    fetched = 0
    errors = 0
    t0 = time.time()
    for n, iid in enumerate(ids, 1):
        key = str(iid)
        if not args.refresh and key in cache["items"]:
            continue
        if args.max and fetched >= args.max:
            break
        url = ITEM_API + "%d?market_key=%s&part=turnover&snapshot_id=%s" % (
            iid, urllib.parse.quote(market, safe=""), urllib.parse.quote(str(snap), safe=""))
        code, d = curl_json(url)
        if code == "429":
            print("  被限流(429)，已抓 %d 个，剩余 %d 个，稍后重跑继续" % (
                fetched, sum(1 for i in ids if str(i) not in cache["items"])), flush=True)
            save_cache(cache_path, cache)
            return 2
        if code == "409":
            # 快照更新：换新 snapshot_id 重试本物品一次
            snap, rev, observed, total = page1(market)
            cache["snapshot"], cache["revision"], cache["observed"] = snap, rev, observed
            url = ITEM_API + "%d?market_key=%s&part=turnover&snapshot_id=%s" % (
                iid, urllib.parse.quote(market, safe=""), urllib.parse.quote(str(snap), safe=""))
            time.sleep(1.0)
            code, d = curl_json(url)
        if code != "200" or not isinstance(d, dict):
            errors += 1
            print("  物品 %d HTTP %s %s" % (iid, code, str(d)[:120]), flush=True)
            if errors >= 8:
                print("  连续出错太多，先停", flush=True)
                save_cache(cache_path, cache)
                return 3
            time.sleep(2.0)
            continue
        errors = 0
        t = d.get("turnover") if isinstance(d.get("turnover"), dict) else d
        cache["items"][key] = {
            "snap": snap,
            "amount": float(t.get("turnover_amount") or 0),
            "index": float(t.get("turnover_index") or 0),
            "rank": float(t.get("turnover_rank") or 0),
            "state": str(t.get("turnover_state") or ""),
            "fetched": int(time.time()),
        }
        fetched += 1
        save_cache(cache_path, cache)
        if fetched % 20 == 0 or fetched == 1:
            left = sum(1 for i in ids if str(i) not in cache["items"])
            print("  %d/%d 已抓（本次 %d，剩 %d，%.0f 秒）" % (
                len(cache["items"]), len(ids), fetched, left, time.time() - t0), flush=True)
        time.sleep(args.pace)
    save_cache(cache_path, cache)
    print("完成 %s：缓存 %d/%d 个物品（本次抓 %d，用时 %.0f 秒）" % (
        ah, sum(1 for i in ids if str(i) in cache["items"]), len(ids), fetched, time.time() - t0), flush=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
