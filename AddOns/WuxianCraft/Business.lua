-- 无限千金（WuxianCraft）0.25.0：制作成本/历次记录纯派生与经营 FIFO 报告（近7自然日/同步与成本覆盖可观测）
-- 自动事件链只读 Journalator 与 TradeSkillMasterDB；不买卖、不挂单、不修改任何第三方数据。
local addonName, ns = ...
local WB = ns.WB or { Expose = function() end }
local Inventory = ns.Inventory
local Business = { SummarizeLots = Inventory.SummarizeLots }
ns.Business = Business

local BUSINESS_VERSION = 1
local STALE_DAYS = 30
local MAX_MONEY = 1e15
local CROSS_SOURCE_TIME_WINDOW = 350
local CROSS_SOURCE_NET_TOLERANCE_PER_ITEM = 1

local function Trim(value)
	return tostring(value or ""):match("^%s*(.-)%s*$")
end

local function Finite(value)
	local ok, number = pcall(tonumber, value)
	if not ok or type(number) ~= "number" or number ~= number
		or number == math.huge or number == -math.huge then return nil end
	return number
end

local function Integer(value)
	return value ~= nil and value == math.floor(value)
end

local function Now()
	local ok, value = pcall(time)
	return ok and Finite(value) or nil
end

local function Copy(source)
	local out = {}
	if type(source) == "table" then for key, value in pairs(source) do out[key] = value end end
	return out
end

local function NormalizeName(value)
	return (Trim(value):lower():gsub("[-%s]+", " "))
end

local function OperationID(value)
	if type(value) ~= "string" and type(value) ~= "number" then return nil end
	local text = Trim(value)
	return #text >= 1 and #text <= 128 and text or nil
end

local function Copper(value, positive)
	if type(value) == "boolean" or value == nil then return nil end
	value = Inventory.ParseCopper(value)
	if not value or value > MAX_MONEY or (positive and value <= 0) then return nil end
	return value
end

local function AH(value)
	value = Trim(value):lower()
	local aliases = { horde = "horde", alliance = "alliance", neutral = "neutral",
		["部落"] = "horde", ["联盟"] = "alliance", ["中立"] = "neutral" }
	return aliases[value]
end

local function FactionAH(value)
	value = Trim(value):lower()
	return value == "horde" and "horde" or value == "alliance" and "alliance" or nil
end

local function EnsureBusinessDB()
	local db = ns.GetDB()
	if type(db.business) ~= "table" then
		if db.business ~= nil then
			db.legacy = type(db.legacy) == "table" and db.legacy or {}
			if db.legacy.business_root == nil then
				db.legacy.business_root = db.business
				db.legacy.business_note = "异常经营域仅备份，未并入销售账本"
			end
		end
		db.business = {}
	end
	local business = db.business
	business.version = BUSINESS_VERSION
	if type(business.chars) ~= "table" then business.chars = {} end
	return business
end
ns.EnsureBusinessDB = EnsureBusinessDB

local function NewChar(identity)
	return { identity = Copy(identity), sales = {}, saleOut = {}, imported = {}, nextSale = 0 }
end

function ns.GetBusinessChar()
	local identity = ns.GetInventoryChar().identity
	local business = EnsureBusinessDB()
	local char = business.chars[identity.key]
	if type(char) ~= "table" then
		char = NewChar(identity)
		business.chars[identity.key] = char
	end
	char.identity = Copy(identity)
	for _, key in ipairs({ "sales", "saleOut", "imported" }) do
		if type(char[key]) ~= "table" then
			if char[key] ~= nil then
				local db = ns.GetDB()
				db.legacy = type(db.legacy) == "table" and db.legacy or {}
				db.legacy.business_recovered = type(db.legacy.business_recovered) == "table" and db.legacy.business_recovered or {}
				db.legacy.business_recovered[identity.key] = db.legacy.business_recovered[identity.key] or {}
				db.legacy.business_recovered[identity.key][key] = char[key]
			end
			char[key] = {}
		end
	end
	char.nextSale = Finite(char.nextSale) or 0
	return char
end

local function PeekBusinessChar()
	-- 0.18.0：只读链路改用库存 peek 快照，空存档时连 inventory 也不初始化；计算口径不变。
	local inventoryChar = ns.PeekInventoryChar and ns.PeekInventoryChar() or ns.GetInventoryChar()
	local identity = inventoryChar.identity
	local db = ns.GetDB()
	local business = type(db.business) == "table" and db.business or nil
	local chars = business and type(business.chars) == "table" and business.chars or nil
	local char = chars and chars[identity.key] or nil
	if type(char) ~= "table" then return NewChar(identity), inventoryChar end
	return char, inventoryChar
end

local function ValidPlan(allocation, quantity)
	if type(allocation) ~= "table" or allocation.quantity + allocation.shortage ~= quantity then return false end
	local total = 0
	for _, part in ipairs(allocation.allocations or {}) do
		local lot = part.lot
		local remaining = type(lot) == "table" and Finite(lot.remaining) or nil
		local take = Finite(part.quantity)
		local id = type(lot) == "table" and Finite(lot.id) or nil
		if not remaining or not take or not id or not Integer(remaining) or not Integer(take)
			or not Integer(id) or take <= 0 or take > remaining or part.lotID ~= lot.id then return false end
		if part.cost ~= nil and (not Finite(part.cost) or not Integer(part.cost) or part.cost < 0) then return false end
		total = total + take
	end
	return total + allocation.shortage == quantity and Integer(allocation.knownCost)
		and allocation.knownCost >= 0 and allocation.knownCost <= MAX_MONEY
end

local function ConfiguredFeeRate(value)
	value = value ~= nil and Finite(value) or nil
	if value == nil then
		local data = rawget(_G, "WuxianCraftData")
		value = data and Finite(data.feeRate) or 0.05
	end
	return value and value >= 0 and value < 1 and value or nil
end

-- TSM 只给每件净收入。优先找满足账本四舍五入手续费公式的整数；若该费率下无精确解，
-- 选择公式误差最小的 gross，再强制 fee=gross-net，保证净额始终与 TSM 一致。
function Business.InferTSMGross(net, feeRate)
	net, feeRate = Copper(net, true), ConfiguredFeeRate(feeRate)
	if not net or not Integer(net) or not feeRate then return nil end
	local estimate = net / (1 - feeRate)
	if not Finite(estimate) or estimate > MAX_MONEY * 2 then return nil end
	local center = math.floor(estimate + 0.5)
	local bestGross, bestFee, bestScore, bestExact
	for offset = -2, 2 do
		local gross = center + offset
		if gross >= net and gross <= MAX_MONEY then
			local fee = gross - net
			local roundedFee = math.floor(gross * feeRate + 0.5)
			local score = math.abs(fee - roundedFee)
			if not bestScore or score < bestScore or (score == bestScore and gross < bestGross) then
				bestGross, bestFee, bestScore, bestExact = gross, fee, score, score == 0
			end
		end
	end
	return bestGross, bestFee, bestExact
end

local function ValidateSale(input)
	if type(input) ~= "table" then return nil, "invalid_input" end
	local itemID = Inventory.ParseItemID(input.itemID)
	if input.source == "tsm" or input.feeSource == "tsm_inferred" then
		local quantity = Inventory.ParseQuantity(input.quantity)
		local unitNet = Copper(input.tsmUnitNet, true)
		local ah = FactionAH(input.ah)
		local feeRate = ConfiguredFeeRate(input.feeRate)
		local gross = Copper(input.gross, true)
		local fee = Copper(input.fee, false)
		local at = Finite(input.time)
		local note = type(input.note) == "string" and Trim(input.note) or ""
		if input.source ~= "tsm" or input.feeSource ~= "tsm_inferred" or input.feeEstimated ~= true
			or input.ahSource ~= "character_faction" or input.ahInferred ~= true
			or not OperationID(input.dedupeKey) or input.dedupeKey ~= input.operationID
			or not tostring(input.dedupeKey):match("^tsm:.+:.+:%d+:%d+:%d+:%d+:%d+:") then
			return nil, "invalid_import_key"
		end
		if not itemID or not quantity or not unitNet or not ah or not feeRate or #note > 240
			or not gross or not fee or not at or not Integer(at) or at <= 0 then
			return nil, "invalid_import"
		end
		local net = unitNet * quantity
		if not Finite(net) or not Integer(net) or net <= 0 or net > MAX_MONEY or gross - fee ~= net then
			return nil, "invalid_tsm_net"
		end
		local expectedGross, expectedFee, exact = Business.InferTSMGross(net, feeRate)
		if not expectedGross or gross ~= expectedGross or fee ~= expectedFee then
			return nil, "invalid_tsm_inference"
		end
		return { operationID = input.operationID, dedupeKey = input.dedupeKey, itemID = itemID,
			quantity = quantity, gross = gross, fee = fee, feeRate = feeRate, net = net,
			ah = ah, ahSource = "character_faction", ahInferred = true,
			source = "tsm", note = note, time = at, timeSource = "tsm_transaction",
			feeSource = "tsm_inferred", feeEstimated = true, tsmUnitNet = unitNet,
			evidence = Copy(input.evidence) }
	end
	if input.source == "journalator" and input.feeSource == "journalator_consignment" then
		local quantity = Inventory.ParseQuantity(input.quantity)
		local ah = AH(input.ah)
		if not OperationID(input.dedupeKey) or input.dedupeKey ~= input.operationID
			or not tostring(input.dedupeKey):match("^journalator:.+:.+:%d+:%d+:%d+:%d+:%d+:") then
			return nil, "invalid_import_key"
		end
		local gross = Copper(input.gross, true)
		local fee = Copper(input.fee, false)
		local at = Finite(input.time)
		local note = type(input.note) == "string" and Trim(input.note) or ""
		if not itemID or not quantity or not ah or #note > 240 or not gross or not fee or fee > gross
			or not at or not Integer(at) or at <= 0 then
			return nil, "invalid_import"
		end
		return { operationID = input.operationID, dedupeKey = input.dedupeKey, itemID = itemID,
			quantity = quantity, gross = gross, fee = fee,
			net = gross - fee, ah = ah, source = "journalator", note = note,
			time = at, timeSource = "mail_processed", deposit = Copper(input.deposit, false),
			feeSource = "journalator_consignment", evidence = Copy(input.evidence) }
	end
	local quantity = Inventory.ParseQuantity(input.quantity)
	local operationID = OperationID(input.operationID)
	local ah = AH(input.ah)
	local total = input.total ~= nil and Copper(input.total, true) or nil
	local unit = input.unitPrice ~= nil and Copper(input.unitPrice, true) or nil
	if not itemID then return nil, "invalid_item" end
	if not quantity then return nil, "invalid_quantity" end
	if not operationID then return nil, "invalid_operation_id" end
	if not ah then return nil, "invalid_ah" end
	if (total == nil) == (unit == nil) then return nil, "ambiguous_price" end
	if unit then
		total = unit * quantity
		if not Finite(total) or not Integer(total) or total > MAX_MONEY then return nil, "invalid_total" end
	end
	local fee, feeSource, feeRate
	if input.fee ~= nil then
		fee = Copper(input.fee, false)
		if not fee or fee > total then return nil, "invalid_fee" end
		feeSource = "actual"
	else
		local data = rawget(_G, "WuxianCraftData")
		feeRate = data and Finite(data.feeRate) or 0.05
		if not feeRate or feeRate < 0 or feeRate >= 1 then return nil, "invalid_fee_rate" end
		fee = math.floor(total * feeRate + 0.5)
		feeSource = "estimated_rate"
	end
	local note = input.note == nil and "" or Trim(input.note)
	if #note > 240 then return nil, "invalid_note" end
	local at = input.time == nil and Now() or Finite(input.time)
	if not at or not Integer(at) or at <= 0 then return nil, "invalid_time" end
	return { operationID = operationID, itemID = itemID, quantity = quantity, gross = total,
		unitPrice = unit, fee = fee, feeSource = feeSource, feeRate = feeRate,
		net = total - fee, ah = ah, source = input.source or "manual", note = note, time = at,
		dedupeKey = input.dedupeKey or operationID, deposit = Copper(input.deposit, false),
		timeSource = input.timeSource, evidence = Copy(input.evidence) }
