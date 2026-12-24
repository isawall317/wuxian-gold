# WuxianCraft 商人套利 MVP Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** 在既有 WuxianCraft 同一窗口交付只读商人采集、折后成本与 AH 贴边利润、保守日利/容量、风险灯和小批量建议。

**Architecture:** 原 `build_craft.py` 生成 12 个种子及原价/组大小；原 `WuxianCraft.lua` 增加纯商人评估、动态关注目录和 `MERCHANT_SHOW` 只读采集。制造/商人模式共享窗口、价格缓存和事件层，各自缓存筛选/排序状态，不新增 Lua 文件或独立框架。

**Tech Stack:** Python 3、World of Warcraft Lua 5.1、WoWBridge exposes、Wuxian MCP 只读验证。

---

### Task 1: 可复现的商人种子数据

**Files:**
- Modify: `skills/wuxian-craft/build_craft.py:41-53,123-259,294-347`
- Generated: `skills/wuxian-craft/data/craft.json`
- Generated: `AddOns/WuxianCraft/WuxianCraft_Data.lua`

- [ ] **Step 1: Write the failing offline data check**

Run before editing:

```bash
python -c "import importlib.util,json; p='skills/wuxian-craft/build_craft.py'; s=importlib.util.spec_from_file_location('craft',p); m=importlib.util.module_from_spec(s); s.loader.exec_module(m); t=m.load_recipes(False); market=json.load(open(m.MARKET_JSON,encoding='utf-8')); d=m.build(t,market,set(m.PROFESSIONS),0.05,m.load_spec_map(False)); assert len(d.get('vendors',[]))==12, 'vendors seed list missing'; assert all(v['original']==v['sell']*4 and v['stack']>0 for v in d['vendors']); assert all(str(v['item']) in d['items'] for v in d['vendors'])"
```

Expected: FAIL with `AssertionError: vendors seed list missing`。

- [ ] **Step 2: Add one ordered seed table and include seeds in the priced item set**

Add near `PROF_ORDER`:

```python
VENDOR_SEED_IDS = [8925, 14341, 3371, 3372, 4291, 8343, 2320, 2321, 2604, 2605, 6260, 4340]
```

In `build`, extend `item_ids` with `VENDOR_SEED_IDS`. After constructing `items`, construct:

```python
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
```

Return `"vendors": vendors` alongside `items` and `rows`.

- [ ] **Step 3: Emit the seed table in `write_lua`**

Write after `feeRate`:

```python
w.append("\t-- vendors: 商人套利种子；original=sell×4，均为估算，实测价在 WuxianCraftDB.vendors")
w.append("\tvendors = {")
for v in data["vendors"]:
    w.append('\t\t{item=%d,name="%s",q=%d,icon=%d,stack=%d,sell=%d,original=%d},' % (
        v["item"], clean(v["name"]), v["q"], v["icon"], v["stack"], v["sell"], v["original"]))
w.append("\t},")
```

The runtime, not the generator, applies the saved discount; seed entries never carry a false measured-price flag.

- [ ] **Step 4: Regenerate and rerun the check**

```bash
python skills/wuxian-craft/build_craft.py --addons AddOns
python -c "import json; d=json.load(open('skills/wuxian-craft/data/craft.json',encoding='utf-8')); assert len(d['vendors'])==12; assert d['vendors'][0]['original']==500; assert d['vendors'][1]['original']==5000; assert d['vendors'][2]['original']==4; assert all(v['stack']==20 for v in d['vendors']); print('vendor seeds: OK')"
```

Expected: `vendor seeds: OK`, 2301 recipes preserved, all 12 seed items remain priced. Remove only the newly generated `AddOns/WuxianCraft/WuxianCraft_Data.lua.bak` before committing.

- [ ] **Step 5: Commit the data slice**

```bash
git add skills/wuxian-craft/build_craft.py skills/wuxian-craft/data/craft.json AddOns/WuxianCraft/WuxianCraft_Data.lua
git commit -m "feat(WuxianCraft): 生成商人套利种子数据"
```

### Task 2: 纯计算公式与缓存

**Files:**
- Modify: `AddOns/WuxianCraft/WuxianCraft.lua:168-327,583-887`

- [ ] **Step 1: Run the failing pure-function check in the game**

After `mcp__wuxian__status` reports online/standby, sync/load the unchanged addon and call `mcp__wuxian__run` with addon `WuxianCraft`:

