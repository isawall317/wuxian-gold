-- 无限千金（WuxianCraft）0.21.0：备料页决策清单、渐进披露与原料 FIFO 台账
-- 本文件只挂载到现有 WuxianCraftFrame；不新增窗口，不触发任何游戏交易。
-- 成本、实盘与行情一律分开：未知成本/数量/价格保持 nil，绝不用 0 冒充。
-- Journalator/TSM 是可选只读来源：登录/邮箱等事件经同一个去抖计时器自动同步；手工入口保留。
local addonName, ns = ...
local WB = ns.WB or {
	Expose = function() end,
}
local Inventory = {}
ns.Inventory = Inventory

local INVENTORY_VERSION = 1
local DEFAULT_ITEM = 13468
local TARGET_RATE = 0.10
local AH_VALID = { horde = true, alliance = true, neutral = true }
local AH_LABEL = { horde = "部落", alliance = "联盟", neutral = "中立", unknown = "未知" }
local SOURCE_LABEL = { manual = "手工", journalator = "Journalator", opening = "期初/盘点", crafted = "制作" }
local TARGET_RATE_TEXT = "目标净利率=保守净收入的10%"

local function Trim(value)
	return tostring(value or ""):match("^%s*(.-)%s*$")
end

local function FiniteNumber(value)
	local ok, number = pcall(tonumber, value)
	if not ok or number == nil or number ~= number or number == math.huge or number == -math.huge then
		return nil
	end
	return number
end

local function IsInteger(number)
	return number ~= nil and number == math.floor(number)
end

local function Now()
	local ok, value = pcall(time)
	return ok and FiniteNumber(value) or 0
end

local function CopyTable(source)
	local out = {}
	if type(source) ~= "table" then return out end
	for key, value in pairs(source) do out[key] = value end
	return out
end

local function Readable(value)
	if value == nil then return nil end
	if type(value) == "string" then
		value = Trim(value)
		return value ~= "" and value or nil
	end
	return tostring(value)
end

-- ============================ 纯解析 ============================
function Inventory.ParseCopper(text)
	text = Trim(text)
	if text == "" then return nil end
	local number, suffix = text:match("^([+-]?%d*%.?%d+)%s*(.-)$")
	if not number then return nil end
	suffix = Trim(suffix):lower()
	local value = FiniteNumber(number)
	if not value or value < 0 then return nil end
	if suffix == "g" or suffix == "gold" or suffix == "金" then
		local copper = math.floor(value * 10000 + 0.5)
		return copper <= 1e15 and copper or nil
	end
	if suffix ~= "" and suffix ~= "c" and suffix ~= "copper" and suffix ~= "铜" then return nil end
	if not IsInteger(value) or value > 1e15 then return nil end
	return value
end

function Inventory.ParseQuantity(text)
	local value = FiniteNumber(Trim(text))
	if not value or not IsInteger(value) or value <= 0 or value > 1e12 then return nil end
	return value
end

local function ParseCount(text)
	local value = FiniteNumber(Trim(text))
	if not value or not IsInteger(value) or value < 0 or value > 1e12 then return nil end
	return value
end

function Inventory.ParseItemID(value)
	if type(value) == "number" then
		return FiniteNumber(value) and IsInteger(value) and value > 0 and value or nil
	end
	local text = Trim(value)
	if text == "" then return nil end
	local number = text:match("^%d+$")
	if number then
		number = FiniteNumber(number)
		return number and IsInteger(number) and number > 0 and number or nil
	end
	local id = text:lower():match("item:(%d+)")
	id = FiniteNumber(id)
	return id and IsInteger(id) and id > 0 and id or nil
end

