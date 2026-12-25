# Material Inventory P0 Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking. This task explicitly forbids helper workers, so execution is inline.

**Goal:** Add a third, character-isolated material-inventory mode with manual/FIFO cost lots, observed item counts, optional Journalator purchase import, and current-auction-house target prices.

**Architecture:** Keep existing price and recipe evaluation in `WuxianCraft.lua`; add one `Inventory.lua` module for storage, pure calculations, Journalator adaptation, read-only expose, and controls anchored inside the existing window. Use copper integers and explicit `nil` for unknown costs/counts/profit. All valuation receives the selected AH price map, and Journalator is read only after a player clicks Import.

**Tech Stack:** WoW Lua 5.1, SavedVariables, Python `unittest` + `lupa`, Wuxian Workshop read-only in-game probes.

---

### Task 1: Executable regression tests

**Files:**
- Create: `tests/test_inventory_p0.py`
- Test: `AddOns/WuxianCraft/Inventory.lua`

- [ ] Write Lua-backed tests that load the real main and inventory files with small three-market fixtures.
- [ ] Cover `ParseCopper("1.5金") == 15000`, positive integer quantity validation, default/pinned item `13468`, character keys, and invalid manual input returning `(nil, reason)` without adding a lot.
- [ ] Cover lot summary with known and unknown costs, FIFO allocation order, remaining cost, and downward stocktake adjustments.
- [ ] Cover craft break-even/target formulas, 10% target profit, resale target, missing-other-reagent skip, craft counts, and different selected-AH prices.
- [ ] Cover buyer invoice mapping, item-link/name fallback, required fields, source/time evidence, stable dedupe keys, duplicate previews, and no Journalator dependency.
- [ ] Cover valuation `profit=nil` and low-confidence reasons for unknown cost, physical/ledger differences, and unknown physical count.
- [ ] Run `py -3.12 -m unittest tests.test_inventory_p0 -v`; expected initial failure is the missing inventory module.

### Task 2: Pure model and persistent ledger

**Files:**
- Create: `AddOns/WuxianCraft/Inventory.lua`
- Modify: `AddOns/WuxianCraft/WuxianCraft.toc`

- [ ] Implement `ns.Inventory` pure functions: `ParseCopper`, `ParseQuantity`, `ParseItemID`, `SummarizeLots`, `AllocateFIFO`, `ComputeTargets`, `ComputeValuation`, and `MapInvoices`.
- [ ] Store `WuxianCraftDB.inventory = {version=1, chars={[charKey]={watch, lots, entries, imported, nextLot, nextEntry}}}`; preserve malformed prior values under a recovery/legacy field instead of discarding them.
- [ ] Lots use `itemID, quantity, remaining, unitCost, totalCost, remainingCost, time, source, ah, dedupeKey, evidence, timeSource`; unknown costs stay `nil`.
- [ ] Implement explicit player-called watch/manual-purchase/opening-stocktake functions. Stocktake accepts a target physical quantity; positive differences create opening lots and negative differences allocate FIFO with an adjustment entry.
- [ ] Load `Inventory.lua` after `WuxianCraft.lua` in the TOC.

### Task 3: Read-only counts and Journalator integration

**Files:**
- Modify: `AddOns/WuxianCraft/Inventory.lua`
- Test: `tests/test_inventory_p0.py`

- [ ] Wrap `C_Item.GetItemCount` and item metadata APIs in `pcall`; retain observation time and distinguish unknown bank components from measured zero.
- [ ] Derive components only from non-secret, nonnegative count deltas; expose the exact inclusion scope and mark unloaded/uncertain parts unknown.
- [ ] Read loaded `Journalator.State.Logs.Invoices` or `Journalator.Archiving.GetRange(0, "Invoices")` under `pcall` only from the Import button.
- [ ] Map buyer invoices to watched items; require positive count/value and item link; use `value/count`, mail-processing time, `ah="unknown"`, source identity and evidence. Report added/duplicate/skipped counts.
- [ ] Do not read Journalator during login, render, expose, or module load; never modify its data or settings.

### Task 4: Third mode and same-window UI

**Files:**
- Modify: `AddOns/WuxianCraft/WuxianCraft.lua`
- Modify: `AddOns/WuxianCraft/Inventory.lua`
- Modify: `AddOns/WuxianCraft/WuxianCraft.toc`

- [ ] Add mode `inventory`, top button `原料库存`, `/zzlr 库存`, pagination routing, and render dispatch while preserving craft/vendor branches.
- [ ] Build one child frame inside `WuxianCraftFrame` containing watch add/remove/pin, purchase and stocktake inputs, explicit Journalator import, and inventory rows.
- [ ] Display separate physical/ledger quantities, weighted/holding cost, current price/source/time, conservative valuation/profit, craft/resale target, craft counts, and concise confidence/status text.
- [ ] Tooltips show the 10% target-profit basis, other-material cost, top usable recipes, per-recipe counts, unknown/difference reasons, and mail/in-progress/listed exclusions.
- [ ] Refresh counts on relevant bag/bank events without opening the window; use fitted fixed-width cells and nonoverlapping controls.
- [ ] Bump TOC, Lua header, and `WINDOW_VER` to `0.12.0`.

### Task 5: Read-only expose and documentation

**Files:**
- Modify: `AddOns/WuxianCraft/Inventory.lua`
- Modify: `skills/wuxian-craft/SKILL.md`

- [ ] Expose `WB:Expose("inventory", ...)` with optional `item` filter, watched items, copied lots, physical/ledger counts, cost completeness, current AH/source/time, valuation, targets, recipe counts, and low-confidence reasons; expose no write operation.
- [ ] Document commands, storage schema, FIFO/weighted-cost behavior, formulas, count scope, Journalator limitations, and unverified player-only actions.
- [ ] Record the offline fixtures and game-only verification boundary without claiming real clicks/imports were tested automatically.

### Task 6: Verification and pull request

**Files:**
- Verify all changed files; create PR metadata only on GitHub.

- [ ] Run `py -3.12 -m unittest discover -s tests -v`, `python tools/check_repo.py`, and `git diff --check origin/main...HEAD`.
- [ ] Run Wuxian Workshop `status`, `check` with zero diagnostics, `load`, and read-only API/Journalator probes. Do not call toggle, protected panels, purchases, confirmations, chat, mail, or trades.
- [ ] Validate hidden/off-screen third-mode layout and old modes, restore hidden state and original player data/view/angle; report every unverified real-click step.
- [ ] Commit only source/tests/docs, push `feat/material-inventory-p0`, and create a `--base main` PR beginning with `Closes #17`; do not merge it.