```lua
local addonName, ns = ...
assert(type(ns.CalculateVendor) ~= "function", "test must fail before implementation")
```

Expected: assertion passes only before implementation; immediately after, call the real test and expect `attempt to call a nil value`. If the game is offline, record that the red step could not run and use the same assertions after load later; do not claim offline TDD executed.

- [ ] **Step 2: Implement `CalculateVendor(input)`**

Expose a side-effect-free function that never queries UI/API and returns plain numbers/strings. Required inputs are `original`, `measured`, `discount`, `fee`, `price`, `qty`, `stack`, `capital`, `minMargin`, `guguPrice`, `tv`, `rank`, `available`.

```lua
local cost = tonumber(input.measured) or ((tonumber(input.original) or 0) * (tonumber(input.discount) or 0.81))
local fee = tonumber(input.fee) or 0.05
local price = tonumber(input.price) or 0
local edge = math.max(0, price - 1)
local qty = math.max(0, tonumber(input.qty) or 0)
local tv = tonumber(input.tv)
local du = (tv and tv > 0 and (tonumber(input.guguPrice) or 0) > 0) and tv / input.guguPrice or nil
local rankFactor = math.min(1, math.max(0, tonumber(input.rank) or 0) / 90)
local stockDays = (du and du > 0 and qty > 0) and qty / du or nil
local trusted = (tv or 0) > 0 and du and du > 0 and qty > 0 and rankFactor > 0 and stockDays >= 0.2 or false
local units = trusted and math.floor(math.min(du * 0.10, qty * 0.25) * rankFactor + 1e-9) or nil
local breakEven = cost > 0 and cost / (1 - fee) or 0
local profit = cost > 0 and price > 0 and edge * (1 - fee) - cost or nil
local padding = profit ~= nil and edge - breakEven or nil
local minMargin = math.max(0, tonumber(input.minMargin) or 5)
local risk = "yellow"
if not profit or profit <= 0 or padding < minMargin then risk = "red"
elseif not trusted or padding < math.max(minMargin * 2, minMargin + 1) then risk = "yellow"
else risk = "green" end
```

Use `ns.CalculateConservative`-equivalent reason precedence: 缺价、让价后不盈利、当前无挂单、缺咕咕成交数据、咕咕24h无成交、缺咕咕活跃排名、库存天<0.2、保守日销量不足1件。`lowConfidence=not trusted`; daily is returned only for trusted units>0, positive profit and non-red risk. Return `source=(measured and "measured" or "estimate")`, cost/edge/breakEven/profit/roi/padding/paddingPct/stockDays/rank/tv/du/units/daily/capacity/dailyGroups/trialGroups/trialCost/risk/lowConfidence/reason.

Batch logic: `affordGroups=floor(capital/(cost*stack))`, additionally cap by `floor(available/stack)` only when measured `available>=0`; zero groups when a full group cannot be bought. Non-red gets at most 2 groups, trusted half-demand uses `max(1,floor(units/(2*stack)))`, untrusted uses at most 1 group. Return `paddingPct=padding/edge*100` only when edge>0.

- [ ] **Step 3: Add cached evaluation keyed by settings and price map**

`InvalidatePrices` also clears `vendorEval/vendorEvalMap`. `GetVendorSettings()` installs DB defaults `{capital=10000000, discount=0.81, fee=0.05, minMargin=5}` without overwriting saved values. `EvalVendors(pm, settings)` evaluates the seed+measured catalog, and `GetVendorEval(pm)` caches by `pm`, capital, discount, fee and minMargin. Summary totals exclude red rows from daily/occupied capital and include only numeric trusted capacity/dailyGroups; target gap is `max(0,10000000-daily)`.

- [ ] **Step 4: Verify fixed examples**

Call the pure function with `capital=10000000, discount=0.81, fee=0.05, minMargin=5, stack=20`:

```lua
local w=ns.CalculateVendor({original=500,price=434,qty=23718,guguPrice=434,tv=27008563,rank=95.37})
assert(math.abs(w.cost-405)<1e-6 and math.abs(w.edge-433)<1e-6)
assert(math.abs(w.profit-6.35)<1e-6 and math.abs(w.breakEven-426.31578947)<1e-6)
assert(w.units==5929 and w.risk=="yellow" and w.trialGroups==2)
local r=ns.CalculateVendor({original=5000,price=4292,qty=2874,guguPrice=4292,tv=81804487,rank=98.08})
assert(math.abs(r.profit-26.45)<1e-6 and r.units==718 and r.risk=="green")
local v=ns.CalculateVendor({original=4,price=9,qty=10354,guguPrice=9,tv=584722,rank=69.91})
assert(math.abs(v.profit-4.36)<1e-6 and v.risk=="red" and v.daily==nil and v.lowConfidence)
local u=ns.CalculateVendor({original=500,measured=390,price=434,qty=23718,guguPrice=434,tv=27008563,rank=95.37,available=-1})
assert(u.cost==390 and u.source=="measured")
print("vendor math: OK")
```