-- 只收集“必需且只有一种选择”的材料；可选、多选或字段不完整的槽位明确跳过，不猜测。
function Inventory.CollectRequiredReagents(schematic)
	local result = { items = {}, skippedOptional = 0, skippedMultiple = 0, skippedInvalid = 0 }
	local slots = type(schematic) == "table" and type(schematic.reagentSlotSchematics) == "table"
		and schematic.reagentSlotSchematics or {}
	local enum = rawget(_G, "Enum")
	local basic = enum and enum.CraftingReagentType and enum.CraftingReagentType.Basic or nil
	for _, slot in ipairs(slots) do
		if type(slot) ~= "table" then
			result.skippedInvalid = result.skippedInvalid + 1
		elseif slot.required == false or slot.optional == true
			or (basic ~= nil and slot.reagentType ~= nil and slot.reagentType ~= basic) then
			result.skippedOptional = result.skippedOptional + 1
		else
			local choices = type(slot.reagents) == "table" and slot.reagents or {}
			if #choices ~= 1 then
				result.skippedMultiple = result.skippedMultiple + 1
			else
				local reagent = choices[1]
				local id = type(reagent) == "table" and Inventory.ParseItemID(reagent.itemID) or nil
				local quantity = FiniteNumber(slot.quantityRequired)
				if id and quantity and IsInteger(quantity) and quantity > 0 then
					result.items[#result.items + 1] = { itemID = id, quantity = quantity }
				else
					result.skippedInvalid = result.skippedInvalid + 1
				end
			end
		end
	end
	return result
end

local function NormalizeAH(value)
	value = Trim(value):lower()
	local aliases = { ["部落"] = "horde", ["联盟"] = "alliance", ["中立"] = "neutral",
		horde = "horde", alliance = "alliance", neutral = "neutral" }
	return aliases[value]
end

-- ============================ 角色隔离存档 ============================
local function CharacterIdentity()
	local character, realm, unitRealm, guid
	if type(UnitGUID) == "function" then
		local ok, value = pcall(UnitGUID, "player")
		if ok then guid = Readable(value) end
	end
	if type(UnitName) == "function" then
		local ok, value, server = pcall(UnitName, "player")
		if ok then character, unitRealm = Readable(value), Readable(server) end
	end
	if type(GetRealmName) == "function" then
		local ok, value = pcall(GetRealmName)
		if ok then realm = Readable(value) end
	end
	character = character or "unknown-character"
	-- 本客户端 GetRealmName 为空，但 UnitName 第二返回值有服务器；Journalator 角色名用空格连接。
	if unitRealm then character = character .. " " .. unitRealm end
	realm = realm or "unknown-realm"
	return { key = guid or (character .. "-" .. realm), guid = guid, character = character, realm = realm,
		unitRealm = unitRealm }
end

local function RecoverValue(db, field, value)
	db.legacy = type(db.legacy) == "table" and db.legacy or {}
	local key = "inventory_" .. field
	if db.legacy[key] == nil then
		db.legacy[key] = value
		db.legacy[key .. "_at"] = Now()
		db.legacy[key .. "_note"] = "类型异常的库存字段，仅作恢复备份；未并入当前台账"
	end
end

local function NormalizeWatch(char)
	local valid = {}
	for _, entry in ipairs(type(char.watch) == "table" and char.watch or {}) do
		local id = Inventory.ParseItemID(type(entry) == "table" and entry.itemID or entry)
		if id then
			valid[#valid + 1] = { itemID = id, pinned = entry.pinned == true, addedAt = FiniteNumber(entry.addedAt) or 0 }
		end
	end
	char.watch = valid
end

function ns.EnsureInventoryDB()
	local db = ns.GetDB()
	local inv = db.inventory
	if type(inv) ~= "table" then
		if inv ~= nil then RecoverValue(db, "root", inv) end
		inv = {}
		db.inventory = inv
	end
	if inv.version ~= INVENTORY_VERSION then inv.version = INVENTORY_VERSION end
	if type(inv.chars) ~= "table" then
		if inv.chars ~= nil then inv.recovered = { chars = inv.chars, at = Now() } end
		inv.chars = {}
	end
	for key, char in pairs(inv.chars) do
		if type(char) ~= "table" then
			inv.recovered = type(inv.recovered) == "table" and inv.recovered or {}
			inv.recovered["char_" .. tostring(key)] = char
			inv.chars[key] = nil
		else
			if type(char.watch) ~= "table" then RecoverValue(db, "watch_" .. tostring(key), char.watch) end
			if type(char.lots) ~= "table" then RecoverValue(db, "lots_" .. tostring(key), char.lots) end
			if type(char.entries) ~= "table" then char.entries = {} end
			if type(char.imported) ~= "table" then char.imported = {} end
			char.nextLot = FiniteNumber(char.nextLot) or 0
			char.nextEntry = FiniteNumber(char.nextEntry) or 0
			NormalizeWatch(char)
		end
	end
	return inv
end

function ns.GetInventoryChar()
	local inv = ns.EnsureInventoryDB()
	local identity = CharacterIdentity()
	local char = inv.chars[identity.key]
	if type(char) ~= "table" then
		char = { initialized = true, identity = identity, watch = {}, lots = {}, entries = {}, imported = {},
			nextLot = 0, nextEntry = 0 }
		char.watch[1] = { itemID = DEFAULT_ITEM, pinned = true, addedAt = Now() }
		inv.chars[identity.key] = char
	end
	char.identity = identity
	return char
end

-- 对外只读报告使用临时视图，不规范化或创建 SavedVariables，也不改角色身份。
local function PeekInventoryChar()
	local identity = CharacterIdentity()
	local out = { identity = identity, watch = {}, lots = {}, entries = {}, imported = {}, nextLot = 0, nextEntry = 0 }
	local db = ns.GetDB()
	local inv = type(db.inventory) == "table" and db.inventory or nil
	local chars = inv and type(inv.chars) == "table" and inv.chars or nil
	local char = chars and chars[identity.key] or nil
	if type(char) ~= "table" then
		out.watch[1] = { itemID = DEFAULT_ITEM, pinned = true, addedAt = 0 }
		return out
	end
	for _, entry in ipairs(type(char.watch) == "table" and char.watch or {}) do
		local id = Inventory.ParseItemID(type(entry) == "table" and entry.itemID or entry)
		if id then
			out.watch[#out.watch + 1] = { itemID = id,
				pinned = type(entry) == "table" and entry.pinned == true,
				addedAt = type(entry) == "table" and FiniteNumber(entry.addedAt) or 0 }
		end
	end
	out.lots = type(char.lots) == "table" and char.lots or out.lots
	out.entries = type(char.entries) == "table" and char.entries or out.entries
	out.imported = type(char.imported) == "table" and char.imported or out.imported
	return out
end
-- 只读快照入口：供 Business 只读报告与流程驾驶舱使用；绝不创建或规范化存档。
ns.PeekInventoryChar = PeekInventoryChar

local function ItemMetadata(id)
	id = Inventory.ParseItemID(id)
	local name, quality, source
	local itemAPI = rawget(_G, "C_Item")
	local functions = {}
	if type(itemAPI) == "table" then
		if type(itemAPI.GetItemInfo) == "function" then functions[#functions + 1] = itemAPI.GetItemInfo end
		if type(itemAPI.GetItemInfoInstant) == "function" then functions[#functions + 1] = itemAPI.GetItemInfoInstant end
	end
	for _, fn in ipairs(functions) do
		local ok, value, _, itemQuality = pcall(fn, id)
		if ok then
			if not name and type(value) == "string" and Trim(value) ~= "" then name = Trim(value) end
			if itemQuality ~= nil then quality = FiniteNumber(itemQuality) end
		end
	end
	local data = rawget(_G, "WuxianCraftData")
	local item = data and type(data.items) == "table" and data.items[id] or nil
	if not name and type(item) == "table" and type(item.name) == "string" and item.name ~= "" then
		name, source = item.name, "data"
	else
		source = name and "api" or "fallback"
	end
	return { itemID = id, name = name or ("物品 #" .. tostring(id)), nameSource = source,
		quality = quality or (type(item) == "table" and FiniteNumber(item.q)) or nil }
end
ns.GetInventoryItem = ItemMetadata

local function SortedWatch(char)
	local list = {}
	for _, entry in ipairs(char.watch or {}) do list[#list + 1] = entry end
	table.sort(list, function(a, b)
		if (a.pinned == true) ~= (b.pinned == true) then return a.pinned == true end
		if (a.addedAt or 0) == (b.addedAt or 0) then return a.itemID < b.itemID end
		return (a.addedAt or 0) < (b.addedAt or 0)
	end)
	return list
end

local function TrackInventoryItem(id)
	if type(ns.TrackInventoryItem) ~= "function" then return false end
	return ns.TrackInventoryItem(id)
end

-- 旧存档保持原 watch 三元组；只在运行时把它们并入搜索捕获与价格表追踪集合。
function ns.SyncInventoryTracking()
	local inv = ns.EnsureInventoryDB()
	for _, char in pairs(inv.chars) do
		for _, entry in ipairs(char.watch or {}) do TrackInventoryItem(entry.itemID) end
	end
	return true
end

function ns.AddInventoryWatch(text)
	local id = Inventory.ParseItemID(text)
	if not id then return nil, "invalid_item" end
	local char = ns.GetInventoryChar()
	for _, entry in ipairs(char.watch) do
		if entry.itemID == id then
			TrackInventoryItem(id)
			return nil, "already_watched"
		end
	end
	local entry = { itemID = id, pinned = false, addedAt = Now() }
	char.watch[#char.watch + 1] = entry
	TrackInventoryItem(id)
	return entry
end

function ns.RemoveInventoryWatch(id)
	id = Inventory.ParseItemID(id)
	if not id then return false, "invalid_item" end
	local char = ns.GetInventoryChar()
	for index, entry in ipairs(char.watch) do
		if entry.itemID == id then
			table.remove(char.watch, index)
			return true
		end
	end
	return false, "not_watched"
end

function ns.ToggleInventoryPin(id)
	id = Inventory.ParseItemID(id)
	if not id then return false, "invalid_item" end
	local char = ns.GetInventoryChar()
	for _, entry in ipairs(char.watch) do
		if entry.itemID == id then
			entry.pinned = not (entry.pinned == true)
			return true, entry.pinned
		end
	end
	return false, "not_watched"
end

-- ============================ 批次与 FIFO ============================
local function LotKnownCost(lot)
	return FiniteNumber(lot.remainingCost), FiniteNumber(lot.remaining)
end

function Inventory.SummarizeLots(lots, itemID)
	local out = { quantity = 0, knownQuantity = 0, unknownQuantity = 0, knownCost = 0,
		holdingCost = nil, weightedAverage = nil, costComplete = true, lots = 0 }
	if type(lots) ~= "table" then return out end
	for _, lot in pairs(lots) do
		local id = Inventory.ParseItemID(type(lot) == "table" and lot.itemID or nil)
		local remaining = type(lot) == "table" and FiniteNumber(lot.remaining) or nil
		if id and (not itemID or id == itemID) and remaining and remaining > 0 then
			out.lots = out.lots + 1
			out.quantity = out.quantity + remaining
			local cost = type(lot) == "table" and FiniteNumber(lot.remainingCost) or nil
			if cost ~= nil then
				out.knownQuantity = out.knownQuantity + remaining
				out.knownCost = out.knownCost + cost
			else
				out.unknownQuantity = out.unknownQuantity + remaining
			end
		end
	end
	out.costComplete = out.unknownQuantity == 0
	out.holdingCost = out.costComplete and out.knownCost or nil
	out.weightedAverage = out.knownQuantity > 0 and (out.knownCost / out.knownQuantity) or nil
	return out
end

function Inventory.AllocateFIFO(lots, itemID, quantity)
	local result = { allocations = {}, totalCost = 0, knownCost = 0, complete = true, quantity = 0,
		shortage = 0 }
	quantity = FiniteNumber(quantity)
	if type(lots) ~= "table" or not quantity or quantity < 0 then
		result.totalCost, result.complete = nil, false
		return result
	end
	local queue = {}
	for _, lot in pairs(lots) do
		local id = Inventory.ParseItemID(type(lot) == "table" and lot.itemID or nil)
		local remaining = type(lot) == "table" and FiniteNumber(lot.remaining) or nil
		if id and id == itemID and remaining and remaining > 0 then queue[#queue + 1] = lot end
	end
	table.sort(queue, function(a, b)
		local at, bt = FiniteNumber(a.time) or 0, FiniteNumber(b.time) or 0
		if at == bt then return (FiniteNumber(a.id) or 0) < (FiniteNumber(b.id) or 0) end
		return at < bt
	end)
	local left = quantity
	for _, lot in ipairs(queue) do
		if left <= 0 then break end
		local remaining = FiniteNumber(lot.remaining)
		local take = math.min(left, remaining)
		local cost, remainingCost = LotKnownCost(lot)
		local allocated
		if cost ~= nil then
			allocated = take == remaining and cost or math.floor(cost * take / remaining + 0.5)
			allocated = math.max(0, math.min(cost, allocated))
			result.knownCost = result.knownCost + allocated
		else
			result.complete = false
		end
		result.allocations[#result.allocations + 1] = { lot = lot, lotID = lot.id, quantity = take,
			cost = allocated }
		result.quantity = result.quantity + take
		left = left - take
	end
	result.shortage = math.max(0, left)
	if result.shortage > 0 then result.complete = false end
	result.totalCost = result.complete and result.knownCost or nil
	return result
end

local function NextID(char, field)
	char[field] = (FiniteNumber(char[field]) or 0) + 1
	return char[field]
end

local function AddEntry(char, entry)
	entry.id = NextID(char, "nextEntry")
	entry.recordedAt = Now()
	char.entries[#char.entries + 1] = entry
	return entry
end

local function ExistingDedupe(char, key)
	if not key then return nil end
	if char.imported[key] then return char.imported[key] end
	for _, lot in pairs(char.lots or {}) do
		if type(lot) == "table" and lot.dedupeKey == key then return lot.id end
	end
	return nil
end

function ns.AddInventoryLot(itemID, quantity, unitCost, totalCost, source, ah, evidence, dedupeKey, lotTime)
	itemID = Inventory.ParseItemID(itemID)
	quantity = Inventory.ParseQuantity(quantity)
	source = (source == "journalator" or source == "opening" or source == "crafted") and source or "manual"
	if not itemID then return nil, "invalid_item" end
	if not quantity then return nil, "invalid_quantity" end
	unitCost = FiniteNumber(unitCost)
	totalCost = FiniteNumber(totalCost)
	if totalCost == nil and unitCost ~= nil then
		if not IsInteger(unitCost) or unitCost <= 0 then return nil, "invalid_unit_cost" end
		totalCost = unitCost * quantity
	elseif totalCost ~= nil then
		if not IsInteger(totalCost) or totalCost <= 0 then return nil, "invalid_total_cost" end
		if unitCost ~= nil and (not IsInteger(unitCost) or unitCost <= 0) then return nil, "invalid_unit_cost" end
		if unitCost == nil then unitCost = math.floor(totalCost / quantity + 0.5) end
	elseif source ~= "opening" and source ~= "crafted" then
		return nil, "missing_cost"
	end
	local char = ns.GetInventoryChar()
	if dedupeKey and ExistingDedupe(char, dedupeKey) then return nil, "duplicate" end
	local acquiredAt = FiniteNumber(lotTime) or Now()
	local lot = {
		id = NextID(char, "nextLot"), itemID = itemID, quantity = quantity, remaining = quantity,
		unitCost = unitCost, totalCost = totalCost, remainingCost = totalCost, time = acquiredAt,
		source = source, ah = NormalizeAH(ah) or "unknown", evidence = CopyTable(evidence),
		dedupeKey = dedupeKey,
		timeSource = source == "journalator" and "mail_processed"
			or source == "crafted" and "craft_result" or nil,
	}
	char.lots[#char.lots + 1] = lot
	if dedupeKey then char.imported[dedupeKey] = lot.id end
	local entryType = source == "opening" and "opening" or source == "crafted" and "craft_output" or "purchase"
	AddEntry(char, { type = entryType, lotID = lot.id,
		itemID = itemID, quantity = quantity, unitCost = unitCost, totalCost = totalCost,
		source = source, ah = lot.ah, time = lot.time, dedupeKey = dedupeKey,
		craftOperationID = FiniteNumber(lot.evidence.operationID),
		costComplete = lot.evidence.costComplete,
		knownCost = FiniteNumber(lot.evidence.knownConsumedCost),
		evidence = lot.evidence })
	return lot
end

function ns.RecordManualPurchase(itemID, quantity, unitCost, totalCost, ah)
	quantity = Inventory.ParseQuantity(quantity)
	if not quantity then return nil, "invalid_quantity" end
	unitCost = unitCost ~= nil and Inventory.ParseCopper(unitCost) or nil
	totalCost = totalCost ~= nil and Inventory.ParseCopper(totalCost) or nil
	if unitCost ~= nil and totalCost ~= nil then return nil, "ambiguous_cost" end
	if unitCost == nil and totalCost == nil then return nil, "missing_cost" end
	return ns.AddInventoryLot(itemID, quantity, unitCost, totalCost, "manual", ah,
		{ type = "manual_entry" }, nil)
end

function ns.StocktakeInventory(itemID, targetQuantity, unitCost, totalCost, ah)
	itemID = Inventory.ParseItemID(itemID)
	targetQuantity = ParseCount(targetQuantity)
	if not itemID then return { ok = false, reason = "invalid_item" } end
	if not targetQuantity then return { ok = false, reason = "invalid_quantity" } end
	unitCost = unitCost ~= nil and Inventory.ParseCopper(unitCost) or nil
	totalCost = totalCost ~= nil and Inventory.ParseCopper(totalCost) or nil
	if unitCost ~= nil and totalCost ~= nil then return { ok = false, reason = "ambiguous_cost" } end
	local char = ns.GetInventoryChar()
	local before = Inventory.SummarizeLots(char.lots, itemID)
	local difference = targetQuantity - before.quantity
	if difference == 0 then return { ok = true, difference = 0, changed = false, before = before.quantity } end
	if difference > 0 then
		local lot, reason = ns.AddInventoryLot(itemID, difference, unitCost, totalCost, "opening", ah,
			{ type = "stocktake_opening" }, nil)
		if not lot then return { ok = false, reason = reason } end
		return { ok = true, difference = difference, changed = true, lot = lot, before = before.quantity }
	end
	local allocation = Inventory.AllocateFIFO(char.lots, itemID, -difference)
	if allocation.shortage > 0 then return { ok = false, reason = "ledger_shortage" } end
	for _, part in ipairs(allocation.allocations) do
		local lot = part.lot
		lot.remaining = (FiniteNumber(lot.remaining) or 0) - part.quantity
		if part.cost ~= nil then
			lot.remainingCost = math.max(0, (FiniteNumber(lot.remainingCost) or 0) - part.cost)
		end
	end
	AddEntry(char, { type = "stocktake", itemID = itemID, quantity = difference,
		totalCost = allocation.totalCost, knownCost = allocation.knownCost,
		costComplete = allocation.complete, source = "opening", ah = "unknown", time = Now(),
		evidence = { type = "stocktake_reduction", fifo = true } })
	return { ok = true, difference = difference, changed = true, before = before.quantity,
		cost = allocation.totalCost, knownCost = allocation.knownCost, costComplete = allocation.complete }
end

-- ============================ 目标买价与估值（纯计算） ============================
local function PositivePrice(pm, id)
	local rec = type(pm) == "table" and pm[id] or nil
	local price = type(rec) == "table" and FiniteNumber(rec.p) or nil
	return price and price > 0 and price or nil, rec
end

local function ConservativeSale(pm, itemID, out, fee)
	local price, rec = PositivePrice(pm, itemID)
	if not price then return nil, rec end
	local cons = ns.CalculateConservative({ cost = 1, revenue = price, price = price,
		qty = type(rec) == "table" and FiniteNumber(rec.q) or 0, out = out or 1, fee = fee,
		known = true, nextPrice = type(rec) == "table" and FiniteNumber(rec.p2) or nil })
	local consPrice = type(cons) == "table" and FiniteNumber(cons.price) or nil
	if not consPrice or consPrice <= 0 then return nil, rec end
	return consPrice * (out or 1) * (1 - fee), rec, consPrice
end

function Inventory.ComputeTargets(itemID, pm, rows, fee, targetRate, physical, prepared)
	itemID = Inventory.ParseItemID(itemID)
	fee = FiniteNumber(fee) or 0.05
	targetRate = FiniteNumber(targetRate) or TARGET_RATE
	physical = FiniteNumber(physical)
	local out = { itemID = itemID, ah = type(pm) == "table" and pm.ah or nil, targetRate = targetRate,
		recipes = {}, skipped = 0, target = nil, targetSource = nil, craftTarget = nil,
		craftBreakEven = nil, resaleTarget = nil, craftCount = nil, maxCraftCount = nil }
	local net, rec, consPrice = ConservativeSale(pm, itemID, 1, fee)
	out.currentPrice = net and PositivePrice(pm, itemID) or nil
	out.conservativePrice = consPrice
	out.conservativeNet = net
	out.currentPriceSource = type(rec) == "table" and rec.src or nil
	out.currentPriceTime = type(rec) == "table" and FiniteNumber(rec.t) or (type(pm) == "table" and pm.observed or nil)
	if net then out.resaleTarget = net * (1 - targetRate) end
	local function AddRecipe(row, use, otherCost, valid, revenue, outCount, mainPrice, mainRec)
		if not use or use <= 0 or not valid or not mainPrice or revenue <= 0 then
			out.skipped = out.skipped + 1
		else
			local cons = ns.CalculateConservative({ cost = otherCost > 0 and otherCost or 1,
				revenue = revenue, price = mainPrice, qty = type(mainRec) == "table" and FiniteNumber(mainRec.q) or 0,
				out = outCount, fee = fee, known = true,
				nextPrice = type(mainRec) == "table" and FiniteNumber(mainRec.p2) or nil })
			local rowConsPrice = type(cons) == "table" and FiniteNumber(cons.price) or nil
			if not rowConsPrice then
				out.skipped = out.skipped + 1
			else
				local conservativeNet = rowConsPrice * outCount * (1 - fee)
				local targetProfit = conservativeNet * targetRate
				local breakEven = (conservativeNet - otherCost) / use
				local target = (conservativeNet - otherCost - targetProfit) / use
				local count = physical ~= nil and math.floor(physical / use) or nil
				out.recipes[#out.recipes + 1] = { item = row.item, name = row.name or row.recipe,
					recipe = row.recipe, use = use, out = outCount, otherCost = otherCost,
					conservativeNet = conservativeNet, breakEven = breakEven, target = target,
					craftCount = count }
				if not out.maxCraftCount or (count or -1) > out.maxCraftCount then out.maxCraftCount = count end
			end
		end
	end
	if prepared and itemID then
		for _, relation in ipairs(prepared[itemID] or {}) do
			local recipe = relation.recipe
			local otherCost, valid = 0, recipe.productsValid
			-- 保留原材料顺序与原始价格键；只复用解析结果，不汇总后相减而改变浮点结果。
			for _, reagent in ipairs(recipe.reagents) do
				if reagent.itemID ~= itemID then
					if reagent.price then otherCost = otherCost + reagent.price * reagent.quantity
					else valid = false end
				end
			end
			AddRecipe(recipe.row, relation.use, otherCost, valid, recipe.revenue,
				recipe.outCount, recipe.mainPrice, recipe.mainRec)
		end
	else
		-- 公共纯计算入口保持原行为；无效目标 ID（解析为 nil）也走这条原扫描路径。
		for _, row in ipairs(type(rows) == "table" and rows or {}) do
			local use, related = 0, false
			for _, reagent in ipairs(row.reags or {}) do
				if Inventory.ParseItemID(reagent[1]) == itemID then
					related = true
					use = use + (FiniteNumber(reagent[2]) or 0)
				end
			end
			if related then
				local otherCost, valid = 0, true
				for _, reagent in ipairs(row.reags or {}) do
					if Inventory.ParseItemID(reagent[1]) ~= itemID then
						local price = PositivePrice(pm, reagent[1])
						if price then otherCost = otherCost + price * (FiniteNumber(reagent[2]) or 0)
						else valid = false end
					end
				end
				local revenue = 0
				for _, product in ipairs(row.prods or {}) do
					local price = PositivePrice(pm, product[1])
					if price then revenue = revenue + price * (FiniteNumber(product[2]) or 0)
					else valid = false end
				end
				local outCount = math.max(1, FiniteNumber(row.out) or 1)
				local mainPrice = PositivePrice(pm, row.item)
				local mainRec = type(pm) == "table" and pm[row.item] or nil
				AddRecipe(row, use, otherCost, valid, revenue, outCount, mainPrice, mainRec)
			end
		end
	end
	table.sort(out.recipes, function(a, b)
		if a.target == b.target then return (a.item or 0) < (b.item or 0) end
		return a.target > b.target
	end)
	local first = out.recipes[1]
	if first then
		out.craftTarget, out.craftBreakEven, out.craftCount = first.target, first.breakEven, first.craftCount
	end
	local craft, resale = out.craftTarget, out.resaleTarget
	if craft ~= nil and (resale == nil or craft >= resale) then out.target, out.targetSource = craft, "craft"
	elseif resale ~= nil then out.target, out.targetSource = resale, "resale" end
	return out
end

-- 每次库存报告只扫描一遍配方：目标物品 -> 相关配方，材料 ID 在每个配方中仅解析一次。
local function BuildTargetIndex(pm, rows)
	local byItem = {}
	for _, row in ipairs(type(rows) == "table" and rows or {}) do
		local reagents, useByItem = {}, {}
		for _, reagent in ipairs(row.reags or {}) do
			local itemID = Inventory.ParseItemID(reagent[1])
			local price = PositivePrice(pm, reagent[1])
			local quantity = FiniteNumber(reagent[2]) or 0
			reagents[#reagents + 1] = { itemID = itemID, price = price, quantity = quantity }
			if itemID then useByItem[itemID] = (useByItem[itemID] or 0) + quantity end
		end
		local revenue, productsValid = 0, true
		for _, product in ipairs(row.prods or {}) do
			local price = PositivePrice(pm, product[1])
			if price then revenue = revenue + price * (FiniteNumber(product[2]) or 0)
			else productsValid = false end
		end
		local mainPrice, mainRec = PositivePrice(pm, row.item)
		local recipe = { row = row, reagents = reagents, revenue = revenue, productsValid = productsValid,
			outCount = math.max(1, FiniteNumber(row.out) or 1), mainPrice = mainPrice, mainRec = mainRec }
		for itemID, use in pairs(useByItem) do
			local relations = byItem[itemID]
			if not relations then relations = {}; byItem[itemID] = relations end
			relations[#relations + 1] = { recipe = recipe, use = use }
		end
	end
	return byItem
end

function Inventory.ComputeValuation(input)
	input = type(input) == "table" and input or {}
	local physical = FiniteNumber(input.physical)
	local currentPrice = FiniteNumber(input.currentPrice)
	local net = FiniteNumber(input.conservativeNet)
	local ledger = type(input.ledger) == "table" and input.ledger or {}
	local ledgerQuantity = FiniteNumber(ledger.quantity) or 0
	local costComplete = ledger.costComplete == true
	local holdingCost = costComplete and FiniteNumber(ledger.holdingCost) or nil
	local out = { physical = physical, ledger = ledgerQuantity, holdingCost = holdingCost,
		knownCost = FiniteNumber(ledger.knownCost), difference = nil, replacementCost = nil,
		conservativeValue = nil, profit = nil, lowConfidence = false, reasons = {} }
	if physical == nil then
		out.reasons[#out.reasons + 1] = "physical_unknown"
	else
		out.difference = physical - ledgerQuantity
		if out.difference ~= 0 then out.reasons[#out.reasons + 1] = "ledger_mismatch" end
		if currentPrice ~= nil then out.replacementCost = physical * currentPrice end
		if net ~= nil then out.conservativeValue = physical * net end
	end
	if not costComplete then out.reasons[#out.reasons + 1] = "unknown_cost" end
	out.lowConfidence = #out.reasons > 0
	if #out.reasons == 0 and holdingCost ~= nil and out.conservativeValue ~= nil then
		out.profit = out.conservativeValue - holdingCost
	end
	return out
end

-- ============================ 只读实盘 ============================
local function SafeCount(id, includeBank, includeReagentBank, includeAccountBank)
	local itemAPI = rawget(_G, "C_Item")
	local fn = type(itemAPI) == "table" and itemAPI.GetItemCount or nil
	if type(fn) ~= "function" then return nil, "api_unavailable" end
	local ok, value = pcall(fn, id, includeBank == true, false, includeReagentBank == true, includeAccountBank == true)
	if not ok then return nil, "read_failed" end
	if type(issecretvalue) == "function" then
		local secretOK, secret = pcall(issecretvalue, value)
		if not secretOK then return nil, "secret_check_failed" end
		if secret then return nil, "secret" end
	end
	value = FiniteNumber(value)
	if not value or value < 0 or not IsInteger(value) then return nil, "invalid_count" end
	return value
end

local function ContainerHasSlots(index)
	local container = rawget(_G, "C_Container")
	if not index or type(container) ~= "table" or type(container.GetContainerNumSlots) ~= "function" then return nil end
	local ok, slots = pcall(container.GetContainerNumSlots, index)
	slots = ok and FiniteNumber(slots) or nil
	if slots == nil or slots < 0 then return nil end
	return slots > 0
end

local function AnyContainerLoaded(first, last)
	if not first or not last then return nil end
	local found, unknown = false, false
	for index = first, last do
		local loaded = ContainerHasSlots(index)
		if loaded == nil then unknown = true elseif loaded then found = true end
	end
	if unknown then return nil end
	return found
end

local function BankTypeViewable(bankType)
	local bank = rawget(_G, "C_Bank")
	if bankType == nil or type(bank) ~= "table" or type(bank.FetchViewableBankTypes) ~= "function" then return nil end
	local ok, types = pcall(bank.FetchViewableBankTypes)
	if not ok or type(types) ~= "table" then return nil end
	for _, value in ipairs(types) do
		if value == bankType then return true end
	end
	return false
end

function Inventory.ReadPhysical(itemID)
	itemID = Inventory.ParseItemID(itemID)
	local observedAt = Now()
	local out = { itemID = itemID, quantity = nil, observedAt = observedAt, complete = false,
		components = { bag = nil, bank = nil, reagentBank = nil, accountBank = nil }, reason = nil,
		scope = "bags+bank+reagentBank", accountIncluded = false }
	if not itemID then out.reason = "invalid_item"; return out end
	local bag = SafeCount(itemID, false, false, false)
	out.components.bag = bag
	if bag == nil then out.reason = "bag_read_failed"; return out end
	-- 银行事件只说明玩家打开过银行；各分项还要有已加载容器的只读证据。
	-- 容器未加载时 API 可能直接少算该项，因此不能把差值 0 当成“这里确实没有”。
	if ns.inventoryBankLoaded ~= true then
		out.reason = "bank_not_observed"
		return out
	end
	local bagIndex = rawget(_G, "Enum") and rawget(_G, "Enum").BagIndex or nil
	local bankLoaded = AnyContainerLoaded(bagIndex and bagIndex.CharacterBankTab_1,
		bagIndex and bagIndex.CharacterBankTab_9)
	local reagentLoaded = ContainerHasSlots(bagIndex and bagIndex.ReagentBag)
	if bankLoaded ~= true or reagentLoaded ~= true then
		out.reason = "bank_component_not_loaded"
		return out
	end
	local withBank = SafeCount(itemID, true, false, false)
	local withReagent = SafeCount(itemID, true, true, false)
	local withAccount = SafeCount(itemID, true, true, true)
	if withBank == nil or withReagent == nil then
		out.reason = "bank_component_unknown"
		return out
	end
	local bank, reagent = withBank - bag, withReagent - withBank
	if bank < 0 or reagent < 0 then
		out.reason = "inconsistent_components"
		return out
	end
	out.components.bank, out.components.reagentBank = bank, reagent
	out.quantity, out.complete = withReagent, true
	local bankType = rawget(_G, "Enum") and rawget(_G, "Enum").BankType or nil
	local accountLoaded = BankTypeViewable(bankType and bankType.Account)
	local accountTabs = AnyContainerLoaded(bagIndex and bagIndex.AccountBankTab_1,
		bagIndex and bagIndex.AccountBankTab_9)
	if accountLoaded == true and accountTabs == true and withAccount ~= nil then
		local account = withAccount - withReagent
		if account < 0 then
			out.reason = "inconsistent_components"
			out.quantity, out.complete = nil, false
			return out
		end
		out.components.accountBank = account
		out.scope = "bags+bank+reagentBank+accountBank"
		out.accountIncluded = true
		out.quantity = withAccount
	end
	return out
end

-- ============================ Journalator 映射（纯函数） ============================
local function NormalizeName(value)
	return Trim(value):lower()
end

local function NormalizeCharacter(value)
	return (NormalizeName(value):gsub("[-%s]+", " "))
end

function Inventory.MapInvoices(invoices, watched, existing, context)
	context = type(context) == "table" and context or {}
	existing = type(existing) == "table" and existing or {}
	local result = { candidates = {}, duplicates = {}, skipped = {}, ignored = 0, total = 0 }
	local seen = {}
	for index, invoice in ipairs(type(invoices) == "table" and invoices or {}) do
		result.total = result.total + 1
		if type(invoice) ~= "table" or invoice.invoiceType ~= "buyer" then
			result.ignored = result.ignored + 1
		elseif type(invoice.itemLink) ~= "string" or Trim(invoice.itemLink) == "" then
			result.skipped[#result.skipped + 1] = { index = index, reason = "missing_item_link",
				itemName = invoice.itemName }
		else
			local id = Inventory.ParseItemID(invoice.itemLink)
			if not id and type(invoice.itemName) == "string" then
				local matches = {}
				for watchedID, watchedName in pairs(type(watched) == "table" and watched or {}) do
					if type(watchedName) == "string" and NormalizeName(watchedName) == NormalizeName(invoice.itemName) then
						matches[#matches + 1] = tonumber(watchedID)
					end
				end
				if #matches == 1 then id = matches[1] end
			end
			if not id or (not watched[id] and context.autoWatch ~= true) then
				result.ignored = result.ignored + 1
			else
				local count = FiniteNumber(invoice.count)
				local value = FiniteNumber(invoice.value)
				local at = FiniteNumber(invoice.time)
				local source = type(invoice.source) == "table" and invoice.source or {}
				local character = Readable(source.character or source.characterName or source.name)
				if context.autoWatch ~= true then character = character or context.character end
				local realm = Readable(source.realm) or context.realm
				local reason
				if context.autoWatch == true and not character then reason = "missing_character"
				elseif not count or not IsInteger(count) or count <= 0 then reason = "invalid_count"
				elseif not value or not IsInteger(value) or value <= 0 then reason = "invalid_value"
				elseif not at or not IsInteger(at) or at <= 0 then reason = "invalid_time"
				elseif context.character and character and NormalizeCharacter(character) ~= NormalizeCharacter(context.character) then
					reason = "other_character"
				elseif context.realm and realm and NormalizeName(realm) ~= NormalizeName(context.realm) then
					reason = "other_realm"
				end
				if reason then
					result.skipped[#result.skipped + 1] = { index = index, reason = reason,
						itemID = id, itemName = invoice.itemName }
				else
					local key = table.concat({ "journalator", tostring(character or "unknown-character"),
						tostring(realm or "unknown-realm"), tostring(at), tostring(id), tostring(count),
						tostring(value) }, ":")
					local candidate = { itemID = id, quantity = count, unitCost = math.floor(value / count + 0.5),
						totalCost = value, time = at, source = "journalator", ah = "unknown",
						dedupeKey = key, timeSource = "mail_processed",
						evidence = { type = "journalator_invoice", timeSource = "mail_processed",
							character = character, realm = realm } }
					if existing[key] or seen[key] then result.duplicates[#result.duplicates + 1] = candidate
					else
						seen[key] = true
						result.candidates[#result.candidates + 1] = candidate
					end
				end
			end
		end
	end
	return result
end

local function ReadJournalatorInvoices()
	local journalator = rawget(_G, "Journalator")
	if type(journalator) ~= "table" then return nil, "not_loaded" end
	local logs = journalator.State and journalator.State.Logs and journalator.State.Logs.Invoices
	if type(logs) == "table" and #logs > 0 then return logs, "state" end
	local archiving = journalator.Archiving
	if type(archiving) == "table" and type(archiving.GetRange) == "function" then
		local ok, invoices = pcall(archiving.GetRange, 0, "Invoices")
		if ok and type(invoices) == "table" then return invoices, "archive" end
		return nil, "read_failed"
	end
	if type(logs) == "table" then return logs, "state_empty" end
	return nil, "invoices_unavailable"
end

local function ImportJournalator(autoWatch, trigger)
	local invoices, source = ReadJournalatorInvoices()
	if not invoices then return { ok = false, reason = source or "unavailable", added = 0, watched = 0,
		duplicates = 0, skipped = 0 } end
	if #invoices == 0 then return { ok = false, reason = "no_records", added = 0, watched = 0,
		duplicates = 0, skipped = 0 } end
	local char = ns.GetInventoryChar()
	local watched = {}
	for _, entry in ipairs(char.watch) do watched[entry.itemID] = ItemMetadata(entry.itemID).name end
	local context = CopyTable(char.identity)
	-- Journalator 的 realm 是 PvE/PvP 等记录域，可能不同于 UnitName 的具体服务器名。
	local journalatorSource = rawget(_G, "Journalator")
	journalatorSource = journalatorSource and journalatorSource.State and journalatorSource.State.Source or nil
	local journalatorRealm = type(journalatorSource) == "table" and Readable(journalatorSource.realm) or nil
	if journalatorRealm then context.realm = journalatorRealm end
	context.autoWatch = autoWatch == true
	context.autoWatch = autoWatch == true
	local mapped = Inventory.MapInvoices(invoices, watched, char.imported, context)
	local added, watchedAdded = 0, 0
	for _, candidate in ipairs(mapped.candidates) do
		candidate.evidence.trigger = trigger
		local lot = ns.AddInventoryLot(candidate.itemID, candidate.quantity, candidate.unitCost,
			candidate.totalCost, "journalator", "unknown", candidate.evidence, candidate.dedupeKey, candidate.time)
		if lot then
			added = added + 1
			if autoWatch and ns.AddInventoryWatch(candidate.itemID) then watchedAdded = watchedAdded + 1 end
		end
	end
	return { ok = true, source = source, scanned = mapped.total, added = added, watched = watchedAdded,
		ignored = mapped.ignored, duplicates = #mapped.duplicates, skipped = #mapped.skipped,
		skippedReasons = mapped.skipped }
end

-- 手动按钮保持原口径：只导入玩家已关注的物品。
function ns.ImportJournalator()
	return ImportJournalator(false, "manual_button")
end

-- 自动回填/增量同步允许新物品进入台账，再自动关注；重复记录不会重置玩家的移除关注操作。
function ns.SyncJournalatorPurchases(trigger)
	return ImportJournalator(true, trigger or "event")
end

-- ============================ 只读报告 ============================
local function PriceSourceLabel(source, at)
	local label = source == "ah" and "本拍卖行搜索" or source == "scan" and "本拍卖行扫描"
		or source == "scan0" and "本拍卖行无挂单/咕咕兜底" or source == "gg" and "本拍卖行咕咕快照"
		or source == "none" and "缺价" or "缺价"
	if at then return label .. " · " .. tostring(at) end
	return label
end

local function ComponentText(components, complete)
	if not complete then
		local bag = components and components.bag
		return bag ~= nil and ("背包" .. tostring(bag) .. "·其余—") or "—"
	end
	return ("%s/%s/%s/%s"):format(tostring(components.bag or "—"), tostring(components.bank or "—"),
		tostring(components.reagentBank or "—"), tostring(components.accountBank or "—"))
end
Inventory.ComponentText = ComponentText

function Inventory.SourceLabel(source)
	return SOURCE_LABEL[source] or tostring(source or "未知")
end

local function CopyLot(lot)
	return { id = lot.id, itemID = lot.itemID, quantity = lot.quantity, remaining = lot.remaining,
		unitCost = lot.unitCost, totalCost = lot.totalCost, remainingCost = lot.remainingCost,
		time = lot.time, source = lot.source, ah = lot.ah, dedupeKey = lot.dedupeKey,
		timeSource = lot.timeSource, evidence = CopyTable(lot.evidence) }
end

local function StatusFor(row)
	local valuation, targets = row.valuation, row.targets
	if valuation.physical == nil then return "实盘待观测" end
	if valuation.difference ~= 0 then return "待盘点" end
	if not valuation.holdingCost then return "成本未知" end
	if targets.currentPrice == nil or targets.target == nil then return "缺价" end
	if targets.currentPrice <= targets.target then return "可买/偏低" end
	return "不建议追价"
end

local lightChainCache = setmetatable({}, { __mode = "k" })

local function FillChainFields(row, chain)
	local chainItem = chain and ns.Chain.Get(chain, row.itemID) or nil
	row.chainKind = chainItem and (chainItem.isLeaf and "叶子" or "中间品") or nil
	row.downstreamCount = chainItem and chainItem.downstreamCount or nil
	row.downstreamExamples = chainItem and chainItem.downstreamExamples or {}
	row.listedQty = chainItem and chainItem.listedQty or nil
	row.pureCraftCost = chainItem and chainItem.pure or nil
	row.bestAcquisitionCost = chainItem and chainItem.best or nil
	row.acquisitionChoice = chainItem and chainItem.choice or nil
	row.acquisitionReason = chainItem and chainItem.reason or nil
	row.alternatives = chainItem and chainItem.alternatives or nil
	row.leafShares = chain and chainItem and ns.Chain.LeafShares(chain, row.itemID, 3) or {}
end

-- 首屏轻量行只在悬停时计算本行产业链；同一份价格表重复悬停直接复用，失效后自动重算。
function Inventory.EnsureChainFields(row, pm)
	if type(row) ~= "table" or row._chainPending ~= true then return row end
	pm = pm or (ns.GetPriceMap and ns.GetPriceMap(ns.GetSelectedAH()) or nil)
	local cached = lightChainCache[row]
	if cached and cached.pm == pm then return row end
	local chain = ns.GetChain and ns.GetChain(pm, pm and pm.ah or ns.GetSelectedAH()) or nil
	FillChainFields(row, chain)
	lightChainCache[row] = { pm = pm }
	return row
end

local function BuildInventoryReport(pm, itemFilter, char, opts)
	char = char or ns.GetInventoryChar()
	opts = type(opts) == "table" and opts or {}
	local data = rawget(_G, "WuxianCraftData") or {}
	local fee = FiniteNumber(data.feeRate) or 0.05
	local out = { version = INVENTORY_VERSION, ah = pm and pm.ah or ns.GetSelectedAH(),
		character = CopyTable(char.identity), targetRate = TARGET_RATE, items = {} }
	-- 状态栏与流程页只需要成本/实盘/批次字段；skipChain 时完全不触发产业链计算。
	local skipChain = opts.skipChain == true
	local chain = (not skipChain) and ns.GetChain and ns.GetChain(pm, out.ah) or nil
	local rows = type(data.rows) == "table" and data.rows or {}
	itemFilter = Inventory.ParseItemID(itemFilter)
	-- 单物品查询维持原按需计算；完整报告则一次建索引，避免 N 个关注物品重复全表扫描。
	local targetIndex = not itemFilter and BuildTargetIndex(pm, rows) or nil
	for _, entry in ipairs(SortedWatch(char)) do
		local id = entry.itemID
		if not itemFilter or itemFilter == id then
			local meta = ItemMetadata(id)
			local physical = Inventory.ReadPhysical(id)
			local summary = Inventory.SummarizeLots(char.lots, id)
			local targets = Inventory.ComputeTargets(id, pm, rows, fee, TARGET_RATE, physical.quantity, targetIndex)
			local valuation = Inventory.ComputeValuation({ physical = physical.quantity, ledger = summary,
				currentPrice = targets.currentPrice, conservativeNet = targets.conservativeNet })
			local lots = {}
			for _, lot in pairs(char.lots) do
				if type(lot) == "table" and Inventory.ParseItemID(lot.itemID) == id then lots[#lots + 1] = CopyLot(lot) end
			end
			table.sort(lots, function(a, b)
				if (a.time or 0) == (b.time or 0) then return (a.id or 0) < (b.id or 0) end
				return (a.time or 0) < (b.time or 0)
			end)
			local row = { inventoryItem = true, itemID = id, name = meta.name, nameSource = meta.nameSource, quality = meta.quality,
				_chainPending = skipChain and true or nil,
				pinned = entry.pinned == true, physical = physical.quantity,
				components = CopyTable(physical.components), physicalComplete = physical.complete,
				physicalObservedAt = physical.observedAt, physicalReason = physical.reason,
				physicalScope = physical.scope, accountIncluded = physical.accountIncluded, ledger = summary.quantity, knownCost = summary.knownCost,
				holdingCost = summary.holdingCost, weightedAverage = summary.weightedAverage,
				costComplete = summary.costComplete, unknownCostQuantity = summary.unknownQuantity,
				lots = lots, currentPrice = targets.currentPrice, currentPriceSource = targets.currentPriceSource,
				currentPriceTime = targets.currentPriceTime, priceSourceLabel = PriceSourceLabel(targets.currentPriceSource,
					targets.currentPriceTime), conservativeNet = targets.conservativeNet,
				valuation = valuation, targets = targets, target = targets.target,
				targetSource = targets.targetSource, craftCount = targets.craftCount,
				lowConfidence = valuation.lowConfidence, reasons = CopyTable(valuation.reasons),
				difference = valuation.difference, replacementCost = valuation.replacementCost,
				conservativeValue = valuation.conservativeValue, profit = valuation.profit }
			FillChainFields(row, chain)
			row.status = StatusFor(row)
			out.items[#out.items + 1] = row
		end
	end
	out.total = #out.items
	return out
end

function ns.GetInventoryReport(args)
	args = type(args) == "table" and args or {}
	local ah = ns.GetSelectedAH()
	return BuildInventoryReport(ns.GetPriceMap(ah), args.item)
end

-- 只读入口：与 WB:Expose("inventory") 同一路径，供流程驾驶舱状态栏/生产/复盘使用，不初始化库存存档。
-- args.skipChain 为 true 时只返回成本/实盘/批次字段，不触发完整产业链计算；无参调用保持完整报告。
function ns.GetInventoryReadOnlyReport(args)
	local ah = ns.GetSelectedAH()
	args = type(args) == "table" and args or {}
	local report = BuildInventoryReport(ns.GetPriceMap(ah), args.item, PeekInventoryChar(),
		{ skipChain = args.skipChain == true })
	report.readOnly = true
	return report
end

WB:Expose("inventory", function(args)
	args = type(args) == "table" and args or {}
	-- 对外只读入口始终返回完整报告，不接受跳过产业链的轻量参数。
	return ns.GetInventoryReadOnlyReport({ item = args.item })
end, "原料库存只读报告：关注物品、实盘分项/观测时间、台账批次与加权成本、当前选中拍卖行价及来源、保守估值/浮盈、目标买价与可做次数、低可信原因；args: {item} 可选")

-- ============================ 同一窗口内的第三模式 ============================
ns.inventoryView = ns.inventoryView or { page = 1, pages = 1, selected = DEFAULT_ITEM }
local UI_VER = "0.21.0"
local INV_COL = {
	{ key = "name", title = "原料", x = 14, w = 196 },
	{ key = "physical", title = "实盘/台账", x = 218, w = 118, align = "RIGHT" },
	{ key = "status", title = "状态", x = 344, w = 118 },
	{ key = "price", title = "当前价→目标买价", x = 470, w = 236, align = "RIGHT" },
	{ key = "craft", title = "可做(次)", x = 714, w = 60, align = "RIGHT", compactHide = true },
	{ key = "holding", title = "持仓成本", x = 782, w = 214, align = "RIGHT", compactHide = true },
}
INV_COL[4].compactHide = true
local INV_ROWS = 12
local TABLE_WIDTH, COMPACT_WIDTH = 994, 690

local function Money(value)
	if value == nil then return "—" end
	return ns.MoneyStr and ns.MoneyStr(value) or tostring(value)
end

-- 决策清单只派生展示模型；报告、FIFO、价格与未知值口径仍由上方原实现唯一维护。
local function CellMoney(value)
	value = FiniteNumber(value)
	if value == nil then return "—" end
	local gold = value / 10000
	if math.abs(gold) >= 1e8 then return ("%.1f亿金"):format(gold / 1e8) end
	if math.abs(gold) >= 1e4 then return ("%.1f万金"):format(gold / 1e4) end
	return Money(value)
end

local function CellQuantity(value)
	value = FiniteNumber(value)
	if value == nil then return "—" end
	if math.abs(value) >= 1e8 then return ("%.1f亿"):format(value / 1e8) end
	if math.abs(value) >= 1e4 then return ("%.1f万"):format(value / 1e4) end
	return tostring(value)
end

function Inventory.IsStockTodo(row)
	return type(row) == "table" and (row.physical == nil or row.difference == nil or row.difference ~= 0)
end

function Inventory.IsBuy(row)
	return type(row) == "table" and row.status == "可买/偏低"
end

function Inventory.IsCostUnknown(row)
	return type(row) == "table" and (row.costComplete ~= true or row.holdingCost == nil
		or (FiniteNumber(row.unknownCostQuantity) or 0) > 0)
end

local function IsPriceUnknown(row)
	return row.currentPrice == nil or row.target == nil
end

local function PriceSpace(row)
	local current, target = FiniteNumber(row.currentPrice), FiniteNumber(row.target)
	if current == nil or target == nil or target <= 0 then return nil, nil end
	if current <= target then return (target - current) / target * 100, "buy" end
	return (current - target) / target * 100, "high"
end
Inventory.PriceSpace = PriceSpace

function Inventory.RowConclusion(row)
	row = type(row) == "table" and row or {}
	if row.physical == nil or row.difference == nil then
		return { text = "待核对 · 实盘未观测", tone = "warning" }
	end
	if row.difference ~= 0 then
		return { text = ("待核对 · 差异 %+d"):format(row.difference), tone = "warning" }
	end
	if Inventory.IsCostUnknown(row) then
		return { text = "成本未知 · 不按 0 计", tone = "warning" }
	end
	if IsPriceUnknown(row) then return { text = "缺价 · 当前价或目标未知", tone = "warning" } end
	local pct, direction = PriceSpace(row)
	if Inventory.IsBuy(row) then
		return { text = pct and pct > 0.05 and ("可买 · 当前价低于目标 %.0f%%"):format(pct)
			or "可买 · 当前价不高于目标", tone = "good" }
	end
	return { text = pct and direction == "high" and ("不建议追价 · 当前价高于目标 %.0f%%"):format(pct)
		or "不建议追价 · 目标空间未知", tone = "critical" }
end

function Inventory.DecisionCells(row)
	local cells = { name = (row.pinned and "★" or "") .. tostring(row.name or ("物品 #" .. tostring(row.itemID))) }
	local physical, ledger = CellQuantity(row.physical), CellQuantity(row.ledger)
	if row.physical == nil then cells.physical = physical .. "/" .. ledger .. " 未盘"
	elseif row.difference == 0 then cells.physical = physical .. "/" .. ledger .. " 平"
	else cells.physical = physical .. "/" .. ledger .. " " .. ("%+d"):format(FiniteNumber(row.difference) or 0) end
	if Inventory.IsStockTodo(row) then cells.status = "●待核对"
	elseif Inventory.IsCostUnknown(row) then cells.status = "●成本未知"
	elseif IsPriceUnknown(row) then cells.status = "●缺价"
	elseif Inventory.IsBuy(row) then cells.status = "●可买"
	else cells.status = "●观望" end
	local pct, direction = PriceSpace(row)
	cells.spacePct, cells.spaceDirection = pct, direction
	cells.price = CellMoney(row.currentPrice) .. " → " .. CellMoney(row.target)
	if pct then cells.price = cells.price .. (direction == "buy" and (" ▲%.0f%%"):format(pct) or (" 高%.0f%%"):format(pct)) end
	cells.craft = row.craftCount == nil and "—" or (CellQuantity(row.craftCount) .. " 次")
	cells.holding = row.holdingCost == nil and "未知" or (CellMoney(row.holdingCost)
		.. ((row.costComplete ~= true or (FiniteNumber(row.unknownCostQuantity) or 0) > 0) and " *" or ""))
	return cells
end

local function AttentionRank(row)
	if Inventory.IsStockTodo(row) then return 1 end
	if Inventory.IsBuy(row) then return 2 end
	if Inventory.IsCostUnknown(row) or IsPriceUnknown(row) then return 3 end
	return 4
end

local SORT_KEYS = { name = true, physical = true, status = true, price = true, craft = true, holding = true }
local function SortValue(row, key)
	if key == "name" then return tostring(row.name or ""), nil end
	if key == "physical" then return FiniteNumber(row.physical), FiniteNumber(row.ledger) end
	if key == "status" then return AttentionRank(row), tostring(row.status or "") end
	if key == "price" then return FiniteNumber(row.currentPrice), FiniteNumber(row.target) end
	if key == "craft" then return FiniteNumber(row.craftCount), nil end
	if key == "holding" then return FiniteNumber(row.holdingCost), FiniteNumber(row.knownCost) end
end

local function CompareSorted(a, b, key, desc)
	local av, bv = SortValue(a.row, key), SortValue(b.row, key)
	if av == nil and bv ~= nil then return false end
	if av ~= nil and bv == nil then return true end
	if av ~= nil and av ~= bv then
		if desc then return av > bv else return av < bv end
	end
	local a2, b2 = select(2, SortValue(a.row, key)), select(2, SortValue(b.row, key))
	if a2 == nil and b2 ~= nil then return false end
	if a2 ~= nil and b2 == nil then return true end
	if a2 ~= nil and a2 ~= b2 then
		if desc then return a2 > b2 else return a2 < b2 end
	end
	return a.index < b.index
end

function Inventory.DecisionView(report, view, perPage)
	report, view = type(report) == "table" and report or {}, type(view) == "table" and view or {}
	local source = type(report.items) == "table" and report.items or {}
	local filter = view.filter or "all"
	if filter ~= "all" and filter ~= "todo" and filter ~= "buy" and filter ~= "unknown" then filter = "all" end
	local sort = view.sort or "attention"
	if sort ~= "attention" and not SORT_KEYS[sort] then sort = "attention" end
	local counts = { all = #source, todo = 0, buy = 0, unknown = 0 }
	local rows = {}
	for index, row in ipairs(source) do
		local todo, buy, unknown = Inventory.IsStockTodo(row), Inventory.IsBuy(row), Inventory.IsCostUnknown(row)
		if todo then counts.todo = counts.todo + 1 end
		if buy then counts.buy = counts.buy + 1 end
		if unknown then counts.unknown = counts.unknown + 1 end
		if filter == "all" or (filter == "todo" and todo) or (filter == "buy" and buy)
			or (filter == "unknown" and unknown) then rows[#rows + 1] = { row = row, index = index } end
	end
	if sort == "attention" then
		table.sort(rows, function(a, b)
			local ap, bp = a.row.pinned == true, b.row.pinned == true
			if ap ~= bp then return ap end
			local ar, br = AttentionRank(a.row), AttentionRank(b.row)
			if ar ~= br then return ar < br end
			return a.index < b.index
		end)
	else
		table.sort(rows, function(a, b) return CompareSorted(a, b, sort, view.desc == true) end)
	end
	local resultRows = {}
	for _, entry in ipairs(rows) do resultRows[#resultRows + 1] = entry.row end
	perPage = math.max(1, math.floor(FiniteNumber(perPage) or INV_ROWS))
	local pages = math.max(1, math.ceil(#resultRows / perPage))
	local page = math.max(1, math.min(pages, math.floor(FiniteNumber(view.page) or 1)))
	local selected = Inventory.ParseItemID(view.selected)
	local found = false
	for _, row in ipairs(resultRows) do if row.itemID == selected then found = true; break end end
	if not found then selected = resultRows[1] and resultRows[1].itemID or nil end
	return { rows = resultRows, counts = counts, page = page, pages = pages, selected = selected,
		filter = filter, sort = sort, perPage = perPage }
end

local function CoverageText(health)
	return health.costCoveragePct ~= nil and ("%.1f%%"):format(health.costCoveragePct) or "—"
end

function Inventory.PageConclusion(report, health)
	local items = type(report.items) == "table" and report.items or {}
	if health.total == 0 then
		return { title = "尚无关注原料", detail = "用添加原料输入框，或「更多 → 填入光标物品」添加", tone = "net", kind = "empty" }
	end
	if health.stockTodos > 0 then
		local first = "首个待核对项"
		for _, row in ipairs(items) do if Inventory.IsStockTodo(row) then first = "首个：" .. tostring(row.name or row.itemID); break end end
		return { title = ("库存健康 · 建议先核对 %d 种实盘"):format(health.stockTodos),
			detail = ("已知占用 %s · 成本覆盖 %s · %s"):format(Money(health.knownCost), CoverageText(health), first),
			tone = "warning", kind = "todo" }
	end
	if health.incomplete or health.valueIncomplete or health.completeItems < health.total
		or (health.costCoveragePct ~= nil and health.costCoveragePct < 100 - 1e-9) then
		return { title = "库存健康 · 成本未完整", detail = "已知占用/估值不代表完整；未知成本不按 0，浮盈保持 —",
			tone = "warning", kind = "incomplete" }
	end
	local buys = 0
	for _, row in ipairs(items) do if Inventory.IsBuy(row) then buys = buys + 1 end end
	if buys > 0 then
		return { title = ("库存健康 · %d 种低于目标买价"):format(buys),
			detail = "可补料前仍先核对实盘与成本；本页不会自动购买", tone = "good", kind = "buy" }
	end
	return { title = "实盘与台账一致 · 暂无待核对",
		detail = ("已知占用 %s · 成本覆盖 %s"):format(Money(health.knownCost), CoverageText(health)),
		tone = "good", kind = "healthy" }
end

local function Fit(fs, text, maxWidth)
	text = tostring(text or "")
	if maxWidth <= 0 then return "" end
	fs:SetText(text)
	if (fs:GetStringWidth() or 0) <= maxWidth then return text end
	local bounds, index, length = {}, 1, #text
	while index <= length do
		bounds[#bounds + 1] = index
		local byte = string.byte(text, index)
		local step = byte >= 240 and 4 or byte >= 224 and 3 or byte >= 192 and 2 or 1
		index = index + step
	end
	local low, high, best = 1, #bounds, 0
	while low <= high do
		local mid = math.floor((low + high) / 2)
		fs:SetText(string.sub(text, 1, bounds[mid] - 1) .. "…")
		if (fs:GetStringWidth() or 0) <= maxWidth then best, low = mid, mid + 1 else high = mid - 1 end
	end
	local result = best <= 0 and "…" or string.sub(text, 1, bounds[best] - 1) .. "…"
	fs:SetText(result)
	return result
end

local function SetStatus(text, color)
	local w = ns.window
	ns.inventoryStatus = text
	if not w or not w.inventoryStatus then return end
	local c = color or { 0.82, 0.82, 0.82 }
	w.inventoryStatus:SetText(Fit(w.inventoryStatus, text or "", 982))
	w.inventoryStatus:SetTextColor(c[1], c[2], c[3])
end

-- 只在玩家点击按钮的同步链中只读光标信息；不拾取、使用、移动或清除物品，也不写库存存档。
local function FillWatchFromCursor(box)
	local getCursorInfo = rawget(_G, "GetCursorInfo")
	if type(getCursorInfo) ~= "function" then
		SetStatus("未填入：客户端不支持读取光标物品", { 1, 0.75, 0.3 })
		return false, "api_unavailable"
	end
	local ok, cursorType, cursorItem = pcall(getCursorInfo)
	if not ok then
		SetStatus("未填入：读取光标物品失败，请稍后重试", { 0.95, 0.4, 0.4 })
		return false, "read_failed"
	end
	if cursorType == nil or cursorType == "" then
		SetStatus("未填入：光标没有物品；请手动拿起背包物品后再点", { 1, 0.75, 0.3 })
		return false, "no_cursor_item"
	end
	if cursorType ~= "item" then
		SetStatus("未填入：光标内容不是物品；请手动拿起背包物品后再点", { 1, 0.75, 0.3 })
		return false, "unsupported_cursor"
	end
	local parsed, id = pcall(Inventory.ParseItemID, cursorItem)
	id = parsed and id or nil
	if not id then
		SetStatus("未填入：光标物品ID无效，请手动输入物品ID/链接", { 0.95, 0.4, 0.4 })
		return false, "invalid_item"
	end
	box:SetText(tostring(id))
	SetStatus("已填入光标物品ID：" .. tostring(id) .. "；未使用或移动物品", { 0.3, 0.95, 0.45 })
	return true, id
end

-- 与制造/商人行共用同一条真实点击同步搜索链；这里绝不打开制作面板或安排延时重试。
function ns.ClickInventoryRow(_, e)
	if not e then return false, "no_item" end
	local id = Inventory.ParseItemID(e.itemID)
	if not id then return false, "invalid_item" end
	ns.inventoryView.selected = id
	GameTooltip:Hide()
	if ns.HideRowCard then ns.HideRowCard() end
	local name, nameSource = e.name, e.nameSource
	if type(name) ~= "string" or Trim(name) == "" then
		local metadata = ItemMetadata(id)
		name, nameSource = metadata.name, metadata.nameSource
	else
		name = Trim(name)
	end
	if nameSource == "fallback" or name == ("物品 #" .. tostring(id)) then
		local message = ("物品名称尚未加载：#%d 暂未搜索；请先查看该物品或稍后名称加载后再点"):format(id)
		SetStatus(message, { 1, 0.75, 0.3 })
		ns.Print(message)
		ns.Render()
		return false, "name_unresolved"
	end
	local ok, why = false, "no_search"
	if type(ns.SearchInAH) == "function" then ok, why = ns.SearchInAH(name) end
	if ok then
		local searchKind = why == "ah_auctionator" and "精确搜索" or "名称搜索"
		SetStatus(("已发起拍卖行%s：「%s」#%d"):format(searchKind, name, id), { 0.3, 0.95, 0.45 })
	else
		local message
		if why == "ah_closed" then
			message = ("拍卖行没打开：打开拍卖行后再点原料，可搜索「%s」"):format(name)
		else
			message = ("拍卖行搜索没触发：「%s」"):format(name)
		end
		SetStatus(message, { 1, 0.75, 0.3 })
		ns.Print(message)
	end
	ns.Render()
	return ok, why
end

local function RowTooltip(row)
	local e = row.report
	if not e or type(ns.ShowRowTooltip) ~= "function" then return end
	ns.ShowRowTooltip(row, e, nil)
end

local function FillInventoryRow(row, e)
	local function put(key, text, color)
		local column
		for _, spec in ipairs(INV_COL) do if spec.key == key then column = spec end end
		local fs = row.fs[key]
		fs:ClearAllPoints()
		fs:SetPoint("LEFT", row, "LEFT", column.x - 8, 0)
		fs:SetWidth(column.w)
		fs:SetJustifyH(column.align or "LEFT")
		fs:SetText(Fit(fs, text, column.w))
		local c = color or { 0.86, 0.86, 0.86 }
		fs:SetTextColor(c[1], c[2], c[3])
	end
	local cells = Inventory.DecisionCells(e)
	local nameColor = e.quality == 2 and { 0.12, 1, 0 } or { 1, 1, 1 }
	local statusColor = cells.status == "●可买" and { 0.3, 0.95, 0.45 }
		or cells.status == "●观望" and { 0.95, 0.55, 0.4 } or { 1, 0.75, 0.3 }
	put("name", cells.name, nameColor)
	put("physical", cells.physical, e.physical == nil and { 1, 0.75, 0.3 }
		or e.difference ~= 0 and { 1, 0.65, 0.3 } or { 0.72, 0.82, 0.72 })
	put("status", cells.status, statusColor)
	put("price", cells.price, cells.spaceDirection == "buy" and { 0.3, 0.95, 0.45 }
		or cells.spaceDirection == "high" and { 0.95, 0.55, 0.4 } or { 1, 0.75, 0.3 })
	put("craft", cells.craft, Inventory.IsBuy(e) and { 0.3, 0.95, 0.45 } or nil)
	put("holding", cells.holding, e.holdingCost == nil and { 1, 0.55, 0.4 } or nil)
end

local function NeedsInventoryUI(w)
	return not w.inventoryFrame or w._inventoryVer ~= UI_VER
		or (ns.DashboardUI ~= nil and w.inventoryFrame._dashboardComponents ~= true)
end

function ns.MakeInventoryUI(w)
	if not w then return end
	if not NeedsInventoryUI(w) then return end
	if w.inventoryFrame and w.inventoryFrame.Hide then w.inventoryFrame:Hide() end
	local f = CreateFrame("Frame", nil, w)
	f:SetAllPoints(w)
	f:Hide()
	w.inventoryFrame, w._inventoryVer = f, UI_VER
	f._dashboardComponents = ns.DashboardUI ~= nil
	w.inventoryInputs, f.rows, f.headers, f.chips = {}, {}, {}, {}
	f.compact = false

	local function Label(parent, text, x, y, width)
		local fs = parent:CreateFontString(nil, "OVERLAY", "GameFontNormalSmall")
		fs:SetPoint("TOPLEFT", parent, "TOPLEFT", x, y)
		fs:SetWidth(width)
		fs:SetJustifyH("LEFT")
		fs:SetWordWrap(false)
		fs:SetTextColor(0.82, 0.82, 0.82)
		fs:SetText(Fit(fs, text, width))
		return fs
	end
	local function Button(parent, text, x, y, width, onClick, tooltip, height)
		local b = CreateFrame("Button", nil, parent, "UIPanelButtonTemplate")
		b:SetSize(width, height or 22)
		b:SetPoint("TOPLEFT", parent, "TOPLEFT", x, y)
		b:SetText(text)
		b:SetScript("OnClick", onClick)
		if tooltip then
			b:SetScript("OnEnter", function(self)
				GameTooltip:SetOwner(self, "ANCHOR_BOTTOM")
				GameTooltip:AddLine(tooltip, 0.85, 0.85, 0.85, true)
				GameTooltip:Show()
			end)
			b:SetScript("OnLeave", function() GameTooltip:Hide() end)
		end
		return b
	end
	local function Band(y, height)
		local band = f:CreateTexture(nil, "BACKGROUND")
		band:SetPoint("TOPLEFT", f, "TOPLEFT", 8, y)
		band:SetSize(994, height)
		band:SetColorTexture(1, 1, 1, 0.025)
	end

	-- Inventory 在 Workflow 前加载；正式路径延后到 DashboardUI 可用后构建。
	-- 仅加载主文件与库存模块的离线/兼容入口使用同接口的轻量组件。
	local function FallbackConclusion(parent, x, y, width)
		local c = CreateFrame("Frame", nil, parent)
		c:SetPoint("TOPLEFT", parent, "TOPLEFT", x, y); c:SetSize(width, 34); c.dashboard = true
		c.title = Label(c, "—", 12, -3, width - 20)
		c.detail = Label(c, "—", 12, -18, width - 20)
		function c:Render(model) Fit(self.title, model.title or "—", width - 20); Fit(self.detail, model.detail or "—", width - 20) end
		return c
	end
	local function FallbackMetric(parent, x, y, width, height)
		local m = CreateFrame("Frame", nil, parent)
		m:SetPoint("TOPLEFT", parent, "TOPLEFT", x, y); m:SetSize(width, height); m.dashboard = true
		m.title = Label(m, "—", 10, -5, width - 18)
		m.value = Label(m, "—", 10, -20, width - 18)
		m.sub = Label(m, "—", 10, -39, width - 18)
		function m:Render(model)
			Fit(self.title, model.title or "—", width - 18); Fit(self.value, model.value or "—", width - 18)
			Fit(self.sub, model.sub or "—", width - 18)
		end
		return m
	end
	local conclusionFactory = ns.DashboardUI and ns.DashboardUI.Conclusion or FallbackConclusion
	local metricFactory = ns.DashboardUI and ns.DashboardUI.Metric or FallbackMetric
	f.conclusion = conclusionFactory(f, 16, -56, 840)
	f.reviewNext = Button(f, "核对下一项", 864, -62, 130, function()
		if f.reviewNext:IsEnabled() then ns.ReviewNextInventory() end
	end, "按当前排序循环定位下一个待核对原料；只选中并翻页，不搜索、不写账、不打开抽屉")
	f.kpis = {}
	for index = 1, 4 do f.kpis[index] = metricFactory(f, 16 + (index - 1) * 246, -96, 238, 50) end

	Band(-152, 26)
	Label(f, "添加原料", 14, -158, 64)
	local watch = CreateFrame("EditBox", nil, f, "InputBoxTemplate")
	watch:SetSize(150, 20); watch:SetPoint("TOPLEFT", f, "TOPLEFT", 84, -154)
	watch:SetAutoFocus(false); watch:SetJustifyH("LEFT")
	if watch.SetMaxLetters then watch:SetMaxLetters(96) end
	watch:SetScript("OnEnterPressed", function(self) self:ClearFocus() end)
	watch:SetScript("OnEscapePressed", function(self) self:ClearFocus() end)
	w.inventoryInputs.watch = watch
	f.addButton = Button(f, "添加", 240, -154, 54, function()
		local lot, reason = ns.AddInventoryWatch(w.inventoryInputs.watch:GetText())
		if lot then
			ns.inventoryView.selected = lot.itemID
			w.inventoryInputs.watch:SetText("")
			SetStatus("已加入关注：" .. tostring(lot.itemID), { 0.3, 0.95, 0.45 })
		else SetStatus("添加失败：" .. tostring(reason), { 0.95, 0.4, 0.4 }) end
		ns.Render()
	end, "支持数字 ID、物品链接及含 item:ID 的自定义文本；非法输入不写库")
	local chipSpecs = {
		{ key = "all", title = "全部", x = 302, width = 70 },
		{ key = "todo", title = "待核对", x = 378, width = 84 },
		{ key = "buy", title = "可买", x = 468, width = 74 },
		{ key = "unknown", title = "成本未知", x = 548, width = 104 },
	}
	for _, spec in ipairs(chipSpecs) do
		f.chips[spec.key] = Button(f, spec.title, spec.x, -154, spec.width, function()
			ns.inventoryView.filter = spec.key
			ns.inventoryView.page = 1
			ns.CloseInventoryMenu()
			ns.Render()
		end, "只筛选当前只读报告并重置到第一页；不搜索、不建产业链")
		f.chips[spec.key].fitWidth = spec.width - 6
	end
	f.moreButton = Button(f, "更多 ▾", 918, -154, 78, function() ns.ToggleInventoryMenu() end,
		"低频操作：只读填入光标物品；显式导入 Journalator")

	Band(-180, 26)
	f.selectionSummary = Label(f, "未选中原料", 14, -186, 350)
	f.purchaseButton = Button(f, "记采购…", 372, -182, 84, function() ns.OpenInventoryDrawer("purchase") end,
		"打开右侧抽屉；单价/总价二选一，确认后才调用原手工采购入账")
	f.stocktakeButton = Button(f, "期初/盘点…", 462, -182, 96, function() ns.OpenInventoryDrawer("stocktake") end,
		"数量填写当前实盘目标；增加建期初批次，减少按 FIFO；成本可空并标未知")
	f.pinButton = Button(f, "置顶", 564, -182, 60, function()
		local ok, reason = ns.ToggleInventoryPin(ns.inventoryView.selected)
		SetStatus(ok and "已切换置顶" or ("置顶失败：" .. tostring(reason)), ok and nil or { 0.95, 0.4, 0.4 })
		ns.Render()
	end, "切换当前选中原料的置顶状态")
	f.removeButton = Button(f, "移除", 630, -182, 60, function()
		local ok, reason = ns.RemoveInventoryWatch(ns.inventoryView.selected)
		SetStatus(ok and "已从关注移除（历史批次保留）" or ("移除失败：" .. tostring(reason)), ok and nil or { 0.95, 0.4, 0.4 })
		ns.Render()
	end, "只移除关注，不删除历史批次")
	f.sortReset = Button(f, "注意力排序", 810, -182, 184, function()
		ns.inventoryView.sort, ns.inventoryView.desc, ns.inventoryView.page = "attention", false, 1
		ns.Render()
	end, "默认顺序：置顶 → 待核对 → 可买 → 成本未知/缺价 → 其他；同级保持报告顺序")

	for _, spec in ipairs(INV_COL) do
		local header = CreateFrame("Button", nil, f)
		header:SetSize(spec.w, 18); header:SetPoint("TOPLEFT", f, "TOPLEFT", spec.x, -210)
		header.spec = spec
		header.fs = header:CreateFontString(nil, "OVERLAY", "GameFontNormalSmall")
		header.fs:SetPoint("LEFT", header, "LEFT", 0, 0); header.fs:SetWidth(spec.w)
		header.fs:SetJustifyH(spec.align or "LEFT"); header.fs:SetWordWrap(false)
		header.fs:SetTextColor(0.8, 0.8, 0.8); Fit(header.fs, spec.title, spec.w)
		header:SetScript("OnClick", function()
			local view = ns.inventoryView
			if view.sort == spec.key then view.desc = not (view.desc == true)
			else view.sort, view.desc = spec.key, false end
			view.page = 1
			ns.Render()
		end)
		header:SetScript("OnEnter", function()
			GameTooltip:SetOwner(header, "ANCHOR_BOTTOM")
			GameTooltip:AddLine("点击切换升/降序；右侧「回到注意力排序」恢复默认", 0.85, 0.85, 0.85, true)
			GameTooltip:Show()
		end)
		header:SetScript("OnLeave", function() GameTooltip:Hide() end)
		f.headers[spec.key] = header
	end
	for index = 1, INV_ROWS do
		local row = CreateFrame("Button", nil, f)
		row:SetPoint("TOPLEFT", f, "TOPLEFT", 8, -228 - (index - 1) * 19)
		row:SetSize(TABLE_WIDTH, 18)
		row.bg = row:CreateTexture(nil, "BACKGROUND"); row.bg:SetAllPoints()
		row.bg:SetColorTexture(1, 1, 1, 0.08); row.bg:Hide()
		row.fs = {}
		for _, spec in ipairs(INV_COL) do
			local fs = row:CreateFontString(nil, "OVERLAY", "GameFontHighlightSmall")
			fs:SetPoint("LEFT", row, "LEFT", spec.x - 8, 0); fs:SetWidth(spec.w)
			fs:SetJustifyH(spec.align or "LEFT"); fs:SetWordWrap(false); fs:SetText("")
			row.fs[spec.key] = fs
		end
		row:SetScript("OnClick", function(self) if self.report then ns.ClickInventoryRow(self, self.report) end end)
		row:SetScript("OnEnter", function(self) self.bg:Show(); RowTooltip(self) end)
		row:SetScript("OnLeave", function(self)
			if self.report and self.report.itemID == ns.inventoryView.selected then self.bg:Show() else self.bg:Hide() end
			GameTooltip:Hide(); if ns.HideRowCard then ns.HideRowCard() end
		end)
		f.rows[index] = row
	end
	f.empty = Label(f, "没有符合当前筛选的原料；可切换「全部」或添加关注。", 14, -232, 650)
	f.empty:SetTextColor(1, 0.75, 0.3); f.empty:Hide()
	w.inventoryStatus = f:CreateFontString(nil, "OVERLAY", "GameFontNormalSmall")
	w.inventoryStatus:SetPoint("TOPLEFT", f, "TOPLEFT", 14, -460); w.inventoryStatus:SetWidth(982)
	w.inventoryStatus:SetJustifyH("LEFT"); w.inventoryStatus:SetWordWrap(false)
	SetStatus("采购自动同步与制作自动归档已启用；手工台账可用")

	-- 低频菜单只在显式点击时开关；没有 OnUpdate、轮询或光标写动作。
	f.moreMenu = CreateFrame("Frame", nil, f)
	f.moreMenu:SetPoint("TOPLEFT", f, "TOPLEFT", 800, -180); f.moreMenu:SetSize(196, 58)
	f.moreMenu:SetFrameLevel(40)
	f.moreMenu.bg = f.moreMenu:CreateTexture(nil, "BACKGROUND"); f.moreMenu.bg:SetAllPoints()
	f.moreMenu.bg:SetColorTexture(0.02, 0.02, 0.03, 0.97)
	w.inventoryCursorButton = Button(f.moreMenu, "填入光标物品", 6, -6, 184, function()
		ns.CloseInventoryMenu(); FillWatchFromCursor(w.inventoryInputs.watch)
	end, "手动拿起背包物品后点此，只读取物品ID，不会使用/移动物品，也不会清空光标或写入库存")
	f.importButton = Button(f.moreMenu, "导入 Journalator", 6, -32, 184, function()
		ns.CloseInventoryMenu()
		local result = ns.ImportJournalator()
		if not result.ok then
			local reasons = { not_loaded = "Journalator 未加载（手工台账不受影响）", read_failed = "读取失败",
				invoices_unavailable = "没有可读取的发票",
				no_records = "没有已加载发票，请确认已开启拍卖行/邮件监控；手工台账不受影响" }
			SetStatus("导入未完成：" .. (reasons[result.reason] or tostring(result.reason)), { 1, 0.75, 0.3 })
		else
			SetStatus(("Journalator：扫描 %d · 新增 %d · 重复 %d · 跳过 %d（缺字段/角色不符）")
				:format(result.scanned, result.added, result.duplicates, result.skipped), { 0.3, 0.95, 0.45 })
		end
		ns.Render()
	end, "点击即确认本次导入；只读 buyer 发票、只写关注物品、重复不新增。不修改 Journalator。")
	f.moreMenu:Hide()

	-- 右侧抽屉复用销售页的 compact 主表模式；提交只委托给原会计入口。
	f.inventoryDrawer = CreateFrame("Frame", nil, f)
	f.inventoryDrawer:SetPoint("TOPLEFT", f, "TOPLEFT", 704, -210); f.inventoryDrawer:SetSize(292, 250)
	f.inventoryDrawer:SetFrameLevel(30)
	f.inventoryDrawer.bg = f.inventoryDrawer:CreateTexture(nil, "BACKGROUND")
	f.inventoryDrawer.bg:SetAllPoints(); f.inventoryDrawer.bg:SetColorTexture(0.02, 0.02, 0.03, 0.97)
	f.drawerTitle = Label(f.inventoryDrawer, "记采购", 12, -10, 268); f.drawerTitle:SetTextColor(0.98, 0.9, 0.65)
	f.drawerSummary = Label(f.inventoryDrawer, "实盘 — / 台账 —", 12, -30, 268)
	f.drawerInputLabels = {}
	local inputSpecs = {
		{ key = "quantity", text = "数量" }, { key = "unit", text = "单价" },
		{ key = "total", text = "总价" }, { key = "ah", text = "AH来源" },
	}
	for index, spec in ipairs(inputSpecs) do
		local y = -58 - (index - 1) * 24
		f.drawerInputLabels[spec.key] = Label(f.inventoryDrawer, spec.text, 12, y - 4, 56)
		local box = CreateFrame("EditBox", nil, f.inventoryDrawer, "InputBoxTemplate")
		box:SetSize(206, 20); box:SetPoint("TOPLEFT", f.inventoryDrawer, "TOPLEFT", 74, y)
		box:SetAutoFocus(false); box:SetJustifyH("LEFT")
		if box.SetMaxLetters then box:SetMaxLetters(96) end
		box:SetScript("OnEnterPressed", function(self) self:ClearFocus() end)
		box:SetScript("OnEscapePressed", function(self) self:ClearFocus(); ns.CloseInventoryDrawer() end)
		w.inventoryInputs[spec.key] = box
	end
	f.drawerHint = Label(f.inventoryDrawer, "单价/总价二选一；支持 金/g、铜/c", 12, -158, 268)
	f.drawerHint2 = Label(f.inventoryDrawer, "盘点成本可空=未知；AH 可留空", 12, -176, 268)
	f.confirmDrawerButton = Button(f.inventoryDrawer, "确认", 12, -204, 126, function() ns.SubmitInventoryDrawer() end,
		"单价/总价二选一；铜可带「铜/c」，金可带「金/g」；AH 可留空或填 部落/联盟/中立")
	f.cancelDrawerButton = Button(f.inventoryDrawer, "取消", 146, -204, 134, function() ns.CloseInventoryDrawer() end,
		"关闭抽屉，不写库；输入框聚焦时 Esc 等价于取消")
	f.drawerStatus = Label(f.inventoryDrawer, "确认后才写库；失败保留输入", 12, -230, 268)
	f.inventoryDrawer:Hide()
	f:SetScript("OnHide", function() ns.CloseInventoryTransient() end)
end

local function SetInventoryButtonEnabled(button, enabled)
	if enabled then
		if button.Enable then button:Enable() end
	else
		if button.Disable then button:Disable() end
	end
end

local function SetInventoryCompact(f, compact)
	compact = compact == true
	f.compact = compact
	for _, spec in ipairs(INV_COL) do
		local header = f.headers[spec.key]
		if compact and spec.compactHide then header:Hide() else header:Show() end
	end
	for _, row in ipairs(f.rows) do
		row:SetWidth(compact and COMPACT_WIDTH or TABLE_WIDTH)
		for _, spec in ipairs(INV_COL) do
			if compact and spec.compactHide then row.fs[spec.key]:Hide() else row.fs[spec.key]:Show() end
		end
	end
	f.empty:SetWidth(compact and 680 or 978)
	Fit(f.empty, f.empty:GetText(), compact and 680 or 978)
end

function ns.CloseInventoryMenu()
	local w = ns.window
	if w and w.inventoryFrame and w.inventoryFrame.moreMenu then w.inventoryFrame.moreMenu:Hide() end
	return true
end

function ns.ToggleInventoryMenu()
	local w, f = ns.window, ns.window and ns.window.inventoryFrame
	if not f or w._inventoryVer ~= UI_VER then return false end
	if f.moreMenu:IsShown() then return ns.CloseInventoryMenu() end
	ns.CloseInventoryDrawer()
	f.moreMenu:Show()
	return true
end

function ns.CloseInventoryDrawer()
	local w, f = ns.window, ns.window and ns.window.inventoryFrame
	ns.inventoryView.drawer = nil
	if not f or w._inventoryVer ~= UI_VER then return false end
	f.inventoryDrawer:Hide()
	SetInventoryCompact(f, false)
	return true
end

function ns.CloseInventoryTransient()
	ns.inventoryView.drawer = nil
	local w, f = ns.window, ns.window and ns.window.inventoryFrame
	if not f then return true end
	if f.inventoryDrawer then f.inventoryDrawer:Hide() end
	if f.moreMenu then f.moreMenu:Hide() end
	if f.rows then SetInventoryCompact(f, false) end
	for _, box in pairs(w.inventoryInputs or {}) do if box.ClearFocus then box:ClearFocus() end end
	return true
end

function ns.OpenInventoryDrawer(kind)
	if kind ~= "purchase" and kind ~= "stocktake" then return false, "invalid_drawer" end
	local w, f = ns.window, ns.window and ns.window.inventoryFrame
	if not f or w._inventoryVer ~= UI_VER then return false, "ui_unavailable" end
	local itemID = Inventory.ParseItemID(ns.inventoryView.selected)
	if not itemID then SetStatus("请先选中要记账的原料", { 1, 0.75, 0.3 }); return false, "no_item" end
	local report = ns.GetInventoryReadOnlyReport({ skipChain = true })
	local selected
	for _, row in ipairs(report.items or {}) do if row.itemID == itemID then selected = row; break end end
	if not selected then SetStatus("选中原料已不在当前关注列表", { 1, 0.75, 0.3 }); return false, "not_watched" end
	ns.CloseInventoryMenu()
	ns.inventoryView.drawer = { kind = kind, itemID = itemID }
	Fit(f.drawerTitle, (kind == "purchase" and "记采购 · " or "期初/盘点 · ") .. tostring(selected.name or itemID), 268)
	Fit(f.drawerSummary, ("实盘 %s / 台账 %s · 差额 %s"):format(CellQuantity(selected.physical),
		CellQuantity(selected.ledger), selected.difference == nil and "—" or ("%+d"):format(selected.difference)), 268)
	Fit(f.drawerHint, kind == "purchase" and "采购：单价/总价二选一；支持 金/g、铜/c"
		or "盘点：数量=当前实盘目标；成本可空=未知", 268)
	Fit(f.drawerHint2, kind == "purchase" and "AH 可留空或填 部落/联盟/中立"
		or "增加建期初批次，减少按 FIFO；不按 0 成本", 268)
	Fit(f.drawerStatus, "确认后才写库；失败保留抽屉与输入", 268)
	f.drawerStatus:SetTextColor(0.82, 0.82, 0.82)
	for _, key in ipairs({ "quantity", "unit", "total" }) do w.inventoryInputs[key]:SetText("") end
	w.inventoryInputs.ah:SetText(AH_LABEL[ns.GetSelectedAH and ns.GetSelectedAH() or ""] or "中立")
	f.inventoryDrawer:Show()
	SetInventoryCompact(f, true)
	return true
end

function ns.SubmitInventoryDrawer()
	local w, f = ns.window, ns.window and ns.window.inventoryFrame
	local drawer = ns.inventoryView.drawer
	if not w or not f or not drawer then return false, "no_drawer" end
	local input = w.inventoryInputs
	local unit = input.unit:GetText() ~= "" and input.unit:GetText() or nil
	local total = input.total:GetText() ~= "" and input.total:GetText() or nil
	if drawer.kind == "purchase" then
		local lot, reason = ns.RecordManualPurchase(drawer.itemID, input.quantity:GetText(), unit, total, input.ah:GetText())
		if not lot then
			SetStatus("未写库：" .. tostring(reason), { 0.95, 0.4, 0.4 })
			Fit(f.drawerStatus, "未写库：" .. tostring(reason), 268); f.drawerStatus:SetTextColor(0.95, 0.4, 0.4)
			return false, reason
		end
		ns.CloseInventoryDrawer()
		SetStatus(("已记采购：%d × %s，总成本 %s，来源 %s")
			:format(lot.quantity, Money(lot.unitCost), Money(lot.totalCost), AH_LABEL[lot.ah]), { 0.3, 0.95, 0.45 })
		ns.Render()
		return true, lot
	end
	local result = ns.StocktakeInventory(drawer.itemID, input.quantity:GetText(), unit, total, input.ah:GetText())
	if not result.ok then
		SetStatus("盘点未写库：" .. tostring(result.reason), { 0.95, 0.4, 0.4 })
		Fit(f.drawerStatus, "盘点未写库：" .. tostring(result.reason), 268); f.drawerStatus:SetTextColor(0.95, 0.4, 0.4)
		return false, result.reason
	end
	ns.CloseInventoryDrawer()
	SetStatus(("盘点完成：台账 %d → %d（差额 %+d；未知成本不会按 0 入账）")
		:format(result.before or 0, (result.before or 0) + (result.difference or 0), result.difference or 0), { 0.3, 0.95, 0.45 })
	ns.Render()
	return true, result
end

function ns.ReviewNextInventory()
	local w = ns.window
	if not w then return false, "ui_unavailable" end
	local report = ns.GetInventoryReadOnlyReport({ skipChain = true })
	local model = Inventory.DecisionView(report, ns.inventoryView, INV_ROWS)
	local current, firstTodo = nil, nil
	for index, row in ipairs(model.rows) do
		if row.itemID == model.selected then current = index end
		if not firstTodo and Inventory.IsStockTodo(row) then firstTodo = index end
	end
	if not firstTodo then return false, "all_reconciled" end
	local target
	for index = (current or 0) + 1, #model.rows do
		if Inventory.IsStockTodo(model.rows[index]) then target = index; break end
	end
	target = target or firstTodo
	ns.inventoryView.selected = model.rows[target].itemID
	ns.inventoryView.page = math.floor((target - 1) / INV_ROWS) + 1
	ns.Render()
	return true, ns.inventoryView.selected
end

function ns.ApplyInventoryMode(w, shown)
	if not w then return end
	if NeedsInventoryUI(w) then ns.MakeInventoryUI(w) end
	if w.inventoryFrame then
		if shown then w.inventoryFrame:Show() else w.inventoryFrame:Hide() end
	end
	if not shown then
		ns.CloseInventoryTransient()
		if ns.HideRowCard then ns.HideRowCard() end
	end
end

local function FallbackInventoryHealth(report)
	local health = { knownCost = 0, incomplete = false, stockTodos = 0, conservativeValue = 0,
		valueIncomplete = false, total = 0, completeItems = 0, unknownCostQuantity = 0, ledgerQuantity = 0,
		costCoveragePct = nil }
	for _, row in ipairs(report.items or {}) do
		health.total = health.total + 1
		if row.holdingCost ~= nil then health.knownCost = health.knownCost + row.holdingCost
		elseif row.knownCost ~= nil then health.knownCost, health.incomplete = health.knownCost + row.knownCost, true
		else health.incomplete = true end
		if row.costComplete == true and row.holdingCost ~= nil then health.completeItems = health.completeItems + 1 end
		health.ledgerQuantity = health.ledgerQuantity + (FiniteNumber(row.ledger) or 0)
		health.unknownCostQuantity = health.unknownCostQuantity + (FiniteNumber(row.unknownCostQuantity) or 0)
		if row.conservativeValue ~= nil then health.conservativeValue = health.conservativeValue + row.conservativeValue
		else health.valueIncomplete = true end
		if Inventory.IsStockTodo(row) then health.stockTodos = health.stockTodos + 1 end
	end
	if health.ledgerQuantity > 0 then health.costCoveragePct =
		math.max(0, health.ledgerQuantity - health.unknownCostQuantity) / health.ledgerQuantity * 100 end
	return health
end

function ns.RenderInventory(w, reports)
	if NeedsInventoryUI(w) then ns.MakeInventoryUI(w) end
	local f, view = w.inventoryFrame, ns.inventoryView
	local report = reports and reports.inventory or ns.GetInventoryReadOnlyReport({ skipChain = true })
	report = type(report) == "table" and report or { items = {} }
	local health = ns.Dashboard and ns.Dashboard.InventoryHealth and ns.Dashboard.InventoryHealth(report)
		or FallbackInventoryHealth(report)
	f.conclusion:Render(Inventory.PageConclusion(report, health))
	local costIncomplete = health.incomplete or health.completeItems < health.total
	f.kpis[1]:Render({ title = "已知占用", value = Money(health.knownCost),
		sub = costIncomplete and ("部分 · %d 种成本未完整"):format(health.total - health.completeItems) or "台账成本完整",
		tone = costIncomplete and "warning" or "net" })
	local estimate = health.valueIncomplete and "—" or Money(health.conservativeValue)
	local estimateNote = health.valueIncomplete and health.conservativeValue > 0 and ("部分" .. Money(health.conservativeValue)) or "—"
	local profit = not costIncomplete and not health.valueIncomplete
		and Money(health.conservativeValue - health.knownCost) or "—"
	f.kpis[2]:Render({ title = "保守估值/浮盈", value = estimate,
		sub = ("估值 %s · 浮盈 %s"):format(health.valueIncomplete and estimateNote or "完整", profit),
		tone = health.valueIncomplete and "warning" or "profit" })
	f.kpis[3]:Render({ title = "成本覆盖", value = CoverageText(health),
		sub = health.ledgerQuantity > 0 and ("未知 %s / 台账 %s 件"):format(CellQuantity(health.unknownCostQuantity), CellQuantity(health.ledgerQuantity))
			or "台账为 0 · 不按 0% 覆盖",
		tone = health.costCoveragePct and health.costCoveragePct >= 100 and "good" or "warning",
		ratio = health.costCoveragePct and health.costCoveragePct / 100 or nil })
	f.kpis[4]:Render({ title = "待核对", value = tostring(health.stockTodos),
		sub = health.stockTodos > 0 and "实盘未观测或台账有差异" or "实盘与台账一致",
		tone = health.stockTodos > 0 and "warning" or "good" })

	local model = Inventory.DecisionView(report, view, INV_ROWS)
	view.filter, view.sort, view.page, view.pages, view.selected = model.filter, model.sort, model.page, model.pages, model.selected
	local chipTitles = { all = "全部", todo = "待核对", buy = "可买", unknown = "成本未知" }
	for key, chip in pairs(f.chips) do
		Fit(chip:GetFontString(), ("%s %d%s"):format(chipTitles[key], model.counts[key], view.filter == key and " ●" or ""), chip.fitWidth)
	end
	for key, header in pairs(f.headers) do
		local suffix = view.sort == key and (view.desc and " ↓" or " ↑") or ""
		Fit(header.fs, header.spec.title .. suffix, header.spec.w)
	end
	Fit(f.sortReset:GetFontString(), view.sort == "attention" and "注意力排序 ●" or "回到注意力排序", 178)
	local selectedRow
	for _, row in ipairs(model.rows) do if row.itemID == view.selected then selectedRow = row; break end end
	if selectedRow then
		Fit(f.selectionSummary, ("已选：%s · %s/%s · %s"):format(tostring(selectedRow.name or selectedRow.itemID),
			CellQuantity(selectedRow.physical), CellQuantity(selectedRow.ledger), Inventory.DecisionCells(selectedRow).status), 350)
	else
		Fit(f.selectionSummary, model.counts.all > 0 and "没有符合当前筛选的原料；可切换「全部」。" or "尚未选中原料；请先添加关注。", 350)
	end
	for _, button in ipairs({ f.purchaseButton, f.stocktakeButton, f.pinButton, f.removeButton }) do
		SetInventoryButtonEnabled(button, selectedRow ~= nil)
	end
	if health.stockTodos == 0 then
		SetInventoryButtonEnabled(f.reviewNext, false); f.reviewNext:SetText("已全部核对")
	elseif model.counts.todo == 0 or (view.filter ~= "all" and view.filter ~= "todo" and model.counts.todo > 0 and #model.rows == 0) then
		SetInventoryButtonEnabled(f.reviewNext, false); f.reviewNext:SetText("本筛选无待核对")
	else
		local hasTodo = false
		for _, row in ipairs(model.rows) do if Inventory.IsStockTodo(row) then hasTodo = true; break end end
		if hasTodo then SetInventoryButtonEnabled(f.reviewNext, true); f.reviewNext:SetText("核对下一项")
		else SetInventoryButtonEnabled(f.reviewNext, false); f.reviewNext:SetText("本筛选无待核对") end
	end
	Fit(w.sub, (ns.IdentityText and ns.IdentityText() or "") .. " · 原料库存 · 实盘与台账分开显示 · 目标价只取当前拍卖行", 700)
	local first = (view.page - 1) * INV_ROWS
	for index = 1, INV_ROWS do
		local row, e = f.rows[index], model.rows[first + index]
		row.report = e
		if e then
			row:Show(); FillInventoryRow(row, e)
			if e.itemID == view.selected then row.bg:Show() else row.bg:Hide() end
		else row:Hide(); row.report = nil end
	end
	if #model.rows == 0 then f.empty:Show() else f.empty:Hide() end
	SetInventoryCompact(f, f.compact)
	if w.note then Fit(w.note, "实盘不含在途邮件/在售挂单；台账差额不做静默 0 成本调整；Journalator 时间为邮件处理时间。", 990) end
	if w.pageText then w.pageText:SetText(("第 %d / %d 页 · 筛选 %d / 关注 %d 种"):format(view.page, view.pages, #model.rows, model.counts.all)) end
end

-- ============================ 拍卖行/专业面板显式关注 ============================
-- 按钮只放在已经由玩家打开的第三方框体上；不覆盖其脚本、右键菜单或原有控件。
local function MakeOwnButton(parent, field, text, onClick)
	if type(parent) ~= "table" then return nil end
	if parent[field] then return parent[field] end
	local ok, button = pcall(CreateFrame, "Button", nil, parent, "UIPanelButtonTemplate")
	if not ok or type(button) ~= "table" then return nil end
	button:SetSize(190, 22)
	button:SetPoint("TOPRIGHT", parent, "TOPRIGHT", -8, 30)
	button:SetText(text)
	button:SetScript("OnClick", onClick)
	button:Show()
	parent[field] = button
	return button
end

local function AddLinkageWatch(id)
	id = Inventory.ParseItemID(id)
	if not id then
		ns.Print("未加入库存关注：当前物品ID不可用")
		return false, "invalid_item"
	end
	local entry, reason = ns.AddInventoryWatch(id)
	if entry then
		ns.Print("已加入库存关注：" .. tostring(id))
		return true, id
	end
	if reason == "already_watched" then
		ns.Print("已经关注：" .. tostring(id))
		return true, id
	end
	ns.Print("未加入库存关注：" .. tostring(reason))
	return false, reason
end

local function AuctionatorWatchID(frame, commodity)
	if type(frame) ~= "table" then return nil end
	if commodity then
		local key = frame.itemKey
		return Inventory.ParseItemID(type(key) == "table" and key.itemID or nil)
			or Inventory.ParseItemID(frame.expectedItemID)
	end
	local key = frame.expectedItemKey
	return Inventory.ParseItemID(type(key) == "table" and key.itemID or nil)
end

local function EnsureAuctionatorWatchButtons()
	local commodity = rawget(_G, "AuctionatorBuyCommodityFrame")
	local item = rawget(_G, "AuctionatorBuyItemFrame")
	MakeOwnButton(commodity, "WuxianCraftInventoryWatchButton", "加入库存关注", function()
		return AddLinkageWatch(AuctionatorWatchID(commodity, true))
	end)
	MakeOwnButton(item, "WuxianCraftInventoryWatchButton", "加入库存关注", function()
		return AddLinkageWatch(AuctionatorWatchID(item, false))
	end)
	return commodity ~= nil or item ~= nil
end
ns.EnsureAuctionatorWatchButtons = EnsureAuctionatorWatchButtons

function ns.AddCurrentRecipeReagents()
	local recipeID = type(ns.CurrentCraftRecipeID) == "function" and ns.CurrentCraftRecipeID() or nil
	if not recipeID or recipeID <= 0 then
		ns.Print("未加入配方材料：当前没有选中配方")
		return { ok = false, reason = "no_recipe" }
	end
	local api = rawget(_G, "C_TradeSkillUI")
	if type(api) ~= "table" or type(api.GetRecipeSchematic) ~= "function" then
		ns.Print("未加入配方材料：客户端不支持读取配方材料")
		return { ok = false, reason = "api_unavailable" }
	end
	local ok, schematic = pcall(api.GetRecipeSchematic, recipeID, false)
	if not ok or type(schematic) ~= "table" then
		ns.Print("未加入配方材料：读取配方材料失败")
		return { ok = false, reason = "read_failed" }
	end
	local collected = Inventory.CollectRequiredReagents(schematic)
	local added, already = 0, 0
	for _, reagent in ipairs(collected.items) do
		local entry = ns.AddInventoryWatch(reagent.itemID)
		if entry then added = added + 1 else already = already + 1 end
	end
	ns.Print(("当前配方材料：新增 %d · 已经关注 %d · 跳过可选/多选 %d · 跳过无效 %d")
		:format(added, already, collected.skippedOptional + collected.skippedMultiple,
			collected.skippedInvalid))
	return { ok = true, recipeID = recipeID, added = added, already = already,
		skippedOptional = collected.skippedOptional, skippedMultiple = collected.skippedMultiple,
		skippedInvalid = collected.skippedInvalid }
end

local function EnsureProfessionWatchButton()
	local professions = rawget(_G, "ProfessionsFrame")
	local page = professions and professions.CraftingPage
	return MakeOwnButton(page, "WuxianCraftInventoryReagentsButton", "关注当前配方必需材料", function()
		return ns.AddCurrentRecipeReagents()
	end) ~= nil
end
ns.EnsureProfessionWatchButton = EnsureProfessionWatchButton

-- ============================ 制作完成自动归档 ============================
local function FinishCraft(result)
	ns.inventoryLastCraftResult = result
	return result
end

local function BeginCraft(recipeID)
	recipeID = FiniteNumber(recipeID)
	if not recipeID or not IsInteger(recipeID) or recipeID <= 0 then
		ns.inventoryCraft = { error = "invalid_recipe" }
		return false, "invalid_recipe"
	end
	local api = rawget(_G, "C_TradeSkillUI")
	if type(api) ~= "table" or type(api.GetRecipeSchematic) ~= "function" then
		ns.inventoryCraft = { recipeID = recipeID, error = "api_unavailable" }
		return false, "api_unavailable"
	end
	local ok, schematic = pcall(api.GetRecipeSchematic, recipeID, false)
	if not ok or type(schematic) ~= "table" then
		ns.inventoryCraft = { recipeID = recipeID, error = "read_failed" }
		return false, "read_failed"
	end
	ns.inventoryCraft = { recipeID = recipeID, required = Inventory.CollectRequiredReagents(schematic) }
	return true
end

local function WatchedItem(char, itemID)
	for _, entry in ipairs(char.watch or {}) do
		if entry.itemID == itemID then return true end
	end
	return false
end

local function CraftDedupeKey(data, recipeID, itemID, quantity)
	local operationID = FiniteNumber(data.operationID)
	local itemGUID = Readable(data.itemGUID)
	if not operationID or not IsInteger(operationID) or operationID <= 0 or not itemGUID then return nil end
	return table.concat({ "craft", tostring(recipeID), tostring(operationID), tostring(itemGUID),
		tostring(itemID), tostring(quantity) }, ":")
end

local function RecordCraftResult(data)
	if type(data) ~= "table" then return FinishCraft({ ok = false, reason = "invalid_result" }) end
	local itemID = Inventory.ParseItemID(data.itemID or data.hyperlink)
	local quantity = Inventory.ParseQuantity(data.quantity)
	if not itemID then return FinishCraft({ ok = false, reason = "invalid_item" }) end
	if not quantity then return FinishCraft({ ok = false, reason = "invalid_quantity", itemID = itemID }) end
	local craft = ns.inventoryCraft
	if not craft then
		local recipeID = type(ns.CurrentCraftRecipeID) == "function" and ns.CurrentCraftRecipeID() or nil
		if not recipeID then return FinishCraft({ ok = false, reason = "no_recipe", itemID = itemID }) end
		BeginCraft(recipeID)
		craft = ns.inventoryCraft
	end
	if not craft then return FinishCraft({ ok = false, reason = "no_recipe", itemID = itemID }) end
	if craft.error then return FinishCraft({ ok = false, reason = craft.error, itemID = itemID,
		recipeID = craft.recipeID }) end
	if not craft.required then return FinishCraft({ ok = false, reason = "no_recipe", itemID = itemID }) end
	local char = ns.GetInventoryChar()
	local dedupeKey = CraftDedupeKey(data, craft.recipeID, itemID, quantity)
	if dedupeKey and ExistingDedupe(char, dedupeKey) then
		return FinishCraft({ ok = true, duplicate = true, itemID = itemID, quantity = quantity,
			recipeID = craft.recipeID })
	end

	-- 同一材料可能占多个槽位；先合并需求并预检全部分配，再一次性提交，避免部分扣料。
	local required, order = {}, {}
	for _, reagent in ipairs(craft.required.items or {}) do
		if not required[reagent.itemID] then order[#order + 1] = reagent.itemID end
		required[reagent.itemID] = (required[reagent.itemID] or 0) + reagent.quantity
	end
	local plans, knownCost = {}, 0
	local costComplete = craft.required.skippedMultiple == 0 and craft.required.skippedInvalid == 0
	for _, reagentID in ipairs(order) do
		if not WatchedItem(char, reagentID) then
			return FinishCraft({ ok = false, reason = "not_watched", itemID = reagentID,
				outputItemID = itemID, recipeID = craft.recipeID })
		end
		local allocation = Inventory.AllocateFIFO(char.lots, reagentID, required[reagentID])
		if allocation.shortage > 0 then
			return FinishCraft({ ok = false, reason = "ledger_shortage", itemID = reagentID,
				shortage = allocation.shortage, outputItemID = itemID, recipeID = craft.recipeID })
		end
		if not allocation.complete then costComplete = false end
		knownCost = knownCost + allocation.knownCost
		plans[#plans + 1] = { itemID = reagentID, allocation = allocation }
	end
	if #plans == 0 then costComplete = false end
	local operationID = FiniteNumber(data.operationID)
	for _, plan in ipairs(plans) do
		local allocation = plan.allocation
		local parts = {}
		for _, part in ipairs(allocation.allocations) do
			local lot = part.lot
			lot.remaining = (FiniteNumber(lot.remaining) or 0) - part.quantity
			if part.cost ~= nil then
				lot.remainingCost = math.max(0, (FiniteNumber(lot.remainingCost) or 0) - part.cost)
			end
			parts[#parts + 1] = { lotID = part.lotID, quantity = part.quantity, cost = part.cost }
		end
		AddEntry(char, { type = "craft_consume", itemID = plan.itemID, quantity = allocation.quantity,
			totalCost = allocation.totalCost, knownCost = allocation.knownCost, costComplete = allocation.complete,
			source = "crafted", ah = "unknown", time = Now(), craftOperationID = operationID,
			evidence = { type = "craft_consumption", recipeID = craft.recipeID, operationID = operationID,
				outputItemID = itemID, outputQuantity = quantity, fifo = true, allocations = parts } })
	end
	local lot, reason = ns.AddInventoryLot(itemID, quantity, nil, costComplete and knownCost or nil, "crafted",
		"unknown", { type = "craft_result", recipeID = craft.recipeID, operationID = operationID,
			itemGUID = Readable(data.itemGUID), itemLink = data.hyperlink, outputExact = true,
			isCrit = data.isCrit == true, bonusCraft = data.bonusCraft == true,
			multicraft = FiniteNumber(data.multicraft) or 0, costComplete = costComplete,
			knownConsumedCost = knownCost, skippedOptional = craft.required.skippedOptional,
			skippedMultiple = craft.required.skippedMultiple, skippedInvalid = craft.required.skippedInvalid },
		dedupeKey)
	if not lot then return FinishCraft({ ok = false, reason = reason or "output_write_failed",
		itemID = itemID, recipeID = craft.recipeID }) end
	ns.AddInventoryWatch(itemID)
	return FinishCraft({ ok = true, itemID = itemID, quantity = quantity, lotID = lot.id,
		recipeID = craft.recipeID, operationID = operationID, totalCost = lot.totalCost,
		knownCost = knownCost, costComplete = costComplete, skippedOptional = craft.required.skippedOptional,
		skippedMultiple = craft.required.skippedMultiple, skippedInvalid = craft.required.skippedInvalid })
end

local CRAFT_REASON = {
	no_recipe = "读不到当前配方", invalid_recipe = "配方ID无效", api_unavailable = "客户端不支持读取配方",
	read_failed = "配方读取失败", not_watched = "材料未在库存关注", ledger_shortage = "材料台账不足",
	invalid_item = "产出物品无效", invalid_quantity = "产出数量无效", invalid_result = "制作结果载荷无效",
	output_write_failed = "产出写入失败",
}
local function OnCraftResult(data)
	local result = RecordCraftResult(data)
	if result.duplicate then return end
	if result.ok then
		SetStatus(("制作已归档：%d × 物品 #%d · 消耗成本 %s%s")
			:format(result.quantity, result.itemID, Money(result.totalCost),
				result.costComplete and "" or "（成本不完整）"), result.costComplete and { 0.3, 0.95, 0.45 } or { 1, 0.75, 0.3 })
	else
		local itemText = result.itemID or result.outputItemID or "—"
		local shortageText = result.shortage and ("（缺 " .. tostring(result.shortage) .. "）") or ""
		SetStatus(("制作未入账：%s · 材料/物品 #%s%s · 未扣成负数")
			:format(CRAFT_REASON[result.reason] or tostring(result.reason), tostring(itemText), shortageText),
			{ 0.95, 0.4, 0.4 })
	end
	if ns.mode == "inventory" and ns.window and ns.window:IsShown() and ns.ScheduleRender then ns.ScheduleRender(0.2) end
end

-- Journalator/TSM 没有公开 EventBus；登录与邮箱/AH 事件只安排一个可取消的尾随去抖。
-- 回调固定先同步 buyer，再同步 Journalator seller 与 TSM Auction；共用一个计时器，不轮询。
local JOURNALATOR_SYNC_DELAY = 0.5
local function ScheduleJournalatorSync(trigger)
	local timers = rawget(_G, "C_Timer")
	if ns._journalatorSyncTimer and ns._journalatorSyncTimer.Cancel then
		ns._journalatorSyncTimer:Cancel()
	end
	ns._journalatorSyncTimer = nil
	if type(timers) ~= "table" or (type(timers.NewTimer) ~= "function" and type(timers.After) ~= "function") then
		return false, "timer_unavailable"
	end
	local callback = function()
		ns._journalatorSyncTimer = nil
		local result = ns.SyncJournalatorPurchases(trigger)
		if result.added > 0 then
			SetStatus(("Journalator 自动同步：新增 %d 批 · 自动关注 %d 种 · 重复 %d · 跳过 %d")
				:format(result.added, result.watched or 0, result.duplicates, result.skipped), { 0.3, 0.95, 0.45 })
			if ns.mode == "inventory" and ns.window and ns.window:IsShown() and ns.ScheduleRender then
				ns.ScheduleRender(0.2)
			end
		end
		if type(ns.SyncAutomaticSales) == "function" then ns.SyncAutomaticSales(trigger) end
	end
	-- 本客户端 After 返回 nil；NewTimer 的 cbObject 才能真正取消旧的尾随回调。
	if type(timers.NewTimer) == "function" then
		ns._journalatorSyncTimer = timers.NewTimer(JOURNALATOR_SYNC_DELAY, callback)
	else
		ns._journalatorSyncTimer = timers.After(JOURNALATOR_SYNC_DELAY, callback)
	end
	return true
end

if ns._journalatorSyncTimer and ns._journalatorSyncTimer.Cancel then ns._journalatorSyncTimer:Cancel() end
ns._journalatorSyncTimer = nil

local eventFrame = ns.inventoryEventFrame or CreateFrame("Frame")
ns.inventoryEventFrame = eventFrame
eventFrame:UnregisterAllEvents()
eventFrame:RegisterEvent("ADDON_LOADED")
eventFrame:RegisterEvent("PLAYER_LOGIN")
eventFrame:RegisterEvent("PLAYER_ENTERING_WORLD")
eventFrame:RegisterEvent("MAIL_INBOX_UPDATE")
eventFrame:RegisterEvent("MAIL_CLOSED")
eventFrame:RegisterEvent("AUCTION_HOUSE_CLOSED")
eventFrame:RegisterEvent("BAG_UPDATE_DELAYED")
eventFrame:RegisterEvent("BANKFRAME_OPENED")
eventFrame:RegisterEvent("BANKFRAME_CLOSED")
eventFrame:RegisterEvent("AUCTION_HOUSE_SHOW")
eventFrame:RegisterEvent("COMMODITY_SEARCH_RESULTS_UPDATED")
eventFrame:RegisterEvent("COMMODITY_SEARCH_RESULTS_ADDED")
eventFrame:RegisterEvent("ITEM_SEARCH_RESULTS_UPDATED")
eventFrame:RegisterEvent("ITEM_SEARCH_RESULTS_ADDED")
eventFrame:RegisterEvent("TRADE_SKILL_SHOW")
eventFrame:RegisterEvent("TRADE_SKILL_CLOSE")
eventFrame:RegisterEvent("TRADE_SKILL_CRAFT_BEGIN")
eventFrame:RegisterEvent("TRADE_SKILL_ITEM_CRAFTED_RESULT")
eventFrame:SetScript("OnEvent", function(_, event, arg1)
	if event == "ADDON_LOADED" then
		if arg1 == addonName then
			ns.EnsureInventoryDB()
			ns.SyncInventoryTracking()
			ScheduleJournalatorSync("addon_loaded")
		elseif arg1 == "Journalator" then
			ScheduleJournalatorSync("journalator_loaded")
		end
	elseif event == "PLAYER_LOGIN" then
		ns.EnsureInventoryDB()
		ns.SyncInventoryTracking()
		ScheduleJournalatorSync("player_login")
	elseif event == "PLAYER_ENTERING_WORLD" then
		ScheduleJournalatorSync("entering_world")
	elseif event == "MAIL_INBOX_UPDATE" or event == "MAIL_CLOSED" or event == "AUCTION_HOUSE_CLOSED" then
		ScheduleJournalatorSync(event)
	elseif event == "AUCTION_HOUSE_SHOW" or event == "COMMODITY_SEARCH_RESULTS_UPDATED"
		or event == "COMMODITY_SEARCH_RESULTS_ADDED" or event == "ITEM_SEARCH_RESULTS_UPDATED"
		or event == "ITEM_SEARCH_RESULTS_ADDED" then
		-- Auctionator 可能在本事件之后才创建购买页；后续结果事件会再次检查。
		EnsureAuctionatorWatchButtons()
	elseif event == "TRADE_SKILL_SHOW" then
		ns.inventoryCraft = nil
		EnsureProfessionWatchButton()
	elseif event == "TRADE_SKILL_CRAFT_BEGIN" then
		BeginCraft(arg1)
	elseif event == "TRADE_SKILL_ITEM_CRAFTED_RESULT" then
		OnCraftResult(arg1)
	elseif event == "TRADE_SKILL_CLOSE" then
		ns.inventoryCraft = nil
	elseif event == "BANKFRAME_OPENED" then
		ns.inventoryBankLoaded = true
		if ns.mode == "inventory" and ns.window and ns.window:IsShown() and ns.ScheduleRender then ns.ScheduleRender(0.2) end
	elseif event == "BAG_UPDATE_DELAYED" or event == "BANKFRAME_CLOSED" then
		if ns.mode == "inventory" and ns.window and ns.window:IsShown() and ns.ScheduleRender then ns.ScheduleRender(0.2) end
	end
end)

ns.inventoryBankLoaded = ns.inventoryBankLoaded == true
if ns.window then
	ns.MakeInventoryUI(ns.window)
	if ns.SetMode then ns.SetMode(ns.mode) end
end