end

-- 预检、暂存、统一提交；任何写入异常都还原销售和库存两侧，不留下半条流水。
function Business.CommitSale(char, inventoryChar, input, failAfter)
	local sale, reason = ValidateSale(input)
	if not sale then return { ok = false, reason = reason } end
	local dedupeKey = sale.dedupeKey
	if char.imported[dedupeKey] then return { ok = false, reason = "duplicate_operation" } end
	local allocation = Inventory.AllocateFIFO(inventoryChar.lots, sale.itemID, sale.quantity)
	if not ValidPlan(allocation, sale.quantity) then return { ok = false, reason = "invalid_inventory" } end
	local allocations, unknownQuantity = {}, allocation.shortage
	for _, part in ipairs(allocation.allocations) do
		if part.cost == nil then unknownQuantity = unknownQuantity + part.quantity end
		allocations[#allocations + 1] = { lotID = part.lotID, quantity = part.quantity, cost = part.cost }
	end
	sale.allocations = allocations
	sale.knownCOGS = allocation.knownCost
	sale.unknownQuantity = unknownQuantity
	sale.costComplete = unknownQuantity == 0
	sale.totalCOGS = sale.costComplete and sale.knownCOGS or nil
	sale.knownProfit = sale.net - sale.knownCOGS
	sale.profit = sale.costComplete and sale.knownProfit or nil
	sale.marginPct = sale.profit and sale.net > 0 and (sale.profit / sale.net * 100) or nil
	sale.depositIncluded = false
	local snapshots, oldEntry = {}, inventoryChar.nextEntry
	for _, part in ipairs(allocation.allocations) do
		snapshots[#snapshots + 1] = { lot = part.lot, remaining = part.lot.remaining,
			remainingCost = part.lot.remainingCost }
	end
	local salesCount, outCount, entriesCount = #char.sales, #char.saleOut, #inventoryChar.entries
	local oldSaleCounter = char.nextSale
	local ok, commitError = pcall(function()
		for _, part in ipairs(allocation.allocations) do
			local lot = part.lot
			local remaining = lot.remaining - part.quantity
			local remainingCost = lot.remainingCost
			if part.cost ~= nil then remainingCost = remainingCost - part.cost end
			if remaining < 0 or (part.cost ~= nil and remainingCost < 0) then error("negative_lot") end
			lot.remaining = remaining
			lot.remainingCost = remainingCost
		end
		if failAfter == "lots" then error("injected_write_failure") end
		char.nextSale = oldSaleCounter + 1
		sale.id = char.nextSale
		sale.recordedAt = Now()
		char.sales[salesCount + 1] = sale
		if failAfter == "sale" then error("injected_write_failure") end
		local out = { saleID = sale.id, operationID = sale.operationID, itemID = sale.itemID,
			quantity = allocation.quantity, unknownQuantity = unknownQuantity, knownCOGS = sale.knownCOGS,
			totalCOGS = sale.totalCOGS, time = sale.time, ah = sale.ah, allocations = allocations }
		char.saleOut[outCount + 1] = out
		if failAfter == "saleOut" then error("injected_write_failure") end
		inventoryChar.nextEntry = oldEntry + 1
		local entry = Copy(out)
		entry.id = inventoryChar.nextEntry
		entry.type = "sale_out"
		entry.source = sale.source
		entry.dedupeKey = dedupeKey
		entry.evidence = { fifo = true, saleID = sale.id, operationID = sale.operationID }
		inventoryChar.entries[entriesCount + 1] = entry
		if failAfter == "entry" then error("injected_write_failure") end
		char.imported[dedupeKey] = sale.id
	end)
	if not ok then
		for _, snapshot in ipairs(snapshots) do
			snapshot.lot.remaining = snapshot.remaining
			snapshot.lot.remainingCost = snapshot.remainingCost
		end
		char.sales[salesCount + 1] = nil
		local originalSaleOut = char.saleOut[outCount + 1]
		if originalSaleOut ~= nil then char.saleOut[outCount + 1] = nil end
		inventoryChar.entries[entriesCount + 1] = nil
		char.nextSale, inventoryChar.nextEntry = oldSaleCounter, oldEntry
		char.imported[dedupeKey] = nil
		return { ok = false, reason = "write_failed", error = tostring(commitError) }
	end
	return { ok = true, sale = sale, saleOut = char.saleOut[outCount + 1] }
end

function ns.RecordManualSale(input)
	input = Copy(input)
	input.source = "manual"
	input.time = nil -- 手工成交以本次显式点击的客户端时间为准。
	return Business.CommitSale(ns.GetBusinessChar(), ns.GetInventoryChar(), input)
end

-- ============================ Journalator 卖家显式导入 ============================
-- seller 纯金币邮件没有 itemLink；只有本地元数据中唯一匹配的名称才可解析为 itemID。
local sellerNameItems, sellerNameIndex
local function SellerNameIndex()
	local data = rawget(_G, "WuxianCraftData")
	local items = type(data) == "table" and type(data.items) == "table" and data.items or nil
	if not items then
		sellerNameItems, sellerNameIndex = nil, nil
		return {}
	end
	if not sellerNameIndex or not rawequal(sellerNameItems, items) then
		local index = {}
		for id, item in pairs(items) do
			local parsed = Inventory.ParseItemID(id)
			local name = type(item) == "table" and type(item.name) == "string" and Trim(item.name) or nil
			if parsed and name and name ~= "" then
				local normalized = NormalizeName(name)
				local match = index[normalized]
				if not match then index[normalized] = { itemID = parsed }
				elseif match.itemID ~= parsed then match.ambiguous = true end
			end
		end
		-- 仅缓存运行时只读索引；物品表引用改变时重建，不写数据文件或 SavedVariables。
		sellerNameItems, sellerNameIndex = items, index
	end
	return sellerNameIndex
end

local function ResolveSellerItemID(invoice)
	local itemID
	if type(invoice.itemLink) == "string" then
		itemID = Inventory.ParseItemID(invoice.itemLink)
		if itemID then return itemID, "item_link" end
	end
	if invoice.itemID ~= nil then
		itemID = Inventory.ParseItemID(invoice.itemID)
		if itemID then return itemID, "item_id" end
	end
	local itemName = type(invoice.itemName) == "string" and Trim(invoice.itemName) or nil
	if not itemName or itemName == "" then return nil, "unresolved_item_name" end
	local match = SellerNameIndex()[NormalizeName(itemName)]
	if not match then return nil, "unresolved_item_name" end
	if match.ambiguous then return nil, "ambiguous_item_name" end
	return match.itemID, "unique_name"
end

local function SortedCandidates(candidates)
	local out = {}
	for _, candidate in ipairs(type(candidates) == "table" and candidates or {}) do out[#out + 1] = candidate end
	table.sort(out, function(a, b)
		local at, bt = Finite(a.time) or 0, Finite(b.time) or 0
		if at == bt then return tostring(a.dedupeKey) < tostring(b.dedupeKey) end
		return at < bt
	end)
	return out
end

local function SalePart(sale)
	if type(sale) ~= "table" then return nil end
	local itemID = Inventory.ParseItemID(sale.itemID)
	local quantity = Inventory.ParseQuantity(sale.quantity)
	local net = Copper(sale.net, true)
	local at = Finite(sale.time)
	if not itemID or not quantity or not net or not at or not Integer(at) or at <= 0 then return nil end
	return itemID, quantity, net, at
end

local function NearCandidateNet(net, quantity, candidateNet, candidateQuantity)
	local expected = candidateNet * quantity / candidateQuantity
	return math.abs(net - expected) <= quantity * CROSS_SOURCE_NET_TOLERANCE_PER_ITEM + 1e-7
end

local function MatchTSMCandidates(candidates, sales)
	local duplicates, used = { count = 0 }, {}
	local existing = {}
	for index, sale in ipairs(type(sales) == "table" and sales or {}) do
		local itemID, quantity, net, at = SalePart(sale)
		if itemID and sale.source ~= "tsm" then
			existing[#existing + 1] = { index = index, itemID = itemID, quantity = quantity, net = net, time = at }
		end
	end
	table.sort(existing, function(a, b)
		if a.time == b.time then return a.index < b.index end
		return a.time < b.time
	end)
	for _, candidate in ipairs(SortedCandidates(candidates)) do
		local itemID, targetQuantity, targetNet, at = SalePart(candidate)
		if itemID then
			local states = { [0] = { net = 0, parts = {} } }
			for _, sale in ipairs(existing) do
				if not used[sale.index] and sale.itemID == itemID and sale.quantity <= targetQuantity
					and math.abs(sale.time - at) <= CROSS_SOURCE_TIME_WINDOW then
					local previous = states
					local nextStates = {}
					for quantity, state in pairs(previous) do nextStates[quantity] = state end
					for quantity, state in pairs(previous) do
						local combinedQuantity = quantity + sale.quantity
						if combinedQuantity <= targetQuantity then
							local combinedNet = state.net + sale.net
							local old = nextStates[combinedQuantity]
							local score = math.abs(combinedNet - targetNet * combinedQuantity / targetQuantity)
							local oldScore = old and math.abs(old.net - targetNet * combinedQuantity / targetQuantity) or nil
							if not old or score < oldScore then
								local parts = {}
								for _, index in ipairs(state.parts) do parts[#parts + 1] = index end
								parts[#parts + 1] = sale.index
								nextStates[combinedQuantity] = { net = combinedNet, parts = parts }
							end
						end
					end
					states = nextStates
				end
			end
			local matched = states[targetQuantity]
			if matched and math.abs(matched.net - targetNet)
				<= targetQuantity * CROSS_SOURCE_NET_TOLERANCE_PER_ITEM + 1e-7 then
				duplicates[candidate.dedupeKey] = true
				duplicates.count = duplicates.count + 1
				for _, index in ipairs(matched.parts) do used[index] = true end
			end
		end
	end
	return duplicates
end

local function MatchJournalatorCandidates(candidates, sales)
	local duplicates, aggregates = { count = 0 }, {}
	for _, sale in ipairs(type(sales) == "table" and sales or {}) do
		local itemID, quantity, net, at = SalePart(sale)
		if itemID and sale.source == "tsm" then
			aggregates[#aggregates + 1] = { sale = sale, itemID = itemID, quantity = quantity,
				net = net, time = at, usedQuantity = 0 }
		end
	end
	for _, candidate in ipairs(SortedCandidates(candidates)) do
		local itemID, quantity, net, at = SalePart(candidate)
		local best, bestDelta
		if itemID then
			for _, aggregate in ipairs(aggregates) do
				local delta = math.abs(aggregate.time - at)
				if aggregate.itemID == itemID and delta <= CROSS_SOURCE_TIME_WINDOW
					and aggregate.usedQuantity + quantity <= aggregate.quantity
					and NearCandidateNet(net, quantity, aggregate.net, aggregate.quantity) then
					if not best or delta < bestDelta or (delta == bestDelta
						and tostring(aggregate.sale.id) < tostring(best.sale.id)) then
						best, bestDelta = aggregate, delta
					end
				end
			end
		end
		if best then
			best.usedQuantity = best.usedQuantity + quantity
			duplicates[candidate.dedupeKey] = true
			duplicates.count = duplicates.count + 1
		end
	end
	return duplicates
end

-- 两个方向都只读既有流水并返回本次候选的去重集合，绝不改写已入账成交。
function Business.CrossSourceDuplicates(candidates, sales, incomingSource)
	if incomingSource == "tsm" then return MatchTSMCandidates(candidates, sales) end
	return MatchJournalatorCandidates(candidates, sales)
end

function Business.MapSellerInvoices(invoices, existing, context)
	context = type(context) == "table" and context or {}
	existing = type(existing) == "table" and existing or {}
	local out = { candidates = {}, duplicates = 0, skipped = {}, ignored = 0, total = 0 }
	local seen = {}
	for index, invoice in ipairs(type(invoices) == "table" and invoices or {}) do
		out.total = out.total + 1
		if type(invoice) ~= "table" or invoice.invoiceType ~= "seller" then
			out.ignored = out.ignored + 1
		else
			local source = type(invoice.source) == "table" and invoice.source or {}
			local character = type(source.character) == "string" and Trim(source.character) or nil
			local realm = type(source.realm) == "string" and Trim(source.realm) or nil
			local itemID, itemIDSource = ResolveSellerItemID(invoice)
			local quantity = Inventory.ParseQuantity(invoice.count)
			local gross = Copper(invoice.value, true)
			local fee = invoice.consignment ~= nil and Copper(invoice.consignment, false) or nil
			local at = Finite(invoice.time)
			local actualAH = FactionAH(source.faction)
			local why
			if not itemID then why = itemIDSource or "unresolved_item_name"
			elseif not quantity then why = "invalid_count"
			elseif not gross then why = "invalid_value"
			elseif invoice.consignment == nil then why = "missing_consignment"
			elseif not fee or fee > gross then why = "invalid_consignment"
			elseif not at or not Integer(at) or at <= 0 then why = "invalid_time"
			elseif not character or character == "" then why = "missing_character"
			elseif not realm or realm == "" then why = "missing_realm"
			elseif not context.character or NormalizeName(character) ~= NormalizeName(context.character) then why = "other_character"
			elseif not context.realm or NormalizeName(realm) ~= NormalizeName(context.realm) then why = "other_realm"
			elseif not actualAH then why = "ah_unverifiable"
			end
			if why then
				out.skipped[#out.skipped + 1] = { index = index, reason = why, itemID = itemID,
					itemName = type(invoice.itemName) == "string" and invoice.itemName or nil }
			else
				local deposit = invoice.deposit ~= nil and Copper(invoice.deposit, false) or nil
				local key = table.concat({ "journalator", character, realm, tostring(at), tostring(itemID),
					tostring(quantity), tostring(gross), tostring(fee),
					invoice.deposit ~= nil and tostring(deposit) or "unknown" }, ":")
				local candidate = { operationID = key, dedupeKey = key, itemID = itemID, quantity = quantity,
					gross = gross, fee = fee, net = gross - fee, feeSource = "journalator_consignment", ah = actualAH,
					source = "journalator", time = at, timeSource = "mail_processed", deposit = deposit,
					note = "Journalator 卖家邮件；押金未计入",
					evidence = { type = "journalator_seller_invoice", itemIDSource = itemIDSource } }
				if existing[key] or seen[key] then out.duplicates = out.duplicates + 1
				else seen[key] = true; out.candidates[#out.candidates + 1] = candidate end
			end
		end
	end
	return out
end

local function ReadSellerInvoices()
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

function ns.ImportJournalatorSales(trigger)
	local invoices, source = ReadSellerInvoices()
	if not invoices then return { ok = false, reason = source, added = 0, duplicates = 0, skipped = 0, crossSourceDuplicates = 0 } end
	if #invoices == 0 then return { ok = false, reason = "no_records", added = 0, duplicates = 0, skipped = 0, crossSourceDuplicates = 0 } end
	local char = ns.GetBusinessChar()
	local identity = char.identity
	local journalator = rawget(_G, "Journalator")
	local current = journalator.State and journalator.State.Source or nil
	local context = { character = identity.character, realm = identity.realm }
	if type(current) == "table" and type(current.realm) == "string" and Trim(current.realm) ~= "" then
		context.realm = Trim(current.realm)
	end
	local mapped = Business.MapSellerInvoices(invoices, char.imported, context)
	local cross = Business.CrossSourceDuplicates(mapped.candidates, char.sales, "journalator")
	local added, failed = 0, 0
	for _, candidate in ipairs(mapped.candidates) do
		if cross[candidate.dedupeKey] then
			mapped.duplicates = mapped.duplicates + 1
		else
			candidate.evidence.trigger = trigger or "manual_button"
			local result = Business.CommitSale(char, ns.GetInventoryChar(), candidate)
			if result.ok then added = added + 1
			else
				failed = failed + 1
				mapped.skipped[#mapped.skipped + 1] = { reason = result.reason, itemID = candidate.itemID }
			end
		end
	end
	return { ok = true, source = source, scanned = mapped.total, added = added,
		duplicates = mapped.duplicates, crossSourceDuplicates = cross.count,
		ignored = mapped.ignored, skipped = #mapped.skipped,
		failed = failed, skippedReasons = mapped.skipped }
end

-- ============================ TSM Auction 只读同步 ============================
local TSM_COLUMNS = { "itemString", "stackSize", "quantity", "price", "otherPlayer", "player", "time", "source" }
local TSM_HEADER = table.concat(TSM_COLUMNS, ",")

local function SplitCSVLine(line)
	local fields, position = {}, 1
	while true do
		local nextPosition = line:find(",", position, true)
		if not nextPosition then
			fields[#fields + 1] = line:sub(position)
			break
		end
		fields[#fields + 1] = line:sub(position, nextPosition - 1)
		position = nextPosition + 1
	end
	return fields
end

function Business.ParseTSMCSV(csv)
	if type(csv) ~= "string" then return nil, "invalid_csv" end
	local out = { records = {}, skipped = {}, total = 0, ignored = 0 }
	local normalized = csv:gsub("\r\n", "\n"):gsub("\r", "\n")
	for line in (normalized .. "\n"):gmatch("(.-)\n") do
		if Trim(line) ~= "" then
			local fields = SplitCSVLine(line)
			local record = {}
			for index, column in ipairs(TSM_COLUMNS) do record[column] = fields[index] end
			if table.concat(fields, ",") == TSM_HEADER then
				-- 表头是格式证据，不是交易记录。
			elseif #fields ~= #TSM_COLUMNS then
				out.total = out.total + 1
				out.skipped[#out.skipped + 1] = { line = out.total, reason = "invalid_columns" }
			else
				out.total = out.total + 1
				record.line = out.total
				out.records[#out.records + 1] = record
			end
		end
	end
	return out
end

local function CSVPositiveInteger(value, maximum)
	local text = Trim(value)
	if not text:match("^%d+$") then return nil end
	local number = Finite(text)
	return number and Integer(number) and number > 0 and number <= maximum and number or nil
end

function Business.MapTSMSales(csv, existing, context)
	context = type(context) == "table" and context or {}
	existing = type(existing) == "table" and existing or {}
	local parsed, reason = Business.ParseTSMCSV(csv)
	local out = { candidates = {}, duplicates = 0, crossSourceDuplicates = 0, skipped = {}, ignored = 0,
		total = 0, reason = reason }
	if not parsed then return out end
	out.total, out.ignored = parsed.total, parsed.ignored
	for _, skipped in ipairs(parsed.skipped) do out.skipped[#out.skipped + 1] = skipped end
	local seen = {}
	for _, record in ipairs(parsed.records) do
		local itemString = Trim(record.itemString)
		local source = Trim(record.source)
		local player = Trim(record.player)
		local otherPlayer = Trim(record.otherPlayer)
		local idText = itemString:match("^i:(%d+):") or itemString:match("^i:(%d+)$")
		local itemID = idText and Inventory.ParseItemID(idText) or nil
		local stackSize = CSVPositiveInteger(record.stackSize, 1e12)
		local quantity = CSVPositiveInteger(record.quantity, 1e12)
		local price = CSVPositiveInteger(record.price, MAX_MONEY)
		local at = CSVPositiveInteger(record.time, MAX_MONEY)
		local ah = FactionAH(context.ah)
		local feeRate = ConfiguredFeeRate(context.feeRate)
		local why
		if source ~= "Auction" then why = "non_auction"
		elseif not context.character or player == "" or NormalizeName(player) ~= NormalizeName(context.character) then why = "other_character"
		elseif not itemID then why = "invalid_item"
		elseif not stackSize then why = "invalid_stack_size"
		elseif not quantity then why = "invalid_quantity"
		elseif not price then why = "invalid_price"
		elseif not at then why = "invalid_time"
		elseif not ah then why = "ah_unverifiable"
		elseif not feeRate then why = "invalid_fee_rate"
		else
			local net = price * quantity
			local gross, fee, exact = Business.InferTSMGross(net, feeRate)
			if not Finite(net) or not Integer(net) or net <= 0 or net > MAX_MONEY or not gross then
				why = "invalid_net"
			else
				local key = table.concat({ "tsm", Trim(context.character), Trim(context.realm), tostring(at),
					tostring(itemID), tostring(quantity), tostring(price), tostring(stackSize),
					otherPlayer ~= "" and otherPlayer or "unknown" }, ":")
				if #key > 128 then
					why = "invalid_import_key"
				elseif existing[key] or seen[key] then
					out.duplicates = out.duplicates + 1
				else
					seen[key] = true
					out.candidates[#out.candidates + 1] = {
						operationID = key, dedupeKey = key, itemID = itemID, quantity = quantity,
						gross = gross, fee = fee, net = net, feeRate = feeRate,
						feeSource = "tsm_inferred", feeEstimated = true, tsmUnitNet = price,
						ah = ah, ahSource = "character_faction", ahInferred = true,
						source = "tsm", time = at, timeSource = "tsm_transaction",
						note = "TSM Auction；手续费按费率反解，押金/上架费未计；AH按角色阵营推断",
						evidence = { type = "tsm_csv_sale", itemString = itemString, stackSize = stackSize,
							otherPlayer = otherPlayer ~= "" and otherPlayer or nil, source = source,
							realm = Trim(context.realm), feeRate = feeRate, feeFormulaExact = exact },
					}
				end
			end
		end
		if why then
			if why == "non_auction" then out.ignored = out.ignored + 1 end
			out.skipped[#out.skipped + 1] = { line = record.line, reason = why, itemID = itemID }
		end
	end
	return out
end

local function SafeRealm(fn)
	if type(fn) ~= "function" then return nil end
	local ok, value = pcall(fn)
	return ok and type(value) == "string" and Trim(value) ~= "" and Trim(value) or nil
end

-- 《无限》TSM 以公开 GameRules 生成 SavedVariables realm 域；API/枚举缺失或异常时不猜测。
local function TSMGameRulesRealm()
	local gameRules = rawget(_G, "C_GameRules")
	local enum = rawget(_G, "Enum")
	local rules = type(enum) == "table" and enum.GameRule or nil
	if type(gameRules) ~= "table" or type(gameRules.IsGameRuleActive) ~= "function" or type(rules) ~= "table"
		or rules.HardcoreRuleset == nil or rules.RPRuleset == nil or rules.PvPRuleset == nil then return nil end
	local okHardcore, hardcore = pcall(gameRules.IsGameRuleActive, rules.HardcoreRuleset)
	local okRoleplay, roleplay = pcall(gameRules.IsGameRuleActive, rules.RPRuleset)
	local okPvP, pvp = pcall(gameRules.IsGameRuleActive, rules.PvPRuleset)
	if not okHardcore or not okRoleplay or not okPvP or type(hardcore) ~= "boolean"
		or type(roleplay) ~= "boolean" or type(pvp) ~= "boolean" then return nil end
	if hardcore then return "Hardcore" end
	if roleplay and pvp then return "Roleplay PvP" end
	if roleplay then return "Roleplay" end
	if pvp then return "PvP" end
	return "Normal"
end

local function TSMRealmCandidates()
	local out, seen = {}, {}
	local function add(realm)
		if type(realm) ~= "string" then return end
		realm = Trim(realm)
		local normalized = realm:lower():gsub("[_%s]+", "-")
		if realm == "" or normalized == "unknown" or normalized == "unknown-realm" or seen[realm] then return end
		seen[realm] = true
		out[#out + 1] = realm
	end
	local inventoryChar = ns.PeekInventoryChar and ns.PeekInventoryChar() or nil
	if type(inventoryChar) == "table" and type(inventoryChar.identity) == "table" then
		add(inventoryChar.identity.realm)
	end
	add(SafeRealm(rawget(_G, "GetRealmName")))
	add(SafeRealm(rawget(_G, "GetNormalizedRealmName")))
	add(TSMGameRulesRealm())
	local journalator = rawget(_G, "Journalator")
	local current = journalator and journalator.State and journalator.State.Source or nil
	add(type(current) == "table" and current.realm or nil)
	return out
end

local function ReadTSMCSV()
	local db = rawget(_G, "TradeSkillMasterDB")
	if type(db) ~= "table" then return nil, "not_loaded" end
	local realms = TSMRealmCandidates()
	if #realms == 0 then return nil, "realm_unverifiable" end
	for _, realm in ipairs(realms) do
		local csv = db["r@" .. realm .. "@internalData@csvSales"]
		if csv ~= nil then
			if type(csv) ~= "string" then return nil, "invalid_csv" end
			return csv, realm
		end
	end
	return nil, "no_records"
end

local function CharacterFactionAH()
	local factionGroup = rawget(_G, "UnitFactionGroup")
	if type(factionGroup) ~= "function" then return nil end
	local ok, faction = pcall(factionGroup, "player")
	return ok and FactionAH(faction) or nil
end

function ns.ImportTSMSales(trigger)
	local csv, reason = ReadTSMCSV()
	if not csv then
		return { ok = false, reason = reason, scanned = 0, added = 0, duplicates = 0,
			crossSourceDuplicates = 0, ignored = 0, skipped = 0, failed = 0 }
	end
	local peek = ns.PeekInventoryChar and ns.PeekInventoryChar() or nil
	local identity = type(peek) == "table" and type(peek.identity) == "table" and peek.identity or nil
	if not identity or type(identity.character) ~= "string" or identity.character == ""
		or identity.character == "unknown-character" then
		return { ok = false, reason = "character_unverifiable", scanned = 0, added = 0, duplicates = 0,
			crossSourceDuplicates = 0, ignored = 0, skipped = 0, failed = 0 }
	end
	local char = ns.GetBusinessChar()
	local context = { character = identity.character, realm = reason, ah = CharacterFactionAH() }
	local mapped = Business.MapTSMSales(csv, char.imported, context)
	local cross = Business.CrossSourceDuplicates(mapped.candidates, char.sales, "tsm")
	local added, failed = 0, 0
	for _, candidate in ipairs(mapped.candidates) do
		if cross[candidate.dedupeKey] then
			mapped.duplicates = mapped.duplicates + 1
		else
			candidate.evidence.trigger = trigger or "manual_button"
			local result = Business.CommitSale(char, ns.GetInventoryChar(), candidate)
			if result.ok then added = added + 1
			else
				failed = failed + 1
				mapped.skipped[#mapped.skipped + 1] = { reason = result.reason, itemID = candidate.itemID }
			end
		end
	end
	return { ok = true, source = "csvSales", realm = reason, scanned = mapped.total, added = added,
		duplicates = mapped.duplicates, crossSourceDuplicates = cross.count,
		ignored = mapped.ignored, skipped = #mapped.skipped, failed = failed,
		skippedReasons = mapped.skipped }
end

local FormatLocalDate

-- 自动同步固定先 Journalator 后 TSM；二者都只读，失败只计数，不回滚或改写另一来源。
function ns.SyncAutomaticSales(trigger)
	trigger = trigger or "event"
	local journalator = ns.ImportJournalatorSales(trigger)
	local tsm = ns.ImportTSMSales(trigger)
	local at = Now()
	local result = { ok = true, trigger = trigger, at = at, journalator = journalator, tsm = tsm,
		added = (journalator.added or 0) + (tsm.added or 0),
		duplicates = (journalator.duplicates or 0) + (tsm.duplicates or 0),
		skipped = (journalator.skipped or 0) + (tsm.skipped or 0),
		failed = (journalator.failed or 0) + (tsm.failed or 0) }
	result.success = journalator.ok ~= false and tsm.ok ~= false
	result.ok = true
	result.source = "Journalator+TSM"
	local okStamp, stamp = false, nil
	if at then okStamp, stamp = FormatLocalDate("%m-%d %H:%M", at) end
	if not okStamp or not stamp then stamp = "时间未知" end
	local resultText = result.success and "成功" or "部分失败"
	local text = ("自动同步：Journalator +%d · TSM +%d · 重复 %d · 跳过 %d%s · %s · 来源 %s · 时间 %s"):format(
		journalator.added or 0, tsm.added or 0, result.duplicates, result.skipped,
		result.failed > 0 and (" · 失败 " .. tostring(result.failed)) or "",
		resultText, result.source, stamp)
	result.text = text
	ns.businessAutoSync = result
	ns.businessAutoSyncText = text
	ns.businessStatus = text
	if type(ns.SetBusinessStatus) == "function" then
		ns.SetBusinessStatus(text, result.added > 0 and { 0.3, 0.95, 0.45 } or nil)
	end
	local window = ns.window
	if window and type(window.IsShown) == "function" and window:IsShown()
		and type(ns.ScheduleRender) == "function" then
		ns.ScheduleRender(0.2)
	end
	return result
end

-- ============================ 只读实现利润与库存反馈 ============================
FormatLocalDate = function(fmt, at)
	local fn = rawget(_G, "date")
	if type(fn) == "function" then
		local ok, value = pcall(fn, fmt, at)
		if ok and value ~= nil then return true, value end
	end
	return false, nil
end

local function DayStart(at)
	local ok, parts = FormatLocalDate("*t", at)
	if not ok or type(parts) ~= "table" then return nil end
	local fields = { year = parts.year, month = parts.month, day = parts.day, hour = 0, min = 0, sec = 0 }
	local start
	if type(rawget(_G, "time")) == "function" then
		local okStart, value = pcall(time, fields)
		value = okStart and Finite(value) or nil
		local skewed = value ~= nil and at ~= nil and (value > at
			or (value == at and ((parts.hour or 0) ~= 0 or (parts.min or 0) ~= 0 or (parts.sec or 0) ~= 0)))
		if value ~= nil and not skewed then start = value end
	end
	return Finite(start) or nil
end

local function EmptySummary()
	return { count = 0, quantity = 0, gross = 0, fee = 0, net = 0, knownCOGS = 0,
		unknownQuantity = 0, knownProfit = 0, profit = 0, marginPct = 0, costComplete = true }
end

local function Accumulate(summary, sale)
	local quantity = Finite(sale.quantity) or 0
	local known = Finite(sale.knownCOGS)
	local unknown = Finite(sale.unknownQuantity)
	local gross, fee, net = Finite(sale.gross), Finite(sale.fee), Finite(sale.net)
	if not known or not unknown or not gross or not fee or not net then return end
	summary.count = summary.count + 1
	summary.quantity = summary.quantity + quantity
	summary.gross, summary.fee, summary.net = summary.gross + gross, summary.fee + fee, summary.net + net
	summary.knownCOGS, summary.unknownQuantity = summary.knownCOGS + known, summary.unknownQuantity + unknown
	summary.knownProfit = summary.net - summary.knownCOGS
	if summary.unknownQuantity > 0 then
		summary.costComplete, summary.profit, summary.marginPct = false, nil, nil
	else
		summary.profit = summary.knownProfit
		summary.marginPct = summary.net > 0 and (summary.profit / summary.net * 100) or nil
	end
end

-- 口径统一（0.25.0）：today=本地自然日；week=含今日的近7个自然日（与 CalendarReport 相同窗口）；all=截至 now+1天。
function Business.SummarizeSales(sales, period, now)
	now = now or Now()
	local summary = EmptySummary()
	if period ~= "all" and not now then summary.profit, summary.marginPct = nil, nil; return summary end
	local day = period ~= "all" and DayStart(now) or nil
	local start, finish
	if period == "today" then
		start, finish = day, day and (day + 86400)
	elseif period == "week" then
		start, finish = day and (day - 6 * 86400), day and (day + 86400)
	end
	if period ~= "all" and not start then summary.profit, summary.marginPct = nil, nil; return summary end
	for _, sale in ipairs(type(sales) == "table" and sales or {}) do
		local at = Finite(sale.time)
		local inRange
		if period == "all" then
			inRange = at and at <= now + 86400
		else
			inRange = at and at >= start and at < finish
		end
		if inRange then Accumulate(summary, sale) end
	end
	if summary.count == 0 then summary.profit, summary.marginPct = nil, nil end
	return summary
end

function Business.SKUReport(sales)
	local byItem, out = {}, {}
	for _, sale in ipairs(type(sales) == "table" and sales or {}) do
		local id = Inventory.ParseItemID(sale.itemID)
		if id then
			if not byItem[id] then
				byItem[id] = EmptySummary()
				byItem[id].itemID = id
				byItem[id].name = ns.GetInventoryItem(id).name
				out[#out + 1] = byItem[id]
			end
			Accumulate(byItem[id], sale)
		end
	end
	for _, row in ipairs(out) do
		row.avgGross = row.quantity > 0 and row.gross / row.quantity or nil
		row.costCoveragePct = row.quantity > 0 and ((row.quantity - row.unknownQuantity) / row.quantity * 100) or nil
	end
	table.sort(out, function(a, b)
		if a.net == b.net then return a.itemID < b.itemID end
		return a.net > b.net
	end)
	return out
end

-- 近 N 个自然日按本地区日界线分桶；与 report.week 的滚动窗口并存且不互相改写。
function Business.CalendarReport(sales, now, dayCount)
	dayCount = math.max(1, math.floor(tonumber(dayCount) or 7))
	local start = now and DayStart(now) or nil
	local out = { start = start, days = {}, week = EmptySummary(), previousWeek = EmptySummary(), dayCount = dayCount }
	for index = 1, dayCount do
		local at = start and (start + (index - dayCount) * 86400) or nil
		local ok, label = false, nil
		if at then ok, label = FormatLocalDate("%m-%d", at) end
		local day = EmptySummary()
		day.start, day.label, day.today, day.profit, day.marginPct = at, ok and label or "—", at == start, nil, nil
		out.days[index] = day
	end
	if not start then
		out.week.profit, out.week.marginPct, out.previousWeek.profit, out.previousWeek.marginPct = nil, nil, nil, nil
		return out
	end
	local function Fill(summary, sale)
		Accumulate(summary, sale)
		if summary.count > 0 then summary.profit = summary.costComplete and summary.knownProfit or nil end
	end
	for _, sale in ipairs(type(sales) == "table" and sales or {}) do
		local at = Finite(sale.time)
		if at then
			local firstStart = start - (dayCount - 1) * 86400
			local offset = math.floor((at - firstStart) / 86400) + 1
			if at >= firstStart and at < start + 86400 then
				local day = out.days[offset]
				Fill(day, sale)
				Fill(out.week, sale)
			elseif at >= firstStart - dayCount * 86400 and at < firstStart then
				Fill(out.previousWeek, sale)
			end
		end
	end
	for _, summary in ipairs({ out.week, out.previousWeek }) do
		if summary.count == 0 then summary.profit, summary.marginPct = nil, nil end
	end
	return out
end

-- ============================ 制作成本与历次记录（只读纯派生） ============================
local function ProductionMoney(value)
	value = Finite(value)
	if value == nil then return "—" end
	return ns.MoneyStr and ns.MoneyStr(value) or tostring(value)
end

local function ProductionStamp(value)
	value = Finite(value)
	if not value then return "—" end
	local ok, text = FormatLocalDate("%m-%d %H:%M", value)
	return ok and text or "—"
end

local function ProductionDayLabel(value)
	local ok, text = FormatLocalDate("%m-%d", value)
	return ok and text or "—"
end

local function ProductionTrendText(direction, pct)
	if pct == nil then return "—" end
	local arrow = direction == "down" and "↓" or direction == "up" and "↑" or "→"
	return ("%s%.1f%%"):format(arrow, math.abs(pct))
end

function Business.ProductionWindows(now)
	now = Finite(now) or Now()
	local todayStart = now and DayStart(now) or nil
	local out = { now = now, todayStart = todayStart }
	if todayStart then
		out.recentStart, out.recentEnd = todayStart - 6 * 86400, todayStart + 86400
		out.previousStart, out.previousEnd = todayStart - 13 * 86400, todayStart - 6 * 86400
	end
	return out
end

local function ProductionPeriod()
	return { count = 0, quantity = 0, knownCost = 0, complete = 0, incomplete = 0 }
end

local function ProductionFillPeriod(period, run)
	period.count = period.count + 1
	period.quantity = period.quantity + run.quantity
	period.knownCost = period.knownCost + run.knownCost
	if run.costComplete then period.complete = period.complete + 1
	else period.incomplete = period.incomplete + 1 end
end

function Business.ProductionMetric(report)
	report = type(report) == "table" and report or {}
	local out = { total = ProductionPeriod(), recent = ProductionPeriod(), previous = ProductionPeriod(),
		instock = { count = 0, quantity = 0, knownCost = 0, unknownCount = 0 },
		knownCost = 0, remainingCost = 0, incomplete = 0, latestTime = nil, counts = {} }
	local windows = Business.ProductionWindows(report.generatedAt)
	for _, run in ipairs(type(report.runs) == "table" and report.runs or {}) do
		ProductionFillPeriod(out.total, run)
		out.knownCost = out.knownCost + run.knownCost
		if not out.latestTime or run.time > out.latestTime then out.latestTime = run.time end
		if windows.recentStart and run.time >= windows.recentStart and run.time < windows.recentEnd then
			ProductionFillPeriod(out.recent, run)
		elseif windows.previousStart and run.time >= windows.previousStart and run.time < windows.previousEnd then
			ProductionFillPeriod(out.previous, run)
		end
		if run.remaining > 0 then
			out.instock.count = out.instock.count + 1
			out.instock.quantity = out.instock.quantity + run.remaining
			if run.remainingCost ~= nil then out.instock.knownCost = out.instock.knownCost + run.remainingCost
			else out.instock.unknownCount = out.instock.unknownCount + 1 end
		end
	end
	out.incomplete, out.remainingCost = out.total.incomplete, out.instock.knownCost
	out.completeRatePct = out.total.count > 0 and out.total.complete / out.total.count * 100 or nil
	out.counts = { all = out.total.count, recent = out.recent.count,
		incomplete = out.total.incomplete, instock = out.instock.count }
	return out
end

function Business.ProductionDaily(report, now)
	report = type(report) == "table" and report or {}
	local windows = Business.ProductionWindows(now or report.generatedAt)
	local out = { days = {}, knownCost = 0, average = 0, highest = 0, complete = 0, incomplete = 0 }
	if not windows.recentStart then return out end
	for index = 1, 7 do
		local start = windows.recentStart + (index - 1) * 86400
		out.days[index] = { start = start, label = ProductionDayLabel(start), today = start == windows.todayStart,
			count = 0, quantity = 0, knownCost = 0, complete = 0, incomplete = 0, costComplete = true }
	end
	for _, run in ipairs(type(report.runs) == "table" and report.runs or {}) do
		local at = run.time
		if at >= windows.recentStart and at < windows.recentEnd then
			local index = math.floor((at - windows.recentStart) / 86400) + 1
			local day = out.days[index]
			if day then
				day.count, day.quantity = day.count + 1, day.quantity + run.quantity
				day.knownCost = day.knownCost + run.knownCost
				if run.costComplete then day.complete = day.complete + 1
				else day.incomplete, day.costComplete = day.incomplete + 1, false end
			end
		end
	end
	for _, day in ipairs(out.days) do
		out.knownCost = out.knownCost + day.knownCost
		out.complete, out.incomplete = out.complete + day.complete, out.incomplete + day.incomplete
		out.highest = math.max(out.highest, day.knownCost)
	end
	out.average = out.knownCost / 7
	out.week = { count = out.complete + out.incomplete, knownCost = out.knownCost,
		complete = out.complete, incomplete = out.incomplete, costComplete = out.incomplete == 0 }
	return out
end

local function ProductionSortedMaterials(rows)
	table.sort(rows, function(a, b)
		if a.knownCost == b.knownCost then return (a.itemID or 0) < (b.itemID or 0) end
		return a.knownCost > b.knownCost
	end)
	return rows
end

local function ProductionTopRows(all, total, includeZero)
	local rows = {}
	ProductionSortedMaterials(all)
	if total == 0 and not includeZero then return rows end
	for index = 1, math.min(5, #all) do
		local source = all[index]
		if includeZero or source.knownCost > 0 then
			local row = Copy(source)
			row.sharePct = total > 0 and source.knownCost / total * 100 or nil
			rows[#rows + 1] = row
		end
	end
	if #all > 5 then
		local other = { name = "其他", other = true, quantity = 0, knownCost = 0, costComplete = true }
		for index = 6, #all do
			local row = all[index]
			other.quantity, other.knownCost = other.quantity + row.quantity, other.knownCost + row.knownCost
			if row.costComplete == false then other.costComplete = false end
		end
		other.sharePct = total > 0 and other.knownCost / total * 100 or nil
		if includeZero or other.knownCost > 0 then rows[#rows + 1] = other end
	end
	return rows
end

function Business.ProductionMix(report, now)
	report = type(report) == "table" and report or {}
	local windows = Business.ProductionWindows(now or report.generatedAt)
	local byItem, all = {}, {}
	local out = { rows = {}, knownCost = 0, count = 0, completeCount = 0, incompleteCount = 0 }
	if not windows.recentStart then return out end
	for _, entry in ipairs(type(report.consumes) == "table" and report.consumes or {}) do
		local at = entry.time
		if at >= windows.recentStart and at < windows.recentEnd then
			out.count = out.count + 1
			if entry.costComplete == false then out.incompleteCount = out.incompleteCount + 1
			else out.completeCount = out.completeCount + 1 end
			out.knownCost = out.knownCost + entry.knownCost
			local row = byItem[entry.itemID]
			if not row then
				row = { itemID = entry.itemID, name = entry.name, quantity = 0, knownCost = 0, costComplete = true }
				byItem[entry.itemID], all[#all + 1] = row, row
			end
			row.quantity, row.knownCost = row.quantity + entry.quantity, row.knownCost + entry.knownCost
			if entry.costComplete == false then row.costComplete = false end
		end
	end
	out.rows = ProductionTopRows(all, out.knownCost, false)
	return out
end

function Business.ProductionTrend(report, now)
	report = type(report) == "table" and report or {}
	local windows = Business.ProductionWindows(now or report.generatedAt)
	local out = { currentUnit = nil, previousUnit = nil, pct = nil, direction = nil, tone = "net", insufficient = true }
	if not windows.recentStart then return out end
	local currentCost, currentQuantity, previousCost, previousQuantity = 0, 0, 0, 0
	for _, run in ipairs(type(report.runs) == "table" and report.runs or {}) do
		if run.costComplete and run.totalCost ~= nil then
			if run.time >= windows.recentStart and run.time < windows.recentEnd then
				currentCost, currentQuantity = currentCost + run.totalCost, currentQuantity + run.quantity
			elseif run.time >= windows.previousStart and run.time < windows.previousEnd then
				previousCost, previousQuantity = previousCost + run.totalCost, previousQuantity + run.quantity
			end
		end
	end
	out.currentUnit = currentQuantity > 0 and currentCost / currentQuantity or nil
	out.previousUnit = previousQuantity > 0 and previousCost / previousQuantity or nil
	if out.currentUnit ~= nil and out.previousUnit ~= nil and out.previousUnit > 0 then
		out.pct = (out.currentUnit - out.previousUnit) / out.previousUnit * 100
		out.direction = out.pct < 0 and "down" or out.pct > 0 and "up" or "flat"
		out.tone = out.direction == "down" and "good" or out.direction == "up" and "serious" or "net"
		out.insufficient = false
	end
	return out
end

local PRODUCTION_EMPTY = {
	all = "暂无制作记录 · 首次制作完成后自动归档",
	recent = "近7日暂无制作记录 · 可切到全部查看历次记录",
	incomplete = "暂无成本未完整批次 · 已知成本记录均已完整",
	instock = "暂无剩余在库制作批次 · 卖光/消耗光记录仍可在全部查看",
}

function Business.ProductionView(report, view)
	report, view = type(report) == "table" and report or {}, type(view) == "table" and view or {}
	local filter = PRODUCTION_EMPTY[view.filter] and view.filter or "all"
	local sort = ({ time = true, unitCost = true, totalCost = true, remaining = true })[view.sort] and view.sort or "time"
	local desc = view.desc ~= false
	local metric = Business.ProductionMetric(report)
	local windows = Business.ProductionWindows(report.generatedAt)
	local decorated = {}
	for index, run in ipairs(type(report.runs) == "table" and report.runs or {}) do
		local include = filter == "all"
			or filter == "recent" and windows.recentStart and run.time >= windows.recentStart and run.time < windows.recentEnd
			or filter == "incomplete" and not run.costComplete
			or filter == "instock" and run.remaining > 0
		if include then decorated[#decorated + 1] = { run = run, order = index } end
	end
	local function Tie(a, b)
		local ar, br = a.run, b.run
		if ar.time ~= br.time then return ar.time > br.time end
		if ar.id ~= br.id then return ar.id > br.id end
		return a.order < b.order
	end
	table.sort(decorated, function(a, b)
		local ar, br = a.run, b.run
		local av = sort == "totalCost" and ar.knownCost or ar[sort]
		local bv = sort == "totalCost" and br.knownCost or br[sort]
		if av == nil or bv == nil then
			if av ~= nil or bv ~= nil then return av ~= nil end
		elseif av ~= bv then
			if desc then return av > bv else return av < bv end
		end
		return Tie(a, b)
	end)
	local total, pageSize = #decorated, math.max(1, math.floor(Finite(view.perPage) or 7))
	local pageCount = math.max(1, math.ceil(total / pageSize))
	local page = math.max(1, math.floor(Finite(view.page) or 1))
	page = math.min(page, pageCount)
	local rows, from = {}, total > 0 and (page - 1) * pageSize + 1 or 0
	local to = math.min(total, page * pageSize)
	if total > 0 then
		for index = from, to do
			local row = Copy(decorated[index].run)
			row.run = decorated[index].run
			rows[#rows + 1] = row
		end
	end
	return { filter = filter, sort = sort, desc = desc, page = page, pageSize = pageSize,
		pageCount = pageCount, pages = pageCount, total = total, allTotal = metric.total.count,
		counts = metric.counts, rows = rows, from = from, to = to,
		emptyText = total == 0 and PRODUCTION_EMPTY[filter] or nil }
end

function Business.ProductionRowConclusion(run, previousRun)
	run = type(run) == "table" and run or {}
	if not run.costComplete then
		return { text = ("成本未完整 · 已知消耗 %s，单件成本不计"):format(ProductionMoney(run.knownCost)), tone = "warning" }
	end
	local pct = run.changePct
	if pct == nil and previousRun and run.unitCost ~= nil and previousRun.unitCost ~= nil and previousRun.unitCost > 0 then
		pct = (run.unitCost - previousRun.unitCost) / previousRun.unitCost * 100
	end
	local direction = run.changeDirection or (pct and (pct < 0 and "down" or pct > 0 and "up" or "flat") or nil)
	local text = "单件成本 " .. ProductionMoney(run.unitCost)
	if pct ~= nil then text = text .. " · 较该产物上次 " .. ProductionTrendText(direction, pct) end
	return { text = text, tone = direction == "down" and "good" or direction == "up" and "serious" or "net", pct = pct }
end

function Business.ProductionConclusion(report, now)
	report = type(report) == "table" and report or {}
	local metric = Business.ProductionMetric(report)
	if metric.total.count == 0 then
		return { title = "暂无制作记录", detail = "去选品查看配方，首次制作完成后自动归档；不生成计划、不自动制作", tone = "warning" }
	end
	if metric.recent.count == 0 then
		return { title = ("近7日无制作 · 累计 %d 次 / 已知成本 %s · 最近 %s")
			:format(metric.total.count, ProductionMoney(metric.knownCost), ProductionStamp(metric.latestTime)),
			detail = "可切到全部查看历次记录；不生成生产计划", tone = "net" }
	end
	if metric.recent.incomplete > 0 then
		return { title = ("近7日制作 %d 次 · 已知成本 %s · %d 次成本未完整")
			:format(metric.recent.count, ProductionMoney(metric.recent.knownCost), metric.recent.incomplete),
			detail = "未完整批次不计入单件趋势；先到备料核对材料成本", tone = "warning" }
	end
	local trend = Business.ProductionTrend(report, now or report.generatedAt)
	if trend.insufficient then
		return { title = ("近7日制作 %d 次 · 已知成本 %s · 单件成本趋势 —")
			:format(metric.recent.count, ProductionMoney(metric.recent.knownCost)),
			detail = "完整批次不足，无法比较单件成本", tone = "net" }
	end
	local mix = Business.ProductionMix(report, now or report.generatedAt)
	local top = mix.rows[1]
	local driver = top and ("原料成本最多 %s（%s）"):format(top.name, top.sharePct and ("%.1f%%"):format(top.sharePct) or "—")
		or "近7日暂无已知原料成本"
	return { title = ("近7日制作 %d 次 · 已知成本 %s · 单件成本较前7日 %s")
		:format(metric.recent.count, ProductionMoney(metric.recent.knownCost), ProductionTrendText(trend.direction, trend.pct)),
		detail = ("%s · 在库制作成本 %s"):format(driver, ProductionMoney(metric.instock.knownCost)), tone = trend.tone }
end

function Business.ProductionKPIs(report, now)
	report = type(report) == "table" and report or {}
	local metric = Business.ProductionMetric(report)
	local trend = Business.ProductionTrend(report, now or report.generatedAt)
	local firstValue = metric.total.count == 0 and "—" or ("%d 次 · %d 件"):format(metric.recent.count, metric.recent.quantity)
	local firstSub = metric.total.count == 0 and "暂无记录"
		or ("累计%d次 · %s"):format(metric.total.count, ProductionStamp(metric.latestTime))
	return {
		{ value = firstValue, sub = firstSub, tone = "net" },
		{ value = ProductionMoney(metric.recent.knownCost),
			sub = ("完整%d/未完整%d · 未知不按0"):format(metric.recent.complete, metric.recent.incomplete),
			tone = metric.recent.incomplete > 0 and "warning" or "net" },
		{ value = ProductionTrendText(trend.direction, trend.pct),
			sub = not trend.insufficient and ("近7日%s/件·前7日%s/件")
				:format(ProductionMoney(trend.currentUnit), ProductionMoney(trend.previousUnit)) or "完整批次不足", tone = trend.tone },
		{ value = ProductionMoney(metric.instock.knownCost),
			sub = ("剩余%d批·%d件·未知%d批"):format(metric.instock.count, metric.instock.quantity, metric.instock.unknownCount),
			tone = metric.instock.unknownCount > 0 and "warning" or "net" },
	}
end

local function ProductionOperation(value)
	if type(value) == "number" then
		local number = Finite(value)
		return number and number > 0 and number or nil
	end
	if type(value) ~= "string" then return nil end
	local text = Trim(value)
	if text == "" or text == "0" then return nil end
	local number = Finite(text)
	if number then return number > 0 and number or nil end
	return OperationID(text)
end

function Business.ProductionReport(char, now)
	char = type(char) == "table" and char or {}
	now = Finite(now) or Now()
	local out = { generatedAt = now, readOnly = true, runs = {}, consumes = {}, unmatchedConsumeCount = 0 }
	local metadata = {}
	local function Meta(itemID)
		if not metadata[itemID] then
			local value = ns.GetInventoryItem and ns.GetInventoryItem(itemID) or {}
			metadata[itemID] = { name = type(value.name) == "string" and value.name ~= "" and value.name
				or ("物品 #" .. tostring(itemID)), quality = Finite(value.quality) }
		end
		return metadata[itemID]
	end
	for index, lot in ipairs(type(char.lots) == "table" and char.lots or {}) do
		if type(lot) == "table" and lot.source == "crafted" then
			local itemID, quantity = Inventory.ParseItemID(lot.itemID), Finite(lot.quantity)
			if itemID and quantity and quantity > 0 then
				local evidence = type(lot.evidence) == "table" and lot.evidence or {}
				local totalCost, knownConsumed = Finite(lot.totalCost), Finite(evidence.knownConsumedCost)
				local complete = totalCost ~= nil and evidence.costComplete ~= false
				local meta = Meta(itemID)
				out.runs[#out.runs + 1] = { id = Finite(lot.id) or 0, itemID = itemID, name = meta.name,
					quality = meta.quality, quantity = quantity, remaining = math.max(0, Finite(lot.remaining) or 0),
					time = Finite(lot.time) or 0, recipeID = Finite(evidence.recipeID),
					operationID = ProductionOperation(evidence.operationID), itemGUID = evidence.itemGUID,
					unitCost = complete and Finite(lot.unitCost) or nil, totalCost = totalCost,
					knownConsumedCost = knownConsumed, knownCost = totalCost or knownConsumed or 0,
					costComplete = complete, remainingCost = Finite(lot.remainingCost),
					isCrit = evidence.isCrit == true,
					bonus = evidence.bonusCraft == true or (Finite(evidence.multicraft) or 0) > 0,
					materials = {}, materialsMatched = 0, materialsMissing = true,
					materialsKnownComplete = false, materialsSum = nil, materialsCostDelta = nil,
					materialsMismatch = false, _order = index, _materialByItem = {} }
			end
		end
	end
	for index, entry in ipairs(type(char.entries) == "table" and char.entries or {}) do
		if type(entry) == "table" and entry.type == "craft_consume" then
			local itemID, quantity = Inventory.ParseItemID(entry.itemID), Finite(entry.quantity)
			if itemID and quantity and quantity > 0 then
				local evidence = type(entry.evidence) == "table" and entry.evidence or {}
				local meta = Meta(itemID)
				out.consumes[#out.consumes + 1] = { id = Finite(entry.id) or 0, itemID = itemID,
					name = meta.name, quantity = quantity, knownCost = Finite(entry.knownCost) or Finite(entry.totalCost) or 0,
					costComplete = entry.costComplete, time = Finite(entry.time) or Finite(entry.recordedAt) or 0,
					operationID = ProductionOperation(entry.craftOperationID ~= nil and entry.craftOperationID or evidence.operationID),
					recipeID = Finite(evidence.recipeID), outputItemID = Inventory.ParseItemID(evidence.outputItemID),
					outputQuantity = Finite(evidence.outputQuantity), _order = index }
			end
		end
	end
	table.sort(out.runs, function(a, b)
		if a.time == b.time then
			if a.id == b.id then return a._order < b._order end
			return a.id < b.id
		end
		return a.time < b.time
	end)
	table.sort(out.consumes, function(a, b)
		if a.id == b.id then return a._order < b._order end
		return a.id < b.id
	end)
	local matched = {}
	for _, run in ipairs(out.runs) do
		for _, entry in ipairs(out.consumes) do
			local operationMatch = run.operationID ~= nil and entry.operationID ~= nil
				and run.operationID == entry.operationID and run.recipeID == entry.recipeID
				and run.itemID == entry.outputItemID and run.quantity == entry.outputQuantity
			local legacyMatch = run.operationID == nil and entry.operationID == nil
				and run.time == entry.time and run.recipeID == entry.recipeID
				and run.itemID == entry.outputItemID and run.quantity == entry.outputQuantity
			if not matched[entry] and (operationMatch or legacyMatch) then
				matched[entry] = run
				entry.matchedRunID = run.id
				run.materialsMatched = run.materialsMatched + 1
				run.materialsMissing = false
				run.materialsSum = (run.materialsSum or 0) + entry.knownCost
				local material = run._materialByItem[entry.itemID]
				if not material then
					material = { itemID = entry.itemID, name = entry.name, quantity = 0, knownCost = 0, costComplete = true }
					run._materialByItem[entry.itemID], run.materials[#run.materials + 1] = material, material
				end
				material.quantity, material.knownCost = material.quantity + entry.quantity, material.knownCost + entry.knownCost
				if entry.costComplete == false then material.costComplete = false end
			end
		end
	end
	local previousComplete = {}
	for _, run in ipairs(out.runs) do
		run.materialsKnownComplete = run.materialsMatched > 0
		for _, material in ipairs(run.materials) do
			if material.costComplete == false then run.materialsKnownComplete = false end
		end
		ProductionSortedMaterials(run.materials)
		run.materialRows = ProductionTopRows(run.materials, run.materialsSum or 0, true)
		if run.materialsSum ~= nil then
			run.materialsCostDelta = run.knownCost - run.materialsSum
			run.materialsMismatch = run.materialsCostDelta ~= 0
		end
		run._materialByItem = nil
		local previous = previousComplete[run.itemID]
		run.previousRun = previous
		if run.costComplete then
			if previous and run.unitCost ~= nil and previous.unitCost ~= nil and previous.unitCost > 0 then
				run.changePct = (run.unitCost - previous.unitCost) / previous.unitCost * 100
				run.changeDirection = run.changePct < 0 and "down" or run.changePct > 0 and "up" or "flat"
			end
			previousComplete[run.itemID] = run
		end
	end
	for _, entry in ipairs(out.consumes) do if not matched[entry] then out.unmatchedConsumeCount = out.unmatchedConsumeCount + 1 end end
	out.windows = Business.ProductionWindows(now)
	return out
end

-- 当前角色只读入口：不调用 GetInventoryChar，不创建/规范化库存角色存档。
function ns.GetProductionReadOnlyReport(now)
	local char = ns.PeekInventoryChar and ns.PeekInventoryChar() or { lots = {}, entries = {} }
	return Business.ProductionReport(char, now)
end

function Business.GoalProgress(value, target)
	value, target = Finite(value) or 0, Finite(target)
	if not target or target <= 0 then return { value = value, target = target, pct = nil, ratio = 0, gap = 0, met = false, exceeded = false } end
	local pct = value / target * 100
	return { value = value, target = target, pct = pct, ratio = math.max(0, math.min(1, pct / 100)),
		gap = math.max(0, target - value), met = value >= target, exceeded = value > target }
end

function Business.TodayConclusion(summary, target)
	summary = type(summary) == "table" and summary or EmptySummary()
	local progress = Business.GoalProgress(summary.net or 0, target)
	local unknown = (tonumber(summary.count) or 0) > 0 and summary.costComplete ~= true
	local quality = unknown and " · 已知利润；成本未完整" or ""
	if (tonumber(summary.count) or 0) == 0 then
		return { kind = "empty", tone = "warning", progress = progress,
			title = "今日暂无已记成交 · 可等待自动同步或首单入账",
			detail = "可等待或检查自动同步；首单入账后可使用销售页手工入口仍可兜底。" }
	end
	if progress.met then
		local title = progress.exceeded and ("今日净回款已超额达标 · %.1f%%"):format(progress.pct)
			or ("今日净回款已达标 · %.1f%%"):format(progress.pct)
		return { kind = "met", tone = "good", progress = progress, title = title .. quality,
			detail = ("当前 %.1f%%；以当前日界线已记成交计算；没有时间依据，不预测当日剩余时间。"):format(progress.pct) .. quality }
	end
	local gapText = ns.MoneyStr and ns.MoneyStr(progress.gap) or tostring(progress.gap)
	return { kind = "below", tone = "serious", progress = progress, gap = progress.gap,
		title = ("今日净回款未达标 · 还差 %s（%.1f%%）"):format(gapText, progress.pct) .. quality,
		detail = ("当前 %.1f%%；以当前日界线已记成交计算；没有时间依据，不预测当日剩余时间。"):format(progress.pct) .. quality }
end

function Business.ProfitComposition(sales)
	local out = { count = 0, quantity = 0, gross = 0, fee = 0, net = 0, knownCOGS = 0, knownProfit = 0,
		segments = nil, hasLoss = false, coverage = { knownQuantity = 0, unknownQuantity = 0, pct = nil } }
	for _, sale in ipairs(type(sales) == "table" and sales or {}) do
		local quantity, gross, fee, net, cogs, unknown = Finite(sale.quantity), Finite(sale.gross),
			Finite(sale.fee), Finite(sale.net), Finite(sale.knownCOGS), Finite(sale.unknownQuantity)
		if quantity and gross and fee and net and cogs and unknown and gross - fee == net then
			out.coverage.knownQuantity = out.coverage.knownQuantity + math.max(0, quantity - unknown)
			out.coverage.unknownQuantity = out.coverage.unknownQuantity + math.max(0, unknown)
			if sale.costComplete == true and unknown == 0 then
				local profit = net - cogs
				out.count, out.quantity = out.count + 1, out.quantity + quantity
				out.gross, out.fee, out.net, out.knownCOGS = out.gross + gross, out.fee + fee, out.net + net, out.knownCOGS + cogs
				out.knownProfit = out.knownProfit + profit
				if profit < 0 then out.hasLoss = true end
			end
		end
	end
	local total = out.coverage.knownQuantity + out.coverage.unknownQuantity
	out.coverage.pct = total > 0 and out.coverage.knownQuantity / total * 100 or nil
	if out.count > 0 and not out.hasLoss and out.gross > 0 then
		out.segments = {
			{ key = "cost", label = "成本", value = out.knownCOGS, pct = out.knownCOGS / out.gross * 100 },
			{ key = "fee", label = "费用", value = out.fee, pct = out.fee / out.gross * 100 },
			{ key = "profit", label = "已知利润", value = out.knownProfit, pct = out.knownProfit / out.gross * 100 },
		}
	end
	return out
end

function Business.SKUProfitRanking(skus, limit)
	limit = math.max(1, math.floor(tonumber(limit) or 6))
	local rows, unknownCount, total = {}, 0, 0
	for _, sku in ipairs(type(skus) == "table" and skus or {}) do
		local value = Finite(sku.knownProfit)
		if sku.costComplete == true and sku.profit ~= nil and value then
			rows[#rows + 1] = { itemID = sku.itemID, name = sku.name, value = value, quantity = sku.quantity, net = sku.net }
			total = total + math.abs(value)
		else
			unknownCount = unknownCount + 1
		end
	end
	table.sort(rows, function(a, b)
		if a.value == b.value then return (a.itemID or 0) < (b.itemID or 0) end
		return a.value > b.value
	end)
	for index = #rows, limit + 1, -1 do rows[index] = nil end
	for _, row in ipairs(rows) do row.sharePct = total > 0 and math.abs(row.value) / total * 100 or 0 end
	return { rows = rows, unknownCount = unknownCount, totalAbs = total }
end

function Business.AgeDistribution(lots, staleDays)
	staleDays = Finite(staleDays) or STALE_DAYS
	local labels = { "0–7天", "8–30天", "31–60天", "61+天" }
	local out = { buckets = {}, knownCost = 0, staleCost = 0, unknownCostLots = 0, unknownAgeLots = 0, staleDays = staleDays }
	for index, label in ipairs(labels) do out.buckets[index] = { label = label, cost = 0, lots = 0 } end
	for _, lot in ipairs(type(lots) == "table" and lots or {}) do
		local age, cost = Finite(lot.ageDays), Finite(lot.knownCost)
		if not age then
			out.unknownAgeLots = out.unknownAgeLots + 1
		else
			local index = age <= 7 and 1 or age <= 30 and 2 or age <= 60 and 3 or 4
			out.buckets[index].lots = out.buckets[index].lots + 1
			if cost then
				out.buckets[index].cost = out.buckets[index].cost + cost
				out.knownCost = out.knownCost + cost
				if age >= staleDays then out.staleCost = out.staleCost + cost end
			else
				out.unknownCostLots = out.unknownCostLots + 1
			end
		end
	end
	out.stalePct = out.knownCost > 0 and out.staleCost / out.knownCost * 100 or nil
	return out
end

function Business.InventoryFeedback(lots, sales, now)
	now = now or Now()
	local sold = {}
	for _, sale in ipairs(type(sales) == "table" and sales or {}) do
		local id, at, quantity = Inventory.ParseItemID(sale.itemID), Finite(sale.time), Finite(sale.quantity)
		if id and at and quantity and quantity > 0 then
			local item = sold[id] or { quantity = 0, first = at, last = at }
			item.quantity, item.first, item.last = item.quantity + quantity, math.min(item.first, at), math.max(item.last, at)
			sold[id] = item
		end
	end
	local out = {}
	for _, lot in pairs(type(lots) == "table" and lots or {}) do
		local id = type(lot) == "table" and Inventory.ParseItemID(lot.itemID) or nil
		local remaining = type(lot) == "table" and Finite(lot.remaining) or nil
		local at = type(lot) == "table" and Finite(lot.time) or nil
		if id and remaining and remaining > 0 then
			local age
			if at and now then
				local ok, seconds = pcall(difftime, now, at)
				age = ok and Finite(seconds) and math.max(0, math.floor(seconds / 86400)) or nil
			end
			local history = sold[id]
			local firstDay, lastDay = history and DayStart(history.first) or nil, history and DayStart(history.last) or nil
			local days = firstDay and lastDay and math.floor((lastDay - firstDay) / 86400) + 1 or nil
			local daily = days and days >= 3 and history.quantity / days or nil
			out[#out + 1] = { lotID = lot.id, itemID = id, name = ns.GetInventoryItem(id).name,
				remaining = remaining, knownCost = Finite(lot.remainingCost), ageDays = age,
				stale = age ~= nil and age >= STALE_DAYS or false, dailySold = daily,
				turnoverDays = daily and daily > 0 and remaining / daily or nil, estimated = daily ~= nil }
		end
	end
	table.sort(out, function(a, b)
		if (a.ageDays or -1) == (b.ageDays or -1) then return (a.lotID or 0) < (b.lotID or 0) end
		return (a.ageDays or -1) > (b.ageDays or -1)
	end)
	return out
end

-- 0.25.0 可观测性：最近自动同步时间/结果/来源、成本覆盖、未知成本 SKU Top（仅增字段，旧字段口径不变）。
local function SalesSyncObservation(now)
	local sync = type(ns.businessAutoSync) == "table" and ns.businessAutoSync or nil
	if not sync then
		return { available = false, at = nil, ok = nil, success = nil, source = "—",
			text = "最近自动同步：本次会话尚未同步（可等待事件或点「导入卖家成交」）", ageText = "—" }
	end
	local journalator = type(sync.journalator) == "table" and sync.journalator or {}
	local tsm = type(sync.tsm) == "table" and sync.tsm or {}
	local at = Finite(sync.at) or Finite(sync.observedAt) or now
	local ok = journalator.ok ~= false and tsm.ok ~= false
	local age = (at and now and at <= now) and (now - at) or nil
	local ageText = age and ns.PriceAgeText and ns.PriceAgeText(age) or "时间未知"
	local okStamp, stamp = false, nil
	if at then okStamp, stamp = FormatLocalDate("%m-%d %H:%M", at) end
	if not okStamp or not stamp then stamp = "时间未知" end
	return { available = true, at = at, ok = ok, success = ok,
		source = sync.source or "Journalator+TSM", trigger = sync.trigger,
		journalator = { ok = journalator.ok, added = journalator.added or 0, reason = journalator.reason },
		tsm = { ok = tsm.ok, added = tsm.added or 0, reason = tsm.reason },
		added = sync.added or 0, failed = sync.failed or 0,
		age = age, ageText = ageText, timeText = stamp,
		text = ns.businessAutoSyncText or sync.text }
end

local function UnknownCostSkus(skus, limit)
	limit = math.max(1, math.floor(tonumber(limit) or 5))
	local rows = {}
	for _, sku in ipairs(type(skus) == "table" and skus or {}) do
		local unknown = Finite(sku.unknownQuantity) or 0
		if unknown > 0 or sku.costComplete == false then
			rows[#rows + 1] = { itemID = sku.itemID, name = sku.name, quantity = sku.quantity,
				unknownQuantity = unknown, net = sku.net, knownCOGS = sku.knownCOGS,
				knownProfit = sku.knownProfit, costCoveragePct = sku.costCoveragePct,
				costComplete = false, costUnknown = true, label = "成本未知" }
		end
	end
	table.sort(rows, function(a, b)
		local an, bn = Finite(a.net) or -math.huge, Finite(b.net) or -math.huge
		if an ~= bn then return an > bn end
		local aq, bq = Finite(a.quantity) or 0, Finite(b.quantity) or 0
		if aq ~= bq then return aq > bq end
		return (Finite(a.itemID) or 0) < (Finite(b.itemID) or 0)
	end)
	local total = #rows
	for index = #rows, limit + 1, -1 do rows[index] = nil end
	return rows, total
end

local function BuildReport(char, inventoryChar)
	local now = Now()
	local sales = char.sales
	local skus = Business.SKUReport(sales)
	local today = Business.SummarizeSales(sales, "today", now)
	local week = Business.SummarizeSales(sales, "week", now)
	local all = Business.SummarizeSales(sales, "all", now)
	local knownQty = math.max(0, (Finite(all.quantity) or 0) - (Finite(all.unknownQuantity) or 0))
	local unknownQty = math.max(0, Finite(all.unknownQuantity) or 0)
	local totalQty = knownQty + unknownQty
	local unknownSkus, unknownSkuCount = UnknownCostSkus(skus, 5)
	return { version = BUSINESS_VERSION, generatedAt = now, today = today, week = week, all = all,
		skus = skus, sales = sales, saleOut = char.saleOut,
		inventory = Business.InventoryFeedback(inventoryChar.lots, sales, now),
		staleDays = STALE_DAYS, depositIncluded = false,
		salesSync = SalesSyncObservation(now),
		costCoverage = { knownQuantity = knownQty, unknownQuantity = unknownQty,
			totalQuantity = totalQty, pct = totalQty > 0 and knownQty / totalQty * 100 or nil },
		unknownCostSkus = unknownSkus, unknownCostSkuCount = unknownSkuCount }
end

function ns.GetBusinessReport()
	return BuildReport(ns.GetBusinessChar(), ns.GetInventoryChar())
end

-- 只读入口：与 WB:Expose("business") 同一路径，供流程驾驶舱状态栏/复盘使用，不初始化经营存档。
function ns.GetBusinessReadOnlyReport()
	local char, inventoryChar = PeekBusinessChar()
	local report = BuildReport(char, inventoryChar)
	report.readOnly = true
	return report
end

WB:Expose("business", function()
	local report = ns.GetBusinessReadOnlyReport()
	local exposed = {}
	for key, value in pairs(report) do
		if key ~= "generatedAt" then exposed[key] = value end
	end
	return exposed
end, "经营销售只读报告：今日/7日/累计回款、已匹配FIFO成本、未知成本、SKU与库龄周转；不初始化经营存档")