Expected: `vendor math: OK`; these values intentionally follow `P−1` rather than Issue background approximations that omitted the 1-copper undercut.

- [ ] **Step 5: Commit the pure calculation**

```bash
git add AddOns/WuxianCraft/WuxianCraft.lua
git commit -m "feat(WuxianCraft): 增加商人套利纯计算与缓存"
```

### Task 3: 动态商人目录与只读采集

**Files:**
- Modify: `AddOns/WuxianCraft/WuxianCraft.lua:202-253,294-483,2656-2762`

- [ ] **Step 1: Verify API shapes without opening a merchant**

Use `mcp__wuxian__api_search` for `GetMerchantNumItems`, `GetMerchantItemInfo`, `GetMerchantItemLink`, `GetMerchantItemCostInfo`, `UnitName`, `GetItemInfo`, and `GetItemInfoFromHyperlink`. Confirm normal call signatures, whether price covers `stackCount`, and `numAvailable=-1` for unlimited. Do not call protected/open-panel APIs. If unavailable or contradictory, make collection stop with a friendly status and leave seeds estimated.

- [ ] **Step 2: Test catalog inclusion before implementation**

In a read-only `run`, assert that all `WuxianCraftData.vendors` IDs are in `ns.tracked` and `ns.BuildPriceMap()` without calling a search or scan. Before the catalog change this should fail for any seed absent from recipe items; after Task 1 all seeds already exist, so additionally inject a temporary in-memory metadata record through the new merge helper and verify an unknown measured ID receives scanner/search/Auctionator pricing but no fabricated gg price.

- [ ] **Step 3: Merge seed and measured records into the existing price map**

`EnsureData` retains the original recipe/profession/tracks, then rebuilds `cache.vendorCatalog` and `cache.extraItems` from `WuxianCraftData.vendors` plus `GetDB().vendors.items`. Add every ID to `ns.tracked`/`cache.trackedList`. `BuildPriceMap` prices `d.items` first, then extras not in `d.items`; extras use `{p=0,qty=0,tr=0}` so only real scanner/search/Auctionator sources can supply AH values. `ItemInfo/ItemName` consult extras as fallback.

A measured DB record has this exact shape:

```lua
{
  item=id, name=name, q=quality or 1, icon=icon or 0, stack=stack or 1,
  sell=sellPrice or 0, original=(sellPrice or 0)*4,
  price=unitPrice, rawPrice=rawPrice, buyStack=buyStack,
  available=numAvailable, limited=(numAvailable >= 0), vendor=merchantName,
  observedAt=time(), source="measured"
}
```

- [ ] **Step 4: Implement guarded `CollectMerchant()` and register `MERCHANT_SHOW`**

Return `{ok=false, reason="merchant_closed"}` unless the merchant frame is actually shown and `GetMerchantNumItems()` is positive. Read `UnitName("npc") or "商人"`. For each index, pcall `GetMerchantItemInfo(i)` and `GetMerchantItemLink(i)`; resolve the item ID with `GetItemInfoFromHyperlink(link)`. Normalize unit price as verified in Step 1, record `stackCount`, `numAvailable`, name/texture and read-only `GetItemInfo` sell/stack/quality. Never call `BuyMerchantItem`, `C_MerchantFrame`, pickup APIs or confirmations.

Commit all DB writes only after the read loop completes, set `db.vendors.items[id]`, increment a catalog revision, invalidate cached prices/evaluations, and render later only when the existing window is visible. Store the last read status for `/zzlr 数据`; do not print per item or open anything.

- [ ] **Step 5: Test failure behavior and commit**

With no merchant open, `ns.CollectMerchant()` must return `ok=false, reason="merchant_closed"` without touching `db.vendors`. Do not simulate opening a merchant or buying. Real capture remains explicitly unverified until a player opens a supplier.

```bash
git add AddOns/WuxianCraft/WuxianCraft.lua
git commit -m "feat(WuxianCraft): 只读收录商人实际价与限量"
```

