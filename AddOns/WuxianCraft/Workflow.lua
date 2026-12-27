-- 无限千金（WuxianCraft）0.19.2：六阶段流程编排、今日经营、生产骨架与只读复盘
-- 自动销售同步只写销售/库存流水；流程页仍只读取现有经营/库存报告，不生成生产计划，不触发交易或制作。
local addonName, ns = ...
local UI_VER = "0.19.2"
local TARGET_COPPER = 10000000
local STAGE = {
	today = { "todayFrame", "今日经营 · 从现有账目看下一步" },
	produce = { "produceFrame", "生产 · 仅展示已归档的真实制作批次" },
	review = { "reviewFrame", "复盘 · 今日 / 7日 / 累计 / SKU / 库龄周转" },
}

local function Fit(fs, text, width)
	text = tostring(text or "")
	fs:SetText(text)
	if width <= 0 or (fs:GetStringWidth() or 0) <= width then return text end
	local bounds, index = {}, 1
	while index <= #text do
		bounds[#bounds + 1] = index
		local byte = string.byte(text, index)
		index = index + (byte >= 240 and 4 or byte >= 224 and 3 or byte >= 192 and 2 or 1)
	end
	local low, high, best = 1, #bounds, 0
	while low <= high do
		local mid = math.floor((low + high) / 2)
		fs:SetText(string.sub(text, 1, bounds[mid] - 1) .. "…")
		if (fs:GetStringWidth() or 0) <= width then best, low = mid, mid + 1 else high = mid - 1 end
	end
	local result = best == 0 and "…" or string.sub(text, 1, bounds[best] - 1) .. "…"
	fs:SetText(result)
	return result
end

local function Money(value)
	if value == nil then return "—" end
	return ns.MoneyStr and ns.MoneyStr(value) or tostring(value)
end

local function Percent(value)
	return value == nil and "—" or ("%.1f%%"):format(value)
end

local function Stamp(value)
	if value == nil then return "—" end
	local ok, text = pcall(date, "%m-%d %H:%M", value)
	return ok and text or "—"
end

local function SummaryText(summary)
	summary = type(summary) == "table" and summary or {}
	if (tonumber(summary.count) or 0) == 0 then return "暂无成交 · 净回款 " .. Money(summary.net) .. " · 利润 —" end
	local profit = summary.costComplete and ("完整利润 " .. Money(summary.profit))
		or ("已知利润 " .. Money(summary.knownProfit) .. " · 成本未完整")
	return ("成交 %d 笔 / %d 件 · 净回款 %s · %s"):format(summary.count, summary.quantity or 0,
		Money(summary.net), profit)
end

local function Label(f, key, text, x, y, width, color)
	local fs = f:CreateFontString(nil, "OVERLAY", "GameFontNormalSmall")
	fs:SetPoint("TOPLEFT", f, "TOPLEFT", x, y)
	fs:SetWidth(width)
	fs:SetJustifyH("LEFT")
	fs:SetWordWrap(false)
	local c = color or { 0.82, 0.82, 0.82 }
	fs:SetTextColor(c[1], c[2], c[3])
	Fit(fs, text, width)
	if key then f[key] = fs end
	if f.texts then f.texts[#f.texts + 1] = fs end
	return fs
end

local function Button(f, text, x, y, width, onClick)
	local button = CreateFrame("Button", nil, f, "UIPanelButtonTemplate")
	button:SetSize(width, 22)
	button:SetPoint("TOPLEFT", f, "TOPLEFT", x, y)
	button:SetText(text)
	button:SetScript("OnClick", onClick)
	return button
end

local function Page(key)
	local w = ns.window
	local f = CreateFrame("Frame", nil, w)
	f:SetAllPoints(w)
	f:Hide()
	f.texts = {}
	w[key] = f
	return f
end

local function MakeToday()
	local f = Page("todayFrame")
	f.title = Label(f, nil, "今日目标 1000金 · 待办只从已有报告推导", 20, -56, 970, { 0.98, 0.9, 0.65 })
	f.summary = Label(f, "summary", "—", 20, -82, 970)
	f.todos = {}
	local specs = {
		{ "stock", "待备料", "inventory", "实盘未知或账实不一致的关注原料；没有计划缺口就不生成采购数。", "去备料" },
		{ "produce", "待生产", "produce", "当前没有生产计划/MRP 数据；待生产 —，不会伪造生产单。", "去生产" },
		{ "sales", "待记销售", "business", "Journalator/TSM 自动同步已接入；没有可核对的未记成交队列时保持 —，手工入口仍可兜底。", "去记销售" },
		{ "review", "待复盘", "review", "未知成本、无销售数据或周转样本不足时提示复盘。", "去复盘" },
	}
	f.todoButtons = {}
	for index, spec in ipairs(specs) do
		local y = -112 - (index - 1) * 50
		local band = f:CreateTexture(nil, "BACKGROUND")
		band:SetPoint("TOPLEFT", f, "TOPLEFT", 16, y + 4)
		band:SetSize(978, 42)
		band:SetColorTexture(1, 1, 1, 0.025)
		f.todos[index] = Label(f, nil, spec[2] .. " · " .. spec[4], 24, y, 850)
		local mode = spec[3]
		f.todoButtons[mode] = Button(f, spec[5], 882, y - 4, 104, function()
			ns.SetMode(mode)
			if mode == "business" and ns.OpenSaleDrawer then ns.OpenSaleDrawer() end
		end)
	end
	f.empty = Label(f, "empty", "暂无生产计划；暂无可推导的待记销售。先去选品，或在销售页核对后记录真实成交。", 20, -324, 970, { 1, 0.75, 0.3 })
	f.lines = {}
	for index = 1, 4 do f.lines[index] = Label(f, nil, "—", 24, -350 - (index - 1) * 22, 966) end
	f.status = Label(f, "status", "今日页没有新增写操作；生产与待记销售的未知数量保持 —。", 20, -450, 970)
	return f
end

local function MakeProduce()
	local f = Page("produceFrame")
	f.title = Label(f, nil, "生产记录 · 已归档 crafted 批次（不是生产计划）", 20, -56, 760, { 0.98, 0.9, 0.65 })
	f.pickButton = Button(f, "去选品", 876, -56, 108, function() ns.SetMode("craft") end)
	f.empty = Label(f, "empty", "暂无已归档制作批次；本版不生成计划、不自动制作。请去选品查看制造配方。", 20, -86, 970, { 1, 0.75, 0.3 })
	Label(f, nil, "物品 / 批次", 24, -116, 260)
	Label(f, nil, "剩余/产出", 290, -116, 120)
	Label(f, nil, "记录时间", 418, -116, 140)
	Label(f, nil, "已知成本 / 完整性", 566, -116, 420)
	f.lines = {}
	for index = 1, 12 do f.lines[index] = Label(f, nil, "—", 24, -140 - (index - 1) * 25, 966) end
	f.status = Label(f, "status", "只读现有库存批次；剩余为 0 的批次不显示，成本未知不按 0。", 20, -452, 970)
	return f
end

local function MakeReview()
	local f = Page("reviewFrame")
	f.title = Label(f, nil, "经营复盘（只读）", 20, -56, 970, { 0.98, 0.9, 0.65 })
	f.summaries = {}
	for index, title in ipairs({ "今日", "7日", "累计" }) do
		f.summaries[index] = Label(f, nil, title .. " · —", 20, -82 - (index - 1) * 22, 970)
	end
	Label(f, nil, "SKU 复盘 · 数量 / 净回款 / 已知成本 / 完整利润 / 成本覆盖", 20, -158, 970, { 0.98, 0.9, 0.65 })
	f.skus = {}
	for index = 1, 5 do f.skus[index] = Label(f, nil, "—", 24, -180 - (index - 1) * 22, 966) end
	Label(f, nil, "库龄/周转 · 余量 / 库龄 / 已知占用 / 日均销量 / 周转天数", 20, -300, 970, { 0.98, 0.9, 0.65 })
	f.lots = {}
	for index = 1, 3 do f.lots[index] = Label(f, nil, "—", 24, -322 - (index - 1) * 22, 966) end
	f.quality = Label(f, "quality", "数据质量 · —", 20, -398, 970, { 1, 0.75, 0.3 })
	f.note = Label(f, "note", "实现利润=净回款-已匹配FIFO成本；未知成本不按 0；押金/上架费未计；TSM 手续费与 AH 为推导值。", 20, -426, 970)
	f.status = Label(f, "status", "周转至少需要跨 3 个自然日的样本；无数据或未知字段显示 —。", 20, -452, 970)
	return f
end

local function MakePickTabs(w)
	w.pickTabs = {}
	-- 顶栏空隙：阶段按钮止于 x=604，AH 选择器始于 x=826；两个子签各 82 宽、20 高，不占用子页内容带。
	for _, spec in ipairs({ { "craft", "制造配方", 616 }, { "vendor", "商人套利", 704 } }) do
		local mode, text, x = spec[1], spec[2], spec[3]
		local b = Button(w, text, x, -4, 82, function() ns.SetMode(mode) end)
		b:SetSize(82, 20)
		w.pickTabs[mode] = b
	end
end

function ns.MakeWorkflowUI(w)
	if not w or w._workflowVer == UI_VER then return end
	if w.todayFrame and w.todayFrame.Hide then w.todayFrame:Hide() end
	if w.produceFrame and w.produceFrame.Hide then w.produceFrame:Hide() end
	if w.reviewFrame and w.reviewFrame.Hide then w.reviewFrame:Hide() end
	-- 热加载重建时隐藏旧版状态条与选品子签，避免新版窗口留下重复控件。
	if w.workflowStatus and w.workflowStatus.Hide then w.workflowStatus:Hide() end
	if type(w.pickTabs) == "table" then
		for _, button in pairs(w.pickTabs) do
			if button and button.Hide then button:Hide() end
		end
	end
	w._workflowVer = UI_VER
	w.workflowStatus = Label(w, nil, "—", 14, -25, 982, { 0.92, 0.88, 0.72 })
	MakeToday()
	MakeProduce()
	MakeReview()
	MakePickTabs(w)
end

function ns.ApplyWorkflowMode(w, mode)
	if not w or w._workflowVer ~= UI_VER then ns.MakeWorkflowUI(w) end
	for key in pairs(STAGE) do
		local frame = w[STAGE[key][1]]
		if mode == key then frame:Show() else frame:Hide() end
	end
	local picking = mode == "craft" or mode == "vendor"
	for key, button in pairs(w.pickTabs) do
		if picking then button:Show() else button:Hide() end
		local fs = button:GetFontString()
		if fs then
			if key == mode then fs:SetTextColor(1, 0.82, 0) else fs:SetTextColor(1, 1, 1) end
		end
	end
end

local function GetReports(reports)
	local business = reports and reports.business
	if not business then
		-- 经营页沿用原页面 getter；流程页和其他阶段保持与 WB:Expose 相同的只读 peek 路径。
		business = ns.mode == "business" and ns.GetBusinessReport and ns.GetBusinessReport()
			or ns.GetBusinessReadOnlyReport and ns.GetBusinessReadOnlyReport()
			or (ns.GetBusinessReport and ns.GetBusinessReport()) or {}
		business = type(business) == "table" and business or {}
		if reports then reports.business = business end
	end
	local inventory = reports and reports.inventory
	if not inventory then
		-- 库存页沿用原完整报告；状态栏与流程页只需要成本/实盘/批次字段，走不建产业链的轻量摘要。
		inventory = ns.mode == "inventory" and ns.GetInventoryReport and ns.GetInventoryReport()
			or ns.GetInventoryReadOnlyReport and ns.GetInventoryReadOnlyReport({ skipChain = true })
			or (ns.GetInventoryReport and ns.GetInventoryReport()) or { items = {} }
		inventory = type(inventory) == "table" and inventory or { items = {} }
		if reports then reports.inventory = inventory end
	end
	return business, inventory
end

local function InventorySummary(report)
	local out = { knownCost = 0, incomplete = false, stockTodos = 0 }
	for _, row in ipairs(type(report.items) == "table" and report.items or {}) do
		if row.holdingCost ~= nil then out.knownCost = out.knownCost + row.holdingCost
		elseif row.knownCost ~= nil then
			out.knownCost = out.knownCost + row.knownCost
			out.incomplete = true
		else out.incomplete = true end
		if row.physical == nil or row.difference == nil or row.difference ~= 0 then out.stockTodos = out.stockTodos + 1 end
	end
	return out
end

local function QualityCount(business, inventory)
	local count = 0
	for _, period in ipairs({ "today", "week", "all" }) do
		local summary = business[period]
		if summary and summary.count > 0 and summary.costComplete ~= true then count = count + 1; break end
	end
	for _, row in ipairs(type(inventory.items) == "table" and inventory.items or {}) do
		if row.costComplete == false then count = count + 1; break end
	end
	if (business.all and business.all.count or 0) == 0 then count = count + 1 end
	for _, lot in ipairs(type(business.inventory) == "table" and business.inventory or {}) do
		if lot.dailySold == nil or lot.turnoverDays == nil then count = count + 1; break end
	end
	return count
end

function ns.RenderWorkflowStatus(w, reports)
	if not w then return end
	if w._workflowVer ~= UI_VER then ns.MakeWorkflowUI(w) end
	local business, inventory = GetReports(reports)
	local today = business.today or {}
	local stock = InventorySummary(inventory)
	local profit = today.costComplete and ("完整利润 " .. Money(today.profit))
		or ("已知利润 " .. Money(today.knownProfit) .. " · 成本未完整")
	local occupied = "库存占用 已知" .. Money(stock.knownCost) .. (stock.incomplete and " · 成本未完整" or "")
	local todos = stock.stockTodos + QualityCount(business, inventory)
	Fit(w.workflowStatus, ("今日净回款 %s / 目标1000金 ｜ %s ｜ %s ｜ 待办 %d")
		:format(Money(today.net), profit, occupied, todos), 982)
end

local function RenderToday(f, business, inventory)
	local stock = InventorySummary(inventory)
	local quality = QualityCount(business, inventory)
	Fit(f.summary, "目标进度 · " .. SummaryText(business.today), 970)
	local texts = {
		("待备料 %d 项 · 实盘未知或账实不一致的关注原料；没有生产计划缺口，不生成采购建议。"):format(stock.stockTodos),
		"待生产 — · 暂无生产计划/MRP 数据，不编造生产单；可去选品查看配方。",
		"待记销售 — · 暂无可推导的待记销售队列；Journalator/TSM 自动同步已接入，手工入口兜底。",
		("待复盘 %d 项 · 未知成本、无数据或周转样本不足；进入只读复盘检查。"):format(quality),
	}
	for index, text in ipairs(texts) do Fit(f.todos[index], text, 850) end
	Fit(f.empty, "最近成交 · 只显示已有流水；无成交时等待自动同步，或用销售页手工入口兜底。", 970)
	local sales = {}
	for _, sale in ipairs(type(business.sales) == "table" and business.sales or {}) do sales[#sales + 1] = sale end
	table.sort(sales, function(a, b) return (a.time or 0) > (b.time or 0) end)
	for index = 1, 4 do
		local sale = sales[index]
		Fit(f.lines[index], sale and ("%s · #%d · %d件 · 净回款%s · %s"):format(Stamp(sale.time), sale.itemID,
			sale.quantity or 0, Money(sale.net), sale.costComplete and ("利润" .. Money(sale.profit)) or "成本未完整")
			or (index == 1 and "暂无成交记录；可去选品，或点「去记销售」打开抽屉。" or "—"), 966)
	end
end

local function RenderProduce(f, _, inventory)
	local rows = {}
	for _, item in ipairs(type(inventory.items) == "table" and inventory.items or {}) do
		for _, lot in ipairs(type(item.lots) == "table" and item.lots or {}) do
			if lot.source == "crafted" and (tonumber(lot.remaining) or 0) > 0 then rows[#rows + 1] = { item = item, lot = lot } end
		end
	end
	table.sort(rows, function(a, b) return (a.lot.time or 0) > (b.lot.time or 0) end)
	Fit(f.empty, #rows == 0 and "暂无已归档制作批次；本版不生成计划、不自动制作。请去选品查看制造配方。"
		or ("已归档制作批次 %d 个 · 仅展示剩余数量；这不是待生产计划。"):format(#rows), 970)
	for index = 1, 12 do
		local row = rows[index]
		if row then
			local item, lot = row.item, row.lot
			Fit(f.lines[index], ("%s · 批次%s    剩余/产出 %s/%s    %s    已知成本 %s · %s")
				:format(item.name or ("物品#" .. tostring(lot.itemID)), tostring(lot.id or "—"),
					tostring(lot.remaining), tostring(lot.quantity or "—"), Stamp(lot.time), Money(lot.totalCost),
					lot.totalCost ~= nil and "成本完整" or "成本未完整"), 966)
		else Fit(f.lines[index], "—", 966) end
	end
end

local function RenderReview(f, business, inventory)
	for index, period in ipairs({ "today", "week", "all" }) do
		Fit(f.summaries[index], ({ "今日", "7日", "累计" })[index] .. " · " .. SummaryText(business[period]), 970)
	end
	for index = 1, 5 do
		local sku = business.skus and business.skus[index]
		Fit(f.skus[index], sku and ("#%d %s · %d件 · 净回款%s · 已知成本%s · 完整利润%s · 覆盖%s")
			:format(sku.itemID, sku.name, sku.quantity, Money(sku.net), Money(sku.knownCOGS),
				sku.costComplete and Money(sku.profit) or "—", Percent(sku.costCoveragePct))
			or (index == 1 and "暂无 SKU 数据；完整利润和成本覆盖保持 —。" or "—"), 966)
	end
	for index = 1, 3 do
		local lot = business.inventory and business.inventory[index]
		Fit(f.lots[index], lot and ("#%d %s · 余%d · 库龄%s天 · 已知占用%s · 日均销量%s · 周转%s天%s")
			:format(lot.itemID, lot.name, lot.remaining, lot.ageDays == nil and "—" or tostring(lot.ageDays),
				Money(lot.knownCost), lot.dailySold == nil and "—" or ("%.2f"):format(lot.dailySold),
				lot.turnoverDays == nil and "—" or ("%.1f"):format(lot.turnoverDays), lot.stale and " · 长期未售" or "")
			or (index == 1 and "暂无未耗尽批次；库龄、日均销量与周转均为 —。" or "—"), 966)
	end
	local quality = {}
	if (business.all and business.all.count or 0) == 0 then quality[#quality + 1] = "暂无销售数据" end
	local unknown = false
	for _, period in ipairs({ "today", "week", "all" }) do
		local summary = business[period]
		if summary and summary.count > 0 and summary.costComplete ~= true then unknown = true end
	end
	for _, row in ipairs(type(inventory.items) == "table" and inventory.items or {}) do
		if row.costComplete == false then unknown = true end
	end
	if unknown then quality[#quality + 1] = "存在未知成本，完整利润不可计算" end
	local insufficient = false
	for _, lot in ipairs(type(business.inventory) == "table" and business.inventory or {}) do
		if lot.dailySold == nil or lot.turnoverDays == nil then insufficient = true end
	end
	if insufficient then quality[#quality + 1] = "周转样本不足" end
	Fit(f.quality, "数据质量 · " .. (#quality > 0 and table.concat(quality, "；") or "未发现当前报告可识别的数据质量问题"), 970)
end

function ns.RenderWorkflow(w, reports)
	if not w or w._workflowVer ~= UI_VER then ns.MakeWorkflowUI(w) end
	local key = ns.mode
	local config = STAGE[key]
	if not config then return end
	local frame = w[config[1]]
	Fit(w.sub, config[2], 982)
	local business, inventory = GetReports(reports)
	if key == "today" then RenderToday(frame, business, inventory)
	elseif key == "produce" then RenderProduce(frame, business, inventory)
	elseif key == "review" then RenderReview(frame, business, inventory) end
end

if ns.window then
	ns.MakeWorkflowUI(ns.window)
	ns.SetMode(ns.mode)
end
