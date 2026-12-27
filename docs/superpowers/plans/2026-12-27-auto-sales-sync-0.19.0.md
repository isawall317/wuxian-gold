# Automatic Sales Sync 0.19.0 Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Import Journalator seller invoices and current-character TSM Auction CSV sales automatically, with immutable FIFO accounting and two-way cross-source deduplication.

**Architecture:** Extend `Business.lua` with pure TSM CSV mapping, net-to-gross/fee inference, strict TSM validation, and cross-source matching. Reuse the existing Inventory event frame and its single cancellable trailing timer to run buyer sync followed by seller sync then TSM sync. Keep all automatic summaries in runtime namespace fields and the existing `business.imported` table; do not change either persisted schema version.

**Tech Stack:** WoW Lua 5.1, Python 3.12 `unittest`, Lupa executing the real addon Lua, existing repository static checks.

---

### Task 1: TSM parsing, inference, and atomic commits

**Files:**
- Modify: `AddOns/WuxianCraft/Business.lua`
- Test: `tests/test_business_auto_sync.py`

- [ ] **Step 1: Write failing parser and inference tests**

Test the real Lua functions with the canonical eight-column header, CRLF and headerless rows, malformed rows, `Vendor`/`Trade`, other characters, bad `i:` IDs and non-positive numbers. Assert the inference contract directly:

```python
gross, fee, exact = self.business.InferTSMGross(1456, 0.05)
self.assertEqual((gross, fee, gross - fee, exact), (1533, 77, 1456, True))
```

- [ ] **Step 2: Run the focused tests and confirm missing-function failures**

Run: `py -3.12 -m unittest discover -s tests -p test_business_auto_sync.py -v`
Expected: failures because `ParseTSMCSV`, `MapTSMSales`, and `InferTSMGross` do not exist.

- [ ] **Step 3: Implement pure parsing and nearest-rate inference**

Parse exactly `itemString,stackSize,quantity,price,otherPlayer,player,time,source`. Accept an optional exact header, reject wrong column counts, require `source == "Auction"`, current-character ownership, positive integer stack/quantity/unit-net/time, and a base ID matching `^i:(%d+)`. For net proceeds, choose the nearest integer gross around `net / (1-rate)` and force `fee = gross - net`, preferring an exact `fee == floor(gross*rate+0.5)` solution.

- [ ] **Step 4: Add strict TSM `ValidateSale` branch and commit tests**

Require matching `tsm:` operation/dedupe keys, `feeSource="tsm_inferred"`, `feeEstimated=true`, `ahSource="character_faction"`, `ahInferred=true`, Horde/Alliance AH, positive time, exact `gross-fee=price*quantity`, and the inferred gross/fee pair. Commit through the existing `Business.CommitSale`; test known FIFO cost, unknown cost `nil`, stable imported keys, and every existing rollback injection point.

- [ ] **Step 5: Run focused tests and the previous sales suite**

Run: `py -3.12 -m unittest discover -s tests -p "test_business_*.py" -v`
Expected: all pass.

### Task 2: Two-way cross-source deduplication

**Files:**
- Modify: `AddOns/WuxianCraft/Business.lua`
- Test: `tests/test_business_auto_sync.py`

- [ ] **Step 1: Write failing order and boundary tests**

Cover Journalator-first, TSM-first, exact repeated scans, one TSM aggregate matching several Journalator invoices, 350-second inclusive boundaries, per-item net rounding tolerance, and mismatched item/quantity/net/time. Include two partial Journalator candidates competing for one TSM aggregate so quantity capacity cannot be consumed twice.

- [ ] **Step 2: Run tests and observe duplicate sales**

Expected: both sources currently commit independent rows, so assertions on added counts and sale totals fail.

- [ ] **Step 3: Implement deterministic aggregate matching**

Use same-character `char.sales`, item ID, a 350-second window, exact aggregate quantity, and total-net tolerance of one copper per item. Match a TSM candidate to one or a sparse quantity-DP subset of existing non-TSM sales. In the reverse direction allocate each existing TSM aggregate's quantity/net capacity to sorted Journalator candidates without rewriting either source. Count cross-source matches as duplicates.

- [ ] **Step 4: Run both directions repeatedly**

Run the focused module twice within the test assertions and verify sales, `saleOut`, FIFO remaining quantities, and imported counts remain unchanged on the second scan.

### Task 3: Automatic event chain, shared manual path, and UI/report refresh