### Task 4: 同窗口模式、表格、筛选、排序和点击行

**Files:**
- Modify: `AddOns/WuxianCraft/WuxianCraft.lua:843-898,1682-2147`

- [ ] **Step 1: Add independent view state and exact filters/sorts**

```lua
ns.vendorView = ns.vendorView or {
  sort="consDaily", desc=true, page=1,
  onlyDoable=false, onlyActive=false, onlyMeasuredUnlimited=false, onlyManageable=false,
}
```

`FilteredVendors` uses: doable=`risk~="red" and trialGroups>0`; active=`rank>=90`; measured unlimited=`source=="measured" and limited==false`; manageable=`units~=nil and dailyGroups<=100`. Supported sort keys map directly to `consDaily,padding,roi,profit,units,name,cost,price`; nil numeric values sort to `-1e15`, with item ID as deterministic tie-break.

- [ ] **Step 2: Create two mode buttons and saved setting controls**

Use existing 14/-30 subtitle and 14..542/-52..-102 profession/filter zone. Hide the profession tab bar and four craft checkboxes in vendor mode; hide all vendor controls in craft mode. Vendor settings row has capital gold, discount, fixed `手续费5%`, minimum padding copper edit boxes. Validate finite positive capital, discount in `(0,1]`, padding `>=0`, save to DB on Enter/focus loss, replace invalid text with the last saved value, and rerender without scans.

Filter labels are exactly `只看可做`, `只看活跃`, `只看实测且不限量`, `只看操作量可控`. The vendor subtitle uses `FitText` to show all six summary metrics in its 984px width.

- [ ] **Step 3: Add eight compact table column groups**

Keep 15 rows at the original y coordinates. Use x/width pairs: name 14/142, cost 166/120, price 296/120, profit+roi 426/120, breakEven+padding 556/120, units+qty 686/120, consDaily 816/108, batch+risk 934/62. Add independent clickable subheaders for `单件净利` and `ROI`; active sort header is gold. Every value uses `FitText` against its own width.

Cell formats are `名称(20) 估/实 · 限/不限`, `折后/原价`, `最低/贴边`, `净利/ROI`, `保本/+安全垫(占比%)`, `日销/在售`, `保守日利`, `1–2组/绿黄红`. Unknown values are `—`, unavailable demand is never rendered as zero profit. Risk colors use the existing GREEN/ORANGE/RED palette.

- [ ] **Step 4: Route hover/click by row mode and add optional forced hidden rendering**

Vendor rows use `ns.ClickVendorRow`, which only calls `SearchInAH(name)` and reports `ah_closed/ah_fail`; never call `OpenCraftRecipe`. Craft rows retain `ns.ClickRow` byte-for-byte semantics. Change the render guard to:

```lua
function ns.Render(force)
  local w=ns.window
  if not w or (not force and not w:IsShown()) then return end
```

Normal event/user rendering still requires visibility; only the offline hidden-layout test passes `true`. The constructor continues to call `w:Hide()` and no event calls `ToggleWindow`.

- [ ] **Step 5: Check both modes off-screen and commit**

With the window hidden, render every vendor filter/sort/page and the original 14 profession tabs via `ns.Render(true)`. Assert frame size 1010×546, all visible row strings fit assigned widths, mutually exclusive controls are hidden, and no two visible controls in each header/settings band overlap. Restore mode/filter/page state and verify `not ns.window:IsShown()`.

```bash
git add AddOns/WuxianCraft/WuxianCraft.lua
git commit -m "feat(WuxianCraft): 同窗口增加商人套利专题页"
```

### Task 5: 商人悬停卡片、入口和 exposes

**Files:**
- Modify: `AddOns/WuxianCraft/WuxianCraft.lua:898-1475,2413-2762`
- Modify: `AddOns/WuxianCraft/WuxianCraft.toc`
- Modify: `skills/wuxian-craft/SKILL.md`

- [ ] **Step 1: Implement vendor-specific content on the existing card**

Reuse `EnsureCard`, `Fits`, the card pools and 480px width. Vendor hover shows: measured/estimated cost and merchant/time; PriceNote plus lowest/second price; net after additional 1/5/10 copper (`(edge-discount)*(1-fee)-cost`); exact conservative formula inputs and reason; capacity; suggested first groups and trialCost; padding and paddingPct; footnote `押金/上架费/撤单损耗未计，咕咕成交为外部估算；首批仅用于验证成交。`. Reset/hide pools and clamp lines exactly like the craft card.

