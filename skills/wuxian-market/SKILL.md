---
name: wuxian-market
description: 《魔兽世界：无限》国服拍-卖行行情数据源（咕咕交易所 + 千岛）和同步脚本 sync_market.py，生成 WuxianMarket 插件的数据文件
---

# 无限国服行情数据源（wuxian-market）

开发 / 更新「无限行情」插件（`Interface/AddOns/WuxianMarket`）时用这里的脚本和数据源。

## 数据源（2026-12-24 已验证可用）

### 1. 咕咕交易所 · 行情台  https://www.guguah.com/
- 三个独立玩家市场（PvP · 国服）：`forever.pvp.horde.cn`（部落）、`forever.pvp.alliance.cn`（联盟）、`forever.pvp.neutral.cn`（中立）。**三市场价格/库存/成交额互不相同，绝不能互相借用**（0.11.0 起 WuxianCraft 按 `markets[ah]` 分桶）。
- **全市场分页目录**（60 条/页；部落约 97 页，联盟约 96 页，中立约 26 页）：
  `GET https://www.guguah.com/api/market-terminal/page?filters=<JSON>`
  filters: `{"market":"forever.pvp.horde.cn","search":"","quality":"","category":"all","sort":"index","page":1,"revision":""}`
  - 第 1 页返回 `revision`、`snapshot_id`、`pages`、`total`、`observed_at_utc`、`columns`、`rows`。
  - 第 2 页起必须带第 1 页的 `revision`，否则 409 `{"detail":"目录已更新，请从第一页继续"}`（快照变了就重新从第 1 页开始）。
  - `columns`: item_id, name, quality, icon_url, price, quantity, p25, current_median, requiredLevel, raw_fields, itemClass, itemSubclass, change, reference, market_value, turnover_rank
  - 含义：price=当前最低价（铜）；p25=当前挂单 P25；current_median=当前挂单中位价；reference=7 日参考中位价；quantity=在售库存；change=24h 涨跌%（有时有离谱极值，显示时过滤）；market_value=日成交额（铜）；turnover_rank=流动性指数（0-100，`sort=index` 即按它排）
  - **限速**：太快会 429 `{"detail":"行情请求过于频繁，请稍后重试。"}`，响应头 `Retry-After` 可达十几分钟。别并发、别高频；逐页缓存（每市场 `data/pages_cache_<ah>.json`），每次只补几页（`--max-pages`，间隔 `--pace 1.6`）。快照更新（409）会清空该市场缓存从第 1 页重来。
  - 其它：`/api/market-terminal/item/<id>?market_key=...&part=depth|turnover`（挂单簿/成交）、`/api/market-terminal/chart/<id>`（历史图）、`/api/item-search?q=&market_key=`、`/api/item-summaries?ids=`、`/api/auction-categories`
- 页面（HTML，含 `<script id="terminal-first" type="application/json">` 快照）：`https://www.guguah.com/?market_key=forever.pvp.horde.cn&item=<id>`

### 2. 千岛 · 魔兽世界:无限拍卖行  https://qiandao.com/wow-market/
- API 前缀：`https://qiandao.com/wow-auction-web/v1`（JSON，无鉴权可读）
  - `GET /markets/versions` → 12 个市场的最新快照版本
  - `GET /markets` → 12 个市场（normal/pvp/rp × alliance/horde/neutral），含 capabilities、物品数
  - `GET /markets/<marketKey>/movers`、`/indices`、`/heatmap`、`/category-gmv`、`/market-cap-trend`
  - `GET /seo/pages/<pageKey>`（URL 编码 `:` → `%3A`）：`hub:overview`、`hub:crafting`（制造利润榜）、`hub:leveling`（制造冲级路线）、`hub:movers`（市场洞察）、`hub:disenchant`（附魔分解）、`hub:favor`、`hub:raid-prep`、`hub:neutral`
  - 物品页（SSR 里有完整报价）：`https://qiandao.com/wow-market/item/<itemID>` HTML 内嵌 `__NUXT_DATA__`
  - 玩家市场 key：`pvp-horde`（PvP · 部落）
- 数据是"周度快照"级别：既有 html 页面也有对应接口。
- 机器人页面：`https://qiandao.com/wow-market/addon`（千岛自己的扫描插件）

### 3. 其它收藏夹信息源
- 无限图鉴 https://wuxianwow.com/ （配方、装备、副本、天赋、任务数据库）
- 新手盒子 https://wowforever.wclbox.com/ · 无限图鉴/怀旧数据库 https://db.ymwow.com:82/
- 攻略/工具：kovarel.com/cn/wow-forever · wowf.io · wowhandbook.com/zh/ · classicplus.io
- 宏：https://wowclassicforever.info/zh-hans/macros/
- 千岛金币交易页（RMT，勿用于插件）：https://qiandao.com/currency/currency-zone?islandId=302302

## sync_market.py

```
python skills/wuxian-market/sync_market.py [--market all|horde|alliance|neutral] [--max-pages 20] [--pace 1.6] [--cache-only] [--no-lua]
```

- `--market` 默认 `all`，依次抓三个市场；也可传完整咕咕 key。
- 逐页缓存 `data/pages_cache_<ah>.json`（新快照自动清空该市场）；断点续传：被 429 限流会停下，过一阵重跑接着补。某市场不完整/失败时退出码 2，但其它市场照常输出。
- 输出 `data/market_horde.json`、`data/market_alliance.json`、`data/market_neutral.json`（每个文件自带 `market` key 与 `complete/pages/pagesTotal`）。为兼容旧消费者，部落还写 `data/market.json`；`WuxianMarket` 旧单市场插件 Lua 只保留部落（`--no-lua` 跳过）。
- 生成后在游戏里 `/reload`（新文件/新 .toc 需要完整重启一次游戏；之后热加载 `load` 即可）。
- 注意：Windows 上 Python 的 urllib 发 HTTPS 请求每次要卡 ~20 秒，脚本用 `curl` 子进程（0.3 秒）。

## 环境提示

- 游戏客户端在 `D:\World of Warcraft\_forever_`（Interface 16001，1.60.1.x，Lua 5.1）。
- 无限工坊（WuxianWorkshop）在运行；`mcp__wuxian__*` 工具可以 load / try / snap。游戏不到世界里时 link 是 standby/offline，`run` / `try` 会超时。
- 已有插件：Auctionator、TSM、Journalator、Postal、Questie、RXPGuides、DungeonsForever、ForeverNodes、RareScanner、GoldRadar（物价雷达，之前用无限工坊做的拍卖行扫描器，`/goldradar`）。