**Files:**
- Modify: `AddOns/WuxianCraft/Inventory.lua`
- Modify: `AddOns/WuxianCraft/Business.lua`
- Modify: `AddOns/WuxianCraft/BusinessUI.lua`
- Modify: `AddOns/WuxianCraft/Workflow.lua`
- Test: `tests/test_business_auto_sync.py`
- Test: `tests/test_business_ui.py`
- Test: `tests/test_workflow_render_perf.py`

- [ ] **Step 1: Write failing no-click event tests**

Fire `ADDON_LOADED`, `PLAYER_LOGIN`, `PLAYER_ENTERING_WORLD`, `MAIL_INBOX_UPDATE`, `MAIL_CLOSED`, and `AUCTION_HOUSE_CLOSED` through the existing Inventory event callback. Assert only one active trailing timer, cancellation of the previous callback, one buyer/seller/TSM pass after draining, no second pass for cancelled timers, and safe no-write behavior for absent/empty/failing sources.

- [ ] **Step 2: Extend the existing timer callback**

Keep `ScheduleJournalatorSync` and `_journalatorSyncTimer`; after `ns.SyncJournalatorPurchases(trigger)`, call `ns.SyncAutomaticSales(trigger)`. The latter calls the existing `ns.ImportJournalatorSales` first and new `ns.ImportTSMSales` second. Do not register another event frame or timer.

- [ ] **Step 3: Add runtime status and one visible-window render schedule**

Store only `ns.businessAutoSync` and `ns.businessStatus` at runtime. Format `自动同步：Journalator +N · TSM +M · 重复 D · 跳过 S`; call `ns.SetBusinessStatus` when available and `ns.ScheduleRender(0.2)` only when the existing window is shown. The existing ScheduleRender coalesces any buyer refresh. Keep the manual Journalator button on `ns.ImportJournalatorSales` so it forces the same seller mapping/commit/dedupe path.

- [ ] **Step 4: Test hidden/visible rendering and report updates**

With the window hidden assert no render timer; with it visible assert exactly one scheduled render. Verify today/review derive the new sales from their existing reports, TSM rows show `TSM*`, no automatic window opening occurs, and the 1010×546 sales layout retains its existing coordinates and fitted status width.

### Task 4: Version, documentation, and safety regression

**Files:**
- Modify: `AddOns/WuxianCraft/WuxianCraft.lua`
- Modify: `AddOns/WuxianCraft/Inventory.lua`
- Modify: `AddOns/WuxianCraft/Business.lua`
- Modify: `AddOns/WuxianCraft/BusinessUI.lua`
- Modify: `AddOns/WuxianCraft/Workflow.lua`
- Modify: `AddOns/WuxianCraft/WuxianCraft.toc`
- Modify: `docs/business-ledger.md`
- Modify: `skills/wuxian-craft/SKILL.md`
- Test: related version/static assertions

- [ ] **Step 1: Update tests to require 0.19.0 and scan the new paths**

Assert all window/subframe versions and TOC are 0.19.0. Static checks must reject assignments to `TradeSkillMasterDB` or `Journalator`, new `NewTicker`/`OnUpdate`, protected trade/mail/chat actions, `hooksecurefunc`, `ChatEdit_InsertLink`, new SavedVariables declarations, and version changes to `business.version` or `inventory.version`.

- [ ] **Step 2: Update versions and user-facing accounting documentation**

Document source priority, optional read-only dependencies, the 350-second/tolerance matching rules, TSM unit-net inference and character-faction AH inference, excluded Vendor/Trade/refunds/deposits/listing fees, immutable rows, unknown costs, and the lack of live-client verification.

- [ ] **Step 3: Run all required verification**

```bash
py -3.12 -m unittest discover -s tests -v
py -3.12 tools/check_repo.py
git diff --check
```

Run `mcp__wuxian__check` only against the worktree `AddOns/WuxianCraft`; do not sync, load, reload, or operate the game. Inspect `git diff` and status for generated, backup, cache, private, or unrelated files before committing.

### Task 5: Delivery

**Files:** all verified changes above.

- [ ] **Step 1: Commit the complete tested implementation**

Use a 0.19.0 conventional commit and confirm the branch is based on `origin/main` commit `1e39cc3`.

- [ ] **Step 2: Push only the feature branch and open an unmerged PR**

Push `feat/auto-sales-sync-0.19.0`, open a PR to `main` whose body contains `Closes #45`, and record the commit and PR URL.

- [ ] **Step 3: Report evidence and live-validation gaps**

Send one `worker_done` naming the branch, commit, PR, changed files, trigger/dedupe/inference semantics, test/check totals, and explicit live-client checks still required from the coordinator/player.