- [ ] **Step 2: Wire commands and read-only exposes**

`/zzlr 商人` sets vendor mode and shows the existing window only because the user issued the command; `/zzlr 制造` switches to craft. Plain `/zzlr`, minimap and AH buttons preserve the last mode and never auto-open on merchant/AH events. `/zzlr 数据` includes total/measured vendor counts and the last collection status.

Expose `vendor {limit,sort}` through `WB:Expose`, returning settings, all summary metrics and a numerically indexed top array containing item/name/cost/source/original/price/secondPrice/edge/profit/roi/breakEven/padding/paddingPct/units/qty/daily/capacity/dailyGroups/trialGroups/trialCost/risk/lowConfidence/reason/vendor/available/limited. Also expose `ns.GetVendorEval` and `ns.FilteredVendors` for pure read-only tests. Existing exposes remain unchanged.

- [ ] **Step 3: Update version and reproducibility documentation**

Set addon/comment version to 0.10.0, describe merchant mode/collection in TOC Notes, and document the generated `vendors` schema, settings/formulas, exposure, risk thresholds, 100-group filter and validation/unverified collection in `skills/wuxian-craft/SKILL.md`. Note that TOC version display needs a complete game restart while Lua logic can be hot-loaded.

- [ ] **Step 4: Test exposes and hidden card bounds**

Read `mcp__wuxian__call` vendor data and assert it contains 水晶瓶/符文线/空瓶 with values matching Task 2. Off-screen render vendor cards for every seed and a synthetic measured limited card; assert all visible texts/textures stay inside 480px and successive non-footer lines do not overlap. Hide card/window afterwards and inspect `mcp__wuxian__logs` for no new WuxianCraft ERR/BLOCKED.

- [ ] **Step 5: Run static checks and commit**

```bash
python tools/check_repo.py
git diff --check
git status --short
```

Expected: `check_repo: OK`, empty diff-check output, no `.bak`, `__pycache__` or `pages_cache.json`. Commit version/docs and remaining code:

```bash
git add AddOns/WuxianCraft/WuxianCraft.lua AddOns/WuxianCraft/WuxianCraft.toc skills/wuxian-craft/SKILL.md
git commit -m "feat(WuxianCraft): 完善商人套利卡片与入口 (0.10.0)"
```

### Task 6: 最终验证与 PR

**Files:**
- Create locally: PR body temporary file outside the repository or in the Orca attachment directory
- Modify: no feature files unless verification finds a reproducible defect

- [ ] **Step 1: Perform clean verification from the final tree**

```bash
python tools/check_repo.py
git diff --check
git status --short --branch
python tools/sync_addons.py WuxianCraft
```

Expected: check_repo OK, diff-check clean, intended files only, sync updates changed TOC/Lua/Data. Call `mcp__wuxian__load` and require check 0 errors/0 warnings; repeat pure math, expose, hidden layout/card checks on the final build. Do not call `ToggleWindow`, open protected panels, buy/sell/cancel, or send social actions. Record any offline/skipped merchant capture explicitly.

- [ ] **Step 2: Review the complete diff against the baseline**

```bash
git diff --stat origin/main...HEAD
git diff --check origin/main...HEAD
git log --oneline origin/main..HEAD
```

Verify 2301 craft rows and old default craft state remain, price invalidation still covers scan/search/history paths, auto-sync delay/ticker code is unchanged, no new files entered TOC, and no new scan is in merchant/render/collect code.

- [ ] **Step 3: Push and create the PR without merging**

```bash
GIT_TERMINAL_PROMPT=0 git push -u origin feat/vendor-arbitrage
gh pr create --base main --head feat/vendor-arbitrage --title "feat(WuxianCraft): 商人套利专题页 MVP (0.10.0)" --body-file <pr-body-file>
```

The body starts `Closes #13`, fills all PR template sections, includes exact water/runic/empty values, load/run/off-screen/check evidence, unverified real merchant capture and player instruction to open an alchemy/tailoring supplier once. Risks: estimated prices may differ from actual discounts, external demand is not guaranteed sales, deposit/cancel loss excluded. Rollback is reverting the PR commit; do not merge the PR.

- [ ] **Step 4: Send worker completion**

Send exactly one `worker_done` with the PR URL, evidence, unverified merchant capture and remaining risks. Do not continue working after it confirms.
